r"""Read the camera paths stored in a UT99 map and replay them the way the engine flies them.

Map makers lay cutscene paths with InterpolationPoint actors: points that share a Tag, numbered by Position, each with
a RateModifier, FovModifier, GameSpeedModifier, bEndOfPath and bSkipNextPath. A SpecialEvent in state PlayerPath
sends the player's view along them (UT's own CityIntro, UTCredits and the EOL_* ladder finales, and many custom maps).
This tool turns such a path into camera frames and into keys for the in-game flythrough capture.

  python tools\mapgen\campaths.py MAP                                  # list the paths in a map
  python tools\mapgen\campaths.py MAP --out DIR [--tag Path] [--fps 60] [--kdt 0.05] [--fov 83.6] [--seconds S]

MAP is a map name (looked up in <UT>\Maps) or a .unr path. With --out it writes into DIR:
  campaths.json           every path: its points (export order), links, who starts it, warnings
  <tag>.frames.json       the whole flight, every frame: p, at, fov, roll, t, segment, cut (a jump happened before it)
  <tag>_shotNN\           one folder per stretch between cuts, ready for Render-Flythrough.ps1 -Plan:
                          route.json, flight.keys.txt (one key every --kdt s), flight.frames.json, and
                          <tag>_shotNN.shot.json (the shared shot format, tools\shotfile.py: Blender, other tools)
A cut cannot be flown by one smooth key curve, so every shot is its own plan; cut them together in the edit.

How the engine flies a path (measured in the game: a logging mutator recorded the view every tick through a whole
CityIntro run, ~10,000 ticks; the model below reproduces every segment's position to 0.01 uu, see docs/MAPGEN.md
"Camera paths stored in a map"):
- Links: the points run InterpolationPoint.BeginPlay in the level's actor order (read from the map). Each takes as
  Prev the first point of its Tag with Position-1, as Next the first with Position+1, else the first with Position 0,
  and sets Prev.Next / Next.Prev to itself, so a later point overwrites an earlier link. That makes paths loop (the
  last point becomes Position 0's Prev) and decides which of two points on one Position is flown (reported).
- The view starts on the segment of the Position 0 point. On segment D (alpha 0..1) the position is a weighted mean
  of D.Prev, D, D.Next, D.Next.Next with UE1's spline kernel k(f) = f^4/16 - f^2/2 + 1 at f = alpha+1, alpha,
  alpha-1, alpha-2 (normalised): the curve is pulled towards the points without passing through them, from
  (9 Prev + 16 D + 9 Next)/34 to (9 D + 16 Next + 9 Next.Next)/34. Rotation (raw pitch/yaw/roll units, not wrapped:
  a yaw of -131072 means two turns) follows the same curve; pitch and yaw matched to 0.01 deg, roll to ~1.4 deg.
- Speed: d(alpha)/dt = lerp(D.RateModifier, D.Next.RateModifier, alpha) per second of game time (PhysRate 1).
  CityIntro's 46 segment start times matched to 0.01 s.
- Arriving at a point with bEndOfPath ends the flight. Arriving at a point with bSkipNextPath skips its segment:
  the view jumps (a cut) to the start of the next segment whose point is not flagged.
- FOV = base x lerp(D.FovModifier, D.Next.FovModifier, alpha). In CityIntro the base was 83.6 (92 deg at 1.1, within
  0.4 deg); where the result lies within 10 deg of the intro player's own FOV (78) UT's player code snaps the view to
  78, which this tool does not imitate.
- GameSpeedModifier is applied as game speed (lerped like the rate): the camera covers alpha per REAL second at rate x
  speed. Not measured (CityIntro keeps 1.0).
- Paths without bEndOfPath loop for ever; the tool flies one round (or --seconds). Actors along the path can end the
  run early: in CityIntro a Teleporter beside point 59 reloads the map 85 s in.
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'blender'), os.path.dirname(HERE)]

ROT = 65536.0
POINT_DEFAULTS = dict(Position=0, RateModifier=1.0, GameSpeedModifier=1.0, FovModifier=1.0, bEndOfPath=False,
                      bSkipNextPath=False)


# ------------------------------------------------------------------------------------------------------------ reading
def actor_order(pkg):
    """Export indices in the level's actor list order (the order BeginPlay and AllActors visit them), or None.

    The Level export holds, after its (empty) properties, the actor list: int32 count, int32 capacity, then one object
    reference per actor; actor 0 is always the LevelInfo."""
    import ut_map
    from ut_mesh import Reader
    levels = [e for e in pkg.exports if pkg.class_name(e) == 'Level']
    if not levels:
        return None
    e = levels[0]
    try:
        r = Reader(pkg.data, e['off'])
        ut_map.read_props(pkg, r)
        n = r.i32()
        r.i32()
        refs = [r.idx() for _ in range(n)]
    except Exception:
        return None
    if not refs or refs[0] <= 0 or pkg.class_name(pkg.exports[refs[0] - 1]) != 'LevelInfo':
        return None
    return [ref - 1 for ref in refs if ref > 0]


def read_map(map_path):
    """InterpolationPoints and PlayerPath SpecialEvents of a compiled map, in the level's actor order (export order
    when the actor list cannot be read)."""
    import ut_map
    from ut_mesh import Package, Reader
    pkg = Package(map_path)
    ut_map.load_full_imports(pkg)
    order = actor_order(pkg)
    seq = [pkg.exports[i] for i in order] if order else pkg.exports
    points, events = [], []
    for e in seq:
        cls = pkg.class_name(e)
        if cls not in ('InterpolationPoint', 'SpecialEvent') or e['size'] <= 0:
            continue
        r = Reader(pkg.data, e['off'])
        if e['flags'] & 0x02000000:          # RF_HasStack: skip the state frame
            node = r.idx()
            r.idx()
            r.raw(8)
            r.i32()
            if node != 0:
                r.idx()
        props = ut_map.read_props(pkg, r)
        if cls == 'SpecialEvent':
            if props.get('InitialState') == 'PlayerPath':
                events.append(dict(name=e['name'], tag=props.get('Tag'), path=props.get('Event')))
            continue
        p = dict(POINT_DEFAULTS)
        p.update({k: props[k] for k in POINT_DEFAULTS if k in props})
        points.append(dict(name=e['name'], tag=props.get('Tag', 'InterpolationPoint'),
                           position=int(p['Position']), loc=[float(v) for v in props.get('Location', [0, 0, 0])],
                           rot=[int(v) for v in props.get('Rotation', [0, 0, 0])], rate=float(p['RateModifier']),
                           speed=float(p['GameSpeedModifier']), fov=float(p['FovModifier']),
                           end=bool(p['bEndOfPath']), skip=bool(p['bSkipNextPath'])))
    return points, events


def link(points):
    """Prev/Next indices per point, as InterpolationPoint.BeginPlay sets them (actor order matters)."""
    n = len(points)
    prev, nxt = [None] * n, [None] * n

    def first(tag, pos):
        for j, q in enumerate(points):
            if q['tag'] == tag and q['position'] == pos:
                return j
        return None

    for i, p in enumerate(points):
        prev[i] = first(p['tag'], p['position'] - 1)
        if prev[i] is not None:
            nxt[prev[i]] = i
        nxt[i] = first(p['tag'], p['position'] + 1)
        if nxt[i] is None:
            nxt[i] = first(p['tag'], 0)
        if nxt[i] is not None:
            prev[nxt[i]] = i
    return prev, nxt


def paths(points, events, prev=None, nxt=None):
    """Group the points by Tag: {tag: dict(points=[indices by Position], start=index, warnings=[...], events=[...])}."""
    if prev is None or nxt is None:
        prev, nxt = link(points)
    out = {}
    for i, p in enumerate(points):
        out.setdefault(p['tag'], dict(points=[], warnings=[], events=[]))['points'].append(i)
    for tag, d in out.items():
        d['points'].sort(key=lambda i: points[i]['position'])
        seen = {}
        for i in d['points']:
            seen.setdefault(points[i]['position'], []).append(i)
        for pos, idx in sorted(seen.items()):
            if len(idx) > 1:
                flown = {nxt[j] for j in seen.get(pos - 1, []) if nxt[j] in idx}
                which = ', '.join(points[j]['name'] for j in idx if j in flown) or 'none of them'
                d['warnings'].append(f'Position {pos} is used by {len(idx)} points '
                                     f'({", ".join(points[j]["name"] for j in idx)}): the path flies {which}')
        starts = [i for i in range(len(points)) if points[i]['tag'] == tag and points[i]['position'] == 0]
        d['start'] = starts[-1] if starts else None     # SpecialEvent's loop keeps the last Position 0 it finds
        if d['start'] is None:
            d['warnings'].append('no point with Position 0: nothing can start this path')
        d['events'] = [ev['name'] for ev in events if ev['path'] == tag]
    return out


# ------------------------------------------------------------------------------------------------------------- flying
def splerp_kernel(f):
    """UE1's spline kernel: f^4/16 - f^2/2 + 1 (1 at 0, 0 at +-2)."""
    s = f * f
    return s * s / 16.0 - s / 2.0 + 1.0


def spline(a, b, c, d, u):
    """The engine's path curve on segment b->c: the four points weighted by the kernel at u+1, u, u-1, u-2,
    normalised (starts at (9a+16b+9c)/34, ends at (9b+16c+9d)/34)."""
    w = [splerp_kernel(u + 1), splerp_kernel(u), splerp_kernel(u - 1), splerp_kernel(u - 2)]
    s = sum(w)
    return [(w[0] * a[k] + w[1] * b[k] + w[2] * c[k] + w[3] * d[k]) / s for k in range(len(b))]


def look_dir(rot):
    pitch, yaw = rot[0] * 2 * math.pi / ROT, rot[1] * 2 * math.pi / ROT
    return [math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)]


def fly(points, prev, nxt, start, fps=60.0, fov=83.6, seconds=None, look=600.0, substeps=8):
    """Frames of the flight from the Position 0 point: one every 1/fps REAL seconds until bEndOfPath, `seconds`, or
    (for a path that loops forever) one full round. Each frame: t, p, at, fov, roll (deg), rot (raw), seg (point
    name), cut (True when the view jumped since the frame before)."""
    if start is None:
        return []

    def quad(d):
        return prev[d], d, nxt[d], (nxt[nxt[d]] if nxt[d] is not None else None)

    def sample(d, u):
        a, b, c, e = quad(d)
        P = [points[i] if i is not None else points[b] for i in (a, b, c, e)]
        loc = spline(P[0]['loc'], P[1]['loc'], P[2]['loc'], P[3]['loc'], u)
        rot = spline(P[0]['rot'], P[1]['rot'], P[2]['rot'], P[3]['rot'], u)
        f = fov * (P[1]['fov'] + (P[2]['fov'] - P[1]['fov']) * u)
        return loc, rot, f

    def rates(d, u):
        c = nxt[d] if nxt[d] is not None else d
        lerp = lambda k: points[d][k] + (points[c][k] - points[d][k]) * u  # noqa: E731
        return lerp('rate'), lerp('speed')

    tag = points[start]['tag']
    n_points = sum(1 for p in points if p['tag'] == tag)
    limit = seconds if seconds is not None else 3600.0
    step = 1.0 / fps / substeps
    frames, d, u, t, cut, arrivals = [], start, 0.0, 0.0, False, 0
    while True:
        if t >= len(frames) / fps - 1e-9:                    # a frame is due
            loc, rot, f = sample(d, u)
            dv = look_dir(rot)
            frames.append(dict(t=round(len(frames) / fps, 4), p=[round(v, 2) for v in loc],
                               at=[round(loc[k] + dv[k] * look, 2) for k in range(3)], fov=round(f, 2),
                               roll=round(rot[2] * 360.0 / ROT, 3), rot=[round(v, 1) for v in rot],
                               seg=points[d]['name'], cut=cut))
            cut = False
            if frames[-1]['t'] >= limit:
                break
        rate, speed = rates(d, u)
        if rate * speed <= 0:
            break                                            # a point with rate 0 holds the view for ever
        u += rate * speed * step
        t += step
        if u < 1.0:
            continue
        u = 0.0
        d = nxt[d]
        arrivals += 1
        if d is None or points[d]['end']:
            break                                            # bEndOfPath: the flight ends on arrival
        jumped = 0
        while points[d]['skip'] and jumped < n_points:       # bSkipNextPath: cut past this point's segment
            d, jumped = nxt[d], jumped + 1
            if d is None or points[d]['end']:
                return frames
        cut = cut or jumped > 0
        if seconds is None and arrivals >= n_points:
            break                                            # a looping path (no bEndOfPath): one round
    return frames


def shots(frames):
    """Split the frames at the cuts: [[frames], ...]."""
    out = []
    for f in frames:
        if f['cut'] or not out:
            out.append([])
        out[-1].append(f)
    return out


def keys(frames, fps, kdt):
    """Capture keys (Render-Flythrough.ps1 format) every kdt seconds of a shot. The capture assumes exactly kdt
    between keys, so a shot ends on the last whole key (less than kdt is dropped)."""
    step = max(int(round(kdt * fps)), 1)
    pick = frames[::step]
    return ['p={:.1f},{:.1f},{:.1f} at={:.1f},{:.1f},{:.1f} fov={:.2f} roll={:.2f}'.format(
        *f['p'], *f['at'], f['fov'], f['roll']) for f in pick]


# -------------------------------------------------------------------------------------------------------------- main
def find_map(name):
    if os.path.isfile(name):
        return name
    from ddconfig import UT
    p = os.path.join(UT, 'Maps', name if name.lower().endswith('.unr') else name + '.unr')
    if os.path.isfile(p):
        return p
    raise SystemExit(f'map {name} not found in {UT}\\Maps')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('map')
    ap.add_argument('--out', help='write frames and capture plans into this folder')
    ap.add_argument('--tag', help='only this path (default: every path)')
    ap.add_argument('--fps', type=float, default=60.0)
    ap.add_argument('--kdt', type=float, default=0.05, help='seconds between capture keys (the capture holds 2048)')
    ap.add_argument('--fov', type=float, default=83.6, help='base FOV the FovModifiers scale (CityIntro: 83.6)')
    ap.add_argument('--seconds', type=float, help='stop after this many seconds (paths without bEndOfPath loop)')
    a = ap.parse_args(argv)
    map_path = find_map(a.map)
    points, events = read_map(map_path)
    prev, nxt = link(points)
    groups = paths(points, events, prev, nxt)
    if not groups:
        print(f'{os.path.basename(map_path)}: no InterpolationPoint paths')
        return 0
    report = dict(map=map_path, paths={})
    for tag, g in sorted(groups.items()):
        if a.tag and tag != a.tag:
            continue
        frames = fly(points, prev, nxt, g['start'], fps=a.fps, fov=a.fov, seconds=a.seconds)
        parts = shots(frames)
        info = dict(points=[dict(points[i], prev=points[prev[i]]['name'] if prev[i] is not None else None,
                                 next=points[nxt[i]]['name'] if nxt[i] is not None else None) for i in g['points']],
                    started_by=g['events'], warnings=g['warnings'],
                    seconds=frames[-1]['t'] if frames else 0.0, shots=[round(s[-1]['t'] - s[0]['t'], 2) for s in parts])
        report['paths'][tag] = info
        print(f'{tag}: {len(g["points"])} points, started by {", ".join(g["events"]) or "nothing (no PlayerPath event)"}; '
              f'{info["seconds"]:.1f} s, {len(parts)} shot(s): ' + ', '.join(f'{s:.1f}' for s in info['shots']))
        for w in g['warnings']:
            print('  warning:', w)
        if not a.out:
            continue
        os.makedirs(a.out, exist_ok=True)
        with open(os.path.join(a.out, f'{tag}.frames.json'), 'w') as f:
            json.dump(dict(fps=a.fps, frames=frames), f)
        for n, s in enumerate(parts, 1):
            d = os.path.join(a.out, f'{tag}_shot{n:02d}')
            os.makedirs(d, exist_ok=True)
            t0 = s[0]['t']
            rel = [dict(f, t=round(f['t'] - t0, 4)) for f in s]
            # the capture holds 2048 keys: a long shot gets wider key spacing (a whole number of frames)
            kdt = max(a.kdt, math.ceil((len(rel) - 1) / 2046.0) / a.fps)
            lines = keys(rel, a.fps, kdt)
            if kdt > a.kdt:
                print(f'  {tag}_shot{n:02d}: {rel[-1]["t"]:.0f} s, keys every {kdt:.3f} s to stay within 2048')
            with open(os.path.join(d, 'flight.keys.txt'), 'w') as f:
                f.write('\n'.join(lines) + '\n')
            with open(os.path.join(d, 'flight.frames.json'), 'w') as f:
                json.dump(dict(fps=a.fps, frames=[dict(p=x['p'], at=x['at'], fov=x['fov']) for x in rel]), f)
            import shotfile
            shotfile.save(shotfile.new(rel, a.fps, game='ut99', map=os.path.splitext(os.path.basename(map_path))[0],
                                       name=f'{tag}_shot{n:02d}', source='campaths.py', start=t0),
                          os.path.join(d, f'{tag}_shot{n:02d}.shot.json'))
            with open(os.path.join(d, 'route.json'), 'w') as f:
                json.dump(dict(map=map_path, kdt=kdt, fps=a.fps, source='campaths', tag=tag, shot=n,
                               start=t0, seconds=round(s[-1]['t'] - t0, 3), keys=len(lines)), f, indent=1)
    if a.out:
        with open(os.path.join(a.out, 'campaths.json'), 'w') as f:
            json.dump(report, f, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
