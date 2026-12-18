"""Camera paths stored in maps (tools/mapgen/campaths.py): the engine's spline kernel, BeginPlay linking (loops,
duplicate Positions), segment timing, cuts and the path end. Synthetic points; no map, no game."""
import math
import os
import sys
import unittest

from helpers import TOOLS

sys.path[:0] = [os.path.join(TOOLS, 'mapgen'), os.path.join(TOOLS, 'blender'), TOOLS]
import campaths as P  # noqa: E402


def pt(name, pos, x, rate=1.0, skip=False, end=False, fov=1.0, tag='Path'):
    return dict(name=name, tag=tag, position=pos, loc=[float(x), 0.0, 0.0], rot=[0, 0, 0], rate=rate, speed=1.0,
                fov=fov, end=end, skip=skip)


class Kernel(unittest.TestCase):
    def test_segment_ends_are_9_16_9_over_34(self):
        a, b, c, d = [0.0], [34.0], [68.0 * 2], [1000.0]
        self.assertAlmostEqual(P.spline(a, b, c, d, 0.0)[0], (9 * 0 + 16 * 34 + 9 * 136) / 34.0)
        self.assertAlmostEqual(P.spline(a, b, c, d, 1.0)[0], (9 * 34 + 16 * 136 + 9 * 1000) / 34.0)

    def test_evenly_spaced_points_pass_ends_and_middle_but_ease_between(self):
        # the engine's kernel is not linear-precise: between the segment ends and middle the camera eases a little
        x = [P.spline([0.0], [100.0], [200.0], [300.0], u)[0] for u in (0.0, 0.25, 0.5, 0.75, 1.0)]
        self.assertAlmostEqual(x[0], 100.0)
        self.assertAlmostEqual(x[2], 150.0)
        self.assertAlmostEqual(x[4], 200.0)
        self.assertTrue(x[0] < x[1] < x[2] < x[3] < x[4])
        self.assertAlmostEqual(x[1], 122.357, places=2)

    def test_kernel_values(self):
        self.assertEqual(P.splerp_kernel(0.0), 1.0)
        self.assertEqual(P.splerp_kernel(2.0), 0.0)
        self.assertEqual(P.splerp_kernel(1.0), 0.5625)


class Linking(unittest.TestCase):
    def test_path_loops_last_point_is_prev_of_first(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100), pt('c', 2, 200)]
        prev, nxt = P.link(pts)
        self.assertEqual((nxt[2], prev[0]), (0, 2))

    def test_later_point_on_a_used_position_takes_the_link(self):
        # actor order: b1 before b2, both Position 1; b2's BeginPlay runs last and becomes a.Next
        pts = [pt('a', 0, 0), pt('b1', 1, 100), pt('b2', 1, 150), pt('c', 2, 200)]
        prev, nxt = P.link(pts)
        self.assertEqual(pts[nxt[0]]['name'], 'b2')
        g = P.paths(pts, [], prev, nxt)['Path']
        self.assertIn('flies b2', g['warnings'][0])

    def test_tags_are_separate_paths(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100), pt('x', 0, 0, tag='Other'), pt('y', 1, 50, tag='Other')]
        prev, nxt = P.link(pts)
        self.assertEqual(sorted(P.paths(pts, [], prev, nxt)), ['Other', 'Path'])
        self.assertEqual(pts[nxt[1]]['name'], 'a')


class Flight(unittest.TestCase):
    def fly(self, pts, **kw):
        prev, nxt = P.link(pts)
        start = [i for i, p in enumerate(pts) if p['position'] == 0][-1]
        return P.fly(pts, prev, nxt, start, fps=kw.pop('fps', 200.0), **kw)

    def test_segment_time_follows_the_lerped_rate(self):
        # rate 0.2 -> 0.3 over one segment: integral of 1/(0.2 + 0.1 a) da = 10 ln 1.5 s
        pts = [pt('a', 0, 0, rate=0.2), pt('b', 1, 100, rate=0.3), pt('c', 2, 200, rate=1.0),
               pt('d', 3, 300, end=True)]
        frames = self.fly(pts)
        first_b = next(f['t'] for f in frames if f['seg'] == 'b')
        self.assertAlmostEqual(first_b, 10 * math.log(1.5), delta=0.01)

    def test_skip_flag_cuts_past_its_segment(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100, skip=True), pt('c', 2, 5000, skip=True), pt('d', 3, 9000),
               pt('e', 4, 9100), pt('f', 5, 9200, end=True)]
        frames = self.fly(pts)
        segs = [f['seg'] for f in frames]
        self.assertNotIn('b', segs)
        self.assertNotIn('c', segs)
        cut = next(f for f in frames if f['cut'])
        self.assertEqual(cut['seg'], 'd')
        self.assertEqual(len(P.shots(frames)), 2)

    def test_end_of_path_stops_on_arrival(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100), pt('c', 2, 200, end=True), pt('d', 3, 300)]
        frames = self.fly(pts)
        self.assertEqual({f['seg'] for f in frames}, {'a', 'b'})
        self.assertAlmostEqual(frames[-1]['t'], 2.0, delta=0.01)

    def test_a_loop_is_flown_once(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100), pt('c', 2, 200)]
        frames = self.fly(pts)
        self.assertAlmostEqual(frames[-1]['t'], 3.0, delta=0.01)

    def test_fov_scales_the_base(self):
        pts = [pt('a', 0, 0, fov=1.0), pt('b', 1, 100, fov=1.1), pt('c', 2, 200, end=True, fov=1.1)]
        frames = self.fly(pts, fov=80.0)
        self.assertAlmostEqual(frames[0]['fov'], 80.0)
        self.assertAlmostEqual(frames[-1]['fov'], 88.0, delta=0.1)

    def test_keys_are_evenly_spaced(self):
        pts = [pt('a', 0, 0), pt('b', 1, 100), pt('c', 2, 200, end=True)]
        frames = self.fly(pts, fps=60.0)
        lines = P.keys(frames, 60.0, 0.05)
        self.assertEqual(len(lines), len(frames[::3]))
        self.assertTrue(all(l.startswith('p=') and ' roll=' in l for l in lines))


if __name__ == '__main__':
    unittest.main()
