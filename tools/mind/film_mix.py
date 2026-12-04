"""Whole-film sound mix for a narrated film made of parts (cold open, chapters, finale): dialog, music, game sound and
designed effects on separate buses, mixed once, sample-accurately, then mastered with one linear gain and a true-peak
limiter. Nothing here is dynamic in the way a compressor on the master is (no pumping): ducking is a pre-computed
envelope from the narration timeline.

  python film_mix.py PLAN.json OUT.wav

PLAN.json:
{"narration_dir": "...", "music_dir": "...", "dur": 412.3,
 "parts": [{"at": 0.0, "dur": 46.0,
            "game": "intro_game.wav", "fx": "intro_fx.wav",           # optional stems (48 kHz stereo wav)
            "narration": [["00_01a", 5.6], ...],                       # line id, time within the part
            "music": [{"track": "Uttitle", "src": 20.0, "at": 5.0, "until": 46.0, "fin": 0.05, "fout": 1.6, "db": 0}],
            "game_full": [[0, 5.2]]}, ...],                            # spans where the game sound leads (action)
 "levels": {"voice": -17, "music": -21, "music_duck": -8, "game": -25, "game_full": 6, "game_duck": -5, "fx": 0,
            "master": -14, "ceiling": -1.0}}

Levels are LUFS targets per element (each narration line, each music cue, each part's game stem), so every chapter
sits at the same place; duck depths and the full-game boost are in dB. Music cues may start before their part (in the
black gap before it) and run past it; "at"/"until" are part-relative.
"""
import json
import os
import sys

import numpy as np
from scipy import ndimage, signal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mind_sound as S  # noqa: E402

SR = S.SR
VOICE_CHAIN = ('highpass=f=75:poles=2,'
               'deesser=i=0.3:m=0.5:f=0.5,'
               'acompressor=threshold=-24dB:ratio=2.2:attack=6:release=110:knee=4,'
               'equalizer=f=190:t=q:w=1.0:g=-1.5,equalizer=f=3400:t=q:w=1.3:g=1.2')
LEVELS = {'voice': -17.0, 'music': -21.0, 'music_duck': -8.0, 'game': -25.0, 'game_full': 6.0, 'game_duck': -5.0,
          'fx': 0.0, 'master': -14.0, 'ceiling': -1.0}


def to_lufs(x, target):
    lv = S.lufs(x)
    return x * S.db(target - lv) if lv > -69 else x


def voice_line(path, target):
    x = S.ffilter(S.load(path), VOICE_CHAIN)
    return to_lufs(x, target)


def music_cue(path, src, dur, fin, fout, target, gain_db=0.0, _cache={}):
    if path not in _cache:
        _cache[path] = S.load(path)
    a = _cache[path]
    i0 = int(round(src * SR))
    x = a[max(i0, 0):max(i0, 0) + int(round(dur * SR))].copy()
    if len(x) < int(round(dur * SR)):
        x = np.concatenate([x, np.zeros((int(round(dur * SR)) - len(x), 2), np.float32)])
    x = to_lufs(x, target) * S.db(gain_db)
    return S.fade(x, fin, fout)


def place(buf, at, x, g=1.0):
    i = int(round(at * SR))
    j0 = max(0, -i)
    m = min(len(x), len(buf) - i)
    if m > j0:
        buf[i + j0:i + m] += x[j0:m] * g


def activity(voice, look=0.18, bridge=0.9):
    """Where the narration speaks (bool per sample): 20 ms RMS above -45 dBFS, gaps under `bridge` s closed (no dips
    between sentences), opened `look` s early so the duck is down when the first word lands."""
    hop = SR // 100                                        # decide at 100 Hz (a closing at audio rate takes minutes)
    n = len(voice)
    nf = -(-n // hop)
    m = np.zeros(nf * hop, np.float32)
    m[:n] = voice.mean(1) ** 2
    r = np.sqrt(ndimage.uniform_filter1d(m.reshape(-1, hop).mean(1), 2))
    act = r > S.db(-45)
    b = max(1, int(bridge * 100))
    act = ndimage.minimum_filter1d(ndimage.maximum_filter1d(act.astype(np.uint8), b), b).astype(bool)
    sh = int(look * 100)
    act = np.maximum(act, np.concatenate([act[sh:], np.zeros(sh, bool)]))
    return np.repeat(act, hop)[:n]


def envelope(mask, depth_db, attack=0.3, release=0.9, rate=100):
    """Gain curve (N, 1): depth_db where mask, 0 dB elsewhere. The ramp toward depth runs `attack` s BEFORE a masked
    span (full depth when it starts), the way back `release` s after it; S-shaped in dB, no pumping."""
    hop = SR // rate
    nfr = -(-len(mask) // hop)
    m = np.zeros(nfr * hop, bool)
    m[:len(mask)] = mask
    m = m.reshape(-1, hop).any(1)
    big = 10 ** 9
    nxt = np.full(nfr, big, np.int64)
    prv = np.full(nfr, big, np.int64)
    last = None
    for i in range(nfr - 1, -1, -1):
        if m[i]:
            last = i
        if last is not None:
            nxt[i] = last - i
    last = None
    for i in range(nfr):
        if m[i]:
            last = i
        if last is not None:
            prv[i] = i - last
    k = np.maximum(np.clip(1 - nxt / (attack * rate), 0, 1), np.clip(1 - prv / (release * rate), 0, 1))
    k = k * k * (3 - 2 * k)
    g = np.repeat((depth_db * k).astype(np.float32), hop)
    g = ndimage.uniform_filter1d(g, 2 * hop)[:len(mask)]
    return S.db(g)[:, None]


def spans(n, ranges):
    m = np.zeros(n, bool)
    for a, b in ranges:
        m[int(a * SR):int(b * SR)] = True
    return m


def limiter(x, ceiling_db=-1.0, look=0.005, release_db_s=30.0):
    """True-peak lookahead limiter: per-sample peak from 4x oversampling, gain = min over the lookahead window, an
    attack ramp over the window, and a release that recovers at most release_db_s dB per second (vectorised: the
    largest curve under the wanted gain whose rise is slope-limited is a running minimum of g - n*rate, + n*rate)."""
    up = signal.resample_poly(x, 4, 1, axis=0)
    pk = np.abs(up).max(1)[:len(x) * 4].reshape(-1, 4).max(1)
    c = S.db(ceiling_db)
    g = np.minimum(1.0, c / np.maximum(pk, 1e-9))
    L = int(look * SR)
    g = ndimage.minimum_filter1d(g, 2 * L + 1)
    gdb = 20 * np.log10(np.maximum(g, 1e-6)).astype(np.float64)
    rate = release_db_s / SR
    k = np.arange(len(gdb), dtype=np.float64) * rate
    gdb = np.minimum.accumulate(gdb - k) + k
    gdb = ndimage.minimum_filter1d(gdb, 2 * L + 1)          # never above the wanted gain after smoothing
    gdb = ndimage.uniform_filter1d(gdb, L)                   # attack ramp (lookahead window)
    return (x * (10 ** (gdb / 20))[:, None]).astype(np.float32)


def check_narration(plan, min_gap):
    """One narrator never talks over himself: every line must end (its spoken part, trailing silence ignored) at least
    min_gap s before the next one starts, across part borders too. Raises with the offending lines."""
    spans = []
    for p in plan['parts']:
        for lid, t in p.get('narration', []):
            x = S.load(os.path.join(plan['narration_dir'], lid + '.wav'))
            loud = np.nonzero(np.abs(x).max(axis=1) > 10 ** (-45 / 20))[0]
            end = (loud[-1] + 1) / SR if len(loud) else 0.0
            spans.append((p['at'] + t, p['at'] + t + end, lid))
    spans.sort()
    bad = [f'{a[2]} ends {a[1]:.2f} s, {b[2]} starts {b[0]:.2f} s'
           for a, b in zip(spans, spans[1:]) if b[0] < a[1] + min_gap]
    if bad:
        raise ValueError('narration overlaps / too tight (min gap %.2f s):\n  ' % min_gap + '\n  '.join(bad))


def mix(plan):
    L = dict(LEVELS, **plan.get('levels', {}))
    n = int(round(plan['dur'] * SR)) + SR
    voice, music, game, fx = (np.zeros((n, 2), np.float32) for _ in range(4))
    gfull = np.zeros(n, bool)
    report = []
    check_narration(plan, plan.get('min_gap', 0.5))
    for p in plan['parts']:
        at = p['at']
        for lid, t in p.get('narration', []):
            place(voice, at + t, voice_line(os.path.join(plan['narration_dir'], lid + '.wav'), L['voice']))
        for c in p.get('music', []):
            src_path = os.path.join(plan['music_dir'], c['track'] + '.wav')
            dur = c['until'] - c['at']
            place(music, at + c['at'], music_cue(src_path, c['src'], dur, c.get('fin', 1.0), c.get('fout', 1.5),
                                                 c.get('lufs', L['music']), c.get('db', 0.0)))
        if p.get('game'):
            g = S.load(p['game'])
            lv = S.lufs(g)
            g = to_lufs(g, p.get('game_lufs', L['game']))
            report.append((p.get('name', '?'), 'game', round(lv, 1)))
            place(game, at, g)
        if p.get('fx'):
            place(fx, at, S.load(p['fx']) * S.db(L['fx'] + p.get('fx_db', 0.0)))
        for a, b in p.get('game_full', []):
            gfull[int((at + a) * SR):int((at + b) * SR)] = True
    act = activity(voice)
    music_g = envelope(act, L['music_duck'])
    full = envelope(gfull & ~act, L['game_full'], 0.05, 0.3)       # a boost: envelope of a positive depth
    game_g = envelope(act, L['game_duck']) * full
    bus = voice + music * music_g + game * game_g + fx
    stems = {'voice': voice, 'music': music * music_g, 'game': game * game_g, 'fx': fx}
    g = L['master'] - S.lufs(bus)
    bus *= S.db(g)
    out = limiter(bus, L['ceiling'] - 0.2)
    for _ in range(3):                                      # the limiter costs a little loudness: top it up
        d = L['master'] - S.lufs(out)
        if abs(d) < 0.15:
            break
        bus *= S.db(d)
        out = limiter(bus, L['ceiling'] - 0.2)
    return out[:int(round(plan['dur'] * SR))], stems, report


def main():
    plan = json.load(open(sys.argv[1], encoding='utf-8'))
    out, stems, report = mix(plan)
    S.write_wav(sys.argv[2], out)
    print('wrote', sys.argv[2], f'{len(out) / SR:.2f} s', 'LUFS', round(S.lufs(out), 2),
          'TP dBFS', round(20 * np.log10(S.true_peak(out) + 1e-9), 2))
    for r in report:
        print(*r)


if __name__ == '__main__':
    main()
