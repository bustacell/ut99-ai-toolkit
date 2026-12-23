"""Slow-motion smoother: a synthetic view that jumps 40 pixels in every fourth picture must come out as an even glide."""
import os
import shutil
import subprocess
import sys
import unittest

import numpy as np

from helpers import TOOLS, tempdir

try:
    import cv2
except ImportError:                                      # CI installs opencv-python-headless; skip without it
    cv2 = None

sys.path.insert(0, TOOLS)


@unittest.skipIf(cv2 is None, 'opencv-python not installed')
class Steady(unittest.TestCase):
    def test_shares_spread_a_step_over_its_pause(self):
        import steady_slowmo as t
        steps = list(range(4, 80, 4))
        size = np.zeros(84)
        size[steps] = 40
        d, count = t.shares(steps, size, 84, 1, 83)
        at = np.cumsum(size) + d * 40                    # where the view is after the correction
        self.assertLess(np.abs(np.diff(at)[20:60] - 10).max(), 1.5)

    def test_part_of_a_motion(self):
        import steady_slowmo as t
        H = np.array([[1.02, .01, 35.], [-.012, .99, -20.], [1e-5, -2e-5, 1.]])
        half = t.part(H, .5, 1920)
        np.testing.assert_allclose(half @ half, H, atol=1e-6)
        np.testing.assert_allclose(t.part(H, -1, 1920) @ H, np.eye(3), atol=1e-6)

    @unittest.skipIf(shutil.which('ffmpeg') is None, 'ffmpeg not installed')
    def test_stepped_clip_becomes_even(self):
        import steady_slowmo as t
        d = tempdir(self)
        w, h, n = 640, 360, 48
        rng = np.random.default_rng(5)
        tex = np.full((h, w + 800, 3), 90, np.uint8)     # a wall of stones: big shapes, sharp corners
        for _ in range(900):
            x, y, a, b = (int(v) for v in rng.integers((0, 0, 15, 15), (w + 760, h - 10, 90, 70)))
            cv2.rectangle(tex, (x, y), (x + a, y + b), tuple(int(v) for v in rng.integers(20, 235, 3)), -1)
        tex = cv2.GaussianBlur(tex, (0, 0), 1)
        src, out = os.path.join(d, 'in.mp4'), os.path.join(d, 'out.mp4')
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', '60', '-i', '-',
                              '-c:v', 'libx264', '-crf', '10', '-pix_fmt', 'yuv420p', src], stdin=subprocess.PIPE)
        for k in range(n):
            x = k // 4 * 40
            p.stdin.write(tex[:, x:x + w].tobytes())
        p.stdin.close()
        self.assertEqual(p.wait(), 0)
        r = subprocess.run([sys.executable, os.path.join(TOOLS, 'steady_slowmo.py'), src, out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        c, G = cv2.VideoCapture(out), []
        while True:
            ok, x = c.read()
            if not ok:
                break
            G.append(cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (w // 2, h // 2), interpolation=cv2.INTER_AREA))
        c.release()
        self.assertEqual(len(G), n)
        step = np.array([t.length(t.track(a, b)) for a, b in zip(G, G[1:])])[14:34]
        self.assertLess(np.abs(step - 10).max(), 3., step)


if __name__ == '__main__':
    unittest.main()
