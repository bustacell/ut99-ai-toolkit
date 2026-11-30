"""Find z-fighting: surfaces that overlap in (almost) the same plane and can be seen from the same side.

Shared by the map check (tools/mapgen/map_check.py, compiled UT maps) and the Blender scene check
(tools/blender/scene_zcheck.py). Needs numpy only, so it also runs inside Blender.

A polygon is a dict:
  v       vertices in order, flat and convex
  n       normal (any length), pointing to the visible side
  two     True when it is drawn from both sides
  opaque  False for translucent / masked surfaces (they never hide what is behind them)
  name    for the report (texture, object, material)
  surf    optional id: pieces of one original face show the same picture and never fight each other

Overlaps buried inside an object (inner end faces of ring segments) are returned with visible=False: from there most
rays meet an opaque one-sided surface from behind. Gaps are measured inside the overlap, not at far corners.
"""
import numpy as np


def newell(p):
    """Unit normal of a polygon from its winding, None when it has no area."""
    p = np.asarray(p, float)
    if len(p) < 3:
        return None
    d = p - p[0]
    n = np.cross(d, np.roll(d, -1, axis=0)).sum(0)
    length = np.linalg.norm(n)
    return n / length if length > 1e-8 else None


def poly_area(p):
    """Signed area of a 2D polygon."""
    return sum(p[k - 1][0] * p[k][1] - p[k][0] * p[k - 1][1] for k in range(len(p))) / 2 if len(p) > 2 else 0.0


def clip_convex(a, b):
    """Intersection of two convex 2D polygons (lists of (x, y), any winding)."""
    if poly_area(b) < 0:
        b = b[::-1]
    out = list(a)
    for i in range(len(b)):
        p, q = b[i], b[(i + 1) % len(b)]
        ex, ey = q[0] - p[0], q[1] - p[1]
        src, out = out, []
        for k in range(len(src)):
            s, e = src[k - 1], src[k]
            ds = ex * (s[1] - p[1]) - ey * (s[0] - p[0])
            de = ex * (e[1] - p[1]) - ey * (e[0] - p[0])
            if (ds >= 0) != (de >= 0):
                t = ds / (ds - de)
                out.append((s[0] + t * (e[0] - s[0]), s[1] + t * (e[1] - s[1])))
            if de >= 0:
                out.append(e)
    return out


def ray_tri(o, d, T):
    """Moller-Trumbore, two-sided: hit distance per triangle (inf when missed)."""
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    h = np.cross(d, e2)
    a = np.einsum("ij,ij->i", e1, h)
    ok = np.abs(a) > 1e-12
    f = np.where(ok, 1.0 / np.where(ok, a, 1), 0)
    s = o - T[:, 0]
    u = f * np.einsum("ij,ij->i", s, h)
    q = np.cross(s, e1)
    v = f * (q @ d)
    t = f * np.einsum("ij,ij->i", e2, q)
    hit = ok & (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (t > 0)
    return np.where(hit, t, np.inf)


class _Inside:
    """Is a point inside an object? Uses the opaque one-sided surfaces."""

    def __init__(self, polys):
        tri, nrm = [], []
        for p in polys:
            if p["two"] or not p["opaque"]:
                continue
            for k in range(1, len(p["v"]) - 1):
                tri.append((p["v"][0], p["v"][k], p["v"][k + 1]))
                nrm.append(p["n"])
        self.tri = np.asarray(tri, float).reshape(-1, 3, 3)
        self.n = np.asarray(nrm, float).reshape(-1, 3)
        rays = np.random.default_rng(7).normal(size=(15, 3))
        self.rays = rays / np.linalg.norm(rays, axis=1)[:, None]

    def __call__(self, p, side):
        if not len(self.tri):
            return False
        back = 0
        for d in self.rays:
            d = d if d @ side > 0 else -d
            t = ray_tri(p, d, self.tri)
            k = int(np.argmin(t))
            back += bool(np.isfinite(t[k]) and self.n[k] @ d > 1e-6)
        return back * 2 > len(self.rays)


def find(polys, min_gap, min_area, eyes=None):
    """All fighting pairs: dicts with a, b (the polygons), area, gap, at and visible, largest first.

    eyes: optional camera positions; only sides that at least one of them can look at count."""
    P = []
    for p in polys:
        v = np.asarray(p["v"], float)
        n = newell(v)
        if n is not None:
            P.append(dict(p, v=v, n=n if n @ np.asarray(p["n"], float) >= 0 else -n))
    if not P:
        return []
    P.sort(key=lambda p: p["v"][:, 0].min())                 # sweep along x: only a window of candidates per polygon
    lo = np.array([p["v"].min(0) for p in P]) - min_gap
    hi = np.array([p["v"].max(0) for p in P]) + min_gap
    N = np.array([p["n"] for p in P])
    eyes = None if eyes is None else np.asarray(eyes, float).reshape(-1, 3)
    inside, out = None, []
    for i, a in enumerate(P):
        end = int(np.searchsorted(lo[:, 0], hi[i, 0], side="right"))
        if end <= i + 1:
            continue
        w = slice(i + 1, end)
        near = np.all(lo[w] <= hi[i], axis=1) & np.all(hi[w] >= lo[i], axis=1) & (np.abs(N[w] @ N[i]) > 0.9998)
        for j in (np.nonzero(near)[0] + i + 1).tolist():
            b, n = P[j], N[i]
            if a.get("surf") is not None and a["surf"] == b.get("surf"):
                continue
            sides = {1, -1} if a["two"] else {1}
            sides &= {1, -1} if b["two"] else {1 if n @ N[j] > 0 else -1}
            if not sides:
                continue                                     # back to back: never visible from the same side
            # cheap test first: distance of b's plane at a's corners, if all are far on one side there is no fight
            c = (a["v"] - b["v"][0]) @ N[j]
            if c.min() >= min_gap * 1.01 or c.max() <= -min_gap * 1.01:
                continue
            u = np.cross(n, (0, 0, 1) if abs(n[2]) < 0.9 else (1, 0, 0))
            u /= np.linalg.norm(u)
            t = np.cross(n, u)
            o = a["v"][0]
            flat = [list(zip(((q["v"] - o) @ u).tolist(), ((q["v"] - o) @ t).tolist())) for q in (a, b)]
            over = clip_convex(*flat)
            area = abs(poly_area(over))
            if area < min_area:
                continue
            pts = [o + u * x + t * y for x, y in over]
            gaps = [float((b["v"][0] - q) @ N[j]) / float(n @ N[j]) for q in pts]
            gap = 0.0 if min(gaps) < 0 < max(gaps) else min(abs(g) for g in gaps)
            if gap >= min_gap:
                continue
            mid = np.mean(pts, axis=0)
            if eyes is not None:
                sides = {s for s in sides if ((eyes - mid) @ n * s > 0).any()}
                if not sides:
                    continue
            inside = inside or _Inside(P)
            off = max(abs(g) for g in gaps) + 0.1 * min_gap   # in front of both surfaces
            spots = [mid] + [mid * 0.3 + q * 0.7 for q in pts]
            visible = any(not inside(q + n * s * off, n * s) for s in sides for q in spots)
            out.append(dict(a=a, b=b, area=area, gap=gap, at=mid, visible=visible))
    return sorted(out, key=lambda h: -h["area"])
