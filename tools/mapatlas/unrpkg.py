"""Shared helpers for the map atlas and map doctor: find map and package files in a UT install, read the full import
and export paths of a package, and the GUID of a package file.

A UT install keeps packages in System/, Maps/, Textures/, Sounds/, Music/ (the Paths= lines of UnrealTournament.ini)
and, for files downloaded from servers, in Cache/<GUID>.uxx named by Cache/cache.ini. The same package name can be
there several times in different versions (one in Textures/, others in Cache/); UT loads the one it finds first in
Paths order, then the cache. Only reading happens here.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), 'blender')]
from ut_mesh import Package  # noqa: E402

PKG_TAG = 0x9E2A83C1
UT_DIRS = ('System', 'Maps', 'Textures', 'Sounds', 'Music')
PKG_EXTS = ('.u', '.unr', '.utx', '.uax', '.umx')


def package_guid(path):
    """GUID (32 upper-case hex digits) of a UT package file, or None."""
    with open(path, 'rb') as f:
        b = f.read(52)
    if len(b) < 52:
        return None
    tag, ver = struct.unpack_from('<IH', b, 0)
    if tag != PKG_TAG or ver < 68:
        return None
    return ''.join('%08X' % x for x in struct.unpack_from('<4I', b, 36))


def read_cache_ini(ut_root):
    """{GUID: real file name} from Cache/cache.ini."""
    out = {}
    ini = os.path.join(ut_root, 'Cache', 'cache.ini')
    if os.path.isfile(ini):
        for line in open(ini, encoding='latin-1'):
            m = re.match(r'^([0-9A-Fa-f]{32})=(.+)$', line.strip())
            if m:
                out[m.group(1).upper()] = m.group(2)
    return out


class Install:
    """Every package file of one UT install, by lower-case package name, in UT's load order."""

    def __init__(self, ut_root):
        self.root = ut_root
        self.files = {}  # name -> [(path, where)]
        for sub in UT_DIRS:
            d = os.path.join(ut_root, sub)
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                base, ext = os.path.splitext(fn)
                if ext.lower() in PKG_EXTS:
                    self.files.setdefault(base.lower(), []).append((os.path.join(d, fn), sub))
        for guid, fn in read_cache_ini(ut_root).items():
            p = os.path.join(ut_root, 'Cache', guid + '.uxx')
            if os.path.isfile(p):
                base, ext = os.path.splitext(fn)
                self.files.setdefault(base.lower(), []).append((p, 'Cache:' + fn))

    def candidates(self, name):
        return self.files.get(name.lower(), [])

    def find_map(self, name_or_path):
        """Path of a map given as a file path or as a map name (CTF-Face, CTF-Face.unr)."""
        if os.path.isfile(name_or_path):
            return name_or_path
        base = name_or_path[:-4] if name_or_path.lower().endswith('.unr') else name_or_path
        for path, where in self.candidates(base):
            if where == 'Maps' or where.lower().endswith('.unr'):
                return path
        raise FileNotFoundError(f'map {name_or_path} is neither in Maps\\ nor in the Cache')


def read_imports(pkg):
    """[(class package, class name, outer index, object name)] for every import of a Package."""
    if hasattr(pkg, 'imports_full'):
        return pkg.imports_full
    from ut_mesh import Reader
    r = Reader(pkg.data)
    r.p = 4 + 2 + 2 + 4 + 4 * 4
    imp_count, imp_off = r.u32(), r.u32()
    r.p = imp_off
    out = []
    for _ in range(imp_count):
        cpkg, cname, outer, oname = r.idx(), r.idx(), r.i32(), r.idx()
        out.append((pkg.names[cpkg], pkg.names[cname], outer, pkg.names[oname]))
    return out


def import_chain(imports, i):
    """Names from the top-level package down to import i, e.g. ['Starship', 'Wall', 'sswall04']."""
    chain = []
    while True:
        chain.append(imports[i][3])
        outer = imports[i][2]
        if outer == 0:
            break
        i = -outer - 1
    return chain[::-1]


def export_paths(pkg):
    """{lower-case 'Group.Name' path inside the package: class name} for every export."""
    out = {}
    for e in pkg.exports:
        chain, cur = [e['name']], e
        while cur['outer'] > 0:
            cur = pkg.exports[cur['outer'] - 1]
            chain.append(cur['name'])
        out['.'.join(chain[::-1]).lower()] = pkg.class_name(e)
    return out


class Pkg:
    """Name, import and export tables of any UT package version. ut_mesh.Package reads only the length-prefixed name
    table of version 64+; many shipped .uax and .utx files are older (61-63) with zero-terminated names. Offers the
    attributes ut_map.read_model needs (data, names, exports, class_name, obj_name)."""

    def __init__(self, path):
        from ut_mesh import Reader
        with open(path, 'rb') as f:
            self.data = f.read()
        r = Reader(self.data)
        if r.u32() != PKG_TAG:
            raise ValueError('not an Unreal package')
        self.ver = r.u16()
        r.u16()
        r.u32()
        name_count, name_off = r.u32(), r.u32()
        exp_count, exp_off = r.u32(), r.u32()
        imp_count, imp_off = r.u32(), r.u32()
        r.p = name_off
        self.names = []
        for _ in range(name_count):
            if self.ver >= 64:
                s = r.raw(r.idx())
            else:
                end = self.data.index(b'\0', r.p)
                s = self.data[r.p:end + 1]
                r.p = end + 1
            self.names.append(s.rstrip(b'\0').decode('latin-1'))
            r.u32()
        r.p = imp_off
        self.imports_full = []
        for _ in range(imp_count):
            cpkg, cname, outer, oname = r.idx(), r.idx(), r.i32(), r.idx()
            self.imports_full.append((self.names[cpkg], self.names[cname], outer, self.names[oname]))
        self.imports = [(c, o) for _, c, _, o in self.imports_full]
        r.p = exp_off
        self.exports = []
        for _ in range(exp_count):
            cls, sup, outer, oname = r.idx(), r.idx(), r.i32(), r.idx()
            flags = r.u32()
            size = r.idx()
            off = r.idx() if size > 0 else 0
            self.exports.append(dict(cls=cls, name=self.names[oname], flags=flags, size=size, off=off, outer=outer))

    def obj_name(self, ref):
        if ref < 0:
            return self.imports[-ref - 1][1]
        if ref > 0:
            return self.exports[ref - 1]['name']
        return None

    def class_name(self, exp):
        c = exp['cls']
        if c < 0:
            return self.imports[-c - 1][1]
        if c > 0:
            return self.exports[c - 1]['name']
        return 'Class'


def open_package(path):
    return Pkg(path)
