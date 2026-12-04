"""Cut one INSIDE THE MIND chapter from engine-captured frames (Shoot-MindSequence.ps1) with narration and game sound.

  python mind_cut.py CHAPTER.json [--jobs 8] [--frames-only]

CHAPTER.json:
{"out": "ch1.mp4", "fps": 60, "narration_dir": "...\\narration", "bed_db": -17,
 "narration": [["01_01", 0.8], ["01_02", 14.2]],                 # line id, chapter time (s)
 "shots": [{"frames": "dir",                                     # capture dir (frames.txt + frames\\NNNNN.png)
            "anchors": [[0, 79.0], [12, 81.0], [15, 81.0], [16, 80.2]],  # film s (within the shot) -> demo s
            "audio": "a.mp4", "audio_start": 78.5,               # real-time game sound of the span (Render-Clip)
            "eye": {"dir": "eyedir", "from": 80.0, "to": 81.0},  # optional first-person pass for the inset
            "split": "dir2"}]}                                   # optional: second capture, side by side
Anchors with the same demo time freeze the picture (sound silent), falling demo time rewinds it (sound reversed).
The demo holds ~120 states per second, so slow motion blends the two states around each film frame's exact time
(engine-drawn text barely changes between states); inset and split halves of a fast-turning eye take single states.
"""
import argparse
import bisect
import json
import os
import shutil
import subprocess
from multiprocessing import Pool

from PIL import Image

EYE_IN = (1353, 59, 1872, 351)          # inside of the engine-drawn eye inset (x=0.705, y=0.055, w=0.27 at 1080p)
G = {}


def states(d):
    out, last = [], None
    for i, l in enumerate(open(os.path.join(d, 'frames.txt'))):
        t = float(l.split('|')[0][2:])
        if t != last:
            p = os.path.join(d, 'frames', f'{i:05d}.png')
            if not os.path.exists(p):
                p = p[:-4] + '.jpg'          # captures converted to JPEG to save disk (frames_to_jpg.py)
            out.append((t, p))
            last = t
    return out


def demo_at(anch, ft):
    for (f0, d0), (f1, d1) in zip(anch, anch[1:]):
        if ft <= f1:
            return d0 + (d1 - d0) * (ft - f0) / max(f1 - f0, 1e-9)
    return anch[-1][1]


def pick(st, t, blend=True, window=1.0):
    """The state at demo time t. blend: crossfade to the next state only in the last `window` part of the interval
    (1 = linear blend all the way; a moving camera makes engine text double while two states are mixed)."""
    ts = [s[0] for s in st]
    j = min(max(bisect.bisect_right(ts, t) - 1, 0), len(ts) - 2)
    (t0, p0), (t1, p1) = st[j], st[j + 1]
    w = min(max((t - t0) / max(t1 - t0, 1e-9), 0.0), 1.0)
    if blend and window < 1.0:
        w = max(0.0, (w - (1 - window)) / window)
    if not blend or w < 0.06 or w > 0.94:
        return Image.open(p0 if w < 0.5 else p1).convert('RGB')
    return Image.blend(Image.open(p0).convert('RGB'), Image.open(p1).convert('RGB'), w)


def speed_at(anch, ft):
    for (f0, d0), (f1, d1) in zip(anch, anch[1:]):
        if ft <= f1:
            return abs(d1 - d0) / max(f1 - f0, 1e-9)
    return 1.0


def init(spec_path):
    spec = json.load(open(spec_path, encoding='utf-8'))
    G['spec'] = spec
    G['shots'] = []
    for sh in spec['shots']:
        G['shots'].append({'sh': sh, 'st': states(sh['frames']),
                           'eye': states(sh['eye']['dir']) if sh.get('eye') else None,
                           'split': states(sh['split']) if sh.get('split') else None})


def frame(job):
    k, si, ft, out = job
    S = G['shots'][si]
    sh = S['sh']
    t = demo_at(sh['anchors'], ft)
    moving = True
    if S['split']:
        a, b = pick(S['st'], t, False), pick(S['split'], t, False)
        w, h = a.size
        im = Image.new('RGB', (w, h))
        q = w // 4
        im.paste(a.crop((q, 0, q + w // 2, h)), (0, 0))
        im.paste(b.crop((q, 0, q + w // 2, h)), (w // 2, 0))
        for x in range(w // 2 - 2, w // 2 + 2):
            for y in range(h):
                im.putpixel((x, y), (0, 0, 0))
    else:
        # >= 0.45x every film frame has its own recorded state (~120 per demo second): no blend needed;
        # slower: crossfade only in the last 35 % of each state (default; 'blend_window' per shot). A freeze takes one
        # recorded state as it is: a held crossfade shows every engine-drawn word twice for seconds.
        sp = speed_at(sh['anchors'], ft)
        im = pick(S['st'], t, 1e-6 < abs(sp) < 0.45, sh.get('blend_window', 0.35))
    e = sh.get('eye')
    if e and e['from'] <= t < e['to'] and S['eye']:
        border = im.getpixel((EYE_IN[0] - 1, (EYE_IN[1] + EYE_IN[3]) // 2))
        if sum(border[:3]) < 40:            # only where the engine drew the inset frame (bot alive)
            eye = pick(S['eye'], t, False).resize((EYE_IN[2] - EYE_IN[0], EYE_IN[3] - EYE_IN[1]), Image.LANCZOS)
            im.paste(eye, EYE_IN[:2])
    im.save(out, quality=95, subsampling=0)
    return k


def tempo_chain(sp):
    """atempo factors (each 0.5..2) whose product is sp."""
    f = []
    while sp < 0.5:
        f.append(0.5); sp /= 0.5
    while sp > 2.0:
        f.append(2.0); sp /= 2.0
    f.append(sp)
    return ','.join(f'atempo={x:.5f}' for x in f)


def shot_audio(sh, fps, idx, n_in):
    """filter graph pieces for one shot's game sound remapped like its picture; returns (filters, label)."""
    flt, segs = [], []
    a0 = sh.get('audio_start', sh['anchors'][0][1])
    for s, ((f0, d0), (f1, d1)) in enumerate(zip(sh['anchors'], sh['anchors'][1:])):
        dur = f1 - f0
        if dur <= 0:
            continue
        lab = f's{idx}_{s}'
        if abs(d1 - d0) < 1e-6 or not sh.get('audio'):
            flt.append(f'anullsrc=r=48000:cl=stereo,atrim=0:{dur:.4f}[{lab}]')
        else:
            lo, hi = sorted((d0 - a0, d1 - a0))
            rev = ',areverse' if d1 < d0 else ''
            sp = abs(d1 - d0) / dur
            flt.append(f'[{n_in}:a]atrim={max(lo, 0):.4f}:{hi:.4f},asetpts=PTS-STARTPTS,aresample=48000,'
                       f'aformat=channel_layouts=stereo{rev},{tempo_chain(sp)},apad,atrim=0:{dur:.4f}[{lab}]')
        segs.append(f'[{lab}]')
    flt.append(''.join(segs) + f'concat=n={len(segs)}:v=0:a=1[shot{idx}]')
    return flt, f'[shot{idx}]'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('spec')
    ap.add_argument('--jobs', type=int, default=8)
    ap.add_argument('--frames-only', action='store_true')
    a = ap.parse_args()
    spec = json.load(open(a.spec, encoding='utf-8'))
    fps = spec.get('fps', 60)
    base = os.path.dirname(os.path.abspath(a.spec))
    seq = os.path.join(base, os.path.splitext(os.path.basename(spec['out']))[0] + '_seq')
    shutil.rmtree(seq, ignore_errors=True)
    os.makedirs(seq)
    jobs, k = [], 0
    for si, sh in enumerate(spec['shots']):
        n = int(round(sh['anchors'][-1][0] * fps))
        for i in range(n):
            jobs.append((k, si, i / fps, os.path.join(seq, f'{k:05d}.jpg')))
            k += 1
    with Pool(a.jobs, initializer=init, initargs=(a.spec,)) as pool:
        for _ in pool.imap_unordered(frame, jobs, chunksize=8):
            pass
    if a.frames_only:
        return
    dur = k / fps
    # game sound in Python (mind_sound.py): every source sound once; slow motion = stretch or real-speed events with a
    # reverb bloom, freezes ring out, rewinds tape-style
    from mind_sound import shot_sound, write_wav
    import numpy as np
    parts = []
    for sh in spec['shots']:
        n = int(round(sh['anchors'][-1][0] * fps)) / fps
        if sh.get('audio'):
            x = shot_sound(sh['audio'], sh.get('audio_start', sh['anchors'][0][1]), sh['anchors'])
        else:
            x = np.zeros((0, 2), np.float32)
        want = int(round(n * 48000))
        x = np.concatenate([x[:want], np.zeros((max(0, want - len(x)), 2), np.float32)])
        parts.append(x)
    bed = os.path.join(base, os.path.splitext(os.path.basename(spec['out']))[0] + '_bed.wav')
    write_wav(bed, np.concatenate(parts) if parts else np.zeros((1, 2), np.float32))
    ins = ['-framerate', str(fps), '-i', os.path.join(seq, '%05d.jpg'), '-i', bed]
    flt, n_in = [f"[1:a]volume={spec.get('bed_db', -9)}dB[bed]"], 2
    nar = []
    for j, (lid, at) in enumerate(spec.get('narration', [])):
        ins += ['-i', os.path.join(spec['narration_dir'], lid + '.wav')]
        ms = int(at * 1000)
        flt.append(f'[{n_in}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[n{j}]')
        nar.append(f'[n{j}]')
        n_in += 1
    if nar:
        # the same dry dialog chain as film_mix.py (an echo on the voice sounds cheap); a quick preview mix only:
        # the film's soundtrack is mixed once over all parts by film_mix.py
        from film_mix import VOICE_CHAIN
        flt.append(''.join(nar) + f'amix=inputs={len(nar)}:normalize=0,{VOICE_CHAIN},'
                   'loudnorm=I=-16:TP=-2:LRA=11[nar]')
        flt.append('[nar][bed]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.89[a]')
    else:
        flt.append('[bed]alimiter=limit=0.89[a]')
    out = os.path.join(base, spec['out'])
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *ins, '-filter_complex', ';'.join(flt), '-map', '0:v',
                    '-map', '[a]', '-t', f'{dur:.3f}', '-c:v', 'libx264', '-crf', '17', '-preset', 'slow',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', out], check=True)
    if not spec.get('keep_seq'):
        shutil.rmtree(seq, ignore_errors=True)
    print('wrote', out, round(dur, 2), 's')


if __name__ == '__main__':
    main()
