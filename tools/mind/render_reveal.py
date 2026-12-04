"""INSIDE THE MIND, the reveal: the real Bot.uc source in the UnrealEd script editor look, then the whole file as a map
with its 21 states and every FRand() roll lit, a fade into a game frame and the end card.
Writes OUT_DIR\\frames\\NNNNN.jpg + frames.txt (t = film time), cut with mind_cut.py (identity anchors).

  python render_reveal.py BOT_UC GAME_FRAME.png OUT_DIR [--fps 60]
Timing (film s) follows the narration: 07_01 at 0.6 (name 4.0-6.5, 7,627 lines 6.5-13.9, states 13.9, FRand 15.8),
07_02 at 19.6 (map holds, "still just code" 24.1, fade to the game 26.6-32.4), end card 32.4-38.5.
"""
import argparse
import os
import re
import sys
from multiprocessing import Pool

from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
MONO = 'C:/Windows/Fonts/cour.ttf'
UI = 'C:/Windows/Fonts/tahoma.ttf'
UIB = 'C:/Windows/Fonts/tahomabd.ttf'
KW = set('class extends var local function event state auto simulated native final if else return while for do '
         'switch case break default static defaultproperties ignores begin goto latent singular'.split())
BLUE, GREEN, BLACK, GREY = (0, 0, 190), (0, 128, 0), (0, 0, 0), (150, 150, 150)
G = {}


def tokens(line):
    """(text, colour) runs: comments green, keywords blue, the rest black (UnrealEd 2 script editor colours)."""
    out = []
    i = line.find('//')
    code, com = (line, '') if i < 0 else (line[:i], line[i:])
    for tok in re.split(r'(\W)', code):
        if tok:
            out.append((tok, BLUE if tok.lower() in KW else BLACK))
    if com:
        out.append((com, GREEN))
    return out


def page(top, hl=None, hl_col=(255, 238, 120), marks=None):
    """One editor page starting at line `top` (float: smooth scroll). marks: {line: [(substring, rgb), ...]} boxes
    behind single words (e.g. FRand() in a formula)."""
    L = G['lines']
    im = Image.new('RGB', (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    fm, fu = G['fm'], G['fu']
    # title bar like a 1999 Windows MDI child: UnrealEd's script window
    d.rectangle([0, 0, W, 34], fill=(0, 0, 128))
    d.text((14, 7), 'UnrealEd - Script: Botpack.Bot', font=G['fub'], fill=(255, 255, 255))
    d.rectangle([0, 34, 86, H], fill=(236, 233, 216))
    lh = 25
    first = int(top)
    off = (top - first) * lh
    for k in range(-1, (H - 40) // lh + 2):
        n = first + k
        if n < 0 or n >= len(L):
            continue
        y = 44 + k * lh - off
        if hl and n in hl:
            d.rectangle([86, y - 2, W, y + lh - 3], fill=hl_col)
        d.text((10, y), f'{n + 1:5d}', font=fm, fill=GREY)
        if marks and n in marks:
            txt = L[n].expandtabs(4)
            for sub, col in marks[n]:
                i = txt.find(sub)
                if i >= 0:
                    x0 = 100 + d.textlength(txt[:i], font=fm)
                    d.rectangle([x0 - 3, y - 2, x0 + d.textlength(sub, font=fm) + 3, y + lh - 3], fill=col)
        x = 100
        for tok, col in tokens(L[n].expandtabs(4)):
            d.text((x, y), tok, font=fm, fill=col)
            x += d.textlength(tok, font=fm)
    return im


def file_map(t_states, t_rand, a_states, a_rand):
    """The whole file: one thin bar per line (length = line length), 12 columns; states / FRand lines lit."""
    L = G['lines']
    im = Image.new('RGB', (W, H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    cols, top, ch = 12, 70, 940
    per = -(-len(L) // cols)
    cw = (W - 120) / cols
    for n, line in enumerate(L):
        c, r = divmod(n, per)
        x0 = 60 + c * cw
        y = top + r * ch / per
        ln = min(len(line.expandtabs(4)), 120) / 120 * (cw - 16)
        if ln > 0:
            d.line([(x0, y), (x0 + ln, y)], fill=(205, 205, 205), width=1)
    d.text((60, 22), f'Bot.uc   {len(L):,} lines'.replace(',', ','), font=G['fub'], fill=(0, 0, 0))
    for n in G['states'][:int(round(a_states * len(G['states'])))]:
        c, r = divmod(n, per)
        x0, y = 60 + c * cw, top + r * ch / per
        d.rectangle([x0 - 3, y - 2, x0 + cw - 14, y + 2], fill=(255, 200, 0))
        name = L[n].split('state')[-1].strip().split()[0]
        d.text((x0 + 4, y - 22), name, font=G['fus'], fill=(120, 80, 0))
    for n in G['rand'][:int(round(a_rand * len(G['rand'])))]:
        c, r = divmod(n, per)
        x0, y = 60 + c * cw, top + r * ch / per
        d.ellipse([x0 + cw - 26, y - 4, x0 + cw - 18, y + 4], fill=(230, 90, 20))
    if a_states > 0:
        d.text((W - 520, 22), f"{int(round(a_states * len(G['states'])))} states", font=G['fub'], fill=(150, 100, 0))
    if a_rand > 0:
        d.text((W - 300, 22), f"FRand() x {int(round(a_rand * len(G['rand'])))}", font=G['fub'], fill=(200, 70, 10))
    return im


def end_card():
    im = Image.new('RGB', (W, H), (0, 0, 0))
    d = ImageDraw.Draw(im)
    t = 'INSIDE THE MIND OF LOQUE'
    f = ImageFont.truetype(UIB, 64)
    d.text(((W - d.textlength(t, font=f)) / 2, 440), t, font=f, fill=(255, 255, 255))
    small = ImageFont.truetype(UI, 24)
    for k, s in enumerate(['Unreal Tournament (c) 1999 Epic Games']):      # no tool credit inside the film
        d.text(((W - d.textlength(s, font=small)) / 2, 560 + k * 40), s, font=small, fill=(170, 170, 170))
    return im


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def frame(job):
    k, t, out = job
    L = G['lines']
    if t < 6.5:                                           # the top of the file, slow drift; the name lit 4.0-6.5
        im = page(t * 0.6, hl={0} if t >= 4.0 else None)
    elif t < 13.9:                                        # all 7,627 lines fly past
        u = ease((t - 6.5) / 7.4)
        im = page(3.8 + u * (len(L) - 44))
    elif t < 32.4:
        a_s = ease((t - 13.9) / 1.4)
        a_r = ease((t - 15.8) / 2.2)
        im = file_map(t, t, a_s, a_r)
        if t >= 26.6:                                     # "...it looks a lot like someone thinking": into the game
            g = G['game']
            z = 1 + 0.06 * (t - 26.6) / 5.8
            gw, gh = int(W * z), int(H * z)
            gi = g.resize((gw, gh), Image.LANCZOS).crop(((gw - W) // 2, (gh - H) // 2, (gw - W) // 2 + W,
                                                         (gh - H) // 2 + H))
            im = Image.blend(im, gi, ease((t - 26.6) / 1.6))
    else:
        im = end_card() if t >= 33.0 else Image.blend(G['game'], end_card(), ease((t - 32.4) / 0.6))
    im.save(out, quality=94, subsampling=0)
    return k


def init(src, game):
    G['lines'] = open(src, encoding='latin-1').read().splitlines()
    G['states'] = [n for n, l in enumerate(G['lines']) if re.match(r'^(auto )?state ', l)]
    # FRand() calls in code only (// and /* */ stripped; careful: '//*****' is a line comment, not a block start)
    code, inblock = [], False
    for l in G['lines']:
        c = ''
        i = 0
        while i < len(l):
            if inblock:
                j = l.find('*/', i)
                if j < 0:
                    i = len(l)
                else:
                    inblock, i = False, j + 2
            else:
                j, k = l.find('/*', i), l.find('//', i)
                if k >= 0 and (j < 0 or k < j):
                    c += l[i:k]; i = len(l)
                elif j >= 0:
                    c += l[i:j]; inblock, i = True, j + 2
                else:
                    c += l[i:]; i = len(l)
        code.append(c)
    G['rand'] = [n for n, c in enumerate(code) for _ in range(c.count('FRand()'))]
    G['fm'] = ImageFont.truetype(MONO, 20)
    G['fu'] = ImageFont.truetype(UI, 18)
    G['fub'] = ImageFont.truetype(UIB, 22)
    G['fus'] = ImageFont.truetype(UI, 15)
    G['game'] = Image.open(game).convert('RGB').resize((W, H)) if game else None


def dice_frame(job):
    """Chapter 5 opener: Bot.uc's ChooseAttackMode, lit as the narration names it (05_01 at 0.5 s):
    line of sight 4.5, chase (Hunting) 7.8, wait (StakeOut) 8.7, the formula 10.7 with distance / danger / dice."""
    k, t, out = job
    hl, col, marks = set(), (255, 238, 120), {}
    if t >= 4.5:
        hl.add(3994)
    if t >= 7.8:
        hl.add(4023)
    if t >= 8.7:
        hl.add(4028)
    if t >= 10.7:
        hl |= {4018, 4019}
        if t >= 10.9:
            marks.setdefault(4018, []).append(('VSize(Enemy.Location - Location)', (150, 210, 255)))
        if t >= 11.9:
            marks.setdefault(4019, []).append(('RelativeStrength(Enemy)', (255, 170, 120)))
        if t >= 12.9:
            marks.setdefault(4019, []).append(('FRand()', (255, 120, 60)))
    im = page(3986 + min(t, 15) * 0.15, hl=hl, hl_col=col, marks=marks)
    im.save(out, quality=94, subsampling=0)
    return k


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'dice':          # render_reveal.py dice BOT_UC OUT_DIR
        out = sys.argv[3]
        fr = os.path.join(out, 'frames'); os.makedirs(fr, exist_ok=True)
        n = int(15.0 * 60)
        jobs = [(k, k / 60, os.path.join(fr, f'{k:05d}.jpg')) for k in range(n)]
        with Pool(8, initializer=init, initargs=(sys.argv[2], None)) as pool:
            for _ in pool.imap_unordered(dice_frame, jobs, chunksize=8):
                pass
        with open(os.path.join(out, 'frames.txt'), 'w') as f:
            for k in range(n):
                f.write(f't={k / 60:.4f}|n={k}\n')
        print(n, 'frames')
        return
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('game')
    ap.add_argument('out')
    ap.add_argument('--fps', type=int, default=60)
    a = ap.parse_args()
    fr = os.path.join(a.out, 'frames')
    os.makedirs(fr, exist_ok=True)
    n = int(38.5 * a.fps)
    jobs = [(k, k / a.fps, os.path.join(fr, f'{k:05d}.jpg')) for k in range(n)]
    with Pool(8, initializer=init, initargs=(a.src, a.game)) as pool:
        for _ in pool.imap_unordered(frame, jobs, chunksize=8):
            pass
    with open(os.path.join(a.out, 'frames.txt'), 'w') as f:
        for k in range(n):
            f.write(f't={k / a.fps:.4f}|n={k}\n')
    init(a.src, a.game)
    print(n, 'frames;', len(G['states']), 'states,', len(G['rand']), 'FRand()')


if __name__ == '__main__':
    main()
