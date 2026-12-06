"""Camera finder: a spot sees every must point, never through a pillar, and stays inside the room."""
import json
import os
import sys
import unittest

import numpy as np

from helpers import TOOLS, run, tempdir, write_json

sys.path.insert(0, os.path.join(TOOLS, 'mapgen'))
import cam_find as F  # noqa: E402
from cam_check import Geo  # noqa: E402


def box(lo, hi, inward):
    """Six quads of an axis box; normals point in (a room) or out (a pillar)."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    s = -1 if inward else 1
    faces = [
        ([[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]], [-s, 0, 0]),
        ([[x1, y0, z0], [x1, y0, z1], [x1, y1, z1], [x1, y1, z0]], [s, 0, 0]),
        ([[x0, y0, z0], [x0, y0, z1], [x1, y0, z1], [x1, y0, z0]], [0, -s, 0]),
        ([[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]], [0, s, 0]),
        ([[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]], [0, 0, -s]),
        ([[x0, y0, z1], [x0, y1, z1], [x1, y1, z1], [x1, y0, z1]], [0, 0, s]),
    ]
    return [dict(v=v, n=n, flags=0) for v, n in faces]


PILLAR = ([-700, -150, 0], [-450, 150, 1000])
MUST = [[0, 0, 60], [300, 0, 60]]


def segment_hits_box(a, b, lo, hi):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    t0, t1 = 0.0, 1.0
    for k in range(3):
        if abs(d[k]) < 1e-9:
            if not lo[k] <= a[k] <= hi[k]:
                return False
            continue
        u, v = (lo[k] - a[k]) / d[k], (hi[k] - a[k]) / d[k]
        t0, t1 = max(t0, min(u, v)), min(t1, max(u, v))
        if t0 > t1:
            return False
    return True


class CamFind(unittest.TestCase):
    def geo(self, extra=()):
        d = tempdir(self)
        polys = box([-2000, -2000, 0], [2000, 2000, 1000], True) + box(*PILLAR, False)
        for lo, hi in extra:
            polys += box(lo, hi, False)
        return write_json(os.path.join(d, 'geo.json'), dict(polys=polys, actors=[]))

    def test_spots_see_every_must_point_past_the_pillar(self):
        geo = Geo(self.geo())
        cams, n = F.find(geo, dict(must=MUST, nice=[[150, 300, 60], [150, -300, 60]]), top=50)
        self.assertTrue(cams)
        self.assertEqual(n >= len(cams), True)
        for c in cams:
            p = c['p']
            self.assertTrue(-2000 < p[0] < 2000 and -2000 < p[1] < 2000 and 0 < p[2] < 1000, p)
            for m in MUST + [c['at']]:
                self.assertFalse(segment_hits_box(p, m, *PILLAR), (p, m))
            x, y, depth = F.project(np.array(p), np.array(c['at']), np.array(MUST, float), c['fov'])
            self.assertTrue((depth > 0).all() and np.abs(x).max() <= 0.85 and np.abs(y).max() <= 0.85)
            self.assertTrue(c['ddcam'].startswith('mode=static p='))
        scores = [c['score'] for c in cams]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_a_hidden_point_gives_no_spot(self):
        # the second must point sits inside a closed crate: nothing can see it
        geo = Geo(self.geo(extra=[([250, -50, 0], [350, 50, 200])]))
        self.assertEqual(F.find(geo, dict(must=MUST))[1], 0)

    def test_cli_writes_cameras_that_cam_check_accepts(self):
        geo = self.geo()
        d = os.path.dirname(geo)
        spec = write_json(os.path.join(d, 'spec.json'), dict(must=MUST, step_deg=30))
        out = os.path.join(d, 'cams.json')
        r = run([os.path.join(TOOLS, 'mapgen', 'cam_find.py'), geo, spec, '--out', out])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out, encoding='utf-8') as f:
            res = json.load(f)
        self.assertEqual(len(res['frames']), 1)
        r = run([os.path.join(TOOLS, 'mapgen', 'cam_check.py'), geo, out])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
