"""Find candidate moments for INSIDE THE MIND shots in an aligned mind log (mind_align.py output).

  python mind_moments.py MIND.json [--bot NAME] [--top 5]

Kinds (all times in demo seconds):
  meet     a bot roaming with no enemy that acquires one within 3 s (shows the mind switching on)
  belief   a bot without line of sight whose remembered enemy spot (LastSeenPos) is far from where the enemy really
           is; best while Hunting (it chases the ghost)
  fear     attitude flips from hate to fear (Retreating / Fallback) while the enemy is close
  duel     two bots with each other as enemy, both seeing each other, 300-1400 uu apart
Prints one line per candidate: kind, t, bot, details. Pick, then film with ddcam ... pose=1.
"""
import argparse
import json
import math


def near(samples, t):
    lo, hi = 0, len(samples) - 1
    while lo < hi:
        mid = (lo + hi) // 2
        if samples[mid]['t'] < t:
            lo = mid + 1
        else:
            hi = mid
    return samples[lo]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mind')
    ap.add_argument('--bot', help='only this bot (name)')
    ap.add_argument('--top', type=int, default=5)
    a = ap.parse_args()
    d = json.load(open(a.mind, encoding='utf-8'))
    names = {i: b['name'] for i, b in d['bots'].items()}
    want = {i for i, n in names.items() if a.bot is None or n.lower() == a.bot.lower()}
    S = d['samples']
    out = {'meet': [], 'belief': [], 'fear': [], 'duel': []}
    for i in want:
        ss = S.get(i, [])
        for k, s in enumerate(ss):
            # meet: roaming, no enemy now, acquires within 3 s, no enemy in the 4 s before
            if s['st'] == 'Roaming' and s.get('en', '-') == '-' and k + 30 < len(ss) and k > 40:
                calm = all(x.get('en', '-') == '-' for x in ss[k - 40:k])
                nxt = next((x for x in ss[k:k + 30] if x.get('en', '-') != '-'), None)
                if calm and nxt and k % 5 == 0:
                    out['meet'].append((4.0, s['t'], i, f"acquires {names.get(nxt['en'], nxt['en'])} at {nxt['t']:.2f} "
                                                      f"({nxt['st']})"))
            en = s.get('en', '-')
            if en == '-' or en not in S:
                continue
            real = near(S[en], s['t'])['loc']
            if not s.get('los', True) and 'ls' in s:
                gap = math.dist(real, s['ls'])
                if 300 < gap < 2500:
                    score = gap / 500 + (2 if s['st'] == 'Hunting' else 0) - abs(s['t'] - s.get('lst', s['t'])) / 10
                    out['belief'].append((score, s['t'], i, f"{s['st']} -> ghost of {names.get(en, en)} "
                                                           f"{gap:.0f} uu off, seen {s['t'] - s.get('lst', s['t']):.1f} s ago"))
            if k and s.get('att') == 0 and ss[k - 1].get('att') == 1:
                dist = math.dist(real, s['loc'])
                out['fear'].append((2000 / max(dist, 200), s['t'], i, f"fear of {names.get(en, en)} at {dist:.0f} uu, "
                                                                      f"rs {s.get('rs', 0):.2f}, {s['st']}"))
            if s.get('los') and en in S:
                o = near(S[en], s['t'])
                dist = math.dist(real, s['loc'])
                if o.get('en') == i and o.get('los') and 300 < dist < 1400 and i < en and k % 3 == 0:
                    out['duel'].append((1 + (s['st'] != o['st']), s['t'], i,
                                        f"{names[i]} {s['st']} vs {names.get(en, en)} {o['st']} at {dist:.0f} uu"))
    # event-based kinds
    out.update({'dice': [], 'orders': [], 'fight': []})
    ev = d['events']
    for e in ev:
        i = e.get('id')
        if i not in want and e['type'] not in ('kill',):
            continue
        if e['type'] == 'combo':
            sk = float(e.get('skill', 0))
            out['dice'].append((5.0, e['t'], i, f"shock combo attempt (odds 0.3 + 0.35 x skill {sk:.0f} = "
                                               f"{min(1, 0.3 + 0.35 * sk):.0%})"))
        elif e['type'] == 'state' and e.get('to') in ('Hunting', 'StakeOut') and e.get('from') in (
                'Attacking', 'TacticalMove', 'RangedAttack', 'Charging'):
            s = near(S[i], e['t'])
            out['dice'].append((2.0 + (e['to'] == 'StakeOut'), e['t'], i,
                                f"lost sight -> {e['to']} (hunt or stake out roll), enemy {names.get(s.get('en'), '-')}"))
        elif e['type'] == 'voice':
            out['orders'].append((2.0, e['t'], i, f"voice {e.get('vtype')} {e.get('msg')}"))
        elif e['type'] == 'goal' and e.get('text', '').startswith('Ambush'):
            out['orders'].append((1.5, e['t'], i, f"debug text: {e['text']}"))
        elif e['type'] == 'orders':
            out['orders'].append((1.0, e['t'], i, f"orders {e.get('from')} -> {e.get('to')} ({e.get('oo')})"))
    # fights: continuous spans where two bots hold each other as enemy, ending in a kill between them
    kills = [e for e in ev if e['type'] == 'kill' and e.get('killer') in S and e.get('victim') in S]
    for kl in kills:
        a_, b_ = kl['killer'], kl['victim']
        if a_ not in want and b_ not in want:
            continue
        t1 = kl['t']
        t0 = t1
        while t0 > t1 - 20:
            sa, sb = near(S[a_], t0 - 0.1), near(S[b_], t0 - 0.1)
            if sa.get('en') != b_ and sb.get('en') != a_:
                break
            t0 -= 0.1
        span = t1 - t0
        if span >= 2:
            states = {x['st'] for x in S[a_] + S[b_] if t0 <= x['t'] <= t1}
            out['fight'].append((span + len(states) * 0.5, t0, a_, f"{names[a_]} kills {names[b_]}: {t0:.1f}-{t1:.1f} "
                                                                  f"({span:.1f} s, states {', '.join(sorted(states))})"))
    for kind, c in out.items():
        c.sort(key=lambda x: -x[0])
        picked = []
        for x in c:
            if all(abs(x[1] - p[1]) > 4 or x[2] != p[2] for p in picked):
                picked.append(x)
            if len(picked) >= a.top:
                break
        for sc, t, i, txt in picked:
            print(f'{kind:6} t={t:8.2f}  {names.get(i, i):9} id={i:3}  score {sc:5.2f}  {txt}')


if __name__ == '__main__':
    main()
