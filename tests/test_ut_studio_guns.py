"""tools/blender/ut_studio_guns.py on a box (no game content), and what UT Studio does when the driver gives up."""
import os
import unittest
from unittest import mock

from helpers import tempdir
from test_ut_studio import box, no_gl, np, plain, us

try:
    from shapely import constrained_delaunay_triangles  # noqa: F401
    import ut_studio_film as film
    import ut_studio_fx as fx
    import ut_studio_guns as guns
    WHY = ''
except ImportError as e:
    WHY = str(e)

HOLE = [(3.0, -2.0, 4.0, 3.0)]


def weapon():
    """A white box 40 long; in its second frame it is 8 higher"""
    m = plain(box((0, 0, 0), (20, 10, 10)))
    return us.Model(np.concatenate([m.frames, m.frames + (0, 0, 8)]), m.tris, m.uv, skins=m.skins, round=1, metal=0,
                    sequences={'Shot': (0, 2, 10)}, name='Box', notes={'Shot': [(0, 'x')]}, hand=(0, 1, 2))


@unittest.skipIf(WHY or us is None, WHY or 'needs numpy and OpenCV')
class Barrels(unittest.TestCase):
    def setUp(self):
        self.old = weapon()
        self.new = guns.opened(self.old, HOLE)

    def front(self, model, frame=0):
        """Area of the faces in the plane of the plate"""
        c = model.frames[frame][model.tris]
        c = c[np.abs(c[:, :, 0] - 20).max(1) < 1e-6]
        return np.linalg.norm(np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1).sum() / 2

    def test_the_hole_is_missing_in_the_plate(self):
        hole = np.pi * 4 * 3 * np.sinc(2 / guns.AROUND)  # a polygon, not a circle
        for frame in (0, 1):
            self.assertAlmostEqual(self.front(self.old, frame) - self.front(self.new, frame), hole, 3)

    def test_everything_looks_forward_and_follows_the_animation(self):
        c = self.new.frames[0][self.new.tris]
        n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
        plate = np.abs(c[:, :, 0] - 20).max(1) < 1e-6
        self.assertTrue((n[plate][:, 0] > 0).all())
        np.testing.assert_allclose(self.new.frames[1] - self.new.frames[0], np.tile((0, 0, 8), (self.new.frames.shape[1], 1)),
                                   atol=1e-9)

    def test_the_rest_of_the_model_stays(self):
        self.assertEqual((self.new.sequences, self.new.notes, self.new.hand, self.new.name, self.new.metal),
                         (self.old.sequences, self.old.notes, self.old.hand, self.old.name, self.old.metal))
        self.assertIs(self.new.skins[0], self.old.skins[0])

    def test_the_same_weapon_in_another_size(self):
        small = us.Model(self.old.frames / 2, self.old.tris, self.old.uv)
        np.testing.assert_allclose(guns.fitted(small, self.old, HOLE), [np.array(HOLE[0]) / 2])

    def test_other_packages_and_weapons_stay_closed(self):
        with mock.patch.object(guns.Model, 'load', return_value=self.old) as load:
            self.assertIs(guns.gun('Mod.u', 'FlakHand'), self.old)
            self.assertIs(guns.gun('Botpack.u', 'ImpactHandm'), self.old)
            self.assertEqual(load.call_args.kwargs, {'round': 1, 'crease': 38})
            self.assertGreater(len(guns.gun('Botpack.u', 'flakhand').tris), len(self.old.tris))

    def test_closed_without_shapely(self):
        with mock.patch.object(guns.Model, 'load', return_value=self.old), mock.patch.object(guns, 'can_cut', return_value=False):
            self.assertIs(guns.gun('Botpack.u', 'FlakHand'), self.old)

    @unittest.skipIf(no_gl(), no_gl())
    def test_the_hole_is_dark_from_every_side(self):
        for turn in (-35, 0, 35):
            seen = []
            for model in (self.old, self.new):
                stage = us.Stage(160, 120, 16, 512)
                stage.floor = None
                actor = stage.add(model, us.move(turn=turn))
                middle = actor.place[:3, :3] @ (20, HOLE[0][0], HOLE[0][1])
                seen.append(stage.picture(us.Camera(middle + (100, 0, 0), middle, 14))[57:63, 77:83].mean())
            self.assertGreater(seen[0], 100)
            self.assertLess(seen[1], 40, turn)


FILM = '''
from ut_studio import Camera
def shot(stage):
    stage.floor = None
    stage.back = (1, 1, 1)
    def scene(t):
        return Camera((100, 0, 0), (0, 0, 0))
    return scene
FPS, SAMPLES, SHOTS = 10, 1, [('one', 0.4, shot)]
'''


@unittest.skipIf(WHY or no_gl(), WHY or no_gl())
class Driver(unittest.TestCase):
    CAMERA = us and us.Camera((100, 0, 0), (0, 0, 0))

    def test_a_driver_that_gave_up_stops_the_picture(self):
        stage = us.Stage(64, 36, 1, 256)
        self.assertTrue(stage.alive())
        stage.picture(self.CAMERA)
        with mock.patch.object(us.Stage, 'alive', return_value=False), self.assertRaisesRegex(SystemExit, 'driver'):
            stage.picture(self.CAMERA)

    def test_large_pictures_draw_every_effect_as_its_own_job(self):
        stage, looks = us.Stage(64, 36, 2, 256), []
        stage.effects = [fx.smoke((0, 0, z), 20) for z in (0, 10, 20)]
        for limit, jobs in ((10 ** 9, 0), (1, 6)):
            with mock.patch.object(fx, 'LARGE', limit), mock.patch.object(type(stage.gl), 'finish', autospec=True) as finish:
                looks.append(stage.picture(self.CAMERA).copy())
            self.assertEqual(finish.call_count, jobs)
        np.testing.assert_array_equal(*looks)

    def test_work_stops_at_a_black_picture(self):
        path = os.path.join(tempdir(self), 'black.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(FILM)
        one = film.Film(path, (64, 36))
        self.assertEqual(len(list(film.pictures(one, ('one', 0, 4)))), 4)
        with mock.patch.object(us.Stage, 'picture', return_value=np.zeros((36, 64, 3), np.uint8)):
            with self.assertRaisesRegex(SystemExit, 'picture 0 of one .* is black'):
                list(film.pictures(one, ('one', 0, 4)))
            one.black = True
            self.assertEqual(len(list(film.pictures(one, ('one', 0, 4)))), 4)
            one.black, one.built[1].fade = False, (0, 0.4)                                    # faded out: may be black
            self.assertRaises(SystemExit, list, film.pictures(one, ('one', 0, 4)))
            self.assertEqual(len(list(film.pictures(one, ('one', 3, 4)))), 1)


if __name__ == '__main__':
    unittest.main()
