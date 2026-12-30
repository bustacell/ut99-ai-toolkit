r"""Make and verify the YouTube upload of a finished film: one command, one verification report.

  python tools\youtube_delivery.py MASTER.mp4 --out DIR [--mix MIX.wav] [--listing LISTING.txt]
                                   [--thumbs a.jpg b.jpg c.jpg] [--thumb-times 12.5,63,140] [--rematrix]
                                   [--chapters-from-listing] [--reference CLIP --ref-at 58.9 [--ref-start 0.6]]
                                   [--caption eng=film.en.srt --caption deu=film.de.srt] [--zip [--extra FILE]]
  python tools\youtube_delivery.py --check-listing LISTING.txt            # only the text checks, in seconds

The upload file (DIR\<master name>_youtube.mp4) gets:
- the master's picture, copied (or with --rematrix converted from BT.601 to BT.709 and tagged, see below),
- the sound normalised to -14 LUFS from the lossless mix (--mix) or the master's own track, AAC-LC 48 kHz stereo.
  AAC raises the true peak a little, so the decoded upload is measured and, if its peak is above -1 dBTP, encoded again
  with a lower limit (up to three times),
- the master's chapters (if it has any), fast start.
It replaces nothing until every check has passed: same frame count and frame rate as the master, full decode, moov
before mdat, loudness and peak of the decoded AAC, audio format. Results go to DIR\verification.json.

Checks of the text (--listing, the TITLE / DESCRIPTION / TAGS sections of a kit file): title up to 100 characters,
description up to 5000 bytes without < or >, tags up to 500 characters; chapter lines in the description start at
00:00, there are at least three, they rise and each one lasts at least 10 seconds (the last one up to the film's end).
Thumbnails (--thumbs, or frames of the master at --thumb-times written as JPEGs): 16:9, at least 1280x720, under 2 MB.

--caption LANG=FILE embeds a selectable subtitle track from a numbered, plain UTF-8 SRT. Repeat per language
(three-letter code). Each track is read back and checked against its source. --zip includes these same SRTs
for separate upload. Only the supplied tracks are embedded. --extra still only adds files to the ZIP.

--chapters-from-listing: the upload gets its chapters from the listing's description lines instead of the master
(the master needs none), so the player's chapter marks and the description can't disagree. Without it, a master
whose chapters differ from the listing's is reported.

--reference CLIP: a stretch of the film that must match a source clip (gameplay played at game speed, a replay, a
render) is compared frame by frame: --ref-frames frames of the upload from --ref-at seconds against the clip from
--ref-start, both scaled down to 128x72 grey, mean difference per frame up to --ref-tolerance (0-255). It catches a
stretch that slipped, froze or was encoded wrong, which frame counts alone don't. Without --ref-frames, the whole clip
from --ref-start is compared.

Picture scan (skip with --no-picture-scan): one pass measures every frame's mean brightness on a 320x180 copy (a
4K film of a few minutes takes seconds). One or two black frames between normal ones fail the delivery: a render frame
that dropped to black (VRAM ran out, the GPU context was lost) and that nobody sees until they watch it. Fades and
black cards are longer and pass. Single frames brighter or darker than both neighbours (a light or glare that dropped
out for a frame) are listed as notes, since intended flashes look the same; tools\flicker_check.py finds small spots.

--zip: after every check has passed, DIR\..\<master name>-YouTube-Kit.zip holds the upload, the listing, the
thumbnails, the --extra files (subtitles) and verification.json, stored uncompressed, tested and only then renamed
from a .partial file.

Colour: films made by piping RGB frames into ffmpeg are converted with the BT.601 matrix and carry no colour tags.
YouTube shows untagged HD as BT.709, so colours shift slightly. The report says so; --rematrix re-encodes the picture
(BT.601 -> BT.709 pixel values, then BT.709 tags in the stream and the MP4 colour box). It costs a full encode.
"""
import argparse, json, os, re, shutil, subprocess, sys, zipfile

LUFS, PEAK_MAX, LUFS_TOL = -14.0, -1.0, 1.0
BLACK_YAVG, BLIP_LUMA = 18.0, 3.0      # picture scan: "black" below this mean brightness; blip above this one-frame jump
TITLE_MAX, DESC_MAX, TAGS_MAX = 100, 5000, 500
STAMP = re.compile(r'^\s*(?:(\d+):)?(\d{1,2}):(\d{2})\s+(\S.*)$')


# ---------------------------------------------------------------- text checks (no media needed)
def read_listing(path):
    """Sections of a kit file: a line in capitals ('TITLE', 'DESCRIPTION', 'TAGS', 'THUMBNAILS (any note)', ...)
    starts a section."""
    sec, cur = {}, None
    with open(path, encoding='utf-8-sig') as f:
        text = f.read()
    for line in text.splitlines():
        m = re.fullmatch(r"([A-Z][A-Z0-9 /'-]*?)\s*(\(.*\))?", line.strip())
        if m and len(m.group(1)) >= 3:
            cur = m.group(1).strip()
            sec[cur] = []
        elif cur:
            sec[cur].append(line)
    return {k: '\n'.join(v).strip() for k, v in sec.items()}


def chapters_in(description):
    """(seconds, title) of every chapter line ('00:00 Intro', '1:02:03 Finale')."""
    out = []
    for line in description.splitlines():
        m = STAMP.match(line)
        if m:
            h, mi, s, t = m.groups()
            out.append((int(h or 0) * 3600 + int(mi) * 60 + int(s), t.strip()))
    return out


def check_chapters(chapters, duration=None):
    """Problems of YouTube description chapters (empty list = fine, also when there are none)."""
    if not chapters:
        return []
    p = []
    if chapters[0][0] != 0:
        p.append(f'the first chapter starts at {chapters[0][0]} s, YouTube needs 00:00')
    if len(chapters) < 3:
        p.append(f'{len(chapters)} chapters: YouTube needs at least 3')
    ends = [c[0] for c in chapters[1:]] + ([duration] if duration else [])
    for (t, name), e in zip(chapters, ends):
        if e is not None and e <= t:
            p.append(f'chapter "{name}" at {t} s: the next one does not come later')
        elif e is not None and e - t < 10:
            p.append(f'chapter "{name}" lasts {e - t:.0f} s: YouTube needs at least 10 s')
    if duration and chapters and chapters[-1][0] >= duration:
        p.append(f'the last chapter starts after the end of the film ({duration:.1f} s)')
    return p


def check_listing(path, duration=None):
    sec = read_listing(path)
    p, title = [], ''
    if 'TITLE' in sec:
        title = next((l.strip() for l in sec['TITLE'].splitlines() if l.strip()), '')
    elif 'TITLE OPTIONS' in sec:
        opts = [re.sub(r'^\d+\.\s*', '', l.strip()) for l in sec['TITLE OPTIONS'].splitlines() if l.strip()]
        for o in opts:
            if len(o) > TITLE_MAX:
                p.append(f'title option longer than {TITLE_MAX} characters: {o[:40]}...')
        title = opts[0] if opts else ''
    else:
        p.append('no TITLE section')
    if len(title) > TITLE_MAX:
        p.append(f'title has {len(title)} characters, YouTube allows {TITLE_MAX}')
    desc = sec.get('DESCRIPTION', '')
    if not desc:
        p.append('no DESCRIPTION section')
    if len(desc.encode('utf-8')) > DESC_MAX:
        p.append(f'description has {len(desc.encode("utf-8"))} bytes, YouTube allows {DESC_MAX}')
    if '<' in desc or '>' in desc:
        p.append('description contains < or >, which YouTube rejects')
    tag_list = [t.strip() for t in ' '.join(sec.get('TAGS', '').split()).split(',') if t.strip()]
    # YouTube counts the commas between tags, and a tag with a space as if it had quotes around it
    tags = sum(len(t) + (2 if ' ' in t else 0) for t in tag_list) + max(0, len(tag_list) - 1)
    if tags > TAGS_MAX:
        keep, n = [], 0
        for t in tag_list:
            add = len(t) + (2 if ' ' in t else 0) + (1 if keep else 0)
            if n + add > TAGS_MAX:
                break
            keep.append(t)
            n += add
        p.append(f'tags count {tags} characters the way YouTube counts them, it allows {TAGS_MAX}: '
                 f'the first {len(keep)} of {len(tag_list)} tags fit')
    ch = chapters_in(desc)
    p += check_chapters(ch, duration)
    return dict(title=title, title_chars=len(title), description_bytes=len(desc.encode('utf-8')),
                tags=len(tag_list), tags_chars=tags, chapters=len(ch)), p


# ---------------------------------------------------------------- media
def need(tool):
    if not shutil.which(tool):
        raise SystemExit(f'{tool} not found (FFmpeg is needed for the media checks)')


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-show_chapters', '-of', 'json',
                        path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def count_frames(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries',
                        'stream=nb_read_frames', '-of', 'csv=p=0', path], capture_output=True, text=True, check=True)
    return int(r.stdout.strip().split(',')[0])


def loudness(path):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', path, '-map', '0:a:0', '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    s = r.stderr.rsplit('Summary:', 1)[-1]
    return float(re.search(r'\bI:\s+([-\d.]+)\s+LUFS', s).group(1)), float(re.search(r'Peak:\s+([-\d.]+)', s).group(1))


def two_pass_filter(src, tp):
    base = f'loudnorm=I={LUFS}:TP={tp}:LRA=11'
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', src, '-map', '0:a:0', '-af',
                        base + ':print_format=json', '-f', 'null', '-'], capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    m = json.loads(r.stderr[r.stderr.rfind('{'):r.stderr.rfind('}') + 1])
    keys = dict(measured_I='input_i', measured_TP='input_tp', measured_LRA='input_lra',
                measured_thresh='input_thresh', offset='target_offset')
    # apad: -shortest ends the upload at the shorter stream; a sound a fraction of a second shorter than the picture
    # (float rounding of the chapter parts) would cut the last frames, so the sound is padded with silence instead
    return base + ''.join(f':{k}={m[v]}' for k, v in keys.items()) + ':linear=true,aresample=48000,apad'


def moov_first(path):
    with open(path, 'rb') as f:
        head = f.read(8 << 20)
    mo, md = head.find(b'moov'), head.find(b'mdat')
    return mo >= 0 and (md < 0 or mo < md)


def colour_box(path):
    """(primaries, transfer, matrix) of the MP4 'colr nclx' box, or None."""
    with open(path, 'rb') as f:
        head = f.read(8 << 20)
    i = head.find(b'colrnclx')
    if i < 0:
        return None
    return tuple(int.from_bytes(head[i + 8 + 2 * k:i + 10 + 2 * k], 'big') for k in range(3))


def check_thumb(path):
    p = []
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
        fmt = im.format
    if abs(w / h - 16 / 9) > 0.01:
        p.append(f'{os.path.basename(path)}: {w}x{h} is not 16:9')
    if w < 1280:
        p.append(f'{os.path.basename(path)}: {w}x{h}, YouTube recommends at least 1280x720')
    if os.path.getsize(path) >= 2 << 20:
        p.append(f'{os.path.basename(path)}: {os.path.getsize(path) >> 10} KB, YouTube allows under 2 MB')
    if fmt not in ('JPEG', 'PNG', 'GIF', 'BMP'):
        p.append(f'{os.path.basename(path)}: {fmt} is not an image format YouTube takes')
    return dict(file=os.path.basename(path), size=[w, h], bytes=os.path.getsize(path)), p


def chapter_metadata(chapters, duration, path):
    """Write an FFMETADATA file with these (seconds, title) chapters; the last one ends at `duration`."""
    lines = [';FFMETADATA1']
    for i, (start, title) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else duration
        title = re.sub(r'([=;#\\])', r'\\\1', title)
        lines += ['[CHAPTER]', 'TIMEBASE=1/1000', f'START={round(start * 1000)}', f'END={round(end * 1000)}',
                  f'title={title}']
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return path


def embedded_chapters(probed):
    return [(round(float(c['start_time'])), c.get('tags', {}).get('title', '')) for c in probed.get('chapters', [])]


def small_frames(path, start, count=None, size=(128, 72)):
    """Grey frames (count x h x w, int16) from `start` seconds, scaled down by area averaging."""
    import numpy as np
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(start), '-i', path, '-map', '0:v:0']
    if count:
        cmd += ['-frames:v', str(count)]
    cmd += ['-vf', f'scale={size[0]}:{size[1]}:flags=area,format=gray', '-fps_mode', 'passthrough',
            '-f', 'rawvideo', 'pipe:1']
    data = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(data, dtype='uint8').reshape((-1, size[1], size[0])).astype('int16')


def compare_reference(upload, ref, at, ref_start=0.0, frames=None, tolerance=4.0):
    """Mean difference per frame between the upload from `at` s and the reference clip from `ref_start` s."""
    r = small_frames(ref, ref_start, frames)
    u = small_frames(upload, at, len(r))
    info = dict(clip=os.path.basename(ref), at=at, ref_start=ref_start, frames=len(r), tolerance=tolerance)
    p = []
    if len(u) < len(r):
        p.append(f'reference: the upload has only {len(u)} frames after {at} s, the clip {len(r)}')
        r = r[:len(u)]
    if not len(r):
        return info, p + ['reference: no frames to compare']
    err = abs(r - u).mean(axis=(1, 2))
    worst = int(err.argmax())
    info.update(max_difference=round(float(err.max()), 3), mean_difference=round(float(err.mean()), 3),
                worst_frame=worst)
    if err.max() > tolerance:
        p.append(f'reference: frame {worst} after {at} s differs by {err.max():.2f} from the clip '
                 f'(tolerance {tolerance}); {int((err > tolerance).sum())} of {len(err)} frames are off')
    return info, p


def eval_rate(rate):
    """'30000/1001' -> 29.97; None or '0/0' -> 0."""
    try:
        num, _, den = (rate or '0/0').partition('/')
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def frame_luma(path):
    """Mean brightness (YAVG of signalstats, 0-255) of every frame, measured on a 320x180 copy: one fast pass."""
    out = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-map', '0:v:0', '-vf',
                          'scale=320:180:flags=area,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-',
                          '-f', 'null', '-'], capture_output=True, text=True, check=True).stdout
    return [float(x) for x in re.findall(r'lavfi\.signalstats\.YAVG=([\d.]+)', out)]


def picture_faults(luma, black=BLACK_YAVG, blip=BLIP_LUMA, max_black_run=2):
    """(black_runs, blips) in a list of per-frame brightness values.
    black_runs: [(first frame, length)] of at most max_black_run black frames that cut into a steady picture: a frame
      dropped to black (VRAM ran out, a lost GPU context). Not reported: black cards (longer), black at the very start
      or end, and a quick dip to black between shots, where the picture already ramps down before it (the step into
      black must be at least 3x the step before it, and the frames on both sides clearly above black).
    blips: [(frame, change)] of single frames brighter or darker than both neighbours by more than `blip` while the two
      neighbours agree with each other: a light or a glare pass that dropped out for one frame. A cut changes the
      brightness once and is no blip. Intended one-frame flashes show up here too, so blips are reported, not failed."""
    runs, i, n = [], 0, len(luma)
    while i < n:
        if luma[i] < black:
            j = i
            while j < n and luma[j] < black:
                j += 1
            if 0 < i and j < n and j - i <= max_black_run and luma[i - 1] >= black + 6 and luma[j] >= black + 6:
                before = abs(luma[i - 1] - luma[i - 2]) if i >= 2 else 0.0
                if luma[i - 1] - luma[i] > 3 * before:
                    runs.append((i, j - i))
            i = j
        else:
            i += 1
    blips = []
    for k in range(1, n - 1):
        a, b, c = luma[k - 1], luma[k], luma[k + 1]
        if abs(a - c) <= blip / 2 and abs(b - a) > blip and abs(b - c) > blip and (b - a) * (b - c) > 0 \
                and min(a, c) >= black:
            blips.append((k, round(b - (a + c) / 2, 1)))
    return runs, blips


def write_kit_zip(path, files):
    """Stored ZIP of `files`, tested (CRC of every member) before it replaces `path`."""
    names = [os.path.basename(f) for f in files]
    if len(set(names)) != len(names):
        raise ValueError(f'two kit files share a name: {names}')
    stage = path[:-4] + '.partial.zip'
    with zipfile.ZipFile(stage, 'w', compression=zipfile.ZIP_STORED) as z:
        for f in files:
            z.write(f, os.path.basename(f))
    with zipfile.ZipFile(stage) as z:
        bad = z.testzip()
        if bad is not None or sorted(z.namelist()) != sorted(names):
            raise RuntimeError(f'the kit ZIP did not verify (bad member: {bad})')
    os.replace(stage, path)
    return path


def caption_inputs(specs, duration):
    """Keep the original SRT as the reference. A decoder alone can silently skip a broken cue."""
    tracks = {}
    stamp = r'(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})'

    def millis(fields):
        h, m, s, ms = map(int, fields)
        return ((h * 60 + m) * 60 + s) * 1000 + ms

    for spec in specs:
        lang, _, path = spec.partition('=')
        if not re.fullmatch('[a-z]{3}', lang) or lang in tracks or not path:
            raise ValueError('use a unique three-letter language per --caption, e.g. eng=film.en.srt')
        with open(path, encoding='utf-8-sig') as f:
            blocks = re.split(r'\n[ \t]*\n+', f.read().strip())
        last = 0
        for i, block in enumerate(blocks, 1):
            lines = block.splitlines()
            match = re.fullmatch(stamp + ' --> ' + stamp, lines[1]) if len(lines) >= 3 else None
            if not match or lines[0] != str(i) or not any(line.strip() for line in lines[2:]):
                raise ValueError(f'{path}: expected numbered SRT cue {i} with text')
            start, end = millis(match.groups()[:4]), millis(match.groups()[4:])
            if start < last or end <= start or end > round(duration * 1000):
                raise ValueError(f'{path}: cue {i} overlaps, has no duration or falls outside the picture')
            last = end
        tracks[lang] = (path, blocks)
    return tracks


def embed_captions(movie, tracks):
    # Keep sparse streams out of the -shortest audio pass. A last cue can end well before the last shot.
    stage = movie + '.captions.mp4'
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', movie]
    for path, _ in tracks.values():
        cmd += ['-f', 'srt', '-i', path]
    cmd += ['-map', '0:v:0', '-map', '0:a:0', '-map_chapters', '0', '-c', 'copy', '-c:s', 'mov_text']
    for i, lang in enumerate(tracks):
        cmd += ['-map', f'{i+1}:s:0', f'-metadata:s:s:{i}', 'language=' + lang, f'-disposition:s:{i}', '0']
    try:
        subprocess.run(cmd + ['-movflags', '+faststart+write_colr', stage], check=True)
        os.replace(stage, movie)
    finally:
        if os.path.exists(stage):
            os.remove(stage)


def check_captions(movie, streams, tracks):
    subs = [s for s in streams if s['codec_type'] == 'subtitle']
    if len(subs) != len(tracks):
        return [f'captions: expected {len(tracks)} tracks, got {len(subs)}']
    errors = []
    for i, (lang, (_, expected)) in enumerate(tracks.items()):
        sub = subs[i]
        # The MP4 muxer may mark the first subtitle as default even with disposition 0.
        # A player can switch that one off. A forced track is a different instruction.
        if sub.get('tags', {}).get('language') != lang or sub['disposition']['forced']:
            errors.append(f'captions: track {i+1} should be selectable and tagged {lang}')
        result = subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', movie, '-map', f'0:s:{i}',
                                 '-f', 'srt', '-'], capture_output=True, encoding='utf-8', check=True)
        actual = result.stdout.strip().split('\n\n')
        if actual != expected:
            first = next((j for j, (a, b) in enumerate(zip(actual, expected)) if a != b),
                         min(len(actual), len(expected)))
            errors.append(f'captions: {lang} cue {first+1} differs from the SRT (text or timing)')
    return errors


def deliver(a):
    need('ffmpeg'), need('ffprobe')
    os.makedirs(a.out, exist_ok=True)
    name = os.path.splitext(os.path.basename(a.master))[0]
    final = os.path.join(a.out, name + '_youtube.mp4')
    tmp = os.path.join(a.out, name + '_youtube.partial.mp4')
    m = probe(a.master)
    v = next(s for s in m['streams'] if s['codec_type'] == 'video')
    has_audio = any(s['codec_type'] == 'audio' for s in m['streams'])
    src = a.mix or (a.master if has_audio else None)
    if not src:
        raise SystemExit('the master has no sound and no --mix was given')
    frames = count_frames(a.master)
    tagged = v.get('color_space') not in (None, 'unknown')
    report = dict(master=os.path.basename(a.master), upload=os.path.basename(final), problems=[], notes=[])
    # the padding above hides only a small shortfall; a sound clearly shorter than the picture is a broken mix
    sound_len, picture_len = float(probe(src)['format']['duration']), float(m['format']['duration'])
    try:
        tracks = caption_inputs(a.caption, float(v.get('duration') or picture_len))
    except (OSError, ValueError) as e:
        raise SystemExit(f'captions: {e}')
    if not tracks and any(s['codec_type'] == 'subtitle' for s in m['streams']):
        report['notes'].append('Master subtitles are omitted. Use --caption LANG=FILE to embed checked SRTs.')
    if sound_len < picture_len - 2.0:
        report['problems'].append(f'the sound is {picture_len - sound_len:.2f} s shorter than the picture')
    vopt = ['-c:v', 'copy']
    if a.rematrix:
        # the tags go onto the frames (setparams): output options alone left primaries and transfer unspecified, and
        # the MP4 colour box said 2/2/1
        vopt = ['-vf', 'scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=tv:out_range=tv,'
                'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264',
                '-profile:v', 'high', '-preset', 'slow', '-crf', str(a.crf), '-pix_fmt', 'yuv420p',
                '-colorspace', 'bt709', '-color_trc', 'bt709', '-color_primaries', 'bt709', '-color_range', 'tv']
    elif not tagged:
        report['notes'].append('the picture carries no colour tags: YouTube will show it as BT.709. Films piped from RGB '
                               'into ffmpeg were converted with BT.601, so colours shift slightly; --rematrix fixes it '
                               'with a full encode.')
    listed = chapters_in(read_listing(a.listing).get('DESCRIPTION', '')) if a.listing else []
    meta, chapter_src = None, '0'
    if a.chapters_from_listing:
        if not listed:
            raise SystemExit('--chapters-from-listing needs a --listing whose description has chapter lines')
        meta = chapter_metadata(listed, float(m['format']['duration']), os.path.join(a.out, name + '.chapters.txt'))
        chapter_src = '2' if a.mix else '1'
    tp, done = -2.0, None
    for attempt in range(3):
        af = two_pass_filter(src, tp)
        cmd = ['ffmpeg', '-hide_banner', '-v', 'error', '-y', '-i', a.master]
        if a.mix:
            cmd += ['-i', a.mix]
        if meta:
            cmd += ['-f', 'ffmetadata', '-i', meta]
        cmd += ['-map', '0:v:0', '-map', ('1' if a.mix else '0') + ':a:0', '-map_chapters', chapter_src,
                '-map_metadata', '0',
                *vopt, '-af', af, '-c:a', 'aac', '-b:a', '384k', '-ar', '48000', '-ac', '2', '-shortest',
                '-movflags', '+faststart+write_colr', tmp]
        subprocess.run(cmd, check=True)
        lufs, peak = loudness(tmp)
        if peak <= PEAK_MAX - 0.1:
            done = (lufs, peak)
            break
        report['notes'].append(f'attempt {attempt + 1}: AAC peak {peak} dBTP with limit {tp}: encoding again lower')
        tp -= 0.7
    if not done:
        report['problems'].append(f'the AAC peak stays above {PEAK_MAX} dBTP ({peak}) after three attempts')
        done = (lufs, peak)
    lufs, peak = done
    if tracks:
        embed_captions(tmp, tracks)
    u = probe(tmp)
    if tracks:
        report['captions'] = {lang: dict(file=os.path.basename(path), cues=len(blocks))
                              for lang, (path, blocks) in tracks.items()}
        report['problems'] += check_captions(tmp, u['streams'], tracks)
    uv = next(s for s in u['streams'] if s['codec_type'] == 'video')
    ua = next(s for s in u['streams'] if s['codec_type'] == 'audio')
    uframes = count_frames(tmp)
    if uframes != frames:
        report['problems'].append(f'the upload has {uframes} frames, the master {frames}')
    if uv.get('avg_frame_rate') != v.get('avg_frame_rate'):
        report['problems'].append(f'frame rate {uv.get("avg_frame_rate")} instead of {v.get("avg_frame_rate")}')
    if (ua.get('codec_name'), ua.get('profile'), ua.get('sample_rate'), ua.get('channels')) != ('aac', 'LC', '48000', 2):
        report['problems'].append('audio is not AAC-LC 48 kHz stereo')
    if abs(lufs - LUFS) > LUFS_TOL:
        report['problems'].append(f'loudness {lufs} LUFS, target {LUFS} +- {LUFS_TOL}')
    if meta:
        os.remove(meta)
        if embedded_chapters(u) != listed:
            report['problems'].append(f'the upload\'s chapters {embedded_chapters(u)} are not the listing\'s {listed}')
    else:
        if len(u.get('chapters', [])) != len(m.get('chapters', [])):
            report['problems'].append('the chapters of the master were not carried over')
        if listed and m.get('chapters') and embedded_chapters(m) != listed:
            report['problems'].append('the master\'s chapters differ from the listing\'s description '
                                      '(--chapters-from-listing takes the listing\'s)')
    if a.rematrix:
        colr = colour_box(tmp)
        tags = (uv.get('color_space'), uv.get('color_transfer'), uv.get('color_primaries'))
        if tags != ('bt709', 'bt709', 'bt709') or colr != (1, 1, 1):
            report['problems'].append(f'colour tags not BT.709 everywhere: stream {tags}, MP4 colour box {colr}')
    if not moov_first(tmp):
        report['problems'].append('no fast start: moov comes after the media data')
    if subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', tmp, '-f', 'null', '-'],
                      capture_output=True).returncode:
        report['problems'].append('the upload does not decode cleanly')
    if not a.no_picture_scan:
        luma = frame_luma(tmp)
        fps = eval_rate(uv.get('avg_frame_rate'))
        runs, blips = picture_faults(luma)
        at = lambda f: f'{f / fps:.2f} s (frame {f})' if fps else f'frame {f}'   # noqa: E731
        report['picture_scan'] = dict(frames=len(luma), black_drops=[dict(at=at(f), frames=k) for f, k in runs],
                                      one_frame_blips=[dict(at=at(f), change=d) for f, d in blips[:20]],
                                      blip_count=len(blips))
        for f, k in runs:
            report['problems'].append(f'picture: {k} black frame(s) at {at(f)} between normal frames '
                                      '(a dropped render frame?)')
        if blips:
            report['notes'].append(f'picture: {len(blips)} one-frame brightness blip(s), first at {at(blips[0][0])}: '
                                   'a light or glare that dropped out, unless it is an intended flash (see picture_scan)')
    if a.reference:
        if a.ref_at is None:
            raise SystemExit('--reference needs --ref-at (where the clip starts in the film, seconds)')
        info, p = compare_reference(tmp, a.reference, a.ref_at, a.ref_start, a.ref_frames, a.ref_tolerance)
        report['reference'] = info
        report['problems'] += p
    dur = float(u['format']['duration'])
    report['picture'] = dict(width=uv['width'], height=uv['height'], fps=uv.get('avg_frame_rate'), frames=uframes,
                             codec=f'{uv["codec_name"]} {uv.get("profile", "")}'.strip(), pix_fmt=uv.get('pix_fmt'),
                             color=uv.get('color_space', 'unknown'))
    report['audio'] = dict(codec='AAC-LC', rate_hz=48000, channels=2, integrated_lufs=lufs, true_peak_dbtp=peak,
                           source='lossless mix' if a.mix else 'master track')
    report['duration_seconds'] = dur
    report['embedded_chapters'] = len(u.get('chapters', []))
    report['fast_start'] = moov_first(tmp)
    if a.listing:
        info, p = check_listing(a.listing, dur)
        report['listing'] = info
        report['problems'] += [f'listing: {x}' for x in p]
    thumbs = list(a.thumbs or [])
    for i, t in enumerate(x for x in (a.thumb_times or '').split(',') if x.strip()):
        out = os.path.join(a.out, f'{name}_thumb{i + 1}.jpg')
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', t.strip(), '-i', a.master, '-frames:v', '1',
                        '-vf', 'scale=1280:-2', '-q:v', '2', out], check=True)
        thumbs.append(out)
    report['thumbnails'] = []
    for t in thumbs:
        info, p = check_thumb(t)
        report['thumbnails'].append(info)
        report['problems'] += p
    if thumbs and len(thumbs) != 3:
        report['notes'].append(f'{len(thumbs)} thumbnails (three to choose from are usual)')
    extras = list(dict.fromkeys([path for path, _ in tracks.values()] + list(a.extra or [])))
    rep_path = os.path.join(a.out, 'verification.json')
    files = [final] + ([a.listing] if a.listing else []) + thumbs + extras + [rep_path]
    if a.zip and len({os.path.basename(p).casefold() for p in files}) != len(files):
        report['problems'].append('files need distinct names in the kit ZIP')
    for x in extras:
        if not os.path.isfile(x):
            report['problems'].append(f'--extra file not found: {x}')
    ok = not report['problems']
    report['result'] = 'passed' if ok else 'failed'
    if ok:
        os.replace(tmp, final)
    else:
        report['notes'].append(f'the upload stays as {os.path.basename(tmp)} until the problems are fixed')
    if ok and a.zip:
        report['kit_zip'] = os.path.join(os.path.dirname(os.path.abspath(a.out)), name + '-YouTube-Kit.zip')
    with open(rep_path, 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    if ok and a.zip:
        write_kit_zip(report['kit_zip'], files)
        print('kit ZIP verified:', report['kit_zip'])
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('master', nargs='?')
    ap.add_argument('--out')
    ap.add_argument('--mix', help='lossless mix (WAV) of the film: better than the master\'s compressed track')
    ap.add_argument('--listing', help='kit text with TITLE (or TITLE OPTIONS), DESCRIPTION and TAGS sections')
    ap.add_argument('--thumbs', nargs='*', help='finished thumbnail images to check')
    ap.add_argument('--thumb-times', help='seconds in the master, comma separated: plain frames as thumbnails')
    ap.add_argument('--rematrix', action='store_true', help='convert BT.601 pixels to BT.709 and tag them (full encode)')
    ap.add_argument('--crf', type=int, default=15)
    ap.add_argument('--chapters-from-listing', action='store_true',
                    help='embed the listing\'s description chapters in the upload (the master needs none)')
    ap.add_argument('--reference', help='source clip a stretch of the film must match (gameplay, replay, render)')
    ap.add_argument('--ref-at', type=float, help='seconds in the film where the reference stretch starts')
    ap.add_argument('--ref-start', type=float, default=0.0, help='seconds in the clip where the comparison starts')
    ap.add_argument('--ref-frames', type=int, help='frames to compare (default: the rest of the clip)')
    ap.add_argument('--ref-tolerance', type=float, default=4.0,
                    help='largest mean difference per frame, 0-255 on 128x72 grey (default 4)')
    ap.add_argument('--zip', action='store_true', help='after all checks pass, write and test <name>-YouTube-Kit.zip '
                    'next to --out')
    ap.add_argument('--extra', nargs='*', help='more files for the kit ZIP (subtitles)')
    ap.add_argument('--caption', action='append', default=[], metavar='LANG=FILE',
                    help='embed, verify and include an SRT in the kit, e.g. eng=film.en.srt (repeatable)')
    ap.add_argument('--no-picture-scan', action='store_true',
                    help='skip the per-frame brightness scan (dropped black frames, one-frame blips)')
    ap.add_argument('--check-listing', help='only check this kit text')
    ap.add_argument('--duration', type=float, help='with --check-listing: the film length in seconds')
    a = ap.parse_args()
    if a.check_listing:
        info, p = check_listing(a.check_listing, a.duration)
        print(json.dumps(dict(listing=info, problems=p), indent=2, ensure_ascii=False))
        return 1 if p else 0
    if not a.master or not a.out:
        ap.error('MASTER and --out are needed (or --check-listing)')
    return deliver(a)


if __name__ == '__main__':
    sys.exit(main())
