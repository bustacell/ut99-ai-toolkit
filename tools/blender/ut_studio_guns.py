r"""The weapons of UT99 with real openings in their barrels, for UT Studio (ut_studio.py).

  hand.hold(gun(r'X:\UT\System\Botpack.u', 'FlakHand'))          instead of Model.load(..., round=1, crease=38)
  python tools\blender\ut_studio_guns.py OUT.jpg                  all of them from the front; --closed: as in the game

The hand models of 1999 end in a flat plate with the holes painted on. In new light the paint shines like a lid. gun()
cuts the plate open there and puts a dark tube behind every hole; the rest of the weapon stays as it is, in every frame
of its animation. A weapon without a barrel, or from another package, comes as Model.load gives it, with hard edges.

Needs shapely 2.1 or newer (pip install shapely). Without it the barrels stay closed, and it says so once.
"""
import argparse
import functools
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ut_studio import UNLIT, Camera, Lamp, Model, Stage, move, save  # noqa: E402

AROUND = 40                                              # corners of a hole


def ring(centre, up, radius, turn, n):
    """n round holes in a circle, the first one at turn degrees"""
    a = np.radians(turn + np.arange(n) * 360 / n)
    return [(centre + radius[0] * np.cos(x), up + radius[0] * np.sin(x), radius[1], radius[1]) for x in a]


# in the units of the mesh: y, z of the middle, half width, half height
HOLES = {
    'WHHand': [(0, 4.87, 3.75, 2.8)],
    'WHPick': 'WHHand',                                  # the same weapon in another size
    'FlakHand': [(-0.9, 8.0, 3.45, 3.35)],
    'EightHand': ring(1.65, 5.46, (3.3, 1.3), 30, 6),
    'MiniHand': [(y, z, 0.95, 0.95) for y, z in ((0.35, 4.75), (3.0, 2.75), (-2.4, 2.75), (2.0, -0.2), (-1.35, -0.2))],
    'PulseGun3rd': [(-0.09, 15.3, 2.05, 2.05)] + [(y, z, 1.02, 1.02) for y, z in (
        (-2.006, 19.745), (2.052, 19.745), (4.502, 16.988), (4.043, 12.701), (1.134, 10.786), (-1.853, 10.786),
        (-4.303, 13.313), (-4.227, 17.142))],
    'AutoHand': [(-0.02, 4.5, 0.66, 0.66)],
    'ASMD2hand': [(1.0, 3.72, 1.3, 0.55)],
    'RifleHand': [(0.84, 5.1, 0.46, 0.46)]}
SPLINTERS = {'EightHand': [9, 24, 25]}                   # faces that stick out of the muzzle


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def plate(model):
    """The faces at the front end that look forward"""
    corners = model.frames[0][model.tris]
    n = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(n, axis=1)
    x = model.frames[0][model.used][:, 0]
    front = corners[:, :, 0].min(1) > x.max() - 0.12 * np.ptp(x)
    return np.where((np.abs(n[:, 0]) > 0.7 * size) & front & (size > 0.02))[0]


def again(model, frames, tris, uv, slot, flags, skins):
    """The same model with other faces"""
    return Model(frames, tris, uv, slot, flags, skins, model.sequences, model.hand, model.name, model.round, model.crease,
                 model.bump, model.metal, model.tile, model.detail, notes=model.notes)


def opened(model, holes):
    """A model with round holes [(y, z, half width, half height)] in the plate at its front end"""
    from shapely import constrained_delaunay_triangles
    from shapely.geometry import Polygon
    cap, first = plate(model), model.frames[0]
    if not len(cap):
        return model
    around = np.linspace(0, 2 * np.pi, AROUND, endpoint=False)
    rims = [np.c_[y + a * np.cos(around), z + b * np.sin(around)] for y, z, a, b in holes]
    made, back, tris, uv, slot, flags = [], [], [], [], [], []

    def part(tri, q):
        """Shares of the three corners in the point q of the plate: they hold in every frame"""
        return np.linalg.solve(np.vstack([first[tri][:, 1:].T, np.ones(3)]), np.r_[q, 1.0])

    def corner(tri, share, behind=0.0):
        made.append((tri, share))
        back.append(behind)
        return len(first) + len(made) - 1

    for i in cap:                                        # the plate without the holes, painted as before
        tri = model.tris[i]
        rest = Polygon(first[tri][:, 1:])
        for r in rims:
            rest = rest.difference(Polygon(r))
        side = np.sign(cross(first[tri[1]][1:] - first[tri[0]][1:], first[tri[2]][1:] - first[tri[0]][1:]))
        for piece in getattr(rest, 'geoms', [rest]):
            if piece.is_empty or piece.geom_type != 'Polygon' or piece.area < 1e-6:
                continue
            for small in constrained_delaunay_triangles(piece).geoms:
                q = np.array(small.exterior.coords)[:3]
                if np.sign(cross(q[1] - q[0], q[2] - q[0])) != side:
                    q = q[::-1]
                shares = [part(tri, x) for x in q]
                tris.append([corner(tri, s) for s in shares])
                uv.append([s @ model.uv[i] for s in shares])
                slot.append(model.slot[i])
                flags.append(model.flags[i])

    metal, tube, end = (max(model.skins) + 1 + k for k in range(3))
    for (y, z, a, b), rim in zip(holes, rims):           # a bright rim, a tube that gets darker, a black end
        near = [model.tris[max(cap, key=lambda i: min(part(model.tris[i], q)))] for q in rim]
        rows = [[corner(t, part(t, (y, z) + (q - (y, z)) * wide), -deep * min(a, b)) for t, q in zip(near, rim)]
                for wide, deep in ((1.0, 0), (0.93, 0.09), (0.90, 0.5), (0.88, 1.3), (0.86, 3.0))]
        for row, then, skin, (v0, v1) in zip(rows, rows[1:], (metal, tube, tube, end),
                                             ((0.5, 0.5), (0.05, 0.45), (0.45, 0.95), (0.5, 0.5))):
            for j in range(AROUND):
                e = (j + 1) % AROUND
                tris += [[row[j], then[j], row[e]], [row[e], then[j], then[e]]]
                uv += [[(0.5, v0), (0.5, v1), (0.5, v0)], [(0.5, v0), (0.5, v1), (0.5, v1)]]
                slot += [skin] * 2
                flags += [UNLIT if skin == end else 0] * 2
        for j in range(1, AROUND - 1):
            tris.append([rows[-1][0], rows[-1][j], rows[-1][j + 1]])
            uv.append([(0.5, 0.5)] * 3)
            slot.append(end)
            flags.append(UNLIT)

    new = np.stack([np.stack([s @ f[t] for t, s in made]) for f in model.frames])
    new[:, :, 0] += back
    dark = np.full((64, 64, 4), 255, np.uint8)
    dark[:, :, :3] = np.linspace(16, 2, 64)[:, None, None]
    skins = {**model.skins, metal: np.full((8, 8, 4), (96, 94, 92, 255), np.uint8), tube: dark,
             end: np.full((8, 8, 4), (1, 1, 1, 255), np.uint8)}
    keep = np.ones(len(model.tris), bool)
    keep[cap] = False
    return again(model, np.concatenate([model.frames, new], 1), *(np.concatenate([old[keep], np.array(more)]) for old, more in (
        (model.tris, tris), (model.uv, uv), (model.slot, slot), (model.flags, flags))), skins)


def fitted(model, other, holes):
    """The holes of the same weapon in another size"""
    (lo, hi), (a, b) = (((p := m.frames[0][m.tris[plate(m)]].reshape(-1, 3)[:, 1:]).min(0), p.max(0)) for m in (other, model))
    k = (b - a) / (hi - lo)
    return [(*(a + (np.array(h[:2]) - lo) * k), *(np.array(h[2:]) * k)) for h in holes]


@functools.lru_cache(None)
def can_cut():
    try:
        from shapely import constrained_delaunay_triangles  # noqa: F401
        return True
    except ImportError:
        print('STUDIO: the barrels stay closed, this needs shapely 2.1 or newer (pip install -U shapely)', flush=True)
        return False


def gun(package, name, skins=None, **kw):
    """A weapon with hard edges and open barrels. Same arguments as Model.load"""
    def load(mesh):
        m = Model.load(package, mesh, skins, **{'round': 1, 'crease': 38, **kw})
        keep = np.ones(len(m.tris), bool)
        keep[SPLINTERS.get(mesh, [])] = False
        return m if keep.all() else again(m, m.frames, m.tris[keep], m.uv[keep], m.slot[keep], m.flags[keep], m.skins)
    known = {k.lower(): k for k in HOLES}.get(name.lower())
    if not known or os.path.basename(package).lower() != 'botpack.u' or not can_cut():
        return Model.load(package, name, skins, **{'round': 1, 'crease': 38, **kw})
    model, holes = load(known), HOLES[known]
    return opened(model, fitted(model, load(holes), HOLES[holes]) if isinstance(holes, str) else holes)


def main():
    from assetpaths import CFG
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('--ut', default=CFG.get('utRoot', ''), help='folder of the game (default: config.json)')
    ap.add_argument('--closed', action='store_true', help='as in the game, to compare')
    ap.add_argument('--turn', type=float, default=22, help='degrees, 0 = straight into the barrel')
    a = ap.parse_args()
    package, stage, shown = os.path.join(a.ut, 'System', 'Botpack.u'), Stage(480, 400, 32), []
    stage.floor = None
    for name in HOLES:
        model = Model.load(package, name, round=1, crease=38) if a.closed else gun(package, name)
        stage.actors.clear()
        actor = stage.add(model, move(turn=a.turn))
        lo, hi = actor.bounds()
        v = model.frames[0][model.tris[plate(model)]].reshape(-1, 3) if a.closed else model.frames[0][model.used]
        front = v[v[:, 0] > v[:, 0].max() - 0.05 * np.ptp(model.frames[0][model.used][:, 0])]
        middle = actor.place[:3, :3] @ ((front.min(0) + front.max(0)) / 2)
        wide = float(np.linalg.norm(np.ptp(front[:, 1:], axis=0)))
        stage.lamps = [Lamp(tuple(middle + np.array((6, 4, 5)) * wide), (3, 2.8, 2.5), 30 * wide, wide)]
        shown.append(stage.picture(Camera(middle + np.array((5, 0, 0.7)) * wide, middle, 22)))
    shown += [np.zeros_like(shown[0])] * (-len(shown) % 3)
    save(a.out, np.vstack([np.hstack(shown[i:i + 3]) for i in range(0, len(shown), 3)]))
    print(f'OK {a.out}: {", ".join(HOLES)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
