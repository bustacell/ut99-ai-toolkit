# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Blueprint marks for the X-ray renderer: a level that draws its own edges, glowing paths without gaps, crosses, rings.

  import xray_marks as M                          (next to xray_render, in a script started with blender -b ... -P)
  E = M.outline(level.pos[level.solid])           the edges of the level, without the seams inside flat walls
  M.edges(E, eye, width=4, grown=g)               one batch; g: 0..1 per edge or for all, M.wave(E, centre, t) gives it
  M.path(points, (1.5, .42, .08), 14, eye, 0, u)  a glowing path, drawn up to the share u of its length
  M.cross(p, 70, (3, .1, .1), eye, axes)          a mark at p; axes: view(...)[1]
  M.ring(p, 90, 9, (.2, 2, .6), eye, axes)

edges() returns a batch, the others a list of (batch, True): a shot takes them as lines=[(edges, False), *path, ...].
Batches are built in Python, and a shot runs once per SAMPLE: keep them per picture, see docs/XRAY.md."""
import numpy as np


# ---- geometry, works without Blender
def outline(triangles, smallest=40., flat=.98):
    """edges (n, 2, 3) of triangles (n, 3, 3): left out are edges between two triangles of one flat surface (cosine of
    the angle above `flat`) and edges shorter than `smallest`"""
    t = np.asarray(triangles, float).reshape(-1, 3, 3)
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    size = np.linalg.norm(n, axis=1)
    t, n = t[size > 1e-6], n[size > 1e-6] / size[size > 1e-6, None]
    seen = {}
    for corners, m in zip(np.rint(t).astype(int).tolist(), n):
        for u, v in ((0, 1), (1, 2), (2, 0)):
            seen.setdefault(tuple(sorted((tuple(corners[u]), tuple(corners[v])))), []).append(m)
    e = np.array([k for k, m in seen.items() if len(m) == 1 or min(m[0] @ x for x in m) <= flat], float).reshape(-1, 2, 3)
    return e[np.linalg.norm(e[:, 0] - e[:, 1], axis=1) >= smallest]


def wave(ends, centre, t, speed=3400., ragged=.25, grow=.5):
    """how far every edge has grown (0..1) at time t: from the centre outwards, a little uneven"""
    start = np.linalg.norm(np.asarray(ends).mean(1) - centre, axis=1) / speed + ragged * np.random.default_rng(3).random(len(ends))
    return np.clip((t - start) / grow, 0, 1)


def part(points, start=0., end=1.):
    """the piece of a path between two shares of its length, cut exactly there"""
    p = np.asarray(points, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    p, s = p[np.r_[True, np.diff(s) > 1e-9]], s[np.r_[True, np.diff(s) > 1e-9]]
    a, b = np.clip((start, end), 0, 1) * s[-1]
    if b - a < 1e-6:
        return np.zeros((0, 3))
    at = np.r_[a, s[(s > a) & (s < b)], b]
    return np.stack([np.interp(at, s, p[:, k]) for k in range(3)], 1)


def band(points, width, eye):
    """left and right edge (n, 3) of a strip that faces the eye; neighbours share their corners, so bends have no gaps"""
    p = np.asarray(points, float)
    s = np.cross(np.gradient(p, axis=0), np.asarray(eye, float) - p)
    s /= np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-6)
    s *= np.cumprod(np.r_[1., np.where((s[1:] * s[:-1]).sum(1) < 0, -1., 1.)])[:, None]                # no twist at a sharp bend
    return p - s * width / 2, p + s * width / 2


# ---- drawing, needs Blender
def strip(points, colour, width, eye):
    """one flat glowing strip; colour (r, g, b, a) or one per point"""
    import xray_render as X
    a, b = band(points, width, eye)
    c = np.broadcast_to(np.asarray(colour, float), (len(a), 4))
    return X.batch_for_shader(X.shader('line'), 'TRIS', dict(
        pos=X.packed(np.stack([a[:-1], b[:-1], b[1:], a[:-1], b[1:], a[1:]], 1).reshape(-1, 3)),
        color=X.packed(np.stack([c[:-1], c[:-1], c[1:], c[:-1], c[1:], c[1:]], 1).reshape(-1, 4))))


def path(points, rgb, width, eye, start=0., end=1., strength=1.):
    """a bright core with a soft glow around it, from one share of the length to another"""
    p = part(points, start, end)
    if len(p) < 2 or strength <= 0:
        return []
    return [(strip(p, (*(np.array(rgb) * m), a * strength), width * w, eye), True) for m, a, w in ((1, .07, 7), (1, .16, 3.2), (1.8, .95, 1))]


def edges(ends, eye, width, rgb=(.34, .74, 1.3), alpha=.34, grown=1.):
    """the lines of a blueprint; edges that are still growing are brighter. None when nothing is there yet"""
    import xray_render as X
    e, g = np.asarray(ends, float), np.broadcast_to(np.asarray(grown, float), (len(ends),))
    e, g = e[g > 0], g[g > 0]
    if not len(e):
        return None
    m, new = e.mean(1, keepdims=True), 4 * g * (1 - g)
    c = np.zeros((len(e), 2, 4))
    c[..., :3], c[..., 3] = np.array(rgb) * (1 + .8 * new)[:, None, None], (g * (alpha + .6 * new))[:, None]
    return X.ribbons(m + (e - m) * g[:, None, None], c, width, eye)


def cross(p, size, rgb, eye, axes, strength=1.):
    """an X that faces the camera, `size` from the middle to the tips along each axis"""
    p, r, u = np.asarray(p, float), np.asarray(axes[0]) * size, np.asarray(axes[1]) * size
    return [(strip([p + s * (r + k * u) for s in (-1, 1)], (*(np.array(rgb) * strength * m), a), size * w, eye), True)
            for k in (1, -1) for m, a, w in ((.5, .25, .8), (1, 1, .32))]


def ring(p, radius, width, rgb, eye, axes, alpha=.9):
    t = np.linspace(0, 2 * np.pi, 73)[:, None]
    return [(strip(np.asarray(p, float) + radius * (np.cos(t) * axes[0] + np.sin(t) * axes[1]), (*rgb, alpha), width, eye), True)]
