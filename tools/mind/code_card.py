"""Code cards for films: a dark plate with real source lines, keywords coloured and chosen lines highlighted.

Any .uc (or other text) file can be shown. The toolkit ships no game source: point it at a file you have the right to
show, such as the toolkit's own Classes\\*.uc, or a copy from your own install.

  python code_card.py SOURCE.uc --start 40 --lines 18 --hl 52,53 --title "Bot state machine" \
      --caption "Wander picks a random goal" --out card.png [--scale 2]

--scale 2 draws the 1920x1080 design at 3840x2160 (4K). Frames can be piped to FFmpeg instead of saved (render_clip).
"""
import argparse
import os
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CYAN = (82, 212, 255)
AMBER = (255, 182, 42)
WHITE = (238, 244, 250)
DIM = (170, 184, 200)
COMMENT = (108, 162, 128)
BG = (7, 11, 17)
DESIGN_W, DESIGN_H = 1920, 1080

KEYWORDS = set('class extends var local function event state auto simulated native final if else return while for do '
               'switch case break default static defaultproperties ignores begin goto latent singular true false none'
               .split())


def tokenize(line):
    """[(text, colour)] for one source line: keywords, numbers, the rest, and a // comment."""
    i = line.find('//')
    code, com = (line, '') if i < 0 else (line[:i], line[i:])
    out = []
    for tok in re.split(r'(\W)', code):
        if not tok:
            continue
        if tok.lower() in KEYWORDS:
            out.append((tok, CYAN))
        elif re.fullmatch(r'\d+(?:\.\d+)?', tok):
            out.append((tok, AMBER))
        else:
            out.append((tok, WHITE))
    if com:
        out.append((com, COMMENT))
    return out


def load_font(size, bold=False):
    names = ['consolab.ttf' if bold else 'consola.ttf', 'cour.ttf', 'DejaVuSansMono.ttf']
    for name in names:
        for path in (name, os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', name)):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size) if size else ImageFont.load_default()


def _ui_font(size):
    for name in ('bahnschrift.ttf', 'segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf'):
        for path in (name, os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', name)):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def render_card(lines, start, count=18, highlight=(), marks=None, title='', caption='', scale=2, alpha=1.0):
    """One card as an RGB numpy array. `lines` is the file's lines (1-based numbers in `start`, `highlight`, `marks`).

    marks: {line_no: [(substring, RGB), ...]} boxes behind a substring of that line.
    """
    W, H = DESIGN_W * scale, DESIGN_H * scale
    base = np.full((H, W, 3), BG, dtype=np.uint8)
    over = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    a = max(0.0, min(1.0, alpha))
    s = scale

    def px(v):
        return int(round(v * s))

    def col(rgb, k):
        return tuple(rgb) + (int(255 * k * a),)

    d.text((px(110), px(82)), 'SOURCE CODE  ·  EXCERPT', font=_ui_font(px(14)), fill=col(CYAN, 0.9))
    d.text((px(110), px(112)), title, font=_ui_font(px(40)), fill=col(WHITE, 1))
    d.line([(px(110), px(168)), (px(1810), px(168))], fill=col(CYAN, 0.6), width=max(1, px(1.4)))
    f_code, f_no = load_font(px(22)), load_font(px(18))
    highlight, marks = set(highlight), marks or {}
    line_h = 38
    for k in range(count):
        n = start + k
        if n < 1 or n > len(lines):
            continue
        raw = lines[n - 1].expandtabs(4)
        y = 205 + k * line_h
        if n in highlight:
            d.rectangle([px(105), px(y - 4), px(1815), px(y + line_h - 6)], fill=col(AMBER, 0.17))
            d.rectangle([px(105), px(y - 4), px(109), px(y + line_h - 6)], fill=col(AMBER, 0.98))
        d.text((px(118), px(y + 3)), f'{n:5d}', font=f_no, fill=col(DIM, 0.6))
        for sub, rgb in marks.get(n, []):
            idx = raw.find(sub)
            if idx >= 0:
                x0 = px(210) + d.textlength(raw[:idx], font=f_code)
                w = d.textlength(sub, font=f_code)
                d.rectangle([x0 - px(6), px(y - 3), x0 + w + px(6), px(y + line_h - 7)],
                            fill=col(rgb, 0.3), outline=col(rgb, 0.9), width=max(1, px(2)))
        x = px(210)
        for tok, rgb in tokenize(raw):
            d.text((x, px(y)), tok, font=f_code, fill=col(rgb, 0.98))
            x += d.textlength(tok, font=f_code)
    if caption:
        d.line([(px(110), px(922)), (px(1810), px(922))], fill=col(WHITE, 0.27), width=max(1, s))
        d.text((px(110), px(944)), caption, font=_ui_font(px(24)), fill=col(AMBER, 0.96))
    return np.asarray(Image.alpha_composite(Image.fromarray(base).convert('RGBA'), over).convert('RGB'))


def render_clip(lines, start, seconds, out, fps=30, count=18, highlight=(), title='', scale=2, crf=15):
    """Write a still card as a short H.264 clip by piping raw RGB frames to FFmpeg (no PNGs on disk)."""
    frame = render_card(lines, start, count, highlight, title=title, scale=scale)
    h, w = frame.shape[:2]
    cmd = ['ffmpeg', '-hide_banner', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}',
           '-r', str(fps), '-i', '-', '-t', str(seconds), '-c:v', 'libx264', '-crf', str(crf), '-pix_fmt', 'yuv420p',
           '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for _ in range(int(seconds * fps)):
            p.stdin.write(frame.tobytes())
    finally:
        p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError('ffmpeg failed')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source')
    ap.add_argument('--start', type=int, default=1)
    ap.add_argument('--lines', type=int, default=18)
    ap.add_argument('--hl', default='', help='comma-separated line numbers to highlight')
    ap.add_argument('--title', default='')
    ap.add_argument('--caption', default='')
    ap.add_argument('--scale', type=int, default=2)
    ap.add_argument('--out', required=True, help='PNG path')
    a = ap.parse_args()
    with open(a.source, encoding='utf-8', errors='replace') as f:
        lines = f.read().splitlines()
    hl = [int(x) for x in a.hl.split(',') if x.strip()]
    img = render_card(lines, a.start, a.lines, hl, title=a.title, caption=a.caption, scale=a.scale)
    Image.fromarray(img).save(a.out)
    print(a.out, img.shape[1], 'x', img.shape[0])


if __name__ == '__main__':
    main()
