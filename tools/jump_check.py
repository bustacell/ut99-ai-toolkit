r"""Find jumps and frozen stretches in a finished cut before anyone watches it.

  python tools\jump_check.py FILM.mp4|FRAMES_DIR [--cuts PLAN.json | --cuts 9.6,10.1,...] [--from S] [--to S]
                             [--fps 60] [--hold 0.5] [--all-holds]

A jump is a sudden step in the picture's own motion: a digital zoom that snaps back, a partial re-render that starts a
few frames late, a cut between two versions of the same shot framed differently. Each frame on its own looks fine and
a contact sheet hides it, but at 1x it "hurts the eyes".
Method: the mean difference of every frame to the one before (gray, 160 x 90). Frames that stand out from the 10
around them are suspects. For each suspect the picture motion (shift and zoom, an affine fit on edges) from the frame before is
compared with the motion one frame earlier and one frame later:
  JUMP   the motion steps (zoom changes by more than 1.2 %, or the picture shifts more than 1.5 % of its width
         beyond its neighbours): the picture moved. Fails the check.
  JUMP (same picture moved across a cut)   a planned cut where both sides show the same picture, shifted or zoomed.
         Fails the check: either cut to something new or match the framing.
  flash  the brightness changed but the picture did not move (muzzle flash, explosion, damage flash, light flicker).
         Listed, does not fail.
  cut    a planned cut (from --cuts) to a different picture. Counted.
--holds lists runs of frames that barely change (difference < 0.05) for longer than --hold seconds: a freeze nobody
planned, a missing range padded with copies. Title cards and planned freezes show up too; with --cuts only holds that
do not start at a planned cut are listed, --all-holds lists every one. Holds never fail the check.

--cuts: a plan JSON with "clips": [[start, duration, name], ...] (every clip start is a cut), or a comma list of
seconds. FRAMES_DIR reads the images in name order (jpg/png) at --fps. Needs opencv-python and numpy.
Exit code 1 when there is a JUMP. Look at the frames it names next to their neighbours before changing anything.
Partial re-renders: when a change starts at second A (a zoom that begins to ease in), re-render from A, not from where
the problem became visible; then run this again over the whole range.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

W, H = 160, 90
ZOOM, SHIFT = 0.012, 0.015 * W


class Source:
    def __init__(self, src):
        self.dir = os.path.isdir(src)
        self.src = src
        if self.dir:
            self.names = sorted(n for n in os.listdir(src) if n.lower().endswith(('.jpg', '.jpeg', '.png')))

    @staticmethod
    def small(im, color):
        if color:
            im = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        return cv2.resize(im, (W, H), interpolation=cv2.INTER_AREA)

    def all(self):
        if self.dir:
            for n in self.names:
                yield self.small(cv2.imread(os.path.join(self.src, n), cv2.IMREAD_GRAYSCALE), False)
            return
        cap = cv2.VideoCapture(self.src)
        while True:
            ok, im = cap.read()
            if not ok:
                return
            yield self.small(im, True)

    def window(self, i0, n):
        """Frames i0 .. i0+n-1 (clipped at the ends)."""
        i0 = max(0, i0)
        if self.dir:
            return [self.small(cv2.imread(os.path.join(self.src, m), cv2.IMREAD_GRAYSCALE), False)
                    for m in self.names[i0:i0 + n]]
        cap = cv2.VideoCapture(self.src)
        cap.set(cv2.CAP_PROP_POS_FRAMES, i0)
        out = []
        for _ in range(n):
            ok, im = cap.read()
            if not ok:
                break
            out.append(self.small(im, True))
        return out


def motion(a, b):
    """Affine move from a to b -> (zoom, shift x, shift y), or None when no fit is found."""
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        _, warp = cv2.findTransformECC(a.astype(np.float32), b.astype(np.float32), warp, cv2.MOTION_AFFINE,
                                       (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5), None, 5)
    except cv2.error:
        return None
    return float(np.sqrt(abs(np.linalg.det(warp[:, :2])))), float(warp[0, 2]), float(warp[1, 2])


def aligned_diff(a, b):
    """Difference left after the best affine move: the same picture shifted or zoomed comes out close."""
    m = motion(a, b)
    if m is None:
        return None
    warp = np.eye(2, 3, dtype=np.float32)
    _, warp = cv2.findTransformECC(a.astype(np.float32), b.astype(np.float32), warp, cv2.MOTION_AFFINE,
                                   (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5), None, 5)
    w = cv2.warpAffine(b, warp, (W, H), flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP)
    return float(np.mean(cv2.absdiff(a, w)[8:-8, 8:-8]))


def edges(g):
    """Edge strength: the motion fit on edges ignores a light coming on or a flash, which fools a fit on gray."""
    g = cv2.GaussianBlur(g, (3, 3), 0).astype(np.float32)
    m = cv2.magnitude(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    return np.clip(m / (m.mean() + 1e-3) * 40, 0, 255).astype(np.uint8)


def steps(frames):
    """frames = [i-2, i-1, i, i+1] -> how far the motion into frame i departs from the motion around it."""
    frames = [edges(f) for f in frames]
    ms = [motion(frames[k], frames[k + 1]) for k in range(len(frames) - 1)]
    if len(ms) < 3 or ms[1] is None:
        return None
    nb = [m for m in (ms[0], ms[2]) if m is not None]
    if not nb:
        return None
    z = np.mean([m[0] for m in nb])
    x = np.mean([m[1] for m in nb])
    y = np.mean([m[2] for m in nb])
    return abs(ms[1][0] - z), float(np.hypot(ms[1][1] - x, ms[1][2] - y))


def load_cuts(arg):
    if not arg:
        return []
    if os.path.exists(arg):
        return sorted(c[0] for c in json.load(open(arg)).get('clips', []))
    return sorted(float(x) for x in arg.split(',') if x.strip())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src')
    ap.add_argument('--cuts', help='plan JSON with clips, or comma list of cut seconds')
    ap.add_argument('--from', dest='t0', type=float, default=0.0)
    ap.add_argument('--to', dest='t1', type=float, default=1e9)
    ap.add_argument('--fps', type=float, default=60.0, help='frame rate for a frames folder')
    ap.add_argument('--holds', action='store_true', help='also list holds (stretches without change)')
    ap.add_argument('--hold', type=float, default=0.5, help='with --holds: longer than this (s)')
    ap.add_argument('--all-holds', action='store_true', help='with --holds: also those that start at a planned cut')
    a = ap.parse_args()

    src = Source(a.src)
    fps = a.fps
    if not src.dir:
        f = cv2.VideoCapture(a.src).get(cv2.CAP_PROP_FPS)
        fps = f if f and f > 1 else a.fps
    cuts = load_cuts(a.cuts)

    d, prev = [], None
    for i, g in enumerate(src.all()):
        if i / fps > a.t1 + 1:
            break
        d.append(0.0 if prev is None else float(np.mean(cv2.absdiff(g, prev))))
        prev = g
    d = np.array(d)
    n = len(d)
    if n < 4:
        sys.exit('fewer than 4 frames read from %s' % a.src)

    def near_cut(t):
        return any(abs(t - c) <= 1.5 / fps for c in cuts)

    jumps, flashes, planned = [], [], []
    for i in range(2, n):
        t = i / fps
        if t < a.t0 or t > a.t1 or d[i] < 2.0:
            continue
        around = np.concatenate([d[max(1, i - 5):i], d[i + 1:min(n, i + 6)]])
        med = float(np.median(around)) if len(around) else 0.0
        if d[i] < 3.0 * max(med, 0.3):
            continue
        fr = src.window(i - 2, 4)
        if near_cut(t):
            al = aligned_diff(fr[1], fr[2]) if len(fr) > 2 else None
            if al is not None and al < 5.0 and al < 0.3 * d[i]:
                jumps.append((t, i, d[i], 'same picture moved across a cut (left %.1f after aligning)' % al))
            else:
                planned.append(t)
            continue
        st = steps(fr)
        if st is not None and (st[0] > ZOOM or st[1] > SHIFT):
            jumps.append((t, i, d[i], 'zoom step %.1f %%, shift step %.1f %% of width' % (100 * st[0],
                                                                                         100 * st[1] / W)))
        else:
            flashes.append((t, i, d[i]))

    holds, run = [], 0
    for i in range(1, n + 1):
        if i < n and d[i] < 0.05:
            run += 1
            continue
        if run / fps >= a.hold:
            s = (i - run) / fps
            at_cut = any(-2.0 / fps <= s - c <= 0.25 for c in cuts)
            if a.holds and a.t0 <= s <= a.t1 and (a.all_holds or not at_cut):
                holds.append((s, run / fps))
        run = 0

    print('%s: %d frames at %.2f fps (%.2f s)' % (a.src, n, fps, n / fps))
    print('planned cuts seen: %d of %d in range; flashes (not counted): %d' % (
        len(planned), sum(a.t0 <= c <= a.t1 for c in cuts), len(flashes)))
    for t, i, v in flashes:
        print('flash %8.3f s  frame %6d  diff %5.1f' % (t, i, v))
    for s, dur in holds:
        print('hold  %8.3f s  for %.2f s%s' % (s, dur, '' if a.all_holds else '  (not at a planned cut)'))
    for t, i, v, why in jumps:
        print('JUMP  %8.3f s  frame %6d  diff %5.1f  %s' % (t, i, v, why))
    print('%d jump(s)' % len(jumps) if jumps else 'no jumps')
    sys.exit(1 if jumps else 0)


if __name__ == '__main__':
    main()
