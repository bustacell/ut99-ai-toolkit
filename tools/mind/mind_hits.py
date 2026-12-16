r"""Real headshots and real shock combos from a DDMind log (the DMG, BOOM and KILL lines).

  python mind_hits.py MIND.log [--align ALIGN.json] [--json OUT.json] [--who p4]

A kill-feed scan can't tell a headshot that took the head off from a lucky body shot, and the bot's ComboMove state
(COMBO line) is only an attempt: most attempts never detonate. The DDMind mutator logs what the game really did:
  DMG   every hit: attacker, victim, damage after the game's scaling, damage type, victim health before it, hit height
        (0 = feet, 1 = top of the collision cylinder)
  BOOM  a shock combo really detonated (an ut_ComboRing appeared): instigator and location
  KILL  killer and victim
This reads them and lists:
  headshot   a DMG of type Decapitated (the game's own headshot: 150 damage in Hardcore, the head comes off)
  body       a sniper DMG of type shot (body hit, 67 damage in Hardcore)
  combo      a BOOM, with the victims its blast hit (DMG of type jolted by the same player up to 0.15 s before
             it: the blast damage is logged first, the ring a tick later)
Each event says whether it killed (the victim's health went to 0 or a KILL line followed within 0.15 s).

--align takes the output of mind_align.py (scale, offset) and adds demo seconds ("dt") to every event, so the list
can drive a shot plan directly. Without it times are log seconds (Level.TimeSeconds, which runs at the game speed).
--who keeps only one attacker (a PlayerID like p4).
Prints a summary per attacker and the events; --json writes them.
"""
import argparse
import json
import sys

from mind_align import parse

NEAR = 0.15           # a blast hit or a kill counts for the event when it comes this soon after it


def num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def read(path):
    dmg, boom, kill = [], [], []
    seen = set()
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            r = parse(line)
            if not r:
                continue
            t = num(r.get('t'))
            if r['tag'] == 'DMG':
                dmg.append(dict(t=t, by=r.get('by', '-'), to=r.get('to', '-'), dmg=int(num(r.get('dmg'))),
                                type=r.get('type', ''), hp=int(num(r.get('hp'))), h=round(num(r.get('h')), 3)))
            elif r['tag'] == 'BOOM':
                key = (r.get('t'), r.get('id'), r.get('loc'))
                if key in seen:                      # one detonation can show up twice in the same tick
                    continue
                seen.add(key)
                loc = [num(x) for x in r.get('loc', '0,0,0').split(',')]
                boom.append(dict(t=t, by=r.get('id', '-'), loc=loc))
            elif r['tag'] == 'KILL':
                kill.append(dict(t=t, by=r.get('killer', '-'), to=r.get('victim', '-')))
    return dmg, boom, kill


def killed(d, kill):
    if d['hp'] - d['dmg'] <= 0:
        return True
    return any(k['to'] == d['to'] and 0 <= k['t'] - d['t'] <= NEAR for k in kill)


def events(dmg, boom, kill):
    out = []
    used = set()
    for b in boom:
        hits = [i for i, d in enumerate(dmg) if d['type'] == 'jolted' and d['by'] == b['by']
                and -NEAR <= d['t'] - b['t'] <= 0.05 and i not in used]   # BOOM is logged on the next tick
        used.update(hits)
        vic = {}                                   # a victim can take the blast and the beam: one entry each
        for i in hits:
            if dmg[i]['to'] == b['by']:
                continue
            v = vic.setdefault(dmg[i]['to'], dict(to=dmg[i]['to'], dmg=0, kill=False))
            v['dmg'] += dmg[i]['dmg']
            v['kill'] = v['kill'] or killed(dmg[i], kill)
        victims = list(vic.values())
        out.append(dict(t=round(b['t'], 3), kind='combo', by=b['by'], loc=b['loc'], victims=victims,
                        kill=any(v['kill'] for v in victims)))
    for d in dmg:
        if d['type'] == 'Decapitated':
            kind = 'headshot'
        elif d['type'] == 'shot':
            kind = 'body'
        else:
            continue
        out.append(dict(t=round(d['t'], 3), kind=kind, by=d['by'], to=d['to'], dmg=d['dmg'], h=d['h'],
                        kill=killed(d, kill)))
    out.sort(key=lambda e: e['t'])
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('log')
    ap.add_argument('--align', help='mind_align.py output: adds demo seconds (dt) to every event')
    ap.add_argument('--json', help='write the events here')
    ap.add_argument('--who', help='only this attacker (PlayerID, e.g. p4)')
    a = ap.parse_args()

    dmg, boom, kill = read(a.log)
    if not dmg and not boom:
        sys.exit('no DMG or BOOM lines: was the log written by a DDMind.u with the hit logger?')
    ev = events(dmg, boom, kill)
    if a.who:
        ev = [e for e in ev if e['by'] == a.who]
    if a.align:
        al = json.load(open(a.align))
        for e in ev:
            e['dt'] = round(al['scale'] * e['t'] + al['offset'], 3)

    per = {}
    for e in ev:
        s = per.setdefault(e['by'], dict(headshot=0, body=0, combo=0, combo_hits=0, kills=0))
        s[e['kind']] += 1
        s['kills'] += int(e['kill'])
        if e['kind'] == 'combo':
            s['combo_hits'] += len(e['victims'])
    print('%-6s %9s %6s %6s %11s %6s' % ('who', 'headshots', 'body', 'combos', 'combo hits', 'kills'))
    for who, s in sorted(per.items()):
        print('%-6s %9d %6d %6d %11d %6d' % (who, s['headshot'], s['body'], s['combo'], s['combo_hits'], s['kills']))
    print()
    for e in ev:
        if e['kind'] == 'body' and not e['kill']:
            continue                                  # the list shows the moments; body hits stay in the JSON
        when = 'demo %8.2f' % e['dt'] if 'dt' in e else 'log %8.2f' % e['t']
        if e['kind'] == 'combo':
            tgt = ', '.join('%s %d%s' % (v['to'], v['dmg'], ' KILL' if v['kill'] else '') for v in e['victims'])
            print('%s  combo     %-4s -> %s' % (when, e['by'], tgt or '(hit nobody)'))
        else:
            print('%s  %-8s  %-4s -> %-4s %3d  h=%.2f%s' % (when, e['kind'], e['by'], e['to'], e['dmg'], e['h'],
                                                           '  KILL' if e['kill'] else ''))
    if a.json:
        json.dump(ev, open(a.json, 'w'), indent=1)
        print('\n%d events -> %s' % (len(ev), a.json))


if __name__ == '__main__':
    main()
