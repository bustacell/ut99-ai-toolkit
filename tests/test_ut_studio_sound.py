"""tools/blender/ut_studio_sound.py with made-up sounds, no game content."""
import json
import math
import os
import re
import shutil
import subprocess
import types
import unittest
from unittest import mock

from helpers import TOOLS, run, tempdir
from test_ut_export import Builder
from test_ut_studio import BLENDER, no_gl, us
from test_weapon_music import wav_bytes

if us is not None:
    import numpy as np
    import ut_studio_sound as snd
    SR = snd.SR

FFMPEG = shutil.which('ffmpeg') and shutil.which('ffprobe')
TOOL = os.path.join(BLENDER, 'ut_studio_film.py')


class Film:
    """What the sound needs of a film: shots (name, seconds, sounds), here with a camera that never moves"""
    fps, room = 50, None

    def __init__(self, *shots, music=(), only=None):
        self.shots, self.sounds = {n: (s, None) for n, s, _ in shots}, {n: list(x) for n, _, x in shots}
        self.music, self.only = list(music), only or list(self.shots)

    def pictures(self, name):
        return round(self.shots[name][0] * self.fps)

    def shot(self, name):
        return types.SimpleNamespace(sounds=self.sounds[name], room=self.room), lambda t: us.Camera((100, 0, 0), (0, 0, 0), 60)


def level(x):
    """dB of the mean power"""
    return 10 * math.log10((np.asarray(x) ** 2).mean() + 1e-20)


def tone(x, hz):
    """dB of one frequency in it"""
    t = np.arange(len(x)) / SR
    return 20 * math.log10(abs((x * np.hanning(len(x)) * np.exp(-2j * np.pi * hz * t)).sum()) / len(x) + 1e-12)


class Case(unittest.TestCase):
    """A UT folder with one package of sounds"""

    def setUp(self):
        self.folder = tempdir(self)
        self.ut, rng, t = os.path.join(self.folder, 'UT'), np.random.default_rng(5), np.arange(22050) / 22050
        noise, b = rng.uniform(-1, 1, 22050), Builder()
        group = b.add('Package', 'Group')
        for name, x in (('Bang', np.r_[np.zeros(1764), noise[:6000] * np.exp(-t[:6000] * 14)]),     # 80 ms of silence first
                        ('Hiss', noise * 0.3), ('Hum', 0.6 * np.sin(2 * np.pi * 221 * t)),
                        ('Swell', noise[:11025] * np.r_[np.linspace(0, 1, 8820), np.zeros(2205)] ** 2)):
            b.file('Sound', name, 'wav', wav_bytes(x, 22050, 16), outer=group)
        os.makedirs(os.path.join(self.ut, 'Sounds'))
        b.write(os.path.join(self.ut, 'Sounds', 'Pack.uax'))


@unittest.skipIf(us is None, 'needs numpy and OpenCV')
class Mix(Case):
    def mix(self, *shots, **kw):
        return snd.mix(Film(*shots, **kw), self.folder, self.ut, log=lambda *a: None)

    def test_a_sound_is_heard_at_its_second_of_its_shot(self):
        whole, _, said = self.mix(('a', 1.5, [snd.Sound(np.float32(0.2), 'Pack.Group.Bang')]),
                                  ('b', 2, [snd.Sound(1.0, 'Pack.Bang'), snd.Sound(0.5, 'pack.group.bang', -60)]))
        self.assertEqual(whole.shape, (round(3.5 * SR), 2))
        self.assertEqual([e['t'] for e in json.loads(json.dumps(said))], [0.2, 2.0, 2.5])      # seconds of the film
        for t in (0.2, 2.5):
            i = round(t * SR)
            self.assertLess(level(whole[i - 4800:i - 480]), -60)
            self.assertGreater(level(whole[i + 144:i + 960]), -30)

    def test_loudest_moment_and_end(self):
        swell, backwards = (self.mix(('a', 2, [snd.Sound(1, name, **kw)]))[0][:, 0]
                            for name, kw in (('Pack.Swell', dict(peak=True)), ('Pack.Bang', dict(reverse=True))))
        self.assertAlmostEqual(np.argmax(np.convolve(swell ** 2, np.ones(960), 'same')) / SR, 1.0, delta=0.02)
        self.assertAlmostEqual(np.nonzero(np.abs(backwards) > 1e-6)[0].max() / SR, 1.0, delta=0.005)

    def test_hits_too_close_to_tell_apart_are_not_measured(self):
        said = [dict(t=t, level=v, voice=False, loop=False) for t, v in ((1, -19), (1.06, -14), (2, -18), (2.1, -30), (3, -18),
                                                                          (3, -26), (4, -18))]
        said.append(dict(t=4.05, level=-10, voice=True, loop=False))
        self.assertEqual([(e['t'], e['level']) for e in snd.hits(said)], [(2, -18), (3, -18), (3, -26), (4, -18)])

    def test_only_some_shots(self):
        shots = ('a', 1, [snd.Sound(0.2, 'Pack.Bang')]), ('b', 2, [snd.Sound(1.0, 'Pack.Bang')])
        whole, _, said = self.mix(*shots, only=['b'])
        self.assertEqual((len(whole), [e['t'] for e in said]), (2 * SR, [1.0]))
        np.testing.assert_allclose(whole[SR:], self.mix(*shots)[0][2 * SR:], atol=1e-6)

    def test_level_and_side(self):
        for kw, left, right in ((dict(), 0, 0), (dict(pan=-1), 3, None), (dict(at=(0, 57.7, 0)), None, 2.8),
                                (dict(at=(0, 57.7, 0), pan=-1), None, 2.8), (dict(at=(200, 0, 0)), 0, 0)):
            x = self.mix(('a', 3, [snd.Sound(0.5, 'Pack.Hiss', -20, loop=2.0, **kw)]))[0]
            self.assertAlmostEqual(snd.loudness(x[SR:2 * SR]), -20, delta=0.3)
            middle = level(x[SR:2 * SR])
            for side, want in ((0, left), (1, right)):
                if want is not None:
                    self.assertAlmostEqual(level(x[SR:2 * SR, side]) - middle, want, delta=0.3)

    def test_a_moving_sound_changes_its_side(self):
        x = self.mix(('a', 3, [snd.Sound(0, 'Pack.Hiss', loop=3.0, at=lambda t: (0, 40 * (t - 1.5), 0))]))[0]
        turn = [level(x[a:a + SR // 2, 1]) - level(x[a:a + SR // 2, 0]) for a in (0, 5 * SR // 4, 5 * SR // 2)]
        self.assertLess(turn[0], -5)
        self.assertAlmostEqual(turn[1], 0, delta=1)
        self.assertGreater(turn[2], 5)

    def test_a_loop_has_no_click(self):
        x = self.mix(('a', 3, [snd.Sound(0, 'Pack.Hum', loop=3.0, low=None)]))[0][:, 0]
        steps = np.abs(np.diff(x[4800:-4800]))
        self.assertLess(steps.max(), 1.02 * np.quantile(steps, 0.99))

    def test_filter_sub_and_pitch(self):
        def one(**kw):
            return self.mix(('a', 2, [snd.Sound(0, 'Pack.Hum', -20, **kw)]))[0][:SR, 0]
        self.assertGreater(tone(one(up=12), 442), tone(one(up=12), 221) + 40)
        self.assertGreater(tone(one(sub=0)[:SR // 2], 45), tone(one()[:SR // 2], 45) + 40)
        high = [self.mix(('a', 2, [snd.Sound(0, 'Pack.Hiss', high=hz)]))[0][:SR, 0] for hz in (None, 700)]
        power = [np.abs(np.fft.rfft(x))[4000:].sum() for x in high]
        self.assertLess(power[1], 0.1 * power[0])

    def test_everything_makes_room_for_a_voice(self):
        hum, voice = snd.Sound(0, 'Pack.Hum', -26, loop=4.0), snd.Voice(1.5, 'Pack.Hiss')
        whole, effects, said = self.mix(('a', 4, [hum, voice]))
        alone = self.mix(('a', 4, [hum]))[0]
        down = [tone(effects[a:a + SR // 4, 0], 221) - tone(alone[a:a + SR // 4, 0], 221)
                for a in (SR // 2, round(1.5 * SR), 2 * SR, 7 * SR // 2)]
        np.testing.assert_allclose(down, (0, snd.DUCK['effects'], snd.DUCK['effects'], 0), atol=0.2)
        self.assertEqual([e['voice'] for e in said], [False, True])

    def test_steps_differ_from_each_other(self):
        s = snd.steps([0.1, 0.4, 0.7, 1.0], level=-30, pan=0.5)
        self.assertEqual([x.name[-1] for x in s], ['2', '4', '5', '2'])
        self.assertEqual(len({(x.level, x.up) for x in s}), 4)
        self.assertTrue(all(abs(x.level + 30) <= 1.5 and x.pan == 0.5 for x in s))

    def test_the_hall_rings_on(self):
        shot = 'a', 2, [snd.Sound(0.2, 'Pack.Bang')]
        dry = self.mix(shot)[0]
        with mock.patch.object(Film, 'room', (1.0, -10)):
            wet = self.mix(shot)[0]
        self.assertLess(level(dry[int(0.7 * SR):SR]), -90)
        self.assertGreater(level(wet[int(0.7 * SR):SR]), -70)

    def test_mistakes_are_named(self):
        with open(os.path.join(self.folder, 'still.wav'), 'wb') as f:
            f.write(wav_bytes(np.zeros((22050, 2)), 22050, 16))
        for sounds, music, said in (([snd.Sound(0, 'Pack.Bong')], [], 'Bong is not there'),
                                    ([snd.Sound(0, 'Nack.Bang')], [], 'no package Nack'),
                                    ([snd.Sound(0, 'gone.wav')], [], 'gone.wav: no such file'),
                                    ([snd.Sound(2.5, 'Pack.Bang')], [], 'the shot a has only 2 s'),
                                    ([snd.Sound(0, 'Pack.Hum', low=9000, high=30)], [], 'silent between low and high'),
                                    ([], [snd.Song('x', begin='c')], 'a song needs the shot c, there are: a'),
                                    ([], [snd.Song('x', begin=('a', 1), end=('a', 0.5))], 'ends before it begins'),
                                    ([], [snd.Song('still.wav', start=0.5)], 'still.wav is silent from its second 0.5')):
            with self.subTest(said), self.assertRaisesRegex(SystemExit, said):
                self.mix(('a', 2, sounds), music=music)
        with self.assertRaisesRegex(SystemExit, 'nothing to hear'):
            snd.master(self.mix(('a', 2, []))[0])

    def test_peak_between_the_samples(self):
        t = np.arange(SR) / SR
        x = np.stack([0.9 * np.sin(2 * np.pi * SR / 4 * t + math.pi / 4)] * 2, 1)             # samples reach only 0.64
        self.assertAlmostEqual(snd.peaks(x)[100:900].max(), 0.9, delta=0.02)
        quiet = snd.limit(x, snd.peaks(x), -6)[0]
        self.assertLess(snd.peaks(quiet)[100:900].max(), snd.db(-5.9))

    def master_of_a_wild_mix(self):
        rng = np.random.default_rng(2)
        x = rng.standard_normal((12 * SR, 2)) * 0.02
        for a in range(SR, 11 * SR, SR):
            x[a:a + 2400] *= np.linspace(25, 1, 2400)[:, None]
        return snd.master(x)[0]

    def test_master_reaches_its_loudness_and_keeps_its_peak(self):
        y = self.master_of_a_wild_mix()
        self.assertAlmostEqual(snd.loudness(y), -14, delta=0.1)
        self.assertLess(20 * math.log10(snd.peaks(y).max()), -1.2)

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_ffmpeg_measures_the_same(self):
        path = os.path.join(self.folder, 'wild.wav')
        snd.wm.write_wav(path, self.master_of_a_wild_mix())
        r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-af', 'ebur128=peak=true', '-f', 'null', '-'],
                           capture_output=True, text=True)
        end = r.stderr[r.stderr.rindex('Summary'):]
        self.assertAlmostEqual(float(re.search(r'I:\s+(\S+) LUFS', end)[1]), -14, delta=0.2)
        self.assertLessEqual(float(re.search(r'Peak:\s+(\S+) dBFS', end)[1]), -1)

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_a_song_from_a_file_between_two_moments(self):
        t = np.arange(2 * 22050) / 22050
        with open(os.path.join(self.folder, 'song.wav'), 'wb') as f:
            f.write(wav_bytes(np.stack([np.sin(2 * np.pi * 330 * t)] * 2, 1) * 0.5, 22050, 16))
        song = snd.Song('song.wav', -24, begin=('a', 0.5), end='c', fade=(0.01, 0.01))
        voice = snd.Voice(1.0, 'Pack.Hiss', text='hiss')
        whole, effects, _ = self.mix(('a', 1, []), ('b', 3, [voice]), ('c', 1, []), music=[song])
        self.assertLess(level(whole[:int(0.49 * SR)]), -90)
        self.assertLess(level(whole[int(4.01 * SR):]), -90)
        self.assertEqual(np.abs(effects).max(), 0)
        loud = [tone(whole[int(a * SR):int((a + 0.3) * SR), 0], 330) for a in (0.7, 2.3, 3.6)]                 # it loops
        self.assertAlmostEqual(loud[1] - loud[0], snd.DUCK['music'], delta=1)
        self.assertAlmostEqual(loud[2] - loud[0], 0, delta=0.5)

    def test_subtitles_never_overlap(self):
        said = [dict(t=1.0, seconds=0.2, text='One.'), dict(t=5.0, seconds=9.0, text='Two.'), dict(t=7.5, seconds=1, text=None),
                dict(t=3659.9996, seconds=1.0, text='Three.')]
        self.assertEqual(snd.subtitles(said).split('\n\n')[:3], [
            '1\n00:00:01,000 --> 00:00:02,000\nOne.', '2\n00:00:05,000 --> 00:00:14,300\nTwo.',
            '3\n01:01:00,000 --> 01:01:01,300\nThree.\n'])
        self.assertIn('00:00:05,000 --> 00:00:06,000', snd.subtitles([said[1], dict(t=6.0, seconds=1, text='Now.')]))


SCRIPT = '''
import sys
sys.path.insert(0, {tools!r})
import numpy as np
from ut_studio import Camera, Model
from ut_studio_sound import Song, Sound, Voice
FPS, SAMPLES, UT = 50, 1, {ut!r}
def shot(stage):
    v = np.array([[0, -8, -8], [0, 8, -8], [0, 0, 8]], float)
    stage.add(Model(v[None], [(0, 1, 2)], np.zeros((1, 3, 2)), round=1))
    flash = 0.62
    stage.sounds = [Sound(flash, 'Pack.Bang', -14, at=(0, 20, 0), sub=0), Voice(1.4, 'Pack.Hiss', text='Hiss!')]
    def scene(t):
        stage.exposure = 0.3 if t < flash else 1.2
        return Camera((60, 0, 0), (0, 0, 0))
    return scene
SHOTS = [('one', 1.0, lambda stage: lambda t: Camera((60, 0, 0), (0, 0, 0))), ('two', 3.0, shot)]
MUSIC = [Song('song.wav', -30)]
'''


@unittest.skipIf(no_gl(), no_gl())
@unittest.skipUnless(FFMPEG, 'needs FFmpeg')
class WholeFilm(Case):
    def test_what_is_seen_is_heard(self):
        """From the film file to the finished film, and the sync check has the last word"""
        script, mix, out = (os.path.join(self.folder, n) for n in ('film.py', 'mix.wav', 'out.mp4'))
        with open(script, 'w', encoding='utf-8') as f:
            f.write(SCRIPT.format(tools=BLENDER, ut=self.ut))
        with open(os.path.join(self.folder, 'song.wav'), 'wb') as f:
            f.write(wav_bytes(0.4 * np.sin(2 * np.pi * 330 * np.arange(22050) / 22050), 22050, 16))
        size = ['--size', '320x180']
        for job in (['sound', mix], ['work', os.path.join(self.folder, 'pieces'), *size],
                    ['join', os.path.join(self.folder, 'pieces'), out, *size, '--audio', mix]):
            r = run([TOOL, script, *job])
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        base = mix[:-4]
        with open(base + '.json', encoding='utf-8') as f:
            self.assertEqual([(e['name'], e['t']) for e in json.load(f)], [('two: Pack.Bang', 1.62)])
        with open(base + '.srt', encoding='utf-8') as f:
            self.assertIn('00:00:02,400 --> ', f.read())
        r = run([os.path.join(TOOLS, 'av_sync.py'), out, '--at', base + '.json', '--audio', base + '_effects.wav'])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, r'picture +1\.62\d +sound +1\.6\d\d')


if __name__ == '__main__':
    unittest.main()
