r"""Film a staged scene in the real game: figures placed where you want them, a planned camera, a sky that can stop.

    python tools\mapgen\stage.py docs\examples\stage-face.json take.mp4 [--sound] [--width 1600 --height 900]
    python tools\mapgen\stage.py scene.json --check          # only check the scene, start nothing

The scene is a JSON file (all times in seconds, all places in the map's own units); docs/STAGE.md explains every key:

  {"map": "CTF-Face", "seconds": 12,
   "shots":   [{"at": 0, "keys": [[x, y, z,  look_x, look_y, look_z,  fov, roll], ...]},      # evenly spaced, smooth
               {"at": 6, "file": "move.shot.json"}],                                        # or a shot file
   "figures": [{"who": "Blake", "at": [x, y, z], "yaw": 0, "gun": "SniperRifle", "pose": "aim",
                "turn": {"at": 3, "seconds": 2.5, "yaw": -90, "pose": "rest"}, "back": {"at": 9, "seconds": 1.4}}],
   "sky":     {"stop": 4, "brake": 2, "restart": 10},
   "events":  [{"at": 5, "tag": "Door1"}]}

Needs DDStage.u (tools\Build-DDStage.ps1, once), ffmpeg 8 and an unlocked screen. The game's window takes the screen and
closes by itself; Esc ends the take. The recording itself is made by Film-Map.ps1 -Stage, with copies of the ini files.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import shotfile  # noqa: E402

MAX_KEYS, MAX_FIGURES, MAX_SHOTS, MAX_EVENTS = 2048, 16, 64, 32
BLACK = 2.0                              # black lead-in, the mark for the cut
# who: body, skin, face, team colour 0 red / 1 blue. Only combinations that were seen in the game.
_CMDO, _SLDR, _BLKT = ('TMale1', 'CommandoSkins.cmdo'), ('TMale2', 'SoldierSkins.sldr'), ('TMale2', 'SoldierSkins.blkt')
WHO = {'Blake': (*_CMDO, 'CommandoSkins.Blake'), 'Gorn': (*_CMDO, 'CommandoSkins.Gorn'),
       'Nikolai': (*_CMDO, 'CommandoSkins.Nikolai'), 'Brock': (*_SLDR, 'SoldierSkins.Brock'),
       'Johnson': (*_SLDR, 'SoldierSkins.Johnson'), 'Malcolm': (*_BLKT, 'SoldierSkins.Malcom'),
       'Othello': (*_BLKT, 'SoldierSkins.Othello'),
       'Anna': ('TFemale1', 'FCommandoSkins.cmdo', 'FCommandoSkins.Anna')}
# pose: animation and rate. "aim" is the firing pose, slowed until its recoil no longer twitches.
POSES = {'aim': ('StillFrRp', .04), 'rest': ('Breath1', .35), 'rest2': ('Breath2', .35), 'ready': ('Breath1L', .35)}
TEAMS = {'red': 0, 'blue': 1}
ENGINE_STEP = 360 * 4 / 65536            # the engine turns its camera in steps of 4 rotation units


def pose(p):
    """A pose name, or [animation, rate] for any other animation of the body."""
    if isinstance(p, str):
        if p not in POSES:
            raise ValueError(f'unknown pose {p!r}: use one of {", ".join(POSES)} or ["Animation", rate]')
        return POSES[p]
    name, rate = p
    if not re.fullmatch(r'\w+', name):
        raise ValueError(f'not an animation name: {name!r}')
    return name, float(rate)


def yaw_units(deg):
    return int(round(deg * 65536 / 360)) & 65535


def spline(rows, n):
    """n evenly spaced rows on a Catmull-Rom curve through the given rows (straight at both ends)."""
    if len(rows) == 1:
        return [list(rows[0]) for _ in range(n)]
    out = []
    for i in range(n):
        u = i * (len(rows) - 1) / (n - 1)
        k = min(int(u), len(rows) - 2)
        f = u - k
        b, c = rows[k], rows[k + 1]
        a = rows[k - 1] if k else [2 * x - y for x, y in zip(b, c)]
        d = rows[k + 2] if k + 2 < len(rows) else [2 * y - x for x, y in zip(b, c)]
        out.append([.5 * (2 * q + (r - p) * f + (2 * p - 5 * q + 4 * r - s) * f * f + (3 * q - p - 3 * r + s) * f ** 3)
                    for p, q, r, s in zip(a, b, c, d)])
    return out


def shot_rows(shot, seconds, kdt, base):
    """One shot as camera rows (x y z, look x y z, fov, roll), one every kdt seconds."""
    if 'file' in shot:
        src = shotfile.load(os.path.join(base, shot['file']))
        rows = [[*f['p'], *f['at'], f['fov'], f['roll']] for f in src['frames']]
        have = (len(rows) - 1) / src['fps']
        if len(rows) == 1:                                        # a still camera
            rows *= 2
        elif have < seconds - .05:
            raise ValueError(f'{shot["file"]} lasts {have:.1f} s, the shot needs {seconds:.1f} s')
        out = []
        for i in range(max(2, math.ceil(seconds / kdt - 1e-6) + 1)):
            u = min(i * kdt * src['fps'], len(rows) - 1)
            k = min(int(u), len(rows) - 2)
            out.append([a + (b - a) * (u - k) for a, b in zip(rows[k], rows[k + 1])])
        return out
    keys = []
    for k in shot['keys']:
        if len(k) not in (6, 7, 8):
            raise ValueError(f'a camera key has 6 to 8 numbers (place, look-at, fov, roll), not {len(k)}: {k}')
        keys.append([float(v) for v in k] + [90., 0.][len(k) - 6:])
    n = max(2, math.ceil(seconds / kdt - 1e-6) + 1)
    # the last key lies exactly on the shot's end; the rows are kdt apart, so the few ms after it repeat the curve's end
    fine = spline(keys, 1 + max(1, round(seconds / .01)))
    return [fine[min(round(i * kdt / seconds * (len(fine) - 1)), len(fine) - 1)] for i in range(n)]


def direction(r):
    v = [r[i + 3] - r[i] for i in range(3)]
    d = math.sqrt(sum(x * x for x in v))
    if d < 1e-6:
        raise ValueError('the camera looks at its own place')
    return [x / d for x in v]


def slow_turn(rows, kdt):
    """Seconds in which the view turns, but slower than the engine's step allows at 60 pictures a second."""
    slow = 0
    for a, b in zip(rows, rows[1:]):
        c = max(-1., min(1., sum(x * y for x, y in zip(direction(a), direction(b)))))
        rate = math.degrees(math.acos(c)) / kdt
        slow += kdt if .02 < rate < ENGINE_STEP * 60 else 0
    return slow


def plan(scene, base='.', kdt=.1):
    """The scene as lines of DDStagePath.ini, and hints. Raises ValueError with a readable reason."""
    unknown = set(scene) - {'map', 'game', 'seconds', 'shots', 'figures', 'sky', 'events', 'high_detail', 'hide_items', 'note'}
    if unknown:
        raise ValueError(f'unknown key in the scene: {", ".join(sorted(unknown))}')
    total, shots, hints = float(scene['seconds']), scene['shots'], []
    if not re.fullmatch(r"[\w\-\[\]' .()+&]+", scene['map']):
        raise ValueError(f'not a map name: {scene["map"]!r}')
    if total <= 0 or not shots or shots[0].get('at', 0) != 0:
        raise ValueError('the scene needs a length and a first shot at 0')
    at = [float(s.get('at', 0)) for s in shots] + [total]
    if any(b <= a for a, b in zip(at, at[1:])):
        raise ValueError('shots must start one after the other and before the end of the scene')
    figures, events = scene.get('figures', []), scene.get('events', [])
    for what, have, most in (('shots', shots, MAX_SHOTS), ('figures', figures, MAX_FIGURES), ('events', events, MAX_EVENTS)):
        if len(have) > most:
            raise ValueError(f'{len(have)} {what}, at most {most}')
    kdt = max(kdt, math.ceil((total + .2 * len(shots)) / (MAX_KEYS - 2 * len(shots)) * 100) / 100)
    L = ['[DDStage.DDStageConsole]', f'Map={scene["map"]}', f'KDT={kdt:g}', f'Total={total:g}', f'NS={len(shots)}',
         f'BlackSeconds={BLACK:g}', 'bHidePawns=True', f'bHideItems={bool(scene.get("hide_items", False))}']
    n = 0
    for i, s in enumerate(shots):
        rows = shot_rows(s, at[i + 1] - at[i], kdt, base)
        L += [f'ShotK[{i}]={n}', f'ShotE[{i}]={n + len(rows) - 1}', f'ShotT[{i}]={at[i]:g}']
        for r in rows:
            L += [f'P[{n}]=(X={r[0]:.2f},Y={r[1]:.2f},Z={r[2]:.2f})', f'A[{n}]=(X={r[3]:.2f},Y={r[4]:.2f},Z={r[5]:.2f})',
                  f'F[{n}]={r[6]:.3f}', f'R[{n}]={r[7]:.3f}']
            n += 1
        slow = slow_turn(rows, kdt)
        if slow > 1:
            hints.append(f'shot {i + 1}: the view turns very slowly for {slow:.1f} s. The engine turns in steps of about half a '
                         'pixel, which shows as small hitches: keep the direction fixed and move only the camera, or turn faster')
    L.append(f'N={n}')
    for i, f in enumerate(figures):
        L.append(f'G[{i}]=({figure(f, hints, i)})')
    if scene.get('sky'):
        k = scene['sky']
        stop, brake, again = float(k['stop']), float(k.get('brake', 1)), float(k.get('restart', 0))
        if brake <= 0 or (again and again < stop + brake):
            raise ValueError('sky: brake must be longer than 0 and restart after the sky has come to rest (stop + brake)')
        L += ['bSky=True', f'SkyT1={stop:g}', f'SkyD={brake:g}', f'SkyT2={again:g}']
        if 'rest' in k:
            L += ['bSkyRot=True', 'SkyRot=(Pitch=%d,Yaw=%d,Roll=%d)' % tuple(int(v) & 65535 for v in k['rest'])]
    for i, e in enumerate(events):
        if not re.fullmatch(r'\w+', e['tag']):
            raise ValueError(f'not an event tag: {e["tag"]!r}')
        L += [f'EvT[{i}]={float(e["at"]):g}', f'EvTag[{i}]={e["tag"]}']
    return L, hints


def figure(f, hints, i):
    unknown = set(f) - {'who', 'team', 'at', 'yaw', 'gun', 'pose', 'turn', 'back', 'show', 'hide'}
    if unknown:
        raise ValueError(f'figure {i + 1}: unknown key {", ".join(sorted(unknown))}')
    who = f['who']
    if isinstance(who, str):
        if who not in WHO:
            raise ValueError(f'figure {i + 1}: unknown {who!r}: use one of {", ".join(WHO)} or [body, skin, face]')
        who = WHO[who]
    body, skin, face = (w if '.' in w else 'Botpack.' + w for w in who)
    gun = f.get('gun', '')
    gun = gun if not gun or '.' in gun else 'Botpack.' + gun
    anim, rate = pose(f.get('pose', 'rest'))
    yaw = yaw_units(f.get('yaw', 0))
    team = f.get('team', 'red')
    out = dict(Body=f'"{body}"', Skin=f'"{skin}"', Face=f'"{face}"', Gun=f'"{gun}"', X=f['at'][0], Y=f['at'][1], Z=f['at'][2],
               Yaw=yaw, Team=TEAMS[team] if team in TEAMS else int(team), Anim=anim, Rate=rate, ShowT=f.get('show', 0), HideT=f.get('hide', 0))
    turn, back = f.get('turn'), f.get('back')
    if back and not turn:
        raise ValueError(f'figure {i + 1}: "back" needs a "turn" before it')
    if turn:
        a2, r2 = pose(turn.get('pose', f.get('pose', 'rest')))
        t, d = float(turn['at']), float(turn.get('seconds', 2))
        if t <= 0 or d <= 0:
            raise ValueError(f'figure {i + 1}: a turn needs a start and a length above 0')
        out.update(TurnT=t, TurnD=d, YawTo=yaw_units(turn['yaw']) if 'yaw' in turn else yaw, Anim2=a2, Rate2=r2)
        if back:
            if float(back['at']) < t + d:
                raise ValueError(f'figure {i + 1}: turns back before the turn is over')
            out.update(BackT=float(back['at']), BackD=float(back.get('seconds', 1.4)))
        if a2.startswith('Turn') or anim.startswith('Turn'):
            hints.append(f'figure {i + 1}: the Turn animations are two running steps and look like shuffling; '
                         'keep a standing pose, the body turns by itself')
    return ','.join(f'{k}={v}' for k, v in out.items())


def lead_in(text):
    """(end of the black lead-in, its length) from ffmpeg's blackdetect lines."""
    for m in re.finditer(r'black_start:([\d.]+) black_end:([\d.]+)', text):
        a, b = float(m[1]), float(m[2])
        if b - a > BLACK * .6:
            return b, b - a
    return None


def ut_root():
    r = subprocess.run(['pwsh', '-NoProfile', '-Command', f'. "{os.path.join(HERE, "..", "DDConfig.ps1")}"; $DDUT'],
                       capture_output=True, text=True, check=True)
    return r.stdout.strip().splitlines()[-1]


def fresh(path):
    """Share of pictures that differ from the one before."""
    n = int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=nb_frames', '-of', 'csv=p=0', path],
                           capture_output=True, text=True, check=True).stdout.strip())
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-i', path, '-vf', 'mpdecimate', '-an', '-f', 'null', '-'],
                       capture_output=True, text=True)
    return int(re.findall(r'frame=\s*(\d+)', r.stderr)[-1]) / n


def record(cmd, a, scene):
    """One take, cut to the scene -> a.out. Returns what went wrong with the figures."""
    r = subprocess.run(cmd, capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        sys.exit(r.stderr.strip() or 'the recording failed')
    take = re.findall(r'-> (.+\.mp4)\s*$', r.stdout, re.M)[-1].strip()
    with open(take[:-4] + '.cuts.txt', encoding='utf-8-sig') as fh:
        log = fh.read()
    if 'ForgeStage done' not in log:
        sys.exit(f'the scene did not play to its end; the take is kept: {take}')
    seen = lead_in(subprocess.run(['ffmpeg', '-hide_banner', '-i', take, '-vf', 'blackdetect=d=1:pix_th=0.04', '-an', '-f', 'null', '-'],
                                  capture_output=True, text=True).stderr)
    if not seen:
        sys.exit(f'no black lead-in found, cut it by hand: {take}')
    if abs(seen[1] - BLACK) > .4:
        print(f'WARNING: the black before the scene lasts {seen[1]:.1f} s instead of {BLACK:.0f} s (does the scene start dark?): check the start')
    enc = ['-c:a', 'aac', '-b:a', '256k'] if a.sound else ['-an']
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(a.out))) as d:
        tmp = os.path.join(d, 'cut.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{seen[0]:.4f}', '-i', take, '-t', str(scene['seconds']), '-c:v', 'libx264',
                        '-preset', 'slow', '-crf', '14', '-pix_fmt', 'yuv420p', *enc, '-movflags', '+faststart', tmp], check=True)
        os.replace(tmp, a.out)
    return re.findall(r'ForgeStage (figure \d+ (?:failed|stands on nothing).*)', log)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scene')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--sound', action='store_true', help='record the sound of the game too')
    ap.add_argument('--width', type=int, default=1600)
    ap.add_argument('--height', type=int, default=900)
    a = ap.parse_args()
    with open(a.scene, encoding='utf-8') as fh:
        scene = json.load(fh)
    try:
        lines, hints = plan(scene, os.path.dirname(os.path.abspath(a.scene)))
    except KeyError as e:
        sys.exit(f'{a.scene}: {e} is missing')
    except (ValueError, TypeError) as e:
        sys.exit(f'{a.scene}: {e}')
    for h in hints:
        print('hint:', h)
    print(f'scene ok: {scene["map"]}, {scene["seconds"]} s, {len(scene["shots"])} shots, {len(scene.get("figures", []))} figures')
    if a.check:
        return
    if not a.out:
        sys.exit('name the output file, or use --check')
    with open(os.path.join(ut_root(), 'System', 'DDStagePath.ini'), 'w', encoding='ascii') as fh:
        fh.write('\n'.join(lines) + '\n')
    cmd = ['pwsh', '-NoProfile', '-File', os.path.join(HERE, 'Film-Map.ps1'), '-Map', scene['map'], '-Stage',
           '-Seconds', str(math.ceil(float(scene['seconds']))), '-Width', str(a.width), '-Height', str(a.height)]
    cmd += ['-LowDetail'] if scene.get('high_detail') is False else []
    cmd += ['-Game', scene['game']] if scene.get('game') else []
    cmd += ['-Sound'] if a.sound else []
    for attempt in (1, 2):
        failed = record(cmd, a, scene)
        share = fresh(a.out)
        if share > .5:
            break
        # now and then the screen capture delivers only a few pictures a second and nothing reports it
        print(f'only {share:.0%} of the pictures are new' + (': recording once more' if attempt == 1 else ''))
    else:
        print('WARNING: still so few new pictures. Fine if almost nothing moves in the scene, otherwise the take is choppy: look at it')
    print(f'scene -> {a.out}')
    for f in failed:
        print('WARNING:', f)
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()
