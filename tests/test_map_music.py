"""Map music: synthetic maps and songs (sine tones), no game files. Needs FFmpeg to read the songs (skipped without)."""
import json
import os
import shutil
import subprocess
import sys
import unittest

import numpy as np

from helpers import TOOLS, tempdir

sys.path.insert(0, TOOLS)
import map_music as M  # noqa: E402

RATE = M.RATE


@unittest.skipUnless(shutil.which('ffmpeg'), 'FFmpeg not installed')
class MapMusic(unittest.TestCase):
    def setUp(self):
        d = tempdir(self)
        self.maps, self.music = os.path.join(d, 'maps'), os.path.join(d, 'music')
        os.makedirs(self.maps), os.makedirs(self.music)
        for song, hz in (('Alpha', 220), ('Beta', 330), ('Gamma', 440)):
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', f'sine=frequency={hz}:sample_rate=48000:duration=30',
                            '-ac', '2', os.path.join(self.music, song + '.wav')], check=True)
        for name, songs in (('DM-One', [('Alpha', None)]), ('DM-Two', [('beta', None)]), ('DM-Three', [('Alpha', None)]),
                            ('DM-Twice', [('Alpha', None), ('Beta', None)]), ('DM-Silent', []),
                            ('DM-Section', [('Gamma', 2)])):
            actors = [dict({'class': 'LevelInfo', 'name': f'LevelInfo{i}', 'Song': s}, **({'SongSection': sec} if sec else {}))
                      for i, (s, sec) in enumerate(songs)]
            with open(os.path.join(self.maps, name + '.json'), 'w', encoding='utf-8') as f:
                json.dump({'actors': actors}, f)

    def mix(self, maps, frames=240, **extra):
        plan = dict(fps=24, frames=frames, maps=maps, **extra)
        return M.mix(plan, maps_dir=self.maps, music_dir=self.music)

    def test_exact_length_and_cues(self):
        a, cues = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Two', 'start': 101}], frames=240)
        self.assertEqual(len(a), 240 * RATE // 24)
        self.assertEqual([c['song'] for c in cues], ['Alpha', 'beta'])
        self.assertEqual([c['source'] for c in cues], ['Alpha.wav', 'Beta.wav'])      # case-insensitive lookup
        self.assertAlmostEqual(cues[1]['start_seconds'], 101 / 24, places=6)
        self.assertLessEqual(float(np.max(np.abs(a))), 10 ** (-1.5 / 20) + 1e-6)

    def test_music_changes_at_the_cut(self):
        a, _ = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Two', 'start': 120}])
        cut = 120 * RATE // 24

        def hz(x):
            return int(np.argmax(np.abs(np.fft.rfft(x[:, 0]))) * RATE / len(x))
        self.assertAlmostEqual(hz(a[cut - 30000:cut - 18000]), 220, delta=5)   # before the crossfade: the first song
        self.assertAlmostEqual(hz(a[cut + 18000:cut + 30000]), 330, delta=5)   # after it: the second (4 Hz bins)

    def test_shared_song_runs_on_or_restarts(self):
        a, cues = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Three', 'start': 120}])
        self.assertAlmostEqual(cues[1]['offset_seconds'], 120 / 24, places=4)
        # no crossfade between two stretches of one song: the mix is the song itself, without a seam or a doubling
        song, _ = M.load_song('Alpha', self.music)
        cut, n = 120 * RATE // 24, 4800
        ref = song[cut - n:cut + n] * (np.max(np.abs(a)) / np.max(np.abs(song[:len(a)])))
        self.assertLess(float(np.max(np.abs(a[cut - n:cut + n] - ref))), 1e-3)
        _, cues = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Three', 'start': 120, 'restart': True}])
        self.assertEqual(cues[1]['offset_seconds'], 0)

    def test_song_picks_up_after_other_music(self):
        _, cues = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Two', 'start': 80},
                            {'map': 'DM-Three', 'start': 160}])
        # Alpha was heard at full volume up to where its fade-out began (80 frames minus half the crossfade); its next
        # stretch fades in from there, so the part that only sounded while fading out is heard again
        self.assertAlmostEqual(cues[2]['offset_seconds'], 80 / 24 - 0.275, places=3)

    def test_short_map_gets_a_shorter_crossfade(self):
        a, cues = self.mix([{'map': 'DM-One', 'start': 0}, {'map': 'DM-Two', 'start': 100},
                            {'map': 'DM-One', 'start': 106}], frames=240)
        self.assertEqual(len(a), 240 * RATE // 24)
        self.assertEqual(len(cues), 3)

    def test_errors_are_named(self):
        cases = ((['DM-Missing'], 'not extracted'), (['DM-Twice'], 'more than one LevelInfo'),
                 (['DM-Silent'], 'no Song'), (['DM-Section'], 'section 2'))
        for (name,), text in cases:
            with self.assertRaises(SystemExit) as e:
                self.mix([{'map': name, 'start': 0}])
            self.assertIn(text, str(e.exception))
        a, cues = self.mix([{'map': 'DM-Section', 'start': 0, 'song': 'Gamma', 'offset': 3}])   # by hand: fine
        self.assertEqual(cues[0]['offset_seconds'], 3)
        with self.assertRaises(SystemExit) as e:
            self.mix([{'map': 'DM-One', 'start': 0, 'song': 'Nope'}])
        self.assertIn('no Nope.wav', str(e.exception))
        with self.assertRaises(SystemExit):
            self.mix([{'map': 'DM-One', 'start': 5}])                           # must start at frame 0


if __name__ == '__main__':
    unittest.main()
