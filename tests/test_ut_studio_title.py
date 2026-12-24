"""tools/blender/ut_studio_title.py: titles on plain pictures, and a fade in a small film."""
import importlib.util
import os
import unittest

from helpers import tempdir
from test_ut_studio import BLENDER, no_gl, us

PILLOW = importlib.util.find_spec('PIL')
if us is not None:
    import numpy as np
    import ut_studio_film as film
    import ut_studio_title as titles
    Title = titles.Title


def drawn(size, *what, t=1.0, seconds=3.0, ground=128):
    return titles.draw(np.full((size[1], size[0], 3), ground, np.uint8), what, t, seconds)


def box(img):
    """Left, top, right and bottom of the white letters, as parts of the picture"""
    y, x = np.nonzero((img > 200).all(2))
    h, w = img.shape[:2]
    return np.array((x.min() / w, y.min() / h, (x.max() + 1) / w, (y.max() + 1) / h))


@unittest.skipUnless(us and PILLOW, 'needs numpy, OpenCV and Pillow')
class Titles(unittest.TestCase):
    def test_same_place_and_size_in_a_rehearsal_and_in_4k(self):
        title = Title('HIH', at=(0.3, 0.4), size=0.1)
        small, large = (box(drawn(size, title)) for size in ((480, 270), (3840, 2160)))
        np.testing.assert_allclose(small, large, atol=0.006)
        self.assertAlmostEqual((large[0] + large[2]) / 2, 0.3, delta=0.003)
        self.assertAlmostEqual((large[1] + large[3]) / 2, 0.4, delta=0.003)
        self.assertAlmostEqual(large[3] - large[1], 0.1, delta=0.003)                         # a capital letter

    def test_size_follows_the_shorter_side(self):
        wide, tall = (box(drawn(size, Title('H', at=(0.5, 0.5), size=0.1))) for size in ((1920, 1080), (1080, 1920)))
        self.assertAlmostEqual((wide[3] - wide[1]) * 1080, (tall[3] - tall[1]) * 1920, delta=2)

    def test_captions_stand_on_one_line_whatever_their_letters(self):
        plain, deep = (box(drawn((960, 540), Title(text, at=(0.5, 0.5), size=0.1))) for text in ('HH', 'Hg'))
        self.assertAlmostEqual(plain[1], deep[1], delta=0.002)
        self.assertGreater(deep[3], plain[3] + 0.01)

    def test_lines(self):
        one, two = (box(drawn((960, 540), Title(text, at=(0.5, 0.5), size=0.1))) for text in ('H', 'H\nH'))
        self.assertAlmostEqual((two[1] + two[3]) / 2, 0.5, delta=0.003)
        self.assertAlmostEqual((two[3] - two[1]) - (one[3] - one[1]), 0.175, delta=0.004)

    def test_too_wide_a_text_is_made_smaller(self):
        for size, left, right in (((960, 540), 0.04, 0.96), ((540, 960), 0.166, 0.834)):       # tall: free area of a Short
            got = box(drawn(size, Title('ONE LONG TITLE THAT NEVER FITS INTO THIS PICTURE', size=0.1)))
            self.assertGreaterEqual(got[0], left)
            self.assertLessEqual(got[2], right)
            self.assertGreater(got[2] - got[0], 0.9 * (right - left))
            self.assertLess(got[3], 0.96 if size[0] > size[1] else 0.719)

    def test_comes_and_goes(self):
        title = Title('H', 1.0, 2.0, at=(0.5, 0.5), size=0.4, fade=(0.2, 0.4), shadow=0)
        seen = [int(drawn((200, 200), title, t=t, ground=0).max()) for t in (0.5, 1.0, 1.1, 1.3, 1.8, 2.0)]
        np.testing.assert_allclose(seen, (0, 0, 128, 255, 128, 0), atol=1)
        plain = np.zeros((90, 160, 3), np.uint8)
        self.assertIs(titles.draw(plain, [title], 0.5, 3), plain)

    def test_dark_around_the_letters_on_a_white_wall(self):
        for shadow, dark in ((0.7, True), (0, False)):
            img = drawn((640, 360), Title('H', at=(0.5, 0.5), size=0.2, shadow=shadow, colour='#ffcc33'), ground=255)
            self.assertEqual(bool(img[:, :, 0].min() < 120), dark)
            self.assertEqual(img[0, 0].tolist(), [255, 255, 255])

    def test_colour(self):
        self.assertIn([255, 204, 51], drawn((640, 360), Title('H', size=0.3, colour='ffcc33')).reshape(-1, 3).tolist())

    def test_partly_outside_and_a_function_of_your_own(self):
        def bar(img, t):
            img = np.array(img)
            img[:4] = int(t * 100)
            return img
        img = drawn((320, 180), Title('H', at=(0, 0), size=0.5), bar, Title('H', at=(5, 5)))
        self.assertEqual(int(img[:4].min()), 100)
        self.assertEqual(int(img[4:, :8].max()), 255)

    def test_mistakes_are_named(self):
        for make, said in ((lambda: Title('X', 2, 1), "'X' ends before it begins"),
                           (lambda: drawn((64, 36), Title('X', 9)), 'begins at 9 s, but the shot has only 3 s'),
                           (lambda: drawn((64, 36), Title('X', font='gone.ttf')), 'no font gone.ttf'),
                           (lambda: drawn((64, 36), Title('X\U000f1234')), 'has no \U000f1234')):
            with self.subTest(said), self.assertRaisesRegex(SystemExit, said):
                make()


SCRIPT = '''
import sys
sys.path.insert(0, {tools!r})
from ut_studio import Camera
from ut_studio_title import Title
FPS, SAMPLES = 10, 1
def one(stage):
    stage.back, stage.edge, stage.floor, stage.bloom = (0.3, 0.3, 0.3), 0, None, 0
    stage.titles, stage.fade = [Title('H', 1.0, size=0.5, at=(0.5, 0.5), fade=(0, 0))], (0.5, 1.0)
    return lambda t: Camera((100, 0, 0), (0, 0, 0))
SHOTS = [('one', 3.0, one)]
'''


@unittest.skipUnless(PILLOW, 'needs Pillow')
@unittest.skipIf(no_gl(), no_gl())
class InAFilm(unittest.TestCase):
    def test_fade_and_title(self):
        path = os.path.join(tempdir(self), 'film.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(SCRIPT.format(tools=BLENDER))
        f = film.Film(path, (96, 54))
        corner = {t: float(f.picture('one', t)[:9, :9].mean()) for t in (0, 0.25, 0.9, 1.5, 2.5, 2.9)}
        self.assertGreater(corner[0.9], 50)
        parts = [corner[t] / corner[0.9] for t in corner]
        np.testing.assert_allclose(parts, (0, 0.5, 1, 1, 0.5, 0.028), atol=0.015)             # ends almost black
        for t, white in ((0.9, False), (1.5, True), (2.9, True)):                             # the title stays on black
            self.assertEqual(int(f.picture('one', t).max()) == 255, white)


if __name__ == '__main__':
    unittest.main()
