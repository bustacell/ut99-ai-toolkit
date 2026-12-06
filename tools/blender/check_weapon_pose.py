"""Check how the shock rifle sits in the hands of every player mesh, without rendering anything.

  blender -b --factory-startup --python tools\\blender\\check_weapon_pose.py -- [--rot upright|yaw-only]
          [--meshes Soldier,Commando,...] [--work DIR]

For each mesh it attaches ASMD2pick to the weapon triangle (utblend.attach_to_weapon_triangle) with the chosen rotation
and measures the rifle in the poses where a player holds it normally (idle, run, walk, strafe, fire, jump). Each pose
prints `sight up / barrel ahead` (see utblend.weapon_pose); WEAPON-FLIP lines mark poses where the sight points down or
sideways or the barrel points away from the facing. Exit code 1 when any pose fails.
--rot upright = utblend.WEAPON_ROT (the default), yaw-only = the older Z -90 deg alone (holds the rifle on its side).
Needs the extracted meshes (tools/blender/extract_assets.py).
"""
import argparse
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Euler  # noqa: E402

import utblend as ub  # noqa: E402
from assetpaths import MESHES  # noqa: E402

# Poses of a player carrying a rifle. UT plays the ...Sm set for light (pistol-like) weapons: the gun swings with the
# arm there (sight up ~0.3 at some frames even when attached correctly), so those are left out.
HELD = ['Breath1', 'Breath2', 'RunLg', 'WalkLg', 'StrafeL', 'StrafeR', 'BackRun', 'StillLgFr', 'RunLgFr', 'JumpLgFr']
ROTS = {'upright': ub.WEAPON_ROT, 'yaw-only': Euler((0.0, 0.0, math.radians(-90)))}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--rot', choices=sorted(ROTS), default='upright')
    ap.add_argument('--meshes', default='Soldier,Commando,FCommando,SGirl,Boss')
    ap.add_argument('--work', default=os.path.join(tempfile.gettempdir(), 'ut99kit-weapon-check'))
    ap.add_argument('--min-up', type=float, default=0.4)
    ap.add_argument('--min-ahead', type=float, default=0.0)   # run and walk cycles swing the barrel to ~0.2
    a = ap.parse_args(argv)
    fails = 0
    for mesh in a.meshes.split(','):
        ch = ub.Character(os.path.join(MESHES, mesh + '.npz'), {}, f'check_{mesh}', a.work)
        ch.place((0, 0), 0, math.radians(37))
        gun = ub.import_prop(os.path.join(MESHES, 'ASMD2pick.npz'), {}, f'check_{mesh}_gun', scale=0.55)
        ub.attach_to_weapon_triangle(gun, ch)
        gun.rotation_euler = ROTS[a.rot]
        cells = []
        for seq in HELD:
            if seq not in ch.seqs:
                continue
            _n, _g, s0, count, _rate = ch.seqs[seq]
            for k in range(max(1, min(int(count), 4))):
                ch.mod.eval_frame = s0 + k * max(1, count) / 4
                bad = ub.check_weapon_pose(gun, ch, [1], a.min_up, a.min_ahead)
                fails += len(bad)
            r = ub.weapon_pose(gun, ch, 1)
            cells.append(f"{seq} {r['up']:+.2f}/{r['ahead']:+.2f}")
        print(f'{mesh:10s}', '  '.join(cells), flush=True)
    print('WEAPON POSE', 'OK' if not fails else f'{fails} FAILING POSES', f'(rotation {a.rot})', flush=True)
    return 1 if fails else 0


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    sys.exit(main(args))
