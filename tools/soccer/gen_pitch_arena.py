"""Generate the Phase 1 UT99 Soccer stadium map (SOC-PitchArena) and its custom textures.

Pitch coordinate contract (shared with ut/UTSoccer):
  - Pitch floor: Z = 0
  - Pitch bounds: X in [-1800, +1800] (length 3600 uu), Y in [-1150, +1150] (width 2300 uu)
  - Goals: X = -1800 (West / Team 0 default) and X = +1800 (East / Team 1 default)
           Y in [-210, +210] (width 420 uu), Z in [0, 155] (height 155 uu), net depth 150 uu
  - Penalty boxes: depth 540 uu, width 1200 uu (Y in [-600, +600])
  - Six-yard boxes: depth 180 uu, width 560 uu (Y in [-280, +280])
  - Center circle: radius 320 uu around (0, 0)
  - TV gantry camera side: South (+Y), looking North (-Y)

Usage:
  python tools/soccer/gen_pitch_arena.py <work_dir>
Writes <work_dir>/SOC-PitchArena.t3d, <work_dir>/textures/*.bmp, and <work_dir>/SOC-PitchArena.shots.json
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "mapgen"))
import t3d  # noqa: E402

# Pitch contract constants
PITCH_HALF_X = 1800.0
PITCH_HALF_Y = 1150.0
APRON_HALF_X = 2100.0
APRON_HALF_Y = 1450.0
GOAL_HALF_Y = 210.0
GOAL_HEIGHT = 155.0
GOAL_DEPTH = 150.0


def save_p8(img: Image.Image, path: str, dither=True):
    q = img.convert("RGB").quantize(
        colors=256,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE,
    )
    q.save(path)


def make_pitch_half(side: str, size: int = 1024) -> Image.Image:
    """Generate West (X in [-2100, 0]) or East (X in [0, +2100]) pitch + apron texture."""
    rng = np.random.default_rng(101 if side == "west" else 202)
    # Image x -> world X, image y -> world Y (-1450..+1450)
    x0 = -APRON_HALF_X if side == "west" else 0.0
    x1 = 0.0 if side == "west" else APRON_HALF_X
    y0, y1 = -APRON_HALF_Y, APRON_HALF_Y

    xs = np.linspace(x0, x1, size, endpoint=False)[None, :]
    ys = np.linspace(y0, y1, size, endpoint=False)[:, None]

    # Mowed grass stripes across X (every 225 uu = 16 stripes across the 3600 uu pitch)
    stripe = (np.floor((xs + PITCH_HALF_X) / 225.0).astype(int) % 2 == 0)
    in_pitch = (np.abs(xs) <= PITCH_HALF_X) & (np.abs(ys) <= PITCH_HALF_Y)

    # Rich Champions League floodlit grass palette (deep contrast so stripes & lines pop)
    light_grass = np.array([38, 112, 36], dtype=np.float32)
    dark_grass = np.array([22, 84, 24], dtype=np.float32)
    apron_grass = np.array([18, 62, 22], dtype=np.float32)

    img = np.where(stripe[..., None], light_grass, dark_grass)
    img = np.where(in_pitch[..., None], img, apron_grass)

    # Subtle grass grain
    grain = rng.normal(0.0, 5.5, (size, size, 1)).astype(np.float32)
    img = np.clip(img + grain, 0, 255).astype(np.uint8)
    pil = Image.fromarray(img, mode="RGB")
    draw = ImageDraw.Draw(pil)

    def wx(x):
        return (x - x0) / (x1 - x0) * size

    def wy(y):
        return (y - y0) / (y1 - y0) * size

    def rect_outline(xa, ya, xb, yb, w=5):
        p0 = (wx(min(xa, xb)), wy(min(ya, yb)))
        p1 = (wx(max(xa, xb)), wy(max(ya, yb)))
        draw.rectangle([p0, p1], outline=(242, 245, 240), width=w)

    def line(xa, ya, xb, yb, w=5):
        draw.line([(wx(xa), wy(ya)), (wx(xb), wy(yb))], fill=(242, 245, 240), width=w)

    def circle(cx, cy, r, w=5):
        rx = r / (x1 - x0) * size
        ry = r / (y1 - y0) * size
        px, py = wx(cx), wy(cy)
        draw.ellipse([(px - rx, py - ry), (px + rx, py + ry)], outline=(242, 245, 240), width=w)

    def dot(cx, cy, r=16):
        rx = r / (x1 - x0) * size
        ry = r / (y1 - y0) * size
        px, py = wx(cx), wy(cy)
        draw.ellipse([(px - rx, py - ry), (px + rx, py + ry)], fill=(242, 245, 240))

    # Outer pitch touchlines and goal line + halfway line
    if side == "west":
        line(-PITCH_HALF_X, -PITCH_HALF_Y, 0, -PITCH_HALF_Y, 6)
        line(-PITCH_HALF_X, PITCH_HALF_Y, 0, PITCH_HALF_Y, 6)
        line(-PITCH_HALF_X, -PITCH_HALF_Y, -PITCH_HALF_X, PITCH_HALF_Y, 6)
        line(-4, -PITCH_HALF_Y, -4, PITCH_HALF_Y, 5)  # half of halfway line
        # Penalty box & 6-yard box
        rect_outline(-PITCH_HALF_X, -600, -PITCH_HALF_X + 540, 600, 5)
        rect_outline(-PITCH_HALF_X, -280, -PITCH_HALF_X + 180, 280, 5)
        dot(-PITCH_HALF_X + 360, 0, 14)
        # Penalty arc (only outside box X > -1260)
        for deg in range(-54, 55, 2):
            a0 = math.radians(deg)
            a1 = math.radians(deg + 2)
            cx = -PITCH_HALF_X + 360
            x_a, y_a = cx + 300 * math.cos(a0), 300 * math.sin(a0)
            x_b, y_b = cx + 300 * math.cos(a1), 300 * math.sin(a1)
            if x_a >= -PITCH_HALF_X + 540 and x_b >= -PITCH_HALF_X + 540:
                line(x_a, y_a, x_b, y_b, 5)
        # Corner arcs
        for sy in (-1, 1):
            for deg in range(0, 90, 5):
                a0, a1 = math.radians(deg), math.radians(deg + 5)
                line(-PITCH_HALF_X + 56 * math.cos(a0), sy * (PITCH_HALF_Y - 56 * math.sin(a0)),
                     -PITCH_HALF_X + 56 * math.cos(a1), sy * (PITCH_HALF_Y - 56 * math.sin(a1)), 4)
        # Goal area subtle turf wear
        dot(0, 0, 18)
        circle(0, 0, 320, 5)
    else:
        line(0, -PITCH_HALF_Y, PITCH_HALF_X, -PITCH_HALF_Y, 6)
        line(0, PITCH_HALF_Y, PITCH_HALF_X, PITCH_HALF_Y, 6)
        line(PITCH_HALF_X, -PITCH_HALF_Y, PITCH_HALF_X, PITCH_HALF_Y, 6)
        line(4, -PITCH_HALF_Y, 4, PITCH_HALF_Y, 5)
        rect_outline(PITCH_HALF_X - 540, -600, PITCH_HALF_X, 600, 5)
        rect_outline(PITCH_HALF_X - 180, -280, PITCH_HALF_X, 280, 5)
        dot(PITCH_HALF_X - 360, 0, 14)
        for deg in range(126, 235, 2):
            a0 = math.radians(deg)
            a1 = math.radians(deg + 2)
            cx = PITCH_HALF_X - 360
            x_a, y_a = cx + 300 * math.cos(a0), 300 * math.sin(a0)
            x_b, y_b = cx + 300 * math.cos(a1), 300 * math.sin(a1)
            if x_a <= PITCH_HALF_X - 540 and x_b <= PITCH_HALF_X - 540:
                line(x_a, y_a, x_b, y_b, 5)
        for sy in (-1, 1):
            for deg in range(0, 90, 5):
                a0, a1 = math.radians(deg), math.radians(deg + 5)
                line(PITCH_HALF_X - 56 * math.cos(a0), sy * (PITCH_HALF_Y - 56 * math.sin(a0)),
                     PITCH_HALF_X - 56 * math.cos(a1), sy * (PITCH_HALF_Y - 56 * math.sin(a1)), 4)
        dot(0, 0, 18)
        circle(0, 0, 320, 5)

    # Subtle red/blue technical area boxes on the north apron
    if side == "west":
        rect_outline(-520, -1350, -140, -1210, 3)
    else:
        rect_outline(140, -1350, 520, -1210, 3)
    return pil


def make_crowd_tex(theme: str, size: int = 256) -> Image.Image:
    """Stylized retro stadium crowd rows."""
    rng = np.random.default_rng({"red": 11, "blue": 22, "mix": 33}[theme])
    img = np.zeros((size, size, 3), dtype=np.uint8)
    # Dark concrete riser backdrop
    img[:, :] = (36, 40, 48)
    pil = Image.fromarray(img, mode="RGB")
    draw = ImageDraw.Draw(pil)

    palettes = {
        "red": [(200, 34, 34), (230, 55, 45), (245, 240, 235), (150, 22, 26), (220, 180, 40), (60, 62, 70)],
        "blue": [(32, 85, 205), (55, 130, 235), (240, 245, 255), (24, 52, 135), (110, 195, 245), (58, 62, 72)],
        "mix": [(195, 38, 38), (38, 92, 205), (235, 235, 230), (225, 180, 45), (70, 74, 82), (48, 135, 72)],
    }[theme]
    skins = [(228, 185, 152), (196, 148, 114), (145, 98, 68), (240, 205, 178)]

    row_h = 32
    for row in range(size // row_h):
        y0 = row * row_h
        # Concrete step edge
        draw.rectangle([(0, y0 + row_h - 4), (size, y0 + row_h)], fill=(62, 66, 74))
        x = int(rng.integers(0, 6))
        while x < size:
            w = int(rng.integers(10, 15))
            shirt = palettes[int(rng.integers(0, len(palettes)))]
            skin = skins[int(rng.integers(0, len(skins)))]
            # Torso
            draw.rectangle([(x + 1, y0 + 13), (x + w - 2, y0 + row_h - 5)], fill=shirt)
            # Head
            hx = x + w // 2
            draw.ellipse([(hx - 3, y0 + 5), (hx + 3, y0 + 12)], fill=skin)
            # Occasional raised scarf/banner
            if rng.random() < 0.14:
                draw.rectangle([(x, y0 + 2), (x + w, y0 + 5)], fill=shirt)
            x += w
    return pil


def make_concrete_tex(size: int = 256) -> Image.Image:
    rng = np.random.default_rng(77)
    base = np.full((size, size, 3), [108, 112, 118], dtype=np.float32)
    noise = rng.normal(0, 7.0, (size, size, 1))
    img = np.clip(base + noise, 0, 255).astype(np.uint8)
    pil = Image.fromarray(img, mode="RGB")
    draw = ImageDraw.Draw(pil)
    for y in range(0, size, 64):
        draw.line([(0, y), (size, y)], fill=(84, 88, 94), width=2)
    for x in range(0, size, 128):
        draw.line([(x, 0), (x, size)], fill=(88, 92, 98), width=1)
    return pil


def make_roof_tex(size: int = 256) -> Image.Image:
    img = np.full((size, size, 3), [44, 50, 62], dtype=np.uint8)
    pil = Image.fromarray(img, mode="RGB")
    draw = ImageDraw.Draw(pil)
    for x in range(0, size, 16):
        draw.rectangle([(x, 0), (x + 5, size)], fill=(58, 66, 80))
    for y in range(0, size, 64):
        draw.rectangle([(0, y), (size, y + 6)], fill=(32, 36, 46))
    return pil


def make_adboard_tex() -> Image.Image:
    w, h = 512, 64
    pil = Image.new("RGB", (w, h), (16, 22, 42))
    draw = ImageDraw.Draw(pil)
    panels = [
        ((18, 30, 88), (255, 215, 45), "LIANDRI CUP"),
        ((140, 22, 26), (245, 245, 245), "UT SOCCER 99"),
        ((20, 92, 44), (240, 255, 180), "FLAK ENERGY"),
        ((42, 22, 108), (110, 220, 255), "SHOCK SPORTS"),
    ]
    pw = w // len(panels)
    try:
        font = ImageFont.truetype("arialbd.ttf", 15)
    except Exception:
        font = ImageFont.load_default()
    for i, (bg, fg, txt) in enumerate(panels):
        x0 = i * pw
        draw.rectangle([(x0, 0), (x0 + pw - 1, h - 1)], fill=bg)
        draw.rectangle([(x0, 0), (x0 + pw - 1, 4)], fill=fg)
        draw.rectangle([(x0, h - 5), (x0 + pw - 1, h - 1)], fill=fg)
        bbox = draw.textbbox((0, 0), txt, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((x0 + (pw - tw) // 2, (h - th) // 2 - 2), txt, fill=fg, font=font)
    return pil


def make_net_tex(size: int = 128) -> Image.Image:
    """Black background + crisp white mesh (used with PF_TRANSLUCENT so black disappears)."""
    pil = Image.new("RGB", (size, size), (0, 0, 0))
    draw = ImageDraw.Draw(pil)
    step = 16
    for i in range(0, size, step):
        draw.line([(i, 0), (i, size)], fill=(195, 200, 205), width=2)
        draw.line([(0, i), (size, i)], fill=(195, 200, 205), width=2)
    return pil


def make_post_tex(size: int = 64) -> Image.Image:
    return Image.new("RGB", (size, size), (242, 244, 246))


def make_floodlight_tex(size: int = 128) -> Image.Image:
    pil = Image.new("RGB", (size, size), (38, 42, 50))
    draw = ImageDraw.Draw(pil)
    for row in range(4):
        for col in range(4):
            x0, y0 = col * 32 + 4, row * 32 + 4
            draw.rectangle([(x0, y0), (x0 + 24, y0 + 24)], fill=(255, 250, 232))
            draw.rectangle([(x0 + 4, y0 + 4), (x0 + 20, y0 + 20)], fill=(255, 255, 255))
    return pil


def make_skybox_faces(tex_dir: str, size: int = 512):
    """Deep night/twilight stadium sky with horizon glow and crisp stars."""
    rng = np.random.default_rng(999)

    def side_face(seed_offset: int):
        r = np.random.default_rng(999 + seed_offset)
        v = np.linspace(0.0, 1.0, size)[:, None]  # 0 = top, 1 = bottom
        # Top: deep midnight blue; middle: dusk indigo; bottom: warm stadium city haze
        zenith = np.array([10, 16, 40], dtype=np.float32)
        mid = np.array([22, 34, 78], dtype=np.float32)
        horizon = np.array([58, 72, 118], dtype=np.float32)
        below = np.array([14, 18, 30], dtype=np.float32)

        rgb = np.zeros((size, size, 3), dtype=np.float32)
        top_mask = v < 0.45
        mid_mask = (v >= 0.45) & (v < 0.56)
        bot_mask = v >= 0.56
        t1 = np.clip(v / 0.45, 0, 1)
        t2 = np.clip((v - 0.45) / 0.11, 0, 1)
        t3 = np.clip((v - 0.56) / 0.44, 0, 1)
        rgb = np.where(top_mask[..., None], zenith * (1 - t1[..., None]) + mid * t1[..., None], rgb)
        rgb = np.where(mid_mask[..., None], mid * (1 - t2[..., None]) + horizon * t2[..., None], rgb)
        rgb = np.where(bot_mask[..., None], horizon * (1 - t3[..., None]) + below * t3[..., None], rgb)

        # Sprinkle subtle stars in upper sky
        for _ in range(90):
            sx = int(r.integers(2, size - 2))
            sy = int(r.integers(2, int(size * 0.42)))
            b = float(r.uniform(140, 245))
            rgb[sy, sx] = np.clip(rgb[sy, sx] + b, 0, 255)
        return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")

    for name, off in [("SkyN", 1), ("SkyS", 2), ("SkyE", 3), ("SkyW", 4)]:
        save_p8(side_face(off), os.path.join(tex_dir, f"{name}.bmp"), dither=True)

    # Zenith (SkyU)
    up = np.full((size, size, 3), [10, 16, 40], dtype=np.float32)
    for _ in range(180):
        sx = int(rng.integers(2, size - 2))
        sy = int(rng.integers(2, size - 2))
        b = float(rng.uniform(130, 250))
        up[sy, sx] = np.clip(up[sy, sx] + b, 0, 255)
    save_p8(Image.fromarray(up.astype(np.uint8), mode="RGB"), os.path.join(tex_dir, "SkyU.bmp"), dither=True)

    # Nadir (SkyD)
    down = Image.new("RGB", (size, size), (14, 18, 30))
    save_p8(down, os.path.join(tex_dir, "SkyD.bmp"), dither=False)


def build_textures(tex_dir: str):
    os.makedirs(tex_dir, exist_ok=True)
    save_p8(make_pitch_half("west"), os.path.join(tex_dir, "PitchWest.bmp"), dither=True)
    save_p8(make_pitch_half("east"), os.path.join(tex_dir, "PitchEast.bmp"), dither=True)
    save_p8(make_crowd_tex("red"), os.path.join(tex_dir, "CrowdRed.bmp"), dither=False)
    save_p8(make_crowd_tex("blue"), os.path.join(tex_dir, "CrowdBlue.bmp"), dither=False)
    save_p8(make_crowd_tex("mix"), os.path.join(tex_dir, "CrowdMix.bmp"), dither=False)
    save_p8(make_concrete_tex(), os.path.join(tex_dir, "Concrete.bmp"), dither=True)
    save_p8(make_roof_tex(), os.path.join(tex_dir, "RoofMetal.bmp"), dither=False)
    save_p8(make_adboard_tex(), os.path.join(tex_dir, "AdBoard.bmp"), dither=False)
    save_p8(make_net_tex(), os.path.join(tex_dir, "GoalNet.bmp"), dither=False)
    save_p8(make_post_tex(), os.path.join(tex_dir, "GoalPost.bmp"), dither=False)
    save_p8(make_floodlight_tex(), os.path.join(tex_dir, "FloodLight.bmp"), dither=False)
    make_skybox_faces(tex_dir)


def add_goal(m: t3d.Map, side: int):
    """Build solid goalposts, crossbar, rear frame, and translucent net at side=-1 (West) or +1 (East)."""
    gx = side * PITCH_HALF_X
    back_x = gx + side * GOAL_DEPTH
    post_t = 12.0
    net_flags = t3d.PF_TRANSLUCENT | t3d.PF_TWOSIDED | t3d.PF_NOTSOLID

    # Two upright posts (clear opening Y in [-210, +210])
    for sy in (-1, 1):
        py0 = sy * GOAL_HALF_Y if sy > 0 else sy * GOAL_HALF_Y - post_t
        py1 = py0 + post_t
        m.box("CSG_Add", (gx - post_t * 0.5, py0, 0), (gx + post_t * 0.5, py1, GOAL_HEIGHT + post_t), "GoalPost")

    # Crossbar (clear opening Z in [0, 155])
    m.box("CSG_Add",
          (gx - post_t * 0.5, -GOAL_HALF_Y - post_t, GOAL_HEIGHT),
          (gx + post_t * 0.5, GOAL_HALF_Y + post_t, GOAL_HEIGHT + post_t),
          "GoalPost")

    # Thin rear ground & upper stanchions
    for sy in (-1, 1):
        py0 = sy * GOAL_HALF_Y if sy > 0 else sy * GOAL_HALF_Y - 8.0
        py1 = py0 + 8.0
        m.box("CSG_Add", (back_x - 4, py0, 0), (back_x + 4, py1, GOAL_HEIGHT - 6), "Concrete")

    # Translucent net sheets kept >= 4 uu away from solid surfaces (zero z-fighting)
    nx_front = gx + side * 8.0
    nx_back = back_x - side * 6.0
    ny = GOAL_HALF_Y + 4.0
    nz_top = GOAL_HEIGHT - 2.0
    net_tex = t3d.Tex("GoalNet", scale=0.65, flags=net_flags)

    # Back net
    m.sheet([(nx_back, -ny, 4), (nx_back, ny, 4), (nx_back, ny, nz_top), (nx_back, -ny, nz_top)], net_tex, net_flags)
    # Top net
    m.sheet([(min(nx_front, nx_back), -ny, nz_top), (max(nx_front, nx_back), -ny, nz_top),
             (max(nx_front, nx_back), ny, nz_top), (min(nx_front, nx_back), ny, nz_top)], net_tex, net_flags)
    # Side nets
    for sy in (-1, 1):
        yy = sy * ny
        m.sheet([(min(nx_front, nx_back), yy, 4), (max(nx_front, nx_back), yy, 4),
                 (max(nx_front, nx_back), yy, nz_top), (min(nx_front, nx_back), yy, nz_top)], net_tex, net_flags)


def build_stadium(out_t3d: str, out_shots: str):
    m = t3d.Map("UT99 Soccer Arena (Phase 1)", "UTSoccer / UT99 AI Toolkit", ideal="22")
    sky_wall = t3d.Tex("SkyN", flags=t3d.PF_FAKEBACKDROP)

    # Main open-air stadium volume: Z from -32 (subfloor) to 2200 (open sky)
    AX, AY = 3200.0, 2400.0
    m.box("CSG_Subtract", (-AX, -AY, -32), (AX, AY, 2200),
          {"top": sky_wall, "sides": sky_wall, "bottom": "Concrete"})

    # Pitch floor slabs (Z = -32..0) with exact 1:1 UV fit (zero z-fighting)
    m.box("CSG_Add", (-APRON_HALF_X, -APRON_HALF_Y, -32), (0, APRON_HALF_Y, 0),
          {"top": t3d.Tex("PitchWest", udir=(1, 0, 0), vdir=(0, 1, 0), fit=1024, fitv=1024), "all": "Concrete"})
    m.box("CSG_Add", (0, -APRON_HALF_Y, -32), (APRON_HALF_X, APRON_HALF_Y, 0),
          {"top": t3d.Tex("PitchEast", udir=(1, 0, 0), vdir=(0, 1, 0), fit=1024, fitv=1024), "all": "Concrete"})

    # Concrete concourse around the apron (Z = -32..0)
    m.box("CSG_Add", (-AX, -AY, -32), (AX, -APRON_HALF_Y, 0), "Concrete")
    m.box("CSG_Add", (-AX, APRON_HALF_Y, -32), (AX, AY, 0), "Concrete")
    m.box("CSG_Add", (-AX, -APRON_HALF_Y, -32), (-APRON_HALF_X, APRON_HALF_Y, 0), "Concrete")
    m.box("CSG_Add", (APRON_HALF_X, -APRON_HALF_Y, -32), (AX, APRON_HALF_Y, 0), "Concrete")

    # Perimeter glowing LED ad-boards (keep ball & players cleanly inside the apron)
    ad_tex = t3d.Tex("AdBoard", scale=1.0, flags=t3d.PF_UNLIT, vtop=56.0)
    m.box("CSG_Add", (-APRON_HALF_X - 24, -APRON_HALF_Y - 24, 0), (APRON_HALF_X + 24, -APRON_HALF_Y, 56),
          {"n": ad_tex, "s": ad_tex, "all": "Concrete"})
    m.box("CSG_Add", (-APRON_HALF_X - 24, APRON_HALF_Y, 0), (APRON_HALF_X + 24, APRON_HALF_Y + 24, 56),
          {"n": ad_tex, "s": ad_tex, "all": "Concrete"})
    m.box("CSG_Add", (-APRON_HALF_X - 24, -APRON_HALF_Y, 0), (-APRON_HALF_X, APRON_HALF_Y, 56),
          {"e": ad_tex, "w": ad_tex, "all": "Concrete"})
    m.box("CSG_Add", (APRON_HALF_X, -APRON_HALF_Y, 0), (APRON_HALF_X + 24, APRON_HALF_Y, 56),
          {"e": ad_tex, "w": ad_tex, "all": "Concrete"})

    # Stepped grandstands on all 4 sides (8 clean tiers, low BSP complexity)
    tiers = 8
    rise = 68.0
    run = 96.0
    base_z = 56.0

    # North stand (-Y) — main backdrop seen by the TV broadcast camera
    for i in range(tiers):
        y1 = -APRON_HALF_Y - 24 - i * run
        y0 = y1 - run
        z1 = base_z + (i + 1) * rise
        m.box("CSG_Add", (-APRON_HALF_X - 40, y0, 0), (APRON_HALF_X + 40, y1, z1),
              {"top": t3d.Tex("CrowdMix", scale=1.0), "n": t3d.Tex("CrowdMix", scale=1.0, vtop=z1), "all": "Concrete"})
    # North stand back wall + roof canopy
    north_back_y = -APRON_HALF_Y - 24 - tiers * run
    north_top_z = base_z + tiers * rise
    m.box("CSG_Add", (-APRON_HALF_X - 40, north_back_y - 48, 0), (APRON_HALF_X + 40, north_back_y, north_top_z + 240), "Concrete")
    m.box("CSG_Add", (-APRON_HALF_X - 40, north_back_y - 48, north_top_z + 200),
          (APRON_HALF_X + 40, -APRON_HALF_Y - 40, north_top_z + 240), "RoofMetal")

    # South stand (+Y) — keep canopy set back so TV gantry at (0, +1680, 740) has 100% clear view
    for i in range(tiers):
        y0 = APRON_HALF_Y + 24 + i * run
        y1 = y0 + run
        z1 = base_z + (i + 1) * rise
        m.box("CSG_Add", (-APRON_HALF_X - 40, y0, 0), (APRON_HALF_X + 40, y1, z1),
              {"top": t3d.Tex("CrowdMix", scale=1.0), "s": t3d.Tex("CrowdMix", scale=1.0, vtop=z1), "all": "Concrete"})
    south_back_y = APRON_HALF_Y + 24 + tiers * run
    m.box("CSG_Add", (-APRON_HALF_X - 40, south_back_y, 0), (APRON_HALF_X + 40, south_back_y + 48, north_top_z + 340), "Concrete")
    m.box("CSG_Add", (-APRON_HALF_X - 40, APRON_HALF_Y + 460, north_top_z + 300),
          (APRON_HALF_X + 40, south_back_y + 48, north_top_z + 340), "RoofMetal")

    # West stand (-X, Red fans end)
    for i in range(tiers):
        x1 = -APRON_HALF_X - 24 - i * run
        x0 = x1 - run
        z1 = base_z + (i + 1) * rise
        m.box("CSG_Add", (x0, -APRON_HALF_Y - 24, 0), (x1, APRON_HALF_Y + 24, z1),
              {"top": t3d.Tex("CrowdRed", scale=1.0), "e": t3d.Tex("CrowdRed", scale=1.0, vtop=z1), "all": "Concrete"})
    west_back_x = -APRON_HALF_X - 24 - tiers * run
    m.box("CSG_Add", (west_back_x - 48, -APRON_HALF_Y - 24, 0), (west_back_x, APRON_HALF_Y + 24, north_top_z + 200), "Concrete")
    m.box("CSG_Add", (west_back_x - 48, -APRON_HALF_Y - 24, north_top_z + 165),
          (-APRON_HALF_X - 160, APRON_HALF_Y + 24, north_top_z + 200), "RoofMetal")

    # East stand (+X, Blue fans end)
    for i in range(tiers):
        x0 = APRON_HALF_X + 24 + i * run
        x1 = x0 + run
        z1 = base_z + (i + 1) * rise
        m.box("CSG_Add", (x0, -APRON_HALF_Y - 24, 0), (x1, APRON_HALF_Y + 24, z1),
              {"top": t3d.Tex("CrowdBlue", scale=1.0), "w": t3d.Tex("CrowdBlue", scale=1.0, vtop=z1), "all": "Concrete"})
    east_back_x = APRON_HALF_X + 24 + tiers * run
    m.box("CSG_Add", (east_back_x, -APRON_HALF_Y - 24, 0), (east_back_x + 48, APRON_HALF_Y + 24, north_top_z + 200), "Concrete")
    m.box("CSG_Add", (APRON_HALF_X + 160, -APRON_HALF_Y - 24, north_top_z + 165),
          (east_back_x + 48, APRON_HALF_Y + 24, north_top_z + 200), "RoofMetal")

    # 4 Towering corner floodlight pylons + glowing light banks
    flood_tex = t3d.Tex("FloodLight", scale=1.0, flags=t3d.PF_UNLIT)
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = sx * 2450.0, sy * 1760.0
            m.box("CSG_Add", (px - 36, py - 36, 0), (px + 36, py + 36, 1380), "RoofMetal")
            m.box("CSG_Add", (px - 110, py - 110, 1240), (px + 110, py + 110, 1420),
                  {"e": flood_tex if sx < 0 else "RoofMetal",
                   "w": flood_tex if sx > 0 else "RoofMetal",
                   "n": flood_tex if sy < 0 else "RoofMetal",
                   "s": flood_tex if sy > 0 else "RoofMetal",
                   "all": "RoofMetal"})
            # High-power stadium floodlight source
            m.light((px - sx * 260, py - sy * 200, 1180), bright=160, hue=36, sat=225, radius=255)

    # Goals at both ends
    add_goal(m, -1)
    add_goal(m, 1)

    # Corner flags (thin upright poles at the 4 pitch corners)
    for sx in (-1, 1):
        for sy in (-1, 1):
            fx, fy = sx * (PITCH_HALF_X + 8), sy * (PITCH_HALF_Y + 8)
            m.box("CSG_Add", (fx - 3, fy - 3, 0), (fx + 3, fy + 3, 72), "GoalPost")

    # Even, lush floodlight grid over the pitch (rich night match lighting without overexposing grass)
    for lx in (-1350, -450, 450, 1350):
        for ly in (-680, 680):
            m.light((lx, ly, 880), bright=115, hue=40, sat=235, radius=140)
    # Soft fill over goals and stands
    for lx in (-1780, 0, 1780):
        m.light((lx, 0, 480), bright=90, hue=42, sat=240, radius=110)
    for ly in (-1800, 1800):
        for lx in (-1200, 0, 1200):
            m.light((lx, ly, 540), bright=95, hue=150, sat=200, radius=110)

    # ZoneInfo for clean ambient baseline
    m.actor("ZoneInfo", (0, 0, 200), AmbientBrightness=32, AmbientHue=155, AmbientSaturation=180)

    # Skybox far above at Z = 10000
    sz0, sz1, sr = 9500.0, 10524.0, 512.0
    m.box("CSG_Subtract", (-sr, -sr, sz0), (sr, sr, sz1), {
        "n": t3d.Tex("SkyN", udir=(1, 0, 0), vdir=(0, 0, -1), fit=512, fitv=512, flags=t3d.PF_UNLIT),
        "s": t3d.Tex("SkyS", udir=(-1, 0, 0), vdir=(0, 0, -1), fit=512, fitv=512, flags=t3d.PF_UNLIT),
        "e": t3d.Tex("SkyE", udir=(0, -1, 0), vdir=(0, 0, -1), fit=512, fitv=512, flags=t3d.PF_UNLIT),
        "w": t3d.Tex("SkyW", udir=(0, 1, 0), vdir=(0, 0, -1), fit=512, fitv=512, flags=t3d.PF_UNLIT),
        "top": t3d.Tex("SkyU", udir=(1, 0, 0), vdir=(0, 1, 0), fit=512, fitv=512, flags=t3d.PF_UNLIT),
        "bottom": t3d.Tex("SkyD", udir=(1, 0, 0), vdir=(0, -1, 0), fit=512, fitv=512, flags=t3d.PF_UNLIT),
    })
    m.actor("SkyZoneInfo", (0, 0, (sz0 + sz1) * 0.5))

    # 22 PlayerStarts (11 Red Team 0 on West half, 11 Blue Team 1 on East half)
    # 4-3-3 kickoff positions
    formation = [
        (-1680, 0),      # GK
        (-1250, -760),   # LB
        (-1300, -260),   # LCB
        (-1300, 260),    # RCB
        (-1250, 760),    # RB
        (-740, -520),    # LCM
        (-820, 0),       # CDM
        (-740, 520),     # RCM
        (-280, -680),    # LW
        (-180, 0),       # ST
        (-280, 680),     # RW
    ]
    for (fx, fy) in formation:
        m.actor("PlayerStart", (fx, fy, 44), (0, 0, 0), TeamNumber=0)
    for (fx, fy) in formation:
        m.actor("PlayerStart", (-fx, -fy, 44), (0, 32768, 0), TeamNumber=1)

    # PathNodes grid on pitch so UT's PATHS DEFINE builds clean reachspecs without warnings
    for px in range(-1600, 1601, 400):
        for py in range(-800, 801, 400):
            m.actor("PathNode", (px, py, 44))

    # Spectator cameras (TV gantry, behind West goal, corner high)
    m.camera((0, 1680, 740), (0, 0, 40))
    m.camera((-2050, 0, 280), (0, 0, 60))
    m.camera((1850, 1380, 620), (0, 0, 40))

    n_brushes, n_actors = m.write(out_t3d)

    shots = [
        {"name": "tv_gantry", "p": [0, 1680, 740], "at": [0, -100, 20], "fov": 78},
        {"name": "west_goal", "p": [-1150, 520, 220], "at": [-1800, 0, 70], "fov": 85},
        {"name": "corner_high", "p": [1850, 1380, 640], "at": [-200, -100, 40], "fov": 80},
        {"name": "center_circle", "p": [0, 820, 340], "at": [0, 0, 20], "fov": 85},
    ]
    with open(out_shots, "w") as f:
        json.dump(shots, f, indent=2)
    print(f"Wrote {out_t3d}: {n_brushes} brushes, {n_actors} actors")


if __name__ == "__main__":
    work = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO_ROOT, "runtime", "soccer_map")
    os.makedirs(work, exist_ok=True)
    tex_dir = os.path.join(work, "textures")
    build_textures(tex_dir)
    build_stadium(os.path.join(work, "SOC-PitchArena.t3d"), os.path.join(work, "SOC-PitchArena.shots.json"))
