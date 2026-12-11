"""Mobile-feed check for thumbnails: each one at 320x180 with the duration pill YouTube draws bottom-right.

Thumbnails are judged at the size most viewers see them, so a sheet of candidates is written before upload: the
pill must not cover the title or the face. Use the film's own length as the duration, so the pill has its real width.

  python thumb_qa.py OUT.jpg THUMB1.jpg THUMB2.jpg THUMB3.jpg --duration 12:34 [--label A --label B ...]
"""
import argparse
import os

from PIL import Image, ImageDraw, ImageFont

FEED_W, FEED_H = 320, 180
PILL_INSET = 4                      # the pill's distance from the right and bottom edge, in feed pixels
PILL_PAD_X, PILL_PAD_Y = 4, 1
MARGIN = 20
GAP = 20
LABEL_H = 28


def load_font(size):
    for name in ('bahnschrift.ttf', 'segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf'):
        for path in (name, os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', name)):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def feed_size(img):
    """The thumbnail as the mobile feed shows it: 320x180."""
    return img.convert('RGB').resize((FEED_W, FEED_H), Image.LANCZOS)


def pill_box(d, duration, font):
    """(x0, y0, x1, y1) of the duration pill inside a feed tile: sized to its text, in the bottom-right corner."""
    l, t, r, b = d.textbbox((0, 0), duration, font=font)
    w, h = r - l + 2 * PILL_PAD_X, b - t + 2 * PILL_PAD_Y
    x1, y1 = FEED_W - PILL_INSET, FEED_H - PILL_INSET
    return x1 - w, y1 - h, x1, y1


def sheet(paths, duration='10:00', labels=None):
    """One RGB sheet: the candidates side by side at feed size, the duration pill on each, labels underneath."""
    labels = labels or [os.path.splitext(os.path.basename(p))[0] for p in paths]
    w = MARGIN * 2 + len(paths) * FEED_W + (len(paths) - 1) * GAP
    h = MARGIN * 2 + FEED_H + LABEL_H
    out = Image.new('RGB', (w, h), (15, 15, 15))
    d = ImageDraw.Draw(out)
    f_pill, f_label = load_font(12), load_font(14)
    x0p, y0p, x1p, y1p = pill_box(d, duration, f_pill)
    for i, p in enumerate(paths):
        x0 = MARGIN + i * (FEED_W + GAP)
        with Image.open(p) as im:
            out.paste(feed_size(im), (x0, MARGIN))
        d.rounded_rectangle([x0 + x0p, MARGIN + y0p, x0 + x1p, MARGIN + y1p], radius=3, fill=(0, 0, 0))
        l, t, _, _ = d.textbbox((0, 0), duration, font=f_pill)
        d.text((x0 + x0p + PILL_PAD_X - l, MARGIN + y0p + PILL_PAD_Y - t), duration, font=f_pill, fill=(255, 255, 255))
        d.text((x0, MARGIN + FEED_H + 6), labels[i] if i < len(labels) else '', font=f_label, fill=(220, 225, 230))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('thumbs', nargs='+')
    ap.add_argument('--duration', default='10:00', help="the film's length as YouTube shows it, e.g. 12:34")
    ap.add_argument('--label', action='append', default=[])
    a = ap.parse_args()
    sh = sheet(a.thumbs, a.duration, a.label or None)
    sh.save(a.out, quality=92)
    print(a.out, sh.size[0], 'x', sh.size[1])


if __name__ == '__main__':
    main()
