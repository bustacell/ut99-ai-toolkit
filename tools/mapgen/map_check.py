"""Check a generated UT99 map: layout mistakes before the build, z-fighting after it.

  python map_check.py map.t3d [--map CTF-MyMap]   before the build: brushes, spawns, flags, routes, headroom, drops
  python map_check.py CTF-MyMap.unr               after the build: z-fighting in the compiled BSP

Build-Map.ps1 runs both. Exit code 1 = at least one ERROR (WARN and NOTE never fail); --json <file> saves the list.

Before the build the CSG is evaluated directly (brushes in order, structural ones first, then semisolid ones) as a
grid of vertical columns: every column is a list of open intervals, every interval bottom is a floor. A flood fill
from the player starts over those floors shows what can be reached on foot. Limits: brushes must be convex and
unscaled / unrotated (what t3d.py writes), things thinner than one grid cell can be missed, and the fill follows
points, not the full width of a player.

Z-fighting is searched in the compiled map (tools/zfight.py): the editor's CSG cuts solid brushes against each other,
but not non-solid brushes and sheets, so only the result shows what is left. Stock maps keep overlays at least 1 uu
away from the surface behind them. Movers, meshes and decals are not part of the level BSP and are not checked.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict, deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import zfight  # noqa: E402

PF_INVISIBLE, PF_MASKED, PF_TRANSLUCENT, PF_NOTSOLID, PF_SEMISOLID = 0x1, 0x2, 0x4, 0x8, 0x20
PF_MODULATED, PF_TWOSIDED, PF_PORTAL = 0x40, 0x100, 0x4000000

PLAYER_R, PLAYER_H = 17.0, 39.0       # collision radius and half height
STEP = 25.0                           # MaxStepHeight: higher edges stop walking players and bots
STAIR_HEADROOM = 112.0
MAX_DROP = 600.0                      # falls hurt from 750 + JumpZ (325) uu/s = about 608 uu at normal gravity
MIN_GAP = 0.9                         # closer surfaces fight (stock overlays: 1 uu or more; a little float tolerance)
MIN_AREA = 1.0                        # uu^2; smaller overlaps are rounding slivers along shared edges
# other ways to move than walking: with one of these in the map "not reachable on foot" is only a warning
TRANSPORT = ("Teleporter", "VisibleTeleporter", "FavoritesTeleporter", "WarpZoneInfo", "Kicker", "Jumper",
             "LiftCenter", "Mover", "ElevatorMover", "AttachMover", "AssertMover")
NAV = ("PathNode", "AlternatePath", "DefensePoint", "AmbushPoint")


class Report:
    def __init__(self):
        self.items = []

    def add(self, level, check, text, at=None):
        self.items.append(dict(level=level, check=check, text=text,
                               at=None if at is None else [round(float(c), 1) for c in at]))

    def error(self, check, text, at=None): self.add("ERROR", check, text, at)
    def warn(self, check, text, at=None): self.add("WARN", check, text, at)
    def note(self, check, text, at=None): self.add("NOTE", check, text, at)

    def find(self, level, check):
        return [i for i in self.items if i["level"] == level and i["check"] == check]

    def show(self, limit=12):
        count = defaultdict(int)
        for level in ("ERROR", "WARN", "NOTE"):
            rows = [i for i in self.items if i["level"] == level]
            count[level] = len(rows)
            for check in dict.fromkeys(i["check"] for i in rows):
                hits = self.find(level, check)
                for i in hits[:limit]:
                    print(f"{level:5s} {check}: {i['text']}" + (f"  at {i['at']}" if i["at"] else ""))
                if len(hits) > limit:
                    print(f"{level:5s} {check}: ... and {len(hits) - limit} more")
        print(f"map check: {count['ERROR']} errors, {count['WARN']} warnings, {count['NOTE']} notes")


# ====================================================================== before the build: .t3d
class Brush:
    def __init__(self, name, op, flags, polys, loc, moved):
        self.name, self.op, self.flags, self.moved = name, op, flags, moved
        self.polys = [np.asarray(p, float).reshape(-1, 3) + loc for p in polys]
        pts = np.concatenate(self.polys) if self.polys else np.zeros((1, 3))
        self.lo, self.hi = pts.min(0), pts.max(0)
        self.sheet = len(self.polys) < 4
        self.convex = not self.sheet
        planes = []
        if not self.sheet:
            c = pts.mean(0)
            for p in self.polys:
                n = zfight.newell(p)
                if n is None:
                    continue
                d = float(n @ p[0])
                if n @ c > d:
                    n, d = -n, -d
                planes.append((*n, d))
                if (pts @ n).max() > d + 0.5:
                    self.convex = False
        self.planes = np.array(planes, float).reshape(-1, 4)

    @property
    def blocks(self):
        """Takes part in the solid / open CSG (non-solid brushes, sheets and zone portals never do)."""
        return (self.op in ("CSG_Add", "CSG_Subtract") and self.convex and not self.moved
                and not self.flags & PF_PORTAL and not (self.op == "CSG_Add" and self.flags & PF_NOTSOLID))

    @property
    def semisolid(self):
        return self.op == "CSG_Add" and bool(self.flags & PF_SEMISOLID)

    def contains(self, p):
        return bool(np.all(self.planes[:, :3] @ p <= self.planes[:, 3] + 1e-6))


AXIS = re.compile(r"([XYZ])=([-+\d.eE]+)")


def parse_vec(text):
    v = dict(AXIS.findall(text))
    return np.array([float(v.get(k, 0)) for k in "XYZ"])


def is_moved(props):
    """Scaled, sheared, rotated or pivoted brushes (hand-made ones): their vertices are not world positions."""
    if np.any(parse_vec(props.get("PrePivot", "")) != 0):
        return True
    if re.search(r"(Pitch|Yaw|Roll)=-?[1-9]", props.get("Rotation", "")):
        return True
    return any(float(x) != 1 for k in ("MainScale", "PostScale")
               for _, x in AXIS.findall(props.get(k, "")))


def parse_t3d(path):
    """(brushes in file order, all other actors as dicts with cls, name, loc, props)."""
    brushes, actors = [], []
    cur = poly = None
    with open(path, encoding="latin-1") as f:
        for raw in f:
            s = raw.strip()
            if s.startswith("Begin Actor"):
                m = re.match(r"Begin Actor Class=(\S+) Name=(\S+)", s)
                cur = dict(cls=m.group(1), name=m.group(2), loc=np.zeros(3), props={}, polys=[])
            elif cur is None:
                continue
            elif s == "End Actor":
                p = cur["props"]
                if cur["cls"] == "Brush":
                    brushes.append(Brush(cur["name"], p.get("CsgOper", "CSG_Active"), int(p.get("PolyFlags", 0)),
                                         cur["polys"], cur["loc"], is_moved(p)))
                else:
                    actors.append(cur)
                cur = None
            elif s.startswith("Begin Polygon"):
                poly = []
            elif s == "End Polygon":
                cur["polys"].append(poly)
                poly = None
            elif poly is not None:
                if s.startswith("Vertex"):
                    poly.append([float(x) for x in s[6:].split(",")])
            elif s.startswith("Location="):
                cur["loc"] = parse_vec(s)
            elif "=" in s and not s.startswith("Begin"):
                k, v = s.split("=", 1)
                cur["props"][k] = v
    return brushes, actors


def csg_order(brushes):
    """Build order of the editor: structural brushes first, semisolid additions after all of them."""
    used = [b for b in brushes if b.blocks]
    return [b for b in used if not b.semisolid] + [b for b in used if b.semisolid]


def is_open(order, p):
    p = np.asarray(p, float)
    for b in reversed(order):                         # the last brush around the point decides
        if np.all(p >= b.lo) and np.all(p <= b.hi) and b.contains(p):
            return b.op == "CSG_Subtract"
    return False


class Columns:
    """Open intervals along z for every cell of an x/y grid."""

    def __init__(self, order, lo, hi, cell):
        # sample points off the round grid that maps are built on: never exactly on a brush edge
        self.cell, self.x0, self.y0 = cell, float(lo[0]) + 0.137, float(lo[1]) + 0.211
        self.nx = int((hi[0] - lo[0]) // cell) + 1
        self.ny = int((hi[1] - lo[1]) // cell) + 1
        self.col = [()] * (self.nx * self.ny)
        for b in order:
            self._apply(b)

    def xy(self, i, j):
        return self.x0 + i * self.cell, self.y0 + j * self.cell

    def interval(self, node):
        return self.col[node[0] * self.ny + node[1]][node[2]]

    def _apply(self, b):
        i0 = max(0, math.ceil((b.lo[0] - self.x0) / self.cell))
        i1 = min(self.nx, math.floor((b.hi[0] - self.x0) / self.cell) + 1)
        j0 = max(0, math.ceil((b.lo[1] - self.y0) / self.cell))
        j1 = min(self.ny, math.floor((b.hi[1] - self.y0) / self.cell) + 1)
        if i0 >= i1 or j0 >= j1:
            return
        X = (self.x0 + np.arange(i0, i1) * self.cell)[:, None]
        Y = (self.y0 + np.arange(j0, j1) * self.cell)[None, :]
        zlo = np.full((i1 - i0, j1 - j0), -np.inf)
        zhi = np.full((i1 - i0, j1 - j0), np.inf)
        for nx, ny, nz, d in b.planes:
            rest = d - nx * X - ny * Y
            if nz > 1e-6:
                zhi = np.minimum(zhi, rest / nz)
            elif nz < -1e-6:
                zlo = np.maximum(zlo, rest / nz)
            else:
                zhi = np.where(rest < 0, -np.inf, zhi)
        ii, jj = np.nonzero(zhi - zlo > 1e-3)
        sub = b.op == "CSG_Subtract"
        for k, a, z in zip(((ii + i0) * self.ny + jj + j0).tolist(), zlo[ii, jj].tolist(), zhi[ii, jj].tolist()):
            out = []
            for lo, hi in self.col[k]:
                if sub and lo <= z + 1e-3 and hi >= a - 1e-3:      # union, touching intervals merge
                    a, z = min(a, lo), max(z, hi)
                elif sub or hi <= a or lo >= z:
                    out.append((lo, hi))
                else:                                              # cut [a, z] out of the open interval
                    if lo < a - 1e-3:
                        out.append((lo, a))
                    if hi > z + 1e-3:
                        out.append((z, hi))
            if sub:
                out.append((a, z))
                out.sort()
            self.col[k] = tuple(out)

    def node_at(self, p):
        """(i, j, interval number) of the open space around point p, or None."""
        i, j = round((p[0] - self.x0) / self.cell), round((p[1] - self.y0) / self.cell)
        if 0 <= i < self.nx and 0 <= j < self.ny:
            for n, (lo, hi) in enumerate(self.col[i * self.ny + j]):
                if lo - 1 <= p[2] <= hi:
                    return i, j, n
        return None

    def neighbours(self, node):
        """(next node, floor difference) for every cell beside `node` with room for a player to pass."""
        i, j, _ = node
        lo, hi = self.interval(node)
        for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if 0 <= a < self.nx and 0 <= b < self.ny:
                for m, (l2, h2) in enumerate(self.col[a * self.ny + b]):
                    if min(hi, h2) - max(lo, l2) >= 2 * PLAYER_H:
                        yield (a, b, m), l2 - lo

    def flood(self, starts):
        """Every floor that can be reached by walking, stepping up at most STEP and falling down."""
        seen, todo = set(starts), deque(starts)
        while todo:
            for nxt, dz in self.neighbours(todo.popleft()):
                if dz <= STEP and nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        return seen


def worst_places(points, radius):
    """points (x, y, z, value): one per place, the largest value first."""
    out = []
    for p in sorted(points, key=lambda q: -q[3]):
        if all(math.dist(p[:3], q[:3]) >= radius for q in out):
            out.append(p)
    return out


def team_of(actor, key):
    try:
        return int(actor["props"].get(key, "0"))
    except ValueError:
        return 0


def check_brushes(brushes, rep):
    if not brushes or brushes[0].op != "CSG_Active":
        rep.error("builder brush", "the first brush is the editor's builder brush and is never applied; "
                                   "put a dummy CSG_Active brush first")
    for b in brushes:
        if b.op == "CSG_Active":
            continue
        for p in b.polys:
            n = zfight.newell(p)
            if len(p) > 16:
                rep.error("polygon", f"{b.name}: {len(p)} vertices, the engine keeps 16 (holes in the surface)", p[0])
            if n is None:
                rep.error("polygon", f"{b.name}: a polygon without area", p[0] if len(p) else None)
            elif np.abs((p - p[0]) @ n).max() > 0.25:
                rep.error("polygon", f"{b.name}: a polygon that is not flat", p[0])
        if b.moved:
            rep.warn("not checked", f"{b.name} is scaled, rotated or has a PrePivot: left out of the layout checks")
        elif not b.convex and not b.sheet and not (b.op == "CSG_Add" and b.flags & PF_NOTSOLID):
            rep.warn("not checked", f"{b.name} is not convex: left out of the layout checks", b.lo)


def check_spawns(order, starts, rep):
    """Returns the starts that are in open space."""
    good = []
    heights = (-PLAYER_H + 1.5, 0.0, PLAYER_H - 1.5)
    for a in starts:
        x, y, z = a["loc"]
        if not all(is_open(order, (x, y, z + h)) for h in heights):
            rep.error("spawn", f"{a['name']} is inside solid geometry", a["loc"])
            continue
        good.append(a)
        r = PLAYER_R - 1
        if not all(is_open(order, (x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4), z + h))
                   for k in range(8) for h in heights):
            rep.warn("spawn", f"{a['name']} touches a wall or a step", a["loc"])
    for i, a in enumerate(starts):
        for b in starts[i + 1:]:
            d = math.dist(a["loc"], b["loc"])
            if d < 2 * PLAYER_R + 6:
                rep.error("spawn", f"{a['name']} and {b['name']} are {d:.0f} uu apart (telefrags)", a["loc"])
    if not starts:
        rep.error("spawn", "no PlayerStart")
    return good


def check_ctf(starts, flags, by, rep, min_flag_dist):
    count = [sum(team_of(s, "TeamNumber") == t for s in starts) for t in (0, 1)]
    for t, label in ((0, "red"), (1, "blue")):
        n = sum(team_of(f, "Team") == t for f in flags)
        if n != 1:
            rep.error("flags", f"{n} {label} FlagBases, CTF needs exactly 1")
        if not count[t]:
            rep.error("spawn", f"no PlayerStart for {label}")
        elif count[t] < 4:
            rep.warn("spawn", f"only {count[t]} PlayerStarts for {label}")
    if all(count) and count[0] != count[1]:
        rep.warn("spawn", f"{count[0]} red but {count[1]} blue PlayerStarts")
    home = {team_of(f, "Team"): f["loc"] for f in flags}
    if 0 in home and 1 in home:
        d = math.dist(home[0], home[1])
        (rep.warn if d < min_flag_dist else rep.note)("flags", f"the flags are {d:.0f} uu apart")
        for s in starts:
            t = team_of(s, "TeamNumber")
            if t in (0, 1) and math.dist(s["loc"], home[t]) > math.dist(s["loc"], home[1 - t]):
                rep.warn("spawn", f"{s['name']} is closer to the enemy flag than to its own", s["loc"])
    if not by["AlternatePath"]:
        rep.warn("bot path", "no AlternatePath: bots take only the shortest route")
    if not by["DefensePoint"]:
        rep.note("bot path", "no DefensePoint: defending bots have no chosen spots")


def check_t3d(path, map_name="", cell=8.0, min_flag_dist=2000.0, max_drop=MAX_DROP):
    rep = Report()
    brushes, actors = parse_t3d(path)
    check_brushes(brushes, rep)
    order = csg_order(brushes)
    by = defaultdict(list)
    for a in actors:
        by[a["cls"]].append(a)
    starts, flags = by["PlayerStart"], by["FlagBase"]
    ctf = bool(flags) or map_name.upper().startswith("CTF-")
    transport = [c for c in TRANSPORT if by[c]]
    hint = f" (the map has {', '.join(transport)}: check that route in the game)" if transport else ""

    good = check_spawns(order, starts, rep)
    nav = [a for c in NAV for a in by[c]]
    for a in nav:
        if not is_open(order, a["loc"]):
            rep.warn("bot path", f"{a['name']} is inside solid geometry: bots can't use it", a["loc"])
    if not by["PathNode"]:
        rep.warn("bot path", "no PathNodes: bots can't find their way")
    if ctf:
        check_ctf(starts, flags, by, rep, min_flag_dist)
    if not good:
        return rep

    # ------------------------------------------------------------------ what can be reached on foot
    locs = np.array([a["loc"] for a in good + flags + nav])
    lo, hi = locs.min(0) - 600, locs.max(0) + 600
    while (hi[0] - lo[0]) * (hi[1] - lo[1]) / cell ** 2 > 1.2e6:
        cell *= 2
    if cell > 16:
        rep.warn("not checked", f"very large map, grid cells of {cell:.0f} uu: narrow steps and thin walls are missed")
    grid = Columns(order, lo, hi, cell)
    roots = defaultdict(list)
    for a in good:
        node = grid.node_at(a["loc"])
        if node:
            roots[team_of(a, "TeamNumber") if ctf else 0].append(node)
            up = a["loc"][2] - grid.interval(node)[0]
            if up > 150:
                rep.warn("spawn", f"{a['name']} is {up:.0f} uu above the floor", a["loc"])
    reach = {t: grid.flood(r) for t, r in roots.items()}
    for f in flags:
        node = grid.node_at(f["loc"])
        for t, seen in reach.items():
            if node not in seen:
                (rep.warn if transport else rep.error)(
                    "route", f"{('red', 'blue')[t] if t in (0, 1) else 'team %d' % t} players can't walk to {f['name']}: "
                             f"look for an edge over {STEP:.0f} uu or a gap under {2 * PLAYER_H:.0f} uu{hint}", f["loc"])
    seen = set().union(*reach.values())
    for a in nav:
        node = grid.node_at(a["loc"])
        if node and node not in seen:
            rep.warn("route", f"{a['name']} can't be reached on foot{hint}", a["loc"])

    # ------------------------------------------------------------------ headroom on stairs, long drops
    low, drops = [], []
    for node in seen:
        z, top = grid.interval(node)
        x, y = grid.xy(node[0], node[1])
        stair = False
        for _, dz in grid.neighbours(node):
            if 4 < abs(dz) <= STEP:
                stair = True
            elif -dz > max_drop:
                drops.append((x, y, z, -dz))
        if stair and top - z < STAIR_HEADROOM:
            low.append((x, y, z, z - top))
    for x, y, z, h in worst_places(low, 300):
        rep.warn("headroom", f"only {-h:.0f} uu above a step (want {STAIR_HEADROOM:.0f})", (x, y, z))
    for x, y, z, d in worst_places(drops, 600):
        rep.warn("drop", f"a fall of {d:.0f} uu hurts (unless it ends in water)", (x, y, z))
    return rep


# ====================================================================== after the build: .unr
def load_unr(path):
    """(visible polygons of the level BSP for zfight.find, number of movers)."""
    sys.path.insert(0, os.path.join(HERE, "..", "blender"))
    from ut_map import import_path, load_full_imports, read_model
    from ut_mesh import Package
    pkg = Package(path)
    load_full_imports(pkg)
    models = [e for e in pkg.exports if pkg.class_name(e) == "Model"]
    vectors, points, nodes, surfs, verts = read_model(pkg, max(models, key=lambda e: e["size"]))
    polys = []
    for pool, surf, n in nodes:
        tex, flags, _, normal = surfs[surf][:4]
        if n < 3 or flags & PF_INVISIBLE:
            continue
        polys.append(dict(v=[points[verts[pool + k]] for k in range(n)], n=vectors[normal], surf=surf,
                          two=bool(flags & PF_TWOSIDED), name=import_path(pkg, tex)[1] or "default texture",
                          opaque=not flags & (PF_MASKED | PF_TRANSLUCENT | PF_MODULATED)))
    return polys, sum(pkg.class_name(e).endswith("Mover") for e in pkg.exports)


def check_polys(polys, movers=0):
    rep = Report()
    if not polys:
        rep.error("z-fighting", "the map has no visible BSP surfaces, so nothing could be checked")
    hits = zfight.find(polys, MIN_GAP, MIN_AREA)
    for h in (h for h in hits if h["visible"]):
        rep.error("z-fighting", f"{h['a']['name']} and {h['b']['name']} overlap on {h['area']:.0f} uu^2, "
                                f"{h['gap']:.2f} uu apart (keep them 1 uu or more apart)", h["at"])
    hidden = sum(not h["visible"] for h in hits)
    if hidden:
        rep.note("z-fighting", f"{hidden} overlaps are buried inside objects and can't be seen")
    if movers:
        rep.note("not checked", f"{movers} movers: look for z-fighting on them in the game")
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help=".t3d (before the build) or .unr (after the build)")
    ap.add_argument("--map", default="", help="map name: CTF-... turns on the CTF checks even without a FlagBase")
    ap.add_argument("--cell", type=float, default=8.0, help="grid cell of the layout checks in uu")
    ap.add_argument("--min-flag-dist", type=float, default=2000.0)
    ap.add_argument("--max-drop", type=float, default=MAX_DROP)
    ap.add_argument("--json", help="also write the findings to this file")
    a = ap.parse_args()
    if a.file.lower().endswith(".unr"):
        rep = check_polys(*load_unr(a.file))
    else:
        rep = check_t3d(a.file, a.map, a.cell, a.min_flag_dist, a.max_drop)
    rep.show()
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rep.items, f, indent=1)
    sys.exit(1 if any(i["level"] == "ERROR" for i in rep.items) else 0)


if __name__ == "__main__":
    main()
