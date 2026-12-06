"""Movement trails of every player over many matches on one map, from DemoDirector rich scans.

The paths players really run, drawn over each other, show a map the way its players see it: the routes everyone
takes, the corners nobody uses, the lines that differ between teams. This turns rich scans into clean trails for
that kind of picture (a Blender scene, a top-down preview, a heat layer).

A player's samples are split into separate trails wherever the line would lie:
  - a death (the next sample is the respawn),
  - the player missing from a POS line (spectating, disconnected, not yet spawned),
  - a time gap above --max-gap seconds,
  - a jump above --max-jump units between two samples (teleporters, respawn without a DEATH line).
Only players on team 0 or 1 count. Positions beyond --bound are dropped (the "nowhere" spot of a dead pawn).
Then: trails with fewer than --min-samples samples go, samples closer than --min-step to the previous one go (a
player standing still), and up to --per-match trails per match are picked at random (--seed) and cut to at most
--max-len samples, so a single long match can't fill the picture.

usage:
  python tools\\mapgen\\match_trails.py <scans dir or *.rich.log files> --out trails.json [--map CTF-Name]
                                        [--png preview.png] [--max-files 40] [settings above]
--map keeps only scans whose name starts with that map name and a date (`CTF-Name_MM-DD_hh-mm-ss`).

trails.json: {"settings": {...}, "matches": [scan file names], "trails": [{"m": match index, "team": 0|1,
"p": [[x, y, z], ...]}]} in Unreal units. The preview draws them top-down, red and blue by team.
"""
import argparse
import json
import os
import re
import sys

import numpy as np

DATE = re.compile(r'_\d{1,2}-\d{1,2}_\d{1,2}-\d{1,2}-\d{1,2}.*$')
DEFAULTS = dict(max_gap=0.8, max_jump=300.0, bound=8500.0, min_samples=8, min_step=3.0, per_match=54, max_len=82,
                seed=1999)


def fields(line):
    f = line.rstrip('\r\n').split('|')
    return f[0], dict(s.split('=', 1) for s in f[1:] if '=' in s)


def split_tracks(lines, max_gap=0.8, max_jump=300.0, bound=8500.0, **_):
    """Unbroken pieces [(team, [(t, xyz), ...]), ...] of every player's movement in one rich scan."""
    team, open_, done = {}, {}, []

    def close(i):
        s = open_.pop(i, None)
        if s:
            done.append((team.get(i), s))

    for line in lines:
        tag, kv = fields(line)
        if tag == 'PID':
            team[kv.get('id')] = kv.get('team')
        elif tag == 'DEATH':
            close(kv.get('id'))
        elif tag == 'POS':
            try:
                t = float(kv['t'])
            except (KeyError, ValueError):
                continue
            seen = set()
            for ent in kv.get('p', '').strip(';').split(';'):
                b = ent.split(':')
                if len(b) < 2 or team.get(b[0]) not in ('0', '1'):
                    continue
                try:
                    v = np.array([float(x) for x in b[1].split(',')])
                except ValueError:
                    continue
                if len(v) != 3 or np.abs(v).max() > bound:
                    continue
                i = b[0]
                seen.add(i)
                s = open_.get(i)
                if s and (t - s[-1][0] > max_gap or np.linalg.norm(v - s[-1][1]) > max_jump
                          or team.get(i) != s[0][2]):
                    close(i)
                open_.setdefault(i, []).append((t, v, team.get(i)))
            for i in list(open_.keys() - seen):
                close(i)
    for i in list(open_):
        close(i)
    return [(int(tm), [(t, v) for t, v, _ in s]) for tm, s in done]


def tidy(piece, min_step=3.0):
    q = np.array([v for _, v in piece])
    if len(q) < 2:
        return q
    d = np.linalg.norm(np.diff(q, axis=0), axis=1)
    return q[np.r_[True, d > min_step]]


def trails_for(files, settings):
    s = dict(DEFAULTS, **settings)
    rng = np.random.default_rng(s['seed'])
    out = []
    for k, path in enumerate(files):
        with open(path, encoding='utf-8-sig', errors='replace') as f:
            pieces = [p for p in split_tracks(f, **s) if len(p[1]) >= s['min_samples']]
        if not pieces:
            continue
        for i in rng.choice(len(pieces), size=min(s['per_match'], len(pieces)), replace=False):
            team, piece = pieces[i]
            q = tidy(piece, s['min_step'])
            if len(q) < max(2, s['min_samples'] - 2):
                continue
            if len(q) > s['max_len']:
                j = int(rng.integers(0, len(q) - s['max_len'] + 1))
                q = q[j:j + s['max_len']]
            out.append(dict(m=k, team=team, p=np.round(q).astype(int).tolist()))
    return out


def preview(trails, path, size=1600, pad=40):
    from PIL import Image, ImageDraw
    pts = np.array([p for t in trails for p in t['p']], float)
    lo, hi = pts[:, :2].min(0), pts[:, :2].max(0)
    sc = (size - 2 * pad) / max(1.0, float((hi - lo).max()))
    w, h = (int((hi - lo)[0] * sc) + 2 * pad, int((hi - lo)[1] * sc) + 2 * pad)
    im = Image.new('RGB', (w, h), (12, 12, 16))
    layer = Image.new('RGB', (w, h), (0, 0, 0))
    dr = ImageDraw.Draw(layer)
    col = {0: (150, 40, 30), 1: (30, 70, 160)}
    for t in trails:
        xy = [(pad + (x - lo[0]) * sc, h - pad - (y - lo[1]) * sc) for x, y, _ in t['p']]
        dr.line(xy, fill=col.get(t['team'], (90, 90, 90)), width=1)
    im = Image.blend(im, layer, 0.85)
    im.save(path)
    return path


def scan_files(inputs, map_name=None, max_files=None):
    files = []
    for x in inputs:
        if os.path.isdir(x):
            files += [os.path.join(x, f) for f in sorted(os.listdir(x)) if f.endswith('.rich.log')]
        else:
            files.append(x)
    if map_name:
        files = [f for f in files if DATE.sub('', os.path.basename(f)[:-len('.rich.log')]) == map_name]
    return files[:max_files] if max_files else files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--out', required=True)
    ap.add_argument('--map')
    ap.add_argument('--png')
    ap.add_argument('--max-files', type=int)
    for k, v in DEFAULTS.items():
        ap.add_argument('--' + k.replace('_', '-'), type=type(v), default=v)
    a = ap.parse_args()
    files = scan_files(a.inputs, a.map, a.max_files)
    if not files:
        print('no rich scans found' + (f' for {a.map}' if a.map else ''))
        return 1
    settings = {k: getattr(a, k) for k in DEFAULTS}
    trails = trails_for(files, settings)
    with open(a.out, 'w', encoding='utf-8') as f:
        json.dump(dict(settings=settings, matches=[os.path.basename(x) for x in files], trails=trails), f)
    print(f'{len(trails)} trails from {len({t["m"] for t in trails})} of {len(files)} matches -> {a.out}')
    if a.png and trails:
        print('preview', preview(trails, a.png))
    return 0 if trails else 1


if __name__ == '__main__':
    sys.exit(main())
