"""Generate SOC-Deck16Stadium: the UTSoccer pitch inside a hall built the way DM-Deck16][ is built.

What makes it read as Deck16][ (measured from the stock map, see docs/SOCCER.md):
  - Deck16's own stock textures in the roles the stock map uses them: rClfFlr9x floors, rClfWl5x / rClfWl1a lower
    wall bands under rClfTrm3 trim, rClfWl2 panel walls, rClfWl3 upper walls, rClfClg2 ceiling with rows of
    rClfLit2x light strips, rClfWl7 vent columns, rClfBox2 / rClfBoxX crates, dSlimeBs slime walls and the
    animated HubEffects.Goop3 slime.
  - The pitch surface IS the Deck16 floor: the rClfFlr9x tile from your own UT install, tiled at its native scale,
    with worn paint lines on top (custom textures, built from assets/ut/textures).
  - Slime channels along both touchlines that light the walls green from below, inward-leaning upper walls,
    sloping catwalk bridges above the far stand, crate stacks, and the red / blue team bands of the stock
    rclfwl4 wall behind each goal.
  - Lighting like the stock map: many small near-white lights plus green slime glow and amber accents, instead of
    a few huge floodlights.

The pitch keeps the shared UTSoccer contract: floor Z = 0, X in [-1800, 1800], Y in [-1150, 1150], goals at
X = +-1800, Y in [-210, 210], Z in [0, 155].

Needs the extracted UT textures (python tools/blender/extract_assets.py) for the floor tile.

Usage:
  python tools/soccer/gen_deck16_stadium.py [work_dir]
Then build with (UT closed):
  tools/mapgen/Build-Map.ps1 -T3D <work_dir>/SOC-Deck16Stadium.t3d -Map SOC-Deck16Stadium
      -TexturePackages UTtech2,UTtech3,DecayedS,HubEffects -CustomTextures <work_dir>/textures
"""
import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "mapgen"))
sys.path.insert(0, os.path.join(REPO_ROOT, "tools", "soccer"))
import t3d  # noqa: E402
from gen_pitch_arena import (  # noqa: E402
    GOAL_DEPTH,
    GOAL_HALF_Y,
    GOAL_HEIGHT,
    PITCH_HALF_X,
    PITCH_HALF_Y,
    make_net_tex,
    make_post_tex,
    save_p8,
)

TEXTURE_PACKAGES = "UTtech2,UTtech3,DecayedS,HubEffects"

# ---- layout (Unreal units) ---------------------------------------------------------------------------------------
DECK_X = 1950.0      # painted floor (pitch + run-off), split into 3 x 2 texture tiles of 1300 uu
DECK_Y = 1300.0
TILE = 1300.0
TILE_PX = 1024
CURB_Y = 1330.0      # trim curb between run-off and slime channel
SLIME_Y = 1600.0     # outer edge of the slime channels along both touchlines
HALL_X = 2440.0      # inner face of the end walls
HALL_Y = 2300.0      # inner face of the side walls
FLOOR_Z = -200.0     # bottom of the hall (under the deck / slime)
SLIME_TOP = -96.0
CEIL_Z = 1500.0
SLANT_Z = 900.0      # upper walls lean inward from here to the ceiling
SLANT_IN = 340.0
TERRACE = [(1600.0, 128.0), (1820.0, 288.0), (2040.0, 448.0)]   # (front edge |Y|, top Z) of the stand steps
END_STEP_X = 2240.0  # platform behind each goal
END_STEP_Z = 96.0


def floor_tile_source():
    p = os.path.join(REPO_ROOT, "assets", "ut", "textures", "UTtech2", "Floor.rClfFlr9x.bmp")
    if not os.path.isfile(p):
        sys.exit("Missing %s: run python tools/blender/extract_assets.py first (it reads your UT install)." % p)
    return Image.open(p).convert("RGB")


def make_pitch_canvas():
    """World-space floor X [-DECK_X, DECK_X] x Y [-DECK_Y, DECK_Y]: tiled Deck16 floor plates + worn paint lines.
    Image x = world X, image y = world Y (top row = -DECK_Y)."""
    upp = TILE / TILE_PX                       # world units per pixel
    w = int(round(2 * DECK_X / upp))
    h = int(round(2 * DECK_Y / upp))
    src = floor_tile_source()
    tile_px = int(round(256 / upp))            # rClfFlr9x at its native 1 uu per texel, like the stock map
    tile = src.resize((tile_px, tile_px), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h))
    # align the tile grid to the world origin, as UnrealEd's world-aligned floors are
    ox = int(round((DECK_X % 256) / upp))
    oy = int(round((DECK_Y % 256) / upp))
    for ty in range(-1, h // tile_px + 2):
        for tx in range(-1, w // tile_px + 2):
            canvas.paste(tile, (tx * tile_px + ox - tile_px, ty * tile_px + oy - tile_px))
    arr = np.asarray(canvas).astype(np.float32)
    # a little grime between the boxes and a soft darkening toward the run-off
    rng = np.random.default_rng(1616)
    yy, xx = np.mgrid[0:h, 0:w]
    wx = xx * upp - DECK_X
    wy = yy * upp - DECK_Y
    out = np.clip(np.maximum(np.abs(wx) - PITCH_HALF_X, np.abs(wy) - PITCH_HALF_Y) / 150.0, 0.0, 1.0)
    arr *= (1.0 - 0.18 * out)[..., None]
    arr += rng.normal(0.0, 2.0, arr.shape[:2])[..., None]
    base = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # paint layer (white with a little warmth), worn by noise
    paint = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(paint)
    lw = max(3, int(round(10.0 / upp)))

    def P(x, y):
        return ((x + DECK_X) / upp, (y + DECK_Y) / upp)

    def seg(a, b):
        d.line([P(*a), P(*b)], fill=255, width=lw)

    def arc(cx, cy, r, a0, a1, n=96, clip=None):
        pts = []
        for k in range(n + 1):
            a = a0 + (a1 - a0) * k / n
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            if clip is None or clip(x, y):
                pts.append(P(x, y))
            elif len(pts) > 1:
                d.line(pts, fill=255, width=lw)
                pts = []
        if len(pts) > 1:
            d.line(pts, fill=255, width=lw)

    X, Y = PITCH_HALF_X, PITCH_HALF_Y
    seg((-X, -Y), (X, -Y))
    seg((-X, Y), (X, Y))
    seg((-X, -Y), (-X, Y))
    seg((X, -Y), (X, Y))
    seg((0, -Y), (0, Y))
    arc(0, 0, 320, 0, 2 * math.pi, 160)
    for s in (-1, 1):
        gx = s * X
        pb = gx - s * 540
        seg((gx, -600), (pb, -600))
        seg((gx, 600), (pb, 600))
        seg((pb, -600), (pb, 600))
        gb = gx - s * 200
        seg((gx, -310), (gb, -310))
        seg((gx, 310), (gb, 310))
        seg((gb, -310), (gb, 310))
        ps = gx - s * 360
        r = 14.0 / upp
        cx, cy = P(ps, 0)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
        arc(ps, 0, 290, -math.pi, math.pi, 120, clip=lambda x, y, pb=pb, s=s: (x - pb) * -s > 0)
        for sy in (-1, 1):   # corner arcs
            a0 = math.atan2(-sy, -s)
            arc(gx, sy * Y, 60, a0 - math.pi / 4, a0 + math.pi / 4, 16)
    r = 14.0 / upp
    cx, cy = P(0, 0)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)

    wear = rng.random((h, w)).astype(np.float32)
    wear = np.asarray(Image.fromarray((wear * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.2)),
                      dtype=np.float32) / 255.0
    a = np.asarray(paint.filter(ImageFilter.GaussianBlur(0.8)), dtype=np.float32) / 255.0
    a *= np.clip(0.55 + (wear - 0.5) * 3.0, 0.35, 0.95)
    col = np.array([226, 222, 204], dtype=np.float32)
    b = np.asarray(base, dtype=np.float32)
    b = b * (1 - a[..., None]) + col * a[..., None]
    return Image.fromarray(np.clip(b, 0, 255).astype(np.uint8))


def build_custom_textures(tex_dir):
    os.makedirs(tex_dir, exist_ok=True)
    for f in os.listdir(tex_dir):
        if f.lower().endswith(".bmp"):
            os.remove(os.path.join(tex_dir, f))
    canvas = make_pitch_canvas()
    nx, ny = int(2 * DECK_X / TILE), int(2 * DECK_Y / TILE)
    for j in range(ny):
        for i in range(nx):
            crop = canvas.crop((i * TILE_PX, j * TILE_PX, (i + 1) * TILE_PX, (j + 1) * TILE_PX))
            save_p8(crop, os.path.join(tex_dir, f"Deck16Pitch{i}{j}.bmp"), dither=True)
    save_p8(make_post_tex(), os.path.join(tex_dir, "GoalPost.bmp"), dither=False)
    save_p8(make_net_tex(), os.path.join(tex_dir, "GoalNet.bmp"), dither=False)
    canvas.resize((canvas.width // 4, canvas.height // 4)).save(os.path.join(os.path.dirname(tex_dir), "pitch_preview.png"))


# ---- textures --------------------------------------------------------------------------------------------------
FLOOR = t3d.Tex("rClfFlr9x")
BASE = t3d.Tex("rClfBsB2")
WALL = t3d.Tex("rClfWl2")
WALL_LOW = t3d.Tex("rClfWl5x", vtop=256.0)
WALL_UP = t3d.Tex("rClfWl3", scale=2.0)
WALL_PANEL = t3d.Tex("rClfWl1a")
VENT = t3d.Tex("rClfWl7")
TRIM = t3d.Tex("rClfTrm3")
CEIL = t3d.Tex("rClfClg2", scale=2.0)
CEIL_BASE = t3d.Tex("dClgBas2")
SLIMEWALL = t3d.Tex("dSlimeBs", scale=4.0)
SLIME = t3d.Tex("Goop3", scale=2.0)
STRIP = t3d.Tex("rClfLit2x", fit=64, fitv=128, flags=t3d.PF_UNLIT)
ROUND_LAMP = t3d.Tex("rnd_lite2", fit=64, fitv=64, flags=t3d.PF_UNLIT)
SCREEN = t3d.Tex("ralScrn1", fit=256, fitv=128, flags=t3d.PF_UNLIT)
CRATE = t3d.Tex("rClfBox2", fit=256, fitv=256)
CRATE_X = t3d.Tex("rClfBoxX", fit=256, fitv=256)
BAND_RED = t3d.Tex("rclfwl4-RED", vtop=END_STEP_Z + 256.0)
BAND_BLU = t3d.Tex("rclfwl4-BLU", vtop=END_STEP_Z + 256.0)


def side_box(m, s, y0, y1, x0, x1, z0, z1, tex):
    """Box mirrored onto side s (-1 = far / -Y side, +1 = near / +Y side) from |Y| range y0..y1."""
    m.box("CSG_Add", (x0, s * y0, z0), (x1, s * y1, z1), tex)


def crate(m, x, y, z, size=128.0, kind=0):
    h = size / 2.0
    m.box("CSG_Add", (x - h, y - h, z), (x + h, y + h, z + size), CRATE if kind == 0 else CRATE_X)


def slab(m, a, b, width, thick, tex):
    """Sloping catwalk slab from point a to point b (centre line), `width` across, `thick` deep."""
    ax, ay, az = a
    bx, by, bz = b
    dx, dy = bx - ax, by - ay
    ln = math.hypot(dx, dy)
    px, py = -dy / ln * width / 2.0, dx / ln * width / 2.0
    top = [(ax + px, ay + py, az), (bx + px, by + py, bz), (bx - px, by - py, bz), (ax - px, ay - py, az)]
    bot = [(x, y, z - thick) for (x, y, z) in top]
    faces = [(top, tex["top"]), (bot[::-1], tex["bottom"])]
    for i in range(4):
        j = (i + 1) % 4
        faces.append(([top[i], top[j], bot[j], bot[i]], tex["sides"]))
    m.convex("CSG_Add", faces)


def add_goal(m, side):
    """Posts, crossbar, rear stanchions and translucent nets (same footprint as the other SOC maps)."""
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
        m.box("CSG_Add", (back_x - 4, py0, 0), (back_x + 4, py0 + 8.0, GOAL_HEIGHT - 6), TRIM)
    nx_front = gx + side * 8.0
    nx_back = back_x - side * 6.0
    ny = GOAL_HALF_Y + 4.0
    nz = GOAL_HEIGHT - 2.0
    net = t3d.Tex("GoalNet", scale=0.65, flags=net_flags)
    lo, hi = min(nx_front, nx_back), max(nx_front, nx_back)
    m.sheet([(nx_back, -ny, 4), (nx_back, ny, 4), (nx_back, ny, nz), (nx_back, -ny, nz)], net, net_flags)
    m.sheet([(lo, -ny, nz), (hi, -ny, nz), (hi, ny, nz), (lo, ny, nz)], net, net_flags)
    for sy in (-1, 1):
        m.sheet([(lo, sy * ny, 4), (hi, sy * ny, 4), (hi, sy * ny, nz), (lo, sy * ny, nz)], net, net_flags)


def build(out_t3d, out_shots):
    m = t3d.Map("Deck 16 Shock Soccer", "UT99 AI Toolkit", ideal="22")

    # 1. the hall
    m.box("CSG_Subtract", (-HALL_X, -HALL_Y, FLOOR_Z), (HALL_X, HALL_Y, CEIL_Z),
          {"top": CEIL, "bottom": BASE, "all": WALL})

    # 2. the deck: Deck16 floor tiles with the painted pitch, plus plain run-off behind the goals
    nx, ny = int(2 * DECK_X / TILE), int(2 * DECK_Y / TILE)
    for j in range(ny):
        for i in range(nx):
            x0, y0 = -DECK_X + i * TILE, -DECK_Y + j * TILE
            top = t3d.Tex(f"Deck16Pitch{i}{j}", udir=(1, 0, 0), vdir=(0, 1, 0), fit=TILE_PX, fitv=TILE_PX)
            m.box("CSG_Add", (x0, y0, FLOOR_Z), (x0 + TILE, y0 + TILE, 0), {"top": top, "all": SLIMEWALL})
    for s in (-1, 1):
        xa, xb = sorted((s * DECK_X, s * HALL_X))
        m.box("CSG_Add", (xa, -SLIME_Y, FLOOR_Z), (xb, SLIME_Y, 0), {"top": FLOOR, "all": SLIMEWALL})
        # trim curb along the touchline edge, then the slime channel
        ya, yb = sorted((s * DECK_Y, s * CURB_Y))
        m.box("CSG_Add", (-DECK_X, ya, FLOOR_Z), (DECK_X, yb, 14), {"top": TRIM, "all": SLIMEWALL})
        ya, yb = sorted((s * CURB_Y, s * SLIME_Y))
        m.box("CSG_Add", (-DECK_X, ya, FLOOR_Z), (DECK_X, yb, SLIME_TOP), {"top": SLIME, "all": SLIMEWALL})
        # channel crossings at the ends, like the Deck16 bridges over the slime
        for x in (-1600.0, 1600.0):
            m.box("CSG_Add", (x - 96, ya, -24), (x + 96, yb, 0), {"top": FLOOR, "all": BASE})

    # 3. the stands: three steps on each long side (Deck16 base/wall bands, trim edges, railings)
    for s in (-1, 1):
        prev_z = 0.0
        for k, (y_front, z_top) in enumerate(TERRACE):
            front = {"n" if s < 0 else "s": (WALL_LOW if k == 0 else WALL_PANEL), "top": FLOOR, "all": BASE}
            if k == 0:
                front["n" if s < 0 else "s"] = SLIMEWALL
            side_box(m, s, y_front, HALL_Y, -HALL_X, HALL_X, FLOOR_Z if k == 0 else prev_z, z_top, front)
            side_box(m, s, y_front - 6, y_front + 18, -HALL_X, HALL_X, z_top, z_top + 10, TRIM)
            prev_z = z_top
        # railing on the top gallery
        y_rail = TERRACE[-1][0] + 24
        side_box(m, s, y_rail, y_rail + 10, -HALL_X, HALL_X, TERRACE[-1][1] + 10, TERRACE[-1][1] + 56, TRIM)
        # vent columns on the back wall, between them the stock lower wall band
        for x in range(-2000, 2001, 500):
            side_box(m, s, HALL_Y - 64, HALL_Y, x - 64, x + 64, TERRACE[-1][1], SLANT_Z, VENT)
        # inward-leaning upper wall (triangular prism along X)
        yw = s * HALL_Y
        yi = s * (HALL_Y - SLANT_IN)
        faces = [
            ([(-HALL_X, yw, SLANT_Z), (HALL_X, yw, SLANT_Z), (HALL_X, yi, CEIL_Z), (-HALL_X, yi, CEIL_Z)], WALL_UP),
            ([(-HALL_X, yw, SLANT_Z), (-HALL_X, yw, CEIL_Z), (HALL_X, yw, CEIL_Z), (HALL_X, yw, SLANT_Z)], WALL),
            ([(-HALL_X, yw, CEIL_Z), (-HALL_X, yi, CEIL_Z), (HALL_X, yi, CEIL_Z), (HALL_X, yw, CEIL_Z)], CEIL),
            ([(-HALL_X, yw, SLANT_Z), (-HALL_X, yi, CEIL_Z), (-HALL_X, yw, CEIL_Z)], WALL),
            ([(HALL_X, yw, SLANT_Z), (HALL_X, yw, CEIL_Z), (HALL_X, yi, CEIL_Z)], WALL),
        ]
        m.convex("CSG_Add", faces)
        # trim band where the wall starts to lean
        side_box(m, s, HALL_Y - 24, HALL_Y, -HALL_X, HALL_X, SLANT_Z - 24, SLANT_Z, TRIM)

    # 4. the far stand (-Y, the TV backdrop): sloping catwalk bridges meeting at a landing, like the hall bridges
    land_y = -(HALL_Y - 150)
    m.box("CSG_Add", (-220, land_y - 90, 840), (220, land_y + 90, 864), {"top": FLOOR, "all": BASE})
    for s in (-1, 1):
        slab(m, (s * 2100, land_y, TERRACE[-1][1] + 10), (s * 220, land_y, 864), 150, 24,
             {"top": FLOOR, "bottom": BASE, "sides": TRIM})
        for x in (s * 1500, s * 900):   # bridge supports
            t = (abs(x) - 220) / (2100 - 220)
            z = 864 + (TERRACE[-1][1] + 10 - 864) * t
            m.box("CSG_Add", (x - 24, land_y - 24, TERRACE[-1][1]), (x + 24, land_y + 24, z - 24), VENT)
    # the big screen above the landing
    m.box("CSG_Add", (-260, -HALL_Y + 4, 930), (260, -HALL_Y + 20, 1190), {"n": SCREEN, "all": BASE})
    m.box("CSG_Add", (-276, -HALL_Y, 914), (276, -HALL_Y + 4, 1206), TRIM)

    # 5. ends: platform behind each goal, team band of the stock rclfwl4 wall, leaning upper wall, screens
    for s in (-1, 1):
        band = BAND_RED if s < 0 else BAND_BLU
        face = "e" if s < 0 else "w"
        xa, xb = sorted((s * END_STEP_X, s * HALL_X))
        m.box("CSG_Add", (xa, -TERRACE[0][0], 0), (xb, TERRACE[0][0], END_STEP_Z),
              {"top": FLOOR, face: WALL_LOW, "all": BASE})
        m.box("CSG_Add", (xa, -TERRACE[0][0], END_STEP_Z), (xb, TERRACE[0][0], END_STEP_Z + 10), TRIM)
        xa, xb = sorted((s * (HALL_X - 16), s * HALL_X))
        m.box("CSG_Add", (xa, -1200, END_STEP_Z + 10), (xb, 1200, END_STEP_Z + 266), {face: band, "all": BASE})
        m.box("CSG_Add", (xa, -1200, END_STEP_Z + 266), (xb, 1200, END_STEP_Z + 290), TRIM)
        xw, xi = s * HALL_X, s * (HALL_X - SLANT_IN)
        faces = [
            ([(xw, -HALL_Y, SLANT_Z), (xw, HALL_Y, SLANT_Z), (xi, HALL_Y, CEIL_Z), (xi, -HALL_Y, CEIL_Z)], WALL_UP),
            ([(xw, -HALL_Y, SLANT_Z), (xw, -HALL_Y, CEIL_Z), (xw, HALL_Y, CEIL_Z), (xw, HALL_Y, SLANT_Z)], WALL),
            ([(xw, -HALL_Y, CEIL_Z), (xi, -HALL_Y, CEIL_Z), (xi, HALL_Y, CEIL_Z), (xw, HALL_Y, CEIL_Z)], CEIL),
            ([(xw, -HALL_Y, SLANT_Z), (xi, -HALL_Y, CEIL_Z), (xw, -HALL_Y, CEIL_Z)], WALL),
            ([(xw, HALL_Y, SLANT_Z), (xw, HALL_Y, CEIL_Z), (xi, HALL_Y, CEIL_Z)], WALL),
        ]
        m.convex("CSG_Add", faces)
        # score screens on the end walls, framed in trim
        for y in (-700.0, 700.0):
            m.box("CSG_Add", (xa, y - 220, 520), (xb, y + 220, 740), {face: SCREEN, "all": BASE})
        # vent columns between band and the leaning wall
        for y in (-1500.0, -300.0, 300.0, 1500.0):
            m.box("CSG_Add", (min(xw, s * (HALL_X - 64)), y - 64, END_STEP_Z), (max(xw, s * (HALL_X - 64)), y + 64, SLANT_Z), VENT)

    # 6. crates, stacked the way Deck16 stacks them
    stacks = [
        # far run-off corners and behind the goals
        (-2160, -1460, 0, 0), (-2160, -1460, 128, 1), (-2030, -1470, 0, 1),
        (2160, 1460, 0, 0), (2030, 1470, 0, 0), (2160, 1460, 128, 1),
        (2170, -1470, 0, 1), (-2170, 1470, 0, 0),
        (-2330, -1000, END_STEP_Z, 0), (-2330, 1000, END_STEP_Z, 1), (2330, -1000, END_STEP_Z, 1),
        (2330, 1000, END_STEP_Z, 0), (2330, 1000, END_STEP_Z + 128, 0),
        # on the far stand steps
        (-1300, -1700, TERRACE[0][1], 0), (-1170, -1700, TERRACE[0][1], 1), (-1300, -1700, TERRACE[0][1] + 128, 1),
        (700, -1700, TERRACE[0][1], 0), (1650, -1920, TERRACE[1][1], 1), (1780, -1920, TERRACE[1][1], 0),
        (-600, -2150, TERRACE[2][1], 0), (-470, -2150, TERRACE[2][1], 1),
    ]
    for (x, y, z, k) in stacks:
        crate(m, x, y, z, 128.0, k)

    # 7. ceiling: transverse base beams and rows of rClfLit2x light strips, round lamps over the run-off
    for x in range(-2100, 2101, 600):
        m.box("CSG_Add", (x - 40, -HALL_Y + SLANT_IN, CEIL_Z - 96), (x + 40, HALL_Y - SLANT_IN, CEIL_Z),
              {"bottom": TRIM, "all": BASE})
    for y in (-640.0, 0.0, 640.0):
        for x in range(-1800, 1801, 300):
            if x % 600 == 300 or x % 600 == -300:
                m.box("CSG_Add", (x - 112, y - 32, CEIL_Z - 24), (x + 112, y + 32, CEIL_Z),
                      {"bottom": STRIP, "all": CEIL_BASE})
    for s in (-1, 1):
        for y in (-900.0, 0.0, 900.0):
            m.box("CSG_Add", (s * 2050 - 40, y - 40, CEIL_Z - 16), (s * 2050 + 40, y + 40, CEIL_Z),
                  {"bottom": ROUND_LAMP, "all": CEIL_BASE})

    # 8. goals and corner posts
    add_goal(m, -1)
    add_goal(m, 1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            fx, fy = sx * (PITCH_HALF_X + 10), sy * (PITCH_HALF_Y + 10)
            m.box("CSG_Add", (fx - 4, fy - 4, 0), (fx + 4, fy + 4, 72), TRIM)

    # 9. light: pools of near-white light over the pitch, many small Deck16-sized lights elsewhere
    for x in (-1350, -450, 450, 1350):
        for y in (-560, 560):
            m.light((x, y, 940), bright=230, hue=30, sat=235, radius=50)
    for x in (-1700, 0, 1700):
        m.light((x, 0, 1100), bright=150, hue=0, sat=255, radius=46)
    for y in (-640.0, 0.0, 640.0):          # under the ceiling strips (they are unlit; these are their spill)
        for x in range(-1500, 1501, 600):
            m.light((x, y, CEIL_Z - 60), bright=110, hue=0, sat=250, radius=9)
    for s in (-1, 1):                       # slime glow from both channels
        for x in range(-1800, 1801, 300):
            m.light((x, s * (CURB_Y + SLIME_Y) / 2, 10), bright=210, hue=80, sat=60, radius=14)
        for x in range(-2000, 2001, 500):   # amber on the stand steps, teal on the gallery
            m.light((x + 250, s * 1720, 250), bright=120, hue=30, sat=150, radius=12)
            m.light((x, s * 2160, 620), bright=110, hue=120, sat=110, radius=14)
        # team light at each end: red behind the west goal, blue behind the east goal
        hue = 0 if s < 0 else 160
        for y in (-900, 0, 900):
            m.light((s * (HALL_X - 80), y, 320), bright=170, hue=hue, sat=50, radius=16)
        m.light((s * (HALL_X - 200), 0, 1100), bright=120, hue=hue, sat=90, radius=22)
    for x in range(-1600, 1601, 800):       # the bridges and the screen
        m.light((x, land_y + 120, 980), bright=110, hue=0, sat=250, radius=12)
    m.light((0, -HALL_Y + 120, 1060), bright=140, hue=20, sat=160, radius=10)
    m.actor("ZoneInfo", (0, 0, 300), ZoneName='"Deck 16"', AmbientBrightness=22, AmbientHue=80, AmbientSaturation=220)

    # 10. starts (the game places its own players; these keep UnrealEd and the bots' paths happy)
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
    m.camera((1900, 1500, 520), (-300, -500, 150))

    n_brushes, n_actors = m.write(out_t3d)
    shots = [
        {"name": "tv_main", "p": [0, 1620, 710], "at": [0, -60, 40], "fov": 78},
        {"name": "wide", "p": [0, 1860, 980], "at": [0, -140, 20], "fov": 100},
        {"name": "behind_goal", "p": [-2140, 0, 275], "at": [-600, 0, 60], "fov": 80},
        {"name": "far_stand", "p": [-500, 900, 260], "at": [300, -2000, 600], "fov": 90},
        {"name": "corner_low", "p": [1840, 780, 175], "at": [400, -300, 48], "fov": 74},
        {"name": "slime", "p": [-900, 1460, 120], "at": [900, 1460, -60], "fov": 90},
    ]
    with open(out_shots, "w") as f:
        json.dump(shots, f, indent=1)
    print(f"Wrote {out_t3d}: {n_brushes} brushes, {n_actors} actors")


if __name__ == "__main__":
    work = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO_ROOT, "runtime", "deck16_stadium")
    os.makedirs(work, exist_ok=True)
    build_custom_textures(os.path.join(work, "textures"))
    build(os.path.join(work, "SOC-Deck16Stadium.t3d"), os.path.join(work, "SOC-Deck16Stadium.shots.json"))
