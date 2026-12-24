"""tools/weapon_music.py with made-up weapons (bursts of noise), no game content."""
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import unittest
import wave

from helpers import TOOLS, run

sys.path.insert(0, TOOLS)
try:
    import numpy as np
except ImportError:
    wm = None
else:
    import weapon_music as wm

SCORE = """beat 120
bar 2
room 0.5 -60
voice gun  Group.Gun  up 0  pan -1  decay 0.4   # left
voice drum Boom       pan 1  cut 0.2
gun  | A4 F#4:.5 -:.5 | [C5+E5 - |]x2
drum | -:2 | x! <-6> x:.5 x:.5 | -:2 |
"""


def wav_bytes(x, rate, bits):
    """x: float [samples] or [samples, channels]"""
    x = np.asarray(x, float).reshape(len(x), -1)
    if bits == 8:
        pcm = np.round(x * 127 + 128).astype(np.uint8).tobytes()
    elif bits == 16:
        pcm = np.round(x * 32767).astype('<i2').tobytes()
    else:
        pcm = np.round(x * 8388607).astype('<i4').view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    ch = x.shape[1]
    fmt = struct.pack('<HHIIHH', 1, ch, rate, rate * ch * bits // 8, ch * bits // 8, bits)
    body = b'WAVEfmt ' + struct.pack('<I', 16) + fmt + b'junk' + struct.pack('<I', 3) + b'abc\0'
    body += b'data' + struct.pack('<I', len(pcm)) + pcm
    return b'RIFF' + struct.pack('<I', len(body)) + body


@unittest.skipIf(wm is None, 'needs numpy')
class WeaponMusic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix='ut99kit-test-')
        cls.addClassCleanup(shutil.rmtree, cls.dir, True)
        rng = np.random.default_rng(3)
        t = np.arange(11025) / 22050
        burst = rng.uniform(-1, 1, len(t)) * np.exp(-t * 14)
        cls.sounds = os.path.join(cls.dir, 'sounds', 'Pack')
        os.makedirs(cls.sounds)
        late = np.r_[np.zeros(900), burst]               # 41 ms of silence before the shot, as some sounds have
        for name, data in (('Group.Gun', wav_bytes(late * 0.9, 22050, 16)),
                           ('Other.Boom', wav_bytes(burst[:5500] * 0.8, 11025, 8))):
            with open(os.path.join(cls.sounds, name + '.wav'), 'wb') as f:
                f.write(data)

    def score(self, text, *extra):
        p = os.path.join(self.dir, 'score.txt')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return run(['weapon_music.py', p, os.path.join(self.dir, 'out.wav'), '--sounds',
                    os.path.dirname(self.sounds), *extra])

    def test_reads_the_notation(self):
        head, v = wm.read_score(SCORE)
        self.assertEqual((head['beat'], head['bar'], head['room']), (120, 2, (0.5, -60)))
        self.assertEqual([n[:3] for n in v['gun']['notes']], [
            (0, 1, 69), (1, 0.5, 66), (2, 1, 72), (2, 1, 76), (4, 1, 72), (4, 1, 76)])
        self.assertEqual(v['drum']['notes'], [(2, 1, None, wm.ACCENT), (3, 0.5, None, -6), (3.5, 0.5, None, -6)])
        self.assertEqual([wm.midi(n) for n in ('C4', 'Bb3', 'F#5', 'Ebb2')], [60, 58, 78, 38])

    def test_names_the_mistake(self):
        for old, new, said in (('F#4:.5 -:.5', 'F#4:.5', 'gun, bar 1: 1.5 beats instead of 2'),
                               ('A4', 'H4', '"H4" is not a note'), (']x2', '', 'not complete'),
                               ('drum |', 'dram |', '"dram" is neither'),
                               ('Boom', 'Bum', 'the sound Bum is not there'),
                               ('decay 0.4', 'decay long', 'line 4: cannot read'),
                               ('decay', 'delay', 'unknown setting')):
            with self.subTest(said):
                r = self.score(SCORE.replace(old, new, 1))
                self.assertNotEqual(r.returncode, 0)
                self.assertIn(said, r.stderr)
                self.assertNotIn('Traceback', r.stderr)

    def test_in_tune_in_time_and_in_place(self):
        events = os.path.join(self.dir, 'out.json')
        r = self.score(SCORE, '--events', events)
        self.assertEqual(r.returncode, 0, r.stderr)
        with wave.open(os.path.join(self.dir, 'out.wav')) as f:
            self.assertEqual((f.getframerate(), f.getnchannels(), f.getsampwidth()), (48000, 2, 2))
            x = np.frombuffer(f.readframes(f.getnframes()), '<i2').reshape(-1, 2) / 32768
        self.assertLessEqual(np.abs(x).max(), 10 ** (-0.99 / 20))
        with open(events, encoding='utf-8') as f:
            ev = json.load(f)
        self.assertEqual([(e['t'], e['name'], e['note']) for e in ev[:3]],
                         [(0, 'gun', 69), (0.5, 'gun', 66), (1, 'drum', None)])
        gun, drum = x[:, 0], x[:, 1]                     # panned to the two sides
        self.assertLess(np.abs(drum[:40000]).max(), 1e-3)
        for t, note in ((0, 69), (0.5, 66)):
            i = round(t * 48000)
            part = gun[i:i + 12000]
            self.assertGreater(np.abs(part[:480]).max(), 0.05)                                # sounds within 10 ms
            if i:
                self.assertLess(np.abs(gun[i - 480:i]).max(), 0.3 * np.abs(part[:4800]).max())
            power = np.abs(np.fft.rfft(part * np.hanning(len(part)), 1 << 18)) ** 2
            freq = np.fft.rfftfreq(1 << 18, 1 / 48000)
            want = 440 * 2 ** ((note - 69) / 12)
            around = (freq > want * 0.9) & (freq < want * 1.1)
            got = freq[around][np.argmax(power[around])]
            self.assertLess(abs(1200 * math.log2(got / want)), 5)                             # cents

    def test_decodes_the_formats_of_the_game(self):
        for rate, bits, channels in ((11025, 8, 1), (22050, 16, 1), (44100, 16, 2), (48000, 24, 1), (8000, 16, 1)):
            with self.subTest(f'{rate} {bits} {channels}'):
                t = np.arange(rate // 2) / rate
                tone = 0.5 * np.sin(2 * np.pi * 1000 * t)
                x = wm.decode(wav_bytes(np.stack([tone] * channels, 1), rate, bits))
                self.assertAlmostEqual(len(x) / 48000, 0.5, delta=0.001)
                mid = x[4800:19200]
                want = 0.5 * np.sin(2 * np.pi * 1000 * np.arange(4800, 19200) / 48000)
                self.assertLess(np.abs(mid - want).max(), 0.02)
        with self.assertRaises(wm.ScoreError):
            wm.decode(b'OggS' + bytes(200))

    def test_reads_packages(self):
        try:
            from test_ut_export import Builder, ut_export
        except ImportError:
            ut_export = None
        if ut_export is None:
            self.skipTest('needs Pillow')
        b = Builder()
        with open(os.path.join(self.sounds, 'Group.Gun.wav'), 'rb') as f:
            b.file('Sound', 'Gun', 'WAV', f.read(), outer=b.add('Package', 'Group'))
        s = wm.Sounds([b.write(os.path.join(self.dir, 'Pack.u'))])
        self.assertEqual(len(s('gun')), len(wm.Sounds([self.sounds])('Group.Gun')))

    def test_the_example_adds_up(self):
        with open(os.path.join(os.path.dirname(TOOLS), 'docs', 'examples', 'weapon-music', 'shchedryk.txt'),
                  encoding='utf-8') as f:
            head, v = wm.read_score(f.read())
        ends = {n: q['at'] for n, q in v.items()}
        self.assertEqual({ends[n] for n in ('soprano', 'alto', 'tenor', 'bass')}, {99})       # 33 bars of 3 beats
        self.assertTrue(all(e <= 99 for e in ends.values()))


if __name__ == '__main__':
    unittest.main()
