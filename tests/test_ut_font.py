"""tools/blender/ut_font.py on a small font built here (no game content)."""
import os
import struct
import sys
import unittest

from helpers import TOOLS, run, tempdir

sys.path[:0] = [os.path.join(TOOLS, 'blender'), os.path.join(TOOLS, 'mapatlas')]
try:
    import numpy as np
    from PIL import Image
    import ut_font
    from test_ut_export import Builder, ci
except ImportError:                                      # numpy or Pillow missing
    ut_font = None


@unittest.skipIf(ut_font is None, 'needs numpy and Pillow')
class Fonts(unittest.TestCase):
    def setUp(self):
        self.dir = tempdir(self)
        pal = np.zeros((256, 4), np.uint8)
        pal[1:] = np.arange(1, 256)[:, None]
        self.page = np.zeros((8, 16), np.uint8)
        self.page[1:7, 1:3] = 255                        # A: a bar in a box 4 wide
        self.page[2:6, 6:9] = 128                        # B: half covered, in a box 6 wide
        boxes = [(0, 0, 0, 0)] * 128
        boxes[ord(' ')], boxes[ord('A')], boxes[ord('B')] = (12, 0, 3, 8), (0, 0, 4, 8), (4, 0, 6, 8)
        b = Builder()
        tex = b.texture('Page', self.page, b.palette(pal), masked=True)
        b.add('Font', 'Tiny', b.name('None') + ci(2) + b''.join(
            ci(tex) + ci(64) + b''.join(struct.pack('<4i', *x) for x in part) for part in (boxes[:64], boxes[64:])))
        self.path = b.write(os.path.join(self.dir, 'Fonts.utx'))

    def test_letters_lie_side_by_side(self):
        f = ut_font.Font(self.path, 'tiny')              # names of objects ignore upper and lower case
        self.assertEqual((f.name, f.height, f.width('AB A')), ('Tiny', 8, 17))
        want = np.concatenate([self.page[:, 0:4], self.page[:, 4:10], self.page[:, 0:4]], 1) / 255
        np.testing.assert_allclose(f.shape('ABA'), want)
        two = f.shape('A\nBA')
        self.assertEqual(two.shape, (16, 10))
        np.testing.assert_allclose(two[:8, :4], want[:, :4])
        self.assertEqual(two[:8, 4:].max(), 0)

    def test_enlarged_letters_keep_place_and_full_cover(self):
        big = ut_font.Font(self.path, 'Tiny').shape('A', 4)
        self.assertEqual(big.shape, (32, 16))
        self.assertEqual(big[8:24, 6:10].min(), 1)
        self.assertEqual(max(big[:2].max(), big[:, :1].max(), big[:, 15:].max()), 0)

    def test_what_is_missing_is_named(self):
        f = ut_font.Font(self.path, 'Tiny')
        self.assertRaisesRegex(ValueError, "no letter 'C'", f.shape, 'ABC')
        self.assertRaisesRegex(ValueError, 'no letter', f.width, '\u20ac')
        self.assertRaisesRegex(ValueError, 'it has: Tiny', ut_font.Font, self.path, 'Huge')

    def test_command(self):
        out, tool = os.path.join(self.dir, 'x.png'), os.path.join(TOOLS, 'blender', 'ut_font.py')
        self.assertIn('Tiny', run([tool, self.path]).stdout)
        run([tool, self.path, 'Tiny', 'AB', out, '--colour', '#FFD700'])
        with Image.open(out) as im:
            self.assertEqual((im.mode, im.size, im.getpixel((1, 3)), im.getpixel((0, 0))[3]), ('RGBA', (10, 8), (255, 215, 0, 255), 0))


if __name__ == '__main__':
    unittest.main()
