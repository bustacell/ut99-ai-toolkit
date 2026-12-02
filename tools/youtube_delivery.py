r"""Make and verify the YouTube upload of a finished film: one command, one verification report.

  python tools\youtube_delivery.py MASTER.mp4 --out DIR [--mix MIX.wav] [--listing LISTING.txt]
                                   [--thumbs a.jpg b.jpg c.jpg] [--thumb-times 12.5,63,140] [--rematrix]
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

Colour: films made by piping RGB frames into ffmpeg are converted with the BT.601 matrix and carry no colour tags.
YouTube shows untagged HD as BT.709, so colours shift slightly. The report says so; --rematrix re-encodes the picture
(BT.601 -> BT.709 pixel values, then BT.709 tags in the stream and the MP4 colour box). It costs a full encode.
"""
import argparse, json, os, re, shutil, subprocess, sys

LUFS, PEAK_MAX, LUFS_TOL = -14.0, -1.0, 1.0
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
    return base + ''.join(f':{k}={m[v]}' for k, v in keys.items()) + ':linear=true,aresample=48000'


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
    tp, done = -2.0, None
    for attempt in range(3):
        af = two_pass_filter(src, tp)
        cmd = ['ffmpeg', '-hide_banner', '-v', 'error', '-y', '-i', a.master]
        if a.mix:
            cmd += ['-i', a.mix]
        cmd += ['-map', '0:v:0', '-map', ('1' if a.mix else '0') + ':a:0', '-map_chapters', '0', '-map_metadata', '0',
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
    u = probe(tmp)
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
    if len(u.get('chapters', [])) != len(m.get('chapters', [])):
        report['problems'].append('the chapters of the master were not carried over')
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
    ok = not report['problems']
    report['result'] = 'passed' if ok else 'failed'
    if ok:
        os.replace(tmp, final)
    else:
        report['notes'].append(f'the upload stays as {os.path.basename(tmp)} until the problems are fixed')
    with open(os.path.join(a.out, 'verification.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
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
