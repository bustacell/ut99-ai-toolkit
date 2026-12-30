"""YouTube delivery: the text checks (no media) and one small end-to-end delivery (needs FFmpeg, skipped without)."""
import json
import os
import shutil
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path

from helpers import TOOLS, run, tempdir

sys.path.insert(0, TOOLS)
import youtube_delivery as Y  # noqa: E402

KIT = """TITLE
A Film About Maps

Alternatives:
- Another title

DESCRIPTION
Nine maps in one take.

{chapters}

Made with the toolkit.

TAGS
UT99, Unreal Tournament, map flythrough

THUMBNAILS (1280x720, the 4K ones beside them)
1. thumb1.jpg   a note, with commas, that must not count as a tag
"""


class Listing(unittest.TestCase):
    def write(self, chapters='00:00 Intro\n00:12 Fractal\n00:30 Face', **swap):
        p = os.path.join(tempdir(self), 'kit.txt')
        text = KIT.format(chapters=chapters)
        for a, b in swap.items():
            text = text.replace(a.replace('_', ' '), b)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return p

    def test_good_kit_passes(self):
        info, p = Y.check_listing(self.write(), duration=60)
        self.assertEqual(p, [])
        self.assertEqual((info['title'], info['tags'], info['chapters']), ('A Film About Maps', 3, 3))

    def test_a_heading_with_a_note_ends_the_tags(self):
        self.assertIn('THUMBNAILS', Y.read_listing(self.write()))
        self.assertEqual(Y.check_listing(self.write())[0]['tags'], 3)

    def test_short_first_chapter_is_caught(self):
        p = Y.check_listing(self.write('00:00 Intro\n00:07 Fractal\n00:30 Face'), duration=60)[1]
        self.assertTrue(any('"Intro" lasts 7 s' in x for x in p), p)

    def test_chapter_rules(self):
        self.assertTrue(any('00:00' in x for x in Y.check_chapters([(5, 'a'), (20, 'b'), (40, 'c')])))
        self.assertTrue(any('at least 3' in x for x in Y.check_chapters([(0, 'a'), (20, 'b')])))
        self.assertTrue(any('"c" lasts 5 s' in x for x in Y.check_chapters([(0, 'a'), (20, 'b'), (40, 'c')], 45)))
        self.assertEqual(Y.check_chapters([]), [])
        self.assertEqual(Y.chapters_in('1:02:03 Finale\nnot 1:2 a chapter'), [(3723, 'Finale')])

    def test_youtube_counts_tags_with_quotes_and_commas(self):
        tags = ', '.join(f'tag number {i:03d}' for i in range(40))      # 40 x (14 + 2 quotes) + 39 commas
        p = Y.check_listing(self.write(**{'UT99, Unreal Tournament, map flythrough': tags}))[1]
        self.assertTrue(any('679 characters' in x and 'first 29 of 40' in x for x in p), p)

    def test_angle_brackets_and_long_title(self):
        p = Y.check_listing(self.write(**{'Nine maps in one take.': 'a <b> c', 'A Film About Maps': 'x' * 101}))[1]
        self.assertTrue(any('< or >' in x for x in p), p)
        self.assertTrue(any('101 characters' in x for x in p), p)


class Captions(unittest.TestCase):
    def test_bad_cues_and_duplicate_languages(self):
        path = Path(tempdir(self), 'film.srt')
        spec = 'eng=' + str(path)
        cue = '1\n00:00:00,500 --> 00:00:01,500\nHello\n'
        for bad in ['', cue.replace('Hello', ''), cue.replace('01,500', '02,010'),
                    cue + '\n' + cue.replace('1\n', '2\n'), cue + '\nbroken']:
            with self.subTest(bad=bad):
                path.write_text(bad, encoding='utf-8')
                self.assertRaises(ValueError, Y.caption_inputs, [spec], 2)
        path.write_text(cue, encoding='utf-8')
        self.assertRaises(ValueError, Y.caption_inputs, [spec, spec], 2)
        self.assertRaises(ValueError, Y.caption_inputs, [spec[1:]], 2)


class PictureFaults(unittest.TestCase):
    def test_dropped_black_frames_but_not_fades_or_ends(self):
        luma = [16] * 3 + [90] * 5 + [16] + [90] * 5 + [16, 16] + [90] * 3 + [16] * 10 + [90] * 3 + [16] * 2
        runs, _ = Y.picture_faults(luma)
        self.assertEqual(runs, [(8, 1), (14, 2)])     # the 10-frame black card and the black start/end pass

    def test_a_quick_dip_between_shots_is_no_drop(self):
        # measured on a real film: the picture ramps down, one black frame, the next shot (a cut, not a fault)
        self.assertEqual(Y.picture_faults([41.0, 33.0, 26.3, 21.1, 17.5, 32.7, 32.8, 33.0])[0], [])
        self.assertEqual(Y.picture_faults([33.0, 33.1, 32.9, 33.0, 17.5, 32.7, 32.8, 33.0])[0], [(4, 1)])

    def test_one_frame_blip_but_not_a_cut(self):
        luma = [80, 80, 80, 86, 80, 80, 120, 120, 120, 76, 120, 120]
        _, blips = Y.picture_faults(luma)
        self.assertEqual(blips, [(3, 6.0), (9, -44.0)])   # the cut 80 -> 120 at frame 6 is not a blip

    def test_eval_rate(self):
        self.assertAlmostEqual(Y.eval_rate('30000/1001'), 29.97, 2)
        self.assertEqual(Y.eval_rate(None), 0.0)
        self.assertEqual(Y.eval_rate('0/0'), 0.0)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg not installed')
class Delivery(unittest.TestCase):
    def test_optional_captions_round_trip_and_leave_tail_intact(self):
        d = Path(tempdir(self))
        master, out = d / 'test.mp4', d / 'out'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=5',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=5',
                        '-c:v', 'libx264', '-c:a', 'aac', master], check=True)
        en, de = d / 'film.en.srt', d / 'film.de.srt'
        cue = '1\n00:00:00,125 --> 00:00:01,500\nHello\nagain!\n'
        en.write_bytes(cue.replace('\n', '\r\n').encode('utf-8-sig'))
        de.write_text(cue.replace('Hello\nagain!', 'Grüße!') + '\n2\n00:00:02,000 --> 00:00:03,005\nEnde\n',
                      encoding='utf-8')
        specs = ['eng=' + str(en), 'deu=' + str(de)]
        r = run([os.path.join(TOOLS, 'youtube_delivery.py'), str(master), '--out', str(out),
                 '--caption', specs[0], '--caption', specs[1], '--zip'])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rep = json.loads((out / 'verification.json').read_text(encoding='utf-8'))
        self.assertEqual(rep['picture']['frames'], 120)
        self.assertEqual(rep['captions']['deu']['cues'], 2)
        with zipfile.ZipFile(rep['kit_zip']) as z:
            for path in [en, de]:
                self.assertEqual(z.read(path.name), path.read_bytes())
        movie = str(out / 'test_youtube.mp4')
        streams = Y.probe(movie)['streams']
        self.assertEqual([s['tags']['language'] for s in streams if s['codec_type'] == 'subtitle'], ['eng', 'deu'])
        en.write_text(cue.replace('Hello', 'Different'), encoding='utf-8')
        self.assertIn('eng cue 1', Y.check_captions(movie, streams, Y.caption_inputs(specs, 5))[0])
        en.write_text(cue.replace('00,125', '00,225'), encoding='utf-8')
        self.assertIn('eng cue 1', Y.check_captions(movie, streams, Y.caption_inputs(specs, 5))[0])

    def test_a_dropped_black_frame_fails_a_fade_passes(self):
        d = tempdir(self)
        master = os.path.join(d, 'film.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=4', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=48000:duration=4', '-vf',
                        "drawbox=enable='eq(n,40)':c=black:t=fill,fade=t=out:st=3:d=1", '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', master], check=True)
        out = os.path.join(d, 'up')
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['result'], 'failed')
        self.assertEqual(rep['picture_scan']['black_drops'], [{'at': '1.67 s (frame 40)', 'frames': 1}])
        self.assertTrue(any('black frame' in p for p in rep['problems']), rep['problems'])
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out, '--no-picture-scan'])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['result'], 'passed')

    def test_small_film_is_delivered_and_verified(self):
        d = tempdir(self)
        master = os.path.join(d, 'film.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=4', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=48000:duration=4', '-c:v', 'libx264', '-pix_fmt',
                        'yuv420p', '-c:a', 'aac', '-shortest', master], check=True)
        out = os.path.join(d, 'up')
        r = run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out, '--thumb-times', '1,2,3'])
        self.assertTrue(os.path.exists(os.path.join(out, 'verification.json')), r.stdout + r.stderr)
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['result'], 'passed', r.stdout + r.stderr)
        self.assertEqual(rep['picture']['frames'], 96)
        self.assertLessEqual(rep['audio']['true_peak_dbtp'], -1.0)
        self.assertTrue(rep['fast_start'])
        self.assertEqual([t['size'] for t in rep['thumbnails']], [[1280, 720]] * 3)   # frames scaled to 1280 wide
        self.assertTrue(os.path.exists(os.path.join(out, 'film_youtube.mp4')))
        # a thumbnail that is too small fails the run, and the upload stays a partial file
        small = os.path.join(d, 'small.jpg')
        subprocess.run(['ffmpeg', '-v', 'error', '-i', master, '-frames:v', '1', small], check=True)
        out2 = os.path.join(d, 'up2')
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out2, '--thumbs', small])
        with open(os.path.join(out2, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['result'], 'failed')
        self.assertTrue(any('at least 1280x720' in p for p in rep['problems']), rep['problems'])
        self.assertTrue(os.path.exists(os.path.join(out2, 'film_youtube.partial.mp4')))
        self.assertFalse(os.path.exists(os.path.join(out2, 'film_youtube.mp4')))

    def test_listing_chapters_reference_clip_and_kit_zip(self):
        d = tempdir(self)
        master = os.path.join(d, 'film.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=36', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=48000:duration=36', '-c:v', 'libx264', '-pix_fmt',
                        'yuv420p', '-c:a', 'aac', '-shortest', master], check=True)
        clip = os.path.join(d, 'clip.mp4')        # seconds 20-24 of the film, as the "source recording"
        subprocess.run(['ffmpeg', '-v', 'error', '-ss', '20', '-i', master, '-t', '4', '-an', '-c:v', 'libx264',
                        '-crf', '12', clip], check=True)
        kit = os.path.join(d, 'kit.txt')
        with open(kit, 'w', encoding='utf-8') as f:
            f.write(KIT.format(chapters='00:00 Intro\n00:12 Fractal = map\n00:24 Face'))
        srt = os.path.join(d, 'film.en.srt')
        with open(srt, 'w', encoding='utf-8') as f:
            f.write('1\n00:00:01,000 --> 00:00:02,000\nHello\n')
        out = os.path.join(d, 'up')
        args = [os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out, '--listing', kit,
                '--chapters-from-listing', '--thumb-times', '1,2,3', '--reference', clip]
        r = run(args + ['--ref-at', '20', '--zip', '--extra', srt])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['result'], 'passed', r.stdout + r.stderr)
        self.assertEqual(rep['embedded_chapters'], 3)
        self.assertEqual(Y.embedded_chapters(Y.probe(os.path.join(out, 'film_youtube.mp4'))),
                         [(0, 'Intro'), (12, 'Fractal = map'), (24, 'Face')])
        self.assertEqual(rep['reference']['frames'], 96)
        self.assertLess(rep['reference']['max_difference'], 4)
        with zipfile.ZipFile(rep['kit_zip']) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(sorted(z.namelist()), sorted(['film_youtube.mp4', 'kit.txt', 'film_thumb1.jpg',
                             'film_thumb2.jpg', 'film_thumb3.jpg', 'film.en.srt', 'verification.json']))
        # the same clip placed three seconds off is caught, and no kit ZIP is written
        os.remove(rep['kit_zip'])
        out2 = os.path.join(d, 'up2')
        run(args[:3] + [out2] + args[4:] + ['--ref-at', '17', '--zip'])
        with open(os.path.join(out2, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['result'], 'failed')
        self.assertTrue(any(p.startswith('reference: frame') for p in rep['problems']), rep['problems'])
        self.assertFalse(os.path.exists(os.path.join(d, 'film-YouTube-Kit.zip')))

    def test_master_chapters_that_disagree_with_the_listing_are_reported(self):
        d = tempdir(self)
        master = os.path.join(d, 'film.mp4')
        meta = Y.chapter_metadata([(0, 'Intro'), (10, 'Wrong'), (24, 'Face')], 36, os.path.join(d, 'm.txt'))
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=36', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=48000:duration=36', '-f', 'ffmetadata', '-i', meta,
                        '-map', '0', '-map', '1', '-map_chapters', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-shortest', master], check=True)
        kit = os.path.join(d, 'kit.txt')
        with open(kit, 'w', encoding='utf-8') as f:
            f.write(KIT.format(chapters='00:00 Intro\n00:12 Fractal\n00:24 Face'))
        out = os.path.join(d, 'up')
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--out', out, '--listing', kit])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertTrue(any('differ from the listing' in p for p in rep['problems']), rep['problems'])

    def test_a_slightly_short_mix_keeps_every_frame_and_a_far_short_one_is_reported(self):
        d = tempdir(self)
        master = os.path.join(d, 'film.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=4', '-f', 'lavfi',
                        '-i', 'sine=frequency=440:sample_rate=48000:duration=4', '-c:v', 'libx264', '-pix_fmt',
                        'yuv420p', '-c:a', 'aac', '-shortest', master], check=True)
        # 0.11 s short, as the chapter parts of a real film came out: -shortest used to cut 6 frames here
        short = os.path.join(d, 'short.wav')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=3.89',
                        '-ac', '2', short], check=True)
        out = os.path.join(d, 'up')
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--mix', short, '--out', out])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertEqual(rep['picture']['frames'], 96)
        self.assertFalse([p for p in rep['problems'] if 'frames' in p], rep['problems'])
        # a mix two seconds short is a broken mix, not rounding: reported
        far = os.path.join(d, 'far.wav')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:duration=1',
                        '-ac', '2', far], check=True)
        run([os.path.join(TOOLS, 'youtube_delivery.py'), master, '--mix', far, '--out', out])
        with open(os.path.join(out, 'verification.json'), encoding='utf-8') as f:
            rep = json.load(f)
        self.assertTrue(any('shorter than the picture' in p for p in rep['problems']), rep['problems'])


if __name__ == '__main__':
    unittest.main()
