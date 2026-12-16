r"""Clipping gate: plan every shot of a film until its camera is clean, before anything is captured.

  python mind_clean.py SHOTS.json OUT_DIR [--only NAME ...]

A planned camera can still graze a wall, look through a pillar or lose the player at the very moment that matters.
Each such shot used to show up only in the review of a finished cut. This runs mind_director.py on every shot with a
list of camera variants (styles x distance, height, lens) and keeps the FIRST one that passes:
  - no clearance fail on any frame (the camera never near or inside a wall, the view never blocked), and
  - the subject (and the "other" player, if the shot names one) in frame from KEY - 0.8 s to KEY + 0.5 s.
A shot where no variant passes is reported NOT CLEAN: re-cut it (another span, another subject) instead of
shooting it anyway.

SHOTS.json:
  {"geo": "maps/DM-Codex.json", "mind": "rec/match.mind.json",             defaults for every shot
   "shots": [{"name": "hs1", "from": 193.2, "to": 194.6, "key": 193.81, "subject": "6",
              "other": "5", "styles": ["vclose", "tele"], "geo": ..., "mind": ..., "pawns": ...}, ...]}
  key      the moment the shot is for (a kill, a hit; demo seconds from mind_hits.py --align)
  subject  PlayerID without the "p" of the player the shot is about. For a kill that is usually the VICTIM: the
           camera goes where the hit lands. Check the id against the log; a swapped id gives a clean shot of the
           wrong player.
  styles   tried in order (default follow, two, static_best). two/side need "other".

Styles (the director's own, plus presets that proved themselves):
  follow / two / side / static_best   mind_director.py's styles at a few distances
  vclose     close on the subject at body height, normal lens: kills and hits seen up close
  highclose  close and high over the subject, leading its path: runs and flag carries without walls in front
  tele       one still camera far away with a long lens: a kill across a room with nothing in between
  high       further back and higher: the geography of a fight
A clean shot can still frame the player small (tele from far away): look at one still of every shot before
capturing the whole set.

Writes OUT_DIR/NAME.spec.json, .cam, .ddpath.txt, .check.json for the variant kept, and OUT_DIR/clean_report.json
(every try and why it failed; merged with an earlier report). Exit code 1 when a shot is not clean.
"""
import argparse
import json
import os
import subprocess
import sys

DIRECTOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mind_director.py')

VARIANTS = {
    'follow': [dict(dist=260, h=70, fov=80), dict(dist=220, h=60, fov=80), dict(dist=300, h=90, fov=85),
               dict(dist=200, h=50, fov=75), dict(dist=340, h=110, fov=85)],
    'two': [dict(dist=260, h=80, fov=85, max_dist=1600), dict(dist=320, h=100, fov=85, max_dist=1400),
            dict(dist=220, h=70, fov=85, max_dist=1800)],
    'side': [dict(dist=320, h=60, fov=84), dict(dist=260, h=50, fov=80), dict(dist=380, h=90, fov=84)],
    'static_best': [dict(dist=300, h=40, fov=62), dict(dist=260, h=30, fov=62), dict(dist=380, h=60, fov=70),
                    dict(dist=480, h=90, fov=75), dict(dist=220, h=20, fov=70), dict(dist=600, h=140, fov=80)],
    'vclose': [dict(dist=170, h=30, fov=60), dict(dist=220, h=50, fov=60), dict(dist=260, h=20, fov=50),
               dict(dist=150, h=70, fov=70), dict(dist=300, h=60, fov=45), dict(dist=200, h=-10, fov=60)],
    'highclose': [dict(dist=210, h=200, fov=85, lead=110), dict(dist=240, h=170, fov=85, lead=110)],
    'tele': [dict(dist=520, h=40, fov=32), dict(dist=700, h=60, fov=26), dict(dist=420, h=30, fov=40),
             dict(dist=900, h=120, fov=22), dict(dist=360, h=60, fov=45), dict(dist=620, h=160, fov=30),
             dict(dist=300, h=100, fov=55)],
    'high': [dict(dist=420, h=220, fov=85), dict(dist=520, h=300, fov=90), dict(dist=320, h=180, fov=85)],
}
BASE = {'vclose': 'follow', 'highclose': 'follow', 'high': 'follow', 'tele': 'static_best'}
BEFORE, AFTER = 0.8, 0.5          # the subject must be in frame over this window around the key


def verdict(check, key, ids):
    c = json.load(open(check))
    if c['fails']:
        return False, 'clearance fails on %d frames' % c['fails']
    for who, spans in c.get('out_of_frame', {}).items():
        if who.split()[-1] not in ids:
            continue
        for a, b in spans:
            if a < key + AFTER and b > key - BEFORE:
                return False, '%s out of frame %.2f-%.2f' % (who, a, b)
    return True, 'clean'


def plan(shot, defaults, out):
    prefix = os.path.join(out, shot['name'])
    ids = [str(shot['subject'])] + ([str(shot['other'])] if shot.get('other') else [])
    tries = []
    for style in shot.get('styles', ['follow', 'two', 'static_best']):
        if style not in VARIANTS:
            tries.append((style, None, 'unknown style'))
            continue
        if style in ('two', 'side') and not shot.get('other'):
            continue
        for v in VARIANTS[style]:
            beat = dict(v, subject=str(shot['subject']), style=BASE.get(style, style))
            beat['from'] = shot['from']
            if shot.get('other'):
                beat['other'] = str(shot['other'])
            spec = {'geo': shot.get('geo', defaults.get('geo')), 'mind': shot.get('mind', defaults.get('mind')),
                    'pawns': shot.get('pawns', defaults.get('pawns')), 'kdt': 0.1,
                    'from': shot['from'], 'to': shot['to'], 'beats': [beat]}
            json.dump(spec, open(prefix + '.spec.json', 'w'), indent=1)
            if os.path.exists(prefix + '.check.json'):
                os.remove(prefix + '.check.json')
            r = subprocess.run([sys.executable, DIRECTOR, prefix + '.spec.json', prefix], capture_output=True,
                               text=True)
            if r.returncode or not os.path.exists(prefix + '.check.json'):
                tries.append((style, v, 'no camera (%s)' % (r.stderr.strip().splitlines() or ['?'])[-1][:80]))
                continue
            ok, why = verdict(prefix + '.check.json', shot['key'], ids)
            tries.append((style, v, why))
            if ok:
                return True, tries
    return False, tries


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('shots')
    ap.add_argument('out')
    ap.add_argument('--only', nargs='*', help='plan only these shot names')
    a = ap.parse_args()

    cfg = json.load(open(a.shots))
    shots = cfg['shots'] if isinstance(cfg, dict) else cfg
    defaults = cfg if isinstance(cfg, dict) else {}
    os.makedirs(a.out, exist_ok=True)
    report, bad = {}, []
    for s in shots:
        if a.only and s['name'] not in a.only:
            continue
        ok, tries = plan(s, defaults, a.out)
        report[s['name']] = {'clean': ok, 'tries': tries}
        last = tries[-1] if tries else ('-', None, 'no style tried')
        print('%-14s %s  %s %s  %s' % (s['name'], 'CLEAN    ' if ok else 'NOT CLEAN', last[0],
                                       json.dumps(last[1]) if last[1] else '', '' if ok else last[2]), flush=True)
        if not ok:
            bad.append(s['name'])
    path = os.path.join(a.out, 'clean_report.json')
    old = json.load(open(path)) if os.path.exists(path) else {}
    old.update(report)
    json.dump(old, open(path, 'w'), indent=1)
    if bad:
        print('NOT CLEAN: %s (re-cut these; do not shoot them as they are)' % ', '.join(bad))
        sys.exit(1)


if __name__ == '__main__':
    main()
