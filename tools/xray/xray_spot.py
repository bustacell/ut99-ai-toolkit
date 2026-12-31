# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
r"""Where was this picture taken? Finds the camera of an old screenshot of a map, so the same view can be filmed again.

  python tools\xray\xray_spot.py marks MAP [--all] [--picture OUT.png]
  python tools\xray\xray_spot.py solve POINTS.json [--out SPOT.shot.json] [--overlay OUT.png] [--fov 90] [--roll]

marks   lists places you can find again in a picture: the lamps that glow, with --all also items, player starts, flags.
        --picture saves the map's own menu picture, four times as large so that points are easier to read off
solve   works out the camera from at least 5 points, 8 or more are better. POINTS.json:
          {"map": "DM-HyperBlast", "picture": "ship.png",
           "points": [["Light12", 113, 724], [[575, -1, 552], 755, 356], ...]}
        A point is the name of an actor or [x, y, z], then where it is in the picture (pixels from the left and from the
        top). "picture" counts from the JSON file; "size": [width, height] does instead of it. "map" is only needed for
        names and for --overlay
        --out      the camera as a shot file (docs\SHOT-FORMAT.md). Its field of view is the one a 16:9 film needs to hold
                   the whole old picture; "picture_in_film" says where in the film picture it lies (0 to 1)
        --overlay  the picture with your points (green), where the found camera puts them (red) and the other lamps
                   (yellow, also those behind a wall): the check by eye, and the way to find more points
        --fov      the picture is known to have this horizontal field of view
        --roll     the camera may have been tilted sideways (menu pictures are not)

It tries what menu pictures are: a view that was cut off-centre, or a 4:3 view squeezed into a square. The number to
trust is the "left out" error: how far each point lies from its place when the camera is worked out from the others.
A point that doesn't fit is named; it is usually the wrong lamp or a slip in reading it off.

Exit code 0: found. 1: the points don't agree, two cameras fit them, or the place is only roughly known (the shot file is
still written then, as a start). 2: wrong command line or too few points.
Only reads game files. Needs numpy, and Pillow for pictures.
"""
import argparse
import json
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import shotfile                                                                                      # noqa: E402
import xray_level                                                                                    # noqa: E402

# a camera is 9 numbers: x y z, yaw pitch roll (radians), zoom (1 / tan of half the field of view), optical centre
# right and up of the middle. Lengths in the picture are in halves of its width
BASE, ROLL, ZOOM, CENTRE = [0, 1, 2, 3, 4], 5, 6, [7, 8]
STEP = np.array([1, 1, 1, 1e-4, 1e-4, 1e-4, 1e-4, 1e-4, 1e-4])
ITEMS = ('Light', 'Torch', 'PlayerStart', 'FlagBase', 'ControlPoint', 'Ammo', 'Health', 'Armor', 'Pickup', 'Weapon', 'Rifle',
         'Gun', 'Cannon', 'Launcher', 'Eightball', 'ripper', 'Damage', 'Belt', 'Teleporter', 'Mover', 'Decoration')
GOOD = .006                                                       # an error of 3 pixels in a picture 1024 wide


def axes(q):
    cy, sy, cp, sp, cr, sr = (g(q[:, i]) for i in (3, 4, 5) for g in (np.cos, np.sin))
    z = np.zeros_like(cy)
    F, R, U = np.stack([cy * cp, sy * cp, sp], -1), np.stack([-sy, cy, z], -1), np.stack([-sp * cy, -sp * sy, cp], -1)
    return F, cr[:, None] * R - sr[:, None] * U, sr[:, None] * R + cr[:, None] * U


def project(q, X, squeeze=1.):
    """cameras [B, 9], places [n, 3] -> places in the picture [B, n, 2] (right, up), depth [B, n]"""
    q = np.atleast_2d(q)
    F, R, U = axes(q)
    d = np.asarray(X, float)[None] - q[:, None, :3]
    w, r, u = (np.einsum('bnk,bk->bn', d, a) for a in (F, R, U))
    safe = np.where(w > 1, w, 1.)
    return np.stack([q[:, 6:7] * r / safe + q[:, 7:8], q[:, 6:7] * squeeze * u / safe + q[:, 8:9]], -1), w


def in_picture(q, X, Y, squeeze):
    P, w = project(q, X, squeeze)
    return np.where(w[..., None] > 1, P - Y, 5.)


def by_direction(q, X, Y, squeeze):
    """compares directions instead of pixels: also works while a place is still behind the camera"""
    F, R, U = axes(q)
    d = X[None] - q[:, None, :3]
    d = d / np.maximum(np.linalg.norm(d, axis=-1, keepdims=True), 1e-9)
    ray = np.stack([np.ones((len(q), len(Y))), (Y[None, :, 0] - q[:, 7:8]) / q[:, 6:7], (Y[None, :, 1] - q[:, 8:9]) / q[:, 6:7] / squeeze], -1)
    ray /= np.linalg.norm(ray, axis=-1, keepdims=True)
    return (np.stack([np.einsum('bnk,bk->bn', d, a) for a in (F, R, U)], -1) - ray) * q[:, 6, None, None]


def fit(q, free, X, Y, squeeze, keep=None, error=in_picture, rounds=60, soft=GOOD):
    """Levenberg-Marquardt for many cameras at once; far-off points count little -> (cameras, cost of each)"""
    q, free = np.array(q, float), list(free)
    B, keep = len(q), np.ones((len(q), len(X))) if keep is None else keep
    damp = np.full(B, 1e-2)

    def cost(e):
        return (keep * np.log1p((e ** 2).sum(-1) / soft ** 2)).sum(-1)
    e = error(q, X, Y, squeeze)
    now = cost(e)
    for _ in range(rounds):
        J = []
        for i in free:
            s = q.copy()
            s[:, i] += STEP[i]
            J.append((error(s, X, Y, squeeze) - e) / STEP[i])
        J = np.stack(J, -1)                                       # [B, n, picture axes, free numbers]
        W = keep / (soft ** 2 + (e ** 2).sum(-1))
        A, g = np.einsum('bnki,bnkj,bn->bij', J, J, W), np.einsum('bnki,bnk,bn->bi', J, e, W)
        D = np.einsum('bii->bi', A) * damp[:, None] + 1e-12
        A = A + D[:, :, None] * np.eye(len(free))
        try:
            move = np.linalg.solve(A, g[..., None])[..., 0]
        except np.linalg.LinAlgError:
            break
        new = q.copy()
        new[:, free] -= np.nan_to_num(move)
        new[:, 6] = np.clip(new[:, 6], .2, 12)                    # field of view between 157 and 10 degrees
        new[:, 7:9] = np.clip(new[:, 7:9], -1.5, 1.5)
        e2 = error(new, X, Y, squeeze)
        c2 = cost(e2)
        better = c2 < now
        gain = np.where(better, now - c2, 0)
        q, e, now = np.where(better[:, None], new, q), np.where(better[:, None, None], e2, e), np.where(better, c2, now)
        damp = np.clip(np.where(better, damp * .3, damp * 5), 1e-9, 1e9)
        if gain.max() < 1e-9 and damp.min() > 1e6:
            break
    return q, now


def starts(X, zoom=None, count=600):
    """cameras all around the places, looking at them"""
    rng, mid = np.random.default_rng(1), X.mean(0)
    size = max(64., np.linalg.norm(X - mid, axis=1).max())
    d = rng.normal(size=(count, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    q = np.zeros((count, 9))
    q[:, :3] = mid + d * size * np.exp(rng.uniform(np.log(.15), np.log(4), count))[:, None]
    look = X[rng.integers(len(X), size=count)] * .5 + mid * .5 - q[:, :3]
    q[:, 3], q[:, 4] = np.arctan2(look[:, 1], look[:, 0]), np.arctan2(look[:, 2], np.hypot(look[:, 0], look[:, 1]))
    q[:, 6] = zoom or 1.
    if not zoom:
        q[:, 6] = rng.choice([.7, 1., 1.6], count)
    return q


def different(a, b, X):
    size = np.linalg.norm(X - X.mean(0), axis=1).max()
    return np.linalg.norm(a[:3] - b[:3]) > .1 * max(size, np.linalg.norm(a[:3] - X.mean(0)))


def search(free, X, Y, squeeze, zoom=None):
    """rough cameras from everywhere, without an optical centre of their own; the best 40"""
    q, c = fit(starts(X, zoom), free, X, Y, squeeze, error=by_direction, rounds=20, soft=.05)
    return fit(q[np.argsort(c)[:40]], free, X, Y, squeeze, soft=.03, rounds=30)[0]


def candidates(rough, free, X, Y, squeeze):
    """the best few cameras that really differ -> [(camera, cost)], best first"""
    q, c = fit(rough, free, X, Y, squeeze)
    out = []
    for i in np.argsort(c):
        if project(q[i], X)[1].min() > 1 and all(different(q[i], o, X) for o, _ in out):
            out.append((q[i], float(c[i])))
            if len(out) == 3:
                break
    return out


def solve(X, Y, aspect=1., fov=None, roll=False):
    """places [n, 3] and where they are in the picture ([n, 2], halves of its width, right and up of the middle)
    -> dict(camera, squeeze, kind, errors, left_out, spread, rival); None when nothing fits"""
    X, Y = np.asarray(X, float), np.asarray(Y, float)
    n, zoom = len(X), 1 / np.tan(np.radians(fov) / 2) if fov else None
    base = BASE + ([ROLL] if roll else []) + ([] if fov else [ZOOM])
    kinds = [('centred', base, 1.), ('cut off-centre', base + CENTRE, 1.)]
    if aspect < 1.3:
        kinds += [('4:3 squeezed', base, 4 / 3 / aspect), ('4:3 squeezed, cut off-centre', base + CENTRE, 4 / 3 / aspect)]
    best, rough = None, {}
    for kind, free, squeeze in kinds:
        if 2 * (n - 1) < len(free):                               # one point is left out below
            continue
        if squeeze not in rough:
            rough[squeeze] = search(base, X, Y, squeeze, zoom)
        found = candidates(rough[squeeze], free, X, Y, squeeze)
        if not found:
            continue
        q, c = found[0]
        L, _ = fit(np.repeat(q[None], n, 0), free, X, Y, squeeze, keep=1 - np.eye(n), rounds=40)
        out = np.linalg.norm(in_picture(L, X, Y, squeeze)[np.arange(n), np.arange(n)], axis=-1)
        r = dict(camera=q, squeeze=squeeze, kind=kind, errors=np.linalg.norm(in_picture(q[None], X, Y, squeeze)[0], axis=-1), left_out=out,
                 spread=float(np.sqrt((n - 1) / n * ((L[:, :3] - L[:, :3].mean(0)) ** 2).sum())), rival=None)     # jackknife
        if len(found) > 1:
            other = np.linalg.norm(in_picture(found[1][0][None], X, Y, squeeze)[0], axis=-1)
            if np.median(other) < max(GOOD, 2 * np.median(r['errors'])):
                r['rival'] = found[1][0]
        # a camera with more freedom always fits better: it has to predict the left-out points clearly better, too
        if best is None or np.median(out) < .75 * np.median(best['left_out']):
            best = r
    return best


def in_film(q, squeeze, aspect, film=16 / 9):
    """-> (field of view of a film picture that holds the whole old one, [left, top, right, bottom] in it, 0 to 1)"""
    x = (np.array([-1, 1]) - q[7]) / q[6]
    y = (np.array([1, -1]) / aspect - q[8]) / (q[6] * squeeze)
    half = max(abs(x).max(), abs(y).max() * film)
    a, b = .5 + x / half / 2, .5 - y * film / half / 2
    return float(np.degrees(2 * np.arctan(half))), [round(float(v), 4) for v in (a[0], b[0], a[1], b[1])]


# --- the map ----------------------------------------------------------------------------------------------------------
def actors(pkg):
    """name -> properties, of everything in the map that has a place"""
    out = {}
    for e in pkg.exports:
        if e['size'] <= 0 or not e['cls']:
            continue
        try:
            p = pkg.open(e)[1]
        except (struct.error, IndexError, UnicodeDecodeError):
            continue
        if 'Location' in p and ('@Level' in p or e['flags'] & xray_level.STATE):
            out[e['name']] = {**p, 'class': pkg.class_of(e)}
    return out


def lamps(found):
    return {n: a for n, a in found.items() if a.get('bCorona')}


def menu_picture(game, pkg):
    """the picture the game's menu shows for this map, or None"""
    refs = [pkg.open(e)[1].get('@Screenshot') for e in pkg.exports if pkg.class_of(e) == 'LevelInfo' and e['size'] > 0]
    found = [xray_level.find_texture(game, pkg, r) for r in refs if r]
    found += [(pkg, e) for e in pkg.exports if e['name'].lower() == 'screenshot' and e['size'] > 0 and pkg.class_of(e) == 'Texture']
    for f in filter(None, found):
        img = xray_level.read_texture(game, *f)[0]
        if img is not None:
            return img[..., :3]
    return None


def open_map(name):
    import toolkit
    game = xray_level.Game(toolkit.root())
    return game, xray_level.Package(game.map_path(name))


def save_overlay(path, picture, size, Y, P, others):
    from PIL import Image, ImageDraw
    im = Image.open(picture).convert('RGB') if picture else Image.new('RGB', size, (40, 40, 40))
    k = max(1, round(1024 / im.width))
    im = im.resize((im.width * k, im.height * k), Image.LANCZOS)
    d, k = ImageDraw.Draw(im), im.width / size[0]
    for name, (x, y) in others.items():
        x, y = x * k, y * k
        d.ellipse([x - 3, y - 3, x + 3, y + 3], outline=(255, 220, 0))
        d.text((x + 5, y - 5), name, fill=(255, 220, 0))
    for (x, y), (u, v) in zip(Y * k, P * k):
        d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(0, 255, 90), width=2)
        d.line([u - 7, v, u + 7, v], fill=(255, 40, 40), width=2)
        d.line([u, v - 7, u, v + 7], fill=(255, 40, 40), width=2)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    im.save(path)


# --- commands ---------------------------------------------------------------------------------------------------------
def marks(a):
    game, pkg = open_map(a.map)
    found = actors(pkg)
    glow = lamps(found)
    use = {n: x for n, x in found.items() if n in glow or a.all and any(k.lower() in x['class'].lower() for k in ITEMS)}
    for n, x in sorted(use.items(), key=lambda i: (i[0] not in glow, i[1]['class'], i[0])):
        print(f"{n:24} {x['class']:20} {x['Location'][0]:9.0f} {x['Location'][1]:9.0f} {x['Location'][2]:9.0f}{'   glows' if n in glow else ''}")
    print(f'{len(glow)} glowing lamps, {len(use) - len(glow)} other places' + ('' if a.all else ' (--all lists items and starts too)'))
    if a.picture:
        from PIL import Image
        img = menu_picture(game, pkg)
        if img is None:
            print('this map has no menu picture that can be read')
            return 1
        os.makedirs(os.path.dirname(os.path.abspath(a.picture)), exist_ok=True)
        im = Image.fromarray(img)
        im.resize((im.width * 4, im.height * 4), Image.LANCZOS).save(a.picture)
        print(f'written: {a.picture}, {im.width * 4} x {im.height * 4}')
    return 0


def read_points(path):
    """-> (description, names, places, pixels, size, picture, actors)"""
    with open(path, encoding='utf-8') as f:
        spec = json.load(f)
    picture = spec.get('picture')
    if picture:
        from PIL import Image
        picture = os.path.join(os.path.dirname(os.path.abspath(path)), picture)
        with Image.open(picture) as im:
            size = im.size
    elif spec.get('size'):
        size = tuple(spec['size'])
    else:
        raise ValueError('POINTS.json needs "picture" or "size"')
    points, found = spec.get('points', []), {}
    if any(isinstance(p[0], str) for p in points):
        if not spec.get('map'):
            raise ValueError('names of actors need "map"')
        found = actors(open_map(spec['map'])[1])
    names, X = [], []
    for p in points:
        if isinstance(p[0], str) and p[0] not in found:
            raise ValueError(f'no actor {p[0]} with a place in {spec["map"]}')
        names.append(p[0] if isinstance(p[0], str) else ' '.join(f'{v:g}' for v in p[0]))
        X.append(found[p[0]]['Location'] if isinstance(p[0], str) else p[0])
    return spec, names, np.array(X, float).reshape(-1, 3), np.array([p[1:3] for p in points], float).reshape(-1, 2), size, picture, found


def run(a):
    try:
        spec, names, X, px, size, picture, found = read_points(a.points)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as x:
        print(f'{a.points}: {x}', file=sys.stderr)
        return 2
    if len(X) < 5:
        print(f'{len(X)} points are too few: at least 5, better 8 or more', file=sys.stderr)
        return 2
    half, mid, up = size[0] / 2, np.array(size) / 2, np.array([1, -1])
    r = solve(X, (px - mid) / half * up, size[0] / size[1], a.fov, a.roll)
    if r is None:
        print('no camera sees all these points; check them')
        return 1
    q, to_px = r['camera'], 1024 / 2
    off, err = r['left_out'] * to_px, r['errors'] * to_px
    F = axes(q[None])[0][0]
    fov, box = in_film(q, r['squeeze'], size[0] / size[1])
    print(f"camera at {q[0]:.1f} {q[1]:.1f} {q[2]:.1f}, yaw {np.degrees(q[3]):.2f}, pitch {np.degrees(q[4]):.2f}, roll {np.degrees(q[5]):.2f} (degrees)")
    print(f"picture: {r['kind']}, {np.degrees(2 * np.arctan(1 / q[6])):.1f} degrees wide, optical centre at "
          f"{.5 + q[7] / 2:.3f} / {.5 - q[8] / 2 * size[0] / size[1]:.3f} of its width and height")
    print(f'in a 16:9 film with {fov:.1f} degrees it fills {box[0]:.3f} to {box[2]:.3f} across and {box[1]:.3f} to {box[3]:.3f} down')
    print(f"errors for a picture 1024 pixels wide: middle {np.median(err):.1f}, left out {np.median(off):.1f}; the camera's place is known to about "
          f"{r['spread']:.0f} units")
    limit, bad = max(8., 5 * np.median(err)), 0                    # 8 = 2 pixels of a menu picture, which is 256 wide
    for n, e, o in sorted(zip(names, err, off), key=lambda i: -i[1]):
        wrong = e > limit
        bad += wrong
        print(f"  {n:24} {e:6.1f} {o:8.1f}{'   DOES NOT FIT: another lamp, or read off wrongly?' if wrong else ''}")
    ok = True
    if np.median(err) > 3 * GOOD * to_px or bad > len(X) / 3:
        ok = False
        print('NOT FOUND: the points do not agree. Check the worst ones, or give more.')
    elif r['rival'] is not None:
        ok = False
        print('NOT SURE: a camera at {:.0f} {:.0f} {:.0f} fits almost as well. Add points at other distances.'.format(*r['rival'][:3]))
    rough = ok and (np.median(off) > 3 * GOOD * to_px or r['spread'] > .1 * np.linalg.norm(X - q[:3], axis=1).min())
    if rough:
        print('ROUGH: good enough to find more points with --overlay, not to film from. Add points, near and far, and read them off exactly.')
    if a.overlay:
        P = project(q, X, r['squeeze'])[0][0] * up * half + mid
        rest = lamps(found or (actors(open_map(spec['map'])[1]) if spec.get('map') else {}))
        rest = {n: x['Location'] for n, x in rest.items() if n not in names}
        if rest:
            at, w = project(q, list(rest.values()), r['squeeze'])
            at = at[0] * up * half + mid
            rest = {n: p for n, p, z in zip(rest, at, w[0]) if z > 1 and (p >= 0).all() and (p < size).all()}
        save_overlay(a.overlay, picture, size, px, P, rest)
        print('written:', a.overlay)
    if a.out and ok:
        game = {}
        try:
            import toolkit
            game = dict(game=toolkit.INFO['game'])
        except (ImportError, OSError, KeyError, SystemExit):      # outside a toolkit: leave the game out
            pass
        shotfile.save(shotfile.new([shotfile.frame(q[:3], q[:3] + F * 1000, fov, np.degrees(q[5]))], 60, map=spec.get('map'), source='xray_spot.py',
                                   picture_in_film=box, error_px_of_1024=round(float(np.median(off)), 2), **game), a.out)
        print('written:', a.out)
    return 0 if ok and not rough else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description='Finds the camera of an old screenshot of a map.')
    sub = ap.add_subparsers(dest='command', required=True)
    m = sub.add_parser('marks', help='places you can find again in a picture')
    m.add_argument('map')
    m.add_argument('--all', action='store_true', help='items, player starts and flags too')
    m.add_argument('--picture', metavar='OUT.png', help="save the map's own menu picture")
    s = sub.add_parser('solve', help='work out the camera')
    s.add_argument('points', metavar='POINTS.json')
    s.add_argument('--out', metavar='SPOT.shot.json')
    s.add_argument('--overlay', metavar='OUT.png')
    s.add_argument('--fov', type=float)
    s.add_argument('--roll', action='store_true')
    a = ap.parse_args(argv)
    if a.command == 'solve' and a.fov is not None and not 5 < a.fov < 160:
        ap.error('--fov must lie between 5 and 160')
    return marks(a) if a.command == 'marks' else run(a)


if __name__ == '__main__':
    sys.exit(main())
