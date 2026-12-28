# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
r"""Read a whole Unreal-engine-1 level (UT99, Unreal) for the X-ray renderer: surfaces, textures, movers and the light
the level designer baked into the map.

  python tools\xray\xray_level.py MAP [MAP ...] [--out DIR] [--force]

MAP is a name (CTF-Face) or a .unr file. Writes DIR\MAP.npz and MAP.json (default output\xray); xray.py does this by
itself when it needs a map. Only reads game files. Needs numpy; self-contained, so it also runs inside Blender.

What it knows
  packages   versions 60 to 69. Before 64 names are zero-terminated; before 62 a level keeps its vectors, nodes,
             surfaces and vertices in objects of their own instead of inside the Model
  light      the map file holds one shadow bit per light and texel, not colours. The colours are worked out again like
             the engine does it: for every light that reaches a surface, brightness by distance and angle times the
             softened shadow bits, plus the ambient light of the zone. Flickering and pulsing lights stand still
  movers     doors and lifts, at their first position, each a group of its own; lit roughly, by distance only
  missing    meshes (decoration, weapons, players), and the pictures of animated textures such as fire: those get a
             flat colour. Compressed textures are not read either; every texture without a picture is reported
"""
import argparse
import json
import math
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

FORMAT = 1                                                        # of the .npz files; raise it when they change
STATE = 0x02000000                                                # object flag: a state frame comes first
INVISIBLE, BACKDROP, UNLIT = 0x1, 0x80, 0x400000                  # surface flags
SPOTS, CYLINDER = (8, 12), 17                                     # light effects: static spot, spot; cylinder
ATLAS = 4096
OLD_PARTS = ('Vectors', 'Vectors', 'BspNodes', 'BspSurfs', 'Verts', 'Polys')
NOT_ACTORS = {'Model', 'Polys', 'Texture', 'Palette', 'Level', 'Class', 'Function', 'State', 'TextBuffer', 'Package', 'Music',
              'Sound', 'Vectors', 'BspNodes', 'BspSurfs', 'Verts'}


class Reader:
    def __init__(self, data, pos=0):
        self.d, self.p = data, pos

    def _get(self, fmt, n):
        v = struct.unpack_from(fmt, self.d, self.p)
        self.p += n
        return v if len(v) > 1 else v[0]

    def u8(self): return self._get('<B', 1)
    def u16(self): return self._get('<H', 2)
    def i32(self): return self._get('<i', 4)
    def u32(self): return self._get('<I', 4)
    def f32(self): return self._get('<f', 4)
    def vec(self): return self._get('<3f', 12)
    def pan(self): return self._get('<hh', 4)

    def idx(self):
        """compact index"""
        b = self.u8()
        neg, v, shift = b & 0x80, b & 0x3F, 6
        more = b & 0x40
        while more:
            b = self.u8()
            v |= (b & 0x7F) << shift
            shift += 7
            more = b & 0x80
        return -v if neg else v

    def skip(self, n):
        self.p += n

    def raw(self, n):
        v = self.d[self.p:self.p + n]
        self.p += n
        return v


class Package:
    def __init__(self, path):
        with open(path, 'rb') as f:
            self.data = f.read()
        r = Reader(self.data)
        if len(self.data) < 36 or r.u32() != 0x9E2A83C1:
            raise ValueError(f'{path} is not an Unreal package')
        self.path, self.ver = path, r.u16()
        r.skip(6)
        names, names_at, exports, exports_at, imports, imports_at = (r.u32() for _ in range(6))
        r.p, self.names = names_at, []
        for _ in range(names):
            if self.ver >= 64:
                s = r.raw(r.idx())
            else:
                s = self.data[r.p:self.data.index(b'\0', r.p)]
                r.skip(len(s) + 1)
            self.names.append(s.rstrip(b'\0').decode('latin-1'))
            r.skip(4)
        r.p, self.imports = imports_at, []
        for _ in range(imports):
            _, cls, outer, name = r.idx(), r.idx(), r.i32(), r.idx()
            self.imports.append((self.names[cls], outer, self.names[name]))
        r.p, self.exports = exports_at, []
        for _ in range(exports):
            cls, _, outer, name, flags, size = r.idx(), r.idx(), r.i32(), r.idx(), r.u32(), r.idx()
            self.exports.append(dict(cls=cls, name=self.names[name], flags=flags, size=size, off=r.idx() if size > 0 else 0))

    def name_of(self, ref):
        return self.imports[-ref - 1][2] if ref < 0 else self.exports[ref - 1]['name'] if ref > 0 else None

    def class_of(self, e):
        c = e['cls']
        return self.imports[-c - 1][2] if c < 0 else self.exports[c - 1]['name'] if c > 0 else 'Class'

    def where(self, ref):
        """-> (package, name) of an object reference; package None = this file"""
        if ref > 0:
            return None, self.exports[ref - 1]['name']
        top = -ref - 1
        while self.imports[top][1] < 0:
            top = -self.imports[top][1] - 1
        return self.imports[top][2], self.imports[-ref - 1][2]

    def open(self, e):
        """-> reader behind the property list, properties"""
        r = Reader(self.data, e['off'])
        if e['flags'] & STATE:
            node = r.idx()
            r.idx()
            r.skip(12)
            if node:
                r.idx()
        return r, self.props(r)

    def props(self, r):
        """property list -> dict; references to objects also under '@Name' as numbers"""
        out = {}
        while True:
            name = self.names[r.idx()]
            if name == 'None':
                return out
            info = r.u8()
            kind, size, array = info & 15, (info >> 4) & 7, info & 0x80
            struct_ = self.names[r.idx()] if kind == 10 else None
            size = (1, 2, 4, 12, 16)[size] if size < 5 else (r.u8, r.u16, r.i32)[size - 5]()
            if kind == 3:                                         # the array bit is the value
                out[name] = bool(array)
                continue
            if array:
                i = r.u8()
                if i & 0x80:
                    i = ((i & 0x3F) << 24 | r.u8() << 16 | r.u8() << 8 | r.u8()) if i & 0x40 else (i & 0x7F) << 8 | r.u8()
                if i:
                    name += f'[{i}]'
            q, v = Reader(r.d, r.p), None
            if kind == 1:
                v = q.u8()
            elif kind == 2:
                v = q.i32()
            elif kind == 4:
                v = q.f32()
            elif kind == 5:
                out['@' + name] = ref = q.idx()
                v = self.name_of(ref)
            elif kind == 6:
                v = self.names[q.idx()]
            elif kind == 7:
                v = q.raw(size).split(b'\0', 1)[0].decode('latin-1')
            elif kind == 13:
                n = q.idx()
                v = (q.raw(-2 * n).decode('utf-16-le') if n < 0 else q.raw(n).decode('latin-1')).rstrip('\0')
            elif struct_ == 'Vector' and size == 12:
                v = list(q.vec())
            elif struct_ == 'Rotator' and size == 12:
                v = [q.i32() for _ in range(3)]
            elif struct_ == 'Color':
                v = list(q.raw(4))
            elif struct_ == 'Scale':
                v = [q.f32() for _ in range(4)]
            if v is not None:
                out[name] = v
            r.skip(size)


class Game:
    """package files of an installation, by name"""
    def __init__(self, root):
        self.files, self.open_ = {}, {}
        for sub, ext in (('Textures', '.utx'), ('System', '.u'), ('Maps', '.unr')):
            for folder, _, names in sorted(os.walk(os.path.join(root, sub))):
                for n in sorted(names):
                    base, e = os.path.splitext(n.lower())
                    if e == ext:
                        self.files.setdefault(base, os.path.join(folder, n))

    def map_path(self, name):
        if os.path.isfile(name):
            return os.path.abspath(name)
        base = name[:-4] if name.lower().endswith('.unr') else name
        p = self.files.get(base.lower(), '')
        if not p.lower().endswith('.unr'):
            raise SystemExit(f'no map {name} in the Maps folder')
        return p

    def package(self, name):
        k = name.lower()
        if k not in self.open_:
            self.open_[k] = Package(self.files[k]) if k in self.files else None
        return self.open_[k]


# --- textures ---------------------------------------------------------------------------------------------------------
def find_texture(game, pkg, ref):
    top, name = pkg.where(ref)
    p = pkg if top is None else game.package(top)
    for e in p.exports if p else ():
        if e['name'].lower() == name.lower() and e['size'] > 0 and p.class_of(e).endswith('Texture'):
            return p, e
    return None


def read_texture(game, pkg, e, depth=0):
    """-> (picture HxWx4 or None, properties). Colour 0 of the palette is transparent (masked surfaces)."""
    r, p = pkg.open(e)
    levels = r.idx()
    if not levels or pkg.class_of(e) in ('WetTexture', 'WaveTexture', 'WaterTexture', 'IceTexture'):
        source = p.get('@SourceTexture') or p.get('@GlassTexture')         # water over a still picture: take that one
        found = find_texture(game, pkg, source) if source and depth < 4 else None
        if found:
            return read_texture(game, *found, depth + 1)[0], p
        if not levels:
            return None, p
    if pkg.ver >= 63:
        r.skip(4)
    count = r.idx()
    data = np.frombuffer(r.raw(count), np.uint8)
    w, h = r.i32(), r.i32()
    if p.get('Format', 0) or count != w * h:
        return None, p
    colours, ref = np.full((256, 4), 128, np.uint8), p.get('@Palette', 0)
    if ref:
        top, name = pkg.where(ref)
        pp = pkg if top is None else game.package(top)
        pe = pkg.exports[ref - 1] if ref > 0 else next((x for x in pp.exports if x['name'].lower() == name.lower()), None) if pp else None
        if pe:
            q, _ = pp.open(pe)
            n = q.idx()
            colours[:n] = np.frombuffer(q.raw(4 * n), np.uint8).reshape(-1, 4)
    data = data.reshape(h, w)
    img = colours[data].copy()
    img[..., 3] = np.where(data == 0, 0, 255)
    return img, p


# --- the level's Model --------------------------------------------------------------------------------------------------
def read_vectors(r, n):
    return np.frombuffer(r.raw(12 * n), '<f4').reshape(-1, 3).astype(np.float64)


def read_nodes(r, n):
    """-> [(first vertex, surface, vertices, zone in front)]"""
    out = []
    for _ in range(n):
        r.skip(25)                                                # plane, zone mask, flags
        first, surf = r.idx(), r.idx()
        for _ in range(5):                                        # back, front, same plane, two bounds
            r.idx()
        r.skip(1)
        zone, count = r.u8(), r.u8()
        r.skip(8)
        out.append((first, surf, count, zone))
    return out


def read_surfs(r, n):
    """-> [(texture, flags, base, normal, u, v, pan u, pan v, light map)]"""
    out = []
    for _ in range(n):
        tex, flags, base, normal, u, v, light, _ = r.idx(), r.u32(), r.idx(), r.idx(), r.idx(), r.idx(), r.idx(), r.idx()
        pu, pv = r.pan()
        r.idx()
        out.append((tex, flags, base, normal, u, v, pu, pv, light))
    return out


def read_verts(r, n):
    out = []
    for _ in range(n):
        out.append(r.idx())
        r.idx()
    return out


def old_parts(pkg, r):
    """the six references of a Model before version 62, or None; r stands behind the property list"""
    q = Reader(r.d, r.p + 37)                                     # box, sphere without radius
    try:
        refs = [q.idx() for _ in OLD_PARTS]
    except struct.error:
        return None
    if all(0 < x <= len(pkg.exports) and pkg.class_of(pkg.exports[x - 1]) == c for x, c in zip(refs, OLD_PARTS)):
        r.p = q.p
        return refs
    return None


def read_model(pkg, e, light=True):
    """-> dict(vec, pts, nodes, surfs, verts, zones, polys); with light also maps, bits, lights"""
    r, _ = pkg.open(e)
    M, refs = {}, old_parts(pkg, r)
    if refs:
        def part(k):
            q, _ = pkg.open(pkg.exports[refs[k] - 1])
            n = q.i32()
            q.skip(4)
            return q, n
        M['vec'], M['pts'] = read_vectors(*part(0)), read_vectors(*part(1))
        q, n = part(2)
        M['nodes'], M['zones'] = read_nodes(q, n), []
        try:
            for _ in range(q.idx()):
                M['zones'].append(q.idx())
                q.skip(16)
        except struct.error:
            pass
        M['surfs'], M['verts'], M['polys'] = read_surfs(*part(3)), read_verts(*part(4)), refs[5]
    else:
        r.skip(41)                                                # box, sphere
        M['vec'] = read_vectors(r, r.idx())
        M['pts'] = read_vectors(r, r.idx())
        M['nodes'], M['surfs'], M['verts'], M['zones'] = read_nodes(r, r.idx()), read_surfs(r, r.idx()), read_verts(r, r.idx()), []
        r.skip(4)
        for _ in range(r.i32()):
            M['zones'].append(r.idx())
            r.skip(16)
        M['polys'] = r.idx()
    if light:
        M['maps'] = []
        for _ in range(r.idx()):
            off, pan, w, h = r.i32(), r.vec(), r.idx(), r.idx()
            M['maps'].append((off, pan, w, h, r.f32(), r.f32(), r.i32()))
        M['bits'] = np.frombuffer(r.raw(r.idx()), np.uint8)
        r.skip(25 * r.idx())                                      # bounds
        r.skip(4 * r.idx())                                       # leaf hulls
        for _ in range(r.idx()):                                  # leaves
            r.idx(), r.idx(), r.idx()
            r.skip(8)
        M['lights'] = [r.idx() for _ in range(r.idx())]
    return M


def read_polys(pkg, e):
    """a brush -> [(base, normal, u, v, corners, flags, texture, pan u, pan v)]"""
    r, _ = pkg.open(e)
    n, out = r.i32(), []
    r.skip(4)
    for _ in range(n):
        corners = r.idx()
        base, normal, u, v = r.vec(), r.vec(), r.vec(), r.vec()
        pts = [r.vec() for _ in range(corners)]
        flags = r.u32()
        r.idx()
        tex = r.idx()
        r.idx(), r.idx(), r.idx()
        out.append((base, normal, u, v, pts, flags, tex, *r.pan()))
    return out


# --- light ------------------------------------------------------------------------------------------------------------
def colour(hue, saturation, value):
    """the engine's hue, saturation (255 = white) and brightness -> red, green, blue"""
    b = value * 1.4 / 255
    b = min(max(b * .7 / (.01 + math.sqrt(b)), 0), 1) if b > 0 else 0
    if hue < 86:
        c = (85 - hue) / 85, hue / 85, 0
    elif hue < 171:
        c = 0, (170 - hue) / 85, (hue - 85) / 85
    else:
        c = (hue - 170) / 85, 0, (255 - hue) / 84
    a = saturation / 255
    return np.array([(x + a * (1 - x)) * b for x in c])


def light_colour(L, scale=1):
    return colour(L.get('LightHue', 0), L.get('LightSaturation', 255), L.get('LightBrightness', 64) * scale)


def turn(rotation):
    """pitch, yaw, roll -> matrix whose rows are the axes: world = v @ M"""
    (sp, sy, sr), (cp, cy, cr) = (np.array([f(a * math.pi / 32768) for a in rotation]) for f in (math.sin, math.cos))
    return np.array([(cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
                     (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)])


def reach(L):
    return 25. * (L.get('LightRadius', 64) + 1)


def light_at(P, N, L):
    """how much of light L arrives at the points P (..., 3) on a surface with normal N, without shadows"""
    d = np.array(L['Location']) - P
    dist, effect = np.linalg.norm(d, axis=-1), L.get('LightEffect', 0)
    if effect == CYLINDER:
        s = np.clip(np.hypot(d[..., 0], d[..., 1]) / reach(L), 0, 1)
        return np.clip(1 - s * s, 0, 1)
    s = np.clip(dist / reach(L), 0, 1)
    f = (1 - 3 * s * s + 2 * s ** 3) * np.clip((d * N).sum(-1) / np.maximum(dist, 1e-6), 0, 1)
    if effect in SPOTS:
        c = -(d @ turn(L.get('Rotation', [0, 0, 0]))[0]) / np.maximum(dist, 1e-6)
        edge = 1 - L.get('LightCone', 128) / 256
        f = f * np.clip((c - edge) / max(1e-6, 1 - edge), 0, 1) ** 2
    return f


def soften(bits):
    p = np.pad(bits, 1, mode='edge').astype(np.float32)
    k = p[:, :-2] + 2 * p[:, 1:-1] + p[:, 2:]
    return (k[:-2] + 2 * k[1:-1] + k[2:]) / 16


def bake(M, actors, info):
    """-> (light atlas HxWx3, {surface: (x, y) in it})"""
    P, V, zones = M['pts'], M['vec'], [actors.get(z, {}) for z in M['zones']]
    zone_of = {}
    for _, surf, _, zone in M['nodes']:
        zone_of.setdefault(surf, zone)
    order = [i for i, s in enumerate(M['surfs']) if 0 <= s[8] < len(M['maps']) and not s[1] & (UNLIT | BACKDROP | INVISIBLE)]
    order.sort(key=lambda i: -M['maps'][M['surfs'][i][8]][3])
    x = y = row = 0
    place, tiles = {}, {}
    for i in order:
        _, _, b, n, u, v, _, _, m = M['surfs'][i]
        off, pan, w, h, us, vs, first = M['maps'][m]
        N = V[n]
        back = np.linalg.inv(np.array([V[u], V[v], N]))           # texture coordinates and height -> offset from the base
        gu, gv = np.meshgrid(pan[0] + np.arange(w) * us, pan[1] + np.arange(h) * vs)
        pts = P[b] + np.stack([gu, gv, np.zeros_like(gu)], -1) @ back.T
        zone = zones[zone_of[i]] if zone_of.get(i, len(zones)) < len(zones) else {}
        ambient = zone.get('AmbientBrightness', 0 if zone else info.get('AmbientBrightness', 0))
        rgb = np.zeros((h, w, 3)) + (colour(zone.get('AmbientHue', 0), zone.get('AmbientSaturation', 255), ambient) if ambient else 0)
        wide = (w + 7) // 8
        while 0 <= first < len(M['lights']) and M['lights'][first]:
            L = actors.get(M['lights'][first])
            bits = np.unpackbits(M['bits'][off:off + wide * h].reshape(h, wide), axis=1, bitorder='little')[:, :w]
            first, off = first + 1, off + wide * h
            if L and 'Location' in L:
                f = light_at(pts, N / np.linalg.norm(N), L) * soften(bits)
                rgb += f[..., None] * light_colour(L, info.get('Brightness', 1))
        if x + w + 2 > ATLAS:
            x, y, row = 0, y + row, 0
        row = max(row, h + 2)
        tiles[i] = np.pad(rgb, ((1, 1), (1, 1), (0, 0)), mode='edge').astype(np.float32)
        place[i] = x, y
        x += w + 2
    atlas = np.zeros((max(4, y + row), ATLAS, 3), np.float32)
    for i, (x, y) in place.items():
        t = tiles[i]
        atlas[y:y + t.shape[0], x:x + t.shape[1]] = t
    return atlas, place


# --- everything ---------------------------------------------------------------------------------------------------------
class Pictures:
    """textures in the order of their first use"""
    def __init__(self, game, pkg):
        self.game, self.pkg, self.ids, self.img, self.info, self.missing = game, pkg, {}, [], [], []

    def get(self, ref):
        key = '.'.join(str(x or 'MyLevel') for x in self.pkg.where(ref)).lower() if ref else 'none'
        if key not in self.ids:
            self.ids[key] = len(self.img)
            found, img, p, cls = find_texture(self.game, self.pkg, ref) if ref else None, None, {}, 'missing' if ref else 'none'
            if found:
                cls = found[0].class_of(found[1])
                try:
                    img, p = read_texture(self.game, *found)
                except (struct.error, IndexError, ValueError):
                    cls += ' (unreadable)'
            flat = img is None
            if flat:
                img = np.full((8, 8, 4), 90, np.uint8)
                img[..., 3] = 255
                if ref:
                    self.missing.append(f'{key} ({cls})')
            self.img.append(img)
            self.info.append(dict(key=key, cls=cls, size=[img.shape[1], img.shape[0]], masked=bool(p.get('bMasked')), flat=flat))
        return self.ids[key]


def plain(a):
    return {k: v for k, v in a.items() if not k.startswith('@')}


def read_level(path, game):
    """-> (arrays for the .npz, description for the .json, textures without a picture)"""
    pkg, actors = Package(path), {}
    for i, e in enumerate(pkg.exports, 1):
        c = pkg.class_of(e)
        if e['size'] <= 0 or not e['cls'] or c in NOT_ACTORS:
            continue
        try:
            p = pkg.open(e)[1]
        except (struct.error, IndexError, UnicodeDecodeError):
            continue
        # many actors carry no state frame, in old maps and in ones that were edited again: go by the link to the level
        if e['flags'] & STATE or '@Level' in p or pkg.ver < 64:
            actors[i] = {**p, 'class': c, 'name': e['name']}
    models = [e for e in pkg.exports if pkg.class_of(e) == 'Model' and e['size'] > 0]
    if not models:
        raise SystemExit(f'{path} holds no level')
    M = read_model(pkg, max(models, key=lambda e: e['size']))              # the level itself; the others are brushes
    P, V = M['pts'], M['vec']
    info = next((a for a in actors.values() if a['class'] == 'LevelInfo'), {})
    atlas, place = bake(M, actors, info)
    pics = Pictures(game, pkg)
    pos, nrm, uv, luv, meta, zone, flat = [], [], [], [], [], [], []

    def add(corners, normal, uvs, luvs, tex, flags, group, z=0, rgb=(0, 0, 0)):
        for k in range(1, len(corners) - 1):                      # a fan of triangles
            f = [0, k, k + 1]
            pos.append(corners[f])
            nrm.append([normal] * 3)
            uv.append(uvs[f])
            luv.append(luvs[f])
            meta.append((tex, flags, group))
            zone.append(z)
            flat.append(rgb)

    for first, surf, count, z in M['nodes']:
        tex, flags, b, n, u, v, pu, pv, m = M['surfs'][surf]
        if count < 3 or flags & INVISIBLE:
            continue
        corners = P[M['verts'][first:first + count]]
        d = corners - P[b]
        ud, vd = d @ V[u], d @ V[v]
        t = pics.get(tex)
        w, h = pics.info[t]['size']
        lit = np.full((count, 2), -1.)                            # -1: no light map
        if surf in place:
            _, pan, _, _, us, vs, _ = M['maps'][m]
            x, y = place[surf]
            lit = np.stack([((ud - pan[0]) / us + 1.5 + x) / ATLAS, ((vd - pan[1]) / vs + 1.5 + y) / atlas.shape[0]], -1)
        add(corners, V[n], np.stack([(ud + pu) / w, (vd + pv) / h], -1), lit, t, flags, 0, z)

    groups = [dict(name='world')]
    lamps = [a for a in actors.values() if 'Light' in a['class'] and 'Location' in a and a.get('LightBrightness', 64)]
    at, far = np.array([a['Location'] for a in lamps]).reshape(-1, 3), np.array([reach(a) for a in lamps])
    for a in actors.values():
        if 'Mover' not in a['class'] or a.get('@Brush', 0) <= 0:
            continue
        try:
            polys = read_polys(pkg, pkg.exports[read_model(pkg, pkg.exports[a['@Brush'] - 1], light=False)['polys'] - 1])
        except (struct.error, IndexError, ValueError) as x:
            print('  mover left out:', a['name'], x)
            continue
        g = len(groups)
        groups.append(plain(a))
        loc, pivot, R = np.array(a.get('Location', [0, 0, 0])), np.array(a.get('PrePivot', [0, 0, 0])), turn(a.get('Rotation', [0, 0, 0]))
        s1, s2 = (np.array([x or 1 for x in a.get(k, [1, 1, 1])[:3]]) for k in ('MainScale', 'PostScale'))
        for base, normal, tu, tv, corners, flags, tex, pu, pv in polys:
            flags |= a.get('PolyFlags', 0)
            if flags & INVISIBLE or len(corners) < 3:
                continue
            corners = np.array(corners)
            d, t = corners - np.array(base), pics.get(tex)
            w, h = pics.info[t]['size']
            world = ((corners - pivot) * s1) @ R * s2 + loc
            N = (np.array(normal) / s1) @ R / s2
            N = N / max(1e-9, np.linalg.norm(N))
            c = world.mean(0)
            rgb = sum((.6 * float(light_at(c + N, N, lamps[j])) * light_colour(lamps[j])
                       for j in np.where(np.linalg.norm(at - c, axis=1) < far)[0]), np.zeros(3))
            add(world, N, np.stack([(d @ np.array(tu) + pu) / w, (d @ np.array(tv) + pv) / h], -1),
                np.full((len(world), 2), -2.), t, flags, g, rgb=np.clip(rgb, .02, 1.2))          # -2: one colour per surface

    nrm = np.array(nrm, np.float32).reshape(-1, 3, 3)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=-1, keepdims=True), 1e-9)
    arrays = dict(pos=np.array(pos, np.float32).reshape(-1, 3, 3), nrm=nrm, uv=np.array(uv, np.float32).reshape(-1, 3, 2),
                  luv=np.array(luv, np.float32).reshape(-1, 3, 2), meta=np.array(meta, np.int64).reshape(-1, 3), zone=np.array(zone, np.int64),
                  flat=np.array(flat, np.float32).reshape(-1, 3), atlas=atlas.astype(np.float16), **{f'tex{i}': t for i, t in enumerate(pics.img)})
    return arrays, dict(format=FORMAT, name=os.path.splitext(os.path.basename(path))[0], textures=pics.info, groups=groups, level=plain(info),
                        zones=[plain(actors.get(z, {})) for z in M['zones']], actors=[plain(a) for a in actors.values()]), pics.missing


def prepare(name, out, game=None, force=False):
    """read a map unless it was read before -> path of its .npz"""
    if game is None:
        import toolkit
        game = Game(toolkit.root())
    path = game.map_path(name)
    base = os.path.join(out, os.path.splitext(os.path.basename(path))[0])
    if not force and os.path.exists(base + '.npz') and os.path.exists(base + '.json') and os.path.getmtime(base + '.npz') > os.path.getmtime(path):
        with open(base + '.json', encoding='utf-8') as f:
            if json.load(f).get('format') == FORMAT:
                return base + '.npz'
    arrays, about, missing = read_level(path, game)
    os.makedirs(out, exist_ok=True)
    with open(base + '.json', 'w', encoding='utf-8') as f:
        json.dump(about, f)
    np.savez_compressed(base + '.part.npz', **arrays)
    os.replace(base + '.part.npz', base + '.npz')
    print(f"{about['name']}: {len(arrays['meta'])} triangles, {len(about['textures'])} textures, {len(about['groups']) - 1} movers")
    if missing:
        print(f'  {len(missing)} without a picture, shown in one colour: ' + ', '.join(missing))
    return base + '.npz'


def main():
    ap = argparse.ArgumentParser(description='Reads levels for the X-ray renderer.')
    ap.add_argument('maps', nargs='+')
    ap.add_argument('--out', default=os.path.join(os.path.dirname(os.path.dirname(HERE)), 'output', 'xray'))
    ap.add_argument('--force', action='store_true', help='read again even if nothing changed')
    a = ap.parse_args()
    import toolkit
    game = Game(toolkit.root())
    for m in a.maps:
        prepare(m, a.out, game, a.force)


if __name__ == '__main__':
    main()
