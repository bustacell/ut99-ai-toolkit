r"""Find flicker in rendered frames: surfaces, shadows or lights that blink for a single frame.

  python tools\flicker_check.py FRAMES_DIR [--start N] [--end N] [--workers 6] [--top 15] [--fail 1.0] [--spot-fail 50]

Reads FRAMES_DIR\<prefix>####.png (e.g. 0001.png or f_00001.png; consecutive numbers, read-only; any aspect, e.g.
16:9 or 9:16). For every frame the previous
and the next one are warped onto it with optical flow; pixels where both neighbours agree with each other but not with
the frame count as flicker. Two scores per frame:
  area  share of the whole picture that flickers (in %): big faults, lights that go out
  spot  share of the worst 20 x 20 pixel square that flickers: small faults, e.g. a trim flashing through a far plinth.
        A small patch can be plainly visible at 0.3 % area.
Prints the worst frames by both scores and the biggest one-frame brightness blips; exit code 1 when a frame is above
--fail (area) or --spot-fail (spot). Needs opencv-python and numpy.

Limits: it only sees faults of a single frame (a light that is missing for several frames in a row passes). Fast
motion raises both scores too (a waving hand, a model racing past the lens), so look at the frames it names next to
their neighbours before you change anything. A low score does not prove a film is clean: after a re-render also
compare the new frames with the old ones where the camera is the same.
"""
import argparse
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

CELL = 20
LONG = 960                                               # frames are analysed with this long side


def analysis_size(folder, name):
    im = cv2.imread(os.path.join(folder, name), cv2.IMREAD_COLOR)
    if im is None:
        raise SystemExit(f'cannot read frame {name} in {folder}')
    h, w = im.shape[:2]
    s = LONG / max(w, h)
    return max(CELL * 3, round(w * s / CELL) * CELL), max(CELL * 3, round(h * s / CELL) * CELL)


def gray(im, size):
    return cv2.cvtColor(cv2.resize(im, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def score(prev, cur, nxt):
    """(area %, spot %, x, y of the worst square in analysis pixels, mean brightness) of one frame.
    All three frames are grey images of the same size (multiples of CELL)."""
    H, W = cur.shape
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))

    def warp(other):
        f = flow.calc(cur, other, None)
        return cv2.remap(other, gx + f[..., 0], gy + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    p, c, n = (cv2.GaussianBlur(x.astype(np.float32), (0, 0), 1.2) for x in (warp(prev), cur, warp(nxt)))
    m = np.minimum(np.abs(c - p), np.abs(c - n)) - np.abs(p - n)
    m[(c - p) * (c - n) < 0] = 0                         # brighter than one and darker than the other = motion
    m[:8] = m[-8:] = 0                                   # nothing to compare with at the border
    m[:, :8] = m[:, -8:] = 0
    hit = m > 8
    cells = hit.reshape(H // CELL, CELL, W // CELL, CELL).mean((1, 3))
    k = int(cells.argmax())
    return (float(hit.mean() * 100), float(cells.max() * 100), k % (W // CELL) * CELL, k // (W // CELL) * CELL,
            float(cur.mean()))


def chunk(job):
    folder, lo, hi, size, names = job
    cv2.setNumThreads(1)
    frames, out = {}, []
    for i in range(lo, hi):
        for k in (i - 1, i, i + 1):
            if k not in frames:
                im = cv2.imread(os.path.join(folder, names[k]), cv2.IMREAD_COLOR)
                if im is None:
                    raise SystemExit(f'cannot read frame {names[k]} in {folder}')
                frames[k] = gray(im, size)
        frames.pop(i - 2, None)
        out.append((i, *score(frames[i - 1], frames[i], frames[i + 1])))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('frames')
    ap.add_argument('--start', type=int, default=0)
    ap.add_argument('--end', type=int, default=0)
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--fail', type=float, default=1.0, help='area score in %% that fails a frame')
    ap.add_argument('--spot-fail', type=float, default=50.0, help='spot score in %% that fails a frame')
    o = ap.parse_args()
    names = {}
    for n in os.listdir(o.frames):                       # 0001.png, f_00001.png, Shot00001.png ...
        m = re.fullmatch(r'(\D*)(\d+)\.png', n)
        if m:
            names[int(m.group(2))] = n
    have = sorted(names)
    have = [f for f in have if f >= o.start and (not o.end or f <= o.end)]
    if len(have) < 3 or have[-1] - have[0] + 1 != len(have):
        raise SystemExit('need at least 3 frames with consecutive numbers (use --start / --end)')
    size = analysis_size(o.frames, names[have[0]])
    lo, hi = have[0] + 1, have[-1]
    with ProcessPoolExecutor(o.workers) as ex:
        rows = [r for part in ex.map(chunk, [(o.frames, a, min(a + 60, hi), size, names) for a in range(lo, hi, 60)])
                for r in part]
    bad_area = [r for r in rows if r[1] > o.fail]
    bad_spot = [r for r in rows if r[2] > o.spot_fail]
    print(f'{len(rows)} frames checked at {size[0]}x{size[1]}: {len(bad_area)} above {o.fail} % area, '
          f'{len(bad_spot)} with a spot above {o.spot_fail} %; worst area {max(r[1] for r in rows):.2f} %, '
          f'worst spot {max(r[2] for r in rows):.0f} %')
    for title, key in (('by area', 1), ('by spot', 2)):
        print(f'worst frames {title}:')
        for f, area, spot, x, y, _ in sorted(rows, key=lambda r: -r[key])[:o.top]:
            print(f'  frame {f:5d}  area {area:6.2f} %  spot {spot:3.0f} % near ({x}, {y}) of {size[0]}x{size[1]}')
    blips = sorted(((abs(b[5] - (a[5] + c[5]) / 2), b[0]) for a, b, c in zip(rows, rows[1:], rows[2:])), reverse=True)
    print('brightness blips:', ', '.join(f'{f} ({d:.2f})' for d, f in blips[:o.top]))
    return 1 if bad_area or bad_spot else 0


if __name__ == '__main__':
    sys.exit(main())
