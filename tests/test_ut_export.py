"""tools/blender/ut_export.py on a small package built here (no game content)."""
import os
import struct
import sys
import unittest

from helpers import TOOLS, fake_config, run, tempdir

BLENDER = os.path.join(TOOLS, 'blender')
sys.path[:0] = [BLENDER, os.path.join(TOOLS, 'mapatlas')]
try:
    import numpy as np
    from PIL import Image
except ImportError:                                      # numpy or Pillow missing
    ut_export = None
else:
    import ut_export

WAV = b'RIFF' + struct.pack('<I', 40) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 11025, 11025, 1, 8) \
    + b'data' + struct.pack('<I', 4) + b'\x80\x90\x80\x70'
SONG = b'IMPM' + bytes(range(200))


def read(*path):
    with open(os.path.join(*path), 'rb') as f:
        return f.read()


def ci(v):
    """Unreal's compact index."""
    a, out = abs(v), []
    out.append((0x80 if v < 0 else 0) | (a & 0x3F))
    a >>= 6
    if a:
        out[0] |= 0x40
    while a:
        out.append(a & 0x7F)
        a >>= 7
        if a:
            out[-1] |= 0x80
    return bytes(out)


class Builder:
    """Writes a package with imports (classes) and exports (objects)."""

    def __init__(self, ver=69):
        self.ver, self.names, self.imports, self.exports = ver, ['None'], [], []

    def name(self, s):
        if s not in self.names:
            self.names.append(s)
        return ci(self.names.index(s))

    def cls(self, name):
        for i, (n, _) in enumerate(self.imports):
            if n == name:
                return -i - 1
        self.imports.append((name, self.name('Core') + self.name('Class') + struct.pack('<i', 0) + self.name(name)))
        return -len(self.imports)

    def add(self, cls, name, body=b'', outer=0, flags=0):
        self.exports.append((self.cls(cls), outer, self.name(name), flags, body))
        return len(self.exports)

    def lazy(self, data):
        return (struct.pack('<i', 0) if self.ver > 61 else b'') + ci(len(data)) + data

    def palette(self, rgba, **kw):
        return self.add('Palette', 'Pal', self.name('None') + ci(len(rgba)) + bytes(rgba.tobytes()), **kw)

    def packed(self, name, data, w, h, form):
        props = self.name('Format') + b'\x01' + bytes([form]) + self.name('bMasked') + b'\x83'
        return self.add('Texture', name, props + self.name('None') + ci(1) + self.lazy(data)
                        + struct.pack('<iiBB', w, h, 0, 0))

    def texture(self, name, indices, palette, masked=False, cls='Texture', **kw):
        h, w = indices.shape
        props = self.name('Palette') + b'\x05' + ci(palette)                                  # object, 1 byte
        if masked:
            props += self.name('bMasked') + b'\x83'                                           # bool, true
        for key, v in (('USize', w), ('VSize', h)):
            props += self.name(key) + b'\x22' + struct.pack('<i', v)                          # int, 4 bytes
        data = b'' if cls != 'Texture' else indices.astype(np.uint8).tobytes()
        mip = ci(1) + self.lazy(data) + struct.pack('<iiBB', w, h, 0, 0)
        return self.add(cls, name, props + self.name('None') + mip, **kw)

    def file(self, cls, name, kind, data, **kw):
        return self.add(cls, name, self.name('None') + self.name(kind) + self.lazy(data), **kw)

    def write(self, path):
        names = b''.join((ci(len(n) + 1) if self.ver >= 64 else b'') + n.encode() + b'\0' + struct.pack('<I', 0)
                         for n in self.names)
        imports = b''.join(b for _, b in self.imports)
        start = 64
        body, table, pos = b'', b'', start + len(names) + len(imports)
        for cls, outer, name, flags, data in self.exports:
            table += ci(cls) + ci(0) + struct.pack('<i', outer) + name + struct.pack('<I', flags) + ci(len(data))
            table += ci(pos + len(body)) if data else b''
            body += data
        head = struct.pack('<IHHI6I', 0x9E2A83C1, self.ver, 0, 0, len(self.names), start, len(self.exports),
                           pos + len(body), len(self.imports), start + len(names))
        with open(path, 'wb') as f:
            f.write(head.ljust(start, b'\0') + names + imports + body + table)
        return path


@unittest.skipIf(ut_export is None, 'needs numpy and Pillow')
class Export(unittest.TestCase):
    def setUp(self):
        self.dir = tempdir(self)
        rng = np.random.default_rng(1)
        self.pal = rng.integers(0, 256, (256, 4), np.uint8)
        self.pal[0], self.pal[1] = (0, 0, 0, 255), (1, 1, 1, 255)                             # hole and near-black
        self.face = rng.integers(0, 256, (8, 16), np.uint8)
        self.face[0, :4] = 0, 1, 0, 1
        self.bar = rng.integers(0, 256, (16, 1), np.uint8)

    def package(self, ver=69):
        b = Builder(ver)
        pal = b.palette(self.pal)
        group = b.add('Package', 'Skins')
        b.texture('Face', self.face, pal, masked=True, outer=group)
        b.texture('Bar', self.bar, pal)
        b.texture('Flame', self.face, pal, cls='FireTexture')
        b.texture('Lost', self.face, -1)
        b.file('Sound', 'Bang', 'WAV', WAV, outer=group)
        b.file('Music', 'Song', 's3m', SONG)
        return b.write(os.path.join(self.dir, f'Test{ver}.u'))

    def test_files_and_names(self):
        for ver in (69, 61):                             # the old format has other name and data tables
            with self.subTest(ver):
                out, said = os.path.join(self.dir, f'out{ver}'), []
                self.assertEqual(ut_export.export(self.package(ver), out, log=said.append), 4)
                self.assertEqual(sorted(os.listdir(out)), ['Bar.bmp', 'Skins.Bang.wav', 'Skins.Face.bmp', 'Song.s3m'])
                self.assertEqual(read(out, 'Skins.Bang.wav'), WAV)
                self.assertEqual(read(out, 'Song.s3m'), SONG)
                for name, want in (('Skins.Face', self.face), ('Bar', self.bar)):
                    with Image.open(os.path.join(out, name + '.bmp')) as im:
                        np.testing.assert_array_equal(np.asarray(im.convert('RGB')), self.pal[want][:, :, :3])
                self.assertIn('Lost: skipped, its palette lies in another package', '\n'.join(said))
                self.assertIn('1 procedural', '\n'.join(said))

    def test_png_keeps_dark_pixels_and_cuts_holes(self):
        out = os.path.join(self.dir, 'png')
        self.assertEqual(ut_export.export(self.package(), out, ('texture',), as_png=True, log=lambda *_: None), 2)
        with Image.open(os.path.join(out, 'Skins.Face.png')) as im:
            self.assertEqual(im.mode, 'RGBA')
            a = np.asarray(im)
        np.testing.assert_array_equal(a[:, :, 3], np.where(self.face == 0, 0, 255))
        np.testing.assert_array_equal(a[:, :, :3], self.pal[self.face][:, :, :3])
        with Image.open(os.path.join(out, 'Bar.png')) as im:
            self.assertEqual(im.mode, 'RGB')             # not marked as masked
        ut_export.export(self.package(), out, only=['bar'], as_png=True, holes=True, log=lambda *_: None)
        with Image.open(os.path.join(out, 'Bar.png')) as im:
            self.assertEqual(im.mode, 'RGBA')

    def test_compressed_texture(self):
        b, out, said = Builder(), os.path.join(self.dir, 'dxt'), []
        red, blue = 14 << 11, 4                          # 5 bits per colour: 14 of 31 and 4 of 31
        four = struct.pack('<HHI', red, blue, 0b11100100)                                     # picks 0 1 2 3 0 0 0 ...
        hole = struct.pack('<HHI', blue, red, 0b11100100)                                     # smaller one first: a hole
        b.packed('Pack', four + hole, 8, 4, 3)
        b.packed('Other', bytes(32), 8, 4, 7)
        path = b.write(os.path.join(self.dir, 'Dxt.u'))
        self.assertEqual(ut_export.export(path, out, as_png=True, log=said.append), 1)
        with Image.open(os.path.join(out, 'Pack.png')) as im:
            row = np.asarray(im)[0].tolist()
        self.assertEqual(row[:4], [[115, 0, 0, 255], [0, 0, 33, 255], [77, 0, 11, 255], [38, 0, 22, 255]])
        self.assertEqual(row[4:], [[0, 0, 33, 255], [115, 0, 0, 255], [58, 0, 16, 255], [0, 0, 0, 0]])
        self.assertIn('Other: skipped, its format (number 7)', '\n'.join(said))

    def test_damaged_package(self):
        path = os.path.join(self.dir, 'Bad.utx')
        with open(path, 'wb') as f:
            f.write(b'no package' * 20)
        r = run([os.path.join('blender', 'ut_export.py'), path, self.dir])
        self.assertEqual(r.returncode, 1)
        self.assertNotIn('Traceback', r.stderr)
        code = f'import extract_assets as x; x.ucc_export({path!r}, "texture", "bmp", {os.path.join(self.dir, "o")!r})'
        r = run(['-c', code], cwd=BLENDER, env={'DD_CONFIG': fake_config(self)})
        self.assertEqual(r.returncode, 0, r.stderr)      # the other packages still get their turn
        self.assertIn('Bad.utx: skipped', r.stdout)

    def test_command_line(self):
        p, out = self.package(), os.path.join(self.dir, 'cli')
        r = run([os.path.join('blender', 'ut_export.py'), p, '--list'])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r'texture +Skins\.Face +16 x 8 +masked')
        r = run([os.path.join('blender', 'ut_export.py'), p, out, '--kind', 'sound'])
        self.assertEqual((r.returncode, os.listdir(out)), (0, ['Skins.Bang.wav']), r.stderr)
        self.assertEqual(run([os.path.join('blender', 'ut_export.py'), p, out, '--only', 'nothing']).returncode, 1)

    def test_extract_assets_works_without_ucc(self):
        cfg = fake_config(self)
        out = os.path.join(self.dir, 'assets')
        code = f'import extract_assets as x; print(x.ucc_export({self.package()!r}, "sound", "wav", {out!r}))'
        r = run(['-c', code], cwd=BLENDER, env={'DD_CONFIG': cfg})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('read without ucc', r.stdout)
        self.assertEqual(os.listdir(out), ['Skins.Bang.wav'])


if __name__ == '__main__':
    unittest.main()
