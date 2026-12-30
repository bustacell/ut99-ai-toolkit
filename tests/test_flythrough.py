"""Flythrough planner: the tour covers every link, the capture curve meets its keys, the check flags close and crossing
frames. Synthetic graphs and a stand-in geometry; no map, no game."""
import math
import os
import sys
import unittest

import numpy as np

from helpers import TOOLS

sys.path[:0] = [os.path.join(TOOLS, 'mapgen'), os.path.join(TOOLS, 'blender'), TOOLS]
import flythrough as F  # noqa: E402


class Tour(unittest.TestCase):
    def covers(self, edges, start):
        order, extra = F.Planner.tour(edges, start)
        flown = {tuple(sorted(e)) for e in zip(order, order[1:])}
        self.assertEqual(order[0], start)
        self.assertTrue(set(edges) <= flown, (edges, order))
        for a, b in zip(order, order[1:]):                 # only real links are flown
            self.assertIn(tuple(sorted((a, b))), edges)
        return order, extra

    def test_loop_is_flown_once(self):
        edges = {(0, 1): 100.0, (1, 2): 100.0, (2, 3): 100.0, (0, 3): 100.0}
        order, extra = self.covers(edges, 0)
        self.assertEqual((len(order), extra), (5, 0.0))

    def test_dead_end_is_flown_there_and_back(self):
        edges = {(0, 1): 100.0, (1, 2): 100.0, (2, 3): 100.0, (0, 3): 100.0, (2, 4): 50.0}
        order, extra = self.covers(edges, 0)
        self.assertEqual(extra, 50.0)                      # the spur is the only part flown twice
        self.assertEqual(sum(1 for e in zip(order, order[1:]) if set(e) == {2, 4}), 2)

    def test_odd_junctions_are_paired_by_shortest_ways(self):
        # two squares joined at a corridor: four odd junctions, the cheap pairs are doubled, not the long ones
        edges = {(0, 1): 100.0, (1, 2): 100.0, (2, 3): 100.0, (0, 3): 100.0, (3, 4): 300.0, (2, 5): 300.0,
                 (4, 5): 100.0, (4, 6): 100.0, (5, 7): 100.0, (6, 7): 100.0}
        order, extra = self.covers(edges, 0)
        self.assertLessEqual(extra, 200.0)


class Cinematic(unittest.TestCase):
    # a ring of 6 points (hexagon) with a dead-end spur at 0 and a cross link 1-4
    drone = np.array([[math.cos(k * math.pi / 3) * 1000, math.sin(k * math.pi / 3) * 1000, 100.0] for k in range(6)]
                     + [[2200.0, 0.0, 100.0]])
    edges = {(0, 1): 1000.0, (1, 2): 1000.0, (2, 3): 1000.0, (3, 4): 1000.0, (4, 5): 1000.0, (0, 5): 1000.0,
             (0, 6): 1200.0, (1, 4): 2000.0}

    def test_trail_flows_without_repeats_or_u_turns(self):
        score = {e: 1.0 for e in self.edges}
        trail = F.Planner.grand_trail(self.edges, score, self.drone, max_turn=100.0)
        links = [tuple(sorted(e)) for e in zip(trail, trail[1:])]
        self.assertEqual(len(links), len(set(links)))      # no link twice
        for e in links:
            self.assertIn(e, self.edges)
        for a, b, c in zip(trail, trail[1:], trail[2:]):
            self.assertNotEqual(a, c)                       # no U-turn
        self.assertGreaterEqual(len(links), 6)              # most of the ring, not a short piece

    def test_busy_links_rank_first(self):
        pl = F.Planner.__new__(F.Planner)
        pl.nav = [dict(**{'class': 'PathNode'}) for _ in range(7)]
        score = pl.importance(self.edges)
        self.assertGreater(score[(0, 1)], score[(0, 6)])    # ring link beats the dead end

    def test_smoothness_measures_turn_rate_and_speed(self):
        # 60 fps, 10 uu per frame (600 uu/s), the gaze turning 0.5 deg per frame (30 deg/s)
        frames = []
        for i in range(120):
            a = math.radians(0.5 * i)
            frames.append(dict(p=[10.0 * i, 0.0, 0.0], at=[10.0 * i + math.cos(a) * 600, math.sin(a) * 600, 0.0]))
        sm = F.smoothness(frames, 60)
        self.assertAlmostEqual(sm['turn_max'], 30.0, delta=0.5)
        self.assertEqual((sm['speed_min'], sm['speed_max']), (600, 600))

    def test_gauss_keeps_ends_and_straight_lines(self):
        x = np.linspace(0, 100, 51)
        self.assertTrue(np.allclose(F.gauss(x, 3)[10:-10], x[10:-10]))
        A = np.stack([x, x * 2], 1)
        self.assertEqual(F.gauss(A, 3).shape, A.shape)


class Corridor:
    """Stand-in geometry: a corridor between the walls y = 0 and y = 400 (no floor or ceiling)."""
    def nearest(self, p, cap=600.0):
        return min(abs(p[1]), abs(400 - p[1]), cap)

    def ray(self, o, d, length):
        best = math.inf
        for wall in (0.0, 400.0):
            if d[1] != 0:
                t = (wall - o[1]) / d[1]
                if 1e-6 < t <= length:
                    best = min(best, t)
        return best, 0


class Lanes(unittest.TestCase):
    def test_route_moves_to_the_middle_of_the_corridor(self):
        pl = F.Planner.__new__(F.Planner)
        pl.geo = Corridor()
        Q = np.array([[x, 100.0, 50.0] for x in np.arange(0, 3000, 50.0)])    # off-centre lane
        C, _ = pl.centre_lanes(Q, Q.copy(), 50.0)
        mid = C[len(C) // 4: 3 * len(C) // 4, 1]
        self.assertTrue(np.all(np.abs(mid - 200) < 25), mid)

    def test_a_flight_that_ends_in_a_tight_place(self):
        # the corridor is tight up to its last point: no open stretch for a closing turn, and no index past the end
        pl = F.Planner.__new__(F.Planner)
        pl.geo = Corridor()
        drone = np.array([[x, 200.0, 100.0] for x in np.arange(0, 6001, 500.0)])
        keys, length, info = pl.cinematic(drone, np.zeros(len(drone)), list(range(len(drone))))
        self.assertGreater(length, 5000)
        self.assertEqual(info['pull_backs'], [])

    def test_soft_push_bends_gently(self):
        keys = [f'p={x:.1f},30.0,0.0 at={x:.1f},630.0,0.0 fov=90.00 roll=0.00' for x in range(0, 1000, 50)]
        flown = F.captured(keys, 0.2, 60)
        bad = [r for r in F.fast_check(Geo(), flown, 40) if r['bad']]
        hard = F.push_keys(Geo(), keys, flown, bad[:1], 0.2, 60, 40)
        soft = F.push_keys(Geo(), keys, flown, bad[:1], 0.2, 60, 40, spread=2.5)
        moved = lambda ls: sum(1 for a, b in zip(ls, keys) if a != b)                 # noqa: E731
        self.assertGreater(moved(soft), moved(hard))           # the push fades over more keys

    def test_maxfilter(self):
        self.assertEqual(list(F.maxfilter([0, 0, 3, 0, 0, 0], 1)), [0, 3, 3, 3, 0, 0])


class CaptureCurve(unittest.TestCase):
    def test_curve_meets_the_keys_and_has_every_frame(self):
        keys = [f'p={x:.1f},0.0,100.0 at={x + 600:.1f},0.0,90.0 fov=90.00 roll=0.00' for x in (0, 100, 250, 450, 700)]
        flown = F.captured(keys, 0.2, 60)
        self.assertEqual(len(flown), 4 * 12 + 1)           # (keys - 1) * kdt * fps + 1
        for k, x in enumerate((0, 100, 250, 450, 700)):
            self.assertAlmostEqual(flown[k * 12]['p'][0], x, places=1)
        xs = [f['p'][0] for f in flown]
        self.assertTrue(all(b >= a for a, b in zip(xs, xs[1:])))   # no overshoot back along the line


class Geo:
    """Stand-in geometry: one wall, the plane y = 0 (the camera flies at y > 0)."""
    def nearest(self, p, cap=600.0):
        return min(abs(p[1]), cap)

    def ray(self, o, d, length):
        if d[1] == 0 or (o[1] > 0) == (o[1] + d[1] * length > 0):
            return math.inf, -1
        return -o[1] / d[1], 0


class Check(unittest.TestCase):
    def test_close_and_crossing_frames_are_flagged(self):
        frames = [dict(p=[x, y, 0.0]) for x, y in ((0, 100), (10, 60), (20, 20), (30, -10), (40, 50))]
        rows = F.fast_check(Geo(), frames, margin=24)
        self.assertEqual([r['bad'] for r in rows], [[], [], ['near'], ['near', 'cross'], ['cross']])

    def test_push_moves_the_keys_out_of_the_wall(self):
        keys = [f'p={x:.1f},30.0,0.0 at={x:.1f},630.0,0.0 fov=90.00 roll=0.00' for x in range(0, 500, 50)]
        flown = F.captured(keys, 0.2, 60)
        bad = [r for r in F.fast_check(Geo(), flown, 40) if r['bad']]
        self.assertTrue(bad)
        fixed = F.push_keys(Geo(), keys, flown, bad, 0.2, 60, 40)
        again = [r for r in F.fast_check(Geo(), F.captured(fixed, 0.2, 60), 40) if r['bad']]
        self.assertEqual(again, [])


if __name__ == '__main__':
    unittest.main()
