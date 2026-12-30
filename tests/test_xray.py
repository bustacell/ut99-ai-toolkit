# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""tools/xray: reader, light and camera, on small made-up data (no game, no Blender)."""
import contextlib
import io
import os
import struct
import sys
import tempfile
import unittest

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('needs numpy')

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
sys.path[:0] = [TOOLS, os.path.join(TOOLS, 'xray')]
import xray                                                                                          # noqa: E402
import xray_camera as C                                                                              # noqa: E402
import xray_level as X                                                                               # noqa: E402
import xray_marks as M                                                                               # noqa: E402

NAMES = ['None', 'Core', 'Class', 'Engine', 'Package', 'Light', 'Light0', 'Level', 'LevelInfo', 'LightBrightness', 'Location', 'Vector', 'bCorona', 'Region']


def idx(v):
    a, neg = abs(v), 0x80 if v < 0 else 0
    if a < 0x40:
        return bytes([neg | a])
    out, a = [neg | 0x40 | a & 0x3F], a >> 6
    while a:
        out.append(a & 0x7F | (0x80 if a > 0x7F else 0))
        a >>= 7
    return bytes(out)


def name(n):
    return idx(NAMES.index(n))


def package(version, body, flags=0):
    """one export Light0 of class Engine.Light"""
    names = b''.join((s.encode() + b'\0' if version < 64 else idx(len(s) + 1) + s.encode() + b'\0') + struct.pack('<I', 0) for s in NAMES)
    imports = name('Core') + name('Package') + struct.pack('<i', 0) + name('Engine') + name('Core') + name('Class') + struct.pack('<i', -1) + name('Light')
    at = 36 + len(names) + len(imports)
    export = idx(-2) + idx(0) + struct.pack('<i', 0) + name('Light0') + struct.pack('<I', flags) + idx(len(body)) + idx(at)
    head = struct.pack('<IHHI6I', 0x9E2A83C1, version, 0, 0, len(NAMES), 36, 1, at + len(body), 2, 36 + len(names))
    return head + names + imports + body + export


PROPS = (name('Level') + b'\x05' + idx(-2) + name('LightBrightness') + b'\x01' + b'\xC8' + name('bCorona') + b'\x83' +
         name('Location') + b'\x3A' + name('Vector') + struct.pack('<3f', 1, 2, 3) + name('None'))


class Packages(unittest.TestCase):
    def read(self, *a):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.unr')
            with open(p, 'wb') as f:
                f.write(package(*a))
            return X.Package(p)

    def test_compact_index(self):
        for v in (0, 1, -1, 63, 64, -64, 8191, 8192, 1234567, -7654321):
            r = X.Reader(idx(v))
            self.assertEqual((r.idx(), r.p), (v, len(r.d)))

    def test_old_and_new_names_and_properties(self):
        for version in (60, 69):
            p = self.read(version, PROPS)
            self.assertEqual((p.names, p.class_of(p.exports[0]), p.where(-2)), (NAMES, 'Light', ('Engine', 'Light')))
            _, q = p.open(p.exports[0])
            self.assertEqual((q['LightBrightness'], q['Location'], q['bCorona'], q['@Level']), (200, [1, 2, 3], True, -2))

    def test_state_frame_is_skipped(self):
        frame = idx(5) + idx(5) + bytes(12) + idx(-1)
        p = self.read(69, frame + PROPS, X.STATE)
        self.assertEqual(p.open(p.exports[0])[1]['LightBrightness'], 200)

    def test_other_files_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.unr')
            with open(p, 'wb') as f:
                f.write(b'no package' * 9)
            self.assertRaises(ValueError, X.Package, p)


class Light(unittest.TestCase):
    def test_colour(self):
        self.assertEqual(X.colour(0, 255, 0).tolist(), [0, 0, 0])
        r, g, b = X.colour(0, 0, 200)
        self.assertGreater(r, .5)
        self.assertEqual((g, b), (0, 0))
        self.assertAlmostEqual(*X.colour(99, 255, 200)[:2])                        # 255 = white

    def test_falls_with_distance_and_angle(self):
        L, up = dict(Location=[0, 0, 100], LightRadius=39), np.array([0, 0, 1.])
        near, side, far = X.light_at(np.array([[0, 0, 0], [200, 0, 0], [2000, 0, 0.]]), up, L)
        self.assertTrue(near > side > far == 0)
        self.assertEqual(X.light_at(np.zeros((1, 3)), -up, L)[0], 0)                # from behind

    def test_spot_shines_along_its_axis(self):
        L = dict(Location=[0, 0, 100], LightRadius=39, LightEffect=12, LightCone=32, Rotation=[-16384, 0, 0])
        below, beside = X.light_at(np.array([[0, 0, 0], [150, 0, 0.]]), np.array([0, 0, 1.]), L)
        self.assertGreater(below, .5)
        self.assertEqual(beside, 0)

    def test_turn(self):
        np.testing.assert_allclose(X.turn([0, 16384, 0])[0], [0, 1, 0], atol=1e-9)
        np.testing.assert_allclose(X.turn([16384, 0, 0])[0], [0, 0, 1], atol=1e-9)


class Camera(unittest.TestCase):
    def on_screen(self, M, p):
        q = M @ np.append(p, 1.)
        return q[:2] / q[3], q[3]

    def test_view(self):
        M, _ = C.view((0, 0, 0), (100, 0, 0), 90, 2.)                               # X forward, Y right, Z up
        for p, want in (((100, 0, 0), (0, 0)), ((100, 100, 0), (1, 0)), ((100, 0, 50), (0, 1))):
            xy, depth = self.on_screen(M, p)
            np.testing.assert_allclose(xy, want, atol=1e-9)
            self.assertGreater(depth, 0)
        self.assertTrue(np.isfinite(C.view((0, 0, 9), (0, 0, 0), 90, 2.)[0]).all())  # straight down
        self.assertRaises(ValueError, C.view, (1, 2, 3), (1, 2, 3), 90, 2.)

    def test_roll_is_clockwise(self):
        M, _ = C.view((0, 0, 0), (100, 0, 0), 90, 1., roll=90)
        xy, _ = self.on_screen(M, (100, 0, 50))                                     # what was up is now on the left
        np.testing.assert_allclose(xy, (-.5, 0), atol=1e-9)

    def test_turn_keeps_everything_in_the_picture(self):
        box = np.array([(x, y, z) for x in (0, 5000) for y in (-300, 300) for z in (0, 900)], float)
        for height in (-30, 25, 80):
            for f in C.around(box, 1, 30, height=height, distance=1.02, aspect=16 / 9):
                M, _ = C.view(f['p'], f['at'], f['fov'], 16 / 9)
                for p in box:
                    xy, depth = self.on_screen(M, p)
                    self.assertTrue(depth > 0 and abs(xy).max() <= 1.001, (height, xy))

    def test_playable_leaves_far_rooms_out(self):
        def room(x):
            return [[(x + i * 500, 0, 0), (x + i * 500 + 400, 0, 0), (x + i * 500, 400, 0)] for i in range(8)]
        pos = np.array(room(0) + room(30000), float)
        solid = np.ones(16, bool)
        self.assertEqual(C.playable(pos, solid, [(100, 100, 50)]).tolist(), [True] * 8 + [False] * 8)
        self.assertTrue(C.playable(pos, solid, []).all())


class CommandLine(unittest.TestCase):
    def test_values_that_start_with_a_minus(self):
        a = xray.arguments(['CTF-Face', 'a.png', '--from', '-1,2,-3', '--look', '-4,0,0', '--size', '640x360'])
        self.assertEqual((a.eye, a.look, a.size, a.still), ([-1, 2, -3], [-4, 0, 0], (640, 360), True))

    def test_mistakes(self):
        for bad in (['M', 'a.gif'], ['M', 'a.png', '--from', '1,2,3'], ['M', 'a.mp4', '--from', '1,2,3', '--look', '0,0,0'], ['M', 'a.png', '--size', '641x360'],
                    ['M', 'a.png', '--at', '2'], ['M', 'a.mp4', '--samples', '0']):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                xray.arguments(bad)


class Marks(unittest.TestCase):
    """the geometry of the blueprint marks"""
    def test_outline_drops_the_seam_of_a_flat_square_and_keeps_a_corner(self):
        a, b, c, d, e, f = (0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0), (100, 0, 100), (100, 100, 100)
        square = [(a, b, c), (a, c, d)]
        self.assertEqual(len(M.outline(square)), 4)                            # four sides, no diagonal
        both = M.outline(square + [(b, e, f), (b, f, c)])
        self.assertEqual(len(both), 7)                                         # the shared side of floor and wall counts once
        self.assertTrue(any({tuple(x), tuple(y)} == {b, c} for x, y in both.astype(int).tolist()))
        self.assertEqual(len(M.outline(square, smallest=101)), 0)
        self.assertEqual(M.outline([(a, b, b)]).shape, (0, 2, 3))              # a triangle without a surface

    def test_part_cuts_by_length(self):
        p = [(0, 0, 0), (10, 0, 0), (10, 0, 0), (10, 30, 0)]                   # with a doubled point
        self.assertEqual(M.part(p, .125, .5).tolist(), [[5, 0, 0], [10, 0, 0], [10, 10, 0]])
        self.assertEqual(M.part(p).tolist(), [[0, 0, 0], [10, 0, 0], [10, 30, 0]])
        self.assertEqual(len(M.part(p, .4, .4)), 0)

    def test_band_has_its_width_and_does_not_twist(self):
        p = np.array([(0, 0, 0), (100, 0, 0), (200, 10, 0), (110, 20, 0), (0, 20, 0)], float)      # nearly a U-turn
        a, b = M.band(p, 12, (50, 0, 5000))
        self.assertTrue(np.allclose(np.linalg.norm(b - a, axis=1), 12))
        self.assertTrue((((b - a)[1:] * (b - a)[:-1]).sum(1) >= 0).all())

    def test_wave_grows_from_the_centre(self):
        e = np.array([[(0, 0, 0), (10, 0, 0)], [(9000, 0, 0), (9010, 0, 0)]], float)
        g = M.wave(e, (0, 0, 0), 1.)
        self.assertEqual((g[0], g[1]), (1, 0))
        self.assertTrue((M.wave(e, (0, 0, 0), 0) == 0).all() and (M.wave(e, (0, 0, 0), 9) == 1).all())


if __name__ == '__main__':
    unittest.main()
