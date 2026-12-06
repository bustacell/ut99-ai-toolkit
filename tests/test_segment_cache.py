"""Segment cache: a segment renders again exactly when its inputs, settings or output change."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from helpers import TOOLS, run, tempdir, write_json

sys.path.insert(0, TOOLS)
import segment_cache as C  # noqa: E402

# a "renderer": copies the input upper-cased plus a setting to {out}; fails when the input says FAIL
RENDER = ("import sys; src, mark, out = sys.argv[1:4]; t = open(src).read()\n"
          "open(out, 'w').write('' if 'FAIL' in t else t.upper() + mark)")


class Cache(unittest.TestCase):
    def setUp(self):
        self.d = tempdir(self)
        self.src = os.path.join(self.d, 'plate.txt')
        self.write('first')
        self.log = []

    def write(self, text):
        with open(self.src, 'w', encoding='utf-8') as f:
            f.write(text)

    def seg(self, mark='!'):
        out = os.path.join(self.d, 'seg.txt')
        return C.Segment('one', out, command=[sys.executable, '-c', RENDER, self.src, mark, '{out}'],
                         inputs=[self.src], settings=dict(mark=mark), cwd=self.d)

    def go(self, seg, **kw):
        return C.run([seg], settle=0, log=self.log.append, **kw)

    def read(self):
        with open(os.path.join(self.d, 'seg.txt'), encoding='utf-8') as f:
            return f.read()

    def test_renders_once_then_skips(self):
        self.assertEqual(self.go(self.seg()), ['one'])
        self.assertEqual(self.read(), 'FIRST!')
        self.assertEqual(self.go(self.seg()), [])
        self.assertTrue(any('up to date' in x for x in self.log))

    def test_changed_input_or_setting_renders_again(self):
        self.go(self.seg())
        self.write('fifth')                    # same size: a size/frame-count check alone would miss it
        self.assertEqual(self.go(self.seg()), ['one'])
        self.assertEqual(self.read(), 'FIFTH!')
        self.assertEqual(self.go(self.seg('?')), ['one'])
        self.assertEqual(self.read(), 'FIFTH?')
        self.assertTrue(any('inputs or settings changed' in x for x in self.log))

    def test_output_without_record_or_deleted_renders_again(self):
        self.go(self.seg())
        os.remove(self.seg().sidecar)
        self.assertEqual(self.go(self.seg()), ['one'])
        os.remove(self.seg().out)
        self.assertEqual(self.go(self.seg()), ['one'])

    def test_failed_render_never_replaces_the_good_output(self):
        self.go(self.seg())
        self.write('FAIL')
        with self.assertRaises(RuntimeError):
            self.go(self.seg())
        self.assertEqual(self.read(), 'FIRST!')
        self.assertFalse(C.status(self.seg(), C.Hasher(self.d))[0])

    def test_missing_input_fails_without_wait_and_dry_run_explains(self):
        os.remove(self.src)
        self.assertEqual(self.go(self.seg(), dry_run=True), ['one'])
        self.assertTrue(any('waiting for plate.txt' in x for x in self.log))
        with self.assertRaises(RuntimeError):
            self.go(self.seg())

    def test_folder_inputs_count_every_file(self):
        plates = os.path.join(self.d, 'plates')
        os.makedirs(plates)
        with open(os.path.join(plates, 'a.txt'), 'w') as f:
            f.write('a')
        s = C.Segment('dir', os.path.join(self.d, 'dir.txt'), build=lambda out: shutil.copy(self.src, out),
                      inputs=[plates, self.src])
        self.assertEqual(C.run([s], settle=0, log=self.log.append), ['dir'])
        self.assertEqual(C.run([s], settle=0, log=self.log.append), [])
        with open(os.path.join(plates, 'b.txt'), 'w') as f:
            f.write('b')
        self.assertEqual(C.run([s], settle=0, log=self.log.append), ['dir'])


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg not installed')
class Video(unittest.TestCase):
    def test_cli_checks_frames_and_size(self):
        d = tempdir(self)
        make = ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=1', '-pix_fmt',
                'yuv420p', '{out}']
        jobs = write_json(os.path.join(d, 'jobs.json'), dict(segments=[
            dict(name='good', out='good.mp4', command=make, frames=24, size=[320, 180]),
            dict(name='short', out='short.mp4', command=make, frames=48)]))
        r = run([os.path.join(TOOLS, 'segment_cache.py'), jobs, '--settle', '0', '--only', 'good'])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(d, 'good.mp4.segment.json')))
        r = run([os.path.join(TOOLS, 'segment_cache.py'), jobs, '--settle', '0'])
        self.assertEqual(r.returncode, 1)
        self.assertIn('24 frames, needs 48', r.stdout)
        self.assertTrue(os.path.exists(os.path.join(d, 'short.partial.mp4')))
        self.assertFalse(os.path.exists(os.path.join(d, 'short.mp4')))
        r = run([os.path.join(TOOLS, 'segment_cache.py'), jobs, '--dry-run', '--settle', '0'])
        self.assertIn('would render: short', r.stdout)


if __name__ == '__main__':
    unittest.main()
