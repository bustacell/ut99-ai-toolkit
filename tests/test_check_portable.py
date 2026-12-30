"""Portable Blender edits, with a real sequencer round trip when Blender is on PATH."""
import shutil
import subprocess
import sys
import unittest
import wave
from pathlib import Path

from helpers import TOOLS, tempdir

sys.path.insert(0, str(Path(TOOLS) / 'blender'))
import check_portable as C  # noqa: E402


class Portable(unittest.TestCase):
    def test_only_nonempty_relative_files_inside_the_project(self):
        root = Path(tempdir(self)).resolve()
        (root / 'audio').mkdir()
        (root / 'audio' / 'mix.wav').write_bytes(b'a')
        (root / 'empty').touch()
        self.assertIsNone(C.problem(root, '//audio/mix.wav'))
        self.assertIsNone(C.problem(root, r'//audio\mix.wav'))
        for raw in ['//audio/missing.wav', '//empty', '//audio', '//../mix.wav', 'mix.wav',
                    str(root / 'audio' / 'mix.wav'), 'D:/audio/mix.wav', '//D:/mix.wav']:
            with self.subTest(raw=raw):
                self.assertTrue(C.problem(root, raw))

    def test_only_files_blender_really_ships_are_bundled(self):
        own = Path(tempdir(self)) / 'datafiles' / 'assets'
        (own / 'brushes').mkdir(parents=True)
        (own / 'brushes' / 'essentials.blend').write_bytes(b'a')
        self.assertTrue(C.bundled(r'//..\..\blender\5.2\datafiles\assets\brushes\essentials.blend', [own]))
        for raw in ['//../datafiles/assets/brushes/mine.blend', '//../essentials.blend',
                    '//../datafiles/assets/../assets/brushes/essentials.blend', '//../datafiles/assets/']:
            with self.subTest(raw=raw):
                self.assertFalse(C.bundled(raw, [own]))

    @unittest.skipUnless(shutil.which('blender'), 'needs Blender')
    def test_relocated_edit_with_a_sound_strip(self):
        base = Path(tempdir(self))
        folder = base / 'source'
        folder.mkdir()
        with wave.open(str(folder / 'mix.wav'), 'wb') as sound:
            sound.setparams((1, 2, 48000, 0, 'NONE', ''))
            sound.writeframes(bytes(96000))
        blender = ['blender', '--background', '--factory-startup', '--disable-autoexec', '-t', '1']
        create = """
import bpy, os
editor = bpy.context.scene.sequence_editor_create()
strips = editor.strips if hasattr(editor, 'strips') else editor.sequences
strip = strips.new_sound('mix', os.path.abspath('mix.wav'), 1, 1)
strip.sound.filepath = '//mix.wav'
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath('unsafe.blend'), relative_remap=False)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath('edit.blend'), relative_remap=False)
"""
        subprocess.run(blender + ['--python-exit-code', '1', '--python-expr', create],
                       cwd=folder, stdout=subprocess.PIPE, check=True)
        moved = base / 'fresh copy'
        shutil.copytree(folder, moved)

        def check(name):
            return subprocess.run(blender + [str(moved / name), '--python-exit-code', '1', '-P', C.__file__],
                                  cwd=base, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        # A file still present at its old absolute path must not make the edit pass.
        bad = check('unsafe.blend')
        self.assertNotEqual(bad.returncode, 0, bad.stdout)
        self.assertIn('FAIL absolute', bad.stdout)
        good = check('edit.blend')
        self.assertEqual(good.returncode, 0, good.stdout)
        (moved / 'mix.wav').unlink()
        missing = check('edit.blend')
        self.assertNotEqual(missing.returncode, 0, missing.stdout)
        self.assertIn('FAIL missing file', missing.stdout)
