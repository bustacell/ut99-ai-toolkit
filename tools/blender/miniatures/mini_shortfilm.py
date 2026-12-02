r"""Assemble the MINIATURES Short: frames of mini_short.py + type + music -> 1080x1920 MP4 (-14 LUFS).

  python mini_shortfilm.py FRAMES_DIR OUT.mp4 [--song Foregone] [--music-at S] [--handle @YourChannel]
                           [--names "CTF-Face=Facing Worlds,DM-Deck16][=Deck16][" ]
  python mini_shortfilm.py FRAMES_DIR SHEET.jpg --still 1,52,119,...      # a sheet of single frames with type

Reads WORK\short_timeline.json (written by mini_short.py) and WORK\take_timeline.json (map names and sizes). Type in
the film's museum style (mini_type.py), inside the area the Shorts / Reels / TikTok buttons leave free (x 40-900,
y 200-1380 of 1080x1920): "This is you." over the waving figure, then per model its name and longest side in metres
(1 m = 50 Unreal units), then "All nine, to scale" and where the full film is. --handle defaults to your nickname from
config.json. The music starts at short_timeline's music_at in the song (set for "Foregone"); --music-at overrides it.
Never overwrites a finished film: give a new OUT name.
"""
import argparse, json, os, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter

import mini_type as T
from paths import MUSIC, WORK, credit  # noqa: E402

W, H, FPS = 1080, 1920, 24
X, Y = 84, 236
# the map's own title where its file name says less (the extracted maps carry no title)
TITLES = {'CTF-Face': 'Facing Worlds'}
WORDS = {2: 'Both', 3: 'All three', 4: 'All four', 5: 'All five', 6: 'All six', 7: 'All seven', 8: 'All eight',
         9: 'All nine', 10: 'All ten'}


def load(names):
    tl = json.load(open(os.path.join(WORK, 'short_timeline.json'), encoding='utf-8'))
    take = json.load(open(os.path.join(WORK, 'take_timeline.json'), encoding='utf-8'))
    titles = dict(TITLES)
    for pair in filter(None, (names or '').split(',')):
        k, v = pair.split('=', 1)
        titles[k.strip()] = v.strip()
    maps = [(m['key'], titles.get(m['map'], m['map'].split('-', 1)[-1]), int(round(m['span']))) for m in take['models']]
    return tl, maps


T.set_k(1)
_m = Image.new('L', (W // 8, H // 8), 0)                 # soft dark behind the type, where models can reach that high
ImageDraw.Draw(_m).ellipse((-W // 16, H // 8 // 14, W // 8 * 0.95, H // 8 // 3.1), fill=150)
_m = _m.filter(ImageFilter.GaussianBlur(14)).resize((W, H), Image.BICUBIC)


def scrim(fr, op):
    if op > 0:
        s = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        s.putalpha(_m.point(lambda v: int(v * op)))
        fr.alpha_composite(s)


def rise(fr, text, face, size, color, x, y, a, out=0.0):
    """Text that rises out of a line and fades at the end."""
    if a <= 0 or out >= 1:
        return
    e = T.ease_out(min(1.0, a / 0.45))
    T.put(fr, text, face, size, color, x, y + (1 - e) * size * 0.9, op=e * (1 - out),
          clip=(y - size * 0.5, y + size * 1.15))


def draw(fr, t, tl, maps, handle):
    K = {k['key']: k for k in tl['keys']}
    leave = K[maps[0][0]]['t0'] - 1.0
    out = max(0.0, min(1.0, (t - leave) / 0.35))
    if out < 1:
        rise(fr, 'This is you.', 'light', 124, T.IVORY, X, Y, t + 0.45, out)    # readable on the very first frame
        rise(fr, 'And these are', 'lightit', 58, T.BRASS, X, Y + 176, t - 1.15, out)
        rise(fr, 'UT99’s maps, to scale.', 'lightit', 58, T.BRASS, X, Y + 248, t - 1.3, out)
    for i, (key, name, size) in enumerate(maps):
        t0 = K[key]['t0'] - 0.30
        end = (K[maps[i + 1][0]]['t0'] if i + 1 < len(maps) else K['row']['t0']) - 0.62
        if t0 <= t < end + 0.3:
            out = max(0.0, min(1.0, (t - end) / 0.28))
            a = t - t0
            scrim(fr, min(1.0, a / 0.3) * (1 - out))
            rise(fr, name, 'light', 112, T.IVORY, X, Y, a, out)
            T.hair(fr, X, X + 360 * T.ease_out(min(1.0, max(0.0, a - 0.1) / 0.5)) * (1 - out), Y + 150, wgt=3)
            rise(fr, f'{size} m across', 'lightit', 62, T.BRASS, X, Y + 182, a - 0.2, out)
    a = t - K['row']['t0'] + 0.1
    if a > 0:
        rise(fr, f'{WORDS.get(len(maps), "All")}, to scale', 'light', 92, T.IVORY, X, Y, a)
        T.hair(fr, X, X + 360 * T.ease_out(min(1.0, max(0.0, a - 0.15) / 0.5)), Y + 130, wgt=3)
        if handle:
            rise(fr, 'Full film on YouTube:', 'lightit', 54, T.BRASS, X, Y + 166, a - 1.3)
            rise(fr, handle, 'lightit', 54, T.BRASS, X, Y + 236, a - 1.45)


def frame(src, f, tl, maps, handle):
    fr = Image.open(os.path.join(src, f'{f:04d}.png')).convert('RGB')
    if fr.size != (W, H):
        fr = fr.resize((W, H), Image.LANCZOS)
    fr = fr.convert('RGBA')
    draw(fr, (f - 1) / FPS, tl, maps, handle)
    return fr.convert('RGB')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('frames')
    ap.add_argument('out')
    ap.add_argument('--song', default='Foregone')
    ap.add_argument('--music-at', type=float, default=None, help='seconds into the song where the Short starts')
    ap.add_argument('--handle', default=None, help='shown on the last screen (default: @ + your nickname)')
    ap.add_argument('--names', default='', help='map=title pairs, comma separated')
    ap.add_argument('--still', default='', help='frame numbers: write a contact sheet instead of a film')
    o = ap.parse_args()
    tl, maps = load(o.names)
    handle = o.handle if o.handle is not None else '@' + credit()
    if o.still:
        fs = [int(x) for x in o.still.split(',')]
        w, h = 405, 720
        S = Image.new('RGB', (w * min(6, len(fs)), h * ((len(fs) + 5) // 6)))
        for j, f in enumerate(fs):
            S.paste(frame(o.frames, f, tl, maps, handle).resize((w, h), Image.LANCZOS), (j % 6 * w, j // 6 * h))
        S.save(o.out, quality=92)
        return
    N = tl['frames']
    miss = [f for f in range(1, N + 1) if not os.path.exists(os.path.join(o.frames, f'{f:04d}.png'))
            or os.path.getsize(os.path.join(o.frames, f'{f:04d}.png')) == 0]
    if miss:
        raise SystemExit(f'{len(miss)} frames missing, first {miss[:5]}')
    if os.path.exists(o.out):
        raise SystemExit(o.out + ' exists: choose a new name')
    dur = N / FPS
    tmp = o.out[:-4] + '_v.mp4'
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r',
                           str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'slow', '-crf', '15', '-pix_fmt',
                           'yuv420p', tmp], stdin=subprocess.PIPE)
    for f in range(1, N + 1):
        ff.stdin.write(frame(o.frames, f, tl, maps, handle).tobytes())
    ff.stdin.close()
    if ff.wait():
        raise SystemExit('ffmpeg failed')
    at = tl['music_at'] if o.music_at is None else o.music_at
    # -14.7 into loudnorm measures -14.0 LUFS on this kind of music after AAC; the peak stays below -1 dB
    af = (f'atrim=start={at:.4f}:duration={dur:.4f},asetpts=PTS-STARTPTS,afade=t=in:d=0.08,'
          f'afade=t=out:st={dur - 1.1:.3f}:d=1.1,loudnorm=I=-14.7:TP=-2:LRA=11')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-i', os.path.join(MUSIC, o.song + '.wav'), '-map', '0:v',
                    '-map', '1:a', '-c:v', 'copy', '-af', af, '-ar', '48000', '-c:a', 'aac', '-b:a', '256k',
                    '-movflags', '+faststart', o.out], check=True)
    os.remove(tmp)
    print('->', o.out, f'{dur:.2f} s')


if __name__ == '__main__':
    main()
