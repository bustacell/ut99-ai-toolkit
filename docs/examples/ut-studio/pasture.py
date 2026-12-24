r"""Example scene for tools/blender/ut_studio.py: a cow grazes, a Skaarj jogs up behind it and stops.

  python docs/examples/ut-studio/pasture.py X:\UT\System\UnrealShare.u OUT.mp4            the clip (4 seconds)
  python docs/examples/ut-studio/pasture.py X:\UT\System\UnrealShare.u OUT.png --at 2.5   one picture of it

Shows what a scene needs: poses as a function of time, feet that neither slide (stride) nor float (low), a lamp, a
camera that moves and pulls the focus. Both models wear skins from the same package.
"""
import argparse
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'blender'))
from ut_studio import Camera, Model, Stage, clip, move, save  # noqa: E402

LENGTH, FPS, STOP = 4.0, 60, 2.2                         # seconds, pictures a second, moment the Skaarj stops


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def mix(a, b, u):
    return np.array(a, float) * (1 - u) + np.array(b, float) * u


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('package')
    ap.add_argument('out')
    ap.add_argument('--at', type=float, help='seconds: one picture instead of the clip')
    ap.add_argument('--size', default='1280x720')
    a = ap.parse_args()
    size = tuple(int(v) for v in a.size.split('x'))
    still = a.at is not None
    stage = Stage(*size, samples=64 if still else 16, shadow=2048 if still else 1024)

    cow_mesh, skaarj_mesh = (Model.load(a.package, name) for name in ('NaliCow', 'Skaarjw'))
    cow = stage.add(cow_mesh, move(z=-cow_mesh.low('Root'), turn=70))                         # both stand on height 0
    skaarj = stage.add(skaarj_mesh)
    speed = skaarj_mesh.stride('Jog') * 15               # units a second: the sequence runs at 15 frames a second

    def scene(t):
        """Sets everything for the second t and returns the camera."""
        cow.pose('Root', t * 15)
        sequence, since = ('Jog', t) if t < STOP else ('Fighter', t - STOP)
        skaarj.pose(sequence, since * 15)
        way, turn = speed * max(STOP - t, 0), -25        # what is left of the way; where the Skaarj looks
        x, y = -100 - way * math.cos(math.radians(turn)), 70 - way * math.sin(math.radians(turn))
        skaarj.place = move(x, y, -skaarj_mesh.low(sequence), turn)
        u = ease((t - STOP + 0.2) / 0.6)
        stage.lamps = [((-50, 45, 60), (0.3 * u, 2.5 * u, 0.4 * u), 200)]      # a green glow on the Skaarj's chest
        u = ease((t - 1.2) / 1.4)                        # the camera draws back, the focus moves to the Skaarj
        eye, at = mix((205, -20, 30), (255, -30, 42), u), mix((0, 42, 38), (-20, 45, 50), u)
        sharp = mix((7, 29, 17), (-75, 58, 105), u)
        return Camera(eye, at, fov=26 + 14 * u, blur=2, focus=float(np.linalg.norm(sharp - eye)))

    if still:
        save(a.out, stage.picture(scene(a.at)))
    else:                                                # s: 0..1, the moment while the shutter is open
        clip(a.out, (stage.picture(lambda s, i=i: scene((i + s * stage.shutter) / FPS))
                     for i in range(round(LENGTH * FPS))), size, FPS)
    print(f'OK {a.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
