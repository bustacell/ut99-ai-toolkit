"""Flicker check: synthetic frames (no renders). A small patch that blinks for one frame must be found by the spot
score even when the area score stays far below its limit; steady motion must pass."""
import os
import sys
import unittest

import numpy as np

from helpers import TOOLS, run, tempdir

try:
    import cv2
except ImportError:                                      # CI installs opencv-python-headless; skip without it
    cv2 = None

sys.path.insert(0, TOOLS)


def scene(w, h, shift=0, seed=3):
    """A textured, gently lit test picture; `shift` moves it sideways (camera motion)."""
    rng = np.random.default_rng(seed)
    tex = cv2.GaussianBlur(rng.uniform(40, 200, (h, w + 200)).astype(np.float32), (0, 0), 6)
    return np.clip(tex[:, 100 - shift:100 - shift + w], 0, 255).astype(np.uint8)


@unittest.skipIf(cv2 is None, 'opencv-python not installed')
class Flicker(unittest.TestCase):
    def frames(self, w, h, n=7, blink=None, move=0):
        d = tempdir(self)
        for i in range(n):
            g = scene(w, h, shift=i * move)
            if blink is not None and i == blink:
                g = g.copy()
                y, x = h // 2 // 20 * 20, w // 3 // 20 * 20       # a tiny patch (1/1300 of the picture at 960x540)
                g[y - 4:y + 24, x - 4:x + 24] = 255                # flashes white for one frame
            cv2.imwrite(os.path.join(d, f'{i + 1:04d}.png'), cv2.cvtColor(g, cv2.COLOR_GRAY2BGR))
        return d

    def check(self, d, *extra):
        return run(['flicker_check.py', d, '--workers', '1', *extra])

    def test_steady_motion_passes(self):
        r = self.check(self.frames(960, 540, move=3))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_small_blink_is_a_spot_not_an_area(self):
        r = self.check(self.frames(960, 540, blink=3))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn('0 above 1.0 % area, 1 with a spot', r.stdout)
        self.assertIn('frame     4', r.stdout)

    def test_portrait_frames_keep_their_shape(self):
        r = self.check(self.frames(540, 960, blink=3))
        self.assertIn('at 540x960', r.stdout)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
