# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Camera math of the X-ray renderer, without Blender: view matrix, the playable part of a level, a turn around it.
Everything is in the game's own coordinates (X forward, Y right, Z up; a left-handed system)."""
import math

import numpy as np


def view(eye, look, fov, aspect, roll=0., near=4., far=200000., shift=(0., 0.), axes=None):
    """-> (world to clip space 4x4, (right, up, forward)). fov: horizontal, degrees; roll turns the camera clockwise;
    shift moves the picture by that much of its half size (for anti-aliasing); axes replace look and roll"""
    eye = np.asarray(eye, float)
    if axes is None:
        f = np.asarray(look, float) - eye
        n = np.linalg.norm(f)
        if n < 1e-9:
            raise ValueError('the camera looks at its own position')
        f /= n
        r = np.array([-f[1], f[0], 0.])
        r = r / np.linalg.norm(r) if np.linalg.norm(r) > 1e-6 else np.array([0., 1., 0.])     # straight up or down
        u = np.cross(f, r)
        if roll:
            c, s = math.cos(math.radians(roll)), math.sin(math.radians(roll))
            r, u = c * r - s * u, s * r + c * u
        axes = r, u, f
    r, u, f = axes
    V = np.eye(4)
    V[:3, :3] = r, u, -np.asarray(f)
    V[:3, 3] = -V[:3, :3] @ eye
    P, x = np.zeros((4, 4)), 1 / math.tan(math.radians(fov) / 2)
    P[0, 0], P[1, 1], P[0, 2], P[1, 2] = x, x * aspect, shift[0], shift[1]
    P[2, 2], P[2, 3], P[3, 2] = -(far + near) / (far - near), -2 * far * near / (far - near), -1
    return P @ V, axes


def playable(pos, solid, starts, cell=1024.):
    """which triangles pos (n, 3, 3) belong to the part of the level where the players start, and not to rooms of its
    own far away (sky rooms, rooms behind a teleporter, leftovers): everything that hangs together with gaps under one
    or two cells. solid: the triangles that count as level; the rest is kept when it lies inside the result"""
    lo, hi = np.floor(pos.min(1) / cell).astype(int), np.floor(pos.max(1) / cell).astype(int)
    filled = set()
    for a, b in {(tuple(a), tuple(b)) for a, b in zip(lo[solid], hi[solid])}:
        if np.prod(np.subtract(b, a) + 1) < 4096:
            filled.update((x, y, z) for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for z in range(a[2], b[2] + 1))
    near = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
    todo = [tuple(np.add(c, d)) for c in {tuple(np.floor(np.divide(s, cell)).astype(int)) for s in starts} for d in near]
    seen = filled.intersection(todo)
    todo = list(seen)
    while todo:
        c = todo.pop()
        new = {(c[0] + x, c[1] + y, c[2] + z) for x, y, z in near} & filled - seen
        seen |= new
        todo += new
    if not seen:                                                  # no start in the map, or it hangs in empty space
        return np.ones(len(pos), bool)
    s = np.array(sorted(seen))
    c = np.floor(pos.mean(1) / cell).astype(int)
    return ((c >= s.min(0)) & (c <= s.max(0))).all(1) & (~solid | np.array([tuple(x) in seen for x in c]))


def around(points, seconds, fps, turn=360., start=-120., height=25., distance=1.08, fov=50., aspect=16 / 9):
    """frames of a turn around points (n, 3): height in degrees (negative = from below); at distance 1 they just stay in the
    picture all the way round"""
    points = np.asarray(points, float).reshape(-1, 3)
    if not len(points):
        raise ValueError('nothing to look at')
    c, h, n = (points.min(0) + points.max(0)) / 2, math.radians(height), max(1, round(seconds * fps))
    q, wide = np.unique(points - c, axis=0), math.tan(math.radians(fov) / 2)

    def side(i):
        a = math.radians(start + turn * i / n)
        return np.array([math.cos(a) * math.cos(h), math.sin(a) * math.cos(h), math.sin(h)])
    need = 0.
    for i in sorted({round(k * (n - 1) / 48) for k in range(49)}):
        r, u, f = view(side(i), (0, 0, 0), fov, aspect)[1]
        need = max(need, np.max(np.maximum(abs(q @ r) / wide, abs(q @ u) * aspect / wide) - q @ f))
    return [dict(p=(c + distance * max(need, 1.) * side(i)).tolist(), at=c.tolist(), fov=fov, roll=0.) for i in range(n)]


def halton(i, base):
    """evenly spread numbers 0..1 for sub-pixel positions, the same in every run"""
    f, r = 1., 0.
    while i > 0:
        f /= base
        r += f * (i % base)
        i //= base
    return r
