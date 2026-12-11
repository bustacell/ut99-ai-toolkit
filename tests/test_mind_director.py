"""Camera planner (mind_director): the third anchor and the static_best still camera, on a synthetic room."""
import json
import os
import sys
import unittest

import numpy as np

from helpers import TOOLS, run, tempdir, write_json

sys.path.insert(0, os.path.join(TOOLS, 'mapgen'))
sys.path.insert(0, os.path.join(TOOLS, 'mind'))
sys.path.insert(0, os.path.dirname(__file__))
from cam_check import Geo  # noqa: E402
import mind_director as D  # noqa: E402
from test_cam_find import box  # noqa: E402

PILLAR = ([250, -50, 0], [350, 50, 200])          # a pillar on the line between two players at the origin and x=600


def room_geo(d, pillar=False):
    polys = box([-2000, -2000, 0], [2000, 2000, 1000], True)
    if pillar:
        polys += box(*PILLAR, False)
    return write_json(os.path.join(d, 'geo.json'), dict(polys=polys, actors=[]))


def clear(geo, C, T, pad=8):
    d = T - C
    L = np.linalg.norm(d)
    return geo.ray(np.asarray(C, float), d / L, L - pad)[0] >= L - pad


class Anchors(unittest.TestCase):
    def test_point_anchor_is_always_in_clear_line_of_sight(self):
        d = tempdir(self)
        geo_path = room_geo(d, pillar=True)
        D.init(geo_path, 32)
        F = np.array([60.0, 0, 49])                   # the focus a little ahead of the subject
        S = np.array([0.0, 0, 39])                    # pawn origin: 39 uu above the floor
        X = np.array([600.0, 0, 79])                  # behind the pillar, on the far side of the subject's sight
        b = dict(dist=320, h=110, fov=80, style='follow')
        k, cost, cams = D._score((0, F, S, None, np.array([1.0, 0, 0]), b, X))
        finite = np.isfinite(cost)
        self.assertTrue(finite.any())
        for j in np.nonzero(finite)[0]:
            self.assertTrue(clear(D.G['geo'], cams[j], X + [0, 0, 0]), j)

    def test_static_pick_sees_every_anchor_in_every_moment(self):
        d = tempdir(self)
        geo = Geo(room_geo(d, pillar=True))
        samples = [[np.array([0.0, 0, 39]), np.array([600.0, 0, 39]), None] for _ in range(5)]
        C, F = D.static_pick(geo, samples, 56, 320, 110, 80)
        self.assertIsNotNone(C)
        for s in samples:
            for p in s[:2]:
                self.assertTrue(clear(geo, C, p + [0, 0, 28]))
                self.assertTrue(clear(geo, C, p + [0, 0, -12]))
        self.assertGreaterEqual(geo.nearest(C, cap=200), 56)

    def test_static_pick_reports_nothing_when_no_spot_is_clear(self):
        d = tempdir(self)
        geo = Geo(room_geo(d, pillar=False))
        samples = [[np.array([0.0, 0, 39]), np.array([9000.0, 0, 39]), None]]   # outside the room: no spot sees it
        self.assertEqual(D.static_pick(geo, samples, 56, 320, 110, 80), (None, None))


class StillShot(unittest.TestCase):
    def test_a_static_best_beat_holds_one_camera_through_its_span(self):
        d = tempdir(self)
        geo_path = room_geo(d)
        lines = []
        for k in range(0, 61):                        # 6 s: one player walks, the second one stands
            t = 10.0 + k * 0.1
            lines.append(f"t={t:.3f}|pawns=1:{k * 4:.0f},0,39:0;2:600,0,39:0;")
        frames_txt = os.path.join(d, 'frames.txt')
        with open(frames_txt, 'w') as f:
            f.write('\n'.join(lines) + '\n')
        spec = write_json(os.path.join(d, 'spec.json'), dict(
            geo=geo_path, pawns=frames_txt, mind=None, margin=56, cam_smooth=0.05, look_smooth=0.05,
            **{'from': 10.5, 'to': 15.5},
            beats=[dict(**{'from': 10.0}, subject='1', other='2', style='static_best', dist=320, h=110, fov=80),
                   dict(**{'from': 13.0}, subject='1', other='2', style='follow', dist=320, h=110, fov=80)]))
        prefix = os.path.join(d, 'out')
        r = run(['mind/mind_director.py', spec, prefix])
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        path = json.load(open(prefix + '.path.json'))
        t0, fps = path['t0'], path['fps']
        held = [f['p'] for i, f in enumerate(path['frames'])
                if 10.3 <= t0 + i / fps <= 12.7]
        self.assertGreater(len(held), 100)
        self.assertLess(np.ptp(np.array(held), axis=0).max(), 1e-3)


def plan(test, pawn_line, beats, frm=10.5, to=13.5):
    """Run the planner on the open synthetic room; pawn_line(t) gives the frames.txt pawns field at demo time t."""
    d = tempdir(test)
    frames_txt = os.path.join(d, 'frames.txt')
    with open(frames_txt, 'w') as f:
        for k in range(61):
            t = 9.0 + k * 0.1
            f.write(f"t={t:.3f}|pawns={pawn_line(t)}\n")
    spec = write_json(os.path.join(d, 'spec.json'), dict(
        geo=room_geo(d), pawns=frames_txt, mind=None, margin=56, beats=beats, **{'from': frm, 'to': to}))
    prefix = os.path.join(d, 'out')
    r = run(['mind/mind_director.py', spec, prefix])
    test.assertEqual(r.returncode, 0, r.stderr[-2000:])
    with open(prefix + '.check.json') as f:
        check = json.load(f)
    with open(prefix + '.path.json') as f:
        path = json.load(f)
    return check, path, r.stdout


FAR_PAIR = "1:-700,0,39:0;2:700,0,39:0;"          # 1400 uu apart: no 320 uu camera at 80 degrees holds both


class Framing(unittest.TestCase):
    def test_a_two_shot_backs_off_until_a_far_pair_fits(self):
        check, _, _ = plan(self, lambda t: FAR_PAIR,
                           [dict(**{'from': 10.0}, subject='1', other='2', style='two', dist=320, fov=80)])
        self.assertNotIn('other 2', check['out_of_frame'])
        self.assertNotIn('subject 1', check['out_of_frame'])

    def test_a_still_that_widens_its_lens_renders_with_that_lens(self):
        check, path, out = plan(self, lambda t: FAR_PAIR,
                                [dict(**{'from': 10.0}, subject='1', other='2', style='static_best', dist=320,
                                      fov=80)])
        self.assertIn('using', out)                   # the fallback was needed
        self.assertTrue(all(f['fov'] > 80 for f in path['frames']))
        self.assertEqual(check['out_of_frame'], {})   # pre-roll included: both players in every frame

    def test_a_third_anchor_stays_in_the_picture_while_the_pair_runs_away_from_it(self):
        # the pair runs off at 300 uu/s from a fixed point: aiming between the players only let the point drift out
        check, _, _ = plan(self, lambda t: f"1:{(t - 10.0) * 300:.0f},0,39:0;2:{(t - 10.0) * 300 + 500:.0f},0,39:0;",
                           [dict(**{'from': 10.0}, subject='1', other='2', style='two', dist=320, fov=80,
                                 point=[0, 0, 39])], to=14.5)
        self.assertEqual(check['out_of_frame'], {})

    def test_the_report_names_an_anchor_the_path_loses(self):
        P = {'1': (np.array([0.0, 20.0]), np.array([[0.0, 0, 39], [0.0, 0, 39]]), np.array([0, 0])),
             '2': (np.array([0.0, 20.0]), np.array([[0.0, 900, 39], [0.0, 900, 39]]), np.array([0, 0]))}
        beats = [dict(**{'from': 0.0}, subject='1', other='2', style='two', point=[0, -900, 39])]
        ts = np.arange(10.0, 11.0, 0.5)
        look_at_1 = [dict(p=[-400.0, 0, 100], at=[0.0, 0, 39], fov=60.0)] * len(ts)   # 2 and the point far off axis
        rep = D.framing_report(P, beats, ts, look_at_1)
        self.assertEqual(set(rep), {'other 2', 'point'})
        self.assertEqual(rep['other 2'], [(10.0, 10.5)])


if __name__ == '__main__':
    unittest.main()
