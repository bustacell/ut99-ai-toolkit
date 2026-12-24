r"""Textures, sounds and songs out of one UT99 package, without the game's exporter (ucc).

  python tools\blender\ut_export.py X:\UT\System\Botpack.u OUT_DIR                     .bmp, .wav and song files
  python tools\blender\ut_export.py X:\UT\Textures\Soldierskins.utx OUT_DIR --png --only blkt    names with "blkt"
  python tools\blender\ut_export.py X:\UT\System\Botpack.u --list

ucc batchexport loads a package together with everything it refers to: Botpack.u alone fails as soon as one voice pack
is missing. This needs nothing but the file it is given, takes a second, and works while the game runs. So it also
serves where only a few files of your UT folder are at hand (a cloud session, another computer).

- .bmp and .wav are byte for byte the files ucc writes, with its names (Group.Name.bmp); checked against the ucc of
  469e on 5,800 files, compressed textures (DXT1, common in high-resolution packs) included. Only pictures 1 or 2
  pixels wide differ: there ucc leaves out the padding every BMP row needs, and its file is broken. Songs get the ending of their real format (.it, .s3m, .xm, .mod).
- --png keeps what a BMP loses: entry 0 of the palette is the hole in a masked texture. The PNG has a real alpha
  channel, so near-black pixels stay visible instead of being cut out by a colour key. The game can also cut holes in
  a texture that is not marked as masked (the surface decides); --holes does it for all.

Limits: fire, water and other procedural textures are skipped, the package holds no picture of them (ucc writes a plain
black one). The compressed high-resolution version that some textures carry beside the normal one is left out, as ucc
does. A texture whose palette lies in another package or that uses another compression is skipped and named.
"""
import argparse
import os
import struct
import sys
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'mapatlas')]
from unrpkg import open_package  # noqa: E402  (also reads the older packages)
from ut_map import read_props  # noqa: E402
from ut_mesh import Reader  # noqa: E402

RF_HAS_STACK = 0x02000000
KINDS = 'texture', 'sound', 'music'
P8, DXT1 = 0, 3                                           # Format of a texture: palette entries, compressed blocks


class Refs:
    """What read_props needs of a package, but object properties come back as reference numbers, not as names."""

    def __init__(self, pkg):
        self.names = pkg.names

    @staticmethod
    def obj_name(ref):
        return ref


def kind_of(pkg, e):
    """texture, sound, music or None. Fire, water and script textures count as textures."""
    cls = pkg.class_name(e)
    return 'texture' if cls.endswith('Texture') else cls.lower() if cls in ('Sound', 'Music') else None


def objects(pkg, kinds=KINDS):
    """[(kind, name inside the package like Group.Name, export)]"""
    out = []
    for e in pkg.exports:
        kind = kind_of(pkg, e)
        if kind in kinds and e['size'] > 0:
            path, cur = [e['name']], e
            while cur['outer'] > 0:
                cur = pkg.exports[cur['outer'] - 1]
                path.append(cur['name'])
            out.append((kind, '.'.join(path[::-1]), e))
    return out


def open_object(pkg, e):
    """-> (reader behind the properties, properties)"""
    r = Reader(pkg.data, e['off'])
    if e['flags'] & RF_HAS_STACK:
        node = r.idx()
        r.idx()
        r.raw(12)
        if node:
            r.idx()
    return r, read_props(Refs(pkg), r)


def lazy_bytes(pkg, r):
    """A block of bytes the game loads on demand."""
    if pkg.ver > 61:
        r.i32()                                          # where the block ends, for skipping it
    return r.raw(r.idx())


def read_palette(pkg, ref):
    """-> uint8 [256, 4], red green blue alpha"""
    if ref <= 0:
        raise ValueError('its palette lies in another package' if ref else 'it has no palette')
    r, _ = open_object(pkg, pkg.exports[ref - 1])
    n = r.idx()
    pal = np.zeros((256, 4), np.uint8)
    pal[:n] = np.frombuffer(r.raw(4 * n), np.uint8).reshape(n, 4)
    return pal


def unpack_dxt1(data, width, height):
    """-> (colours uint8 [height, width, 3], holes bool [height, width]), rounded as ucc does"""
    across, down = (width + 3) // 4, (height + 3) // 4
    if len(data) != 8 * across * down:
        raise ValueError(f'{len(data)} bytes for {width} x {height} pixels (DXT1)')
    b = np.frombuffer(data, np.dtype([('a', '<u2'), ('b', '<u2'), ('pick', '<u4')]))
    top = np.array([31, 63, 31])
    first, last = (np.stack([c >> 11, c >> 5 & 63, c & 31], 1).astype(int) for c in (b['a'], b['b']))
    four = (b['a'] > b['b'])[:, None]                    # four colours, or three and a hole
    mix = lambda p, q: ((p * first + q * last) * 510 + (p + q) * top) // (2 * (p + q) * top)                 # rounded
    colours = np.stack([mix(1, 0), mix(0, 1), np.where(four, mix(2, 1), mix(1, 1)), np.where(four, mix(1, 2), 0)], 1)
    pick = b['pick'][:, None] >> 2 * np.arange(16, dtype=np.uint32) & 3
    rgb = colours.astype(np.uint8)[np.arange(len(b))[:, None], pick]
    flat = lambda x: x.reshape(down, across, 4, 4, -1).swapaxes(1, 2).reshape(4 * down, 4 * across, -1)[:height, :width]
    return flat(rgb), flat((pick == 3) & ~four)[:, :, 0]


def read_texture(pkg, e):
    """-> (colours uint8 [height, width, 3], where a masked surface has holes: bool [height, width], properties), None
    without a stored picture"""
    r, props = open_object(pkg, e)
    data = lazy_bytes(pkg, r) if r.idx() else b''
    if not data:
        return None
    width, height = r.i32(), r.i32()
    form = props.get('Format', P8)
    if form == DXT1:
        return *unpack_dxt1(data, width, height), props
    if form != P8:
        raise ValueError(f'its format (number {form}) is not supported')
    if len(data) != width * height:
        raise ValueError(f'{len(data)} bytes for {width} x {height} pixels')
    indices = np.frombuffer(data, np.uint8).reshape(height, width)
    return read_palette(pkg, props.get('Palette', 0))[indices][:, :, :3], indices == 0, props


def read_file(pkg, e):
    """A sound or song -> (format such as wav or it, the original file)"""
    r, _ = open_object(pkg, e)
    kind = pkg.names[r.idx()].lower()
    return kind, lazy_bytes(pkg, r)


def bmp(rgb):
    """The 24-bit file ucc writes."""
    h, w = rgb.shape[:2]
    rows = rgb[::-1, :, ::-1].reshape(h, 3 * w)
    data = np.pad(rows, ((0, 0), (0, -3 * w % 4))).tobytes()
    return (struct.pack('<2sIHHI', b'BM', 54 + len(data), 0, 0, 54)
            + struct.pack('<IiiHHIIiiII', 40, w, h, 1, 24, 0, len(data), 0, 0, 0, 0) + data)


def png(rgb, holes=None):
    """RGB, or RGBA with the holes transparent."""
    h, w = rgb.shape[:2]
    pixels = rgb if holes is None else np.dstack([rgb, np.where(holes, 0, 255).astype(np.uint8)])
    raw = np.pad(pixels.reshape(h, -1), ((0, 0), (1, 0))).tobytes()                           # filter 0 in every row
    chunk = lambda tag, d: struct.pack('>I', len(d)) + tag + d + struct.pack('>I', zlib.crc32(tag + d))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2 if holes is None else 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def export(path, out, kinds=KINDS, only=None, as_png=False, holes=False, log=print):
    """Write the objects of one package into the folder out -> number of files"""
    pkg = open_package(path)
    done = empty = 0
    for kind, name, e in objects(pkg, kinds):
        if only and not any(o.lower() in name.lower() for o in only):
            continue
        try:
            if kind == 'texture':
                picture = read_texture(pkg, e)
                if picture is None:
                    empty += 1
                    continue
                rgb, hole, props = picture
                end = 'png' if as_png else 'bmp'
                data = png(rgb, hole if holes or props.get('bMasked') else None) if as_png else bmp(rgb)
            else:
                end, data = read_file(pkg, e)
        except (ValueError, IndexError, struct.error) as err:
            log(f'  {name}: skipped, {err}')
            continue
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, f'{name}.{end}'), 'wb') as f:
            f.write(data)
        done += 1
    if empty:
        log(f'  {empty} procedural textures (fire, water) skipped, the package holds no picture of them')
    return done


def show(path):
    pkg = open_package(path)
    for kind, name, e in objects(pkg):
        if kind != 'texture':
            print(f'{kind:8} {name}')
            continue
        _, props = open_object(pkg, e)
        cls = pkg.class_name(e)
        print(f'{kind:8} {name}  {props.get("USize", "?")} x {props.get("VSize", "?")}'
              + ('  masked' if props.get('bMasked') else '') + (f'  {cls}' if cls != 'Texture' else ''))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('package', help='.u, .utx, .uax, .umx or .unr file')
    ap.add_argument('out', nargs='?', help='folder for the files')
    ap.add_argument('--list', action='store_true', help='only print what is inside')
    ap.add_argument('--kind', choices=KINDS, action='append', help='only this kind (can be given more than once)')
    ap.add_argument('--only', nargs='+', metavar='TEXT', help='only names that contain one of these')
    ap.add_argument('--png', action='store_true', help='PNG with real holes instead of BMP')
    ap.add_argument('--holes', action='store_true', help='with --png: palette entry 0 is a hole in every texture')
    a = ap.parse_args()
    if not a.list and not a.out:
        ap.error('the output folder is missing')
    try:
        if a.list:
            show(a.package)
            return 0
        n = export(a.package, a.out, a.kind or KINDS, a.only, a.png, a.holes)
    except (OSError, ValueError) as e:
        raise SystemExit(f'EXPORT: {a.package}: {e}') from None
    print(f'{n} files in {a.out}')
    return 0 if n else 1


if __name__ == '__main__':
    sys.exit(main())
