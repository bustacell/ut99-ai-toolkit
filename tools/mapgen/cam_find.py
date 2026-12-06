"""Find a fixed camera spot that sees every point that matters in one frame, checked against the map's geometry.

A reveal or establishing shot often has to hold several things at once (a player on a ledge, the spot where a
combo goes off, the two victims). Picking that spot by hand in a 3D map usually lands it behind a pillar, inside a
crate or with half the action off frame. This searches rings of positions around the action and keeps the spots
from which every `must` point is on screen and in line of sight.

Usage:
  python tools\\mapgen\\cam_find.py geo.json spec.json [--top 5] [--out cams.json]

geo.json: `tools/blender/ut_map.py MAP.unr geo.json` (compiled BSP polys + actors, same as cam_check.py).
spec.json (Unreal units and axes):
  {"must": [[x,y,z], ...],            every one must be on screen and visible (at least one)
   "nice": [[x,y,z], ...],            optional: each visible one adds to the score (e.g. points along a run)
   "target": [x,y,z],                 optional: where the camera looks (default: the middle of the must points)
   "fov": 90,                         horizontal field of view, 16:9 frame
   "heights": [-40, 25, 75, 160, 230, 320, 400],   camera height above the target
   "radii": [450, 570, 690, 850, 1020, 1240],      distance from the target, horizontal
   "step_deg": 6,                     angle step around the target
   "frame": 0.85,                     must points stay inside this fraction of the half frame (1 = the very edge)
   "min_depth": 160,                  no must point closer to the lens than this
   "margin": 64}                      clearance from every surface (cam_check's `near`)

A spot is kept when: it is not inside geometry and keeps `margin` from every surface; every must point is in front
of the lens, inside the frame and in line of sight; and the line from the target to the spot is clear (DDCam
`mode=static` pulls the camera in front of the first wall on that line, see docs/MAPGEN.md). Kept spots are scored by
visible nice points (3 each), how much of the frame the must points span, open space around the view (rays at the
frame corners that hit a wall close to the lens cost 4 each) and a little height.

Output: the best `--top` spots as {"cameras": [{"p", "at", "fov", "score", "nice_visible", "ddcam"}]}, the first one
also as `{"frames": [...]}` so `cam_check.py geo.json cams.json` can check it again. `ddcam` is the Demo Director
command for the shot. Exit code 1 when no spot qualifies (widen radii/heights, lower `frame`, or split the shot).
"""
import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam_check import AXES, Geo  # noqa: E402

DEFAULTS = dict(fov=90.0, heights=[-40, 25, 75, 160, 230, 320, 400], radii=[450, 570, 690, 850, 1020, 1240],
                step_deg=6.0, frame=0.85, min_depth=160.0, margin=64.0)


def basis(cam, target):
    f = target - cam
    f = f / np.linalg.norm(f)
    right = np.cross(f, [0.0, 0.0, 1.0])
    if np.linalg.norm(right) < 1e-6:
        right = np.array([0.0, -1.0, 0.0])
    right /= np.linalg.norm(right)
    return f, right, np.cross(right, f)


def project(cam, target, pts, fov):
    """Screen position of pts as fractions of the half frame (x right, y up) and depth along the view axis."""
    f, right, up = basis(cam, target)
    d = pts - cam
    depth = d @ f
    th = math.tan(math.radians(fov) / 2)
    with np.errstate(divide='ignore', invalid='ignore'):
        x = (d @ right) / depth / th
        y = (d @ up) / depth / (th * 9 / 16)
    return x, y, depth


def visible(geo, cam, p, slack=2.0):
    d = p - cam
    L = float(np.linalg.norm(d))
    return L < slack or geo.ray(cam, d / L, L - slack)[0] == math.inf


def inside(geo, p):
    bad = 0
    for d in AXES:
        t, k = geo.ray(p, d, 8000.0)
        if k < 0 or geo.backface(d, k):
            bad += 1
    return bad >= 3


def evaluate(geo, cam, target, must, nice, s):
    """Score of one spot, or None when it fails a hard rule."""
    x, y, depth = project(cam, target, must, s['fov'])
    if depth.min() < s['min_depth'] or np.abs(x).max() > s['frame'] or np.abs(y).max() > s['frame']:
        return None
    if geo.nearest(cam) < s['margin'] or not visible(geo, target, cam) or inside(geo, cam):
        return None
    if not all(visible(geo, cam, p) for p in must):
        return None
    nice_vis = 0
    if len(nice):
        nx, ny, nd = project(cam, target, nice, s['fov'])
        on = (nd > 0) & (np.abs(nx) <= 1) & (np.abs(ny) <= 1)
        nice_vis = sum(visible(geo, cam, p) for p in nice[on])
    # spread of the must points across the frame (fraction of the full width + height), capped so filling the frame
    # wall to wall is not rewarded over a comfortable composition
    fill = min(0.8, float(np.ptp(x)) / 2) + min(0.75, float(np.ptp(y)) / 2)
    f, right, up = basis(cam, target)
    th = math.tan(math.radians(s['fov']) / 2)
    clutter = 0
    for ax in (-1, 0, 1):
        for ay in (-1, 0, 1):
            if ax == ay == 0:
                continue
            d = f + right * ax * th * 0.9 + up * ay * th * 9 / 16 * 0.9
            d /= np.linalg.norm(d)
            clutter += geo.ray(cam, d, 200.0)[0] < 200.0
    score = nice_vis * 3 + fill * 12 - clutter * 4 + (cam[2] - target[2]) / 1100
    return dict(score=round(float(score), 3), nice_visible=int(nice_vis), clutter=int(clutter),
                fill=round(fill, 3))


def ddcam(p, at, fov):
    return (f"mode=static p={','.join(str(int(round(v))) for v in p)} "
            f"at={','.join(str(int(round(v))) for v in at)} fov={int(round(fov))} lag=0")


def find(geo, spec, top=5):
    s = dict(DEFAULTS, **{k: v for k, v in spec.items() if k in DEFAULTS})
    must = np.asarray(spec['must'], float).reshape(-1, 3)
    if not len(must):
        raise ValueError('spec needs at least one "must" point')
    nice = np.asarray(spec.get('nice', []), float).reshape(-1, 3)
    target = np.asarray(spec['target'], float) if spec.get('target') is not None else must.mean(axis=0)
    found = []
    for h in s['heights']:
        for radius in s['radii']:
            for deg in np.arange(0, 360, s['step_deg']):
                r = math.radians(deg)
                cam = target + np.array([math.cos(r) * radius, math.sin(r) * radius, h])
                e = evaluate(geo, cam, target, must, nice, s)
                if e:
                    found.append(dict(p=[round(float(v), 1) for v in cam], at=[round(float(v), 1) for v in target],
                                      fov=s['fov'], **e))
    found.sort(key=lambda c: -c['score'])
    for c in found:
        c['ddcam'] = ddcam(c['p'], c['at'], c['fov'])
    return found[:top], len(found)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('geo')
    ap.add_argument('spec')
    ap.add_argument('--top', type=int, default=5)
    ap.add_argument('--out')
    a = ap.parse_args()
    with open(a.spec, encoding='utf-8') as f:
        spec = json.load(f)
    cams, n = find(Geo(a.geo), spec, a.top)
    out = dict(cameras=cams, qualified=n)
    if cams:
        out['frames'] = [dict(p=cams[0]['p'], at=cams[0]['at'], fov=cams[0]['fov'])]
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=1)
    for c in cams:
        print(f"score {c['score']:7.2f}  nice {c['nice_visible']}  clutter {c['clutter']}  {c['ddcam']}")
    if not cams:
        print('No spot sees every must point. Widen radii/heights, lower "frame", or split the shot.')
    return 0 if cams else 1


if __name__ == '__main__':
    sys.exit(main())
