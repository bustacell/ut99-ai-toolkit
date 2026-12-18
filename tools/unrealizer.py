# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
r"""Export characters and maps of your own game install to glTF (Blender, other 3D tools) with Unrealizer.

  python tools\unrealizer.py check                      is Unrealizer there, which version, which game
  python tools\unrealizer.py list characters [--filter merc]
  python tools\unrealizer.py list maps [--filter DM-]
  python tools\unrealizer.py character MercMaleA [--preview]
  python tools\unrealizer.py map DM-Rankin [--preview]

Unrealizer (https://github.com/urpackage-org/Unrealizer, GPL-3.0) is a separate program by other authors. It is
NOT part of this toolkit and is never shipped with it: download its Windows .zip from its releases page yourself,
unpack it anywhere, and put the path of unrealizer.exe in config.json "unrealizer" (or the UNREALIZER environment
variable, or put it on PATH). This script only runs it, the way the toolkit runs Blender or the game.

What comes out (in output\unrealizer\<characters|maps>\<name>\): a .gltf + .bin with textures. Characters keep
their skeleton and every animation (UE1 vertex animation comes out as morph targets); maps carry BSP, static
meshes, terrain, lights and actor placements. These files are made from the game's own assets: keep them for
your own use, never commit or publish them.

Games: UT99 and Unreal (UE1: .u, .unr), UT2003 and UT2004 (UE2: .ukx, .ut2), UT4 (UE4 paks). The game is the one
in this toolkit's config.json. Known gap (Unrealizer 0.3.32): Unreal Gold characters patched to 227 do not
convert (its maps do). UT4 note: do not pass Unrealizer's "--ue 4.15" hint; the final UT4 build is
read correctly only by its auto-detection (this script never passes --ue, and retries with 4.16 if needed).

--preview renders a still with Blender (config.json "blender", or blender on PATH) next to the export, so you
can check the result without opening a 3D program.
"""
import argparse, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'output', 'unrealizer')
TESTED = '0.3.32'
GAMES = {  # config key -> game id
    'utRoot': 'ut99', 'unrealRoot': 'unreal', 'ut2003Root': 'ut2003', 'ut2004Root': 'ut2004', 'ut4Root': 'ut4'}
MAP_EXT = {'ut99': '.unr', 'unreal': '.unr', 'ut2003': '.ut2', 'ut2004': '.ut2'}
UE1_MESH = ('LodMesh', 'Mesh', 'SkeletalMesh')
UT4_SKIP = ('_physics', '_skeleton', 'physicsasset', '_shadow', 'physicalmaterial', '/gibs/', '_1p')


def load_config():
    p = os.path.join(ROOT, 'config.json')
    if not os.path.exists(p):
        return {}
    with open(p, encoding='utf-8-sig') as f:
        return json.load(f)


def abspath(p):
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(ROOT, p))


def find_exe(cfg):
    for p in (cfg.get('unrealizer'), os.environ.get('UNREALIZER')):
        if p:
            p = abspath(p)
            if os.path.isdir(p):
                p = os.path.join(p, 'unrealizer.exe')
            if os.path.exists(p):
                return p
    return shutil.which('unrealizer')


def find_game(cfg):
    for key, game in GAMES.items():
        if cfg.get(key):
            return game, abspath(cfg[key])
    raise SystemExit('config.json names no game folder (utRoot, unrealRoot, ut2003Root, ut2004Root or ut4Root)')


def ut4_paks(root):
    for sub in ('UnrealTournament/Content/Paks', 'Content/Paks', ''):
        p = os.path.join(root, *sub.split('/')) if sub else root
        if os.path.isdir(p) and any(f.lower().endswith('.pak') for f in os.listdir(p)):
            return p
    raise SystemExit(f'no UT4 .pak files found under {root}')


class Unrealizer:
    def __init__(self, exe):
        self.exe = exe

    def run(self, *args, check=True):
        r = subprocess.run([self.exe, *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
        if check and r.returncode:
            raise RuntimeError((r.stderr or r.stdout).strip())
        return r.stdout

    def version(self):
        m = re.search(r'(\d+\.\d+\.\d+)', self.run('--version'))
        return m.group(1) if m else '?'


def need_exe(cfg):
    exe = find_exe(cfg)
    if not exe:
        raise SystemExit('Unrealizer not found. Download the Windows .zip from '
                         'https://github.com/urpackage-org/Unrealizer/releases (a separate GPL-3.0 program, not part '
                         'of this toolkit), unpack it, and set config.json "unrealizer" to the path of unrealizer.exe.')
    return Unrealizer(exe)


# ---------- what is there ----------

def list_table(text):
    """Rows (class, name) from `unrealizer list` output."""
    rows = []
    for line in text.splitlines():
        m = re.match(r'\s*\d+\s+(\S+)\s+(\S+)\s*$', line)
        if m:
            rows.append((m.group(1), m.group(2)))
    return rows


def ut4_assets(u, paks):
    cache = os.path.join(OUT, 'ut4_assets.txt')
    if not os.path.exists(cache):
        os.makedirs(OUT, exist_ok=True)
        text = u.run('unpack', paks, '--list')
        paths = [l.split()[-1] for l in text.splitlines() if l.strip().endswith(('.uasset', '.umap'))]
        with open(cache, 'w', encoding='utf-8') as f:
            f.write('\n'.join(paths))
    with open(cache, encoding='utf-8') as f:
        return [l.strip() for l in f if l.strip()]


def characters(u, game, root):
    """[(name, package or archive path)]."""
    if game == 'ut4':
        out = []
        for p in ut4_assets(u, ut4_paks(root)):
            low = p.lower()
            if p.endswith('.uasset') and '/character/' in low and not any(s in low for s in UT4_SKIP):
                base = os.path.basename(low)[:-7]
                if base.endswith(('_3p', '_skelmesh')) or base.startswith('sk_'):
                    out.append((os.path.basename(p)[:-7], p[:-7]))
        return out
    cache = os.path.join(OUT, f'{game}_characters.json')
    if os.path.exists(cache):
        with open(cache, encoding='utf-8') as f:
            return [tuple(x) for x in json.load(f)]
    if game in ('ut2003', 'ut2004'):
        pkgs = [os.path.join(root, 'Animations', f) for f in sorted(os.listdir(os.path.join(root, 'Animations')))
                if f.lower().endswith('.ukx')]
        want = ('SkeletalMesh',)
    else:
        pkgs = [os.path.join(root, 'System', f) for f in sorted(os.listdir(os.path.join(root, 'System')))
                if f.lower().endswith('.u')]
        want = UE1_MESH
    out = []
    for p in pkgs:
        try:
            out += [(n, p) for c, n in list_table(u.run('list', p)) if c in want]
        except RuntimeError:
            pass  # a package Unrealizer cannot read is skipped, not fatal
    os.makedirs(OUT, exist_ok=True)
    with open(cache, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=0)
    return out


def maps(u, game, root):
    if game == 'ut4':
        return [(os.path.basename(p)[:-5], p[:-5]) for p in ut4_assets(u, ut4_paks(root)) if p.endswith('.umap')]
    d = os.path.join(root, 'Maps')
    return [(os.path.splitext(f)[0], os.path.join(d, f)) for f in sorted(os.listdir(d))
            if f.lower().endswith(MAP_EXT[game])]


def pick(items, name, what):
    hits = [x for x in items if x[0].lower() == name.lower()]
    if not hits:
        close = [x[0] for x in items if name.lower() in x[0].lower()][:12]
        raise SystemExit(f'no {what} named {name!r}' + (f'; did you mean: {", ".join(close)}' if close else
                                                        f'; see: python tools\\unrealizer.py list {what}s'))
    # the same name can sit in several packages (demo and retail copies): prefer the retail one, say so
    hits.sort(key=lambda x: 'demo' in os.path.basename(x[1]).lower())
    if len(hits) > 1:
        print(f'  {name} is in {len(hits)} packages; using {os.path.basename(hits[0][1])} '
              f'(others: {", ".join(os.path.basename(h[1]) for h in hits[1:])}; pick one with --package)')
    return hits[0]


# ---------- export ----------

def export(u, game, root, kind, name, src, outdir):
    os.makedirs(outdir, exist_ok=True)
    gltf = os.path.join(outdir, name + '.gltf')
    if game == 'ut4':
        paks = ut4_paks(root)
        sub = ['export-mesh'] if kind == 'character' else ['convert', '--to', 'gltf']
        args = [*sub, '--game', paks, src, '-o', gltf if kind == 'character' else outdir]
        try:
            log = u.run(*args)
        except RuntimeError as e:  # older Unrealizer builds may need the engine version spelled out
            print(f'  first try failed ({str(e).splitlines()[-1]}); retrying with --ue 4.16')
            log = u.run('--ue', '4.16', *args)
    else:
        args = ['convert', src, '--to', 'gltf', '-o', outdir]
        if kind == 'character':
            args[2:2] = ['--asset', name]
        else:
            for sub in ('Textures', 'System', 'StaticMeshes', 'Music', 'Sounds'):
                if os.path.isdir(os.path.join(root, sub)):
                    args += ['--search', os.path.join(root, sub)]
        log = u.run(*args)
    for line in log.splitlines():
        if re.search(r'vertices|triangles|placements|unresolved|output:|Exported', line):
            print('  ' + line.strip())
    if not os.path.exists(gltf):
        found = [f for f in os.listdir(outdir) if f.lower().endswith('.gltf')]
        if not found:
            raise SystemExit(f'Unrealizer wrote no .gltf into {outdir}')
        gltf = os.path.join(outdir, found[0])
    return gltf


def preview(cfg, gltf, kind):
    blender = abspath(cfg['blender']) if cfg.get('blender') else shutil.which('blender')
    if not blender or not os.path.exists(blender):
        print('  (no preview: set config.json "blender" to blender.exe)')
        return None
    png = os.path.splitext(gltf)[0] + '.preview.png'
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gltf_preview.py')
    r = subprocess.run([blender, '-b', '--factory-startup', '-P', script, '--', gltf, png, kind],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if not os.path.exists(png):
        print('  preview failed:\n' + '\n'.join(r.stdout.splitlines()[-8:] + r.stderr.splitlines()[-8:]))
        return None
    print(f'  preview: {png}')
    return png


def main(argv=None):
    ap = argparse.ArgumentParser(description='Export characters and maps of your game install to glTF with Unrealizer.')
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('check')
    p = sp.add_parser('list')
    p.add_argument('what', choices=['characters', 'maps'])
    p.add_argument('--filter', default='')
    for k in ('character', 'map'):
        p = sp.add_parser(k)
        p.add_argument('name')
        p.add_argument('--out', help=f'folder (default output\\unrealizer\\{k}s\\NAME)')
        p.add_argument('--preview', action='store_true', help='also render a still with Blender')
        if k == 'character':
            p.add_argument('--package', help='package (file name or archive path) when the name is in several')
    a = ap.parse_args(argv)
    cfg = load_config()
    game, root = find_game(cfg)
    u = need_exe(cfg)
    if a.cmd == 'check':
        v = u.version()
        print(f'Unrealizer {v} at {u.exe}' + ('' if v == TESTED else f' (this script was tested with {TESTED})'))
        print(f'game: {game} at {root}' + ('' if os.path.isdir(root) else '  (FOLDER NOT FOUND)'))
        return 0
    if a.cmd == 'list':
        items = characters(u, game, root) if a.what == 'characters' else maps(u, game, root)
        items = [x for x in items if a.filter.lower() in x[0].lower()]
        for n, src in items:
            print(f'{n:32s} {os.path.basename(src) if game != "ut4" else src}')
        print(f'{len(items)} {a.what}')
        return 0
    items = characters(u, game, root) if a.cmd == 'character' else maps(u, game, root)
    if getattr(a, 'package', None):
        items = [x for x in items if a.package.lower() in x[1].lower()]
    name, src = pick(items, a.name, a.cmd)
    outdir = a.out or os.path.join(OUT, a.cmd + 's', name)
    print(f'{a.cmd} {name} ({game}) -> {outdir}')
    try:
        gltf = export(u, game, root, a.cmd, name, src, outdir)
    except RuntimeError as e:
        last = str(e).strip().splitlines()[-1] if str(e).strip() else 'no message'
        raise SystemExit(f'Unrealizer could not convert {name} from {os.path.basename(src)}: {last}'
                         + ('\n(Unreal Gold with the OldUnreal 227 patch: its characters are not readable by '
                            'Unrealizer 0.3.32; maps are.)' if game == 'unreal' else ''))
    print(f'  glTF: {gltf}')
    if a.preview:
        preview(cfg, gltf, a.cmd)
    return 0


if __name__ == '__main__':
    sys.exit(main())
