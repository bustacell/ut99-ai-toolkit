# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""tools/xray/xray_spot.py: finds a made-up camera again from places and pixels (no game, no map)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('needs numpy')

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'xray')]
import xray_camera as C                                                                              # noqa: E402
import xray_spot as S                                                                                # noqa: E402

PLACES = np.array([(0, 0, 0), (900, 100, 40), (300, 800, 500), (-500, 600, 120), (1000, 1100, -200), (200, -400, 700),
                   (-300, -200, 350), (700, 500, 900), (1300, 300, 250), (-100, 1200, 640)], float)


def camera(fov=80., right=0., up=0., roll=0., eye=(-1700, -900, 1100), look=(350, 420, 260)):
    d = np.subtract(look, eye).astype(float)
    return np.array([*eye, np.arctan2(d[1], d[0]), np.arctan2(d[2], np.hypot(*d[:2])), np.radians(roll), 1 / np.tan(np.radians(fov) / 2), right, up])


class Spot(unittest.TestCase):
    def same(self, r, q, place=2., angle=.1):
        self.assertIsNotNone(r)
        self.assertLess(np.linalg.norm(r['camera'][:3] - q[:3]), place)
        turn = np.degrees(r['camera'][3:6] - q[3:6])
        self.assertLess(abs((turn + 180) % 360 - 180).max(), angle)

    def test_same_camera_as_the_renderer(self):
        for roll in (0, 25):
            q = camera(roll=roll)
            F = S.axes(q[None])[0][0]
            M, _ = C.view(q[:3], q[:3] + F, 80, 1., roll=roll)
            clip = np.c_[PLACES, np.ones(len(PLACES))] @ M.T
            np.testing.assert_allclose(S.project(q, PLACES)[0][0], clip[:, :2] / clip[:, 3:], atol=1e-9)

    def test_finds_the_camera(self):
        for kind, q, squeeze, more in (('centred', camera(), 1., {}), ('cut off-centre', camera(right=.12, up=-.05), 1., {}),
                                       ('4:3 squeezed', camera(fov=90), 4 / 3, {}), ('centred', camera(roll=12), 1., dict(roll=True)),
                                       ('centred', camera(fov=90), 1., dict(fov=90))):
            with self.subTest(kind, **more):
                r = S.solve(PLACES, S.project(q, PLACES, squeeze)[0][0], **more)
                self.same(r, q)
                self.assertEqual((r['kind'], r['rival']), (kind, None))
                self.assertLess(r['left_out'].max(), 1e-3)

    def test_five_points_are_enough_when_they_are_exact(self):
        q = camera()
        self.same(S.solve(PLACES[:5], S.project(q, PLACES[:5])[0][0]), q)

    def test_one_wrong_point_does_not_move_the_camera(self):
        q = camera()
        Y = S.project(q, PLACES)[0][0] + np.random.default_rng(3).normal(0, .001, (len(PLACES), 2))
        Y[4] += (.25, -.2)
        r = S.solve(PLACES, Y)
        self.same(r, q, 60, 2)
        self.assertEqual(int(np.argmax(r['errors'])), 4)
        self.assertGreater(r['errors'][4], .2)

    def test_rough_points_say_so(self):
        q, rng = camera(right=.1), np.random.default_rng(5)
        Y = S.project(q, PLACES)[0][0]
        exact = S.solve(PLACES, Y + rng.normal(0, .0005, Y.shape))['spread']
        rough = S.solve(PLACES, Y + rng.normal(0, .008, Y.shape))['spread']
        self.assertGreater(rough, 5 * exact)

    def test_place_in_the_film_picture(self):
        q = camera(right=.1, up=.04)
        fov, (left, top, right, bottom) = S.in_film(q, 1., 1.)
        self.assertTrue(min(left, top) >= 0 and max(right, bottom) <= 1 and min(left, top, 1 - right, 1 - bottom) < 1e-9)
        M, _ = C.view(q[:3], q[:3] + S.axes(q[None])[0][0], fov, 16 / 9)
        clip = np.c_[PLACES, np.ones(len(PLACES))] @ M.T
        film = clip[:, :2] / clip[:, 3:] / [2, -2] + .5                                             # 0 to 1, from the top left
        old = S.project(q, PLACES)[0][0] / [2, -2] + .5
        np.testing.assert_allclose((film - (left, top)) / (right - left, bottom - top), old, atol=1e-3)


class Command(unittest.TestCase):
    def go(self, spec, *more):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            p, shot = os.path.join(d, 'points.json'), os.path.join(d, 'spot.shot.json')
            with open(p, 'w', encoding='utf-8') as f:
                json.dump(spec, f)
            code = S.main(['solve', p, '--out', shot, *more])
            made = None
            if os.path.exists(shot):
                with open(shot, encoding='utf-8') as f:
                    made = json.load(f)
            return code, out.getvalue(), made

    def points(self, q, size=(640, 480), n=None):
        P = S.project(q, PLACES)[0][0] * [size[0] / 2, -size[0] / 2] + np.array(size) / 2
        return dict(size=size, points=[[list(x), *map(float, y)] for x, y in zip(PLACES, P)][:n])

    def test_writes_a_shot(self):
        q = camera()
        code, text, shot = self.go(self.points(q))
        self.assertEqual(code, 0, text)
        f = shot['frames'][0]
        np.testing.assert_allclose(f['p'], q[:3], atol=2)
        np.testing.assert_allclose(np.subtract(f['at'], f['p']) / 1000, S.axes(q[None])[0][0], atol=.002)
        self.assertEqual(len(shot['picture_in_film']), 4)

    def test_few_rough_points_are_a_start(self):
        spec = self.points(camera(), (1024, 1024), 5)
        for p, e in zip(spec['points'], ((6, 0), (-3, 6), (0, -6), (6, 3), (-6, 0))):
            p[1], p[2] = p[1] + e[0], p[2] + e[1]
        code, text, shot = self.go(spec)
        self.assertEqual(code, 1)
        self.assertIn('ROUGH', text)
        self.assertLess(np.linalg.norm(np.subtract(shot['frames'][0]['p'], camera()[:3])), 400)

    def test_wrong_input(self):
        q = camera()
        self.assertEqual(self.go(self.points(q, n=4))[0], 2)
        self.assertEqual(self.go(dict(points=[]))[0], 2)
        self.assertEqual(self.go(dict(size=[9, 9], points=[['Light1', 1, 2]]))[0], 2)                # a name without a map

    def test_nonsense_is_refused(self):
        spec, rng = self.points(camera()), np.random.default_rng(2)
        for p in spec['points']:
            p[1:] = rng.uniform(0, 480, 2).tolist()
        code, text, _ = self.go(spec)
        self.assertEqual(code, 1, text)


if __name__ == '__main__':
    unittest.main()
