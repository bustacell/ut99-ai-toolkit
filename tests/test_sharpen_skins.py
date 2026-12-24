"""tools/blender/sharpen_skins.py with a stand-in for the network (smooth enlargement), no download."""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

from helpers import TOOLS, tempdir

sys.path.insert(0, os.path.join(TOOLS, 'blender'))
try:
    import cv2
    import numpy as np
except ImportError:                                      # numpy or OpenCV missing
    sharp = None
else:
    import sharpen_skins as sharp


def stand_in(tile):
    """Enlarges like the network: needs its neighbours, so a tile without a border would show a seam"""
    return cv2.resize(tile.transpose(1, 2, 0), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC).transpose(2, 0, 1)


@unittest.skipIf(sharp is None, 'needs numpy and OpenCV')
class Sharpen(unittest.TestCase):
    def setUp(self):
        noise = np.random.default_rng(1).integers(0, 256, (200, 300, 3), np.uint8)
        self.img = np.clip(cv2.GaussianBlur(noise, (0, 0), 2).astype(int) * 3 - 250, 0, 255).astype(np.uint8)

    def test_no_seams_between_tiles(self):
        whole = np.clip(cv2.resize(self.img.astype(np.float32) / 255, None, fx=4, fy=4,
                                   interpolation=cv2.INTER_CUBIC) * 255 + 0.5, 0, 255).astype(np.uint8)
        out = sharp.sharpen(self.img, stand_in)
        self.assertEqual(out.shape, (800, 1200, 3))
        self.assertLessEqual(int(np.abs(out.astype(int) - whole).max()), 1)

    def test_repeating_texture_has_no_seam(self):
        out = sharp.sharpen(self.img, stand_in, wrap=True)
        twice = sharp.sharpen(np.hstack([self.img, self.img]), stand_in, wrap=True)
        self.assertLessEqual(int(np.abs(out[:, -8:].astype(int) - twice[:, 1192:1200]).max()), 1)
        self.assertGreater(int(np.abs(sharp.sharpen(self.img, stand_in)[:, -8:].astype(int) - out[:, -8:]).max()), 8)

    def test_holes_stay_holes_without_a_rim(self):
        img = np.zeros((64, 64, 4), np.uint8)
        img[:] = 40, 180, 60, 255
        img[20:40, 20:40] = 255, 0, 255, 0
        out = sharp.sharpen(img, stand_in)
        self.assertEqual((int(out[120, 120, 3]), int(out[8, 8, 3])), (0, 255))
        self.assertLessEqual(int(np.abs(out[:, :, :3].astype(int) - (40, 180, 60)).max()), 1)
        self.assertLess(sharp.difference(img, out)[1], 1)

    def run_tool(self, network, *args):
        with mock.patch.object(sharp, 'load_network', lambda *a: network), \
                mock.patch.object(sys, 'argv', ['x', *args]), contextlib.redirect_stdout(io.StringIO()) as said:
            return sharp.main(), said.getvalue()

    def test_files_colours_and_a_broken_result(self):
        folder, out = tempdir(self), os.path.join(tempdir(self), 'big')
        cv2.imwrite(os.path.join(folder, 'skin.png'), self.img)
        code, said = self.run_tool(stand_in, folder, out, '--model', 'm')
        self.assertEqual(code, 0, said)
        big = cv2.imread(os.path.join(out, 'skin.png'))
        self.assertLess(sharp.difference(self.img, big)[0], 5)                                # red and blue not swapped
        self.assertIn('skipped', self.run_tool(stand_in, folder, out, '--model', 'm')[1])     # resumable
        os.remove(os.path.join(out, 'skin.png'))
        code, said = self.run_tool(lambda t: np.zeros((3, t.shape[1] * 4, t.shape[2] * 4)), folder, out, '--model', 'm')
        self.assertEqual(code, 1)
        self.assertIn('CHECK', said)
        self.assertEqual(os.listdir(out), [])

    def test_missing_model_is_said_plainly(self):
        with mock.patch.dict(sys.modules, ncnn=mock.MagicMock()), self.assertRaisesRegex(SystemExit, 'PORTABLE.md'):
            sharp.load_network(os.path.join(tempdir(self), 'model'))
        with mock.patch.dict(sys.modules, ncnn=None), self.assertRaisesRegex(SystemExit, 'pip install ncnn'):
            sharp.load_network('model')


if __name__ == '__main__':
    unittest.main()
