"""Render INSIDE THE MIND sequences: animated mind overlays on frames captured with Shoot-MindSequence.ps1.

  python mind_film.py SPEC.json [--only NAME] [--jobs 8]

SPEC: {"out": "sample.mp4", "fps": 60, "work": "work",
       "segments": [{"name": "belief", "kind": "meet|belief|duel", "mind": "x.mind.json",
                     "dirs": ["belief"], "bots": ["1", "2"], "from": 31.2, "to": 38.4, "speed": 0.5,
                     "chapter": ["03", "BELIEF"], "audio": "audio-belief.mp4", "audioStart": 31.0,
                     "ghosts": [{"of": "2", "by": "1", "p": [x, y, z], "from": 31.75, "until": 36.4, "lst": 31.7}],
                     "rise": {"1": 240}}]}
Every output frame shows demo time from + k / fps * speed; the nearest captured frame is used with ITS camera and
player positions (DD|FRAME), the bot's mind from the aligned log. FallingState / TakeHit do not replace the shown
state word (a jump or a hit is not a decision). State words type on over 0.35 s when the decision changes. Audio:
the real-time recording of the same span, slowed with the picture (pitch drops with it, like a tape).
"""
import argparse
import bisect
import json
import math
import os
import subprocess
import sys
from multiprocessing import Pool

from PIL import Image, ImageDraw

import mind_style as S
from mind_overlay import Cam, parse_pose

HOLD = {'FallingState', 'TakeHit'}
MIN_HOLD = 0.2
NAME_COLOR = {'Loque': S.TEAM[1], 'Xan': S.TEAM[0]}


def color_of(bot):
    t = int(float(bot.get('team', 255)))
    if t in (0, 1):
        return S.TEAM[t]
    return NAME_COLOR.get(bot['name'], S.WHITE)


def load_frames(d):
    out = []
    for ln in open(os.path.join(d, 'frames.txt'), encoding='ascii'):
        kv = dict(p.split('=', 1) for p in ln.strip().split('|') if '=' in p)
        out.append((float(kv['t']), int(kv['n']), ln.strip()))
    return out


class Mind:
    def __init__(self, path):
        self.d = json.load(open(path, encoding='utf-8'))
        self.ts = {i: [s['t'] for s in ss] for i, ss in self.d['samples'].items()}
        # shown state per bot: (t_change, word) list, FallingState/TakeHit hold the previous one
        self.shown = {}
        for i, ss in self.d['samples'].items():
            ch, cur = [], None
            for s in ss:
                st = s['st']
                if st in HOLD and cur is not None:
                    continue
                if st != cur:
                    ch.append((s['t'], st))
                    cur = st
            # a decision held < MIN_HOLD s is a pass-through (Attacking is the hub ChooseAttackMode runs in and
            # leaves within the same tick): drop it, or the word flickers
            keep = [c for k, c in enumerate(ch) if k + 1 == len(ch) or ch[k + 1][0] - c[0] >= MIN_HOLD]
            merged = []
            for c in keep:
                if not merged or merged[-1][1] != c[1]:
                    merged.append(c)
            self.shown[i] = merged

    def at(self, i, t):
        ts = self.ts[i]
        k = bisect.bisect_left(ts, t)
        k = min(max(k, 0), len(ts) - 1)
        if k > 0 and abs(ts[k - 1] - t) < abs(ts[k] - t):
            k -= 1
        return self.d['samples'][i][k]

    def state(self, i, t):
        ch = self.shown[i]
        k = bisect.bisect_right([c[0] for c in ch], t) - 1
        return ch[max(k, 0)]

    def bot(self, i):
        return self.d['bots'][i]


def typed(word, age, frame):
    """Type-on: letters appear over 0.35 s (output time), with a light flicker while typing."""
    if age >= 0.35:
        return word, 1.0
    n = max(1, math.ceil(len(word) * age / 0.35))
    return word[:n], (0.55 if frame % 3 == 0 else 1.0)


def word_of(st):
    return S.WORD.get(st, {'Dying': 'DOWN'}.get(st, st.upper()))


def pawns_of(line):
    return S.pawns(line)


def draw_bot(d, cam, mind, i, t, seg, P, frame, side=None, small=None, tiny=None, rise=None):
    if i not in P:
        return None
    me = mind.bot(i)
    tc, st = mind.state(i, t)
    w = word_of(st)
    big, a = typed(w, (t - tc) / seg['speed'], frame)
    hd = S.head_of(cam, P[i][0], 40)
    if not hd or not (30 < hd[0] < cam.w - 30 and 30 < hd[1] < cam.h - 30):
        return None                       # out of frame: no label hanging at the edge
    if side is None:
        side = -1 if hd[0] > cam.w * 0.55 else 1
    rise = rise or seg.get('rise', {}).get(i, 150)
    top = seg.get('labelTop', 0)          # keep the state word below this y (e.g. under the duel's nerve scale)
    if top and hd[1] - rise - 70 < top:
        rise = max(40, hd[1] - top - 70)
    S.callout(d, (hd[0], hd[1]), big, small, color_of(me), side=side, rise=rise, run=50, big_size=70, tiny=tiny, a=a)
    return hd


def ghost_alpha(g, t):
    if t < g['from']:
        return 0.0
    a = min(1.0, (t - g['from']) / 0.25)
    if t >= g['until']:
        a = max(0.0, 1 - (t - g['until']) / 0.25)
    return a


def overlay_meet(d, w, h, seg, mind, t, line, frame, k):
    cam = Cam(parse_pose(line), w, h)
    P = pawns_of(line)
    i = seg['bots'][0]
    me = mind.bot(i)
    col = color_of(me)
    s = mind.at(i, t)
    fut = [mind.at(i, t + 0.1 * j)['loc'] for j in range(1, 17)]
    S.floor_dots(d, cam, fut, col)
    if s.get('mtloc'):
        q = cam.project(s['mtloc'])
        if q and q[2] > 60:
            x, y, r = q[0], q[1], 9
            S.line(d, [(x, y - r), (x + r, y), (x, y + r), (x - r, y), (x, y - r)], col + (240,), 1.6)
            S.text(d, (x + 16, y - 6), s['mt'].replace('PathNode', 'PATH NODE ').upper(), 14, 'Light',
                   S.WHITE + (220,), 0.2)
    en = s.get('en', '-')
    if en in (None, '-'):
        small = f"{me['name'].upper()}   ·   NO ENEMY IN MIND"
    else:
        small = f"{me['name'].upper()}   ·   ENEMY  {mind.bot(en)['name'].upper()}   ·   " + \
                ('IN SIGHT' if s.get('los') else 'OUT OF SIGHT')
    draw_bot(d, cam, mind, i, t, seg, P, frame, side=1, small=small, tiny=f"ORDERS  {s.get('ord', '').upper()}",
             rise=130)
    # who he is (fades in over the first 0.6 s)
    a = min(1.0, k / (0.6 * seg['fps']))
    x0, y0 = 64, h - 210
    S.text(d, (x0, y0), me['name'].upper(), 44, 'Light', S.WHITE + (int(255 * a),), 0.18)
    rows = [('SKILL', float(me['skill']) / 3, f"{float(me['skill']):.0f} / 3"),
            ('ACCURACY', float(me['acc']), f"{float(me['acc']):.2f}"),
            ('AGGRESSION', float(me['aggr']), f"{float(me['aggr']):.2f}"),
            ('STRAFING', float(me['strafe']), f"{float(me['strafe']):.2f}")]
    for r, (lab, v, val) in enumerate(rows):
        yy = y0 + 66 + r * 26
        S.text(d, (x0, yy), lab, 13, 'Light', S.DIM + (int(235 * a),), 0.28)
        S.line(d, [(x0 + 120, yy + 6), (x0 + 300, yy + 6)], S.WHITE + (int(70 * a),), 1)
        fill = max(0.02, min(1, v)) * min(1.0, k / (1.0 * seg['fps']))
        S.line(d, [(x0 + 120, yy + 6), (x0 + 120 + 180 * fill, yy + 6)], col + (int(255 * a),), 2.2)
        S.text(d, (x0 + 314, yy), val, 13, 'Regular', S.WHITE + (int(235 * a),), 0.1)


def overlay_belief(d, w, h, seg, mind, t, line, frame, k):
    cam = Cam(parse_pose(line), w, h)
    P = pawns_of(line)
    heads = {}
    for i in seg['bots']:
        s = mind.at(i, t)
        en = s.get('en', '-')
        if en in (None, '-'):
            small = f"{mind.bot(i)['name'].upper()}"
        else:
            small = f"{mind.bot(i)['name'].upper()}   ·   " + \
                    (f"SEES {mind.bot(en)['name'].upper()}" if s.get('los') else
                     f"CAN'T SEE {mind.bot(en)['name'].upper()}")
        heads[i] = draw_bot(d, cam, mind, i, t, seg, P, frame, small=small)
    for g in seg.get('ghosts', []):
        a = ghost_alpha(g, t)
        if a <= 0.01:
            continue
        gp = g['p']
        gh = cam.project([gp[0], gp[1], gp[2] + 40])
        hb = heads.get(g['by'])
        if gh and hb:
            n = 60
            for j in range(0, n, 2):
                p0 = [hb[0] + (gh[0] - hb[0]) * j / n, hb[1] + (gh[1] - hb[1]) * j / n]
                p1 = [hb[0] + (gh[0] - hb[0]) * (j + 1) / n, hb[1] + (gh[1] - hb[1]) * (j + 1) / n]
                S.line(d, [p0, p1], S.GOLD + (int(190 * a),), 1.3)
        if gh:
            who, by = mind.bot(g['of'])['name'].upper(), mind.bot(g['by'])['name'].upper()
            # beliefs hang below the ghost, reality (the bots' own labels) stands above the bots
            gf = cam.project([gp[0], gp[1], gp[2] - 38]) or gh
            S.callout(d, (gf[0], gf[1]), who + '?', f"WHERE {by} THINKS HE IS", S.GOLD,
                      side=g.get('side', 1), rise=g.get('rise', 90), run=36, big_size=54,
                      tiny=f"LAST SEEN {t - g['lst']:.1f} S AGO", a=a, down=True)


def overlay_duel_half(d, w, h, seg, mind, t, line, frame, i):
    cam = Cam(parse_pose(line), w, h)
    P = pawns_of(line)
    me = mind.bot(i)
    s = mind.at(i, t)
    en = s.get('en', '-')
    col = color_of(me)
    if en not in (None, '-') and en in P and i in P:
        hd, eh = S.head_of(cam, P[i][0], 40), S.head_of(cam, P[en][0], 40)
        if hd and eh:
            S.lock(d, hd, eh, color_of(mind.bot(en)))
            S.text(d, (eh[0], eh[1] - 44), mind.bot(en)['name'].upper(), 15, 'Light', S.WHITE + (235,), 0.3, 'm')
    hx = S.head_of(cam, P[i][0], 40) if i in P else None
    side = 1 if hx and hx[0] < w / 2 else -1        # the half shows the middle of the frame: text toward its centre
    draw_bot(d, cam, mind, i, t, seg, P, frame, side=side, small=me['name'].upper(),
             tiny=f"HEALTH {max(0, int(s['hp']))}   ·   {S.WEAPON.get(s.get('wp', ''), s.get('wp') or '').upper()}",
             rise=seg.get('rise', {}).get(i, 110))
    if en in (None, '-') or 'rs' not in s:
        return
    skill, aggr = float(me['skill']), float(me['aggr'])
    nerve = aggr + 0.2 - skill * 0.06
    rs = s['rs']
    cx = w / 2
    x0, x1, y = cx - 300, cx + 300, 190
    lo, hi = -2.0, 3.0
    X = lambda v: x0 + (x1 - x0) * (min(max(v, lo), hi) - lo) / (hi - lo)  # noqa: E731
    afraid = rs > nerve
    mk = S.FEAR if afraid else col
    S.line(d, [(x0, y), (x1, y)], S.WHITE + (110,), 1)
    S.line(d, [(X(nerve), y - 16), (X(nerve), y + 16)], S.WHITE + (255,), 1.6)
    S.text(d, (X(nerve), y + 26), f"NERVE {nerve:.2f}", 13, 'Light', S.WHITE + (230,), 0.25, 'm')
    S.line(d, [(X(min(rs, nerve)), y), (X(rs), y)], mk + (255,), 3)
    S.dot(d, (X(rs), y), 6, fill=mk + (255,))
    S.text(d, (X(rs), y - 40), f"{rs:+.2f}", 15, 'Regular', mk + (255,), 0.08, 'm')
    S.text(d, (x0 - 16, y - 7), 'HATE', 14, 'Light', S.WHITE + (210,), 0.3, 'r')
    S.text(d, (x1 + 16, y - 7), 'FEAR', 14, 'Light', S.FEAR + (240,), 0.3)
    S.text(d, (cx, y + 52), 'HOW DANGEROUS THE ENEMY LOOKS', 12, 'Light', S.DIM + (220,), 0.3, 'm')


G = {}


def init(spec_path, seg_name):
    spec = json.load(open(spec_path, encoding='utf-8'))
    seg = next(s for s in spec['segments'] if s['name'] == seg_name)
    seg['fps'] = spec.get('fps', 60)
    G['seg'] = seg
    G['mind'] = Mind(seg['mind'])
    G['frames'] = [load_frames(dd) for dd in seg['dirs']]
    G['work'] = os.path.join(spec.get('work', 'work'), seg_name)


def nearest(frames, t):
    ts = [f[0] for f in frames]
    k = bisect.bisect_left(ts, t)
    k = min(max(k, 0), len(ts) - 1)
    if k > 0 and abs(ts[k - 1] - t) < abs(ts[k] - t):
        k -= 1
    return frames[k]


def frame_file(d, n):
    # a capture is PNG, or JPEG after Shoot-MindSequence.ps1 -CompressJpg; take whichever exists
    stem = os.path.join(d, 'frames', '%05d' % n)
    return stem + '.png' if os.path.exists(stem + '.png') else stem + '.jpg'


def render(k):
    seg, mind = G['seg'], G['mind']
    t = seg['from'] + k / seg['fps'] * seg['speed']
    out = os.path.join(G['work'], '%05d.png' % k)
    if seg['kind'] == 'duel':
        halves = []
        for j, i in enumerate(seg['bots']):
            ft, n, line = nearest(G['frames'][j], t)
            png = frame_file(seg['dirs'][j], n)
            halves.append(S.compose(png, lambda d, w, h, line=line, i=i: overlay_duel_half(
                d, w, h, seg, mind, t, line, k, i)))
        w, h = halves[0].size
        img = Image.new('RGBA', (w, h))
        q = w // 4
        img.paste(halves[0].crop((q, 0, q + w // 2, h)), (0, 0))
        img.paste(halves[1].crop((q, 0, q + w // 2, h)), (w // 2, 0))
        dd = ImageDraw.Draw(img)
        dd.line([(w // 2, 0), (w // 2, h)], fill=(0, 0, 0, 255), width=4)
        dd.line([(w // 2, 0), (w // 2, h)], fill=S.WHITE + (120,), width=1)
        over = Image.new('RGBA', (w * S.SS, h * S.SS), (0, 0, 0, 0))
        S.chapter(ImageDraw.Draw(over), *seg['chapter'])
        img = Image.alpha_composite(img, S.halo(over, w, h))
    else:
        ft, n, line = nearest(G['frames'][0], t)
        png = frame_file(seg['dirs'][0], n)
        fn = overlay_meet if seg['kind'] == 'meet' else overlay_belief

        def draw(d, w, h):
            fn(d, w, h, seg, mind, t, line, k, k)
            S.chapter(d, *seg['chapter'])
        img = S.compose(png, draw)
    img.convert('RGB').save(out)
    return k


def run(cmd):
    print(' '.join(cmd[:6]), '...')
    subprocess.run(cmd, check=True, capture_output=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('spec')
    ap.add_argument('--only')
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding='utf-8'))
    fps = spec.get('fps', 60)
    work = spec.get('work', 'work')
    parts = []
    for seg in spec['segments']:
        name = seg['name']
        wd = os.path.join(work, name)
        os.makedirs(wd, exist_ok=True)
        n = int(round((seg['to'] - seg['from']) / seg['speed'] * fps))
        if a.only in (None, name):
            with Pool(a.jobs, initializer=init, initargs=(a.spec, name)) as pool:
                for done in pool.imap_unordered(render, range(n), chunksize=4):
                    if done % 100 == 0:
                        print(name, done, '/', n, flush=True)
        vid = os.path.join(work, name + '.mp4')
        dur = n / fps
        a_in = seg['audio']
        ss = seg['from'] - seg.get('audioStart', seg['from'])
        span = seg['to'] - seg['from']
        af = (f"atrim={ss:.3f}:{ss + span:.3f},asetpts=PTS-STARTPTS,asetrate=48000*{seg['speed']},aresample=48000,"
              f"afade=t=in:d=0.08,afade=t=out:st={max(0, dur - 0.12):.3f}:d=0.12")
        run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(fps), '-i', os.path.join(wd, '%05d.png'), '-i', a_in,
             '-filter_complex', f"[1:a]{af}[a]", '-map', '0:v', '-map', '[a]', '-c:v', 'libx264', '-crf', '16',
             '-preset', 'slow', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-t', f'{dur:.3f}',
             vid])
        parts.append(vid)
    lst = os.path.join(work, 'parts.txt')
    with open(lst, 'w', encoding='utf-8') as f:
        for p in parts:
            f.write(f"file '{os.path.abspath(p)}'\n")
    # one loudness for the whole piece (game sound alone sits around -33 LUFS)
    run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c:v', 'copy',
         '-af', f"loudnorm=I={spec.get('lufs', -16)}:TP=-1.5:LRA=11", '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
         spec['out']])
    print('wrote', spec['out'])


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
