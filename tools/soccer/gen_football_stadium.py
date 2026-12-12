"""Generate an open-air football stadium for UTSoccer from a preset (JSON): night sky, floodlit roof ring,
two-tier side stands, a two-tier end or a single steep terrace end, filled corners, a crowd painted into the
tier textures, LED boards, optional steel pylons that carry the roof.

Everything that makes one stadium differ from another lives in the preset (map name, crowd colours, end-stand
types, away block corner, pylons, board / ring / banner texts, steel colour). Presets with real clubs or venues
belong outside this repo; tools/soccer/stadium_presets/shock_stadium.json is the fictional default.

The pitch keeps the shared UTSoccer contract: floor Z = 0, X in [-1800, 1800], Y in [-1150, 1150], goals at
X = +-1800. Stands start at |Y| = 1460 and |X| = 2180, boards at |Y| = 1330 and |X| = 2030, roofs at Z 1400+,
so every UTSoccer camera has open air.

Usage:
  python tools/soccer/gen_football_stadium.py <preset.json> [work_dir]
Then build with (UT closed):
  tools/mapgen/Build-Map.ps1 -T3D <work_dir>/<MAP>.t3d -Map <MAP> -TexturePackages UTtech2
      -CustomTextures <work_dir>/textures
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "mapgen"))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "soccer"))
import t3d  # noqa: E402
from gen_pitch_arena import (  # noqa: E402
    GOAL_DEPTH, GOAL_HALF_Y, GOAL_HEIGHT, PITCH_HALF_X, PITCH_HALF_Y,
    make_net_tex, make_post_tex, make_skybox_faces, save_p8,
)

# ---- layout (Unreal units; the pitch is ~34 uu per metre) -----------------------------------------------------
GRASS_X, GRASS_Y, GTILE, GTILE_PX = 2200.0, 1650.0, 1100.0, 1024
SIDE_F = 1460.0          # side stand front |Y|
END_F = 2180.0           # end stand front |X|
BOARD_Y, BOARD_X, BOARD_H = 1330.0, 2030.0, 36.0
TWO_TIER = dict(low_top=520.0, low_run=700.0, bal_r0=620.0, bal_z0=440.0, bal_z1=620.0,
                up_r0=630.0, up_z0=560.0, up_run=1490.0, up_top=1180.0, back=60.0, back_z=1260.0)
TERRACE = dict(run=1470.0, top=1240.0, back=60.0, back_z=1330.0)
ROOF_FRONT_Z, ROOF_BACK_Z, ROOF_T = 1400.0, 1480.0, 60.0
SKY_X, SKY_Y, SKY_Z = 5600.0, 5200.0, 3600.0
UPP = 1.5                # crowd texture: world units per texel

FONT_DIRS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")]


def font(size, names=("impact.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")):
    for d in FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


# ---- textures ---------------------------------------------------------------------------------------------------
def make_grass_canvas(seed):
    """World X [-GRASS_X, GRASS_X] x Y [-GRASS_Y, GRASS_Y]; image x = world X, image y = world Y (top = -Y)."""
    ppu = GTILE_PX / GTILE
    w, h = int(2 * GRASS_X * ppu), int(2 * GRASS_Y * ppu)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    wx = xx / ppu - GRASS_X
    wy = yy / ppu - GRASS_Y
    base = np.array([52, 112, 38], np.float32)
    stripe = np.where((np.floor((wx + 4000.0) / 210.0) % 2) == 0, 1.07, 0.93).astype(np.float32)
    blot = Image.fromarray((rng.random((h // 16, w // 16)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    blot = np.asarray(blot.filter(ImageFilter.GaussianBlur(6)), np.float32) / 255.0
    grain = rng.normal(0.0, 1.0, (h, w)).astype(np.float32)
    lum = stripe * (0.94 + 0.12 * blot) + 0.05 * grain
    arr = base[None, None, :] * lum[..., None]
    arr[..., 1] += 6.0 * grain
    # worn goal mouths and centre spot
    for gx in (-PITCH_HALF_X + 90, PITCH_HALF_X - 90, 0.0):
        dd = np.sqrt((wx - gx) ** 2 + wy ** 2)
        k = np.clip(1.0 - dd / (150.0 if gx else 90.0), 0, 1) ** 1.5 * (0.45 if gx else 0.25)
        arr = arr * (1 - k[..., None]) + np.array([118, 104, 66], np.float32) * k[..., None]
    # beyond the touchlines the grass is a little darker (shade of the stands)
    out = np.clip(np.maximum(np.abs(wx) - PITCH_HALF_X - 150, np.abs(wy) - PITCH_HALF_Y - 120) / 250.0, 0, 1)
    arr *= (1.0 - 0.22 * out)[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    paint = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(paint)
    lw = max(3, int(round(9.0 * ppu)))

    def P(x, y):
        return ((x + GRASS_X) * ppu, (y + GRASS_Y) * ppu)

    def seg(a, b):
        d.line([P(*a), P(*b)], fill=255, width=lw)

    def arc(cx, cy, r, a0, a1, n=120, keep=None):
        pts = []
        for k in range(n + 1):
            a = a0 + (a1 - a0) * k / n
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if keep is None or keep(x, y):
                pts.append(P(x, y))
            elif len(pts) > 1:
                d.line(pts, fill=255, width=lw)
                pts = []
        if len(pts) > 1:
            d.line(pts, fill=255, width=lw)

    def spot(x, y, r=12.0):
        cx, cy = P(x, y)
        d.ellipse([cx - r * ppu, cy - r * ppu, cx + r * ppu, cy + r * ppu], fill=255)

    X, Y = PITCH_HALF_X, PITCH_HALF_Y
    for a, b in [((-X, -Y), (X, -Y)), ((-X, Y), (X, Y)), ((-X, -Y), (-X, Y)), ((X, -Y), (X, Y)), ((0, -Y), (0, Y))]:
        seg(a, b)
    arc(0, 0, 320, 0, 2 * math.pi, 200)
    spot(0, 0)
    for s in (-1, 1):
        gx = s * X
        pb = gx - s * 540
        seg((gx, -600), (pb, -600)); seg((gx, 600), (pb, 600)); seg((pb, -600), (pb, 600))
        gb = gx - s * 200
        seg((gx, -310), (gb, -310)); seg((gx, 310), (gb, 310)); seg((gb, -310), (gb, 310))
        ps = gx - s * 360
        spot(ps, 0)
        arc(ps, 0, 290, -math.pi, math.pi, 160, keep=lambda x, y, pb=pb, s=s: (x - pb) * -s > 0)
        for sy in (-1, 1):
            a0 = math.atan2(-sy, -s)
            arc(gx, sy * Y, 60, a0 - math.pi / 4, a0 + math.pi / 4, 16)
    a = np.asarray(paint.filter(ImageFilter.GaussianBlur(0.7)), np.float32)[..., None] / 255.0 * 0.92
    b = np.asarray(img, np.float32) * (1 - a) + np.array([236, 238, 230], np.float32) * a
    return Image.fromarray(np.clip(b, 0, 255).astype(np.uint8))


def make_crowd(palette, weights, seat, seed, terrace=False, flags=None, size=256):
    """Rows of fans seen from the pitch: heads, shirts, scarves; an aisle at the right edge of each tile.
    One tile covers size * UPP world units along the stand and down the slope."""
    rng = np.random.default_rng(seed)
    S = size * 2
    img = Image.new("RGB", (S, S), tuple(int(c * 0.55) for c in seat))
    d = ImageDraw.Draw(img)
    row = 40 if not terrace else 34                      # 30 / 25 uu between rows
    weights = np.array(weights, np.float64) / np.sum(weights)
    skins = [(232, 190, 160), (214, 168, 132), (180, 130, 96), (128, 88, 62), (240, 205, 180)]
    aisle_x = S - 26
    for r0 in range(-row, S + row, row):
        # tread and riser of this row
        d.rectangle([0, r0 + row - 10, S, r0 + row], fill=tuple(int(c * 0.35) for c in seat))
        x = int(rng.integers(0, 8))
        while x < aisle_x - 8:
            w = int(rng.integers(15, 21))
            if rng.random() < (0.02 if terrace else 0.07):          # an empty seat
                d.rectangle([x + 2, r0 + row - 18, x + w - 2, r0 + row - 9], fill=tuple(seat))
                x += w + 2
                continue
            c = palette[int(rng.choice(len(palette), p=weights))]
            jit = rng.uniform(0.75, 1.1)
            col = tuple(int(min(255, ch * jit)) for ch in c)
            top = r0 + int(rng.integers(6, 12)) - (6 if terrace and rng.random() < 0.3 else 0)
            d.rectangle([x + 2, top + 10, x + w - 2, r0 + row - 6], fill=col)           # torso
            hr = int(rng.integers(5, 7))
            sk = skins[int(rng.integers(0, len(skins)))]
            cx = x + w // 2
            d.ellipse([cx - hr, top, cx + hr, top + 2 * hr], fill=sk)                     # head
            if rng.random() < 0.5:
                d.rectangle([cx - hr, top, cx + hr, top + 3], fill=(40, 30, 24))          # hair
            if rng.random() < 0.18:                                                       # scarf held up
                c2 = palette[int(rng.integers(0, len(palette)))]
                d.rectangle([x - 4, top - 8, x + w + 6, top - 2], fill=tuple(c2))
            elif terrace and rng.random() < 0.25:                                         # arms up
                d.rectangle([x + 1, top - 12, x + 4, top + 8], fill=sk)
                d.rectangle([x + w - 4, top - 12, x + w - 1, top + 8], fill=sk)
            x += w + int(rng.integers(0, 4))
        # aisle steps
        d.rectangle([aisle_x, r0, S, r0 + row], fill=(118, 118, 116))
        d.line([aisle_x, r0 + row - 1, S, r0 + row - 1], fill=(60, 60, 60), width=3)
    if flags:                                               # a few big flags waving over the block
        for _ in range(3):
            fx, fy = int(rng.integers(0, S - 140)), int(rng.integers(0, S - 90))
            fw, fh = int(rng.integers(90, 140)), int(rng.integers(50, 80))
            cols = flags[int(rng.integers(0, len(flags)))]
            for k, c in enumerate(cols):
                d.rectangle([fx, fy + k * fh // len(cols), fx + fw, fy + (k + 1) * fh // len(cols)], fill=tuple(c))
    return img.resize((size, size), Image.LANCZOS)


def make_led(texts, bg, fg, w=1024, h=64, accent=None):
    img = Image.new("RGB", (w, h), tuple(bg))
    d = ImageDraw.Draw(img)
    seg = w // len(texts)
    for k, t in enumerate(texts):
        x0 = k * seg
        if accent and k % 2:
            d.rectangle([x0, 0, x0 + seg, h], fill=tuple(accent))
        size = int(h * 0.62)
        f = font(size)
        while d.textlength(t, font=f) > seg * 0.88 and size > 8:      # shrink long texts to their segment
            size -= 2
            f = font(size)
        tw = d.textlength(t, font=f)
        d.text((x0 + (seg - tw) / 2, (h - size * 1.15) / 2), t, font=f, fill=tuple(fg) if not (accent and k % 2) else tuple(bg))
    # LED pixel grid
    arr = np.asarray(img, np.float32)
    arr[::4, :, :] *= 0.72
    arr[:, ::4, :] *= 0.72
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def make_flat(color, seed, size=64, noise=10.0, streaks=False):
    rng = np.random.default_rng(seed)
    arr = np.ones((size, size, 3), np.float32) * np.array(color, np.float32)
    arr += rng.normal(0, noise, (size, size, 1))
    if streaks:
        arr += np.linspace(-14, 14, size, dtype=np.float32)[None, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def make_roof_under(steel, size=256):
    img = make_flat((92, 94, 100), 5, size, 6.0)
    d = ImageDraw.Draw(img)
    for k in range(0, size, 64):
        d.rectangle([k, 0, k + 7, size], fill=tuple(int(c * 0.8) for c in steel))      # rafters
        d.line([k, 0, k + 64, size], fill=(96, 98, 104), width=3)                    # bracing
        d.line([k + 64, 0, k, size], fill=(96, 98, 104), width=3)
    d.rectangle([0, 0, size, 5], fill=(80, 82, 88))
    return img


def make_fascia(size=256):
    img = Image.new("RGB", (size, 64), (34, 36, 40))
    d = ImageDraw.Draw(img)
    for k in range(6, size, 32):
        d.rectangle([k, 18, k + 20, 46], fill=(255, 252, 236))
        d.rectangle([k - 2, 16, k + 22, 18], fill=(120, 120, 124))
    return img.filter(ImageFilter.GaussianBlur(0.6))


def make_banner(text, bg, fg, w=2048, h=64):
    img = Image.new("RGB", (w, h), tuple(bg))
    d = ImageDraw.Draw(img)
    f = font(int(h * 0.72))
    tw = d.textlength(text, font=f)
    d.text(((w - tw) / 2, h * 0.08), text, font=f, fill=tuple(fg))
    return img


def build_textures(tex_dir, P):
    os.makedirs(tex_dir, exist_ok=True)
    for f in os.listdir(tex_dir):
        if f.lower().endswith(".bmp"):
            os.remove(os.path.join(tex_dir, f))
    canvas = make_grass_canvas(P.get("seed", 7))
    nx, ny = int(2 * GRASS_X / GTILE), int(2 * GRASS_Y / GTILE)
    for j in range(ny):
        for i in range(nx):
            crop = canvas.crop((i * GTILE_PX, j * GTILE_PX, (i + 1) * GTILE_PX, (j + 1) * GTILE_PX))
            save_p8(crop, os.path.join(tex_dir, f"Grass{i}{j}.bmp"), dither=True)
    canvas.resize((canvas.width // 4, canvas.height // 4)).save(os.path.join(os.path.dirname(tex_dir), "pitch_preview.png"))
    seat = P["seat_color"]
    H, A = P["home"], P["away"]
    for k in range(3):
        save_p8(make_crowd(H["colors"], H["weights"], seat, 10 + k), os.path.join(tex_dir, f"CrowdHome{k}.bmp"))
    save_p8(make_crowd(A["colors"], A["weights"], seat, 20, flags=A.get("flags")), os.path.join(tex_dir, "CrowdAway.bmp"))
    save_p8(make_crowd(H["colors"], H["weights"], seat, 30, terrace=True, flags=H.get("flags")),
            os.path.join(tex_dir, "CrowdTerrace0.bmp"))
    save_p8(make_crowd(H["colors"], H["weights"], seat, 31, terrace=True, flags=H.get("flags")),
            os.path.join(tex_dir, "CrowdTerrace1.bmp"))
    boards = P["boards"]
    for k, pair in enumerate(boards):
        save_p8(make_led(pair["texts"], pair["bg"], pair["fg"], accent=pair.get("accent")),
                os.path.join(tex_dir, f"Board{k}.bmp"), dither=False)
    ring = P["led_ring"]
    save_p8(make_led(ring["texts"], ring["bg"], ring["fg"], h=128, accent=ring.get("accent")),
            os.path.join(tex_dir, "LedRing.bmp"), dither=False)
    if P.get("banner"):
        b = P["banner"]
        save_p8(make_banner(b["text"], b["bg"], b["fg"]), os.path.join(tex_dir, "Banner.bmp"), dither=False)
    save_p8(make_flat((128, 128, 126), 1, 128, 9.0), os.path.join(tex_dir, "Concrete.bmp"))
    save_p8(make_flat((70, 72, 76), 2, 64, 6.0), os.path.join(tex_dir, "DarkWall.bmp"))
    save_p8(make_flat(P["steel_color"], 3, 64, 7.0, streaks=True), os.path.join(tex_dir, "Steel.bmp"))
    save_p8(make_roof_under(P["steel_color"]), os.path.join(tex_dir, "RoofUnder.bmp"))
    save_p8(make_flat((200, 202, 206), 4, 64, 4.0), os.path.join(tex_dir, "RoofTop.bmp"))
    save_p8(make_fascia(), os.path.join(tex_dir, "Fascia.bmp"), dither=False)
    save_p8(make_flat((40, 44, 40), 6, 128, 8.0), os.path.join(tex_dir, "Ground.bmp"))
    save_p8(make_post_tex(), os.path.join(tex_dir, "GoalPost.bmp"), dither=False)
    save_p8(make_net_tex(), os.path.join(tex_dir, "GoalNet.bmp"), dither=False)
    make_skybox_faces(tex_dir)


# ---- geometry ---------------------------------------------------------------------------------------------------
CONC = t3d.Tex("Concrete", scale=2.0)
DARK = t3d.Tex("DarkWall", scale=2.0)
STEEL = t3d.Tex("Steel", scale=1.0)
ROOF_UNDER = t3d.Tex("RoofUnder", scale=2.0)
ROOF_TOP = t3d.Tex("RoofTop", scale=4.0)
FASCIA = t3d.Tex("Fascia", scale=1.0, vtop=ROOF_FRONT_Z + ROOF_T, flags=t3d.PF_UNLIT)


def crowd_tex(name, udir, vdir):
    return t3d.Tex(name, scale=UPP, udir=udir, vdir=vdir)


def extrude(m, profile, side, axis, a0, a1, face_tex):
    """profile: [(r, z)] polygon in a stand's cross-section (r = distance from the centre line along the stand
    normal); side +-1; axis 'y' = side stand (r -> Y, spans X a0..a1), 'x' = end stand (r -> X, spans Y a0..a1).
    face_tex(i) -> Tex for the face along profile edge i (or None for concrete)."""
    def V(r, z, a):
        return (a, side * r, z) if axis == "y" else (side * r, a, z)
    faces = []
    n = len(profile)
    for i in range(n):
        (r0, z0), (r1, z1) = profile[i], profile[(i + 1) % n]
        faces.append(([V(r0, z0, a0), V(r1, z1, a0), V(r1, z1, a1), V(r0, z0, a1)], face_tex(i) or CONC))
    faces.append(([V(r, z, a0) for r, z in profile], CONC))
    faces.append(([V(r, z, a1) for r, z in profile], CONC))
    m.convex("CSG_Add", faces)


def slope_dirs(side, axis, r0, z0, r1, z1):
    """udir (viewer's right, seen from the pitch) and vdir (down the slope, toward the pitch) of a tier."""
    ln = math.hypot(r1 - r0, z1 - z0)
    dr, dz = (r0 - r1) / ln, (z0 - z1) / ln
    if axis == "y":
        return (side, 0, 0), (0, side * dr, dz)
    return (0, -side, 0), (side * dr, 0, dz)


def box_face_key(axis, side):
    """The face of a box that looks back at the pitch."""
    if axis == "y":
        return "n" if side < 0 else "s"
    return "e" if side < 0 else "w"


def two_tier(m, side, axis, F, a0, a1, crowd_names, ring_tex):
    T = TWO_TIER
    low = [(F, 0), (F, 70), (F + T["low_run"], T["low_top"]), (F + T["low_run"], 0)]
    ud, vd = slope_dirs(side, axis, F, 70, F + T["low_run"], T["low_top"])
    extrude(m, low, side, axis, a0, a1, lambda i: crowd_tex(crowd_names[0], ud, vd) if i == 1 else (DARK if i == 0 else None))
    lo, hi = sorted((side * (F + T["bal_r0"]), side * (F + T["low_run"])))
    key = box_face_key(axis, side)
    if axis == "y":
        m.box("CSG_Add", (a0, lo, T["bal_z0"]), (a1, hi, T["bal_z1"]), {key: ring_tex, "all": CONC})
    else:
        m.box("CSG_Add", (lo, a0, T["bal_z0"]), (hi, a1, T["bal_z1"]), {key: ring_tex, "all": CONC})
    up = [(F + T["up_r0"], T["up_z0"]), (F + T["up_r0"], T["bal_z1"]), (F + T["up_run"], T["up_top"]), (F + T["up_run"], T["up_z0"])]
    ud, vd = slope_dirs(side, axis, F + T["up_r0"], T["bal_z1"], F + T["up_run"], T["up_top"])
    extrude(m, up, side, axis, a0, a1, lambda i: crowd_tex(crowd_names[1], ud, vd) if i == 1 else None)
    return F + T["up_run"], T["back_z"]


def terrace(m, side, axis, F, a0, a1, crowd_name):
    T = TERRACE
    prof = [(F, 0), (F, 60), (F + T["run"], T["top"]), (F + T["run"], 0)]
    ud, vd = slope_dirs(side, axis, F, 60, F + T["run"], T["top"])
    extrude(m, prof, side, axis, a0, a1, lambda i: crowd_tex(crowd_name, ud, vd) if i == 1 else (DARK if i == 0 else None))
    return F + T["run"], T["back_z"]


def slab(m, a, b, width, thick, tex):
    ax, ay, az = a
    bx, by, bz = b
    dx, dy = bx - ax, by - ay
    ln = math.hypot(dx, dy)
    px, py = -dy / ln * width / 2.0, dx / ln * width / 2.0
    top = [(ax + px, ay + py, az), (bx + px, by + py, bz), (bx - px, by - py, bz), (ax - px, ay - py, az)]
    bot = [(x, y, z - thick) for (x, y, z) in top]
    faces = [(top, tex), (bot[::-1], tex)]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(([top[i], top[j], bot[j], bot[i]], tex))
    m.convex("CSG_Add", faces)


def roof(m, side, axis, r_front, r_back, a0, a1):
    """Sloping roof slab over a stand: floodlight fascia on the front edge, steel-and-panel underside."""
    def V(r, z, a):
        return (a, side * r, z) if axis == "y" else (side * r, a, z)
    zf, zb = ROOF_FRONT_Z, ROOF_BACK_Z
    pts = [(r_front, zf), (r_back, zb), (r_back, zb + ROOF_T), (r_front, zf + ROOF_T)]
    texs = [ROOF_UNDER, CONC, ROOF_TOP, FASCIA]
    faces = []
    for i in range(4):
        (r0, z0), (r1, z1) = pts[i], pts[(i + 1) % 4]
        faces.append(([V(r0, z0, a0), V(r1, z1, a0), V(r1, z1, a1), V(r0, z0, a1)], texs[i]))
    faces.append(([V(r, z, a0) for r, z in pts], CONC))
    faces.append(([V(r, z, a1) for r, z in pts], CONC))
    m.convex("CSG_Add", faces)


def corner(m, sx, sy, xo, yo, z_out, crowd_name):
    """Fill a corner with two triangular single-tier wedges meeting along the diagonal."""
    p0 = (sx * END_F, sy * SIDE_F, 60.0)
    a = [p0, (sx * END_F, sy * yo, z_out), (sx * xo, sy * yo, z_out)]          # rises with |Y|
    b = [p0, (sx * xo, sy * SIDE_F, z_out), (sx * xo, sy * yo, z_out)]        # rises with |X|
    for tri, kind in ((a, "y"), (b, "x")):
        if kind == "y":
            ud, vd = slope_dirs(sy, "y", SIDE_F, 60, yo, z_out)
        else:
            ud, vd = slope_dirs(sx, "x", END_F, 60, xo, z_out)
        top = crowd_tex(crowd_name, ud, vd)
        bot = [(x, y, 0.0) for (x, y, _) in tri]
        faces = [(tri, top), (bot, CONC)]
        for i in range(3):
            j = (i + 1) % 3
            faces.append(([tri[i], tri[j], bot[j], bot[i]], DARK))
        m.convex("CSG_Add", faces)


def add_goal(m, side):
    gx = side * PITCH_HALF_X
    back_x = gx + side * GOAL_DEPTH
    post_t = 12.0
    net_flags = t3d.PF_TRANSLUCENT | t3d.PF_TWOSIDED | t3d.PF_NOTSOLID
    for sy in (-1, 1):
        py0 = sy * GOAL_HALF_Y if sy > 0 else sy * GOAL_HALF_Y - post_t
        m.box("CSG_Add", (gx - post_t / 2, py0, 0), (gx + post_t / 2, py0 + post_t, GOAL_HEIGHT + post_t), "GoalPost")
    m.box("CSG_Add", (gx - post_t / 2, -GOAL_HALF_Y - post_t, GOAL_HEIGHT),
          (gx + post_t / 2, GOAL_HALF_Y + post_t, GOAL_HEIGHT + post_t), "GoalPost")
    for sy in (-1, 1):
        py0 = sy * GOAL_HALF_Y if sy > 0 else sy * GOAL_HALF_Y - 8.0
        m.box("CSG_Add", (back_x - 4, py0, 0), (back_x + 4, py0 + 8.0, GOAL_HEIGHT - 6), "GoalPost")
    nx_front, nx_back = gx + side * 8.0, back_x - side * 6.0
    ny, nz = GOAL_HALF_Y + 4.0, GOAL_HEIGHT - 2.0
    net = t3d.Tex("GoalNet", scale=0.65, flags=net_flags)
    lo, hi = min(nx_front, nx_back), max(nx_front, nx_back)
    m.sheet([(nx_back, -ny, 4), (nx_back, ny, 4), (nx_back, ny, nz), (nx_back, -ny, nz)], net, net_flags)
    m.sheet([(lo, -ny, nz), (hi, -ny, nz), (hi, ny, nz), (lo, ny, nz)], net, net_flags)
    for sy in (-1, 1):
        m.sheet([(lo, sy * ny, 4), (hi, sy * ny, 4), (hi, sy * ny, nz), (lo, sy * ny, nz)], net, net_flags)


def pylon(m, x, y, h, roof_points):
    """Lattice pylon: four legs with ring braces, plus stay cables down to the roof front."""
    half = 110.0
    for dx in (-1, 1):
        for dy in (-1, 1):
            cx, cy = x + dx * half, y + dy * half
            m.box("CSG_Add", (cx - 22, cy - 22, -64), (cx + 22, cy + 22, h), STEEL)
    for z in range(250, int(h), 300):
        m.box("CSG_Add", (x - half - 10, y - half - 10, z), (x + half + 10, y + half + 10, z + 16), STEEL)
    m.box("CSG_Add", (x - half - 20, y - half - 20, h), (x + half + 20, y + half + 20, h + 40), STEEL)
    for (rx, ry, rz) in roof_points:
        slab(m, (x, y, h - 20), (rx, ry, rz + ROOF_T), 10, 10, STEEL)


def build(P, out_t3d, out_shots):
    m = t3d.Map(P.get("title", "Shock Soccer Stadium"), "UT99 AI Toolkit", ideal="22")
    backdrop = t3d.Tex("SkyN", flags=t3d.PF_FAKEBACKDROP)
    m.box("CSG_Subtract", (-SKY_X, -SKY_Y, -64), (SKY_X, SKY_Y, SKY_Z),
          {"top": backdrop, "sides": backdrop, "bottom": t3d.Tex("Ground", scale=4.0)})

    # grass (with the painted pitch) right up to the stands
    nx, ny = int(2 * GRASS_X / GTILE), int(2 * GRASS_Y / GTILE)
    for j in range(ny):
        for i in range(nx):
            x0, y0 = -GRASS_X + i * GTILE, -GRASS_Y + j * GTILE
            top = t3d.Tex(f"Grass{i}{j}", udir=(1, 0, 0), vdir=(0, 1, 0), fit=GTILE_PX, fitv=GTILE_PX)
            m.box("CSG_Add", (x0, y0, -64), (x0 + GTILE, y0 + GTILE, 0), {"top": top, "all": CONC})

    ends = P.get("ends", {"pos": "two_tier", "neg": "two_tier"})
    ring = t3d.Tex("LedRing", scale=(TWO_TIER["bal_z1"] - TWO_TIER["bal_z0"]) / 128.0, vtop=TWO_TIER["bal_z1"], flags=t3d.PF_UNLIT)
    away_c = P.get("away_corner")

    # side stands (span X between the end stand fronts)
    side_back = {}
    for s in (-1, 1):
        names = ("CrowdHome0", "CrowdHome1") if s > 0 else ("CrowdHome2", "CrowdHome0")
        r_back, z_back = two_tier(m, s, "y", SIDE_F, -END_F, END_F, names, ring)
        side_back[s] = r_back
    # end stands (span Y between the side stand fronts)
    end_back = {}
    for e in (-1, 1):
        kind = ends["pos" if e > 0 else "neg"]
        if kind == "terrace":
            r_back, _ = terrace(m, e, "x", END_F, -SIDE_F, SIDE_F, "CrowdTerrace0")
        else:
            r_back, _ = two_tier(m, e, "x", END_F, -SIDE_F, SIDE_F, ("CrowdHome1", "CrowdHome2"), ring)
        end_back[e] = r_back
    # corners
    yo = side_back[1]
    for sx in (-1, 1):
        for sy in (-1, 1):
            name = "CrowdAway" if away_c and [sx, sy] == list(away_c) else ("CrowdTerrace1" if ends["pos" if sx > 0 else "neg"] == "terrace" else "CrowdHome1")
            corner(m, sx, sy, end_back[sx], yo, TWO_TIER["up_top"], name)
    # back walls closing the bowl
    xb = max(end_back.values())
    for s in (-1, 1):
        y0, y1 = sorted((s * yo, s * (yo + 60)))
        m.box("CSG_Add", (-xb - 60, y0, -64), (xb + 60, y1, TWO_TIER["back_z"] + 120), CONC)
    for e in (-1, 1):
        x0, x1 = sorted((e * end_back[e], e * (end_back[e] + 60)))
        m.box("CSG_Add", (x0, -yo, -64), (x1, yo, TERRACE["back_z"] + 60), CONC)
    # roofs: sides run the full length (corners included), ends between them
    for s in (-1, 1):
        roof(m, s, "y", SIDE_F + 40, yo + 60, -xb - 60, xb + 60)
    for e in (-1, 1):
        roof(m, e, "x", END_F + 40, end_back[e] + 60, -SIDE_F - 40, SIDE_F + 40)

    # LED boards around the pitch
    nb = len(P["boards"])
    k = 0
    for s in (-1, 1):
        key = box_face_key("y", s)
        for x in np.arange(-1950.0, 1950.0, 650.0):
            y0, y1 = sorted((s * BOARD_Y, s * (BOARD_Y + 10)))
            tex = t3d.Tex(f"Board{k % nb}", fit=1024, fitv=64, flags=t3d.PF_UNLIT)
            m.box("CSG_Add", (x, y0, 0), (x + 650.0, y1, BOARD_H), {key: tex, "all": DARK})
            k += 1
    for e in (-1, 1):
        key = box_face_key("x", e)
        for y in (-1300.0, -650.0, 0.0, 650.0):
            x0, x1 = sorted((e * BOARD_X, e * (BOARD_X + 10)))
            tex = t3d.Tex(f"Board{k % nb}", fit=1024, fitv=64, flags=t3d.PF_UNLIT)
            m.box("CSG_Add", (x0, y, 0), (x1, y + 650.0, BOARD_H), {key: tex, "all": DARK})
            k += 1
    # banner along the front of one end (the terrace, if there is one)
    if P.get("banner"):
        e = 1 if ends.get("pos") == "terrace" else -1
        x0, x1 = sorted((e * (END_F - 12), e * END_F))
        key = box_face_key("x", e)
        m.box("CSG_Add", (x0, -900, 4), (x1, 900, 58), {key: t3d.Tex("Banner", fit=2048, fitv=64, flags=t3d.PF_UNLIT), "all": DARK})

    # pylons outside the long sides, stays down to the roof front
    if P.get("pylons"):
        for s in (-1, 1):
            for x in P.get("pylon_x", [-3000, -1100, 1100, 3000]):
                py = s * (yo + 330)
                pts = [(x - 260, s * (SIDE_F + 60), ROOF_FRONT_Z), (x + 260, s * (SIDE_F + 60), ROOF_FRONT_Z)]
                pylon(m, x, py, P.get("pylon_h", 2500.0), pts)

    add_goal(m, -1)
    add_goal(m, 1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            fx, fy = sx * (PITCH_HALF_X + 10), sy * (PITCH_HALF_Y + 10)
            m.box("CSG_Add", (fx - 3, fy - 3, 0), (fx + 3, fy + 3, 60), STEEL)

    # light: floodlight spill from the roof ring onto the pitch, fill under the roofs, a soft night ambient
    for x in range(-1800, 1801, 450):
        for s in (-1, 1):
            m.light((x, s * 1250, 1120), bright=150, hue=30, sat=245, radius=66)
    for y in (-900, 0, 900):
        for e in (-1, 1):
            m.light((e * 1980, y, 1120), bright=140, hue=30, sat=245, radius=62)
    for x in (-1200, 0, 1200):
        for y in (-500, 500):
            m.light((x, y, 1150), bright=110, hue=30, sat=250, radius=60)
    for s in (-1, 1):
        for x in range(-3400, 3401, 600):
            m.light((x, s * (SIDE_F + 760), 920), bright=120, hue=30, sat=230, radius=30)
    for e in (-1, 1):
        for y in range(-2600, 2601, 650):
            m.light((e * (END_F + 760), y, 920), bright=120, hue=30, sat=230, radius=30)
    if P.get("pylons"):
        for s in (-1, 1):
            for x in P.get("pylon_x", [-3000, -1100, 1100, 3000]):
                m.light((x, s * (yo + 330), 1700), bright=170, hue=30, sat=200, radius=40)
                m.light((x, s * (yo + 330), 2700), bright=150, hue=30, sat=200, radius=30)
    m.actor("ZoneInfo", (0, 0, 300), ZoneName='"%s"' % P.get("zone_name", "Stadium"),
            AmbientBrightness=P.get("ambient", 14), AmbientHue=150, AmbientSaturation=230)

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

    formation = [(-1680, 0), (-1250, -760), (-1300, -260), (-1300, 260), (-1250, 760),
                 (-740, -520), (-820, 0), (-740, 520), (-280, -680), (-180, 0), (-280, 680)]
    for (fx, fy) in formation:
        m.actor("PlayerStart", (fx, fy, 44), (0, 0, 0), TeamNumber=0)
    for (fx, fy) in formation:
        m.actor("PlayerStart", (-fx, -fy, 44), (0, 32768, 0), TeamNumber=1)
    for px in range(-1600, 1601, 400):
        for py in range(-800, 801, 400):
            m.actor("PathNode", (px, py, 44))
    m.camera((0, 1620, 710), (0, -60, 40))
    m.camera((-2100, 0, 280), (0, 0, 60))

    n_brushes, n_actors = m.write(out_t3d)
    shots = [
        {"name": "tv_main", "p": [0, 1620, 710], "at": [0, -60, 40], "fov": 78},
        {"name": "wide", "p": [0, 1860, 980], "at": [0, -140, 20], "fov": 100},
        {"name": "behind_goal", "p": [-2140, 0, 275], "at": [-600, 0, 60], "fov": 80},
        {"name": "end_pos", "p": [-600, 300, 160], "at": [3000, 0, 700], "fov": 80},
        {"name": "far_stand_up", "p": [600, 900, 90], "at": [-400, -2600, 1500], "fov": 90},
        {"name": "corner", "p": [1500, 1000, 200], "at": [-1800, -1600, 600], "fov": 85},
    ]
    with open(out_shots, "w") as f:
        json.dump(shots, f, indent=1)
    print(f"Wrote {out_t3d}: {n_brushes} brushes, {n_actors} actors")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as f:
        preset = json.load(f)
    work = sys.argv[2] if len(sys.argv) > 2 else os.path.join(REPO_ROOT, "runtime", "stadium_" + preset["map"].lower())
    os.makedirs(work, exist_ok=True)
    build_textures(os.path.join(work, "textures"), preset)
    build(preset, os.path.join(work, preset["map"] + ".t3d"), os.path.join(work, preset["map"] + ".shots.json"))
