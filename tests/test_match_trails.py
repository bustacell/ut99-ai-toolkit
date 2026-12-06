"""Match trails: a player's path breaks at deaths, gaps, jumps and absences; spectators never count."""
import json
import os
import sys
import unittest

from helpers import TOOLS, run, tempdir

sys.path.insert(0, os.path.join(TOOLS, 'mapgen'))
import match_trails as M  # noqa: E402


def pos(t, *players):
    return f"POS|t={t}|p=" + ';'.join(f'{i}:{x},{y},{z}:1:0,0,0' for i, x, y, z in players)


def scan():
    lines = ['PID|t=0|id=1|team=0|spec=False|name=A', 'PID|t=0|id=2|team=1|spec=False|name=B',
             'PID|t=0|id=9|team=255|spec=True|name=Watcher']
    t = 1.0
    for k in range(10):                                   # player 1 runs, dies, respawns far away
        lines.append(pos(round(t, 2), (1, k * 50, 0, 0), (2, 0, k * 50, 0), (9, k * 50, k * 50, 777)))
        t += 0.25
    lines.append('DEATH|t=3.6|id=1|loc=450,0,0|vel=0,0,0|h=1|flag=-1|from=2|to=1|name=A')
    for k in range(10):
        lines.append(pos(round(t, 2), (1, 2000 + k * 50, 0, 0), (2, 0, 500 + k * 50, 0)))
        t += 0.25
    t += 2.0                                              # a 2 s gap in the recording breaks both
    for k in range(10):
        p2 = (2, 0, 1000 + k * 50, 0) if k < 5 else (2, 5000, 5000, 0)   # player 2 teleports at k = 5
        lines.append(pos(round(t, 2), (1, 2500 + k * 50, 0, 0), p2))
        t += 0.25
    lines.append(pos(round(t, 2), (2, 5000, 5050, 0)))     # player 1 missing from this line: closed
    lines.append(pos(round(t + 0.25, 2), (1, 3000, 0, 0), (2, 99999, 0, 0)))  # out of bounds: dropped
    return lines


class Trails(unittest.TestCase):
    def test_pieces_break_where_the_line_would_lie(self):
        pieces = M.split_tracks(scan())
        p1 = [p for team, p in pieces if team == 0]
        p2 = [p for team, p in pieces if team == 1]
        self.assertEqual([len(p) for p in p1], [10, 10, 10, 1])
        self.assertEqual(p1[1][0][1][0], 2000)            # the respawn starts a new trail
        self.assertEqual(sorted(len(p) for p in p2), [5, 6, 20])   # 20 before the gap, then 5 and the teleport
        self.assertTrue(all(abs(v).max() < 8500 for _, p in pieces for _, v in p))

    def test_spectators_never_count(self):
        self.assertFalse(any(v[2] == 777 for _, p in M.split_tracks(scan()) for _, v in p))

    def test_standing_still_is_tidied(self):
        import numpy as np
        piece = [(i * 0.25, np.array([0.0, 0.0, 0.0]) if i < 5 else np.array([i * 10.0, 0, 0])) for i in range(10)]
        self.assertEqual(len(M.tidy(piece)), 6)

    def test_cli_writes_trails_and_preview(self):
        d = tempdir(self)
        for name in ('CTF-Test_01-02_03-04-05.rich.log', 'CTF-Other_01-02_03-04-05.rich.log'):
            with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                f.write('\n'.join(scan()) + '\n')
        out, png = os.path.join(d, 'trails.json'), os.path.join(d, 'trails.png')
        r = run([os.path.join(TOOLS, 'mapgen', 'match_trails.py'), d, '--map', 'CTF-Test', '--out', out,
                 '--png', png])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out, encoding='utf-8') as f:
            res = json.load(f)
        self.assertEqual(res['matches'], ['CTF-Test_01-02_03-04-05.rich.log'])
        self.assertEqual(sorted(len(t['p']) for t in res['trails']), [10, 10, 10, 20])
        self.assertTrue(os.path.getsize(png) > 0)


if __name__ == '__main__':
    unittest.main()
