"""tools/blender/ut_studio.py and ut_mesh.py on a small mesh package built here (no game content)."""
import contextlib
import io
import os
import shutil
import struct
import subprocess
import sys
import unittest

from helpers import TOOLS, run, tempdir
from test_ut_export import Builder, ci

BLENDER = os.path.join(TOOLS, 'blender')
sys.path[:0] = [BLENDER, os.path.join(TOOLS, 'mapatlas')]
try:
    import cv2
    import numpy as np
except ImportError:                                      # numpy or OpenCV missing
    us = None
else:
    import ut_studio as us

TOOL = os.path.join(BLENDER, 'ut_studio.py')
RED, GREEN, BLUE, WHITE, KEY = (230, 30, 30), (30, 200, 30), (40, 60, 240), (240, 240, 240), (255, 0, 255)


def no_gl():
    """Why pictures cannot be drawn here ('' = they can)"""
    if us is None:
        return 'needs numpy and OpenCV'
    try:
        us.open_gl()
        return ''
    except SystemExit as e:
        return str(e)


def box(centre, half):
    """8 corners and 12 triangles, counter-clockwise from outside"""
    corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * half + centre
    sides = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return corners, np.array([t for a, b, c, d in sides for t in ((a, b, c), (a, c, d))])


def ball(centre=(0, 0, 0), radius=10.0, n=12):
    lat, lon = np.meshgrid(np.linspace(0, np.pi, n + 1), np.linspace(0, 2 * np.pi, 2 * n + 1), indexing='ij')
    v = np.stack([np.sin(lat) * np.cos(lon), np.sin(lat) * np.sin(lon), np.cos(lat)], -1).reshape(-1, 3)
    at = np.arange(len(v)).reshape(lat.shape)
    a, b, c, d = at[:-1, :-1].ravel(), at[1:, :-1].ravel(), at[1:, 1:].ravel(), at[:-1, 1:].ravel()
    t = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    size = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1)
    return v * radius + centre, t[size > 1e-9]


def plain(shape, colour=WHITE, **kw):
    v, t = shape
    skin = np.full((8, 8, 4), (*colour, 255), np.uint8)
    return us.Model(v[None], t, np.full((len(t), 3, 2), 0.5), skins={0: skin}, **{'round': 1, 'metal': 0, **kw})


def quad(skin, x=0.0, half=20.0, flags=0):
    """An upright picture that faces +x"""
    v = np.array([[x, -half, half], [x, half, half], [x, half, -half], [x, -half, -half]], float)
    uv = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
    t = np.array([[0, 2, 1], [0, 3, 2]])
    return us.Model(v[None], t, uv[t], flags=[flags] * 2, skins={0: skin}, round=1, metal=0)


def write_figure(folder, bare=False):
    """A figure: red box on its left (Unreal: -y), green on its right, blue on top; the second frame is 8 up.
    bare: without a skin, like the player models"""
    b = Builder()
    pal = np.zeros((256, 4), np.uint8)
    pal[1:4, :3], pal[:, 3] = (RED, GREEN, BLUE), 255
    skin = b.texture('Skin', np.array([[1, 2], [3, 3]]).repeat(8, 0).repeat(8, 1), b.palette(pal))
    verts, faces, wedges = [np.array([[10, 5, 0], [20, 5, 0], [10, 5, -4]])], [], []          # the weapon triangle
    for k, (centre, uv) in enumerate((((0, -30, 0), (64, 64)), ((0, 30, 0), (192, 64)), ((0, 0, 40), (64, 192)))):
        v, t = box(centre, 10)
        verts.append(v)
        faces += [struct.pack('<4H', *(t[i] + 8 * k), 0) for i in range(len(t))]
        wedges += [struct.pack('<HBB', 8 * k + i, *uv) for i in range(8)]
    v = np.concatenate(verts).astype(int)
    packed = [(x & 0x7FF) | (y & 0x7FF) << 11 | (z & 0x3FF) << 22
              for x, y, z in np.concatenate([v, v + (0, 0, 8)]).tolist()]
    none = ci(0)
    body = b.name('None') + bytes(41) + b.lazy(b''.join(struct.pack('<I', p) for p in packed))
    body = body.replace(ci(4 * len(packed)), ci(len(packed)), 1)               # it counts vertices, not bytes
    body += bytes(4) + none + ci(1) + b.name('Hop') + b.name('None') + struct.pack('<2i', 0, 2)
    body += ci(2) + b''.join(struct.pack('<f', at) + b.name(what) for at, what in ((0.25, 'RunStep'), (0.5, 'Shout')))
    body += struct.pack('<f', 10) + bytes(4) + none + bytes(41) + bytes(4) + none + ci(1)
    body += ci(0 if bare else skin) + none + none
    body += struct.pack('<2i2I6f3i2i', len(v), 2, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0) + none
    body += none + none + ci(len(faces)) + b''.join(faces) + none + ci(len(wedges)) + b''.join(wedges)
    body += ci(1) + struct.pack('<Ii', 0, 0) + none + struct.pack('<2i', len(v) - 3, 3)
    b.add('Class', 'Figure', b'not a mesh')              # in the game a weapon and its mesh share one name
    b.add('LodMesh', 'Figure', body)
    return b.write(os.path.join(folder, 'Figure.u'))


@unittest.skipIf(us is None, 'needs numpy and OpenCV')
class Shapes(unittest.TestCase):
    """Everything that works without OpenGL"""

    def test_unreal_rotator(self):
        turn, up = us.rotation((0, 16384, 0)), us.rotation((16384, 0, 0))
        np.testing.assert_allclose((1, 0, 0) @ turn, (0, 1, 0), atol=1e-9)
        np.testing.assert_allclose((1, 0, 0) @ up, (0, 0, 1), atol=1e-9)

    def test_curved_triangles_make_a_ball_rounder(self):
        v = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float)
        t = np.array([(a, b, c) if s else (b, a, c) for a, b, c, s in
                      ((0, 2, 4, 1), (1, 2, 4, 0), (0, 3, 4, 0), (1, 3, 4, 1), (0, 2, 5, 0), (1, 2, 5, 1),
                       (0, 3, 5, 1), (1, 3, 5, 0))])
        normals = us.corner_normals(v, t, np.arange(6))
        np.testing.assert_allclose(normals, v[t], atol=1e-9)
        uv = np.zeros((8, 3, 2))
        off = [np.abs(1 - np.linalg.norm(us.curved(v[t], normals, uv, 4, s)[0], axis=2)).max() for s in (0, 1)]
        self.assertGreater(off[0], 0.35)                 # flat sides cut deep into the ball
        self.assertLess(off[1], 0.2)

    def test_sharp_edges_stay(self):
        v, t = box((0, 0, 0), 1)
        soft, hard = us.corner_normals(v, t, np.arange(8)), us.corner_normals(v, t, np.arange(8), 38)
        self.assertLess(np.abs(soft).max(), 0.95)
        np.testing.assert_allclose(np.abs(hard).max(2), 1)

    def test_no_key_colour_beside_a_hole(self):
        skin = np.full((16, 16, 4), (*GREEN, 255), np.uint8)
        skin[4:12, 4:12] = (*KEY, 0)
        out = us.closed(skin)
        np.testing.assert_array_equal(out[:, :, :3], np.full((16, 16, 3), GREEN))
        np.testing.assert_array_equal(out[:, :, 3], skin[:, :, 3])

    def test_loaded_surfaces_face_outward(self):
        model = us.Model.load(write_figure(tempdir(self)), 'Figure')
        a, b, c = model.frames[0][model.tris].transpose(1, 0, 2)
        self.assertAlmostEqual(float((a * np.cross(b, c)).sum() / 6), 3 * 20 ** 3)            # inside out: negative

    def test_stride_is_the_speed_of_the_foot_on_the_ground(self):
        t = np.arange(12)
        foot = [((9 - 3.0 * i, 0) if i < 7 else (-12 + 4.2 * (i - 6), 5)) for i in t]          # 6 steps down, 6 up
        one = np.array([[(x, 5, z), (x + 4, 5, z), (x, 5, z + 90)] for x, z in foot], float)
        walk = np.concatenate([one, np.roll(one, 6, 0) * (1, -1, 1)], 1)                       # two legs in turn
        m = us.Model(walk, [(0, 1, 2), (3, 4, 5)], np.zeros((2, 3, 2)), sequences={'Walk': (0, 12, 15)})
        self.assertAlmostEqual(m.stride('Walk'), 3.0, 6)
        self.assertEqual(m.low('Walk'), 0)
        with self.assertRaisesRegex(SystemExit, 'marks no steps in Walk'):
            m.landings('Walk', 15, 1)

    def test_steps_where_the_game_marks_them(self):
        m = us.Model.load(write_figure(tempdir(self)), 'Figure')
        np.testing.assert_allclose(m.landings('Hop', 10, 0.5), (0.05, 0.25, 0.45))             # frame 0.5 of 2, 10 a second
        np.testing.assert_allclose(m.landings('Hop', 10, 0.3, frame=1), (0.15,))
        np.testing.assert_allclose(m.landings('Hop', 10, 0.3, marks=(1,)), (0.1,))                 # read off by yourself

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs FFmpeg')
    def test_clip_keeps_its_colours_in_a_player(self):
        out, want = os.path.join(tempdir(self), 'c.mp4'), (200, 60, 40)
        us.clip(out, [np.full((720, 1280, 3), want, np.uint8)] * 3, (1280, 720), 60)
        r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=color_space', '-of', 'csv=p=0', out],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), 'bt709')
        r = subprocess.run(['ffmpeg', '-v', 'error', '-i', out, '-vf', 'scale=in_color_matrix=bt709,format=rgb24',
                            '-frames:v', '1', '-f', 'rawvideo', '-'], capture_output=True)
        np.testing.assert_allclose(list(r.stdout[:3]), want, atol=3)
        with self.assertRaises(SystemExit):
            us.clip(out, [], (1280, 719), 60)

    def test_model_without_a_skin_stays_grey(self):
        path = write_figure(tempdir(self), bare=True)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            plain_, dressed = us.Model.load(path, 'Figure'), us.Model.load(path, 'Figure', {0: f'{path}:Skin'})
        self.assertIn('slot 0 has no skin', said.getvalue())
        self.assertEqual((plain_.skins[0].std(axis=(0, 1)).max(), dressed.skins[0].shape), (0, (16, 16, 4)))
        with self.assertRaises(SystemExit):
            us.Model.load(path, 'Figure', {0: f'{path}:Ghost'})                               # a wrong name is an error

    def test_command_line_lists_a_mesh(self):
        path = write_figure(tempdir(self))
        self.assertEqual(run([TOOL, path, '--list']).stdout.split(), ['Figure'])
        out = run([TOOL, path, 'Figure', '--list']).stdout
        self.assertIn('slot 0: Skin', out)
        self.assertIn('Hop: 2 frames at 10 a second; RunStep at 0.5, Shout at 1\n', out)
        r = run([TOOL, path, 'Ghost', os.path.join(os.path.dirname(path), 'x.png')])
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn('Traceback', r.stderr)


@unittest.skipIf(no_gl(), no_gl())
class Pictures(unittest.TestCase):
    SIZE = 160, 120

    def setUp(self):
        self.stage = us.Stage(*self.SIZE, samples=16, shadow=512)
        self.stage.bloom = 0

    def pixel(self, camera, point):
        w, h = self.SIZE
        x, y, _, d = camera.matrix(w / h, (0, 0), (0, 0))[0] @ (*point, 1)
        return round((0.5 - y / d / 2) * h), round((x / d / 2 + 0.5) * w)

    def soft(self, camera):
        """How many pixels are partly covered"""
        a = self.stage.picture(camera, alpha=True)[:, :, 3].astype(int)
        return int(((a > 12) & (a < 243)).sum())

    def test_left_right_and_up_as_in_the_game(self):
        path = write_figure(tempdir(self))
        actor = self.stage.add(us.Model.load(path, 'Figure', round=1, metal=0))
        self.stage.floor = None
        camera = us.orbit(actor, turn=0, tilt=0, aspect=4 / 3)
        rgb = self.stage.picture(camera).astype(int)
        for place, colour in (((10, 30, 0), 0), ((10, -30, 0), 1), ((10, 0, 40), 2)):  # its left, right and top
            row, column = self.pixel(camera, place)
            self.assertEqual(int(rgb[row, column].argmax()), colour, (place, rgb[row, column]))
            self.assertGreater(rgb[row, column, colour], 90)
        self.assertGreater(self.pixel(camera, (10, 30, 0))[1], 80)             # it looks at us: its left, our right
        self.assertLess(self.pixel(camera, (10, 0, 40))[0], 60)

    def test_camera_straight_above_and_below(self):
        """The up of the picture is lost there: it must be the one that a camera close by has"""
        actor = self.stage.add(us.Model.load(write_figure(tempdir(self)), 'Figure', round=1, metal=0))
        almost, exact = (us.Camera((x, 0, 300), (0, 0, 0)) for x in (0.01, 0))
        for place in ((10, 30, 0), (10, -30, 0), (-10, 0, 0)):
            self.assertEqual(self.pixel(exact, place), self.pixel(almost, place))
        self.assertGreater(self.pixel(exact, (10, 30, 0))[1], 80)              # its left is still our right
        self.assertGreater(self.pixel(exact, (10, 0, 0))[0], 60)               # it looks down the picture
        self.assertGreater(self.pixel(us.Camera((0, 0, -300), (0, 0, 0)), (10, 30, 0))[1], 80)
        self.stage.floor = None
        for tilt in (90, -90):
            alpha = self.stage.picture(us.orbit(actor, 0, tilt, aspect=4 / 3), alpha=True)[:, :, 3]
            self.assertGreater(int(alpha[60, 80]), 200, tilt)

    def test_camera_leans_to_its_right(self):
        for roll, place in ((0, (0, 0, 20)), (90, (0, 20, 0)), (-90, (0, -20, 0)), (180, (0, 0, -20))):
            row, column = self.pixel(us.Camera((200, 0, 0), (0, 0, 0), roll=roll), place)
            self.assertEqual(column, 80, roll)
            self.assertLess(row, 50, roll)               # the place that is now at the top

    def test_camera_that_looks_at_its_own_place(self):
        with self.assertRaisesRegex(SystemExit, 'another place than its own'):
            us.Camera((5, 5, 5), (5, 5, 5))

    def test_stage_without_a_figure(self):
        camera = us.Camera((200, 0, 60), (0, 0, 0), fov=80)
        self.stage.sun_colour = (9, 9, 9)
        floor, wall = self.light(camera, (0, 0, 0), (0, 0, 60))
        self.assertGreater(floor, 2 * wall)
        self.stage.add(plain(ball())).hidden = True
        np.testing.assert_allclose(self.light(camera, (0, 0, 0)), [floor], rtol=1e-6)

    def test_floor_lies_under_a_figure_anywhere(self):
        seen = []
        for x, y in ((0, 0), (3000, -500)):
            self.stage.actors = []
            self.stage.add(plain(ball((0, 0, 20), 20)), us.move(x, y))
            seen += self.light(us.Camera((x + 300, y, 200), (x, y, 0)), (x, y + 40, 0))
        self.assertAlmostEqual(seen[1] / seen[0], 1, delta=0.02)

    def test_floor_does_not_pulse_with_the_pose(self):
        small, large = (box((0, 0, s), (s, s, s))[0] for s in (10, 15))
        model = plain(box((0, 0, 0), (1, 1, 1)))
        model = us.Model(np.stack([small, small, large]), model.tris, model.uv, skins=model.skins, round=1)
        actor, seen = self.stage.add(model), []
        for frame in (0, 2):
            actor.show(model.frames[frame])
            seen += self.light(us.Camera((400, 0, 300), (0, 0, 0), fov=60), (0, 80, 0))
        self.assertAlmostEqual(seen[1] / seen[0], 1, delta=0.02)
        self.stage.pool = 0, 80, 50                      # another place and size, by hand
        middle, outside = self.light(us.Camera((400, 0, 300), (0, 0, 0), fov=60), (0, 80, 0), (0, 25, 0))
        self.assertGreater(middle, 1.5 * seen[0])        # it lay at the edge before
        self.assertLess(outside, 0.5 * middle)

    def test_glow_is_as_wide_in_a_small_picture_as_in_a_large_one(self):
        halo = []
        for k in (1, 4):
            stage = us.Stage(160 * k, 120 * k, samples=4, shadow=256)
            stage.bloom, stage.floor, stage.back = 0.9, None, (0, 0, 0)
            stage.add(quad(np.full((8, 8, 4), 255, np.uint8), half=6, flags=us.UNLIT))
            rgb = stage.picture(us.Camera((200, 0, 0), (0, 0, 0), fov=40)).astype(float)
            halo.append(cv2.resize(rgb, (160, 120), interpolation=cv2.INTER_AREA)[60, 92:120:9].mean(1))
        np.testing.assert_allclose(halo[0], halo[1], atol=8)

    def test_pose_between_two_frames_and_weapon_in_the_hand(self):
        actor = self.stage.add(us.Model.load(write_figure(tempdir(self)), 'Figure'))
        low = actor.bounds()[0][2]
        self.assertAlmostEqual(actor.pose('Hop', 0.5).bounds()[0][2] - low, 4, places=4)
        np.testing.assert_allclose(actor.grip()[:3, 2], (0, 0, 1), atol=1e-9)                 # its upper side is up
        weapon = actor.hold(plain(box((10, 0, 0), (10, 1, 1))))                               # barrel along +x
        actor.place = us.move(x=100, turn=90)
        lo, hi = weapon.bounds()
        np.testing.assert_allclose((lo + hi) / 2, (100 + 5, 10 + 10, 4 - 2), atol=1e-4)       # mirrored y, then turned
        self.assertGreater(hi[1] - lo[1], 5 * (hi[0] - lo[0]))

    def light(self, camera, *points):
        """Linear light at points of the scene"""
        self.stage.picture(camera)
        total = np.frombuffer(self.stage.sum.read(), 'f4').reshape(self.SIZE[1], self.SIZE[0], 4)[::-1, :, :3].sum(2)
        return [float(total[self.pixel(camera, p)]) for p in points]

    def test_shadow_lies_behind_the_object(self):
        self.stage.add(plain(ball((0, 0, 50), 15)))
        self.stage.sun, self.stage.floor = (0, 1, 1), 0.0
        dark, bright = self.light(us.Camera((500, 0, 400), (0, 0, 20), fov=30), (0, -50, 0), (0, 50, 0))
        self.assertLess(dark, 0.6 * bright)

    def test_no_dark_line_at_the_rim(self):
        """Smooth normals at the far edge of a side look away from us: that is not the back of the surface"""
        cube = self.stage.add(plain(box((0, 0, 0), (20, 20, 20))), us.move(turn=70))
        self.stage.sun, self.stage.floor = (0, 1, 0.3), None
        middle, rim = (tuple((cube.where() @ (20, y, 0, 1))[:3]) for y in (-5, 17))
        middle, rim = self.light(us.Camera((400, 0, 0), (0, 15, 0), fov=10), middle, rim)
        self.assertGreater(rim, 0.6 * middle)

    def test_a_leaf_looks_the_same_from_behind(self):
        self.stage.add(quad(np.full((8, 8, 4), 200, np.uint8)))
        self.stage.floor, seen = None, []
        for side in (1, -1):
            self.stage.sun = (side, 1, 0.2)
            seen += self.light(us.Camera((140 * side, -140, 0), (0, 0, 0), fov=20), (0, 0, 0))
        self.assertAlmostEqual(seen[1] / seen[0], 1, delta=0.05)

    def test_less_sky_light_beside_an_object(self):
        self.stage.add(plain(box((0, 0, 12), (30, 30, 10))))
        self.stage.sun_colour, self.stage.floor, self.stage.samples = (0, 0, 0), 0.0, 64
        self.stage.floor_colour = (0.6, 0.6, 0.6)
        near, far = self.light(us.Camera((400, 0, 150), (0, 0, 10), fov=30), (34, 0, 0), (70, 0, 0))
        self.assertAlmostEqual(near / far, 0.7, delta=0.08)                    # the box hides 39 % of the sky, then 9 %

    def test_holes_show_what_is_behind(self):
        skin = np.full((16, 16, 4), (*GREEN, 255), np.uint8)
        skin[4:12, 4:12] = (*KEY, 0)
        self.stage.floor = None
        camera = us.Camera((200, 0, 0), (0, 0, 0), fov=20)
        empty = self.stage.add(quad(skin, flags=us.MASKED))
        behind = self.stage.add(plain(ball((-40, 0, 0), 30), RED))
        rgb = self.stage.picture(camera).astype(int)
        self.assertEqual(int(rgb[60, 80].argmax()), 0)                                        # the red ball in the hole
        self.assertEqual(int(rgb[self.pixel(camera, (0, 15, 15))].argmax()), 1)
        behind.hidden = True
        rgb = self.stage.picture(camera).astype(int)
        self.assertLess((np.minimum(rgb[:, :, 0], rgb[:, :, 2]) - rgb[:, :, 1]).max(), 10)    # no rim in the key colour
        empty.hidden = True
        self.stage.add(quad(skin))                                                            # not masked: painted
        self.assertGreater(self.stage.picture(camera)[60, 80, 0], 120)

    def test_cut_out(self):
        self.stage.add(plain(ball()))
        camera = us.Camera((100, 0, 0), (0, 0, 0), fov=20)
        out = self.stage.picture(camera, alpha=True)
        self.assertEqual(out.shape, (120, 160, 4))
        self.assertEqual((int(out[0, 0, 3]), int(out[60, 80, 3])), (0, 255))
        lit = out[:, :, 3] > 100
        self.assertLess(out[:, :, :3][lit].max(1).astype(int).std(), 80)       # no dark rim from the empty part
        self.assertGreater(self.soft(camera), 60)                                             # smooth edge

    def test_glowing_surface_adds_light(self):
        self.stage.floor = None
        camera = us.Camera((200, 0, 0), (0, 0, 0), fov=20)
        ball_ = self.stage.add(plain(ball(), BLUE))
        before = self.stage.picture(camera).astype(int)
        self.stage.add(quad(np.full((8, 8, 4), (120, 60, 10, 255), np.uint8), x=30, flags=us.TRANSLUCENT))
        after = self.stage.picture(camera).astype(int)
        self.assertGreater(after[60, 80, 0], before[60, 80, 0] + 30)
        self.assertGreater(after[60, 80, 2], before[60, 80, 2] - 12)                          # the ball still shows
        ball_.hidden = True
        self.assertLess(self.stage.picture(camera, alpha=True)[60, 80, 3], 160)

    def test_motion_blur(self):
        actor = self.stage.add(plain(ball()))
        camera = us.Camera((200, 0, 0), (0, 0, 0), fov=20)
        still = self.soft(camera)

        def scene(t):
            actor.place = us.move(y=20 * t)
            return camera
        self.assertGreater(self.soft(scene), 4 * still)

    def test_lens_is_sharp_at_its_focus(self):
        near, far = self.stage.add(plain(ball())), self.stage.add(plain(ball((-200, 0, 0), 20)))
        sharp, wide = (us.Camera((200, 0, 0), (0, 0, 0), fov=20, blur=b) for b in (0, 4))
        far.hidden = True
        self.assertLess(self.soft(wide), 1.5 * self.soft(sharp))
        near.hidden, far.hidden = True, False
        self.assertGreater(self.soft(wide), 3 * self.soft(sharp))

    def test_blur_is_smooth_with_few_exposures(self):
        dots = np.full((64, 64, 4), 255, np.uint8)
        dots[:, :, :3] = np.where(np.random.default_rng(1).random((64, 64, 1)) < 0.1, 255, 20)
        self.stage.add(quad(dots))
        self.stage.floor, spread = None, []
        for focus in (200, 100):                         # sharp, then a blur disc of 22 pixels out of 16 exposures
            rgb = self.stage.picture(us.Camera((200, 0, 0), (0, 0, 0), fov=20, blur=5, focus=focus))
            spread.append(float(rgb[35:85, 55:105].std()))
        self.assertGreater(spread[0], 40)
        self.assertLess(spread[1], 12)                                                        # 256 exposures: 9.5

    def test_same_frame_twice_is_identical(self):
        """Nothing may shimmer from frame to frame, also when another stage draws in between"""
        self.stage.add(plain(ball(), round=2))
        self.stage.lamps = [((0, 12, 0), (3, 2, 1), 60)]
        camera = us.Camera((100, 30, 20), (0, 0, 0), fov=20)
        first = self.stage.picture(camera)
        other = us.Stage(64, 64, samples=2, shadow=256)
        other.add(plain(ball(), RED))
        other.picture(camera)
        np.testing.assert_array_equal(first, self.stage.picture(camera))
        self.assertTrue(np.isfinite(np.frombuffer(self.stage.sum.read(), 'f4')).all())

    def test_command_line(self):
        folder = tempdir(self)
        path, png = write_figure(folder), os.path.join(folder, 'out.png')
        small = ['--size', '96x64', '--samples', '4']
        r = run([TOOL, path, 'Figure', png, '--pose', 'Hop:1', '--skin', f'0={path}:Skin', *small])
        self.assertEqual(r.returncode, 0, r.stderr)
        img = cv2.imread(png)
        self.assertEqual(img.shape, (64, 96, 3))
        self.assertGreater(int(np.ptp(img)), 100)
        if shutil.which('ffmpeg'):
            film = os.path.join(folder, 'out.mp4')
            r = run([TOOL, path, 'Figure', film, '--pose', 'Hop', '--spin', '--seconds', '0.5', '--fps', '10', *small])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(int(cv2.VideoCapture(film).get(cv2.CAP_PROP_FRAME_COUNT)), 5)


if __name__ == '__main__':
    unittest.main()
