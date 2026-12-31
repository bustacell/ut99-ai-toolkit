# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Replace a locked MP4 picture with a frame-matched render. Keep audio, chapters and optional captions."""

import argparse
from fractions import Fraction
import json
from pathlib import Path
import struct
import subprocess
import tempfile


def boxes(f, start, end):
    while start < end:
        f.seek(start)
        if end - start < 8:
            raise ValueError('Truncated MP4 header')
        length, kind = struct.unpack('>I4s', f.read(8))
        if length == 1:
            if end - start < 16:
                raise ValueError('Truncated extended length')
            length = struct.unpack('>Q', f.read(8))[0]
        if not length:
            length = end - start
        if start + length > end or start + length < f.tell():
            raise ValueError('Bad MP4 box length')
        yield kind, f.tell(), start + length
        start += length


def optional_captions(path):
    """FFmpeg may still enable the first mov_text track. Clear only its track_enabled bit."""
    with path.open('r+b') as f:

        def find(bounds, name):
            for kind, start, end in boxes(f, *bounds):
                if kind == name:
                    return start, end
            raise ValueError(f'Missing MP4 box {name}')

        movie = find((0, path.stat().st_size), b'moov')
        for kind, start, end in boxes(f, *movie):
            if kind != b'trak':
                continue
            handler, stop = find(find((start, end), b'mdia'), b'hdlr')
            if stop - handler < 12:
                raise ValueError('Short media handler')
            f.seek(handler + 8)
            if f.read(4) not in (b'sbtl', b'subt'):
                continue
            track, stop = find((start, end), b'tkhd')
            if stop - track < 4:
                raise ValueError('Short track header')
            f.seek(track + 3)
            flag = f.read(1)[0]
            f.seek(track + 3)
            f.write(bytes([flag & ~1]))


def probe(path, *opts):
    return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', *opts, '-of', 'json', str(path)]))


def inspect(path):
    info = probe(path, '-show_chapters', '-show_streams')
    videos = [s for s in info['streams'] if s['codec_type'] == 'video']
    if len(videos) != 1:
        raise ValueError('Expected exactly one video track')
    video = videos[0]
    pts = sorted(
        int(p['pts']) for p in probe(path, '-select_streams', 'v:0', '-show_entries', 'packet=pts')['packets']
    )
    rate = Fraction(video['avg_frame_rate'])
    tick = Fraction(video['time_base'])
    if not pts or rate <= 0 or any(abs(t * tick - i / rate) > tick / 2 for i, t in enumerate(pts)):
        raise ValueError(f'Expected a constant frame rate starting at zero in {path}')
    tracks = [
        (s['codec_type'], s['codec_name'], s.get('tags', {}).get('language'))
        for s in info['streams']
        if s['codec_type'] in ('audio', 'subtitle')
    ]
    chapters = [
        (round(float(c['start_time']) * 1000), round(float(c['end_time']) * 1000), c.get('tags', {}).get('title'))
        for c in info['chapters']
    ]
    enabled = any(s['disposition']['default'] for s in info['streams'] if s['codec_type'] == 'subtitle')
    return (len(pts), rate, tracks, chapters), enabled


def remaster(master, picture, out):
    if out.suffix.lower() != '.mp4' or out.exists():
        raise ValueError('Choose a new .mp4 output')
    expected, _ = inspect(master)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        temp = Path(folder) / 'mux.mp4'
        subprocess.run(
            [
                'ffmpeg',
                '-v',
                'error',
                '-xerror',
                '-nostdin',
                '-i',
                str(picture),
                '-i',
                str(master),
                '-map',
                '0:v:0',
                '-map',
                '1:a?',
                '-map',
                '1:s?',
                '-map_chapters',
                '1',
                '-map_metadata',
                '1',
                '-c',
                'copy',
                '-disposition:s',
                '0',
                '-movie_timescale',
                '1000',
                '-movflags',
                '+faststart',
                str(temp),
            ],
            check=True,
        )
        optional_captions(temp)
        result, enabled = inspect(temp)
        if result != expected or enabled:
            raise ValueError(
                f'Frame timing, tracks, chapter boundaries or subtitle flags differ: {result!r}, {enabled}'
            )
        if out.exists():
            raise FileExistsError(out)
        temp.rename(out)
    print(f'{expected[0]} frames at {expected[1]} fps, {len(expected[3])} chapters')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('master', type=Path)
    parser.add_argument('picture', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    remaster(args.master.resolve(), args.picture.resolve(), args.out.resolve())
