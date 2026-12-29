r"""Is a recorded take smooth? Counts repeated pictures and finds the longest standstill, after the lead-in.

  python tools\take_smooth.py TAKE.mp4 [MORE.mp4 ...] [--window 12] [--max-share 0.125] [--max-hold 0.1] [--from S] [--to S]

Screen capture sometimes delivers too few new pictures, or hangs for a fraction of a second, and reports nothing. An
average over the whole take hides both: this looks at every window of --window seconds on its own.
  repeats   share of pictures that are the same as the one before, in the worst window
  hold      the longest time one picture stands still, and where
The lead-in does not count: black or a picture that stands still before the action starts (a map that is loading, the
seconds before a bot match is filmed). A scene in which really nothing moves is reported too: look.

Exit code 0: smooth. 1: record it again. 2: wrong command line or no video. Needs FFmpeg and numpy.
"""
import argparse
import subprocess
import sys

import numpy as np

W, H = 320, 180
SAME = 0.02     # mean difference of two grey pictures (0-255) below which they are the same picture


def pictures(path, start, end):
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(start), *(['-t', str(end - start)] if end else []), '-i', path,
           '-an', '-vf', f'scale={W}:{H},format=gray', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as p:
        while len(b := p.stdout.read(W * H)) == W * H:
            yield np.frombuffer(b, np.uint8).astype(np.int16)


def rate(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=avg_frame_rate',
                        '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip().strip(',')
    try:
        a, b = r.split('/')
        return int(a) / int(b)
    except (ValueError, ZeroDivisionError):
        return 0


def measure(same, fps, window):
    """same: one bool per picture -> (worst share, its start in s, longest hold in s, its start in s)."""
    same = np.asarray(same, bool)
    n = max(1, round(window * fps))
    parts = [(same[i:i + n].mean(), i / fps) for i in range(0, len(same), n) if len(same[i:i + n]) >= n / 2 or i == 0]
    share, at = max(parts)
    best = run = where = 0
    for i, s in enumerate(same):
        run = run + 1 if s else 0
        if run > best:
            best, where = run, i - run
    return float(share), at, best / fps, max(0, where) / fps


def lead_in(same, fps):
    """Pictures before the action: up to the first quarter of a second in which at least a quarter of them are new."""
    new = ~np.asarray(same, bool)
    n = max(4, round(fps / 4))
    new[0] = False                                      # the first picture has nothing before it
    busy = np.convolve(new, np.ones(n), 'valid') >= n / 4 if len(new) >= n else np.zeros(1, bool)
    if not busy.any():
        return len(new)
    i = int(np.argmax(busy))
    return i + int(np.argmax(new[i:]))


def check(path, a):
    fps = rate(path)
    if not fps:
        print(f'{path}: no video')
        return 2
    last, same = None, []
    for p in pictures(path, a.start, a.end):
        same.append(last is not None and np.abs(p - last).mean() < SAME)
        last = p
    lead = lead_in(same, fps) if same else 0
    same = same[lead:]
    if not same:
        print(f'{path}: nothing moves')
        return 2
    share, at, hold, where = measure(same, fps, a.window)
    t0 = a.start + lead / fps
    bad = share > a.max_share or hold > a.max_hold
    print(f'{path}: {"NOT SMOOTH" if bad else "smooth"}, {len(same) / fps:.1f} s at {fps:g} fps after {lead / fps:.2f} s of lead-in; '
          f'repeats {share:.1%} in the worst {a.window:g} s (from {t0 + at:.1f} s), longest hold {hold:.2f} s at {t0 + where:.2f} s')
    return int(bad)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('takes', nargs='+')
    ap.add_argument('--window', type=float, default=12)
    ap.add_argument('--max-share', type=float, default=.125)
    ap.add_argument('--max-hold', type=float, default=.1)
    ap.add_argument('--from', dest='start', type=float, default=0)
    ap.add_argument('--to', dest='end', type=float)
    a = ap.parse_args(argv)
    return max(check(t, a) for t in a.takes)


if __name__ == '__main__':
    sys.exit(main())
