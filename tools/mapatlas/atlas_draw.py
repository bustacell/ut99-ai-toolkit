r"""Draw map atlas sheets (top-down orthographic floor plans) from atlas_read.py JSON, as PNG and SVG.

  python tools\mapatlas\atlas_draw.py out\CTF-Face.atlas.json out\atlas\ [--width 4096] [--paths] [--routes trails.json]
         [--no-rotate] [--level N]

One sheet per level (atlas_read.py splits stacked maps into levels) plus, for maps with several levels, an overview
sheet with all of them. On a level sheet the floors of that level are coloured by height (low = deep teal, high =
warm sand), the floors below show through faintly, and the outline is the edge of the walkable floor. Symbols:
weapons (diamond + name), health (cross), armor (shield), ammo (small square), power-ups (star), player starts
(team-coloured wedges pointing the way the player faces), flag bases, teleporters (ring, dashed line to the exit),
jump pads (chevron and the jump's direction), lifts (hatched platform with its travel height).
--paths adds the bots' path network; --routes adds real player trails (tools\mapgen\match_trails.py JSON).
CTF maps are turned so the flag axis runs left (red) to right (blue); --no-rotate keeps Unreal's X to the right.
Both files are drawn from the same list of shapes, so the PNG and the SVG show the same thing.
"""
import argparse
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

FONT_FILES = ['bahnschrift.ttf', 'DejaVuSans.ttf', 'arial.ttf']
FONT_SVG = "Bahnschrift, 'DIN Alternate', 'Barlow Semi Condensed', 'Segoe UI', sans-serif"

INK = (9, 14, 24)
PAPER_GRID = (24, 34, 52)
EDGE = (226, 234, 245)
GHOST = (30, 44, 66)
TEAM = {0: (235, 72, 64), 1: (64, 140, 245), 2: (90, 200, 120), 3: (240, 200, 60), 255: (200, 200, 200)}
COL = dict(weapon=(250, 250, 250), health=(92, 220, 140), armor=(250, 196, 70), ammo=(150, 170, 200),
           powerup=(236, 92, 220), teleporter=(120, 230, 255), jumppad=(255, 150, 60), lift=(180, 200, 255),
           path=(110, 200, 255), route=(255, 255, 255))
WEAPON_NAMES = {'shockrifle': 'SHOCK', 'supershockrifle': 'INSTAGIB', 'ut_flakcannon': 'FLAK', 'ut_eightball': 'ROCKETS',
                'sniperrifle': 'SNIPER', 'pulsegun': 'PULSE', 'ripper': 'RIPPER', 'ut_biorifle': 'BIO',
                'minigun2': 'MINIGUN', 'warheadlauncher': 'REDEEMER', 'enforcer': 'ENFORCER', 'chainsaw': 'CHAINSAW',
                'impacthammer': 'HAMMER', 'translocator': 'TRANSLOC'}
POWERUP_NAMES = {'udamage': 'DAMAGE AMP', 'ut_invisibility': 'INVISIBILITY', 'ut_jumpboots': 'JUMP BOOTS',
                 'ut_shieldbelt': 'SHIELD BELT', 'ut_stealth': 'STEALTH'}
ARMOR_NAMES = {'ut_shieldbelt': 'BELT', 'armor2': 'ARMOR', 'thighpads': 'PADS'}


# ------------------------------------------------------------------------------------------------ shape list ---
class Sheet:
    """A list of shapes in sheet pixels, written out as SVG and rendered as PNG."""

    def __init__(self, w, h, bg):
        self.w, self.h, self.bg = w, h, bg
        self.ops = []

    def poly(self, pts, fill=None, stroke=None, width=1.0, alpha=1.0, dash=None, close=True):
        self.ops.append(('poly', pts, fill, stroke, width, alpha, dash, close))

    def line(self, pts, stroke, width=1.0, alpha=1.0, dash=None):
        self.poly(pts, None, stroke, width, alpha, dash, close=False)

    def circle(self, c, r, fill=None, stroke=None, width=1.0, alpha=1.0):
        self.ops.append(('circle', c, r, fill, stroke, width, alpha))

    def text(self, xy, s, size, fill, anchor='lm', weight='normal', alpha=1.0, spacing=0.0, halo=0.0):
        self.ops.append(('text', xy, s, size, fill, anchor, weight, alpha, spacing, halo))

    # --- SVG
    def svg(self, path):
        def col(c):
            return 'none' if c is None else '#%02x%02x%02x' % c
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
               f'viewBox="0 0 {self.w} {self.h}">', f'<rect width="100%" height="100%" fill="{col(self.bg)}"/>']
        for op in self.ops:
            if op[0] == 'poly':
                _, pts, fill, stroke, width, alpha, dash, close = op
                d = ' '.join(f'{x:.1f},{y:.1f}' for x, y in pts)
                tag = 'polygon' if close else 'polyline'
                extra = f' stroke-dasharray="{dash[0]:.1f},{dash[1]:.1f}"' if dash else ''
                out.append(f'<{tag} points="{d}" fill="{col(fill) if close else "none"}" stroke="{col(stroke)}" '
                           f'stroke-width="{width:.2f}" stroke-linejoin="round" stroke-linecap="round" '
                           f'opacity="{alpha:.3f}"{extra}/>')
            elif op[0] == 'circle':
                _, (x, y), r, fill, stroke, width, alpha = op
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{col(fill)}" stroke="{col(stroke)}" '
                           f'stroke-width="{width:.2f}" opacity="{alpha:.3f}"/>')
            else:
                _, (x, y), s, size, fill, anchor, weight, alpha, spacing, halo = op
                ta = {'l': 'start', 'm': 'middle', 'r': 'end'}[anchor[0]]
                base = {'t': 'hanging', 'm': 'central', 'b': 'alphabetic'}.get(anchor[1], 'central')
                esc = s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_SVG}" font-size="{size:.1f}" '
                           f'font-weight="{weight}" fill="{col(fill)}" opacity="{alpha:.3f}" text-anchor="{ta}" '
                           f'dominant-baseline="{base}" letter-spacing="{spacing * size:.2f}"'
                           + (f' stroke="{col(self.bg)}" stroke-width="{halo:.1f}" paint-order="stroke" '
                              'stroke-linejoin="round"' if halo else '') + f'>{esc}</text>')
        out.append('</svg>')
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(out))

    # --- PNG (2x supersampled, layers composited with alpha)
    def png(self, path, ss=2):
        W, H = self.w * ss, self.h * ss
        img = Image.new('RGB', (W, H), self.bg)
        layer = None
        draw = None
        cur_alpha = None

        def flush():
            nonlocal layer, draw, cur_alpha, img
            if layer is not None:
                if cur_alpha < 1.0:
                    a = layer.getchannel('A').point(lambda v: int(v * cur_alpha))
                    layer.putalpha(a)
                img.paste(layer, (0, 0), layer)
            layer = draw = cur_alpha = None

        for op in self.ops:
            alpha = op[5] if op[0] == 'poly' else (op[6] if op[0] == 'circle' else op[7])
            if alpha != cur_alpha:
                flush()
                layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
                draw = ImageDraw.Draw(layer)
                cur_alpha = alpha
            if op[0] == 'poly':
                _, pts, fill, stroke, width, _, dash, close = op
                P = [(x * ss, y * ss) for x, y in pts]
                if close and fill is not None and len(P) >= 3:
                    draw.polygon(P, fill=fill + (255,))
                if stroke is not None and len(P) >= 2:
                    seq = P + [P[0]] if close else P
                    if dash:
                        for a, b in dashed(seq, dash[0] * ss, dash[1] * ss):
                            draw.line([a, b], fill=stroke + (255,), width=max(1, round(width * ss)))
                    else:
                        draw.line(seq, fill=stroke + (255,), width=max(1, round(width * ss)), joint='curve')
            elif op[0] == 'circle':
                _, (x, y), r, fill, stroke, width, _ = op
                box = [(x - r) * ss, (y - r) * ss, (x + r) * ss, (y + r) * ss]
                draw.ellipse(box, fill=None if fill is None else fill + (255,),
                             outline=None if stroke is None else stroke + (255,), width=max(1, round(width * ss)))
            else:
                _, (x, y), s, size, fill, anchor, weight, _, spacing, halo = op
                font = load_font(size * ss, weight)
                anchor = anchor[0] + {'t': 'a'}.get(anchor[1], anchor[1])
                hk = dict(stroke_width=round(halo * ss), stroke_fill=self.bg + (255,)) if halo else {}
                if spacing:
                    draw_spaced(draw, (x * ss, y * ss), s, font, fill + (255,), anchor, spacing * size * ss, hk)
                else:
                    draw.text((x * ss, y * ss), s, font=font, fill=fill + (255,), anchor=anchor, **hk)
        flush()
        img = img.resize((self.w, self.h), Image.LANCZOS)
        img.save(path)


_fonts = {}


def load_font(size, weight='normal'):
    key = (round(size), weight)
    if key not in _fonts:
        f = None
        for name in FONT_FILES:
            try:
                f = ImageFont.truetype(name, max(1, round(size)))
                if weight == 'bold' and name == 'bahnschrift.ttf':
                    try:
                        f.set_variation_by_name('Bold')
                    except Exception:
                        pass
                elif name == 'bahnschrift.ttf':
                    try:
                        f.set_variation_by_name('SemiLight')
                    except Exception:
                        pass
                break
            except OSError:
                continue
        _fonts[key] = f or ImageFont.load_default()
    return _fonts[key]


def draw_spaced(draw, xy, s, font, fill, anchor, gap, hk=None):
    widths = [draw.textlength(ch, font=font) for ch in s]
    total = sum(widths) + gap * (len(s) - 1)
    x, y = xy
    if anchor[0] == 'm':
        x -= total / 2
    elif anchor[0] == 'r':
        x -= total
    xs = []
    for w in widths:
        xs.append(x)
        x += w + gap
    if hk:  # every halo first, so a halo never covers the letter before it
        for ch, cx in zip(s, xs):
            draw.text((cx, y), ch, font=font, fill=hk['stroke_fill'], anchor='l' + anchor[1], **hk)
    for ch, cx in zip(s, xs):
        draw.text((cx, y), ch, font=font, fill=fill, anchor='l' + anchor[1])


def dashed(seq, on, off):
    out = []
    carry, drawing = 0.0, True
    for a, b in zip(seq, seq[1:]):
        L = math.dist(a, b)
        if L == 0:
            continue
        t = 0.0
        while t < L:
            step = (on if drawing else off) - carry
            t2 = min(L, t + step)
            if drawing:
                out.append(((a[0] + (b[0] - a[0]) * t / L, a[1] + (b[1] - a[1]) * t / L),
                            (a[0] + (b[0] - a[0]) * t2 / L, a[1] + (b[1] - a[1]) * t2 / L)))
            if t2 - t < step:
                carry += t2 - t
            else:
                carry = 0.0
                drawing = not drawing
            t = t2
    return out


# -------------------------------------------------------------------------------------------------- the atlas ---
def height_color(t):
    """0..1 -> deep teal .. cyan-grey .. warm sand."""
    stops = [(0.0, (22, 72, 92)), (0.45, (52, 120, 134)), (0.75, (150, 150, 128)), (1.0, (214, 176, 112))]
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return tuple(round(c0[i] + (c1[i] - c0[i]) * k) for i in range(3))
    return stops[-1][1]


class View:
    """Unreal (x, y) -> sheet pixels: optional rotation (flag axis horizontal), scale, offset."""

    def __init__(self, atlas, rotate, box, pts, frame=None):
        self.ang = 0.0
        if rotate:
            # the map's long axis horizontal (principal axis of the floor points), red base on the left
            n = len(pts)
            mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
            sxx = sum((p[0] - mx) ** 2 for p in pts)
            syy = sum((p[1] - my) ** 2 for p in pts)
            sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
            self.ang = -0.5 * math.atan2(2 * sxy, sxx - syy)
            flags = sorted((t for t in atlas['things'] if t['cat'] == 'flag'), key=lambda t: t.get('team', 0))
            if len(flags) >= 2 and self._rot(flags[0]['loc'][:2])[0] > self._rot(flags[1]['loc'][:2])[0]:
                self.ang += math.pi
        rp = [self._rot(p) for p in (frame or pts)]
        minx, maxx = min(p[0] for p in rp), max(p[0] for p in rp)
        miny, maxy = min(p[1] for p in rp), max(p[1] for p in rp)
        if frame:  # breathing room, at least 2048 uu across
            cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
            hw, hh = max(1024, (maxx - minx) * 0.75), max(640, (maxy - miny) * 0.75)
            minx, maxx, miny, maxy = cx - hw, cx + hw, cy - hh, cy + hh
        bx, by, bw, bh = box
        self.s = min(bw / (maxx - minx), bh / (maxy - miny))
        self.ox = bx + (bw - (maxx - minx) * self.s) / 2 - minx * self.s
        self.oy = by + (bh - (maxy - miny) * self.s) / 2 - miny * self.s

    def _rot(self, p):
        c, s = math.cos(self.ang), math.sin(self.ang)
        return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)

    def __call__(self, p):
        x, y = self._rot(p)
        return (self.ox + x * self.s, self.oy + y * self.s)

    def dir(self, yaw):
        a = yaw * math.pi / 32768.0
        return self._rot((math.cos(a), math.sin(a)))


def in_level(z, lev, lift=48.0):
    return lev['z0'] <= z - lift < lev['z1']


def floor_union(floors, grow=3.0):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    ps = []
    for f in floors:
        try:
            pg = Polygon([(x, y) for x, y, _ in f['v']])
            if pg.is_valid and pg.area > 1:
                ps.append(pg.buffer(grow, join_style=2))
        except Exception:
            pass
    u = unary_union(ps) if ps else None
    return u.buffer(-grow, join_style=2) if u is not None else None


def rings(geom):
    if geom is None or geom.is_empty:
        return []
    gs = list(geom.geoms) if hasattr(geom, 'geoms') else [geom]
    out = []
    for g in gs:
        if g.geom_type != 'Polygon':
            continue
        out.append(list(g.exterior.coords))
        out += [list(i.coords) for i in g.interiors]
    return out


def draw_sheet(atlas, level_idx, out_base, width=4096, paths=False, routes=None, rotate=True, overview=False):
    levels = atlas['levels']
    lev = None if overview else levels[level_idx]
    H = round(width * 9 / 16)
    sheet = Sheet(width, H, INK)
    panel = round(width * 0.24)
    m = round(width * 0.035)
    box = (m, m, width - panel - 2 * m, H - 2 * m)
    pts = [p[:2] for f in atlas['floors'] for p in f['v']]
    frame = None
    if not overview:  # a small level (a tower floor) is framed on its own floors, with room around them
        own = [p[:2] for f in atlas['floors'] if lev['z0'] <= f['z'] < lev['z1'] for p in f['v']]
        if own:
            full = View(atlas, rotate, box, pts)
            def extent(ps):
                r = [full._rot(p) for p in ps]
                return (max(q[0] for q in r) - min(q[0] for q in r)) * (max(q[1] for q in r) - min(q[1] for q in r))
            if extent(own) < 0.2 * extent(pts):
                frame = own
    view = View(atlas, rotate, box, pts, frame)
    u = width / 4096.0  # line widths and sizes scale with the sheet

    # grid: 512 uu
    g = 512
    minx, miny = atlas['bounds'][0] - g, atlas['bounds'][1] - g
    maxx, maxy = atlas['bounds'][3] + g, atlas['bounds'][4] + g
    x = math.floor(minx / g) * g
    while x <= maxx:
        sheet.line([view((x, miny)), view((x, maxy))], PAPER_GRID, 1.0 * u, 0.55)
        x += g
    y = math.floor(miny / g) * g
    while y <= maxy:
        sheet.line([view((minx, y)), view((maxx, y))], PAPER_GRID, 1.0 * u, 0.55)
        y += g

    floors = atlas['floors']
    if overview:
        mine = floors
        below = []
    else:
        mine = [f for f in floors if lev['z0'] <= f['z'] < lev['z1']]
        below = [f for f in floors if f['z'] < lev['z0']]
    zs = sorted(f['z'] for f in mine) or [0]
    zlo, zhi = zs[int(0.02 * (len(zs) - 1))], zs[int(0.98 * (len(zs) - 1))]

    if below:
        for ring in rings(floor_union(below)):
            sheet.poly([view(p) for p in ring], GHOST, (60, 78, 104), 1.2 * u, 0.55)
    for f in sorted(mine, key=lambda f: f['z']):
        t = (f['z'] - zlo) / (zhi - zlo) if zhi > zlo else 0.5
        c = height_color(t)
        if f['slope'] > 0.05:  # ramps a touch lighter
            c = tuple(min(255, v + 14) for v in c)
        P = [view(p[:2]) for p in f['v']]
        sheet.poly(P, c, c, 0.9 * u, 1.0)
    for ring in rings(floor_union(mine)):
        sheet.poly([view(p) for p in ring], None, EDGE, 2.4 * u, 0.95)

    def here(z):
        return overview or in_level(z, lev)

    # lifts and doors
    for mv in atlas['movers']:
        if not here(mv['z']) and not (mv['lift'] and here(mv['z'] + max((t[2] for t in mv['travel']), default=0))):
            continue
        P = [view(p) for p in mv['poly']]
        col = COL['lift'] if mv['lift'] else (150, 150, 160)
        sheet.poly(P, (40, 50, 74), col, 2.0 * u, 0.9)
        hatch(sheet, mv['poly'], view, col, 0.45, 26 * u / view.s if view.s else 30)
        if mv['lift']:
            c = centroid(P)
            rise = max((t[2] for t in mv['travel']), key=abs, default=0)
            # under the lift, not on it: a jump pad or an item often sits on the lift itself
            below = max(p[1] for p in P) + 14 * u
            sheet.text((c[0], below), ('LIFT ' + ('+' if rise > 0 else '') + f'{rise:.0f}'), 15 * u, col, 'mm',
                       'bold', 1.0, 0.12, halo=4 * u)

    if paths:
        P = atlas['nav']['points']
        for a, b, fl, d in atlas['nav']['links']:
            pa, pb = P[a]['loc'], P[b]['loc']
            if here(pa[2]) and here(pb[2]):
                sheet.line([view(pa[:2]), view(pb[:2])], COL['path'], 1.2 * u, 0.35)
        for name, p in P.items():
            if here(p['loc'][2]):
                sheet.circle(view(p['loc'][:2]), 3.0 * u, COL['path'], None, 1.0, 0.6)

    if routes:
        for tr in routes:
            pts2 = [view(p[:2]) for p in tr['p'] if here(p[2])]
            if len(pts2) > 2:
                sheet.line(pts2, TEAM.get(tr.get('team', 0), COL['route']), 1.6 * u, 0.18)

    # things
    labels = []
    for t in sorted(atlas['things'], key=lambda t: ['jumppad', 'teleporter', 'ammo', 'health', 'armor', 'powerup',
                                                    'weapon', 'spawn', 'flag'].index(t['cat'])):
        if not here(t['loc'][2]):
            continue
        c = view(t['loc'][:2])
        draw_thing(sheet, t, c, view, u, labels, here)
    for (x, y), s, col, size in labels:
        sheet.text((x, y), s, size, col, 'lm', 'bold', 1.0, 0.10, halo=5 * u)

    draw_panel(sheet, atlas, lev, levels, width, H, panel, m, u, view, overview, paths, routes)
    os.makedirs(os.path.dirname(os.path.abspath(out_base)), exist_ok=True)
    sheet.svg(out_base + '.svg')
    sheet.png(out_base + '.png')
    return out_base


def centroid(P):
    return (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))


def hatch(sheet, poly, view, col, alpha, step):
    from shapely.geometry import LineString, Polygon
    pg = Polygon(poly)
    minx, miny, maxx, maxy = pg.bounds
    d = maxx - minx + maxy - miny
    k = minx + miny - (maxy - miny)
    while k < maxx + maxy:
        ln = LineString([(k, miny - d), (k + 2 * d, miny + d)]).intersection(pg)
        for seg in (list(ln.geoms) if hasattr(ln, 'geoms') else [ln]):
            if seg.geom_type == 'LineString' and not seg.is_empty:
                sheet.line([view(p) for p in seg.coords], col, 1.0, alpha)
        k += step


def star(c, r1, r2, n=5, rot=-math.pi / 2):
    return [(c[0] + (r1 if i % 2 == 0 else r2) * math.cos(rot + i * math.pi / n),
             c[1] + (r1 if i % 2 == 0 else r2) * math.sin(rot + i * math.pi / n)) for i in range(2 * n)]


def draw_thing(sheet, t, c, view, u, labels, here):
    cat, cls = t['cat'], t['cls'].lower()
    x, y = c
    if cat == 'weapon':
        r = 13 * u
        sheet.poly([(x, y - r), (x + r, y), (x, y + r), (x - r, y)], INK, COL['weapon'], 2.6 * u)
        sheet.poly([(x, y - r * .45), (x + r * .45, y), (x, y + r * .45), (x - r * .45, y)], COL['weapon'], None)
        labels.append(((x + r + 6 * u, y), WEAPON_NAMES.get(cls, t['cls'].upper()), COL['weapon'], 15 * u))
    elif cat == 'health':
        big = cls in ('healthpack', 'superhealth')
        r, w = (12 if big else 8) * u, (4 if big else 2.8) * u
        sheet.circle(c, r + 3 * u, INK, None)
        sheet.poly([(x - w, y - r), (x + w, y - r), (x + w, y - w), (x + r, y - w), (x + r, y + w), (x + w, y + w),
                    (x + w, y + r), (x - w, y + r), (x - w, y + w), (x - r, y + w), (x - r, y - w), (x - w, y - w)],
                   COL['health'], None)
        if big:
            labels.append(((x + r + 6 * u, y), 'KEG', COL['health'], 14 * u))
    elif cat == 'armor':
        r = 12 * u
        P = [(x - r, y - r * .8), (x + r, y - r * .8), (x + r * .85, y + r * .1), (x, y + r * 1.05),
             (x - r * .85, y + r * .1)]
        sheet.poly(P, COL['armor'], INK, 2 * u)
        labels.append(((x + r + 6 * u, y), ARMOR_NAMES.get(cls, 'ARMOR'), COL['armor'], 14 * u))
    elif cat == 'ammo':
        r = 4.5 * u
        sheet.poly([(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)], COL['ammo'], INK, 1.2 * u, 0.9)
    elif cat == 'powerup':
        sheet.circle(c, 22 * u, None, COL['powerup'], 1.6 * u, 0.6)
        sheet.poly(star(c, 15 * u, 6.5 * u), COL['powerup'], INK, 1.6 * u)
        labels.append(((x + 26 * u, y), POWERUP_NAMES.get(cls, t['cls'].upper()), COL['powerup'], 15 * u))
    elif cat == 'spawn':
        col = TEAM.get(t.get('team', 0), TEAM[255])
        dx, dy = view.dir(t.get('yaw', 0))
        r = 13 * u
        tip = (x + dx * r * 1.3, y + dy * r * 1.3)
        lft = (x - dx * r * .6 - dy * r * .75, y - dy * r * .6 + dx * r * .75)
        rgt = (x - dx * r * .6 + dy * r * .75, y - dy * r * .6 - dx * r * .75)
        sheet.poly([tip, lft, (x - dx * r * .2, y - dy * r * .2), rgt], col, INK, 1.4 * u, 0.95)
    elif cat == 'flag':
        col = TEAM.get(t.get('team', 0), TEAM[255])
        for rr, a in ((70, 0.10), (46, 0.22)):
            sheet.circle(c, rr * u, col, None, 1.0, a)
        sheet.circle(c, 30 * u, INK, col, 4 * u)
        sheet.line([(x - 8 * u, y + 15 * u), (x - 8 * u, y - 17 * u)], EDGE, 3 * u)
        sheet.poly([(x - 8 * u, y - 17 * u), (x + 14 * u, y - 10 * u), (x - 8 * u, y - 2 * u)], col, None)
        labels.append(((x + 40 * u, y), ['RED', 'BLUE', 'GREEN', 'GOLD'][t.get('team', 0) % 4] + ' FLAG', col,
                       20 * u))
    elif cat == 'teleporter':
        sheet.circle(c, 16 * u, INK, COL['teleporter'], 3 * u)
        sheet.circle(c, 7 * u, None, COL['teleporter'], 2 * u)
        d = t.get('dest')
        if d and here(d[2]):
            sheet.line([c, view(d[:2])], COL['teleporter'], 2.0 * u, 0.6, dash=(10 * u, 8 * u))
    elif cat == 'jumppad':
        k = t.get('kick', [0, 0, 0])
        h = math.hypot(k[0], k[1])
        if h > 1:
            dx, dy = view._rot((k[0] / h, k[1] / h))
        else:
            dx, dy = 0.0, -1.0
        reach = min(900.0, h * (2 * max(k[2], 1) / 950.0)) * view.s  # flight distance at normal gravity
        end = (x + dx * reach, y + dy * reach)
        sheet.line([c, end], COL['jumppad'], 2.2 * u, 0.7, dash=(4 * u, 7 * u))
        for off in (0, 9):
            px, py = x + dx * off * u, y + dy * off * u
            sheet.line([(px - dx * 8 * u - dy * 9 * u, py - dy * 8 * u + dx * 9 * u), (px + dx * 4 * u, py + dy * 4 * u),
                        (px - dx * 8 * u + dy * 9 * u, py - dy * 8 * u - dx * 9 * u)], COL['jumppad'], 3.2 * u)


def draw_panel(sheet, atlas, lev, levels, W, H, panel, m, u, view, overview, paths, routes):
    x0 = W - panel - m * 0.2
    sheet.line([(x0, m), (x0, H - m)], (60, 74, 98), 1.4 * u)
    px = x0 + m * 0.9
    y = m + 20 * u
    sheet.text((px, y), 'UT99 MAP ATLAS', 20 * u, (140, 160, 190), 'lt', 'normal', 1.0, 0.35)
    y += 54 * u
    name = atlas['map']
    size = 74 * u if len(name) < 14 else (60 * u if len(name) < 20 else 46 * u)
    sheet.text((px, y), name.upper(), size, EDGE, 'lt', 'bold')
    y += size * 1.25
    if overview:
        sub = f'ALL {len(levels)} LEVELS' if len(levels) > 1 else 'FLOOR PLAN'
    else:
        sub = (lev['name'].upper() + f'  OF {len(levels)}') if len(levels) > 1 else 'FLOOR PLAN'
    sheet.text((px, y), sub, 26 * u, (226, 190, 120), 'lt', 'normal', 1.0, 0.25)
    y += 80 * u

    # level stack diagram
    if len(levels) > 1:
        for i in range(len(levels) - 1, -1, -1):
            active = overview or levels[i] is lev
            bw, bh = panel * 0.55, 30 * u
            yy = y + (len(levels) - 1 - i) * (bh + 12 * u)
            skew = 26 * u
            P = [(px + skew, yy), (px + bw + skew, yy), (px + bw, yy + bh), (px, yy + bh)]
            sheet.poly(P, (214, 176, 112) if active else (34, 48, 70), (120, 140, 170), 1.2 * u)
            sheet.text((px + bw + skew + 16 * u, yy + bh / 2), levels[i]['name'].upper(), 17 * u,
                       EDGE if active else (110, 126, 150), 'lm', 'bold' if active else 'normal', 1.0, 0.15)
        y += len(levels) * (30 * u + 12 * u) + 40 * u

    # legend
    rows = [('weapon', 'WEAPON'), ('health', 'HEALTH  ·  KEG'), ('armor', 'ARMOR  ·  PADS  ·  BELT'),
            ('ammo', 'AMMO'), ('powerup', 'POWER-UP'), ('spawn', 'PLAYER START'), ('teleporter', 'TELEPORTER'),
            ('jumppad', 'JUMP PAD'), ('lift', 'LIFT')]
    present = {t['cat'] for t in atlas['things']} | ({'lift'} if any(mv['lift'] for mv in atlas['movers']) else set())
    sheet.text((px, y), 'LEGEND', 17 * u, (140, 160, 190), 'lt', 'normal', 1.0, 0.35)
    y += 46 * u
    for cat, label in rows:
        if cat not in present:
            continue
        c = (px + 16 * u, y)
        if cat == 'lift':
            sq = [(c[0] - 13 * u, c[1] - 10 * u), (c[0] + 13 * u, c[1] - 10 * u), (c[0] + 13 * u, c[1] + 10 * u),
                  (c[0] - 13 * u, c[1] + 10 * u)]
            sheet.poly(sq, (40, 50, 74), COL['lift'], 2 * u)
        else:
            fake = dict(cat=cat, cls='', loc=[0, 0, 0], yaw=-16384 + round(view.ang * 32768 / math.pi), team=0,
                        kick=[0, 0, 0])
            draw_thing(sheet, fake, c, view, u, [], lambda z: False)
        sheet.text((px + 50 * u, y), label, 18 * u, (200, 210, 225), 'lm', 'normal', 1.0, 0.12)
        y += 44 * u
    if paths:
        sheet.line([(px + 2 * u, y), (px + 30 * u, y)], COL['path'], 2 * u, 0.7)
        sheet.text((px + 50 * u, y), 'BOT PATH NETWORK', 18 * u, (200, 210, 225), 'lm', 'normal', 1.0, 0.12)
        y += 44 * u
    if routes:
        sheet.line([(px + 2 * u, y), (px + 30 * u, y)], TEAM[0], 2 * u, 0.8)
        sheet.text((px + 50 * u, y), 'REAL PLAYER ROUTES', 18 * u, (200, 210, 225), 'lm', 'normal', 1.0, 0.12)
        y += 44 * u

    # height ramp
    y += 18 * u
    sheet.text((px, y), 'FLOOR HEIGHT', 17 * u, (140, 160, 190), 'lt', 'normal', 1.0, 0.35)
    y += 38 * u
    n = 40
    bw = panel * 0.6
    for i in range(n):
        xx = px + bw * i / n
        sheet.poly([(xx, y), (xx + bw / n + 0.5, y), (xx + bw / n + 0.5, y + 16 * u), (xx, y + 16 * u)],
                   height_color(i / (n - 1)), None)
    sheet.text((px, y + 34 * u), 'LOW', 14 * u, (140, 160, 190), 'lm', 'normal', 1.0, 0.2)
    sheet.text((px + bw, y + 34 * u), 'HIGH', 14 * u, (140, 160, 190), 'rm', 'normal', 1.0, 0.2)

    # scale bar: 1024 uu
    yb = H - m - 40 * u
    L = 1024 * view.s
    sheet.line([(px, yb), (px + L, yb)], EDGE, 2.4 * u)
    for k in range(5):
        xx = px + L * k / 4
        sheet.line([(xx, yb - (10 if k % 4 == 0 else 6) * u), (xx, yb)], EDGE, 2 * u)
    sheet.text((px, yb + 24 * u), '0', 14 * u, (160, 176, 200), 'mm')
    sheet.text((px + L, yb + 24 * u), '1024 UU', 14 * u, (160, 176, 200), 'mm', 'normal', 1.0, 0.15)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('atlas')
    ap.add_argument('outdir')
    ap.add_argument('--width', type=int, default=4096)
    ap.add_argument('--paths', action='store_true')
    ap.add_argument('--routes')
    ap.add_argument('--no-rotate', action='store_true')
    ap.add_argument('--level', type=int)
    a = ap.parse_args(argv)
    atlas = json.load(open(a.atlas))
    routes = json.load(open(a.routes))['trails'] if a.routes else None
    name = atlas['map']
    idx = [a.level - 1] if a.level else range(len(atlas['levels']))
    for i in idx:
        suffix = f'_L{i + 1}' if len(atlas['levels']) > 1 else ''
        out = draw_sheet(atlas, i, os.path.join(a.outdir, name + suffix), a.width, a.paths, routes,
                         not a.no_rotate)
        print('wrote', out + '.png/.svg')
    if len(atlas['levels']) > 1 and not a.level:
        out = draw_sheet(atlas, 0, os.path.join(a.outdir, name + '_all'), a.width, a.paths, routes,
                         not a.no_rotate, overview=True)
        print('wrote', out + '.png/.svg')


if __name__ == '__main__':
    main()
