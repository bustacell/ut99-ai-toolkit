"""3D route planner: a made-up house with two floors and one hole between them. No map, no game."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

import numpy as np

from helpers import TOOLS

sys.path[:0] = [os.path.join(TOOLS, 'mapgen'), TOOLS]
import cam_check  # noqa: E402
import cam_route3d as R  # noqa: E402
import shotfile  # noqa: E402


def box(lo, hi):
    """the six sides of a box"""
    out = []
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for v in (lo[a], hi[a]):
            q = np.zeros((4, 3))
            q[:, a], q[:, b], q[:, c] = v, (lo[b], hi[b], hi[b], lo[b]), (lo[c], lo[c], hi[c], hi[c])
            out.append(dict(v=q.tolist(), n=np.eye(3)[a].tolist(), flags=0))
    return out


def house(folder, hole=300):
    """1400 x 500 x 700, a floor at half height that leaves `hole` uu open at the far end"""
    path = os.path.join(folder, 'geo.json')
    with open(path, 'w') as f:
        json.dump(dict(polys=box((0, 0, 0), (1400, 500, 700)) + box((0, 0, 340), (1400 - hole, 500, 360)), actors=[]), f)
    return path


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        R.main([str(a) for a in args])
    return out.getvalue()


class House(unittest.TestCase):
    def test_flies_up_through_the_hole(self):
        with tempfile.TemporaryDirectory() as d:
            geo, out = house(d), os.path.join(d, 'out')
            run(geo, out, '--map', 'DM-House', '--via', '150,250,100', '--via', '150,250,500', '--fps', 30)
            shot = shotfile.load(os.path.join(out, 'flight.shot.json'))
            p = np.array([f['p'] for f in shot['frames']])
            self.assertEqual(shot['map'], 'DM-House')
            for name in ('flight.keys.txt', 'route.json', 'check.json', 'route3d.png'):
                self.assertTrue(os.path.exists(os.path.join(out, name)), name)
            self.assertLess(np.linalg.norm(p[0] - (150, 250, 100)), 60)
            self.assertLess(np.linalg.norm(p[-1] - (150, 250, 500)), 60)
            through = p[np.abs(p[:, 2] - 350).argmin()]                    # where it changes the floor
            self.assertGreater(through[0], 1100 + 40)
            g = cam_check.Geo(geo)
            self.assertGreaterEqual(min(g.nearest(q) for q in p), 40)
            v = np.linalg.norm(np.diff(p, axis=0), axis=1) * 30
            self.assertTrue((abs(v - 400) < 40).all(), (v.min(), v.max()))

    def test_no_way_through_a_hole_that_is_too_small(self):
        with tempfile.TemporaryDirectory() as d:
            geo, out = house(d, 60), os.path.join(d, 'out')
            # the upper place cannot be reached: the flight stays on one floor and says so
            text = run(geo, out, '--map', 'M', '--via', '150,250,100', '--via', '1200,250,100', '--via', '700,250,550')
            self.assertIn('cannot be reached', text)
            z = np.array([f['p'][2] for f in shotfile.load(os.path.join(out, 'flight.shot.json'))['frames']])
            self.assertLess(z.max(), 340)

    def test_bad_calls(self):
        with tempfile.TemporaryDirectory() as d:
            geo = house(d)
            for args in ((geo, d + '/o', '--map', 'M', '--via', '1,2,3'), (geo, d + '/o', '--via', '1,2,3', '--via', '9,9,9'),
                         (d, d, '--via', '1,2,3'), (geo, d + '/o', '--map', 'M', '--via', '1,2')):
                with self.assertRaises(SystemExit):
                    run(*args)
            self.assertFalse(os.path.exists(d + '/o'))


class Parts(unittest.TestCase):
    def test_a_place_goes_in_where_the_detour_is_smallest(self):
        way = [(0, 0, 0), (10, 0, 0), (20, 0, 0)]
        self.assertEqual((R.insert(way, (14, 1, 0)), way[2]), (2, (14, 1, 0)))

    def test_spurs_go_unless_a_place_lies_on_them(self):
        x = np.arange(0, 801, 20.0)
        main, side = np.stack([x, 0 * x, 0 * x], 1), np.stack([0 * x + 400, x, 0 * x], 1)
        way = np.concatenate([main[:21], side[1:], side[-2::-1], main[21:]])
        self.assertLess(R.without_spurs(way, [])[:, 1].max(), 25)
        self.assertEqual(R.without_spurs(way, [20 + 40])[:, 1].max(), 800)

    def test_places_with_a_minus(self):
        self.assertEqual(R.joined(['a', '--via', '-1,2,3', '--low', '5']), ['a', '--via=-1,2,3', '--low', '5'])


if __name__ == '__main__':
    unittest.main()
