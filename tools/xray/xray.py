# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
r"""X-ray pictures and camera moves of a level: the real map with its own textures and light, seen from anywhere, also
from outside, where the rooms lie open. Runs in Blender's background mode; needs Blender 4.5 or newer, FFmpeg and a
graphics card, but not the running game.

  blender -b --factory-startup -P tools\xray\xray.py -- MAP OUT [camera] [options]

OUT ending in .png makes a still, in .mp4 or .mkv a film.
Camera, one of
  (nothing)                      the level from outside: a still, or a slow turn around it
  --from X,Y,Z --look X,Y,Z      a still from one place, in the game's coordinates
  --shot FILE.shot.json          a stored camera move (docs/SHOT-FORMAT.md); --at S takes one still from it
Options
  --size 1920x1080  --fps 60  --samples 8      samples per picture: smooth edges and motion blur
  --seconds 12  --turn 360  --start -120  --height 25  --distance 1.08     the turn; --height -25 looks from below
  --fov 50          horizontal, degrees (a shot file brings its own)
  --gain 2.8  --ambient 0.03     strength of the map's light; light added everywhere
  --shell 0.1       how much the backs of the walls show (0 = not at all)
  --sky             the map's own sky behind sky surfaces (for views from inside)
  --all             also rooms far away from the part where the players start (sky rooms never show)
  --cut Z           leave out everything that lies wholly above this height
  --hide A,B        leave out movers by name

Try stills first (--size 960x540), then a second or two at full size, before a long render. For marks, several levels,
moving doors and fades write a script of your own with xray_render.py; docs/XRAY.md has an example.
"""
import argparse
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path[:0] = [HERE, TOOLS]
import shotfile                                                                                      # noqa: E402
import xray_level                                                                                    # noqa: E402
from xray_camera import around, playable                                                               # noqa: E402

NUMBERS = '--from', '--look', '--cut', '--start', '--height', '--turn'


def triple(s):
    v = [float(x) for x in s.split(',')]
    if len(v) != 3:
        raise argparse.ArgumentTypeError('want X,Y,Z')
    return v


def size(s):
    w, h = (int(x) for x in s.lower().split('x'))
    if w < 16 or h < 16 or w % 2 or h % 2:
        raise argparse.ArgumentTypeError('want even numbers such as 1920x1080')
    return w, h


def arguments(argv):
    joined = []                                                   # --look -10,0,5 is a value, not an option
    for a in argv:
        if joined and joined[-1] in NUMBERS:
            joined[-1] += '=' + a
        else:
            joined.append(a)
    ap = argparse.ArgumentParser(prog='xray.py', description='X-ray pictures and camera moves of a level.')
    ap.add_argument('map')
    ap.add_argument('out')
    ap.add_argument('--from', dest='eye', type=triple)
    ap.add_argument('--look', type=triple)
    ap.add_argument('--shot')
    ap.add_argument('--at', type=float)
    ap.add_argument('--size', type=size, default=(1920, 1080))
    for name, kind, value in (('fps', float, 60), ('samples', int, 8), ('seconds', float, 12), ('turn', float, 360), ('start', float, -120), ('height', float, 25),
                              ('distance', float, 1.08), ('fov', float, 50), ('gain', float, 2.8), ('ambient', float, .03), ('shell', float, .1), ('cut', float, None)):
        ap.add_argument('--' + name, type=kind, default=value)
    ap.add_argument('--sky', action='store_true')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--hide', default='')
    ap.add_argument('--cache', default=os.path.join(os.path.dirname(TOOLS), 'output', 'xray'))
    a = ap.parse_args(joined)
    a.still = a.out.lower().endswith('.png')
    if not a.still and not a.out.lower().endswith(('.mp4', '.mkv')):
        ap.error('OUT must end in .png, .mp4 or .mkv')
    if (a.eye is None) != (a.look is None):
        ap.error('--from and --look belong together')
    if a.eye and a.shot:
        ap.error('--shot brings its own camera; leave out --from and --look')
    if a.eye and not a.still:
        ap.error('--from makes a still (.png); a film needs --shot or no camera at all')
    if a.at is not None and not (a.shot and a.still):
        ap.error('--at takes a still (.png) from a --shot')
    if a.samples < 1 or a.fps <= 0 or a.seconds <= 0:
        ap.error('--samples, --fps and --seconds must be positive')
    return a


def main():
    a = arguments(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    shot = shotfile.load(a.shot) if a.shot else None              # complain about files before the long part
    npz = xray_level.prepare(a.map, a.cache)
    import xray_render as X
    L = X.Level(npz)
    L.hide = {L.group(n) for n in filter(None, a.hide.split(','))}
    use = np.ones(len(L.pos), bool)
    if not a.all:
        use = playable(L.pos, L.solid, [p['Location'] for p in L.about['actors'] if p['class'] == 'PlayerStart' and 'Location' in p])
    if a.cut is not None:
        use &= L.pos[:, :, 2].min(1) < a.cut
    if a.sky or a.eye or shot:
        use |= L.meta[:, 1] & 0x80 != 0                            # sky surfaces: harmless outside, needed inside
    if not use.any():
        raise SystemExit('nothing of the level is left to draw')
    L.keep(use | (L.meta[:, 2] == len(L.groups) - 1))
    if a.eye:
        shot = shotfile.new([shotfile.frame(a.eye, a.look, a.fov)], a.fps)
    elif not shot:
        shot = shotfile.new(around(L.pos[use & (L.solid if (use & L.solid).any() else use)], a.seconds, a.fps, a.turn, a.start, a.height, a.distance, a.fov, a.size[0] / a.size[1]), a.fps)
    look = dict(gain=a.gain, ambient=a.ambient, shell=(*X.SHELL[:3], a.shell), sky=a.sky)

    def picture(t):
        f = shotfile.sample(shot, t)
        return dict(cam=(f['p'], f['at'], f.get('fov', 90.), f.get('roll', 0.)), levels=[(L, look)], gtime=t, bg=(.004, .007, .014))
    R = X.Renderer(*a.size, a.samples)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if a.still:
        X.save(R.frame(picture, a.at or 0., 1 / a.fps, 0. if a.at is None else .5), a.out)
        print('written:', a.out)
        return
    n, start = max(1, round(shotfile.duration(shot) * a.fps) + 1), time.time()
    v = X.Video(a.out, *a.size, a.fps)
    for i in range(n):
        v.add(R.frame(picture, i / a.fps, 1 / a.fps))
        if i % 60 == 59:
            print(f'{i + 1}/{n} pictures, {(i + 1) / (time.time() - start):.1f} a second', flush=True)
    v.close()
    print(f'written: {a.out}, {n} pictures')


if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except BaseException:                                         # Blender would end with exit code 0
        import traceback
        traceback.print_exc()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)
