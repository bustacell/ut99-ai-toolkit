"""Turn an aligned mind log into a timeline of in-engine overlay commands (ddmv) for Shoot-MindSequence.ps1 -Timeline.

  python mind_timeline.py SPEC.json OUT.txt

SPEC: {"mind": "x.mind.json", "from": 29.0, "to": 38.4, "paths": 1,
       "eyes": {"id": "1", "x": 0.705, "y": 0.055, "w": 0.27, "cap": "THROUGH LOQUE'S EYES"},
       "bots": [{"id": "1", "side": -1, "rise": 250, "col": "78,150,255"}, ...], "ghosts": true}
OUT: one "demo_t<TAB>command" per line. Labels: the shown decision (passes through Attacking etc. hidden, see
mind_film.Mind) and the code's own names (Enemy, LineOfSightTo(Enemy), LastSeenPos, LastSeenTime), sent only when
the text changes. Ghosts (one slot per bot): placed at the bot's LastSeenPos when it has lost sight of its enemy for
0.3 s, removed when it sees the enemy again, changes enemy or dies.
"""
import json
import math
import sys

from mind_film import Mind

STEP = 0.1
# team voice messages (OtherSound/OtherAbbrev ids of the male voice packs, Botpack\Voice*.uc)
VOICE = {2: "I've_got_the_flag", 4: "I'm_hit", 5: "Man_down", 8: 'Got_our_flag', 12: 'Enemy_flag_carrier_is_here',
         13: 'I_need_backup', 14: 'Incoming'}


def chase_odds(mind, i, en, t):
    """ChooseAttackMode (Bot.uc): hunt if dist > 600 + (FRand() * RelativeStrength - CombatStyle) * 600."""
    import math
    if en in (None, '-'):
        return None
    s, o = mind.at(i, t), mind.at(en, t)
    if 'rs' not in s:
        return None
    x = math.dist(s['loc'], o['loc']) / 600 - 1 + float(mind.bot(i)['style'])
    rs = s['rs']
    if abs(rs) < 1e-6:
        return 1.0 if x > 0 else 0.0
    return min(1, max(0, x / rs)) if rs > 0 else 1 - min(1, max(0, x / rs))


def sp(s):
    return str(s).replace(' ', '_')


# The readable tag (bot "tag": true): the code's state in plain English (FallingState / TakeHit hold the previous
# word, see mind_film.Mind), health, optionally the danger bar against the nerve line, the bot's own taunts
# (AUTOTAUNT voice ids -> TauntString of its voice pack) and the chase-or-wait dice.
PLAIN = {'Roaming': 'EXPLORING', 'Wandering': 'EXPLORING', 'Hunting': 'HUNTING', 'StakeOut': 'WAITING',
         'Retreating': 'RUNNING AWAY', 'Fallback': 'FALLING BACK', 'Charging': 'CHARGING', 'RangedAttack': 'SHOOTING',
         'TacticalMove': 'DODGING', 'Attacking': 'FIGHTING', 'Acquisition': 'SPOTTED HIM', 'VictoryDance': 'VICTORY',
         'ImpactJumping': 'JUMPING', 'Holding': 'HOLDING', 'GameEnded': 'GAME OVER'}
TAUNTS = {   # Botpack VoiceMaleOne / VoiceBoss TauntString
    'VoiceMaleOne': ['Eat that!', 'You like that?', 'Yeah!', 'Boom!', 'Burn, baby', "Let's rock!", 'Die!', 'Loser.',
                     "Nailed 'im.", 'That was nasty.', 'Nice.', 'Oh, yeah!', 'I just slaughtered that guy.', 'Sucker!',
                     'Yeehaw!', 'You suck!'],
    'VoiceBoss': ['Bow down!', 'Die, human.', 'Target lifeform eliminated.', 'You die too easily.', 'Useless.',
                  'Fear me.', 'You are inferior.', 'You are obsolete.', 'I am the alpha and the omega.', 'Run, human.',
                  'Step aside.', 'I am superior.', 'Witness my perfection.', 'Boom!', 'My house.', 'Next.',
                  'Burn, baby', 'Anyone else want some?', 'That had to hurt.', "I'm on fire"]}


def tag_cmd(mind, b, i, s, st, en, t, taunts, rolls):
    me = mind.bot(i)
    word = PLAIN.get(st, st.upper())
    parts = [f"ddmv tag id={i} name={sp(b.get('name', me['name']).upper())} word={sp(word)} code={st}",
             f"col={b.get('col', '230,236,242')} hp={int(s.get('hp', 0))} rise={b.get('rise', 60)}"]
    if b.get('danger') and 'rs' in s and en not in (None, '-'):
        thr = float(me['aggr']) + 0.2 - float(me['skill']) * 0.06
        rs = s['rs'] if math.isfinite(s['rs']) else math.copysign(9.0, s['rs'])
        rs = max(-1.5, min(1.5, rs))                 # the bar is full long before; inf would not parse in UScript
        parts.append(f"danger={rs:.2f} nerve={thr:.2f} fear={1 if int(s.get('att', 1)) == 0 else 0}")
    said = [v for v in taunts if v[0] <= t < v[0] + 2.6]
    if said:
        pack = b.get('voicepack', 'VoiceBoss' if me.get('class', '').endswith('TBossBot') else 'VoiceMaleOne')
        lines = TAUNTS.get(pack, [])
        k = int(said[-1][1])
        if k < len(lines):
            parts.append(f"say={sp(lines[k])}")
    done = [r for r in rolls if r[0] <= t < r[0] + 2.5]
    if done and st not in (done[-1][1], 'Acquisition', 'Attacking', 'FallingState'):
        done = []                                    # he has moved on (dodging, shooting): the roll is history
    if done:
        r = done[-1]
        p = chase_odds(mind, i, en, r[0])
        res = 'CHASE' if r[1] == 'Hunting' else 'WAIT'
        odds = ''
        if p is not None:
            q = p if res == 'CHASE' else 1 - p
            odds = f' ({max(1, min(9, round(q * 10)))} in 10)'
        parts.append(f"roll={sp('chase or wait? ' + res + odds)}")
    return ' '.join(parts)


def main(spec_path, out_path):
    spec = json.load(open(spec_path, encoding='utf-8'))
    mind = Mind(spec['mind'])
    t0, t1 = spec['from'], spec['to']
    cmds = [(t0 - 1, 'ddmv clear'), (t0 - 1, f"ddmv paths {spec.get('paths', 1)}")]
    if spec.get('bounds'):              # split view: labels stay inside the strip that ends up on screen
        cmds.append((t0 - 1, f"ddmv bounds x0={spec['bounds'][0]} x1={spec['bounds'][1]}"))
    e = spec.get('eyes')
    if e:
        # the eye view can start late (e.g. the moment the bot finally sees its enemy) and end early
        cmds.append((e.get('from', t0 - 1), f"ddmv eyes id={e['id']} x={e.get('x', 0.705)} y={e.get('y', 0.055)} "
                                             f"w={e.get('w', 0.27)} cap={sp(e.get('cap', ''))}"))
        if 'until' in e:
            cmds.append((e['until'], 'ddmv noeyes'))
    last = {}
    ghost = {}            # slot -> (enemy id, pos) currently shown
    lost_since = {}
    marked = {}
    ev = mind.d['events']
    raw = {b['id']: [(e['t'], e.get('to')) for e in ev if e['type'] == 'state' and e.get('id') == b['id']]
           for b in spec['bots']}
    def is_roll(e, prev):
        # ChooseAttackMode's chase-or-wait: Attacking -> Hunting/StakeOut; a bot that decides in mid-air lands in
        # the chosen state (Acquisition/Attacking -> FallingState -> StakeOut)
        if e.get('to') not in ('Hunting', 'StakeOut'):
            return False
        return e.get('from') == 'Attacking' or (e.get('from') == 'FallingState' and prev in ('Acquisition', 'Attacking'))
    rolls = {}
    for b in spec['bots']:
        if not b.get('rolls'):
            continue
        out, prev = [], None
        for e in ev:
            if e['type'] != 'state' or e.get('id') != b['id']:
                continue
            if t0 <= e['t'] <= t1 and is_roll(e, prev):
                out.append((e['t'], e['to']))
            if e.get('to') != 'FallingState':
                prev = e.get('to')
            elif e.get('from') != 'FallingState':
                prev = e.get('from')
        rolls[b['id']] = out
    voices = {b['id']: [(e['t'], e.get('vtype'), e.get('msg')) for e in ev if e['type'] == 'voice'
                        and e.get('id') == b['id']] for b in spec['bots'] if b.get('voice')}
    taunts = {b['id']: [(e['t'], e.get('msg')) for e in ev if e['type'] == 'voice' and e.get('id') == b['id']
                        and e.get('vtype') == 'AUTOTAUNT'] for b in spec['bots'] if b.get('tag')}
    n = int(round((t1 - t0) / STEP)) + 1
    times = sorted({round(t0 + k * STEP, 3) for k in range(n)}
                   | {round(t, 3) for r in rolls.values() for t, _ in r}
                   | {round(t + 0.001, 3) for r in rolls.values() for t, _ in r})
    for t in times:
        for slot, b in enumerate(spec['bots']):
            i = b['id']
            s = mind.at(i, t)
            tc, st = mind.state(i, t)
            if b.get('raw'):                 # every decision, also the pass-throughs (the dice chapter)
                past = [x for x in raw[i] if x[0] <= t]
                if past:
                    st = past[-1][1]
            en = s.get('en', '-')
            alive = st not in ('Dying',) and s.get('hp', 1) > 0
            if not alive:
                if last.get(i) != 'dead':
                    cmds.append((t, f"ddmv {'untag' if b.get('tag') else 'unlabel'} id={i}"))
                    if b.get('route'):
                        cmds.append((t, f'ddmv noroute slot={slot}'))
                    if slot in marked:
                        cmds.append((t, f'ddmv unmark slot={slot}')); marked.pop(slot)
                    last[i] = 'dead'
                if slot in ghost:
                    cmds.append((t, f'ddmv unghost slot={slot}')); ghost.pop(slot)
                continue
            me = mind.bot(i)
            pre = []
            win = b.get('personality')
            if win and win[0] <= t < win[1]:
                pre += [f"Skill~{float(me['skill']):.0f}_of_3", f"Accuracy~{float(me['acc']):.2f}",
                        f"Aggressiveness~{float(me['aggr']):.2f}", f"StrafingAbility~{float(me['strafe']):.2f}"]
            if b.get('orders'):
                pre.append(f"Orders~{s.get('ord', '')}")
            if en in (None, '-'):
                lines = '/'.join(pre + ['Enemy~None'])
            else:
                ename = mind.bot(en)['name']
                los = bool(s.get('los'))
                lines = '/'.join(pre + [f'Enemy~{ename}', f'LineOfSightTo(Enemy)~{los}'])
                if not los and 'ls' in s and b.get('lastseen', True):
                    ago = max(0.0, t - s.get('lst', t))
                    lines += f"/LastSeenPos~{s['ls'][0]},_{s['ls'][1]},_{s['ls'][2]}/LastSeenTime~{ago:.1f}_s_ago"
                if b.get('nerve') and 'rs' in s:
                    thr = float(me['aggr']) + 0.2 - float(me['skill']) * 0.06
                    att = {0: 'Fear', 1: 'Hate', 2: 'Ignore', 3: 'Friendly'}.get(int(s.get('att', 1)), '?')
                    lines += f"/RelativeStrength(Enemy)~{s['rs']:+.2f}/fear_above~{thr:.2f}/AttitudeTo(Enemy)~{att}"
            if i in rolls:
                done = [r for r in rolls[i] if r[0] <= t]
                if done:
                    hist = '_'.join('Chase' if r[1] == 'Hunting' else 'Wait' for r in done[-6:])
                    lines += f"/ChooseAttackMode()~roll_{len(done)}:_{'Chase' if done[-1][1] == 'Hunting' else 'Wait'}"
                    lines += f"/last_rolls~{hist}"
                    p = chase_odds(mind, i, en, done[-1][0])
                    if p is not None:
                        lines += f"/odds_to_chase~{round(p * 100)}%"
            if i in voices:
                said = [v for v in voices[i] if v[0] <= t < v[0] + 2.5 and v[1] == 'Other' and int(v[2]) in VOICE]
                if said:                     # two lines said in the same instant (flag + backup) both show
                    recent = [VOICE[int(v[2])] for v in said if v[0] >= said[-1][0] - 0.05]
                    lines += f"/says~{',_'.join(dict.fromkeys(recent))}"
            if b.get('weapon') and s.get('wp'):
                lines += f"/Weapon~{s['wp']}.{s.get('ws', '')}"
            if b.get('route') and abs(t / STEP - round(t / STEP)) < 1e-6:
                pts = []
                for kk in range(1, 11):
                    q = mind.at(i, t + 0.15 * kk)
                    if q['t'] < t:
                        break
                    pts.append(f"{q['loc'][0]},{q['loc'][1]},{q['loc'][2] - 38}")
                cmds.append((t, f"ddmv route slot={slot} col={b.get('col', '230,236,242')} pts={';'.join(pts)}"))
            if b.get('movetarget'):
                mt = s.get('mt')
                if s.get('mtloc') and mt and mt != '-':
                    want = (mt, tuple(s['mtloc']))
                    if marked.get(slot) != want:
                        cmds.append((t, f"ddmv mark slot={slot} p={s['mtloc'][0]},{s['mtloc'][1]},{s['mtloc'][2]} "
                                        f"text=MoveTarget_{mt} col={b.get('col', '230,236,242')}"))
                        marked[slot] = want
                elif slot in marked:
                    cmds.append((t, f'ddmv unmark slot={slot}')); marked.pop(slot)
            if b.get('tag'):
                cmd = tag_cmd(mind, b, i, s, st, en, t, taunts[i], rolls.get(i, []))
            else:
                cmd = (f"ddmv label id={i} word={st} lines={sp(lines)} side={b.get('side', 1)} "
                       f"rise={b.get('rise', 160)} col={b.get('col', '230,236,242')}")
            if last.get(i) != cmd:
                cmds.append((t, cmd)); last[i] = cmd
            if not spec.get('ghosts', True):
                continue
            # belief ghost
            if en not in (None, '-') and not s.get('los') and 'ls' in s:
                lost_since.setdefault(i, t)
                want = (en, tuple(s['ls']))
                if t - lost_since[i] >= 0.3 and ghost.get(slot) != want:
                    other = mind.at(en, s.get('lst', t))
                    yaw = round(other.get('rot', [0])[0] * 360 / 65536)
                    who, by = mind.bot(en)['name'], mind.bot(i)['name']
                    cmds.append((t, f"ddmv ghost slot={slot} id={en} p={s['ls'][0]},{s['ls'][1]},{s['ls'][2]} "
                                    f"yaw={yaw} by={i} col=255,160,50 text={who}?___where_{by}_last_saw_him"))
                    ghost[slot] = want
            else:
                lost_since.pop(i, None)
                if slot in ghost:
                    cmds.append((t, f'ddmv unghost slot={slot}')); ghost.pop(slot)
    cmds.sort(key=lambda c: c[0])
    with open(out_path, 'w', encoding='ascii', errors='replace') as f:
        for t, c in cmds:
            f.write(f'{t:.3f}\t{c}\n')
    print(len(cmds), 'commands', out_path)


if __name__ == '__main__':
    main(*sys.argv[1:3])
