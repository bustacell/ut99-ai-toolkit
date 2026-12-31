"""Tests for the staged scenes: the scene file becomes the lines the game package reads, mistakes are named.

    python -m unittest discover -s tests -v
"""
import copy
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'mapgen'))
import stage  # noqa: E402

EXAMPLE = os.path.join(ROOT, 'docs', 'examples', 'stage-face.json')


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8-sig') as f:
        return f.read()


def small(**more):
    return dict({'map': 'CTF-Face', 'seconds': 4, 'shots': [{'at': 0, 'keys': [[0, 0, 0, 100, 0, 0, 80]]}]}, **more)


class StageTest(unittest.TestCase):
    def setUp(self):
        with open(EXAMPLE, encoding='utf-8') as f:
            self.example = json.load(f)

    def test_every_setting_exists_in_the_game_package(self):
        uc = read('ut', 'DDStage', 'Classes', 'DDStageConsole.uc')
        config = set(re.findall(r'\w+', ' '.join(re.findall(r'^var config \S+ ([^;]+);', uc, re.M))))
        fields = set(re.findall(r'\w+', ' '.join(re.findall(r'^\tvar \w+ ([^;]+);', uc.split('struct Figure')[1].split('};')[0], re.M))))
        self.example['sky']['rest'] = [1, 2, 3]
        self.example['events'] = [{'at': 1, 'tag': 'Door1'}]
        lines, _ = stage.plan(self.example)
        self.assertEqual(lines[0], '[DDStage.DDStageConsole]')
        for line in lines[1:]:
            self.assertIn(re.match(r'\w+', line)[0], config)
        for line in lines:
            if line.startswith('G['):
                self.assertLessEqual(set(re.findall(r'(\w+)=', line)), fields)

    def test_limits_match_the_game_package(self):
        uc = read('ut', 'DDStage', 'Classes', 'DDStageConsole.uc')
        for text in (f'vector P[{stage.MAX_KEYS}]', f'Figure G[{stage.MAX_FIGURES}]', f'ShotK[{stage.MAX_SHOTS}]', f'EvT[{stage.MAX_EVENTS}]'):
            self.assertIn(text, uc)

    def test_shots_cover_the_scene(self):
        lines, _ = stage.plan(self.example)
        v = dict(x.split('=', 1) for x in lines[1:])
        self.assertEqual(v['NS'], '3')
        starts = [float(v[f'ShotT[{i}]']) for i in range(3)] + [14]
        for i in range(3):
            keys = int(v[f'ShotE[{i}]']) - int(v[f'ShotK[{i}]'])
            self.assertGreaterEqual(keys * float(v['KDT']) + 1e-6, starts[i + 1] - starts[i])
        self.assertEqual(v['P[0]'], '(X=2728.00,Y=-275.00,Z=-1404.00)')
        last = int(v['ShotE[1]'])                                    # the second flight ends on its last key
        self.assertEqual(v[f'P[{last}]'], '(X=3200.00,Y=-1250.00,Z=-1330.00)')

    def test_a_long_scene_still_fits(self):
        lines, _ = stage.plan(small(seconds=900))
        self.assertLessEqual(int(lines[[x[:2] for x in lines].index('N=')][2:]), stage.MAX_KEYS)

    def test_shot_file(self):
        with tempfile.TemporaryDirectory() as d:
            frames = [{'p': [i, 0, 0], 'at': [i, 100, 0], 'fov': 90, 'roll': 0} for i in range(121)]
            stage.shotfile.save(stage.shotfile.new(frames, 30, 'ut99', 'CTF-Face', 'move'), os.path.join(d, 'move.shot.json'))
            lines, _ = stage.plan(small(shots=[{'at': 0, 'file': 'move.shot.json'}]), d)
            self.assertIn('P[20]=(X=60.00,Y=0.00,Z=0.00)', lines)      # 2 s at 30 pictures a second
            with self.assertRaisesRegex(ValueError, 'lasts 4.0 s'):
                stage.plan(small(seconds=6, shots=[{'at': 0, 'file': 'move.shot.json'}]), d)
            stage.shotfile.save(stage.shotfile.new(frames[7:8], 30, 'ut99', 'CTF-Face', 'still'), os.path.join(d, 'still.shot.json'))
            lines, _ = stage.plan(small(seconds=6, shots=[{'at': 0, 'file': 'still.shot.json'}]), d)      # one frame: stands still
            self.assertEqual({x.split('=', 1)[1] for x in lines if x.startswith('P[')}, {'(X=7.00,Y=0.00,Z=0.00)'})

    def test_mistakes_are_named(self):
        fig = {'who': 'Blake', 'at': [0, 0, 0]}
        for scene, reason in (
                (small(figures=[dict(fig, who='Nobody')]), 'unknown .Nobody'),
                (small(figures=[dict(fig, pose='sleep')]), 'unknown pose'),
                (small(figures=[dict(fig, guns='x')]), 'unknown key guns'),
                (small(figures=[dict(fig, back={'at': 2})]), 'needs a "turn"'),
                (small(figures=[dict(fig, turn={'at': 1, 'seconds': 2}, back={'at': 2})]), 'before the turn is over'),
                (small(figures=[fig] * 17), 'at most 16'),
                (small(sky={'stop': 1, 'brake': 2, 'restart': 2}), 'come to rest'),
                (small(events=[{'at': 1, 'tag': 'a b'}]), 'event tag'),
                (small(shots=[{'at': 1, 'keys': [[0] * 6]}]), 'first shot at 0'),
                (small(shots=[{'at': 0, 'keys': [[0, 0, 0]]}]), '6 to 8 numbers'),
                (small(map='x\nConsole=y'), 'not a map name'),
                (small(sesonds=3), 'unknown key')):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                stage.plan(copy.deepcopy(scene))

    def test_slow_pan_and_turn_animation_get_a_hint(self):
        pan = [[0, 0, 0, 1000, 0, 0], [0, 0, 0, 1000, 35, 0]]          # 2 degrees in 4 s
        _, hints = stage.plan(small(shots=[{'at': 0, 'keys': pan}]))
        self.assertIn('very slowly', ' '.join(hints))
        _, hints = stage.plan(small(shots=[{'at': 0, 'keys': [[0, 0, 0, 1000, 0, 0], [0, 0, 0, 0, 1000, 0]]}]))
        self.assertEqual(hints, [])
        _, hints = stage.plan(small(figures=[{'who': 'Anna', 'at': [0, 0, 0], 'turn': {'at': 1, 'pose': ['TurnLg', 1]}}]))
        self.assertIn('shuffling', ' '.join(hints))

    def test_lead_in(self):
        self.assertEqual(stage.lead_in('black_start:2 black_end:4.0 black_duration:2\nblack_start:14 black_end:16 x'), (4.0, 2.0))
        self.assertIsNone(stage.lead_in('black_start:0 black_end:0.5 x'))

    def test_recorder_knows_the_stage(self):
        ps = read('tools', 'mapgen', 'Film-Map.ps1')
        for text in ('[switch]$Stage', '[switch]$LowDetail', 'ForgeStage ready'):
            self.assertIn(text, ps)
        self.assertIn('Say("ready ', read('ut', 'DDStage', 'Classes', 'DDStageConsole.uc'))


if __name__ == '__main__':
    unittest.main()
