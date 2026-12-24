"""The sets of UT Studio: lamps with shadows, reflections, effects, a map, a film in pieces (no game content)."""
import contextlib
import gc
import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
import weakref
from unittest import mock

from helpers import TOOLS, run, tempdir
from test_ut_export import Builder
from test_ut_studio import BLENDER, BLUE, GREEN, RED, ball, box, no_gl, plain, us

if us is not None:
    import cv2
    import numpy as np
    import ut_studio_film as film
    import ut_studio_fx as fx
    import ut_studio_map as sets

BLACK = (0.0, 0.0, 0.0)
FILM = os.path.join(BLENDER, 'ut_studio_film.py')


def number(scene):
    """Mean brightness of a picture region, linear"""
    return float(np.asarray(scene, float).mean())


@unittest.skipIf(no_gl(), no_gl())
class Case(unittest.TestCase):
    SIZE = 160, 120

    def setUp(self):
        self.stage = us.Stage(*self.SIZE, samples=16, shadow=1024)
        self.stage.bloom = 0

    def dark(self):
        """No sun, no sky: only lamps and effects"""
        s = self.stage
        s.sun_colour = s.top = s.horizon = s.ground = s.back = BLACK

    def linear(self, camera):
        """What the exposures add up to, before the film curve [height, width, 3]"""
        self.stage.picture(camera)
        raw = np.frombuffer(self.stage.sum.read(), 'f4').reshape(self.SIZE[1], self.SIZE[0], 4)
        self.assertTrue(np.isfinite(raw).all())
        return raw[::-1, :, :3] / self.stage.samples

    def at(self, camera, *points):
        """Light at points of the scene"""
        got, (w, h), out = self.linear(camera), self.SIZE, []
        for p in points:
            x, y, _, d = camera.matrix(w / h, (0, 0), (0, 0))[0] @ (*p, 1)
            out.append(got[round((0.5 - y / d / 2) * h), round((x / d / 2 + 0.5) * w)])
        return out


class Lamps(Case):
    ABOVE = us and us.Camera((300, 0, 300), (0, 0, 0), fov=40)

    def setUp(self):
        super().setUp()
        self.dark()
        self.stage.floor, self.stage.floor_colour, self.stage.pool = 0.0, (0.6, 0.6, 0.6), (0, 0, 1e4)

    def test_a_ball_shades_the_floor_on_every_side_of_a_lamp(self):
        ball_ = self.stage.add(plain(ball(radius=8)))
        self.stage.lamps = [us.Lamp((0, 0, 60), (9, 9, 9), 400)]
        for x, y in ((40, 0), (-40, 0), (0, 40), (0, -40), (30, 30)):
            ball_.place = us.move(x / 2, y / 2, 30)
            behind, free = self.at(self.ABOVE, (x, y, 0), (-x, -y, 0))
            self.assertLess(behind.sum(), 0.15 * free.sum(), (x, y))

    def test_a_plain_tuple_casts_no_shadow(self):
        self.stage.add(plain(ball((20, 0, 30), 8)))
        self.stage.lamps = [((0, 0, 60), (9, 9, 9), 400)]
        behind, free = self.at(self.ABOVE, (40, 0, 0), (-40, 0, 0))
        self.assertGreater(behind.sum(), 0.6 * free.sum())

    def test_a_larger_lamp_has_a_softer_shadow(self):
        self.stage.add(plain(box((0, 0, 40), (15, 15, 1))))
        self.stage.samples, steepest = 48, []
        for size in (0.5, 14):
            self.stage.lamps = [us.Lamp((0, 0, 90), (9, 9, 9), 400, size)]
            row = self.linear(us.Camera((400, 0, 160), (0, 0, 0), fov=20))[60].sum(1)
            steepest.append(np.abs(np.diff(row)).max() / row.max())
        self.assertLess(steepest[1], 0.6 * steepest[0])

    def test_no_light_beyond_the_reach_and_half_of_it_at_half(self):
        self.stage.add(plain(box((0, 0, -200), (1, 1, 1))))
        self.stage.lamps = [us.Lamp((0, 0, 20), (9, 9, 9), 100)]
        self.assertEqual(self.at(self.ABOVE, (0, 110, 0))[0].sum(), 0)
        light = []
        for half in (1e6, 100):
            self.stage.lamps = [us.Lamp((0, 0, 100), (9, 9, 9), 1e5, 3, False, half)]
            light.append(self.at(self.ABOVE, (0, 0, 0))[0].sum())
        self.assertAlmostEqual(light[1] / light[0], 0.5, delta=0.02)

    def test_a_spotlight_ends_at_its_cone(self):
        self.stage.add(plain(box((0, 0, -200), (1, 1, 1))))
        for shadow in (True, False):
            light = []
            for aim in (None, (0, 0, -2)):
                self.stage.lamps = [us.Lamp((0, 0, 60), (9, 9, 9), 400, 3, shadow, aim=aim, cone=45)]
                light.append(self.at(self.ABOVE, (0, 0, 0), (0, 30, 0), (30, 0, 0), (0, 66, 0)))
            whole, spot = np.array(light).sum(2)
            part = ((np.cos(np.arctan(0.5)) - np.cos(np.pi / 4)) / (1 - np.cos(np.pi / 4))) ** 2                # as in UT
            np.testing.assert_allclose(spot / whole, (1, part, part, 0), atol=0.07)           # a pixel is 2 units wide
        lamp = self.stage.lamps[0]
        self.assertAlmostEqual(lamp.part((0, 30, -60)), part, places=6)
        self.assertEqual((lamp.part((0, 0, 1)), us.Lamp((0, 0, 0), (1, 1, 1), 9).part((0, 0, 1))), (0, 1))

    def test_a_spotlight_in_smoke(self):
        self.stage.add(plain(box((0, 0, -200), (1, 1, 1))))
        self.stage.floor = None
        self.stage.effects = [fx.smoke((0, y, 0), 14, 2) for y in (-40, 40)]
        self.stage.lamps = [us.Lamp((0, 0, 0), (9, 9, 9), 400, aim=(0, 1, 0), cone=40)]
        lit, dark = self.at(us.Camera((300, 0, 0), (0, 0, 0)), (0, 40, 0), (0, -40, 0))
        self.assertGreater(lit.sum(), 0.05)
        self.assertLess(dark.sum(), 0.01 * lit.sum())

    def test_a_lamp_skips_only_what_it_cannot_see(self):
        """The six pictures around a lamp leave out what lies outside them; the shadows must not change"""
        v, t = zip(*(box(c, 6) for c in np.random.default_rng(1).uniform((-250, -250, 5), (250, 250, 250), (300, 3))))
        many = np.concatenate(v), np.concatenate([q + 8 * i for i, q in enumerate(t)])
        for reshaped, turned in ((False, 0), (False, 30), (True, 0)):
            self.stage.actors = []
            crowd = self.stage.add(plain(many), us.move(5, 0, 0, turned))
            self.stage.add(plain(ball(radius=8)), us.move(0, 60, 20))
            if reshaped:                                 # the groups no longer fit
                crowd.show(crowd.vertices * (1, 1, 0.5))
                self.assertIsNone(crowd.groups)
            else:
                crowd.settle()
                shown = us.lamp_sides(*crowd.boxes, (0, 0, 40), 150)
                self.assertGreater(shown.mean(), 0.05)
                self.assertLess(shown.mean(), 0.75)
            self.stage.lamps = [us.Lamp((0, 0, 40), (3, 3, 3), 150), us.Lamp((30, 20, 120), (9, 2, 2), 400, aim=(0, 1, -1)),
                                us.Lamp((-60, 10, 70), (2, 2, 9), 60)]
            fast = self.linear(self.ABOVE)
            with mock.patch.object(us, 'lamp_sides', lambda lo, *a: np.ones((len(lo), 6), bool)):
                np.testing.assert_array_equal(fast, self.linear(self.ABOVE))

    def test_lamps_set_by_the_scene_count_in_the_same_picture(self):
        self.stage.add(plain(ball((0, 0, 10))))
        camera = self.ABOVE

        def scene(t):
            self.stage.lamps = [us.Lamp((0, 0, 80), (9, 9, 9), 400)]
            return camera
        self.assertGreater(number(self.linear(scene)), 0.01)

    def test_too_many_lamps(self):
        self.stage.add(plain(ball()))
        self.stage.lamps = [us.Lamp((0, 0, 50), (1, 1, 1), 100)] * (us.LAMPS + 1)
        with self.assertRaisesRegex(SystemExit, '9 lamps, at most 8'):
            self.stage.picture(self.ABOVE)


class Mirrors(Case):
    def test_armour_shows_the_colours_beside_it(self):
        self.stage.floor = None
        chrome = self.stage.add(plain(ball(radius=20, n=24), metal=1))
        self.stage.add(plain(box((60, 90, 0), (60, 5, 60)), RED))
        self.stage.add(plain(box((60, -90, 0), (60, 5, 60)), GREEN))
        camera = us.Camera((200, 0, 0), (0, 0, 0), fov=20)
        off = self.at(camera, (16, 12, 0), (16, -12, 0))
        chrome.mirror = True
        left, right = self.at(camera, (16, 12, 0), (16, -12, 0))
        self.assertGreater((left - off[0])[0] - (left - off[0])[1], 0.01)                     # more red than before
        self.assertGreater((right - off[1])[1] - (right - off[1])[0], 0.01)

    def test_what_a_figure_holds_belongs_to_it(self):
        a, b = self.stage.add(plain(ball())), self.stage.add(plain(ball()))
        b.holder = a
        self.assertTrue(b.carried_by(a))
        self.assertFalse(a.carried_by(b))


class SunFocus(Case):
    def test_shadows_near_and_far_from_the_focus(self):
        for place in ((0, 0, 0), (900, 0, 0)):
            self.stage.actors = []
            self.stage.add(plain(box((place[0], place[1], 50), (15, 15, 15))))
            self.stage.add(plain(box((-1000, 0, 0), (1, 1, 1))))
            self.stage.floor, self.stage.sun, self.stage.focus = 0.0, (0, 1, 1), ((0, 0, 0), 200)
            x = place[0]
            behind, free = self.at(us.Camera((x + 400, 0, 400), (x, 0, 0), fov=30), (x, -50, 0), (x, 50, 0))
            self.assertLess(behind.sum(), 0.6 * free.sum(), place)


class Effects(Case):
    FRONT = us and us.Camera((200, 0, 0), (0, 0, 0), fov=30)

    def setUp(self):
        super().setUp()
        self.stage.floor = None
        self.wall = self.stage.add(plain(box((-40, 0, 0), (2, 60, 50)), BLUE))

    def middle(self):
        return self.linear(self.FRONT)[50:70, 70:90].mean((0, 1))

    def empty(self):
        """Nothing in the picture but the effects"""
        self.wall.hidden = True
        self.stage.add(plain(box((0, 0, -900), (1, 1, 1))))

    def test_smoke_hides_and_is_hidden(self):
        before = self.middle()
        self.stage.effects = [fx.smoke((0, 0, 0), 30, 4, colour=(0.9, 0.5, 0.2))]
        hidden = self.middle()
        self.assertLess(hidden[2], 0.75 * before[2])
        self.assertGreater(hidden[0], 1.5 * before[0])
        self.stage.effects = [fx.smoke((-80, 0, 0), 30, 4)]                                   # behind the wall
        np.testing.assert_allclose(self.middle(), before, rtol=0.01)

    def test_light_effects_add_light_and_follow_their_power(self):
        for make in (lambda p: fx.orb((0, 0, 0), 25, p), lambda p: fx.beam((0, -40, 0), (0, 40, 0), 2, p, turns=2),
                     lambda p: fx.flame((0, -20, 0), (0, 40, 0), 14, 6, p), lambda p: fx.shell((0, 0, 0), 25, 5, p)):
            light = []
            for power in (0, 1, 2):
                self.stage.effects = [make(power)]
                light.append(self.linear(self.FRONT))
            one, two = light[1] - light[0], light[2] - light[0]
            self.assertGreater(one.min(), -1e-3)
            self.assertGreater(one.sum(), 1)
            self.assertAlmostEqual(two.sum() / one.sum(), 2, delta=0.02)

    def test_a_beam_ends_where_it_should(self):
        self.empty()
        self.dark()
        self.stage.effects = [fx.beam((0, -20, 0), (0, 20, 0), 1.5)]
        inside, outside = self.at(self.FRONT, (0, 0, 0), (0, 32, 0))
        self.assertGreater(inside.sum(), 1)
        self.assertLess(outside.sum(), 0.01)

    def test_the_same_age_gives_the_same_picture(self):
        def look(age, seed=0):
            self.stage.effects, self.stage.lamps = fx.explosion((0, 0, 0), age, 0.3, seed)
            return self.stage.picture(self.FRONT).astype(int)
        first = look(0.3)
        self.assertGreater(np.abs(look(0.5) - first).max(), 20)
        self.assertGreater(np.abs(look(0.3, 4) - first).max(), 20)
        np.testing.assert_array_equal(look(0.3), first)

    def test_explosion_begins_and_ends(self):
        self.assertEqual(fx.explosion((0, 0, 0), -0.01), ([], []))
        self.assertEqual(fx.explosion((0, 0, 0), 5), ([], []))
        for age in (0, 0.01, 0.1, 0.5, 1, 2.39):
            self.stage.effects, self.stage.lamps = fx.explosion((0, 0, 0), age, 0.3)
            self.middle()                                                                     # finite everywhere

    def test_an_explosion_breaks_up_and_leaves_smoke(self):
        wall = self.linear(self.FRONT)[45:75, 65:95, 2]
        for age, least, most in ((1.1, 0, 0.6), (1.5, 0, 0.8), (2.39, 0.9, 1.01)):            # gone before it ends
            seen = []
            for seed in range(6):
                self.stage.effects = fx.explosion((0, 0, -10), age, 0.3, seed)[0]
                seen.append((self.linear(self.FRONT)[45:75, 65:95, 2] / wall).mean())
            self.assertTrue(least < np.mean(seen) < most and min(seen) > least, (age, seen))
        self.empty()
        self.dark()
        uneven = []
        for seed in range(6):                                                                 # no even ball
            self.stage.effects = fx.explosion((0, 0, -5), 0.55, 0.3, seed)[0]
            light = self.linear(self.FRONT).sum(2)[45:75, 65:95]
            uneven.append(light.std() / light.mean())
        self.assertGreater(np.mean(uneven), 0.48)

    def test_an_explosion_does_not_jump(self):
        """Two clouds with middles of their own change places in the order of drawing from one picture to the next"""
        self.stage = us.Stage(80, 60, samples=4, shadow=256)
        self.stage.sun_colour, self.stage.floor = BLACK, None
        self.empty()
        for camera in (us.Camera((0, -430, 60), (0, 0, 45), 50), us.Camera((0, -300, 330), (0, 0, 45), 50)):
            looks = []
            for age in np.arange(0.4, 1.4, 1 / 60):
                self.stage.effects = fx.explosion((0, 0, 0), age)[0]
                looks.append(self.stage.picture(camera).astype(float))
            change = np.abs(np.diff(looks, axis=0)).mean((1, 2, 3))
            for i, c in enumerate(change):
                around = np.median(np.r_[change[max(i - 4, 0):i], change[i + 1:i + 5]])
                self.assertLess(c, 3 * max(around, 0.1), f'{0.4 + i / 60:.2f} s')

    def test_a_growing_cloud_does_not_flicker_far_from_the_middle_of_the_map(self):
        """Its lumps grow with it. Measured from the middle of the map, they would be other lumps in every picture"""
        self.empty()
        change = []
        for place in ((0, 0, 0), (4000, -1000, 1300)):
            camera = us.Camera(np.add(place, (200, 0, 0)), place, fov=30)
            looks = []
            for k in range(6):
                self.stage.effects = [fx.smoke(place, 20 + k * 0.6, 2, age=k / 60, seed=3)]
                looks.append(self.stage.picture(camera).astype(float))
            change.append(np.abs(np.diff(looks, axis=0)).mean())
        self.assertGreater(change[0], 0)
        self.assertLess(change[1], 1.5 * change[0])

    def test_a_cloud_is_not_cut_off_where_it_must_end(self):
        """Nothing reaches beyond the radius. A lump that is still thick there ends in a hard circle, with some seeds"""
        self.empty()
        end = 80 / np.tan(np.radians(15)) * 30 / np.sqrt(200 ** 2 - 30 ** 2)                  # the radius in pixels
        ring = np.abs(np.hypot(*(np.mgrid[:120, :160] - np.array((59.5, 79.5))[:, None, None])) / end - 0.95) < 0.02
        for seed in range(8):
            self.stage.effects = [fx.smoke((0, 0, 0), 30, seed=seed)]
            self.assertLess(self.stage.picture(self.FRONT, alpha=True)[ring, 3].max(), 38, seed)
            self.stage.effects = [fx.fire((0, 0, 0), 30, seed=seed)]
            self.assertLess((self.stage.picture(self.FRONT, alpha=True)[ring, 3] > 50).mean(), 0.12, seed)

    def test_lumps_have_no_direction(self):
        """Lumps that sit on a grid give smoke straight edges"""
        noise = fx.cloud_noise().astype(float)
        slopes = np.abs(np.stack(np.gradient(noise), -1)).reshape(-1, 3)
        steep = np.linalg.norm(slopes, axis=1)
        some, near = steep > np.median(steep), np.cos(np.radians(15))
        along = (slopes[some].max(1) / steep[some] > near).mean()                             # 15 degrees around an axis
        self.assertAlmostEqual(along, 3 * (1 - near), delta=0.01)
        for axis in range(3):                                                                 # it repeats without a seam
            a = np.moveaxis(noise, axis, 0)
            self.assertAlmostEqual(np.abs(a[0] - a[-1]).mean() / np.abs(np.diff(a, axis=0)).mean(), 1, delta=0.15)

    def test_smoke_has_a_lit_and_a_dark_side(self):
        self.empty()
        self.dark()
        self.stage.effects = [fx.smoke((0, 0, 0), 30, 3)]
        above = []
        for z in (3000, -3000):
            self.stage.lamps = [us.Lamp((0, 0, z), (9, 9, 9), 1e5, half=1000)]
            light = self.linear(self.FRONT).sum(2)
            above.append(light[:60].sum() / light[60:].sum())
        self.assertGreater(above[0] / above[1], 1.5)

    def test_trail_and_empty_effects(self):
        self.assertEqual(fx.trail([(0, 0, 0)], 1, 5), [])
        line = fx.trail([(0, y, 0) for y in range(-40, 41, 20)], 4, 12)
        self.assertEqual(len(line), 4)
        self.assertLess(line[0].ra, line[-1].rb)
        before = self.linear(self.FRONT)
        self.stage.effects = [fx.orb((0, 0, 0), 0), fx.smoke((0, 0, 0), 5, 0)]
        np.testing.assert_allclose(self.linear(self.FRONT), before, atol=1e-6)

    def test_cut_out_keeps_the_effects(self):
        self.empty()
        self.stage.effects = [fx.smoke((0, 0, 0), 30, 4)]
        alpha = self.stage.picture(self.FRONT, alpha=True)[:, :, 3]
        self.assertGreater(int(alpha[60, 80]), 200)
        self.assertEqual(int(alpha[2, 2]), 0)

    def test_few_points_along_the_way_are_enough(self):
        """Against five times as many. Grain between neighbours is fine, an error over a whole area shows"""
        self.empty()
        made = [[fx.orb((0, 0, 0), 30)], [fx.flame((0, -30, 0), (0, 40, 0), 14, 6)]]
        for k in range(4):                                                                    # some clouds are harder
            made += [[fx.smoke((0, 0, 0), 30, 2, seed=k)], [fx.fire((0, 0, 0), 30, 1.2, seed=k)],
                     fx.trail([(0, y, 0) for y in (-40, 0, 40)], 6, 14, 3, seed=k)]
        for sun in (self.stage.sun_colour, BLACK):
            self.stage.sun_colour = sun
            for effects in made:
                self.stage.effects = effects
                few = self.stage.picture(self.FRONT).astype('f4')
                with mock.patch.object(fx, 'STEPS', 40):
                    many = self.stage.picture(self.FRONT).astype('f4')
                self.assertGreater(np.ptp(many), 50)
                self.assertLess(np.abs(cv2.GaussianBlur(few - many, (0, 0), 2)).max(), 7)

    def test_every_effect_fits_in_its_box(self):
        for e in [fx.smoke((5, 6, 7), 10), fx.beam((0, 0, 0), (0, 0, 50), 1, turns=1), fx.flame((0, 0, 0), (9, 9, 9), 3, 1)]:
            back = np.linalg.inv(fx.box_around(e))
            for p in (e.a, e.b):
                self.assertLessEqual(np.abs(back @ (*p, 1))[:3].max(), 1)


def face(corners, normal, u, v, tex='Pack.Wall', flags=0, surf=0):
    return dict(v=[list(map(float, c)) for c in corners], n=list(normal), u=list(u), v_=list(v), base=[0.0, 0.0, 0.0],
                pan=[0, 0], tex=tex, flags=flags, surf=surf)


def room(lo, hi, first=0, **kw):
    """The six walls of a hollow box as a map has them: they face inwards. In the axes of the game"""
    out = []
    for axis in range(3):
        for side, value in ((1, lo[axis]), (-1, hi[axis])):
            i, j = (axis + 1) % 3, (axis + 2) % 3
            corners = []
            for a, b in ((lo[i], lo[j]), (hi[i], lo[j]), (hi[i], hi[j]), (lo[i], hi[j])):
                c = [0.0] * 3
                c[axis], c[i], c[j] = value, a, b
                corners.append(c)
            axes = np.eye(3)
            out.append(face(corners[::side], axes[axis] * side, axes[i], axes[j], surf=first + len(out), **kw))
    return out


def solid(centre, half, first):
    """A box to walk around: its sides face outwards"""
    lo, hi = np.array(centre) - half, np.array(centre) + half
    out = room(lo, hi, first)
    for p in out:
        p['n'], p['v'] = [-c for c in p['n']], p['v'][::-1]
    return out


class FakeInstall:
    package = ''

    def __init__(self, root):
        pass

    def find_map(self, name):
        if name != 'DM-Test':
            raise FileNotFoundError(f'no map {name}')
        return name

    def candidates(self, name):
        return [(self.package, 0)] if name == 'Pack' else []


class Maps(Case):
    """A hall of 800 x 800 x 200 with a wall across at x = 0, 190 high, that leaves 100 units free at y = 300..400 of the game, a
    lamp on the side x < 0, a small sky room far away and one window to the sky in the roof."""

    def setUp(self):
        super().setUp()
        b = Builder()
        pal = np.zeros((256, 4), np.uint8)
        pal[1:3, :3], pal[:, 3] = ((250, 30, 30), (30, 250, 30)), 255
        b.texture('Wall', np.repeat(np.repeat([[1, 2]], 16, 0), 8, 1), b.palette(pal))        # left red, right green
        FakeInstall.package = b.write(os.path.join(tempdir(self), 'Pack.u'))
        hall = room((-400, -400, 0), (400, 400, 200))
        across = solid((0, -50, 95), (10, 350, 95), 10)
        window = face([(100, 100, 199), (100, 200, 199), (200, 200, 199), (200, 100, 199)], (0, 0, -1), (1, 0, 0), (0, 1, 0),
                      flags=sets.BACKDROP, surf=20)
        sky = room((2000, 2000, 2000), (2200, 2200, 2200), 30)
        ghost = [dict(p, flags=sets.INVISIBLE) for p in solid((-200, 200, 20), (10, 10, 20), 40)]
        actors = [dict({'class': 'Light', 'Location': [-200, 0, 150], 'LightBrightness': 200, 'LightRadius': 60}),
                  dict({'class': 'SkyZoneInfo', 'Location': [2100, 2100, 2100]}),
                  dict({'class': 'PlayerStart', 'Location': [-300, 100, 40], 'Rotation': [0, 16384, 0]})]
        self.data = dict(polys=hall + across + [window] + sky + ghost, actors=actors,
                         textures={'Pack.Wall': dict(package='Pack', name='Wall')})
        for change in (mock.patch.object(sets, 'Install', FakeInstall),
                       mock.patch.object(sets.ut_map, 'read_map', lambda path: (self.data, ''))):
            change.start()
            self.addCleanup(change.stop)

    def build(self, **kw):
        return sets.MapSet(self.stage, 'DM-Test', log=None, ut='x', **{'lamps': 0, 'texel': 20, **kw})

    def test_questions(self):
        arena = self.build()
        self.assertAlmostEqual(arena.floor((-100, 0, 90)), 0, places=6)
        self.assertAlmostEqual(arena.floor((-200, -200, 90)), 40, places=6)                   # on the invisible box
        self.assertIsNone(arena.floor((900, 0, 90)))
        end, wall = arena.first_wall((-100, 50, 100), (300, 50, 100))
        np.testing.assert_allclose(end, (-10, 50, 100), atol=1e-6)
        np.testing.assert_allclose(wall, (-1, 0, 0), atol=1e-9)
        end, wall = arena.first_wall((-100, -350, 100), (300, -350, 100))                     # y = 350 in the game
        self.assertIsNone(wall)
        np.testing.assert_allclose(end, (300, -350, 100))
        (place, turn), = arena.places('PlayerStart')
        np.testing.assert_allclose(place, (-300, -100, 40))
        self.assertAlmostEqual(turn, -90)                # yaw 90 in the game looks along its +y, here -y

    def test_a_sky_room_goes_with_everything_that_hangs_in_it(self):
        """A moon touches nothing, so only its zone tells that it belongs to the sky"""
        moon = [dict(p, zone=2) for p in solid((9000, 2100, 2100), (30, 30, 30), 60)]
        self.data['polys'] += moon
        self.assertGreater(self.build().size[1][0], 9000)                                     # zones unknown
        self.data['actors'][1]['zone'], self.data['actors'][2]['zone'] = 2, 1
        self.assertAlmostEqual(self.build().size[1][0], 400)
        self.data['actors'][2]['zone'] = 2               # players stand in it: no sky room
        self.assertGreater(self.build().size[1][0], 9000)

    def test_the_surface_of_lava_shows_but_carries_nobody(self):
        lava = face([(-300, -300, 50), (-300, -100, 50), (-100, -100, 50), (-100, -300, 50)], (0, 0, 1), (1, 0, 0), (0, 1, 0),
                    flags=sets.PORTAL | sets.NOT_SOLID | sets.TWO_SIDED, surf=70)
        before = len(self.build().tris)
        self.data['polys'].append(lava)
        arena = self.build()
        self.assertEqual(len(arena.tris), before + 4)    # two triangles, seen from both sides
        self.assertAlmostEqual(arena.floor((-150, 150, 90)), 0, places=6)
        lava['flags'] |= sets.INVISIBLE
        self.assertEqual(len(self.build().tris), before)

    def test_zones_of_a_tree(self):
        tree = [((1, 0, 0, 10), 1, -1, 0, 3), ((0, 0, 1, 5), -1, -1, 1, 2)]
        for place, zone in (((20, 0, 0), 3), ((0, 0, 9), 2), ((0, 0, 0), 1)):
            self.assertEqual(sets.ut_map.zone_at(tree, place), zone, place)
        self.assertEqual(sets.ut_map.zone_at([], (0, 0, 0)), 0)

    def test_a_camera_inside_a_wall_is_named_once(self):
        arena = self.build()
        for place in ((-100, 50, 100), (300, 300, 30), (-200, -200, 20)):                     # the last: an invisible box
            self.assertTrue(arena.is_open(place), place)
        for place in ((0, 0, 100), (-100, 50, -20), (900, 0, 90)):                            # wall, under the floor, outside
            self.assertFalse(arena.is_open(place), place)
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.stage.picture(us.Camera((-100, 50, 100), (-300, 50, 100)))
            self.assertEqual(said.getvalue(), '')
            for _ in range(2):
                self.stage.picture(us.Camera((0, 0, 100), (-300, 50, 100)))
        self.assertEqual(said.getvalue().count('at 0,0,100 the camera stands inside a wall'), 1)

    def test_cameras_look_through_the_back_of_a_wall(self):
        outside = us.Camera((-900, 0, 100), (-200, 0, 100), fov=30)
        inside = us.Camera((-380, 0, 100), (-200, 0, 100), fov=60)
        def seen(camera):
            self.build(textures=False, ambient=0.01)
            self.dark()
            self.stage.is_open = None
            shape = ball((-200, 0, 100), 20)
            self.stage.add(plain(shape, GREEN, flags=[us.UNLIT] * len(shape[1])))
            got = self.at(camera, (-200, 0, 100), (-10, 60, 60))
            self.stage.actors.clear()
            return got
        middle, _ = seen(outside)
        self.assertGreater(middle[1], 0.3)                                                    # the figure in the hall
        _, wall = seen(inside)
        self.data['polys'][0]['flags'] |= sets.TWO_SIDED                                      # the wall at x = -400
        middle, _ = seen(outside)
        self.assertLess(middle[1], 0.05)
        np.testing.assert_allclose(seen(inside)[1], wall, atol=0.02)

    def test_a_sky_window_shows_the_sky_from_below_only(self):
        self.build(textures=False, ambient=0.01)
        self.dark()
        self.stage.is_open, self.stage.open_sky = None, True
        self.stage.top, self.stage.ground = (0, 0, 2.0), (0, 2.0, 0)
        below, beside = self.at(us.Camera((150, -150, 60), (151, -150, 200), fov=90), (150, -150, 199),
                                (150, -80, 200))
        self.assertGreater(below[2], 1)
        self.assertLess(beside[2], 0.5)                                                       # the roof
        floor, = self.at(us.Camera((150, -150, 600), (151, -150, 0), fov=20), (150, -150, 0))
        self.assertLess(floor[1], 0.5)                                                        # not the ground of the sky

    def test_the_back_of_a_wall_throws_a_shadow_too(self):
        self.data['actors'] = []
        def light(*more):
            with mock.patch.dict(self.data, polys=self.data['polys'] + list(more)):
                self.build(textures=False, ambient=0)
            self.dark()
            self.stage.lamps = [us.Lamp((-300, -60, 60), (20, 20, 20), 900)]
            got, = self.at(us.Camera((-60, -200, 100), (-10, -60, 60), fov=60), (-10, -60, 60))
            self.stage.actors.clear()
            return got.sum()
        free, corners = light(), [(-100, 0, 0), (-100, 120, 0), (-100, 120, 120), (-100, 0, 120)]
        self.assertGreater(free, 0.02)
        for way in (1, -1):
            self.assertLess(light(face(corners, (way, 0, 0), (0, 1, 0), (0, 0, 1), surf=50)), 0.02 * free)

    def test_the_view_from_above_holds_the_whole_map(self):
        arena = self.build(textures=False)
        for size, turn in (((320, 180), 60), ((180, 320), -20)):
            corners = arena.tris.reshape(-1, 3)
            with mock.patch.object(self.stage, 'size', size):
                camera = arena.above(35, turn)
            x, y, _, d = camera.matrix(size[0] / size[1], (0, 0), (0, 0))[0] @ np.c_[corners, np.ones(len(corners))].T
            reach = np.array([(x / d).min(), (x / d).max(), (y / d).min(), (y / d).max()])
            self.assertLess(np.abs(reach).max(), 1)
            self.assertGreater(np.abs(reach).max(), 0.93)                                     # as large as possible
            np.testing.assert_allclose(reach[::2], -reach[1::2], atol=0.02)                   # and in the middle
            self.assertGreater(camera.eye[2], 200)

    def test_the_command_takes_places_as_the_list_prints_them(self):
        out = os.path.join(tempdir(self), 'x.png')
        with contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(sets.main(['DM-Test', '--list', '--ut', 'x']), 0)
            place = said.getvalue().split('PlayerStart ')[1].split()[0]
            self.assertEqual(place, '-300,-100,40')
            for words in (['--eye', place, '--at', '-200,0,60'], ['--above', '-120'], ['--above', '--alpha']):
                words += ['--ut', 'x', '--size', '64x36', '--samples', '2']
                self.assertEqual(sets.main(['DM-Test', out, *words]), 0)
                got = cv2.imread(out, cv2.IMREAD_UNCHANGED)
                self.assertGreater(got[:, :, :3].max(), 40)
                os.remove(out)
        self.assertEqual((got.shape[2], got[0, 0, 3], got[18, 32, 3]), (4, 0, 255))           # cut out
        self.assertNotIn('STUDIO', said.getvalue())

    def test_a_dry_stage_knows_the_same_places(self):
        """For the sound of a film nothing is drawn: no skins, no baked light"""
        full = self.build(lamps=1, middle=(-200, 0, 40))
        self.stage.dry = True
        with mock.patch.object(sets.MapSet, 'bake', side_effect=AssertionError):
            dry = self.build(lamps=1, middle=(-200, 0, 40))
        self.assertEqual(dry.lamps, full.lamps)
        self.assertEqual(len(dry.lamps), 1)
        self.assertEqual(dry.floor((-200, -200, 90)), full.floor((-200, -200, 90)))
        np.testing.assert_array_equal(dry.first_wall((-100, 50, 100), (300, 50, 100))[0], (-10, 50, 100))

    def test_sky_room_is_left_out_and_the_window_stays(self):
        arena = self.build()
        self.assertEqual((arena.size[0].min(), arena.size[1].max()), (-400, 400))
        self.assertEqual(self.stage.windows.shape, (2, 3, 3))
        self.assertGreater(sum(self.stage.sun_colour), 0)
        self.data['polys'] = [p for p in self.data['polys'] if not p['flags'] & sets.BACKDROP]
        self.build()
        self.assertEqual(sum(self.stage.sun_colour), 0)                                       # sealed: no sun, no sky

    def test_walls_face_the_room(self):
        self.build()
        a, b, c = self.stage.actors[-1].model.frames[0].reshape(-1, 3, 3).transpose(1, 0, 2)
        volume = float((a * np.cross(b, c)).sum() / 6)
        self.assertAlmostEqual(volume, -(800 * 800 * 200 - 20 * 700 * 190), delta=1)

    def test_textures_lie_as_in_the_game(self):
        self.build(ambient=1)
        self.stage.lamps = [us.Lamp((-200, 0, 60), (3, 3, 3), 900)]
        camera = us.Camera((-200, -4, 100), (-200, -4.01, 0), fov=20)
        first, second = self.at(camera, (-204, -4, 0), (-196, -4, 0))                         # U along x: 4, then 12 of 16
        self.assertGreater(first[0], 2 * first[1])
        self.assertGreater(second[1], 2 * second[0])

    def test_baked_light_stops_at_the_wall(self):
        self.build(textures=False, ambient=0.01)
        self.stage.sun_colour = self.stage.top = self.stage.horizon = self.stage.ground = BLACK
        lit, = self.at(us.Camera((-200, -3, 150), (-200, 0, 0), fov=60), (-150, 0, 0))
        dark, = self.at(us.Camera((200, -3, 150), (200, 0, 0), fov=60), (150, 0, 0))
        self.assertLess(dark.sum(), 0.1 * lit.sum())

    def test_figures_get_the_light_of_their_place(self):
        arena = self.build()
        near, behind = arena.light_at((-150, 0, 60)), arena.light_at((100, 0, 60))
        self.assertGreater(near.sum(), 3 * behind.sum())
        np.testing.assert_allclose(behind, arena.ambient)
        self.assertIsNone(arena.measure(np.array((0.0, 50, 100))))                            # inside the wall
        steps = np.array([arena.light_at((x, 0, 60)).sum() for x in np.arange(-190, -60, 1.0)])
        self.assertLess(np.abs(np.diff(steps)).max(), 0.05 * steps.max())                     # no blinking on the way

    def test_nearest_lamp_becomes_a_real_one(self):
        self.assertEqual(len(self.build(middle=(-200, 0, 0), lamps=3).lamps), 1)
        arena = self.build(middle=(200, 0, 0), lamps=3)                                       # behind the wall
        self.assertEqual((len(arena.lamps), len(arena.rest)), (0, 1))

    def test_lamps_as_at_the_start_of_a_match(self):
        def lamps(*actors):
            self.data['actors'] = [dict({'Location': [-200, 0, 150], 'class': 'Light'}, **a) for a in actors]
            return self.build(middle=(-200, 0, 0), lamps=3).lamps
        trigger = {'class': 'TriggerLight'}
        self.assertEqual(lamps(trigger, {'LightType': 0}, {'LightBrightness': 0}, {'LightEffect': 12, 'LightCone': 0}), [])
        self.assertEqual(len(lamps({**trigger, 'bInitiallyOn': True})), 1)
        plain_, torch, dim = (lamps(a)[0] for a in ({}, {'class': 'TorchFlame'}, {'class': 'TorchFlame', 'LightRadius': 9}))
        self.assertAlmostEqual(torch.light[0] / plain_.light[0], 40 / 64)      # its own values, not those of a Light
        self.assertEqual((plain_.reach, torch.reach, dim.reach), (65 * 25, 33 * 25, 250))
        self.assertIsNone(plain_.aim)
        down, = lamps({'class': 'Spotlight', 'Rotation': [-16384, 0, 0], 'LightCone': 255})
        np.testing.assert_allclose((*down.aim, down.cone), (0, 0, -1, 90), atol=1e-6)
        across = {'LightEffect': 8, 'Rotation': [0, 8192, 0], 'LightCone': 128}               # it looks away from the middle
        self.assertEqual(lamps({**across, 'Location': [-250, 50, 20]}), [])
        aside, = lamps({**across, 'Location': [-250, 50, 20], 'Rotation': [0, -8192, 0]})     # +x and -y in the game
        np.testing.assert_allclose(aside.aim, (0.5 ** 0.5, 0.5 ** 0.5, 0), atol=1e-6)

    def test_a_baked_spotlight_ends_at_its_cone(self):
        self.data['actors'][0] = {'class': 'Spotlight', 'Location': [-200, 0, 150], 'Rotation': [-16384, 0, 0],
                                  'LightCone': 75, 'LightBrightness': 255}                    # 45 degrees
        self.build(textures=False, ambient=0, texel=8)
        self.stage.sun_colour = self.stage.top = self.stage.horizon = self.stage.ground = BLACK
        camera = us.Camera((-200, -4, 190), (-200, 0, 0), fov=100)
        middle, inside, outside = self.at(camera, (-200, 0, 0), (-200, 75, 0), (-200, 175, 0))
        self.assertGreater(middle.sum(), 1.5 * inside.sum())
        self.assertGreater(inside.sum(), 0.02)
        self.assertLess(outside.sum(), 0.01 * middle.sum())

    def test_what_is_missing_is_said(self):
        with self.assertRaisesRegex(SystemExit, 'no map DM-Nowhere'):
            sets.MapSet(self.stage, 'DM-Nowhere', ut='x')
        self.data['textures']['Pack.Wall']['name'] = 'Ghost'
        said = []
        sets.MapSet(self.stage, 'DM-Test', ut='x', lamps=0, texel=20, log=said.append)
        self.assertIn('1 textures without a picture', said[0])


SCENES = '''
import os, sys
sys.path.insert(0, {tools!r})
from ut_studio import Camera, Model
import numpy as np
FPS, SAMPLES = 30, 2
def shot(stage):
    v = np.array([[0, -5, -5], [0, 5, -5], [0, 0, 5]], float)
    a = stage.add(Model(v[None], [(0, 1, 2)], np.zeros((1, 3, 2)), round=1))
    def scene(t):
        a.place[1, 3] = 10 * t
        return Camera((60, 0, 0), (0, 0, 0))
    return scene
SHOTS = [('one', 5.0, shot), ('two', 1.0, shot)]
'''


@unittest.skipIf(us is None, 'needs numpy and OpenCV')
class Locks(unittest.TestCase):
    def test_one_process_at_a_time_and_free_after_a_crash(self):
        path = os.path.join(tempdir(self), 'x.lock')
        code = ('import sys, time; sys.path.insert(0, sys.argv[1]); from ut_studio_film import locked\n'
                'with locked(sys.argv[2]) as mine:\n    print(mine, flush=True); time.sleep(60)')
        other = subprocess.Popen([sys.executable, '-c', code, BLENDER, path], stdout=subprocess.PIPE, text=True)
        self.addCleanup(other.stdout.close)
        self.addCleanup(other.kill)
        self.assertEqual(other.stdout.readline().strip(), 'True')
        with film.locked(path) as mine:
            self.assertFalse(mine)
        other.kill()                                     # as in a crash: nobody cleans up
        other.wait()
        for _ in range(50):
            with film.locked(path) as mine:
                if mine:
                    return
            time.sleep(0.1)
        self.fail('still locked')


@unittest.skipIf(no_gl(), no_gl())
@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'needs FFmpeg')
class Films(unittest.TestCase):
    def setUp(self):
        self.folder = tempdir(self)
        self.script, self.pieces = os.path.join(self.folder, 'film.py'), os.path.join(self.folder, 'pieces')
        with open(self.script, 'w', encoding='utf-8') as f:
            f.write(SCENES.format(tools=BLENDER))

    def film(self, size=(64, 48), only=None):
        return film.Film(self.script, size, only=only)

    def quiet(self, job, *a):
        with contextlib.redirect_stdout(io.StringIO()):
            return job(*a)

    def test_only_missing_pieces_are_rendered(self):
        f, out = self.film(), os.path.join(self.folder, 'out.mp4')
        self.assertEqual(f.pieces(), [('one', 0, 75), ('one', 75, 150), ('two', 0, 30)])
        self.quiet(film.work, f, self.pieces)
        names = [n for n in sorted(os.listdir(self.pieces)) if n.endswith('.mkv')]
        self.assertEqual(names, ['one_00000.mkv', 'one_00075.mkv', 'two_00000.mkv'])          # no .part is left
        with open(os.path.join(self.pieces, 'one_00075.part.mkv'), 'wb') as half:
            half.write(b'half a piece')                  # a process died here
        os.remove(os.path.join(self.pieces, names[1]))
        with self.assertRaisesRegex(SystemExit, '1 of 3 pieces are missing'):
            film.join(f, self.pieces, out)
        with mock.patch.object(f, 'picture', wraps=f.picture) as picture:
            self.quiet(film.work, f, self.pieces)
        self.assertEqual(picture.call_count, 75)
        self.assertEqual(film.join(f, self.pieces, out), 180)
        self.assertEqual(int(cv2.VideoCapture(out).get(cv2.CAP_PROP_FRAME_COUNT)), 180)
        with self.assertRaisesRegex(SystemExit, 'another folder'):
            film.work(self.film((96, 48)), self.pieces)
        self.quiet(film.forget, self.film(only=['two']), self.pieces)
        self.assertEqual([n for n in sorted(os.listdir(self.pieces)) if n.endswith('0.mkv')], names[:1])

    def test_join_takes_size_and_exposures_from_the_folder(self):
        out = os.path.join(self.folder, 'out.mp4')
        r = run([FILM, self.script, 'join', self.pieces, out, '--shots', 'two'])
        self.assertIn('1 of 1 pieces are missing', r.stderr)
        r = run([FILM, self.script, 'work', self.pieces, '--shots', 'two', '--size', '64x48', '--samples', '2'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r'two: [\d.]+ s a picture, 30 to do: about 1 min for one process alone\n')
        r = run([FILM, self.script, 'join', self.pieces, out, '--shots', 'two'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cv2.VideoCapture(out).read()[1].shape, (48, 64, 3))

    def test_a_piece_that_another_process_renders_is_left_alone(self):
        f = self.film(only=['two'])
        os.makedirs(self.pieces)
        with film.locked(os.path.join(self.pieces, 'two_00000.lock')) as mine:
            self.assertTrue(mine)
            r = run([FILM, self.script, 'work', self.pieces, '--shots', 'two', '--size', '64x48'])
            again = run([FILM, self.script, 'work', self.pieces, '--shots', 'two', '--size', '64x48', '--again'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('1 pieces are still with other processes', r.stdout)
        self.assertIn('another process is rendering two_00000', again.stderr)                 # its piece would be the old one
        self.assertEqual(self.quiet(film.work, f, self.pieces), 0)

    def test_a_finished_shot_frees_its_memory(self):
        """At once: in 4K the stages of a few shots fill the machine before Python tidies up on its own"""
        f = self.film()
        gc.disable()
        self.addCleanup(gc.enable)
        f.picture('one', 0)
        before = weakref.ref(f.built[1])
        f.picture('two', 0)
        self.assertIsNone(before())

    def test_a_shot_of_another_length_is_noticed(self):
        self.quiet(film.work, self.film(only=['two']), self.pieces)
        longer = self.film()
        longer.shots['two'] = 2.0, longer.shots['two'][1]
        with self.assertRaisesRegex(SystemExit, 'the length of two changed'):
            film.same_film(longer, self.pieces)
        with open(os.path.join(self.pieces, 'film.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['shots'], {'one': 150, 'two': 30})

    def test_sheet_and_still(self):
        out = os.path.join(self.folder, 'sheet.png')
        r = run([FILM, self.script, 'sheet', out, '--size', '96x64', '--at', 'one:0,1,2', 'two'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(cv2.imread(out).shape, (128, 384, 3))
        r = run([FILM, self.script, 'still', 'three', '0', out])
        self.assertIn('no shot three, there are: one, two', r.stderr)
        self.assertNotIn('Traceback', r.stderr)


if __name__ == '__main__':
    unittest.main()
