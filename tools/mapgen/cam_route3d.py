"""Plan a camera flight through the free space of a map in three dimensions: up and down stairs, shafts and lifts, past
the places you name, close to the floor where the players are, and never through a wall.

  python cam_route3d.py PLAN OUT --via 900,1470,-1195 [--via ...]        a flythrough.py plan as the rough route
  python cam_route3d.py GEO.json OUT --map NAME --via A --via B [...]    from the first place to the last, in this order

OUT gets flight.shot.json, flight.keys.txt and route.json (Render-Flythrough.ps1 -Plan OUT flies it), route3d.png
(seen from above, coloured by height) and check.json. Nothing is written when the finished flight fails the check.

1. The surfaces are drawn into a grid of cells; every free cell knows its distance to the closest surface.
2. A* finds the way from place to place through cells with enough room. It prefers wide spaces and a low height.
3. The way is rounded off, never closer to a surface than allowed.
4. The view follows the flight, but turns to where the picture is open instead of staring at a wall.
5. The curve the game will really fly is checked against the exact surfaces, frame by frame.

geo.json holds the walls only. Doors, lifts and decorations (meshes) are not in it: look at the first take.
"""
import argparse
import heapq
import json
import math
import os
import sys

import numpy as np
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import cam_check  # noqa: E402
import flythrough  # noqa: E402
import shotfile  # noqa: E402

MAX_CELLS = 25e6                                                         # about 1 GB of memory
STEPS = [(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if (i, j, k) != (0, 0, 0)]


class Space:
    """The free space around some points, as a grid of cells."""

    def __init__(self, geo, points, room, cell=20.0, around=(400.0,)):
        points, self.cell = np.asarray(points, float), cell
        for reach in around:                                             # uu around the points; the first that fits
            self.lo = np.maximum(points.min(0) - reach, geo.lo.min(0) - cell * 2)
            hi = np.minimum(points.max(0) + reach, geo.hi.max(0) + cell * 2)
            shape = tuple(int(n) + 1 for n in np.ceil((hi - self.lo) / cell))
            if np.prod(shape, dtype=float) <= MAX_CELLS:
                break
        else:
            raise SystemExit(f'the grid would have {np.prod(shape, dtype=float) / 1e6:.0f} million cells: use a larger '
                             f'--cell (now {cell:g}) or places that are closer together')
        wall = np.zeros(shape, bool)
        for t in geo.tri:
            if (t.max(0) < self.lo).any() or (t.min(0) > hi).any():
                continue
            longest = max(np.linalg.norm(t[a] - t[b]) for a, b in ((0, 1), (1, 2), (2, 0)))
            n = int(longest / (cell * .45)) + 2                          # points closer together than half a cell
            i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
            i, j = i[i + j <= n] / n, j[i + j <= n] / n
            self._mark(wall, t[0] + i[:, None] * (t[1] - t[0]) + j[:, None] * (t[2] - t[0]))
        for x, y, z, r in geo.spheres:                                   # flag bases
            g = np.mgrid[-r:r + 1:cell / 2, -r:r + 1:cell / 2, -r:r + 1:cell / 2].reshape(3, -1).T
            self._mark(wall, g[np.linalg.norm(g, axis=1) <= r] + (x, y, z))
        self.dist = (ndimage.distance_transform_edt(~wall) * cell).astype(np.float32)
        free = self.dist >= room
        for a in range(3):
            free[(slice(None),) * a + ([0, -1],)] = False
        self.room, self.parts = room, ndimage.label(free, np.ones((3, 3, 3)))[0]
        self.height, run = np.zeros(shape, np.float32), np.full(shape[:2], 400.0)     # over the floor below
        for z in range(shape[2]):
            run = np.where(wall[:, :, z], 0, run + cell)
            self.height[:, :, z] = run
        self.free = free

    def _mark(self, wall, points):
        q = np.rint((points - self.lo) / self.cell).astype(int)
        wall[tuple(q[((q >= 0) & (q < wall.shape)).all(1)].T)] = True

    def index(self, p):
        return tuple(int(v) for v in np.clip(np.rint((np.asarray(p, float) - self.lo) / self.cell), 0, np.array(self.dist.shape) - 1))

    def world(self, q):
        return np.asarray(q) * self.cell + self.lo

    def choose(self, points):
        """Keep the connected part of the space that most of the points lie in, and learn the way into it."""
        near = ndimage.distance_transform_edt(self.parts == 0, return_distances=False, return_indices=True)
        own = [self.parts[tuple(near[(slice(None),) + self.index(p)])] for p in points]
        self.free = self.parts == np.bincount(own).argmax()
        if not self.free.any() or not max(own):
            raise SystemExit('no free space around these places: use a smaller --margin')
        self.near = ndimage.distance_transform_edt(~self.free, return_distances=False, return_indices=True)

    def snap(self, p):
        """the free cell closest to a point"""
        return tuple(int(v) for v in self.near[(slice(None),) + self.index(p)])

    def clearance(self, points):
        return ndimage.map_coordinates(self.dist, ((points - self.lo) / self.cell).T, order=1, mode='nearest')

    def way(self, a, b, low=110.0):
        """A* from cell a to cell b; every step costs its length, more near walls and high above the floor"""
        steps = [(n, math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)) for n in STEPS]
        cost, came, heap, done = {a: 0.0}, {}, [(0.0, a)], set()
        while heap:
            u = heapq.heappop(heap)[1]
            if u == b:
                break
            if u in done:
                continue
            done.add(u)
            for n, length in steps:
                v = (u[0] + n[0], u[1] + n[1], u[2] + n[2])
                if v in done or not self.free[v]:
                    continue
                c = cost[u] + length * (1 + max(0.0, 130 - self.dist[v]) / 50 + max(0.0, self.height[v] - low) / 60)
                if c < cost.get(v, math.inf):
                    cost[v], came[v] = c, u
                    heapq.heappush(heap, (c + math.dist(v, b), v))
        else:
            raise SystemExit('no way between two places')                # cannot happen inside one connected part
        out = [b]
        while out[-1] != a:
            out.append(came[out[-1]])
        return out[::-1]


def insert(places, extra):
    """put a place into a list of places where the detour is smallest; -> its position"""
    d = [math.dist(a, extra) + math.dist(extra, b) - math.dist(a, b) for a, b in zip(places, places[1:])]
    k = int(np.argmin(d)) + 1
    places.insert(k, extra)
    return k


def without_spurs(points, must, near=24.0, far=2200.0):
    """leave out detours that come back to the same place, unless a place in `must` (indices) lies on them"""
    i, keep = 0, []
    must = np.sort(np.asarray(list(must), int))
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    while i < len(points):
        keep.append(i)
        end = int(np.searchsorted(s, s[i] + far))
        k = np.searchsorted(must, i, 'right')
        if k < len(must):
            end = min(end, must[k] + 1)
        back = np.nonzero((np.linalg.norm(points[i + 1:end] - points[i], axis=1) < near) & (s[i + 1:end] - s[i] > near * 5))[0]
        i += 1 + (int(back[-1]) if len(back) else 0)
    return points[keep]


def even(points, step):
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    k = np.r_[True, np.diff(s) > 1e-6]
    t = np.linspace(0, s[-1], max(int(round(s[-1] / step)), 1) + 1)
    return np.stack([np.interp(t, s[k], points[k, a]) for a in range(3)], 1)


def round_off(points, clearance, room, hold=(), spare=25.0):
    """smooth a way; a point only moves where it keeps its room. First the way is pulled tight, `spare` uu further from
    the walls than needed where there is space; then its corners become curves, and where a curve comes too close to a
    wall it is pushed away as a whole. The places in `hold` stay on the way while it is pulled tight, or it would leave
    every side room again"""
    q = even(points, 12.0)
    for n in range(600):
        if n % 100 == 0:
            q = even(q, 12.0)
            fixed = [0, len(q) - 1, *(int(np.linalg.norm(q - h, axis=1).argmin()) for h in hold)]
        goal, least = ndimage.gaussian_filter1d(q, 6, axis=0, mode='nearest'), np.clip(clearance(q), room, room + spare)
        goal[fixed] = q[fixed]
        for share in (1.0, .4, .12):                                     # all the way, or as far as there is room
            to = q + share * (goal - q)
            ok = clearance(to) >= least
            q[ok] = goal[ok] = to[ok]
    q = even(q, 8.0)
    axes, soft = np.eye(3) * 8.0, lambda x, width: ndimage.gaussian_filter1d(x, width, axis=0, mode='nearest')
    for n in range(90):
        to = soft(q, 5) if n < 60 else q                                 # the last passes only push
        away = np.stack([clearance(to + e) - clearance(to - e) for e in axes], 1)
        away /= np.maximum(np.linalg.norm(away, axis=1, keepdims=True), 1e-6)
        push = soft(np.clip(room - clearance(to), 0, None)[:, None] * away, 4)
        if n >= 60 and not push.any():
            break
        to = to + 1.5 * push
        to[0], to[-1] = q[0], q[-1]
        q = to
    return even(q, 8.0)


def direction(yaw, pitch):
    return np.stack([np.cos(yaw) * np.cos(pitch), np.sin(yaw) * np.cos(pitch), np.sin(pitch) + 0 * np.asarray(yaw)], -1)


def gaze(geo, q, ahead=.35, every=36, yaws=36, reach=1800.0):
    """unit view directions for a way with a point every 8 uu. At spots along the way every yaw gets a mark: how far the
    whole picture sees, minus walls right in front, minus the turn away from the flight (weight `ahead`). The best chain
    of yaws with a limited turn per spot wins (dynamic programming)."""
    spots, ys = np.arange(0, len(q), every), np.arange(yaws) * 2 * np.pi / yaws
    mark, tilt = np.full((len(spots), yaws), -np.inf), np.zeros((len(spots), yaws))
    for n, g in enumerate(spots):
        d = q[min(g + 50, len(q) - 1)] - q[max(0, min(g, len(q) - 40))]
        flight, climb = np.arctan2(d[1], d[0]), float(np.clip(np.arctan2(d[2], np.hypot(d[0], d[1])) * .5 - .1, -.42, .2))
        off = np.abs((ys - flight + np.pi) % (2 * np.pi) - np.pi)
        for less, pitch in ((0, climb), (.12, climb / 2), (.12, .05), (.12, -.2)):
            see = np.array([[min(geo.ray(q[g], v, reach)[0], reach) for v in direction(ys, pitch + e)] for e in (-.25, .05, .3)])
            view = np.stack([np.roll(see, k, 1) for k in range(-4, 5)])                        # 9 x 3 rays: the picture
            m = np.sqrt(view).mean((0, 1)) ** 2 / 700 - 2.2 * (view < 320).mean((0, 1)) - .8 * (see[1] < 350) - ahead * off ** 2 - less
            tilt[n], mark[n] = np.where(m > mark[n], pitch, tilt[n]), np.maximum(m, mark[n])
    best, came = mark.copy(), np.zeros(mark.shape, int)
    for n in range(1, len(spots)):
        c = np.stack([np.roll(best[n - 1], k) - .035 * k * k for k in range(-4, 5)])
        came[n] = (np.arange(yaws) - (c.argmax(0) - 4)) % yaws
        best[n] = mark[n] + c.max(0)
    j = [int(best[-1].argmax())]
    for n in range(len(spots) - 1, 0, -1):
        j.append(int(came[n][j[-1]]))
    j, t = j[::-1], np.arange(len(q))
    yaw = ndimage.gaussian_filter1d(np.interp(t, spots, np.unwrap(ys[j])), 30, mode='nearest')
    pitch = ndimage.gaussian_filter1d(np.interp(t, spots, tilt[range(len(spots)), j]), 40, mode='nearest')
    return direction(yaw, pitch)


def places_of_plan(folder, every=650.0):
    """places along the flight of a flythrough.py plan, and its map"""
    f = json.load(open(os.path.join(folder, 'flight.frames.json'), encoding='utf-8'))
    p = np.array([x['p'] for x in (f['frames'] if isinstance(f, dict) else f)], float)
    route = os.path.join(folder, 'route.json')
    name = json.load(open(route, encoding='utf-8')).get('map') if os.path.exists(route) else None
    q = even(p, 8.0)
    return [tuple(x) for x in np.concatenate([q[:-1:max(int(every / 8), 1)], q[-1:]])], name


def direction_to(f):
    d = np.asarray(f['at'], float) - np.asarray(f['p'], float)
    return d / np.linalg.norm(d)


def draw(path, geo, q, via):
    from PIL import Image, ImageDraw
    lo, hi = q[:, :2].min(0) - 500, q[:, :2].max(0) + 500
    s = 1400 / max(hi - lo)
    im = Image.new('RGB', tuple(int(v) for v in (hi - lo) * s), (12, 14, 20))
    d = ImageDraw.Draw(im)
    f = lambda p: tuple((np.asarray(p)[:2] - lo) * s)   # noqa: E731
    for t in geo.tri[np.abs(geo.n[:, 2]) < .3]:
        d.line([f(t[0]), f(t[1]), f(t[2])], fill=(52, 62, 84))
    h = (q[:, 2] - q[:, 2].min()) / max(np.ptp(q[:, 2]), 1)
    for a, b, k in zip(q, q[1:], h):
        d.line([f(a), f(b)], fill=(int(60 + 195 * k), int(200 - 60 * k), int(255 - 215 * k)), width=4)
    for p, colour in [(q[0], (90, 255, 120)), *((v, (255, 70, 70)) for v in via)]:
        x, y = f(p)
        d.ellipse((x - 8, y - 8, x + 8, y + 8), outline=colour, width=3)
    im.save(path)


def place(text):
    try:
        x, y, z = (float(v) for v in text.split(','))
    except ValueError:
        raise argparse.ArgumentTypeError(f'{text!r} is not x,y,z')
    return x, y, z


def joined(argv):
    """'--via -5,2,3' as one word: argparse takes a value that begins with a minus for an option"""
    out = []
    for v in argv:
        out[-1:] = [f'--via={v}'] if out and out[-1] == '--via' else [*out[-1:], v]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source', help='folder of a flythrough.py plan, or a geo.json (ut_map.py)')
    ap.add_argument('out')
    ap.add_argument('--via', type=place, action='append', default=[], metavar='X,Y,Z', help='a place to fly past; repeat it')
    ap.add_argument('--map', help='name of the map (a plan knows it)')
    ap.add_argument('--speed', type=float, default=400.0, help='uu/s, the same all the way (a player runs at 400)')
    ap.add_argument('--margin', type=float, default=40.0, help='closest the camera may come to a surface (uu)')
    ap.add_argument('--low', type=float, default=110.0, help='preferred height over the floor (uu)')
    ap.add_argument('--ahead', type=float, default=.35, help='how strictly the view follows the flight (0 = freely)')
    ap.add_argument('--cell', type=float, default=20.0, help='size of a grid cell (uu)')
    ap.add_argument('--fov', type=float, default=90.0)
    ap.add_argument('--fps', type=int, default=60)
    ap.add_argument('--kdt', type=float, default=.05, help='seconds between camera keys')
    a = ap.parse_args(joined(sys.argv[1:] if argv is None else argv))
    plan = os.path.isdir(a.source)
    if plan and os.path.abspath(a.source) == os.path.abspath(a.out):
        ap.error('OUT would overwrite the plan: name another folder')
    if not plan and len(a.via) < 2:
        ap.error('a geo.json needs --via at least twice: the first and the last place')
    geo = cam_check.Geo(os.path.join(a.source, 'geo.json') if plan else a.source)
    rough, name = places_of_plan(a.source) if plan else (list(a.via), None)
    name = a.map or name
    if not name:
        ap.error('which map is it? --map NAME')

    room = a.margin + a.cell                                             # a wall can lie up to a cell beside its cell
    space = Space(geo, rough + a.via, room, a.cell, (400,) if plan else (8000, 4000, 2000, 1000, 400))      # a way may lead far round
    space.choose(rough + a.via)
    cells = [space.snap(p) for p in rough]
    stops = [cells[0]]
    if plan:
        stops += [c for b, c in zip(cells, cells[1:]) if math.dist(b, c) * a.cell > 200]
        must = [space.snap(p) for p in a.via]
        if len(stops) < 2:
            ap.error('the plan has no flight')
        for m in must:
            insert(stops, m)
    else:
        stops, must = cells, cells
    far = [(v, math.dist(v, space.world(space.snap(v)))) for v in a.via]
    for v, d in far:
        if d > a.margin + 100:
            print(f'warning: {v} cannot be reached; the closest free spot is {d:.0f} uu away')
    way = [stops[0]]
    for b, c in zip(stops, stops[1:]):
        way += space.way(b, c, a.low)[1:]
    q = np.array([space.world(c) for c in way])
    q = without_spurs(q, [i for i, c in enumerate(way) if c in set(must)])
    q = round_off(q, space.clearance, room - 4, [space.world(m) for m in must])
    if len(q) < 60:
        raise SystemExit('the flight is shorter than 500 uu')
    look = gaze(geo, q, a.ahead)

    seconds = (len(q) - 1) * np.linalg.norm(np.diff(q, axis=0), axis=1).mean() / a.speed
    at = np.linspace(0, len(q) - 1, int(seconds * a.fps) + 1)
    p, v = (np.stack([np.interp(at, np.arange(len(q)), x[:, k]) for k in range(3)], 1) for x in (q, look))
    shot = shotfile.new([dict(p=x, at=x + 300 * y, fov=a.fov) for x, y in zip(p, v)], a.fps, game='ut99', map=name,
                        name='flight', source='cam_route3d.py')
    kdt = max(a.kdt, math.ceil(seconds / 2047 * 1000) / 1000)
    flown = flythrough.captured(shotfile.to_keys(shot, kdt), kdt, a.fps)              # the curve through the keys
    rows = flythrough.fast_check(geo, flown, a.margin)
    bad, x = [r for r in rows if r['bad']], np.array([f['p'] for f in flown])
    view = [min(geo.ray(np.array(f['p']), direction_to(f), 3000.0)[0], 3000.0) for f in flown[::20]]
    report = dict(map=name, seconds=round(seconds, 1), length=round(seconds * a.speed), frames=len(rows), bad=len(bad),
                  closest=min(r['near'] for r in rows), view_ahead=round(float(np.median(view))),
                  wall_in_front=round(float(np.mean(np.array(view) < 300)), 3), **flythrough.smoothness(flown, a.fps),
                  places=[dict(place=p_, passed_at=round(float(np.linalg.norm(x - p_, axis=1).min())),
                               second=round(float(np.linalg.norm(x - p_, axis=1).argmin()) / a.fps, 1)) for p_ in a.via])
    print(json.dumps(report, indent=1))
    if bad:
        raise SystemExit(f'NOT SAFE, nothing written: {len(bad)} frames, the first at {bad[0]["i"] / a.fps:.1f} s '
                         f'({", ".join(bad[0]["bad"])}). Try a smaller --cell or --kdt.')
    os.makedirs(a.out, exist_ok=True)
    shotfile.save(shot, os.path.join(a.out, 'flight.shot.json'))
    shotfile.plan(shot, a.out, kdt)
    json.dump(report, open(os.path.join(a.out, 'check.json'), 'w', encoding='utf-8'), indent=1)
    draw(os.path.join(a.out, 'route3d.png'), geo, q, a.via)
    print('written to', a.out)


if __name__ == '__main__':
    main()
