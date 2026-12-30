"""tools/mute_sounds.py on made-up packages."""
import contextlib
import io
import os
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import mute_sounds as M  # noqa: E402

ID1, ID2 = '0000000A' * 4, '0000000B' * 4


def wav(samples, bits=8, kind=1):
    fmt = struct.pack('<HHIIHH', kind, 1, 22050, 22050 * bits // 8, bits // 8, bits)
    body = b'WAVEfmt ' + struct.pack('<I', 16) + fmt + b'data' + struct.pack('<I', len(samples)) + samples + b'\0' * (len(samples) & 1)
    return b'RIFF' + struct.pack('<I', len(body)) + body


def package(*sounds, n=10):
    head = struct.pack('<IHH', 0x9E2A83C1, 69, 0) + b'\0' * 28 + struct.pack('<4I', n, n, n, n)
    return head + b''.join(b'name RIFF' + s for s in sounds) + b'the end'


class MuteSounds(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='mute-test-')
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.game, self.out = os.path.join(self.dir, 'UT'), os.path.join(self.dir, 'muted')

    def put(self, rel, data):
        p = os.path.join(self.game, *rel.split('/'))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(data)
        return p

    def run_tool(self, *a, out=None):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as e:
            return M.main([*a, '--game', self.game, '--out', out or self.out]), e.getvalue()

    def test_only_the_samples_change(self):
        got, n = M.mute(package(wav(b'\x01\x02\x03'), wav(b'\x11\x22\x33\x44', 16)))
        self.assertEqual(n, 2)
        self.assertEqual(got, package(wav(b'\x80' * 3), wav(b'\0' * 4, 16)))

    def test_compressed_and_cut_off_sounds(self):
        with self.assertRaisesRegex(ValueError, 'compressed'):
            M.mute(package(wav(b'\x01\x02', 4, 17)))
        cut = package(wav(b'\x01' * 40))[:-20]
        got, n = M.mute(cut)
        self.assertEqual((len(got), n), (len(cut), 1))
        self.assertNotIn(b'\x01\x01', got[-20:])

    def test_by_name_and_from_the_cache(self):
        src = self.put('Sounds/Announcer.uax', package(wav(b'\x01\x02')))
        self.put(f'Cache/{ID2}.uxx', package(wav(b'\x03\x04'), n=11))
        self.put('Cache/cache.ini', f'[Cache]\r\n{ID2}=ServerPack.uax\r\n'.encode())
        self.assertEqual(self.run_tool('announcer', 'ServerPack')[0], 0)
        self.assertEqual(sorted(os.listdir(self.out)), ['Announcer.uax', 'ServerPack.uax'])
        self.assertEqual(M.package_guid(os.path.join(self.out, 'ServerPack.uax')), ID2)
        with open(src, 'rb') as fh:
            self.assertEqual(fh.read(), package(wav(b'\x01\x02')))

    def test_several_versions_need_the_id(self):
        self.put('Sounds/Pack.uax', package(wav(b'\x01\x02')))
        self.put(f'Cache/{ID2}.uxx', package(wav(b'\x03\x04'), n=11))
        self.put('Cache/cache.ini', f'[Cache]\n{ID2}=Pack.uax\n'.encode())
        code, err = self.run_tool('Pack')
        self.assertEqual(code, 1)
        self.assertIn(ID1, err)
        self.assertIn(ID2, err)
        self.assertFalse(os.path.exists(self.out))
        self.assertEqual(self.run_tool(ID2)[0], 0)
        self.assertEqual(M.package_guid(os.path.join(self.out, 'Pack.uax')), ID2)

    def test_never_writes_into_the_game(self):
        src = self.put('Sounds/Announcer.uax', package(wav(b'\x01\x02')))
        code, err = self.run_tool('Announcer', out=os.path.dirname(src))
        self.assertEqual(code, 1)
        self.assertIn('inside the game folder', err)

    def test_nothing_is_written_when_one_is_wrong(self):
        self.put('Sounds/Announcer.uax', package(wav(b'\x01\x02')))
        self.put('Sounds/Empty.uax', package())
        for bad in ('Missing', 'Empty'):
            self.assertEqual(self.run_tool('Announcer', bad)[0], 1)
        self.assertFalse(os.path.exists(self.out))


if __name__ == '__main__':
    unittest.main()
