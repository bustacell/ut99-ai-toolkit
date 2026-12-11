"""Plan a cinematic camera for a demo span offline: the map's real geometry (tools/blender/ut_map.py) plus the players'
exact positions (DD|FRAME pawns of an earlier capture, or the aligned mind log) give a camera path that always sees its
subjects, never touches or crosses a wall and moves smoothly. Output: ddpath keys for "ddcam mode=path" (DDCam.uc).

  python mind_director.py SPEC.json OUT_PREFIX

SPEC: {"geo": "map-geo.json", "pawns": "old_capture/frames.txt" | null, "mind": "x.mind.json",
       "from": 270.0, "to": 288.5, "kdt": 0.1,
       "beats": [{"from": 270.0, "subject": "1", "other": "2", "style": "two", "dist": 320, "h": 110, "fov": 80}, ...]}
Styles (each beat holds until the next one; the camera glides between them):
  follow  behind the subject's direction of travel, a little to the side
  two     over the subject's shoulder, both players in frame (the other one beyond the subject)
  side    profile of both players (the line between them runs across the frame)
  wide    high and far, both players small: geography
  static_best  one still camera for the whole beat (until the next beat): the vantage point that keeps every anchor
          of the beat in frame with a clear line to each, in every sampled moment (for 3D overlays that must not move)
Optional third anchor on any beat: "point": [x, y, z] (a fixed world point, e.g. a belief ghost or a hitbox to frame).
The camera keeps a clear line to it, and it is framed like the other player ("point_frame": 0.75 of the half fov).
two/side back off on their own when the pair is too far apart for the lens (up to "max_dist", default 4 x dist).
Framing of the other player and the point is a cost, not a rule: check.json "out_of_frame" (also printed) names every
span of the finished path where an anchor the beat asks for is outside the picture. Read it before shooting.
Writes OUT_PREFIX.ddpath.txt (timeline lines "t<TAB>ddpath ..." to send before the shot), OUT_PREFIX.cam (the ddcam
argument string) and OUT_PREFIX.check.json (per-frame clearance report, cam_check.py).

Method: candidate spots around the focus point every key (24 directions x 4 distances x 3 heights), hard limits
(clearance >= margin, clear lines of sight to the subject's head and body and to the other player), soft costs (view cone
blocked near the lens, style direction, distance, height, framing of both), then the cheapest smooth sequence through
all keys (Viterbi over camera motion relative to the focus), smoothed and checked again frame by frame.
"""
import json
import math
import os
import sys
from multiprocessing import Pool

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'mapgen'))
from cam_check import Geo, check_frames  # noqa: E402

AZ = np.radians(np.arange(0, 360, 15))
RS = np.array([0.75, 1.0, 1.35, 1.8, 2.4])
HS = np.array([-50.0, 0.0, 110.0])
G = {}


# ------------------------------------------------------------------ positions
def load_pawns(spec):
    """{id: (times, locs Nx3, yaws)} from DD|FRAME pawns (exact demo positions) or the mind log."""
    out = {}
    if spec.get('pawns'):
        rows = {}
        for line in open(spec['pawns']):
            kv = dict(p.split('=', 1) for p in line.strip().split('|') if '=' in p)
            t = float(kv['t'])
            for e in filter(None, kv.get('pawns', '').split(';')):
                i, loc, yaw = e.split(':')
                rows.setdefault(i, []).append((t, [float(v) for v in loc.split(',')], int(yaw)))
        for i, r in rows.items():
            out[i] = (np.array([x[0] for x in r]), np.array([x[1] for x in r]), np.array([x[2] for x in r]))
    if spec.get('mind'):
        d = json.load(open(spec['mind'], encoding='utf-8'))
        for i, ss in d['samples'].items():
            if i in out:
                continue
            out[i] = (np.array([s['t'] for s in ss]), np.array([s['loc'] for s in ss], float),
                      np.array([s.get('rot', [0])[0] * 0 for s in ss]))
    return out


def pos(P, i, ts, sigma=0.25):
    """Gaussian-smoothed position of player i at times ts (holds the last known spot outside the data)."""
    t, L, _ = P[i]
    out = []
    for x in ts:
        w = np.exp(-0.5 * ((t - x) / sigma) ** 2)
        if w.sum() < 1e-6:
            out.append(L[np.argmin(np.abs(t - x))])
        else:
            out.append((L * w[:, None]).sum(0) / w.sum())
    return np.array(out)


def beat_at(beats, t):
    b = beats[0]
    for x in beats:
        if x['from'] <= t:
            b = x
    return b


# ------------------------------------------------------------------ scoring
def score_key(job):
    """Cost of every candidate for one key; in a tight spot (no clear candidate) retry closer and lower before the
    key is left to be held from its neighbours (a held camera can look through a wall)."""
    k, F, S, O, back, b, X = job
    res = _score(job)
    for f in (0.6, 0.4):
        if np.isfinite(res[1]).any():
            break
        bb = dict(b, dist=b.get('dist', 320) * f, h=b.get('h', 110) * f)
        k_, cost, cams = _score((k, F, S, O, back, bb, X))
        res = (k, cost + 1.5, cams)                   # a closer camera than asked: a small extra cost
    return res


def frame_angle(v, fwd, side, up, half, aspect=16 / 9):
    """How far off-centre a point lies, as an angle on the horizontal fov scale: the frame is only 9/16 as tall as it
    is wide, so a player far above or below the focus (a ledge, a lift) leaves the picture long before he is half a fov
    away. Behind the lens = pi."""
    z = float(np.dot(v, fwd))
    if z <= 1e-6:
        return math.pi
    ax = math.atan2(abs(float(np.dot(v, side))), z)
    ay = math.atan2(abs(float(np.dot(v, up))), z)
    half_v = math.atan(math.tan(half) / aspect)
    return max(ax, ay * half / half_v)


def _score(job):
    """Cost of every candidate (len AZ*RS*HS) for one key; inf = impossible."""
    k, F, S, O, back, b, X = job
    geo = G['geo']
    dist, h0, fov = b.get('dist', 320), b.get('h', 110), b.get('fov', 80)
    style = b.get('style', 'follow')
    n = len(AZ) * len(RS) * len(HS)
    cost = np.full(n, np.inf)
    cams = np.zeros((n, 3))
    half = math.radians(fov) / 2
    fit = [S] + ([O] if style in ('two', 'side') and O is not None else []) + ([X] if X is not None else [])
    if len(fit) > 1:
        # every anchor must fit: the one farthest from the focus sits at most 0.7 of the half fov off centre. Anchors far
        # apart push the camera back (up to max_dist); past that, the post-plan report names the frames that lose one
        need = max(np.linalg.norm(p - F) for p in fit) / math.tan(half * 0.7)
        dist = max(dist, min(need, b.get('max_dist', 4 * dist)))
    j = 0
    for a in AZ:
        for r in RS * dist:
            for dh in HS:
                h = h0 + dh if style != 'wide' else h0 + dh * 2
                C = F + np.array([math.cos(a) * r, math.sin(a) * r, h])
                cams[j] = C
                j += 1
    for j in range(n):
        C = cams[j]
        if geo.nearest(C, cap=200) < G['margin']:
            continue
        ok = True
        for tgt in (S + [0, 0, 28], S + [0, 0, -12]):
            d = tgt - C
            L = np.linalg.norm(d)
            t, _ = geo.ray(C, d / L, L - 8)
            if t < L - 8:
                ok = False
                break
        if not ok:
            continue
        o_hidden = False
        if O is not None:                              # the other player: strongly wanted, not required
            d = O + [0, 0, 20] - C
            L = np.linalg.norm(d)
            o_hidden = geo.ray(C, d / L, L - 8)[0] < L - 8
        if X is not None:                              # the third anchor: a clear line to it, always
            d = X - C
            L = np.linalg.norm(d)
            if geo.ray(C, d / L, L - 8)[0] < L - 8:
                continue
        fwd = F - C
        fl = np.linalg.norm(fwd)
        fwd /= fl
        c = 8.0 if o_hidden else 0.0
        # the subject is always well inside the frame and never right under the lens
        vs = S - C
        hs = math.hypot(vs[0], vs[1])
        if hs < 0.55 * dist or math.atan2(-vs[2], hs) > math.radians(38):
            continue
        side = np.cross(fwd, [0, 0, 1.0])
        side /= max(np.linalg.norm(side), 1e-6)
        up = np.cross(side, fwd)
        a_s = frame_angle(vs, fwd, side, up, half)
        if a_s > half * b.get('frame', 0.6):          # frame=0.3: keep the subject in the centre strip (split view)
            continue
        c += 1.5 * a_s / half
        # view cone: a wall close to the lens fills part of the frame
        for ang in range(8):
            q = 2 * math.pi * ang / 8
            dvec = fwd + math.tan(half * 0.75) * (math.cos(q) * side + 0.56 * math.sin(q) * up)
            dvec /= np.linalg.norm(dvec)
            t, _ = geo.ray(C, dvec, fl * 0.8)
            if t < fl * 0.8:
                c += 2.5 * (1 - t / (fl * 0.8)) ** 1.5
        # direction preference
        az = math.atan2(C[1] - F[1], C[0] - F[0])
        if style == 'follow' or (style in ('two', 'side') and O is None):   # partner beyond max_pair: follow
            want = math.atan2(-back[1], -back[0]) + math.radians(b.get('swing', 25))
            c += 1.2 * (1 - math.cos(az - want))
        elif style in ('two', 'side') and O is not None:
            so = S - O
            base = math.atan2(so[1], so[0])          # from the other player through the subject: over the shoulder
            if style == 'side':
                base += math.radians(90 * (1 if b.get('swing', 1) >= 0 else -1))
            else:
                base += math.radians(b.get('swing', 28))
            c += 3.0 * (1 - math.cos(az - base))
        # framing of both players
        if O is not None and np.linalg.norm(O - C) < 0.6 * dist:
            c += 6.0                                    # the other player right in front of the lens
        if O is not None:
            for tgt in (S, O):
                v = tgt - C
                ang = frame_angle(v, fwd, side, up, half)
                if ang > half * 0.8 and style in ('two', 'side'):
                    c += 12.0                         # a two-shot without both players is (nearly) no two-shot
                if ang > half * 0.72:
                    c += 4 * (ang - half * 0.72) / half
            if style == 'two' and np.linalg.norm(S - C) > np.linalg.norm(O - C):
                c += 1.0
        if X is not None:                               # the third anchor framed like the other player
            lim = half * b.get('point_frame', 0.75)
            ang = frame_angle(X - C, fwd, side, up, half)
            if ang > lim:
                c += 4.0 + 10.0 * (ang - lim) / half
            if ang > half * 0.9:
                c += 12.0                             # (nearly) out of the picture: as bad as a two-shot without two
        c += 1.2 * abs(math.log(max(np.linalg.norm(vs), 1) / dist))
        c += 0.004 * abs(C[2] - F[2] - h0) / 10
        cost[j] = c
    return k, cost, cams


def static_pick(geo, samples, margin, dist, h0, fov):
    """One still camera for a whole window (style static_best). samples: a list of anchor lists, one per moment, each
    anchor a world point (subject, other player, third point; None skipped). The still must see every anchor of every
    moment: a clear line to its head and body, and the anchor inside the frame. Among the spots that do, the one with
    the least framing error and a distance near the beat's own. Returns (camera, look point) or (None, None)."""
    pts = [p for s in samples for p in s if p is not None]
    centre = np.mean(pts, axis=0)
    half = math.radians(fov) / 2
    best_cost, best = math.inf, (None, None)
    for a in AZ:
        for r in RS * dist:
            for dh in HS:
                C = centre + np.array([math.cos(a) * r, math.sin(a) * r, h0 + dh])
                if geo.nearest(C, cap=200) < margin:
                    continue
                fwd = centre - C
                fl = np.linalg.norm(fwd)
                fwd = fwd / fl
                side = np.cross(fwd, [0, 0, 1.0])
                side /= max(np.linalg.norm(side), 1e-6)
                up = np.cross(side, fwd)
                cost, ok = 0.0, True
                for s in samples:
                    for p in s:
                        if p is None:
                            continue
                        for tgt in (p + [0, 0, 28], p + [0, 0, -12]):
                            d = tgt - C
                            L = np.linalg.norm(d)
                            if geo.ray(C, d / L, L - 8)[0] < L - 8:
                                ok = False
                                break
                        if not ok:
                            break
                        ang = frame_angle(p - C, fwd, side, up, half)
                        if ang > half * 0.9:
                            ok = False
                            break
                        cost += (ang / half) ** 2
                    if not ok:
                        break
                if not ok:
                    continue
                cost = cost / max(len(samples), 1) + abs(math.log(fl / dist))
                if cost < best_cost:
                    best_cost, best = cost, (C, centre)
    return best


def viterbi(costs, cams, Fs, kdt, speed=260.0):
    """Cheapest path through the candidates: camera motion relative to the focus costs (orbit / zoom speed)."""
    K, n = costs.shape
    acc = costs[0].copy()
    back = np.zeros((K, n), int)
    for k in range(1, K):
        rel_prev = cams[k - 1] - Fs[k - 1]
        rel = cams[k] - Fs[k]
        d = np.linalg.norm(rel[None, :, :] - rel_prev[:, None, :], axis=2) / kdt / speed
        tr = acc[:, None] + 1.5 * d ** 2 + 0.05 * d
        back[k] = np.argmin(tr, axis=0)
        acc = tr[back[k], np.arange(n)] + costs[k]
    j = int(np.argmin(acc))
    if not np.isfinite(acc[j]):
        raise SystemExit('no clear camera through the whole span (relax margin / dist)')
    path = [j]
    for k in range(K - 1, 0, -1):
        j = back[k][j]
        path.append(j)
    return path[::-1]


def gsmooth(ts, X, sigma):
    out = []
    for x in ts:
        w = np.exp(-0.5 * ((ts - x) / sigma) ** 2)
        out.append((X * w[:, None]).sum(0) / w.sum())
    return np.array(out)


def plan_still(b, times, P, geo, margin):
    """The still camera of a static_best beat, sampled over every key that uses it (times): its own span, plus the
    pre-roll before the shot when it is the first beat."""
    start, end = min(times), max(times)
    samples = []
    for t in list(np.arange(start, end, 0.5)) + [end]:
        S = pos(P, b['subject'], [t])[0]
        O = pos(P, b['other'], [t])[0] if b.get('other') else None
        X = np.array(b['point'], float) if b.get('point') else None
        samples.append([S, O, X])
    dist, h, fov = b.get('dist', 320), b.get('h', 110), b.get('fov', 80)
    for f, dfov in ((1.0, 0), (1.6, 10), (2.4, 20)):   # two players far apart need room: back off, widen a little
        C, F = static_pick(geo, samples, margin, dist * f, h, fov + dfov)
        if C is not None:
            if f > 1:
                print(f'static_best beat at t={start}: no clear still at {dist} uu / fov {fov}; '
                      f'using {dist * f:.0f} uu / fov {fov + dfov}')
            return C, F + np.array([0, 0, b.get('off', 10)]), fov + dfov
    raise SystemExit(f"static_best beat at t={start}: no clear still camera (relax margin / dist / fov)")


def main(spec_path, prefix):
    spec = json.load(open(spec_path, encoding='utf-8'))
    geo_path = spec['geo']
    P = load_pawns(spec)
    t0, t1 = spec['from'] - 1.0, spec['to'] + 0.3
    kdt = spec.get('plan_dt', 0.2)
    ks = np.arange(t0, t1 + 1e-6, kdt)
    beats = spec['beats']
    jobs = []
    Fs, Ss = [], []
    geo = Geo(geo_path)
    margin = spec.get('margin', 56)
    still = {}                                        # static_best beat index -> (camera, look point)
    fixed = {}                                        # key index -> (camera, look point), held by the still shot
    for k, t in enumerate(ks):
        b = beat_at(beats, t)
        bi = beats.index(b)
        X = np.array(b['point'], float) if b.get('point') else None
        if b.get('style') == 'static_best':
            if bi not in still:
                still[bi] = plan_still(b, [x for x in ks if beat_at(beats, x) is b], P, geo, margin)
            fixed[k] = still[bi][:2]
        S = pos(P, b['subject'], [t])[0]
        v = pos(P, b['subject'], [t + 0.3])[0] - pos(P, b['subject'], [t - 0.3])[0]
        v[2] = 0
        back = v / np.linalg.norm(v) if np.linalg.norm(v) > 40 else np.array([1.0, 0, 0])
        O = pos(P, b['other'], [t])[0] if b.get('other') else None
        if O is not None and np.linalg.norm(O - S) > b.get('max_pair', 1600):
            O = None
        if O is not None:
            F = S * (1 - b.get('mix', 0.4)) + O * b.get('mix', 0.4)
        else:
            F = S + back * b.get('lead', 60)
        if X is not None:                             # aim between the players and the third anchor, not past it
            F = F * (1 - b.get('point_mix', 0.3)) + X * b.get('point_mix', 0.3)
        F = F + np.array([0, 0, b.get('off', 10)])
        Fs.append(F)
        Ss.append(S)
        jobs.append((k, F, S, O, back, b, X))
    with Pool(8, initializer=init, initargs=(geo_path, margin)) as pool:
        res = sorted(pool.map(score_key, jobs), key=lambda r: r[0])
    costs = np.array([r[1] for r in res])
    cams = np.array([r[2] for r in res])
    Fs = np.array(Fs)
    for k, (C_still, F_still) in fixed.items():       # a still shot: the one spot, the same look every key
        costs[k] = np.full(costs.shape[1], np.inf)
        costs[k][0] = 0.0
        cams[k][0] = C_still
        Fs[k] = F_still
    bad = [round(float(ks[k]), 2) for k in range(len(ks)) if not np.isfinite(costs[k]).any()]
    if bad:
        print('keys without any clear spot (held from neighbours):', bad[:20])
        for k in range(len(ks)):
            if not np.isfinite(costs[k]).any():
                costs[k] = np.where(np.isfinite(costs[k - 1]), 50.0, np.inf) if k else 50.0
                cams[k] = cams[k - 1] - Fs[k - 1] + Fs[k] if k else cams[k]
    for it in range(8):                               # no swing through a wall between two keys
        path = viterbi(costs, cams, Fs, kdt, spec.get('speed', 260))
        C = np.array([cams[k][j] for k, j in enumerate(path)])
        hit = []
        for k in range(1, len(C)):
            seg = C[k] - C[k - 1]
            L = float(np.linalg.norm(seg))
            if L > 1e-6 and geo.ray(C[k - 1], seg / L, L)[0] <= L:
                hit.append(k)
        if not hit:
            break
        for k in hit:
            if np.isfinite(costs[k]).sum() > 1:       # never ban a key's last usable spot
                costs[k][path[k]] = np.inf
            else:
                costs[k][path[k]] += 6.0
            costs[k - 1][path[k - 1]] += 3.0
    print('wall swings left:', len(hit))
    # dense 60 fps, smoothed (camera a little more than the look point), then pulled out of any wall again
    fps = 60
    ts = np.arange(t0, t1, 1 / fps)
    Cd = np.array([np.interp(ts, ks, C[:, a]) for a in range(3)]).T
    Fd = np.array([np.interp(ts, ks, Fs[:, a]) for a in range(3)]).T
    Cd = gsmooth(ts, Cd, spec.get('cam_smooth', 0.45))
    Fd = gsmooth(ts, Fd, spec.get('look_smooth', 0.22))
    fixed = 0
    for i in range(len(ts)):
        if geo.nearest(Cd[i], cap=120) < 32:
            d = Fd[i] - Cd[i]
            for s in np.linspace(0.05, 0.6, 12):
                q = Cd[i] + d * s
                if geo.nearest(q, cap=120) >= 40:
                    Cd[i] = q
                    fixed += 1
                    break
    # a still that had to widen its lens keeps the fov it was checked with
    fov = np.array([still[beats.index(beat_at(beats, t))][2] if beats.index(beat_at(beats, t)) in still
                    else beat_at(beats, t).get('fov', 80) for t in ts], float)
    fov = gsmooth(ts, fov[:, None], 0.4)[:, 0]
    frames = [{'p': [float(v) for v in Cd[i]], 'at': [float(v) for v in Fd[i]], 'fov': float(fov[i])}
              for i in range(len(ts))]
    rows = check_frames(geo, frames, margin=32.0, view_centre=120.0, view_cone=40.0)
    # 'inside' counts rays that leave the map: always true under an open sky (CTF-Face), so near/cross decide
    fails = [r for r in rows if set(r['bad']) - {'inside'}]
    lost = framing_report(P, beats, ts, frames)
    json.dump({'fails': len(fails), 'frames': len(rows), 'first': fails[:10], 'out_of_frame': lost},
              open(prefix + '.check.json', 'w'), indent=1, default=str)
    for who, spans in lost.items():
        print(f'{who} out of frame:', ', '.join(f'{a:.2f}-{b:.2f}' for a, b in spans))
    kd = spec.get('kdt', 0.1)
    step = int(round(kd * fps))
    lines = [f'{t0 - 0.4:.3f}\tddpath clear']
    for i in range(0, len(ts), step):
        f = frames[i]
        lines.append('{:.3f}\tddpath add p={:.1f},{:.1f},{:.1f} at={:.1f},{:.1f},{:.1f} fov={:.2f}'.format(
            t0 - 0.4, *f['p'], *f['at'], f['fov']))
    open(prefix + '.ddpath.txt', 'w').write('\n'.join(lines) + '\n')
    open(prefix + '.cam', 'w').write(f'mode=path kdt={kd} dt0={t0:.3f} rt=0')
    json.dump({'t0': t0, 'fps': fps, 'frames': frames}, open(prefix + '.path.json', 'w'))
    print(f'{len(ks)} keys, {len(lines) - 1} ddpath keys, pulled in {fixed} frames, clearance fails {len(fails)}/{len(rows)}')


def framing_report(P, beats, ts, frames):
    """Which anchor a beat asks for leaves the final picture, and when: {"subject 1": [(t_from, t_to), ...], ...}.
    The planner keeps the other player and the third point in frame by cost, not by rule (a pair too far apart for the
    lens cannot be held), so the finished path is measured frame by frame and every miss is named."""
    ids = {x for b in beats for x in (b.get('subject'), b.get('other')) if x}
    track = {i: pos(P, i, ts) for i in ids if i in P}
    miss = {}
    for i, t in enumerate(ts):
        b = beat_at(beats, t)
        f = frames[i]
        C, A = np.array(f['p']), np.array(f['at'])
        fwd = (A - C) / max(np.linalg.norm(A - C), 1e-6)
        side = np.cross(fwd, [0, 0, 1.0])
        side /= max(np.linalg.norm(side), 1e-6)
        up = np.cross(side, fwd)
        half = math.radians(f['fov']) / 2
        want = [('subject ' + b['subject'], track.get(b['subject']))]
        if b.get('other') and b.get('style', 'follow') in ('two', 'side', 'static_best'):
            O = track.get(b['other'])
            S = track.get(b['subject'])
            if O is not None and (b.get('style') == 'static_best'
                                  or np.linalg.norm(O[i] - S[i]) <= b.get('max_pair', 1600)):
                want.append(('other ' + b['other'], O))
        if b.get('point'):
            want.append(('point', np.array([b['point']] * len(ts), float)))
        for who, tr in want:
            if tr is not None and frame_angle(tr[i] - C, fwd, side, up, half) > half:
                miss.setdefault(who, []).append(float(t))
    spans = {}
    gap = 1.5 * (ts[1] - ts[0]) if len(ts) > 1 else 1.0
    for who, tt in miss.items():
        out = [[tt[0], tt[0]]]
        for t in tt[1:]:
            if t - out[-1][1] > gap:
                out.append([t, t])
            else:
                out[-1][1] = t
        spans[who] = [(round(a, 2), round(b, 2)) for a, b in out]
    return spans


def init(geo_path, margin):
    G['geo'] = Geo(geo_path)
    G['margin'] = margin


if __name__ == '__main__':
    main(*sys.argv[1:3])
