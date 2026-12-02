r"""Each map's own soundtrack under its stretch of a film: a frame-exact music mix and a cue sheet.

  python tools\map_music.py PLAN.json --out MIX.wav [--cues CUES]      # writes MIX.wav, CUES.json and CUES.csv

PLAN.json:
  {"fps": 24, "frames": 11294,                       # the edit: its frame rate and total frame count
   "crossfade": 0.55, "fade_in": 0.7, "fade_out": 1.7,   # seconds (optional; these are the defaults)
   "maps": [{"map": "CTF-LavaGiant", "start": 0},    # start = first frame of the map in the edit
            {"map": "CTF-Face", "start": 337},
            {"map": "DM-Codex", "start": 603, "song": "Mission", "offset": 12.5, "restart": true}]}

The song of a map is the Song of its LevelInfo, read from the extracted map (assets\ut\maps\<map>.json, see
extract_assets.py), or "song" in the plan. The audio comes from the extracted music (assets\ut\music\<song>.wav),
else from the game's Music\<song>.umx through FFmpeg (libopenmpt). Lookups ignore case; a missing map, song or file
and a map with more than one LevelInfo stop with a named error. A SongSection other than 0 is refused: where such a
section starts inside the module is not verified yet, so give "song" and "offset" by hand for those maps.

Mixing: frame boundaries become exact sample positions at 48 kHz once (frame * 48000 / fps), so the mix has exactly
frames / fps seconds. Music changes at each map's first frame with an equal-power crossfade centred on it (shorter
when a map is short). Consecutive stretches of the same song continue where the song was (no restart) unless the
stretch says "restart": true. Fade in at the start, fade out at the end, then one gain so the loudest sample is at
-1.5 dBFS: the loudness itself is set when the film is finished (youtube_delivery.py normalises to -14 LUFS).
The cue sheet lists per map: start/end frame and second, song, source file and the offset into the song.
"""
import argparse, csv, json, math, os, shutil, subprocess, sys, wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'blender'))
from assetpaths import CFG, MAPS, MUSIC  # noqa: E402

RATE = 48000


def find(folder, name, ext):
    """Case-insensitive file lookup: folder/name.ext."""
    if not folder or not os.path.isdir(folder):
        return None
    want = (name + ext).lower()
    for f in os.listdir(folder):
        if f.lower() == want:
            return os.path.join(folder, f)
    return None


def song_of(map_name, maps_dir=MAPS):
    """(song, section) from the LevelInfo of an extracted map."""
    p = find(maps_dir, map_name, '.json')
    if not p:
        raise SystemExit(f'MUSIC: {map_name} is not extracted (python tools\\blender\\extract_assets.py --maps {map_name}),'
                         f' or give "song" for it in the plan')
    with open(p, encoding='utf-8') as f:
        d = json.load(f)
    li = [a for a in d.get('actors', []) if a.get('class') == 'LevelInfo']
    songs = {(a.get('Song'), int(a.get('SongSection') or 0)) for a in li if a.get('Song')}
    if not songs:
        raise SystemExit(f'MUSIC: {map_name} has no Song in its LevelInfo: give "song" for it in the plan')
    if len(songs) > 1:
        raise SystemExit(f'MUSIC: {map_name} has more than one LevelInfo song {sorted(songs)}: give "song" in the plan')
    song, section = songs.pop()
    return str(song).split('.')[-1], section


def load_song(song, music_dir=MUSIC, ut_music=None, cache=None):
    """Float32 stereo at 48 kHz of a whole song (extracted WAV, else the game's .umx through FFmpeg)."""
    src = find(music_dir, song, '.wav')
    args = None
    if src:
        args = ['ffmpeg', '-v', 'error', '-i', src]
    else:
        src = find(ut_music, song, '.umx')
        if not src:
            raise SystemExit(f'MUSIC: no {song}.wav in {music_dir} and no {song}.umx in {ut_music}')
        args = ['ffmpeg', '-v', 'error', '-f', 'libopenmpt', '-i', src]
    if cache is not None and src in cache:
        return cache[src], src
    if not shutil.which('ffmpeg'):
        raise SystemExit('MUSIC: FFmpeg not found')
    r = subprocess.run(args + ['-ar', str(RATE), '-ac', '2', '-f', 'f32le', '-'], capture_output=True)
    if r.returncode:
        raise SystemExit(f'MUSIC: FFmpeg cannot decode {src}: {r.stderr.decode(errors="replace")[-300:]}')
    a = np.frombuffer(r.stdout, dtype='<f4').reshape(-1, 2).copy()
    if not len(a):
        raise SystemExit(f'MUSIC: {src} decoded to nothing')
    if cache is not None:
        cache[src] = a
    return a, src


def piece(audio, start, n):
    """n samples of a song from sample `start` on, looping when the song ends."""
    out = np.empty((n, 2), np.float32)
    i, pos = 0, start % len(audio)
    while i < n:
        k = min(n - i, len(audio) - pos)
        out[i:i + k] = audio[pos:pos + k]
        i += k
        pos = 0
    return out


def mix(plan, maps_dir=MAPS, music_dir=MUSIC, ut_music=None):
    fps, frames = float(plan['fps']), int(plan['frames'])
    maps = plan['maps']
    if not maps:
        raise SystemExit('MUSIC: the plan has no maps')
    starts = [int(m['start']) for m in maps]
    if starts[0] != 0 or any(b <= a for a, b in zip(starts, starts[1:])) or starts[-1] >= frames:
        raise SystemExit('MUSIC: map starts must begin at frame 0, rise, and stay inside the edit')
    at = [round(f * RATE / fps) for f in starts + [frames]]           # frame boundaries as exact samples, once
    total = at[-1]
    xf, fi, fo = (round(float(plan.get(k, d)) * RATE) for k, d in (('crossfade', 0.55), ('fade_in', 0.7),
                                                                   ('fade_out', 1.7)))
    out = np.zeros((total, 2), np.float32)
    songs = []
    for m in maps:
        if m.get('song'):
            song, section = m['song'], int(m.get('section', 0))
        else:
            song, section = song_of(m['map'], maps_dir)
        if section and 'offset' not in m:
            raise SystemExit(f'MUSIC: {m["map"]} plays section {section} of {song}: not supported yet, give '
                             f'"song" and "offset" by hand')
        songs.append((song, section))
    # a stretch that only continues the song before it is no change of music: no crossfade there, the song runs on
    cont = [False] + [songs[i][0].lower() == songs[i - 1][0].lower() and not maps[i].get('restart')
                      and 'offset' not in maps[i] for i in range(1, len(maps))]
    cache, played, cues = {}, {}, []
    for i, m in enumerate(maps):
        song, section = songs[i]
        audio, src = load_song(song, music_dir, ut_music, cache)
        a, b = at[i], at[i + 1]
        # the crossfade is centred on the boundary and never longer than half of either neighbouring stretch
        h_in = 0 if i == 0 or cont[i] else min(xf // 2, (b - a) // 2, (a - at[i - 1]) // 2)
        h_out = 0 if i == len(maps) - 1 or cont[i + 1] else min(xf // 2, (b - a) // 2, (at[i + 2] - b) // 2)
        lo, hi = a - h_in, b + h_out
        key = song.lower()
        if 'offset' in m:
            off = round(float(m['offset']) * RATE)
        elif m.get('restart') or key not in played:
            off = 0
        else:
            off = played[key]
        seg = piece(audio, off, hi - lo)
        if h_in:
            seg[:2 * h_in] *= np.sin(np.linspace(0, math.pi / 2, 2 * h_in, endpoint=False, dtype=np.float32))[:, None]
        elif i == 0 and fi:
            seg[:min(fi, len(seg))] *= np.linspace(0, 1, min(fi, len(seg)), dtype=np.float32)[:, None]
        if h_out:
            seg[-2 * h_out:] *= np.cos(np.linspace(0, math.pi / 2, 2 * h_out, endpoint=False, dtype=np.float32))[:, None]
        elif i == len(maps) - 1 and fo:
            seg[-min(fo, len(seg)):] *= np.linspace(1, 0, min(fo, len(seg)), dtype=np.float32)[:, None]
        out[lo:hi] += seg
        # where the song was at the end of this stretch: directly after it the song simply runs on; after other
        # music it picks up there (its own crossfade then starts half a crossfade earlier in the song)
        played[key] = off + (b - lo) - (h_out if not (i + 1 < len(maps) and cont[i + 1]) else 0)
        cues.append(dict(map=m['map'], start_frame=starts[i], end_frame=(starts + [frames])[i + 1],
                         start_seconds=a / RATE, end_seconds=b / RATE, song=song, section=section,
                         source=os.path.basename(src), offset_seconds=round(off / RATE, 4)))
    peak = float(np.max(np.abs(out))) if len(out) else 0.0
    gain = 10 ** (-1.5 / 20) / peak if peak > 0 else 1.0
    return out * gain, cues


def write(path, audio):
    with wave.open(path, 'wb') as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(np.clip(np.rint(audio * 32767), -32768, 32767).astype('<i2').tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('plan')
    ap.add_argument('--out', required=True, help='the mix, a 48 kHz stereo WAV')
    ap.add_argument('--cues', help='cue sheet base name (default: next to the mix)')
    a = ap.parse_args()
    with open(a.plan, encoding='utf-8') as f:
        plan = json.load(f)
    ut = CFG.get('utRoot')
    audio, cues = mix(plan, ut_music=os.path.join(ut, 'Music') if ut else None)
    expect = round(int(plan['frames']) * RATE / float(plan['fps']))
    if len(audio) != expect:
        raise SystemExit(f'MUSIC: the mix has {len(audio)} samples, the edit needs {expect}')
    write(a.out, audio)
    base = a.cues or os.path.splitext(a.out)[0] + '_cues'
    with open(base + '.json', 'w', encoding='utf-8') as f:
        json.dump(cues, f, indent=1)
    with open(base + '.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['Map', 'Start frame', 'End frame', 'Start (s)', 'End (s)', 'Song', 'Source', 'Offset into song (s)'])
        for c in cues:
            w.writerow([c['map'], c['start_frame'], c['end_frame'], f'{c["start_seconds"]:.3f}', f'{c["end_seconds"]:.3f}',
                        c['song'], c['source'], f'{c["offset_seconds"]:.3f}'])
    print(f'{a.out}: {len(audio) / RATE:.3f} s ({len(audio)} samples) for {plan["frames"]} frames at {plan["fps"]} fps,'
          f' {len(cues)} maps, songs: ' + ', '.join(dict.fromkeys(c['song'] for c in cues)))


if __name__ == '__main__':
    main()
