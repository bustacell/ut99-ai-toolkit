"""memory_sphere.py: depth of a flat wall, and the order of 'now' and 'past' around the front."""
import os
import sys
import unittest

import numpy as np

try:
    import cv2  # noqa: F401
except ImportError:                                      # CI installs opencv-python-headless; skip without it
    cv2 = None

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "mind"))
if cv2 is not None:
    import memory_sphere as ms

# a wall 1000 units in front of a camera at the origin that looks along +x
WALL = [(np.array([[1000, -4000, -4000], [1000, 4000, -4000], [1000, 4000, 4000], [1000, -4000, 4000]], float),
         np.array([-1., 0, 0]))]
POSE = dict(loc=[0, 0, 0], rot=[0, 0, 0], fov=90.0, pawns="")


@unittest.skipIf(cv2 is None, 'opencv-python not installed')
class MemorySphere(unittest.TestCase):
    def test_depth_of_a_wall(self):
        z, pos = ms.Depth(WALL, 160, 90).world(POSE["loc"], POSE["rot"], POSE["fov"])
        self.assertLess(np.abs(z - 1000).max(), 1e-3)
        self.assertLess(np.abs(pos[..., 0] - 1000).max(), 1e-3)
        self.assertLess(np.abs(pos[45, 80]).max() - 1000, 20)

    def test_the_past_is_inside_the_front(self):
        now, past = np.full((90, 160, 3), 40, np.uint8), np.full((90, 160, 3), 200, np.uint8)
        im = ms.compose(dict(c=[1000, 0, 0], edge=30), ms.Depth(WALL, 160, 90), now, past, POSE, 400, 160)
        self.assertGreater(im[45, 80].mean(), 150)          # the blast itself: the match
        self.assertLess(im[45, 2].mean(), 90)               # far away along the wall: still empty

    def test_a_big_front_shows_only_the_past(self):
        now, past = np.full((90, 160, 3), 40, np.uint8), np.full((90, 160, 3), 100, np.uint8)
        im = ms.compose(dict(c=[1000, 0, 0]), ms.Depth(WALL, 160, 90), now, past, POSE, 60000, 160)
        self.assertLess(np.ptp(im.mean(2)), 6)


if __name__ == "__main__":
    unittest.main()
