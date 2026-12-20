"""First-run check for the UT99 AI Toolkit: Python, packages, helper programs, the UT folder, and what to run next.

    python tools/start.py                            check everything and look for UT99 on this PC
    python tools/start.py --game DIR --player NICK   store the UT folder and your nickname in config.json

Without options it only reads. --game and --player write config.json in this folder (an existing one is copied to
config.json.bak first; other keys are kept) and nothing else. setup/Setup.ps1, which the frag movies need, keeps
these values. The /start skill runs this script; it also works on its own. Standard library only.
"""
import argparse
import importlib.util
import json
import os
import shutil
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config.json'
MIN_PYTHON = (3, 10)
MARKERS = ['System/UnrealTournament.exe', 'System64/UnrealTournament.exe']
HINTS = ('unreal', 'ut99', 'ut-99', 'goty')
# import name -> (pip name, what needs it)
PACKAGES = {'numpy': ('numpy', 'everything'), 'PIL': ('Pillow', 'everything'), 'shapely': ('shapely', 'the map atlas')}
# program -> what needs it
PROGRAMS = {'pwsh': 'frag movies and map builds (PowerShell 7)', 'ffmpeg': 'frag movies and bot films'}


def is_game(path):
    return any((Path(path) / m).is_file() for m in MARKERS)


def search_bases():
    drives = [Path(f'{d}:/') for d in string.ascii_uppercase[2:] if os.path.isdir(f'{d}:\\')] if os.name == 'nt' else [Path('/')]
    for d in drives:
        yield d
        for sub in ('Games', 'GOG Games', 'Program Files', 'Program Files (x86)', 'GOG Galaxy/Games',
                    'Program Files (x86)/GOG Galaxy/Games', 'Program Files (x86)/Steam/steamapps/common',
                    'Program Files/Steam/steamapps/common', 'SteamLibrary/steamapps/common'):
            yield d / sub
    yield Path.home() / 'Games'


def subdirs(path):
    try:
        return [Path(e.path) for e in os.scandir(path) if e.is_dir()]
    except OSError:
        return []


def find(bases=None):
    """UT99 folders: game-like names in the usual places, plus one level below them."""
    hits = []
    for base in bases if bases is not None else search_bases():
        for d in subdirs(base):
            if not any(h in d.name.lower() for h in HINTS):
                continue
            for c in [d] + subdirs(d):
                if is_game(c) and c.resolve() not in hits:
                    hits.append(c.resolve())
    return hits


def load_config():
    if not CONFIG.exists():
        return None
    return json.loads(CONFIG.read_text(encoding='utf-8-sig'))


def config_path(cfg, key):
    value = (cfg or {}).get(key)
    if not value:
        return None
    return value if os.path.isabs(value) else os.path.normpath(os.path.join(ROOT, value))


def write_config(changes):
    cfg = {'player': 'YourNick', 'demoDirs': []}
    if CONFIG.exists():
        shutil.copyfile(CONFIG, CONFIG.with_name('config.json.bak'))
        cfg = load_config()
    cfg.update(changes)
    CONFIG.write_text(json.dumps(cfg, indent=2) + '\n', encoding='utf-8')


def count_demos(cfg, game):
    dirs = [config_path({'d': d}, 'd') for d in (cfg or {}).get('demoDirs', [])] + [os.path.join(game, 'Demos')]
    seen, n = set(), 0
    for d in dirs:
        if d and os.path.isdir(d) and os.path.normcase(d) not in seen:
            seen.add(os.path.normcase(d))
            n += sum(1 for f in os.listdir(d) if f.lower().endswith('.dem'))
    return n


def line(state, text, fix=None):
    print(f'  [{state}] {text}')
    if fix:
        print(f'        {fix}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--game', help='UT99 folder (the one with System, Maps and Textures)')
    ap.add_argument('--player', help='your nickname exactly as it appears in the kill feed')
    ap.add_argument('--force', action='store_true', help='store the folder even if it does not look like UT99')
    a = ap.parse_args(argv)

    changes = {}
    if a.game:
        if not is_game(a.game) and not a.force:
            sys.exit(f'{a.game} does not look like a UT99 folder (expected {MARKERS[0]}). '
                     'Check the path, or add --force.')
        changes['utRoot'] = str(Path(a.game).resolve())
    if a.player:
        changes['player'] = a.player
    if changes:
        write_config(changes)
        print(f'config.json updated: {", ".join(changes)}\n')

    print('UT99 AI Toolkit: first-run check\n')
    ok = sys.version_info >= MIN_PYTHON
    line('ok' if ok else 'old', f'Python {sys.version.split()[0]}',
         None if ok else 'Python 3.10 or newer is needed: winget install Python.Python.3.12')
    gone = [pip for mod, (pip, _) in PACKAGES.items() if importlib.util.find_spec(mod) is None]
    line('ok' if not gone else 'missing', 'packages: ' + (', '.join(gone) or 'numpy, Pillow, shapely'),
         None if not gone else 'python -m pip install ' + ' '.join(gone))
    for prog, need in PROGRAMS.items():
        line('ok' if shutil.which(prog) else 'later', f'{prog}' + ('' if shutil.which(prog) else f': needed for {need}'))

    cfg = load_config()
    line('ok' if cfg else 'not yet', 'config.json')
    game = config_path(cfg, 'utRoot')
    if game and is_game(game):
        line('ok', f'UT99: {game}')
    else:
        hits = find()
        bad = f' (config.json says {cfg["utRoot"]})' if cfg and cfg.get('utRoot') else ''
        game = None
        if hits:
            line('found', f'UT99: {hits[0]}' + (f' (and {len(hits) - 1} more)' if len(hits) > 1 else '') + bad,
                 f'python tools/start.py --game "{hits[0]}" --player YourNick')
        else:
            line('not found', 'UT99' + bad,
                 'python tools/start.py --game "<folder>" --player YourNick   (the folder with System, Maps and Textures)')
    nick = (cfg or {}).get('player')
    if nick and nick != 'YourNick':
        line('ok', f'nickname: {nick}')
    else:
        line('not yet', 'nickname: only needed to find your own moments in demos (--player)')
    if game:
        n = count_demos(cfg, game)
        line('ok' if n else 'none', f'{n} demos (.dem) found' if n else 'no demos found: frag movies need recorded demos, /bot-film does not')
    obs = config_path(cfg, 'obsDir')
    line('ok' if obs and os.path.isdir(obs) else 'later',
         'frag-movie setup done (OBS profile, helper package)' if obs and os.path.isdir(obs)
         else 'frag-movie setup: run setup/Setup.ps1 when you want frag movies (it changes your UT install, see README)')

    print('\nNext:')
    if gone or not game:
        print('  fix the lines above, then run this check again')
    else:
        print('  python tools/mapatlas/map_atlas.py CTF-Face --paths   floor plan of a stock map (only reads your install)')
        print('  in Claude Code: /frag-movie   /mapgen   /map-atlas   /bot-film   /blender-studio   /ut-mod')
    print('  START-HERE.md has prompts to try')
    return 0


if __name__ == '__main__':
    sys.exit(main())
