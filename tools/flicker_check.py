r"""Find flicker in rendered frames: surfaces, shadows or lights that blink for a single frame.

  python tools\flicker_check.py FRAMES_DIR [--start N] [--end N] [--workers 6] [--top 15] [--fail 1.0]

Reads FRAMES_DIR\####.png (consecutive numbers, read-only). For every frame the previous and the next one are warped
onto it with optical flow; pixels where both neighbours agree with each other but not with the frame count as flicker.
Prints the worst frames (share of the picture in %, and where) and the biggest one-frame brightness blips; exit code 1
when a frame is above --fail. Needs opencv-python and numpy.

Limits: it only sees faults of a single frame (a light that is missing for several frames in a row passes), and fast
turns or thin objects can raise false alarms, so look at the frames it names next to their neighbours. A low score
does not prove a film is clean: after a re-render also compare the new frames with the old ones where the camera is
the same.
"""
import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

W, H = 960, 540                                          # both must be multiples of CELL
CELL = 20


def load(folder, i):
    im = cv2.imread(os.path.join(folder, f'{i:04d}.png'), cv2.IMREAD_COLOR)
    if im is None:
        raise SystemExit(f'cannot read frame {i:04d}.png in {folder}')
    return cv2.cvtColor(cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def score(prev, cur, nxt):
    """(share of flickering pixels in %, x, y of the worst spot at 960x540, mean brightness) of one frame."""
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
    return hit.mean() * 100, k % (W // CELL) * CELL, k // (W // CELL) * CELL, float(cur.mean())


def chunk(job):
    folder, lo, hi = job
    cv2.setNumThreads(1)
    frames, out = {}, []
    for i in range(lo, hi):
        for k in (i - 1, i, i + 1):
            if k not in frames:
                frames[k] = load(folder, k)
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
    ap.add_argument('--fail', type=float, default=1.0)
    o = ap.parse_args()
    have = sorted(int(n[:-4]) for n in os.listdir(o.frames) if n.endswith('.png') and n[:-4].isdigit())
    have = [f for f in have if f >= o.start and (not o.end or f <= o.end)]
    if len(have) < 3 or have[-1] - have[0] + 1 != len(have):
        raise SystemExit('need at least 3 frames with consecutive numbers (use --start / --end)')
    lo, hi = have[0] + 1, have[-1]
    with ProcessPoolExecutor(o.workers) as ex:
        rows = [r for part in ex.map(chunk, [(o.frames, a, min(a + 60, hi)) for a in range(lo, hi, 60)]) for r in part]
    worst = max(r[1] for r in rows)
    print(f'{len(rows)} frames checked, {sum(r[1] > o.fail for r in rows)} above {o.fail} %, worst {worst:.2f} %')
    for f, area, x, y, _ in sorted(rows, key=lambda r: -r[1])[:o.top]:
        print(f'  frame {f:5d}  {area:6.2f} %  worst spot near ({x}, {y}) of {W}x{H}')
    blips = sorted(((abs(b[4] - (a[4] + c[4]) / 2), b[0]) for a, b, c in zip(rows, rows[1:], rows[2:])), reverse=True)
    print('brightness blips:', ', '.join(f'{f} ({d:.2f})' for d, f in blips[:o.top]))
    return 1 if worst > o.fail else 0


if __name__ == '__main__':
    sys.exit(main())
