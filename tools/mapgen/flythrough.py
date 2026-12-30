r"""Plan an in-game flythrough of a map in one continuous take.

  python tools\mapgen\flythrough.py MAP OUTDIR [--style cinematic|cover] [--keep 0.8] [--speed 420] [--fps 60]
  --style cinematic (default): the best-known routes as one flowing line, high where the rooms allow, smoothed, with
  an opening and a closing look back (Planner.main_routes, grand_trail, cinematic). --style cover: every route once.
  MAP: a map name (looked up in <UT>\Maps) or a .unr path. Writes into OUTDIR:
    geo.json          the map's geometry and actors (ut_map.py with the navigation actors)
    route.json        nodes, edges, the tour (node order) and its length
    flight.frames.json  every output frame (p, at, fov) at --fps, checked by cam_check.py
    flight.shot.json  the same frames in the shared shot format (tools\shotfile.py: Blender, other tools)
    flight.keys.txt   the camera keys every --kdt seconds for the in-game capture (Render-Flythrough.ps1)
    route.png         top view: the route network and the tour, height in colour

How: the map's navigation points (PathNode, InventorySpot, PlayerStart, ...) are the corners of its routes. Two points
are joined when a drone can fly straight between them at its height with clearance on every side; of those links only
the natural ones are kept (a link is dropped when a third point lies between its ends: a relative neighbourhood
graph), which reproduces the corridors, stairs and halls. The cover tour visits every link at least once (route inspection:
odd junctions are paired along shortest ways, then one Euler circuit), starting at a player start.
Height: the drone flies --low uu above the floor; with --rise it climbs in big rooms (high ceiling, open on all
sides) for an overview and comes down again in corridors. At dead ends it turns on a small loop where there is room.
The frames are made by cam_path.py (even speed, gaze turn rate limited) and every frame is checked by cam_check.py
(distance to walls, nothing crossed, open view); failing frames are named. Nothing here starts the game.
"""
import argparse, heapq, json, math, os, sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'blender'), os.path.dirname(HERE)]
import cam_check  # noqa: E402
import cam_path  # noqa: E402

NAV = {'PathNode', 'InventorySpot', 'PlayerStart', 'JumpSpot', 'LiftCenter', 'LiftExit', 'AlternatePath',
       'DefensePoint', 'AmbushPoint', 'ButtonMarker', 'TranslocDest', 'FlagBase'}


def extract(map_path, out_json):
    """Geometry + actors (navigation included) of a compiled map, via ut_map.py."""
    import ut_map
    ut_map.ACTOR_CLASSES = set(ut_map.ACTOR_CLASSES) | NAV
    argv = sys.argv
    try:
        sys.argv = ['ut_map.py', map_path, out_json]
        ut_map.main()
    finally:
        sys.argv = argv


def find_map(name):
    if os.path.isfile(name):
        return name
    from ddconfig import UT
    for d in ('Maps',):
        p = os.path.join(UT, d, name if name.lower().endswith('.unr') else name + '.unr')
        if os.path.isfile(p):
            return p
    raise SystemExit(f'map {name} not found in {UT}\\Maps')


def shortest(adj, s):
    """Dijkstra from s over adj {node: [(node, length)]}: distances and predecessors."""
    dist, prev, q = {s: 0.0}, {}, [(0.0, s)]
    while q:
        d, u = heapq.heappop(q)
        if d > dist[u]:
            continue
        for v, L in adj[u]:
            if d + L < dist.get(v, math.inf):
                dist[v], prev[v] = d + L, u
                heapq.heappush(q, (d + L, v))
    return dist, prev


def gauss(A, sig):
    """Gaussian smoothing along the first axis (sig in samples), ends held."""
    A = np.asarray(A, float)
    if sig <= 0:
        return A.copy()
    if A.ndim == 2:
        return np.stack([gauss(A[:, c], sig) for c in range(A.shape[1])], 1)
    r = int(3 * sig) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sig) ** 2)
    return np.convolve(np.pad(A, r, mode='edge'), k / k.sum(), 'valid')


def maxfilter(a, r):
    """Running maximum over +-r samples, ends held."""
    a = np.asarray(a, float)
    if r < 1:
        return a.copy()
    p = np.pad(a, r, mode='edge')
    return np.lib.stride_tricks.sliding_window_view(p, 2 * r + 1).max(axis=1)


def resample(P, step, *extra):
    """Points every `step` uu along the polyline P; arrays in `extra` (one row per point of P) follow along."""
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    t = np.linspace(0, s[-1], max(int(s[-1] // step), 1) + 1)
    on = lambda A: np.stack([np.interp(t, s, A[:, c]) for c in range(A.shape[1])], 1)   # noqa: E731
    return t, [on(np.asarray(P, float))] + [on(np.asarray(E, float)) for E in extra]


class Planner:
    def __init__(self, geo_path, low=100.0, rise=True, clear=56.0, link=1800.0, spur=400.0, lift_frac=0.45,
                 lift_max=400.0):
        self.geo = cam_check.Geo(geo_path)
        g = json.load(open(geo_path, encoding='utf-8'))
        self.nav = [a for a in g['actors'] if a.get('class') in NAV and 'Location' in a]
        if len(self.nav) < 4:
            raise SystemExit(f'only {len(self.nav)} navigation points: the map has no bot paths to follow')
        self.low, self.rise, self.clear, self.link, self.spur = low, rise, clear, link, spur
        self.lift_frac, self.lift_max = lift_frac, lift_max

    # ------------------------------------------------------------ heights
    def floor(self, p):
        t, _ = self.geo.ray(np.asarray(p, float), np.array([0, 0, -1.0]), 2000.0)
        return p[2] - (t if math.isfinite(t) else 60.0)

    def height(self, p):
        """Drone position for a navigation point: low above the floor, higher in big open rooms."""
        f = self.floor(p)
        base = np.array([p[0], p[1], f + self.low])
        if not self.rise:
            return base, 0.0
        up, _ = self.geo.ray(base, np.array([0, 0, 1.0]), 4000.0)
        up = min(up, 4000.0)
        side = []
        for a in range(0, 360, 30):
            d = np.array([math.cos(math.radians(a)), math.sin(math.radians(a)), 0.0])
            t, _ = self.geo.ray(base, d, 3000.0)
            side.append(min(t, 3000.0))
        open_ = float(np.percentile(side, 25))           # open on most sides, not just down one corridor
        k = np.clip((open_ - 500.0) / 900.0, 0, 1) * np.clip((up - 350.0) / 700.0, 0, 1)
        # outdoors the ray up meets no ceiling: capped (400 uu by default), or the drone looks out into the sky
        lift = k * min(self.lift_frac * (up - 2 * self.low), self.lift_max)
        return base + np.array([0, 0, max(lift, 0.0)]), float(lift)

    # ------------------------------------------------------------ links
    def clear_line(self, a, b, clear=None):
        """Straight flight a->b: nothing crossed and `clear` uu to every surface along it."""
        clear = self.clear if clear is None else clear
        d = b - a
        L = float(np.linalg.norm(d))
        if L < 1:
            return True
        if self.geo.ray(a, d / L, L)[0] <= L:
            return False
        for s in np.linspace(0, 1, max(int(L / 40), 2)):
            if self.geo.nearest(a + d * s, cap=clear + 1) < clear:
                return False
        return True

    @staticmethod
    def parts_of(n, edges):
        adj = {i: set() for i in range(n)}
        for i, j in edges:
            adj[i].add(j), adj[j].add(i)
        comp, parts = {}, []
        for s in range(n):
            if s in comp:
                continue
            stack, part = [s], set()
            while stack:
                u = stack.pop()
                if u in part:
                    continue
                part.add(u)
                stack += list(adj[u] - part)
            for u in part:
                comp[u] = len(parts)
            parts.append(part)
        return comp, parts

    def network(self, tight=34.0):
        pts = np.array([a['Location'] for a in self.nav], float)
        rise, self.rise = self.rise, False
        base = np.array([self.height(p)[0] for p in pts])          # every point at the low height first
        self.rise = rise
        n = len(pts)
        D = np.linalg.norm(base[:, None] - base[None], axis=2)

        # 1. every straight flight at the low height: with full clearance, or (shorter ones, through doorways, stairs
        #    and narrow corridors) with less clearance
        cands = {}
        for i in range(n):
            for j in range(i + 1, n):
                if D[i, j] <= self.link and self.clear_line(base[i], base[j]):
                    cands[(i, j)] = float(D[i, j])
                elif D[i, j] <= self.link * 0.6 and self.clear_line(base[i], base[j], tight):
                    cands[(i, j)] = float(D[i, j])
        nb = {i: set() for i in range(n)}
        for i, j in cands:
            nb[i].add(j), nb[j].add(i)
        # 2. keep the natural links (relative neighbourhood): drop i-j when a point k that both ends can fly to is
        #    closer to each of them than they are to each other. Only reachable k count: a point behind a wall
        #    must not cut the corridor in front of it, or loops break and every route becomes a dead end.
        edges = {}
        for (i, j), L in cands.items():
            if not any(max(D[i, k], D[k, j]) < L * 0.999 for k in nb[i] & nb[j]):
                edges[(i, j)] = L
        comp, parts = self.parts_of(n, edges)
        # 3. climb in big rooms only where every link of the point still has room at the new height
        drone, lifts = base.copy(), [0.0] * n
        if self.rise:
            for i in range(n):
                high, lift = self.height(pts[i])
                if lift < 50:
                    continue
                nb = [j for e in edges for j in e if i in e and j != i]
                for k in (1.0, 0.66, 0.33):
                    p = base[i] + (high - base[i]) * k
                    if all(self.clear_line(p, drone[j]) for j in nb):
                        drone[i], lifts[i] = p, lift * k
                        break
        main = max(parts, key=len)
        edges = {e: float(np.linalg.norm(drone[e[0]] - drone[e[1]])) for e in edges if e[0] in main}
        left_out = [i for i in range(n) if i not in main]
        # 4. short spurs (a pickup beside the corridor, a corner node) are seen in passing: flying into each one and
        #    back would double it and add a U-turn. Drop leaves whose only link is short, repeatedly; a dead-end
        #    corridor longer than `spur` stays a route of its own.
        seen_in_passing = []
        while True:
            deg = {}
            for i, j in edges:
                deg[i] = deg.get(i, 0) + 1
                deg[j] = deg.get(j, 0) + 1
            leaves = [(e, L) for e, L in edges.items() if (deg[e[0]] == 1) != (deg[e[1]] == 1) and L < self.spur
                      and self.nav[e[0] if deg[e[0]] == 1 else e[1]]['class'] != 'PlayerStart' or
                      ((deg[e[0]] == 1) != (deg[e[1]] == 1) and L < self.spur * 0.6)]
            if not leaves:
                break
            for e, _ in leaves:
                if e in edges:
                    leaf = e[0] if deg[e[0]] == 1 else e[1]
                    seen_in_passing.append(leaf)
                    del edges[e]
        main = sorted({i for e in edges for i in e})
        return drone, lifts, edges, main, left_out, parts, seen_in_passing

    # ------------------------------------------------------------ tour
    @staticmethod
    def tour(edges, start):
        adj = {}
        for (i, j), L in edges.items():
            adj.setdefault(i, []).append((j, L)), adj.setdefault(j, []).append((i, L))

        def dijkstra(s):
            dist, prev, q = {s: 0.0}, {}, [(0.0, s)]
            while q:
                d, u = heapq.heappop(q)
                if d > dist[u]:
                    continue
                for v, L in adj[u]:
                    if d + L < dist.get(v, math.inf):
                        dist[v], prev[v] = d + L, u
                        heapq.heappush(q, (d + L, v))
            return dist, prev
        odd = [v for v in adj if len(adj[v]) % 2]
        multi = [(i, j) for (i, j) in edges]                # every link once ...
        extra = 0.0
        if odd:
            sp = {v: dijkstra(v) for v in odd}
            # ... plus the shortest ways that pair the odd junctions (greedy: cheapest pair first)
            pairs = sorted((sp[a][0][b], a, b) for a in odd for b in odd if a < b and b in sp[a][0])
            free = set(odd)
            for d, a, b in pairs:
                if a in free and b in free:
                    free -= {a, b}
                    extra += d
                    prev, v = sp[a][1], b
                    while v != a:
                        multi.append((prev[v], v))
                        v = prev[v]
        # Hierholzer
        g = {}
        for k, (i, j) in enumerate(multi):
            g.setdefault(i, []).append((j, k)), g.setdefault(j, []).append((i, k))
        used, stack, path = set(), [start], []
        while stack:
            u = stack[-1]
            while g[u] and g[u][-1][1] in used:
                g[u].pop()
            if g[u]:
                v, k = g[u].pop()
                used.add(k)
                stack.append(v)
            else:
                path.append(stack.pop())
        return path[::-1], extra

    # ------------------------------------------------------------ keys
    def route_polyline(self, drone, order, lifts):
        """The tour as a polyline P (drone heights) and G (the same at the low height, for the gaze); U-turns at
        dead ends become small loops where the walls allow."""
        low = np.array(drone, float)
        low[:, 2] -= np.asarray(lifts, float)
        P, G = [drone[order[0]]], [low[order[0]]]
        for a, b, c in zip(order, order[1:], order[2:] + [None]):
            pb = drone[b]
            if c is not None and c == a:
                d = pb - drone[a]
                d[2] = 0
                L = np.linalg.norm(d)
                if L > 1:
                    d /= L
                    side = np.array([-d[1], d[0], 0.0])
                    for r in (220.0, 150.0, 110.0, 80.0):
                        loop = [pb + d * r * 0.6 + side * r, pb + d * r * 1.1, pb + d * r * 0.6 - side * r]
                        if all(self.clear_line(x, y) for x, y in zip([P[-1]] + loop, loop + [pb])):
                            P += loop
                            G += [x - np.array([0, 0, pb[2] - low[b][2]]) for x in loop]
                            break
            P.append(pb)
            G.append(low[b])
        return np.array(P), np.array(G)

    # ------------------------------------------------------------ cinematic: main routes, high, smooth
    def importance(self, edges):
        """How much each link is used: the number of shortest ways between all pairs of points that run through it
        (edge betweenness), pickups and player starts counting more. The busy corridors and halls come out on top."""
        adj = {}
        for (i, j), L in edges.items():
            adj.setdefault(i, []).append((j, L)), adj.setdefault(j, []).append((i, L))
        cls = lambda i: self.nav[i]['class']                                       # noqa: E731
        w = {i: 2.0 if cls(i) in ('InventorySpot', 'FlagBase') else 1.5 if cls(i) == 'PlayerStart' else 1.0 for i in adj}
        score = {e: 0.0 for e in edges}
        for s in adj:
            dist, prev = shortest(adj, s)
            for t in dist:
                if t <= s:
                    continue
                v = t
                while v != s:
                    u = prev[v]
                    score[(min(u, v), max(u, v))] += w[s] * w[t]
                    v = u
        return score

    def main_routes(self, edges, lifts, keep=0.45, spur=700.0):
        """The best-known routes: the most used links (big rooms count more) up to `keep` of the network's length,
        their largest connected part, short dead ends dropped."""
        score = self.importance(edges)
        rank = sorted(edges, key=lambda e: -score[e] * (1 + max(lifts[e[0]], lifts[e[1]]) / 300.0))
        total, kept, acc = sum(edges.values()), {}, 0.0
        for e in rank:
            if acc >= keep * total:
                break
            kept[e] = edges[e]
            acc += edges[e]
        n = max(max(e) for e in edges) + 1
        _, parts = self.parts_of(n, kept)
        big = max(parts, key=lambda p: sum(L for e, L in kept.items() if e[0] in p))
        kept = {e: L for e, L in kept.items() if e[0] in big}
        while True:
            deg = {}
            for i, j in kept:
                deg[i], deg[j] = deg.get(i, 0) + 1, deg.get(j, 0) + 1
            leaves = [e for e, L in kept.items() if (deg[e[0]] == 1 or deg[e[1]] == 1) and L < spur]
            if not leaves or len(kept) - len(leaves) < 3:
                break
            for e in leaves:
                del kept[e]
        return kept, score

    @staticmethod
    def grand_trail(edges, score, drone, max_turn=100.0, budget=400000, high=(), bonus=2500.0):
        """One flowing line through the main routes: the trail (no link twice) with the most busy route length and
        the gentlest junctions. A turn sharper than max_turn deg at a junction is not allowed (no U-turns); milder
        ones cost a little. Each end in a big room (`high`: room to open and close with a crane) is worth `bonus`.
        Exhaustive search on the small main network, `budget` steps in all."""
        high = set(high)
        adj = {}
        for (i, j) in edges:
            adj.setdefault(i, []).append((j, (i, j))), adj.setdefault(j, []).append((i, (i, j)))
        top = max(score[e] for e in edges) or 1.0
        val = {e: L * (0.4 + score[e] / top) for e, L in edges.items()}

        def turn(a, b, c):
            u, v = drone[b][:2] - drone[a][:2], drone[c][:2] - drone[b][:2]
            nu, nv = np.linalg.norm(u), np.linalg.norm(v)
            if nu < 1 or nv < 1:
                return 0.0
            return math.degrees(math.acos(max(-1.0, min(1.0, float(u @ v) / (nu * nv)))))
        best = (-1.0, None)
        per = max(budget // max(len(adj), 1), 1000)
        for s in adj:
            steps = 0
            stack = [(s, None, [s], frozenset(), 0.0)]
            while stack and steps < per:
                u, prev, path, used, total = stack.pop()
                steps += 1
                end = total + bonus * ((path[0] in high) + (u in high))
                if end > best[0]:
                    best = (end, path)
                for v, e in adj[u]:
                    if e in used:
                        continue
                    t = turn(prev, u, v) if prev is not None else 0.0
                    if t > max_turn:
                        continue
                    stack.append((v, u, path + [v], used | {e}, total + val[e] - 250.0 * (t / 90.0) ** 2))
        return best[1]

    def centre_lanes(self, Q, Ql, step, reach=700.0, ease=400.0, passes=2):
        """Move the route to the middle of corridors: at each point the free distance to the left and the right
        (level rays across the direction of travel) is measured; where both sides are walls within `reach`, the
        point moves half the difference across. The shifts are smoothed over `ease` uu, so the lane changes only
        gradually; open rooms (a side further than `reach`) are left alone."""
        Q, Ql = Q.copy(), Ql.copy()
        for _ in range(passes):
            T = np.gradient(gauss(Q, 200.0 / step), axis=0)
            shift = np.zeros((len(Q), 3))
            for i in range(len(Q)):
                t = T[i, :2]
                n = np.linalg.norm(t)
                if n < 1e-6:
                    continue
                nv = np.array([-t[1] / n, t[0] / n, 0.0])
                dl = min(self.geo.ray(Q[i], nv, reach)[0], reach)
                dr = min(self.geo.ray(Q[i], -nv, reach)[0], reach)
                if dl < reach and dr < reach:
                    shift[i] = nv * (dl - dr) / 2
            shift = gauss(shift, ease / step)
            Q += shift
            Ql += shift
        return Q, Ql

    def cinematic(self, drone, lifts, order, look_ahead=1100.0, pitch=-8.0, smooth=500.0, step=50.0, margin=24.0,
                  reverse=1, turn_len=3600.0, hold=300.0, min_turn=1200.0, gaze_smooth=500.0, tangent=350.0, open_lo=300.0, open_hi=900.0, crane=1800.0,
                  crane_up=450.0, end_pitch=-24.0, cut=None, speed=420.0, bank=0.25, max_bank=6.0, barrel=False, barrel_len=2000.0):
        """Camera keys for a calm flight: the route smoothed over `smooth` uu (pulled back towards the checked route
        only where the smooth curve comes near a wall), the height eased the same way, the gaze on the route ahead
        and turned slowly. In up to `reverse` long high stretches the camera looks back at where it came from (a
        pull-back reveal) and turns forward again."""
        P, G = self.route_polyline(drone, order, lifts)
        ok = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1]
        P, G = P[ok], G[ok]
        _, (Q, Ql) = resample(P, step, G)
        sig = smooth / step
        need = margin + 12
        Q, Ql = self.centre_lanes(Q, Ql, step)
        # graded smoothing: a ladder of ever less smoothed curves down to the (centred) route itself. Each point takes
        # the smoothest rung that is clear of the walls; the rung number is spread and blurred along the path, so
        # the camera eases from one rung to the next (falling back to the raw route at once made side steps).
        fr = (1.0, 0.8, 0.62, 0.48, 0.36, 0.26, 0.18, 0.11, 0.0)
        rungs = np.array([gauss(Q, sig * f) if f else Q for f in fr])
        lows = np.array([gauss(Ql, sig * f) if f else Ql for f in fr])
        last = len(fr) - 1

        def blend(lam):
            k = np.clip(np.floor(lam).astype(int), 0, last - 1)
            u = np.clip(lam - k, 0, 1)[:, None]
            ix = np.arange(len(lam))
            return rungs[k, ix] * (1 - u) + rungs[k + 1, ix] * u, lows[k, ix] * (1 - u) + lows[k + 1, ix] * u
        req = np.zeros(len(Q))
        for _ in range(3 * len(fr)):
            lam = gauss(maxfilter(req, int(sig)), sig * 0.5)
            lam = np.clip(np.maximum(lam, req), 0, last)
            S, H = blend(lam)
            bad = np.zeros(len(Q), bool)
            for i in range(len(S)):
                if lam[i] < last - 1e-6 and self.geo.nearest(S[i], cap=need + 1) < need:
                    bad[i] = True
                if i:
                    seg = S[i] - S[i - 1]
                    L = float(np.linalg.norm(seg))
                    if L > 1e-6 and self.geo.ray(S[i - 1], seg / L, L)[0] <= L and lam[i] < last - 1e-6:
                        bad[i] = bad[i - 1] = True
            if not bad.any():
                break
            req[bad] = np.minimum(np.floor(lam[bad]) + 1, last)
        w = lam / last                                           # 1 = on the route itself (reported)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(S, axis=0), axis=1))])
        if cut is not None:                                      # end the flight here (see below: the closing reveal)
            n = int(np.searchsorted(s, cut)) + 1
            S, H, w, s = S[:n], H[:n], w[:n], s[:n]
        # closing crane: over the last `crane` uu the camera rises (as far as the ceiling and walls allow) and looks
        # down over the room as it slows to a stop
        e = np.clip((s - (s[-1] - crane)) / crane, 0, 1)
        e = e * e * (3 - 2 * e)
        room = np.zeros(len(S))                                  # headroom at each point of the crane
        for i in np.nonzero(e > 0)[0]:
            room[i] = max(min(self.geo.ray(S[i], np.array([0, 0, 1.0]), 3000.0)[0], 3000.0) - need - 40, 0.0)
        lift_c = np.minimum(e * crane_up, room)
        for _ in range(3):                                       # smooth, but never above the headroom
            lift_c = np.minimum(gauss(lift_c, 300.0 / step), room)
        for k in (1.0, 0.7, 0.45, 0.25, 0.0):
            C = S.copy()
            C[:, 2] += lift_c * k
            if all(self.geo.nearest(C[i], cap=need + 1) >= need for i in np.nonzero(e > 0)[0]):
                break
        S = C
        end_rise = round(float(lift_c[-1]) * k)

        def route_at(dist):
            return np.array([np.interp(dist, s, H[:, c]) for c in range(3)])

        def target(i, sign):
            for d in (look_ahead, look_ahead * 0.7, look_ahead * 0.5, look_ahead * 0.33, 220.0):
                t = min(max(s[i] + sign * d, 0.0), s[-1])
                if abs(t - s[i]) < 50:
                    break
                q = route_at(t) + np.array([0, 0, 40.0])
                v = q - S[i]
                L = float(np.linalg.norm(v))
                if L > 1 and self.geo.ray(S[i], v / L, L)[0] > L - 1:
                    return q
            return None

        def angles(sign):
            yaw, pit, last = [], [], None
            for i in range(len(S)):
                q = target(i, sign)
                g = (q - S[i]) if q is not None else last
                if g is None or np.linalg.norm(g[:2]) < 1:            # along (or against) the direction of travel
                    g = (S[min(i + 1, len(S) - 1)] - S[max(i - 1, 0)]) * sign
                last = g
                h = float(np.linalg.norm(g[:2]))
                yaw.append(math.atan2(g[1], g[0]))
                pit.append(math.radians(max(math.degrees(math.atan2(g[2], max(h, 1.0))), -55.0) + pitch))
            return np.unwrap(np.array(yaw)), np.array(pit)
        gs = gaze_smooth / step                                  # a calm gaze: smoothed over gaze_smooth uu
        yaw, pit = angles(1)
        # in tight places a gaze aimed at route points lags in bends and stares at the wall: there the camera looks
        # along its own (already smooth) path, like a dolly; in open rooms at the route ahead. Blend by openness.
        T = gauss(np.gradient(S, axis=0), tangent / step)
        t_yaw = np.unwrap(np.arctan2(T[:, 1], T[:, 0]))
        t_pit = np.arctan2(T[:, 2], np.maximum(np.linalg.norm(T[:, :2], axis=1), 1e-9)) + math.radians(pitch)
        op = np.zeros(len(S))
        every = max(int(100 / step), 1)
        for i in range(0, len(S), every):
            side = [min(self.geo.ray(S[i], np.array([math.cos(a_), math.sin(a_), 0.0]), 3000.0)[0], 3000.0)
                    for a_ in np.radians(np.arange(0, 360, 30))]
            op[i:i + every] = np.percentile(side, 25)
        o = np.clip((op - open_lo) / (open_hi - open_lo), 0, 1)
        open_ = gauss(o, gs)                                     # how open the space is (0 tight .. 1 open)
        # at a bend the path tangent points at the outer wall: where the view along it ends within 400 uu, look at
        # the route ahead instead (it is around the bend and visible)
        for i in range(0, len(S), every):
            d = T[i] / max(np.linalg.norm(T[i]), 1e-9)
            r = min(self.geo.ray(S[i], d, 400.0)[0], 400.0)
            o[i:i + every] = np.maximum(o[i:i + every], np.clip((400.0 - r) / 250.0, 0, 1))
        o = gauss(o, gs)
        dy = (yaw - t_yaw + math.pi) % (2 * math.pi) - math.pi
        yaw = gauss(t_yaw + o * dy, gs)
        pit = gauss(t_pit * (1 - o) + pit * o, gs)
        vw = 1 - o
        # pull-backs: the camera looks back at where it comes from and turns forward slowly (a half turn takes
        # `turn_len` uu, ~9 s). The opening is one when the flight is long enough; later ones need a long high run
        # (they turn twice).
        lift = S[:, 2] - H[:, 2]
        runs = []
        # the bookend turns happen inside the first / last OPEN stretch of the flight, whole: a half turn in a
        # corridor shows its wall, and a turn paused at 120 deg through a corridor stares sideways into it
        # (lightly smoothed: the gaze's smoothing would blur a short corridor between two halls away)
        tight = np.nonzero(gauss(np.clip((op - open_lo) / (open_hi - open_lo), 0, 1), 150.0 / step) < 0.5)[0]
        first_open = int(tight[0]) if len(tight) else len(S) - 1
        last_open = min(int(tight[-1]) + 1, len(S) - 1) if len(tight) else 0
        if reverse > 0 and s[first_open] - hold >= min_turn:
            runs.append((0, first_open, True))
        mids, a = [], None
        for i, hi in enumerate(np.r_[lift > 120, False]):
            if hi and a is None:
                a = i
            elif not hi and a is not None:
                if s[i - 1] - s[a] >= 2 * turn_len + hold and s[a] > (runs[0][1] if runs else 0) and \
                        s[a] < s[-1] - turn_len:
                    mids.append((a, i - 1, False))
                a = None
        runs += sorted(mids, key=lambda r: s[r[0]] - s[r[1]])[:max(reverse - 1, 0)]
        # the flight ends in a tight place but an open stretch long enough for the closing turn lies within the last
        # 30 %: end the flight with that stretch (the caller plans again with `cut`)
        if cut is None and not (s[-1] - s[last_open] - hold >= min_turn):
            ends = [i for i in range(1, len(S)) if i in set(tight) and (i - 1) not in set(tight)]
            for k in reversed(ends):
                if s[k] < 0.7 * s[-1]:
                    break
                prev_tight = [t for t in tight if t < k]
                start = prev_tight[-1] + 1 if prev_tight else 0
                if s[k - 1] - s[start] - hold >= min_turn:
                    return None, float(s[k - 1]), dict(cut=float(s[k - 1]))
        # closing reveal: in the last open stretch the camera turns round and looks back down at the map it flew
        if last_open < len(S) - 1 and s[-1] - s[last_open] - hold >= min_turn and \
                (not runs or last_open > runs[0][1]):
            runs.append((last_open, len(S) - 1, 'close'))
        ramp = np.zeros(len(S))
        if runs:
            yb, pb = angles(-1)
            yb, pb = gauss(yb, gs), gauss(pb, gs)
            delta = np.zeros(len(S))
            for a, b, opening in runs:
                d = (yb[a:b + 1] - yaw[a:b + 1] + math.pi) % (2 * math.pi) - math.pi
                x = s[a:b + 1] - s[a]
                L = x[-1]
                if opening == 'close':                       # turn, then hold the look back for `hold` uu
                    e = np.clip(x / max(L - hold, 1.0), 0, 1)
                elif opening:                                # hold the look back, then turn forward
                    e = np.clip(1 - (x - hold) / max(L - hold, 1.0), 0, 1)
                else:
                    e = np.clip(np.minimum(x, L - x) / turn_len, 0, 1)
                r = e * e * (3 - 2 * e)
                # turn round on the side with the open view: halfway through a half turn the camera looks sideways,
                # and one side may be a wall at arm's length
                best = None
                for sg in (1.0, -1.0):
                    dd = np.where(d * sg < 0, d + 2 * math.pi * sg, d)
                    mid = [i for i in range(0, len(dd), every) if 0.15 < r[i] < 0.85]
                    view_ = sum(min(self.geo.ray(S[a + i], np.array([math.cos(yaw[a + i] + r[i] * dd[i]),
                                                                       math.sin(yaw[a + i] + r[i] * dd[i]), 0.0]),
                                                 1500.0)[0], 1500.0) for i in mid)
                    if best is None or view_ > best[0]:
                        best = (view_, dd)
                delta[a:b + 1] = best[1]
                ramp[a:b + 1] = r
            delta = gauss(delta, gs * 3)
            yaw = yaw + ramp * delta
            # looking back, aim down at the map, never out into the empty sky
            pb = np.minimum(pb, math.radians(end_pitch))
            pit = pit * (1 - ramp) + pb * ramp
        # banking: the camera leans into its turns like a drone or a plane (roll from the gaze's turn rate at cruise
        # speed, smoothed); a barrel roll turns it once round its axis in the longest open stretch
        rate = np.degrees(np.gradient(yaw)) / step * speed           # deg/s at cruise speed
        roll = gauss(np.clip(bank * rate, -max_bank, max_bank), gs)
        if barrel:
            hi_open = np.r_[(open_ > 0.9) & (lift > 150), False]
            best, a = (0, 0, 0), None
            for i, v in enumerate(hi_open):
                if v and a is None:
                    a = i
                elif not v and a is not None:
                    if s[i - 1] - s[a] > best[0]:
                        best = (s[i - 1] - s[a], a, i - 1)
                    a = None
            if best[0] >= barrel_len * 1.5:
                c = s[best[1]] + best[0] / 2
                x = np.clip((s - (c - barrel_len / 2)) / barrel_len, 0, 1)
                roll = roll + 360.0 * x * x * (3 - 2 * x)
                barrel_at = round(float(c))
            else:
                barrel_at = None
        else:
            barrel_at = None
        # report: points where a wall fills the middle of the picture within 250 uu (leaning the gaze away there
        # made it jerky: the turn limit then slowed the flight to a crawl)
        close_view = 0
        for i in range(0, len(S), every):
            d = np.array([math.cos(yaw[i]) * math.cos(pit[i]), math.sin(yaw[i]) * math.cos(pit[i]), math.sin(pit[i])])
            close_view += int(self.geo.ray(S[i], d, 250.0)[0] < 250.0)
        k = max(int(round(150.0 / step)), 1)
        idx = list(range(0, len(S), k))
        if idx[-1] != len(S) - 1:
            idx.append(len(S) - 1)
        keys = []
        for i in idx:
            d = np.array([math.cos(yaw[i]) * math.cos(pit[i]), math.sin(yaw[i]) * math.cos(pit[i]), math.sin(pit[i])])
            keys.append(dict(p=[float(v) for v in S[i]], at=[float(v) for v in S[i] + d * 600.0], roll=round(float(roll[i]), 2)))
        info = dict(pulled_to_route=round(float((w > 0.5).mean()), 3), gaze_along_path=round(float((vw > 0.5).mean()), 3), end_rise=end_rise, close_view=close_view, barrel_at=barrel_at, max_roll=round(float(np.abs(roll).max()) if not barrel_at else float(max_bank), 1),
                    pull_backs=[[round(float(s[a])), round(float(s[b]))] for a, b, _ in runs])
        return keys, float(s[-1]), info

    def keys(self, drone, order, lifts=None, look_ahead=900.0, pitch=-6.0):
        """Camera keys along the tour; U-turns at dead ends become small loops where the walls allow.
        The gaze goes to the farthest point ahead on the route that the camera can actually see (at a corner the
        route point behind the wall made it stare at the wall), at the route's LOW height: when the drone is high
        in a big room it looks down at the map, not out into the sky."""
        lifts = lifts if lifts is not None else [0.0] * len(drone)
        low = np.array(drone, float)
        low[:, 2] -= np.asarray(lifts, float)
        P, G = [drone[order[0]]], [low[order[0]]]
        for a, b, c in zip(order, order[1:], order[2:] + [None]):
            pb = drone[b]
            if c is not None and c == a:                    # dead end: turn on a loop instead of on the spot
                d = pb - drone[a]
                d[2] = 0
                L = np.linalg.norm(d)
                if L > 1:
                    d /= L
                    side = np.array([-d[1], d[0], 0.0])
                    for r in (150.0, 110.0, 80.0):
                        loop = [pb + d * r * 0.6 + side * r, pb + d * r * 1.1, pb + d * r * 0.6 - side * r]
                        if all(self.clear_line(x, y) for x, y in zip([P[-1]] + loop, loop + [pb])):
                            P += loop
                            G += [x - np.array([0, 0, pb[2] - low[b][2]]) for x in loop]
                            break
            P.append(pb)
            G.append(low[b])
        P, G = np.array(P), np.array(G)
        # densify long straights so the look-ahead and the height follow the route
        Q, H = [P[0]], [G[0]]
        for (a, b), (ga, gb) in zip(zip(P, P[1:]), zip(G, G[1:])):
            n = int(np.linalg.norm(b - a) // 400)
            Q += [a + (b - a) * (k / (n + 1)) for k in range(1, n + 1)] + [b]
            H += [ga + (gb - ga) * (k / (n + 1)) for k in range(1, n + 1)] + [gb]
        Q, H = np.array(Q), np.array(H)
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))])

        def route_at(dist):
            j = min(max(int(np.searchsorted(s, dist)), 1), len(Q) - 1)
            w = (dist - s[j - 1]) / max(s[j] - s[j - 1], 1e-9)
            return H[j - 1] + (H[j] - H[j - 1]) * w
        keys = []
        for i, p in enumerate(Q):
            ahead = None
            for d in (look_ahead, look_ahead * 0.7, look_ahead * 0.5, look_ahead * 0.33, 220.0):
                t = min(s[i] + d, s[-1] - 1e-6)
                if t <= s[i] + 1:
                    break
                q = route_at(t) + np.array([0, 0, 40.0])
                v = q - p
                L = float(np.linalg.norm(v))
                if L > 1 and self.geo.ray(p, v / L, L)[0] > L - 1:
                    ahead = q
                    break
            if ahead is None:                                  # nothing visible ahead: keep the last direction
                ahead = np.asarray(keys[-1]['at'], float) if keys else Q[min(i + 1, len(Q) - 1)]
            g = ahead - p
            if np.linalg.norm(g[:2]) < 1:
                g = np.asarray(keys[-1]['at'], float) - p if keys else np.array([1.0, 0, 0])
            h = np.linalg.norm(g[:2])
            # the gaze dips with the height difference to the route ahead (a high drone looks down at it)
            ang = max(math.degrees(math.atan2(g[2], max(h, 1.0))), -55.0) + pitch
            g = np.array([g[0], g[1], h * math.tan(math.radians(ang))])
            keys.append(dict(p=[float(v) for v in p], at=[float(v) for v in p + g / np.linalg.norm(g) * 600.0]))
        return keys, float(s[-1])


def build_fitting(shot, fps):
    """cam_path frames; when the gaze limit needs more time than the shot has, lengthen the shot to that time."""
    import contextlib, io, re
    for _ in range(3):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            frames = cam_path.build(shot, fps)
        m = re.search(r'needs ([\d.]+) s of cruise, the shot gives ([\d.]+) s', err.getvalue())
        if not m:
            return frames, shot['dur']
        shot['dur'] *= float(m.group(1)) / float(m.group(2)) * 1.01
    return frames, shot['dur']


def captured(lines, kdt, fps):
    """The frames DDFlyConsole will render from the keys (same Catmull-Rom through position, look-at and fov)."""
    import re
    K = []
    for l in lines:
        v = [float(x) for x in re.findall(r'[-\d.]+', l.split('roll')[0])]
        K.append(v[:7])
    K = np.array(K)
    n = int(math.floor((len(K) - 1) * kdt * fps)) + 1
    out = []
    for i in range(n):
        u = i / fps / kdt
        k = min(int(u), len(K) - 2)
        w = min(max(u - k, 0.0), 1.0)
        a_, b, c, d = K[max(k - 1, 0)], K[k], K[k + 1], K[min(k + 2, len(K) - 1)]
        q = 0.5 * ((2 * b) + (c - a_) * w + (2 * a_ - 5 * b + 4 * c - d) * w * w + (3 * b - a_ - 3 * c + d) * w ** 3)
        out.append(dict(p=[round(float(x), 2) for x in q[:3]], at=[round(float(x), 2) for x in q[3:6]],
                        fov=round(float(q[6]), 2)))
    return out


def fast_check(geo, frames, margin):
    """Every frame: distance to the closest surface and no surface crossed since the frame before (the view-ahead
    checks of cam_check are left out: a wall straight ahead before a corridor turn is normal in a flythrough)."""
    rows, prev = [], None
    for i, f in enumerate(frames):
        p = np.asarray(f['p'], float)
        near = geo.nearest(p, cap=margin + 60)
        cross = False
        if prev is not None:
            seg = p - prev
            L = float(np.linalg.norm(seg))
            cross = L > 1e-6 and geo.ray(prev, seg / L, L)[0] <= L
        bad = (['near'] if near < margin else []) + (['cross'] if cross else [])
        rows.append(dict(i=i, near=round(near, 1), bad=bad))
        prev = p
    return rows


def away(geo, q):
    """Unit direction away from the closest surface at q (finite differences of the distance), or None."""
    g = np.zeros(3)
    for ax in range(3):
        e = np.zeros(3)
        e[ax] = 6.0
        g[ax] = geo.nearest(q + e, cap=400) - geo.nearest(q - e, cap=400)
    n = np.linalg.norm(g)
    return g / n if n > 1e-6 else None


def push_keys(geo, lines, flown, bad, kdt, fps, margin, spread=0.0):
    """Move the capture keys on both sides of each failing frame away from the closest surface. The keys stay at their
    times, so the rest of the flight is not changed. spread > 0: the push fades out over a bell curve of that many
    keys (sd) on each side, a gentle bend instead of a bump (moving 4 keys alone jolted the camera's speed)."""
    import re
    step = kdt * fps
    keys = []
    for l in lines:
        m = re.match(r'p=([-\d.]+),([-\d.]+),([-\d.]+) at=([-\d.]+),([-\d.]+),([-\d.]+) (.*)', l.replace('ddpath add ', ''))
        keys.append([np.array([float(m.group(i)) for i in (1, 2, 3)]), np.array([float(m.group(i)) for i in (4, 5, 6)]),
                     m.group(7)])
    shift = {}
    for r in bad:
        p = np.asarray(flown[r['i']]['p'], float)
        d = away(geo, p)
        if d is None:
            continue
        need = (margin + 10 - r['near'])
        u = r['i'] / step
        k0 = int(u)
        near = ((k0 - 1, 0.5), (k0, 1.0), (k0 + 1, 1.0), (k0 + 2, 0.5)) if spread <= 0 else \
            [(k, min(1.0, 1.15 * math.exp(-0.5 * ((k - u) / spread) ** 2)))
             for k in range(int(u - 3 * spread), int(u + 3 * spread) + 2)]
        for k, w in near:
            if 0 <= k < len(keys):
                v = d * need * w
                if k not in shift or np.linalg.norm(v) > np.linalg.norm(shift[k]):
                    shift[k] = v
    for k, v in shift.items():
        keys[k][0] = keys[k][0] + v
        keys[k][1] = keys[k][1] + v
    return ['p={:.1f},{:.1f},{:.1f} at={:.1f},{:.1f},{:.1f} {}'.format(*k[0], *k[1], k[2]) for k in keys]


def nudge(geo, keys, frames, bad, margin):
    """Push the route away from the walls where many frames come too close: the key nearest to each failing spot is
    moved out. (Extra keys were tried: they shift the timing, and the spot moves along.) The last few spots are
    corrected on the capture keys (push_keys)."""
    P = np.array([k['p'] for k in keys])
    groups, cur = [], []
    for r in bad:                                          # runs of consecutive failing frames = one spot each
        if cur and r['i'] - cur[-1]['i'] > 3:
            groups.append(cur)
            cur = []
        cur.append(r)
    if cur:
        groups.append(cur)
    moved = 0
    for g in groups:
        r = min(g, key=lambda x: x['near'])
        p = np.asarray(frames[r['i']]['p'], float)
        k = int(np.argmin(np.linalg.norm(P - p, axis=1)))
        d = away(geo, p)
        if d is None:
            continue
        q = P[k]
        P[k] = q + d * (margin + 14 - r['near']) * 1.15
        keys[k]['at'] = list(np.asarray(keys[k]['at']) + (P[k] - q))
        keys[k]['p'] = [float(v) for v in P[k]]
        moved += 1
    return moved


def smoothness(frames, fps):
    """How calm the flight is: the gaze turn rate (deg/s) and the speed range of the frames the game will fly."""
    P = np.array([f['p'] for f in frames], float)
    A = np.array([f['at'] for f in frames], float) - P
    A /= np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-9)
    ang = np.degrees(np.arccos(np.clip((A[1:] * A[:-1]).sum(1), -1, 1))) * fps
    v = np.linalg.norm(np.diff(P, axis=0), axis=1) * fps
    mid = v[int(len(v) * 0.05):int(len(v) * 0.95)] if len(v) > 40 else v
    return dict(turn_p99=round(float(np.percentile(ang, 99)), 1), turn_max=round(float(ang.max()), 1),
                speed_min=round(float(mid.min())), speed_max=round(float(mid.max())))


def plot(path, drone, edges, order, main, lifts):
    from PIL import Image, ImageDraw
    xy = drone[:, :2]
    lo, hi = xy.min(0) - 200, xy.max(0) + 200
    S = 1400 / max(hi - lo)
    W, H = int((hi[0] - lo[0]) * S) + 40, int((hi[1] - lo[1]) * S) + 40
    im = Image.new('RGB', (W, H), (12, 14, 20))
    d = ImageDraw.Draw(im)
    f = lambda p: (20 + (p[0] - lo[0]) * S, 20 + (p[1] - lo[1]) * S)   # noqa: E731
    for (i, j) in edges:
        d.line([f(drone[i]), f(drone[j])], fill=(60, 70, 90), width=5)
    for a, b in zip(order, order[1:]):
        k = min(1.0, max(lifts[a], lifts[b]) / 500)
        d.line([f(drone[a]), f(drone[b])], fill=(int(80 + 175 * k), int(200 - 80 * k), int(255 - 200 * k)), width=2)
    for i in main:
        x, y = f(drone[i])
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=(230, 230, 230))
    x, y = f(drone[order[0]])
    d.ellipse((x - 8, y - 8, x + 8, y + 8), outline=(255, 210, 80), width=3)
    im.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('map')
    ap.add_argument('out')
    ap.add_argument('--style', choices=('cinematic', 'cover'), default='cinematic',
                    help='cinematic: the main routes, high and smooth; cover: every route once, low')
    ap.add_argument('--speed', type=float, default=None, help='cruise speed in uu/s (a player runs at ~400; '
                    'default 420 cinematic, 520 cover)')
    ap.add_argument('--low', type=float, default=None, help='drone height above the floor (uu; 150 / 100)')
    ap.add_argument('--rise', type=int, default=1, help='1: climb in big open rooms')
    ap.add_argument('--fov', type=float, default=90.0)
    ap.add_argument('--fps', type=int, default=60)
    ap.add_argument('--kdt', type=float, default=0.2, help='seconds between camera keys (the capture holds 2048)')
    ap.add_argument('--margin', type=float, default=None, help='minimum distance to any surface (uu; 40 cinematic, 24 '
                    'cover; a player is 17 uu wide)')
    ap.add_argument('--max-turn', type=float, default=None, help='deg/s the gaze may turn (30 / 60)')
    ap.add_argument('--spur', type=float, default=400.0, help='side branches shorter than this are seen in passing')
    ap.add_argument('--look-ahead', type=float, default=None, help='uu along the route the camera looks ahead')
    ap.add_argument('--keep', type=float, default=0.8, help='cinematic: share of the route network flown, busiest first')
    ap.add_argument('--smooth', type=float, default=500.0, help='cinematic: uu over which the route is smoothed')
    ap.add_argument('--bank', type=float, default=6.0, help='cinematic: most the camera leans into turns (deg; 0 = level)')
    ap.add_argument('--barrel-roll', type=int, default=0, help='cinematic: 1 = one slow 360 deg roll in the longest open stretch')
    ap.add_argument('--reverse', type=int, default=1, help='cinematic: pull-backs looking back (the first opens the '
                    'flight)')
    a = ap.parse_args()
    cine = a.style == 'cinematic'
    a.speed = a.speed or (420.0 if cine else 520.0)
    a.low = a.low or (110.0 if cine else 100.0)
    a.max_turn = a.max_turn or (30.0 if cine else 60.0)
    a.look_ahead = a.look_ahead or (1100.0 if cine else 900.0)
    a.margin = a.margin or (40.0 if cine else 24.0)               # cinematic: no close pass by pillars and frames
    os.makedirs(a.out, exist_ok=True)
    geo_path = os.path.join(a.out, 'geo.json')
    if not os.path.exists(geo_path):
        extract(find_map(a.map), geo_path)
    pl = Planner(geo_path, low=a.low, rise=bool(a.rise), spur=a.spur,
                 lift_frac=0.6 if cine else 0.45, lift_max=650.0 if cine else 400.0)
    drone, lifts, edges, main_, left_out, parts, passing = pl.network()
    info = {}
    if cine:
        net = edges
        edges, score = pl.main_routes(net, lifts, keep=a.keep)
        main_ = sorted({i for e in edges for i in e})
        order, extra = pl.grand_trail(edges, score, drone, high=[i for i in main_ if lifts[i] > 100]), 0.0
        if lifts[order[-1]] > lifts[order[0]]:
            order = order[::-1]                                      # open high in the bigger room
        if lifts[order[-1]] < 150:
            # end in a big room too (the closing crane needs space): the nearest high point within reach
            adj, back = {}, tuple(sorted(order[-2:]))
            for (i, j), L in net.items():
                if (i, j) != back:                                   # no U-turn back along the last link
                    adj.setdefault(i, []).append((j, L)), adj.setdefault(j, []).append((i, L))
            dist, prev = shortest(adj, order[-1])
            reach = max(5000.0, 0.6 * sum(edges[tuple(sorted(e))] for e in zip(order, order[1:])))
            near = [i for i in dist if lifts[i] > 100 and 600 < dist[i] < reach]
            if near:
                t = max(near, key=lambda i: lifts[i] - dist[i] * 0.05)
                tail = [t]
                while tail[-1] != order[-1]:
                    tail.append(prev[tail[-1]])
                order += tail[::-1][1:]
                info['ending'] = round(dist[t])
        info['network_length'] = round(sum(net.values()))
        info['main_length'] = round(sum(edges.values()))
        edges = {tuple(sorted(e)): net[tuple(sorted(e))] for e in zip(order, order[1:])}
    else:
        starts = [i for i in main_ if pl.nav[i]['class'] == 'PlayerStart'] or main_
        order, extra = pl.tour(edges, starts[0])
    links = sum(edges.values())
    if cine:
        kw = dict(look_ahead=a.look_ahead, smooth=a.smooth, margin=a.margin, reverse=a.reverse, speed=a.speed, max_bank=a.bank, barrel=bool(a.barrel_roll))
        keys, length, more = pl.cinematic(drone, lifts, order, **kw)
        if keys is None:                                    # end with the last big open stretch (closing reveal)
            keys, length, more = pl.cinematic(drone, lifts, order, cut=more['cut'], **kw)
            more['cut'] = round(length)
        info.update(more)
    else:
        keys, length = pl.keys(drone, order, lifts, look_ahead=a.look_ahead)
    shot = dict(name='flight', dur=length / a.speed, keys=[dict(k, fov=a.fov) for k in keys], speed='trap',
                ramp=0.05 if cine else 0.03, ramp_out=min(4.5 * a.speed / length, 0.3) if cine else None, look='dir', max_turn=a.max_turn, brake=600.0 if cine else 320.0,
                max_speed=a.speed * (1.2 if cine else 1.35))
    for attempt in range(4):
        frames, need = build_fitting(shot, a.fps)
        lines = cam_path.ddpath(frames, a.fps, a.kdt)[1:]
        # check what the game will fly: the keys every kdt and the same Catmull-Rom curve DDFlyConsole draws through
        # them (it can stray from the planned frames by ~20 uu in sharp turns), not the planned frames
        flown = captured(lines, a.kdt, a.fps)
        rows = fast_check(pl.geo, flown, a.margin)
        bad = [r for r in rows if r['bad']]
        if not bad:
            break
        if len(bad) <= 60:
            break                                          # a few spots: corrected on the keys below
        # many spots: push the route keys around them away from the walls and build again
        moved = nudge(pl.geo, shot['keys'], flown, bad, a.margin)
        print(f'attempt {attempt + 1}: {len(bad)} frames too close, {moved} route keys moved away from the walls')
    # the last few spots: push the capture keys on both sides of each one outwards (timing unchanged)
    for attempt in range(10):
        if not bad:
            break
        lines = push_keys(pl.geo, lines, flown, bad, a.kdt, a.fps, a.margin, spread=2.5 if cine else 0.0)
        flown = captured(lines, a.kdt, a.fps)
        rows = fast_check(pl.geo, flown, a.margin)
        bad = [r for r in rows if r['bad']]
        print(f'key correction {attempt + 1}: {len(bad)} frames too close')
    sm = dict(ok=not bad, min_near=min(r['near'] for r in rows))
    info['smooth'] = smoothness(flown, a.fps)
    dur = shot['dur']
    json.dump(dict(fps=a.fps, frames=flown), open(os.path.join(a.out, 'flight.frames.json'), 'w'))
    import shotfile
    shotfile.save(shotfile.new(flown, a.fps, game='ut99', map=os.path.splitext(os.path.basename(a.map))[0], name='flight',
                               source='flythrough.py'), os.path.join(a.out, 'flight.shot.json'))
    with open(os.path.join(a.out, 'flight.keys.txt'), 'w') as f:
        f.write('\n'.join(l.replace('ddpath add ', '') for l in lines) + '\n')
    route = dict(map=a.map, kdt=a.kdt, fps=a.fps, nodes=len(pl.nav), used=len(main_), left_out=[pl.nav[i]['class'] for i in left_out],
                 links=len(edges), link_length=round(links), repeated=round(extra), tour=order,
                 seen_in_passing=len(passing), tour_length=round(length), seconds=round(dur, 1), frames=len(frames),
                 keys=len(lines),
                 high=[i for i in main_ if lifts[i] > 50], check=dict(ok=sm['ok'], bad=len(bad),
                                                                     min_near=sm['min_near'],
                                                                     first_bad=bad[:10]), style=a.style, **info)
    json.dump(route, open(os.path.join(a.out, 'route.json'), 'w'), indent=1)
    plot(os.path.join(a.out, 'route.png'), drone, edges, order, main_, lifts)
    print(f'{a.map}: {len(pl.nav)} navigation points, {len(main_)} on the route network ({len(left_out)} not reachable '
          f'by air at this height), {len(edges)} links = {links:.0f} uu; tour {length:.0f} uu '
          f'({extra:.0f} uu flown twice), {dur:.0f} s at {a.speed:.0f} uu/s = {len(frames)} frames, {len(lines)} keys; '
          f'{len(route["high"])} points high in big rooms, {len(passing)} short side branches seen in passing')
    print(f'smooth: gaze turns {info["smooth"]["turn_p99"]} deg/s (99%), max {info["smooth"]["turn_max"]}; '
          f'speed {info["smooth"]["speed_min"]}-{info["smooth"]["speed_max"]} uu/s'
          + (f'; flew {links:.0f} uu of {info["main_length"]} uu main routes ({info["network_length"]} uu in all), '
             f'pull-backs at {info["pull_backs"]}' if cine else ''))
    print(f'check: {"OK" if sm["ok"] else "FAIL"}, closest {sm["min_near"]:.0f} uu, {len(bad)} frames flagged'
          + (': ' + ', '.join(f'{r["i"]} {"/".join(r["bad"])}' for r in bad[:8]) if bad else ''))
    return 0 if sm['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
