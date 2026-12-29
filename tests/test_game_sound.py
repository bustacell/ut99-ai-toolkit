"""tools/mapgen/al_sound.py, tools/sound_match.py and tools/take_smooth.py on made-up sounds and pictures."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, 'tools'), os.path.join(ROOT, 'tools', 'mapgen')]
import al_sound                                                                                    # noqa: E402
import sound_match as M                                                                            # noqa: E402
import take_smooth                                                                                 # noqa: E402

FFMPEG = shutil.which('ffmpeg') and shutil.which('ffprobe')


def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()) as o:
        return f(*a), o.getvalue()


class Dir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='sound-test-')
        self.addCleanup(shutil.rmtree, self.dir, True)

    def path(self, name):
        return os.path.join(self.dir, name)


class GameWav(Dir):
    def raw(self, x, closed=True):
        """A float WAV as OpenAL Soft writes it (extensible header); not closed = sizes still 0."""
        d = x.astype('<f4').tobytes()
        fmt = struct.pack('<HHIIHHHHI', 0xFFFE, 2, 44100, 44100 * 8, 8, 32, 22, 32, 3) + struct.pack('<H', 3) + b'\0' * 14
        b = b'RIFF' + struct.pack('<I', 0) + b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(d) if closed else 0) + d
        p = self.path('a.al.wav')
        with open(p, 'wb') as fh:
            fh.write(b)
        return p

    def test_over_full_scale_is_turned_down_not_clipped(self):
        t = np.arange(4410) / 44100
        x = np.stack([2.5 * np.sin(2 * np.pi * 400 * t)] * 2, 1)
        for closed in (True, False):
            src, out = self.raw(x, closed), self.path('a.wav')
            self.assertEqual(quiet(al_sound.main, [src, out])[0], 0)
            with wave.open(out) as w:
                self.assertEqual((w.getnchannels(), w.getframerate(), w.getnframes()), (2, 44100, 4410))
                y = np.frombuffer(w.readframes(4410), '<i2').reshape(-1, 2) / 32767
            np.testing.assert_allclose(y, x * .97 / np.abs(x).max(), atol=1e-4)
            with open(out + '.json') as fh:
                self.assertAlmostEqual(json.load(fh)['start_epoch'], al_sound.created(src) + al_sound.LAG, places=3)

    def test_not_a_wave_file(self):
        with open(self.path('x'), 'wb') as fh:
            fh.write(b'nothing')
        self.assertRaises(ValueError, al_sound.read, self.path('x'))


class Smooth(unittest.TestCase):
    def test_lead_in(self):
        same = np.ones(1200, bool)
        same[[0, 130, 131, 300]] = False                    # still, with a flicker now and then
        same[400:] = np.arange(800) % 2 == 0                # then a take in which every second picture is missing
        self.assertAlmostEqual(take_smooth.lead_in(same, 60), 400, delta=15)
        self.assertEqual(take_smooth.lead_in(np.ones(500, bool), 60), 500)
        self.assertLessEqual(take_smooth.lead_in(np.zeros(500, bool), 60), 1)

    def test_measure(self):
        same = np.zeros(1440, bool)
        self.assertEqual(take_smooth.measure(same, 60, 12)[0::2], (0, 0))
        same[800:811] = True                                # one hang of 11 pictures in the second window
        share, at, hold, where = take_smooth.measure(same, 60, 12)
        self.assertAlmostEqual(share, 11 / 720)
        self.assertEqual((at, round(hold, 3)), (12, round(11 / 60, 3)))
        self.assertAlmostEqual(where, 799 / 60)


@unittest.skipUnless(FFMPEG, 'needs FFmpeg')
class SmoothFilm(Dir):
    def film(self, vf):
        p = self.path('f.mkv')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=60:d=4', '-vf', vf,
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-qp', '0', p], check=True)
        return p

    def test_black_start_is_no_standstill(self):
        code, out = quiet(take_smooth.main, [self.film('tpad=start_duration=3:color=black')])
        self.assertEqual(code, 0, out)
        self.assertIn('after 3.00 s of lead-in', out)

    def test_hang(self):
        code, out = quiet(take_smooth.main, [self.film("tpad=start_duration=1:color=black,loop=loop=20:size=1:start=120,trim=duration=5")])
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r'longest hold 0\.3\d s at (1\.9|2\.0)')


@unittest.skipUnless(FFMPEG and shutil.which('pwsh'), 'needs FFmpeg and PowerShell 7')
class CompleteTake(Dir):
    def test_sound_that_began_first_or_last(self):
        video = self.path('v.mkv')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=60:d=7', '-c:v', 'libx264',
                        '-preset', 'ultrafast', video], check=True)
        for early in (1.5, -.4):                            # seconds the sound runs before the first picture
            x = np.zeros((int((7 + early) * 48000), 2))
            k = int((3 + early) * 48000)                    # a tone at 3 s of the picture
            x[k:k + 4800] = .5 * np.sin(np.arange(4800) * .1)[:, None]
            wav, out = self.path('s.wav'), self.path(f'out{early}.mp4')
            with wave.open(wav, 'wb') as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes((x * 32767).astype('<i2').tobytes())
            with open(wav + '.json', 'w') as fh:
                json.dump({'start_epoch': -early}, fh)
            r = subprocess.run(['pwsh', '-NoProfile', '-File', os.path.join(ROOT, 'tools', 'mapgen', 'Complete-Take.ps1'), '-Video', video,
                                '-OutputPath', out, '-Sound', '-Wav', wav, '-KeepRaw'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            b = subprocess.run(['ffmpeg', '-v', 'error', '-i', out, '-vn', '-af', 'aresample=async=1:first_pts=0', '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], capture_output=True).stdout
            y = np.abs(np.frombuffer(b, '<f4'))
            self.assertAlmostEqual(len(y) / 48000, 6, delta=.1)
            self.assertAlmostEqual(int(np.argmax(y > .2)) / 48000, 3, delta=.03)


@unittest.skipUnless(importlib.util.find_spec('scipy'), 'needs scipy')
class Match(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = np.random.default_rng(4)
        n = int(1.6 * M.SR)
        t = np.arange(n) / M.SR

        def voice(seed):                                    # changing tones: nothing in it repeats
            f = np.repeat(np.random.default_rng(seed).uniform(400, 2500, 40), n // 40 + 1)[:n]
            return np.stack([np.sin(2 * np.pi * np.cumsum(f) / M.SR) * (t < 1.45)] * 2, 1)
        cls.a, cls.b = voice(1), voice(2)
        cls.bed = r.normal(0, .4, (12 * M.SR, 2))

    def found(self, rec, sound):
        return M.find(M.prepare(M.band(rec)), sound)

    def test_finds_the_right_voice_at_the_right_time(self):
        rec = self.bed.copy()
        for at in (2, 7):
            rec[at * M.SR:at * M.SR + len(self.a)] += self.a
        hits = self.found(rec, self.a)
        self.assertEqual([round(h[0], 1) for h in hits], [2.0, 7.0])
        self.assertEqual({h[2:] for h in hits}, {('LR', True)})
        self.assertEqual(self.found(rec, self.b), [])

    def test_cut_off_voice(self):
        rec = self.bed.copy()
        k = int(.8 * M.SR)
        rec[3 * M.SR:3 * M.SR + k] += self.a[:k]
        self.assertEqual([h[3] for h in self.found(rec, self.a)], [False])

    def test_silence_and_empty(self):
        self.assertEqual(self.found(self.bed, np.zeros((M.SR, 2))), [])
        self.assertEqual(self.found(self.bed, np.zeros((0, 2))), [])


if __name__ == '__main__':
    unittest.main()
