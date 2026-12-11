r"""Map doctor: find out why a UT99 map shows black textures, fails to load or clashes with other packages.

A map file does not contain most of what it shows. It names every texture, sound, music and class it uses by
package + group + name ("Starship.Wall.sswall04") and UT looks those up when the map loads. Things go wrong when
  - a package is missing                    -> UT refuses the map ("Can't find file for package ...") or, for
                                               some, shows the default texture (the black/checker look),
  - a package is there in another version   -> the version found first lacks objects the map wants ("Failed to
                                               find object Texture X.Y"), or online play fails with a version
                                               mismatch,
  - several versions of a package exist     -> which one loads depends on the folder order, not on the map.
This reads the map's import table, opens every package it needs (System, Maps, Textures, Sounds, Music, then the
download cache) and checks each imported object, in the version UT would load and in every other copy found.
It also counts the map surfaces that use each missing texture, so "black textures" become a list of names.

  python tools\mapatlas\map_doctor.py CTF-Face [CTF-Other ...] [--ut C:\UnrealTournament] [--json report.json]
  python tools\mapatlas\map_doctor.py --all-maps [--json report.json]       every map in Maps\ and the cache
  --search DIR (repeatable): other UT installs or folders to look in for a missing package or a fitting version.

Only reads files. Exit code 1 = at least one map has a missing package or object.
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import unrpkg  # noqa: E402

TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
INTRINSIC_PKGS = ('core', 'engine')


def ut_root_default():
    try:
        import ddconfig  # noqa: F401
        return ddconfig.UT
    except Exception:
        return r'C:\UnrealTournament'


class Doctor:
    def __init__(self, install, extra_dirs=()):
        self.install = install
        self.paths_cache = {}
        self.extra = defaultdict(list)  # name -> [path]
        for d in extra_dirs:
            for root, _, files in os.walk(d):
                for fn in files:
                    base, ext = os.path.splitext(fn)
                    if ext.lower() in unrpkg.PKG_EXTS + ('.uxx',):
                        self.extra[base.lower()].append(os.path.join(root, fn))

    def exports_of(self, path):
        if path not in self.paths_cache:
            try:
                self.paths_cache[path] = unrpkg.export_paths(unrpkg.open_package(path))
            except Exception as ex:  # a broken or odd file: note it, keep going
                self.paths_cache[path] = {'__error__': str(ex)}
        return self.paths_cache[path]

    def check(self, map_path):
        pkg = unrpkg.open_package(map_path)
        imports = unrpkg.read_imports(pkg)
        wanted = defaultdict(list)  # package -> [(path inside package, class)]
        for i, (_, cname, outer, oname) in enumerate(imports):
            if cname == 'Package':
                continue
            chain = unrpkg.import_chain(imports, i)
            if len(chain) < 2:
                continue
            if cname == 'Class' and chain[0].lower() in INTRINSIC_PKGS:
                continue  # Core/Engine classes built into the executable (Model, Polys, Level, ...) have no export
            wanted[chain[0]].append(('.'.join(chain[1:]), cname))

        use = surface_use(pkg, imports)
        report = dict(map=os.path.basename(map_path), guid=unrpkg.package_guid(map_path), packages=[],
                      own_textures=sum(1 for e in pkg.exports if pkg.class_name(e) == 'Texture'))
        for name in sorted(wanted, key=str.lower):
            objs = wanted[name]
            cands = self.install.candidates(name)
            entry = dict(package=name, objects=len(objs), status='ok', copies=[], missing=[])
            worst, lists = [], []
            for path, where in cands:
                ex = self.exports_of(path)
                miss = [f'{c} {name}.{o}' for o, c in objs if o.lower() not in ex]
                lists.append(miss)
                entry['copies'].append(dict(where=where, path=path, guid=unrpkg.package_guid(path),
                                            missing=len(miss)))
                if len(miss) > len(worst):
                    worst = miss
            if not cands:
                entry['status'] = 'MISSING PACKAGE'
                entry['missing'] = [f'{c} {name}.{o}' for o, c in objs]
            elif worst:
                good = [c for c in entry['copies'] if c['missing'] == 0]
                entry['missing'] = worst
                if good:
                    # Which copy loads is not the map's choice: online the server's version (by GUID), offline
                    # the first one found. So this names the conflict, not a winner.
                    entry['status'] = 'VERSION CONFLICT'
                    bad = [c for c in entry['copies'] if c['missing']]
                    entry['fix'] = (f"{len(good)} of {len(cands)} copies have everything ({good[0]['where']}); "
                                    f"{', '.join(c['where'] for c in bad)} lack(s) objects this map uses")
                else:
                    entry['status'] = 'MISSING OBJECTS'
                    entry['missing'] = min(lists, key=len)  # what even the most complete copy lacks
            elif len(cands) > 1:
                entry['status'] = 'ok (several versions)'
            tex_missing = [m.split(' ', 1)[1] for m in entry['missing'] if m.startswith('Texture ')]
            entry['black_surfaces'] = sum(use.get(t.lower(), 0) for t in tex_missing)
            if entry['missing'] and self.extra.get(name.lower()):
                hits = []
                for p in self.extra[name.lower()]:
                    ex = self.exports_of(p)
                    if all(o.lower() in ex for o, _ in objs):
                        hits.append(p)
                if hits:
                    entry['found_elsewhere'] = hits
            report['packages'].append(entry)
        report['problems'] = sum(1 for e in report['packages'] if not e['status'].startswith('ok'))
        return report


def surface_use(pkg, imports):
    """{'package.group.name' lower: number of visible BSP surfaces using that texture}."""
    try:
        sys.path.insert(0, os.path.join(TOOLS, 'blender'))
        from ut_map import read_model
        models = [e for e in pkg.exports if pkg.class_name(e) == 'Model']
        level = max(models, key=lambda e: e['size'])
        _, _, nodes, surfs, _ = read_model(pkg, level)
    except Exception:
        return {}
    used = Counter()
    seen = set()
    for _, i_surf, n in nodes:
        if n < 3 or i_surf in seen:
            continue
        seen.add(i_surf)
        tex, flags = surfs[i_surf][0], surfs[i_surf][1]
        if tex < 0 and not flags & 0x1:
            used['.'.join(unrpkg.import_chain(imports, -tex - 1)).lower()] += 1
    return used


def print_report(rep):
    print(f"\n=== {rep['map']}  (GUID {rep['guid']}, {rep['own_textures']} textures inside the map)")
    for e in rep['packages']:
        line = f"  {e['status']:<22} {e['package']:<24} {e['objects']:>4} objects"
        if len(e['copies']) > 1:
            line += f"  [{len(e['copies'])} copies: " + ', '.join(
                f"{c['where']} {(c['guid'] or '')[:8]} ({c['missing']} missing)" for c in e['copies']) + ']'
        print(line)
        if e['missing']:
            if e['black_surfaces']:
                print(f"      -> {e['black_surfaces']} map surfaces use these textures")
            for m in e['missing'][:8]:
                print('      missing', m)
            if len(e['missing']) > 8:
                print(f"      ... and {len(e['missing']) - 8} more")
        if e.get('fix'):
            print('      fix:', e['fix'])
        for p in e.get('found_elsewhere', []):
            print('      a fitting copy:', p)
    print(f"  {rep['problems']} problem(s)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('maps', nargs='*')
    ap.add_argument('--ut', default=None)
    ap.add_argument('--all-maps', action='store_true')
    ap.add_argument('--search', action='append', default=[])
    ap.add_argument('--json')
    ap.add_argument('--quiet', action='store_true', help='print only maps with problems')
    a = ap.parse_args(argv)
    inst = unrpkg.Install(a.ut or ut_root_default())
    doc = Doctor(inst, a.search)
    maps = list(a.maps)
    if a.all_maps:
        found = {}
        for v in inst.files.values():
            for p, w in v:
                if w == 'Maps' or w.lower().endswith('.unr'):
                    found[p] = os.path.splitext(w.split(':', 1)[1] if ':' in w else os.path.basename(p))[0]
        maps += sorted(found, key=lambda p: found[p].lower())
    reports = []
    for m in maps:
        try:
            rep = doc.check(inst.find_map(m))
            if a.all_maps and m in found:
                rep['map'] = found[m]
                rep['file'] = m
            elif not os.path.isfile(m):
                rep['map'] = m
        except Exception as ex:
            rep = dict(map=m, error=str(ex), problems=1, packages=[])
            print(f'\n=== {m}: cannot read ({ex})')
        else:
            if not a.quiet or rep['problems']:
                print_report(rep)
        reports.append(rep)
    if a.json:
        with open(a.json, 'w') as f:
            json.dump(reports, f, indent=1)
    bad = sum(1 for r in reports if r['problems'])
    print(f'\n{len(reports)} map(s) checked, {bad} with problems')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
