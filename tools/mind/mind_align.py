"""Align a DDMind bot-mind log with the scan of a demo recorded in the same match.

  python mind_align.py MIND.log RICH.log OUT.json

MIND.log: the "MIND|..." lines of UnrealTournament.log (prefix "DDMind: " removed or not).
RICH.log: <demo>.rich.log from Scan-Demo (DEATH lines, demo seconds).
The log clock is Level.TimeSeconds, which runs at the game speed (Hardcore mode = 1.1x), the demo clock is real
seconds, and the demo starts later than the match. So demo_t = scale * log_t + offset, fitted by least squares on
the deaths both sides saw (victim ids are PlayerIDs on both sides, matched in order per victim).
Output: {scale, offset, fitKills, residualMax, bots{id: last BOT fields}, samples{id: [S fields + t]}, events[...]},
every t in demo seconds; vectors as [x, y, z]; ids without the "p".
"""
import json
import sys

VEC = {'loc', 'dest', 'enloc', 'ls'}


def parse(line):
    line = line.strip()
    if line.startswith('DDMind: '):
        line = line[8:]
    parts = line.split('|')
    if len(parts) < 3 or parts[0] != 'MIND':
        return None
    rec = {'tag': parts[1]}
    for p in parts[2:]:
        if '=' not in p:
            rec['text'] = p          # GOAL lines carry free text
            continue
        k, v = p.split('=', 1)
        rec[k] = v
    return rec


def num(v):
    try:
        return float(v)
    except ValueError:
        return v


def pid(v):
    return v[1:] if v.startswith('p') and v[1:].isdigit() else v


def main(mind_path, rich_path, out_path):
    recs = [r for r in map(parse, open(mind_path, encoding='utf-8', errors='replace')) if r]
    for r in recs:
        r['t'] = float(r['t'])
    # deaths in the demo, per victim in order
    demo_deaths = {}
    for line in open(rich_path, encoding='utf-8-sig', errors='replace'):
        if line.startswith('DEATH|'):
            kv = dict(p.split('=', 1) for p in line.strip().split('|')[1:] if '=' in p)
            demo_deaths.setdefault(kv['id'], []).append(float(kv['t']))
    log_deaths = {}
    for r in recs:
        if r['tag'] == 'KILL':
            log_deaths.setdefault(pid(r['victim']), []).append(r['t'])
    # Robust pairing: a death the scan missed (or saw twice) shifts any in-order pairing. Vote on the offset with the
    # expected scale (Hardcore 1.1x game speed) over ALL same-victim pairs, keep the pairs that agree with the winner.
    s0 = 1 / 1.1
    cands = [(lt, dt) for vid, dts in demo_deaths.items() for dt in dts for lt in log_deaths.get(vid, [])]
    if not cands:
        sys.exit('no deaths to align on')
    offs = sorted(dt - s0 * lt for lt, dt in cands)
    best = max(offs, key=lambda o: sum(1 for x in offs if abs(x - o) < 0.4))
    pairs = [(lt, dt) for lt, dt in cands if abs(dt - s0 * lt - best) < 0.6]
    if len(pairs) < 2:
        sys.exit(f'need at least 2 matched deaths, got {len(pairs)}')
    n = len(pairs)
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    scale = sum((p[0] - mx) * (p[1] - my) for p in pairs) / sxx
    offset = my - scale * mx
    resid = max(abs(scale * lt + offset - dt) for lt, dt in pairs)

    bots, samples, events = {}, {}, []
    for r in recs:
        t = round(scale * r.pop('t') + offset, 3)
        tag = r.pop('tag')
        if 'id' in r:
            r['id'] = pid(r['id'])
        for k in ('en', 'killer', 'victim', 'face', 'oo'):
            if k in r:
                r[k] = pid(r[k])
        if tag == 'BOT':
            bots[r['id']] = {k: (v if k in ('id', 'name', 'class', 'fav', 'jumpy') else num(v)) for k, v in r.items()}
            continue
        if tag == 'S':
            s = {'t': t}
            for k, v in r.items():
                if k in VEC:
                    s[k] = [int(x) for x in v.split(',')]
                elif k == 'mt' and '@' in v:
                    name, loc = v.split('@')
                    s['mt'] = name
                    s['mtloc'] = [int(x) for x in loc.split(',')]
                elif k == 'rot':
                    s['rot'] = [int(x) for x in v.split(',')]
                elif k in ('los', 'jumpy'):
                    s[k] = v == 'True'
                else:
                    s[k] = num(v) if k in ('hp', 'att', 'rs', 'lst') else v
            if 'lst' in s:
                s['lst'] = round(scale * s['lst'] + offset, 3)
            samples.setdefault(r['id'], []).append(s)
            continue
        if 'type' in r:                  # VOICE lines carry the voice message type: keep the event type intact
            r['vtype'] = r.pop('type')
        events.append({'t': t, 'type': tag.lower(), **r})
    out = {'scale': round(scale, 6), 'offset': round(offset, 3), 'fitKills': n, 'residualMax': round(resid, 3),
           'bots': bots, 'samples': samples, 'events': events}
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, separators=(',', ':'))
    print(f'scale {scale:.5f}  offset {offset:.3f} s  fit on {n} deaths  max residual {resid * 1000:.0f} ms  '
          f'{len(bots)} bots  {sum(len(v) for v in samples.values())} samples  {len(events)} events')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
