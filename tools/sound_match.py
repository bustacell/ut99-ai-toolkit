r"""Which game sounds play when in a recording, and does a voice get to finish?

  python tools\sound_match.py TAKE.mp4 SOUNDS_DIR [MORE_DIRS ...] [--from S] [--to S] [--only "*headshot*"] [--min 0.35]

SOUNDS_DIR holds the game's sounds as WAV files, e.g. from
  ucc batchexport ..\Sounds\Announcer.uax sound wav C:\sounds\announcer
Give two folders to tell two voice packs apart (the 1999 announcer and a modded one): each hit names its folder.

Use it before you lay a piece of a recorded match under another picture: it lists every bot call and shout in there.
Each line: time, score (1 = the bare sound, 0.35 and more in a fight is solid), channel, sound. "END NOT HEARD" means the
last part of a sound of a second or more is missing: cut off by an edit, or covered by something louder. Listen there.

Limits: a sound the game plays at another pitch, or deep under others, is not found. Short clicks and footsteps match by
chance: raise --min or use --only. Needs FFmpeg, numpy and scipy (pip install scipy).
"""
import argparse
import concurrent.futures as cf
import fnmatch
import os
import subprocess
import sys

import numpy as np

SR = 11025
HEAD, TAIL = int(.7 * SR), int(.35 * SR)


def load(path, start=0, end=None):
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(start), *(['-t', str(end - start)] if end else []), '-i', path,
                        '-vn', '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True)
    if r.returncode:
        raise ValueError(r.stderr.decode(errors='replace').strip() or f'cannot read {path}')
    return np.frombuffer(r.stdout, '<f4').astype(np.float64).reshape(-1, 2)


def band(x):
    from scipy.signal import butter, sosfilt
    return sosfilt(butter(4, [300, 4500], 'band', fs=SR, output='sos'), x, axis=0)


def score(x, power, h):
    """Normalised correlation of the sound h with the recording x at every start (0 to 1)."""
    from scipy.signal import oaconvolve
    h = h - h.mean()
    e = np.sqrt(np.maximum(power[len(h):] - power[:-len(h)], 1e-5))
    return np.abs(oaconvolve(x, h[::-1], 'valid')) / np.sqrt((h * h).sum() + 1e-12) / e


def prepare(rec):
    """The filtered recording with room at the end, and the running sum of its power, per channel."""
    x = np.pad(rec, ((0, 4 * SR), (0, 0)))
    return [(x[:, c], np.concatenate([[0], (x[:, c] ** 2).cumsum()])) for c in (0, 1)]


def spoken(s):
    """First and last sample of a sound that count: the start, and the end without its quiet echo."""
    n = SR // 50
    level = np.sqrt(np.convolve(s * s, np.ones(n) / n, 'same'))
    return int(np.argmax(np.abs(s) > .02 * np.abs(s).max())), int(np.flatnonzero(level > .25 * level.max())[-1]) + 1


def find(ready, sound, least=.35):
    """[(start s, score, channel, end heard: True / False / None = too short to tell)] of one sound in a prepare()d recording."""
    if not len(sound) or np.abs(sound).max() < 1e-4:
        return []
    s = band(sound.mean(1))
    skip, stop = spoken(s)
    if stop - skip < .1 * SR:
        return []
    head, hits = s[skip:min(stop, skip + HEAD)], []
    long = stop - skip >= SR
    for c, (x, power) in enumerate(ready):
        q = score(x, power, head)
        limit = max(least, 11 * q.std())
        while (v := q[i := int(q.argmax())]) >= limit:
            heard = None
            j = i + stop - skip - TAIL
            if long and j + TAIL + 60 < len(x):
                part = x[j - 60:j + TAIL + 60]
                heard = bool(score(part, np.concatenate([[0], (part ** 2).cumsum()]), s[stop - TAIL:stop]).max() > max(.28, .4 * v))
            hits.append((max(0, i - skip) / SR, float(v), 'LR'[c], heard))
            q[max(0, i - SR // 4):i + SR // 4] = 0
    out = []
    for t, v, c, heard in sorted(hits, key=lambda h: -h[1]):      # the same sound in both ears is one sound
        for k, o in enumerate(out):
            if abs(o[0] - t) < .1:
                out[k] = (o[0], o[1], 'LR' if o[2] != c else c, None if heard is None or o[3] is None else heard or o[3])
                break
        else:
            out.append((t, v, c, heard))
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('recording')
    ap.add_argument('sounds', nargs='+')
    ap.add_argument('--from', dest='start', type=float, default=0)
    ap.add_argument('--to', dest='end', type=float)
    ap.add_argument('--only', default='*')
    ap.add_argument('--min', type=float, default=.35)
    a = ap.parse_args(argv)
    try:
        import scipy  # noqa: F401
    except ImportError:
        sys.exit('scipy is missing: python -m pip install scipy')
    todo = [(root, p) for root in a.sounds for d, _, fs in os.walk(root) for f in fs
            if f.lower().endswith('.wav') and fnmatch.fnmatch(f.lower(), a.only.lower()) for p in [os.path.join(d, f)]]
    if not todo:
        sys.exit('no WAV file found in ' + ', '.join(a.sounds))
    rec = prepare(band(load(a.recording, a.start, a.end)))

    def one(job):
        root, p = job
        try:
            name = os.path.basename(os.path.normpath(root)) + '/' + os.path.relpath(p, root)[:-4].replace(os.sep, '/')
            return [(t + a.start, v, c, heard, name) for t, v, c, heard in find(rec, load(p), a.min)]
        except ValueError as e:
            print(f'skipped {p}: {e}', file=sys.stderr)
            return []
    with cf.ThreadPoolExecutor(min(6, os.cpu_count() or 1)) as ex:
        hits = sorted(h for hs in ex.map(one, todo) for h in hs)
    for t, v, c, heard, name in hits:
        print(f'{t:8.2f} s  {v:.2f}  {c:2s}  {name}{"   END NOT HEARD" if heard is False else ""}')
    per = {os.path.basename(os.path.normpath(r)): 0 for r in a.sounds}
    for h in hits:
        per[h[4].split('/')[0]] += 1
    print(f'{len(todo)} sounds compared; found ' + ', '.join(f'{n} from {d}' for d, n in per.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
