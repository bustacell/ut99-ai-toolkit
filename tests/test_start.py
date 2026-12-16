import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import start  # noqa: E402


def touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'')


class StartTest(unittest.TestCase):
    def test_find_nested_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            game = base / 'UT99' / 'UnrealTournament'
            touch(game / 'System64' / 'UnrealTournament.exe')
            touch(base / 'SomethingElse' / 'System' / 'UnrealTournament.exe')   # name gives no hint: not searched
            self.assertEqual(start.find([base]), [game.resolve()])

    def test_write_keeps_setup_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / 'UnrealTournament'
            touch(game / 'System' / 'UnrealTournament.exe')
            config = root / 'config.json'
            config.write_text(json.dumps({'player': 'Old', 'obsDir': '..\\OBS', 'demoDirs': ['x']}))
            with mock.patch.object(start, 'CONFIG', config), mock.patch.object(start, 'ROOT', root), \
                    mock.patch.object(start, 'find', return_value=[]), redirect_stdout(StringIO()):
                start.main(['--game', str(game), '--player', 'New'])
            cfg = json.loads(config.read_text())
            self.assertEqual((cfg['player'], cfg['utRoot'], cfg['obsDir'], cfg['demoDirs']),
                             ('New', str(game.resolve()), '..\\OBS', ['x']))
            self.assertTrue((root / 'config.json.bak').exists())

    def test_new_config_has_what_ddconfig_needs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            touch(root / 'UT' / 'System' / 'UnrealTournament.exe')
            config = root / 'config.json'
            with mock.patch.object(start, 'CONFIG', config), mock.patch.object(start, 'ROOT', root), \
                    redirect_stdout(StringIO()):
                start.main(['--game', str(root / 'UT')])
            cfg = json.loads(config.read_text())
            self.assertEqual(cfg['player'], 'YourNick')
            self.assertIn('utRoot', cfg)

    def test_refuses_wrong_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(start, 'CONFIG', Path(tmp) / 'config.json'), self.assertRaises(SystemExit):
                start.main(['--game', tmp])
            self.assertFalse((Path(tmp) / 'config.json').exists())


if __name__ == '__main__':
    unittest.main()
