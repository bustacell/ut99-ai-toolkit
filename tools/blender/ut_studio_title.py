r"""Titles for UT Studio films, drawn on the finished picture: same place and size in a small rehearsal and in 4K.

In the film file, where a shot is built (times are seconds of the shot; example: docs/examples/ut-studio/arena.py):
  from ut_studio_title import Title
  stage.titles = [Title('FACING WORLDS', 0.4, 2.6), Title('Red leads 2 to 1', 0.8, 2.6, at=(0.5, 0.92), size=0.025)]
  stage.fade = 0.5, 0                                             seconds out of black and into black (0 = none)
Titles stand on top of a fade, so the last one can stay on black. For anything else on the finished picture, such as a
HUD or lettering of your own, put a function (picture, second) -> picture into the same list.

A font is a file beside the film, a path, or the file name of an installed font. Without one: Arial Bold, or the bold
font that the system has. A text too wide for the picture is made smaller. In a tall picture it keeps to the area that
YouTube leaves free on a Short (docs/BOT-YEARBOOK-SHORTS.md). Needs Pillow.
"""
import dataclasses
import functools
import math
import os

import cv2
import numpy as np

from assetpaths import find_font

BOLD = 'arialbd.ttf', 'LiberationSans-Bold.ttf', 'Inter-Bold.otf', 'DejaVuSans-Bold.ttf'
WIDE, TALL = (0.04, 0.96, (0.5, 0.85)), (0.037, 0.833, (0.5, 0.64))       # free from, to (parts of the width), usual place


def ramp(t, seconds, fade):
    """0 .. 1: how far something is there at t that lasts so many seconds, comes in over fade[0] and goes over fade[1]"""
    x = min(max(min(t / fade[0] if fade[0] else 1, (seconds - t) / fade[1] if fade[1] else 1), 0), 1)
    return x * x * (3 - 2 * x) if 0 <= t < seconds else 0.0


@dataclasses.dataclass
class Title:
    text: str                                            # \n starts a new line
    begin: float = 0.0                                   # seconds of the shot
    end: float = None                                    # None = end of the shot
    at: tuple = None                                     # its middle, as part of width and height; None = below the middle
    size: float = 0.05                                   # height of a capital letter, as part of the picture's shorter side
    font: str = None
    colour: str = 'ffffff'
    fade: tuple = (0.25, 0.35)                           # seconds in and out
    shadow: float = 0.7                                  # 0 .. 1: how dark it gets around the letters

    def __post_init__(self):
        if self.end is not None and self.end <= self.begin:
            raise SystemExit(f'TITLE: {self.text!r} ends before it begins')


def font_file(name, folder):
    if name is None:
        return find_font(*BOLD)
    path = os.path.join(folder, name)
    found = path if os.path.isfile(path) else find_font(os.path.basename(name))
    if not found:
        raise SystemExit(f'TITLE: no font {name}, neither in {folder} nor installed')
    return found


@functools.lru_cache(16)
def lettering(text, path, capital):
    """-> (letters, darkness around them, both 0 .. 255, and where in them the middle of the text is: x, y).
    path: None = Pillow's own font; capital: pixels"""
    from PIL import Image, ImageDraw, ImageFont
    font = functools.partial(ImageFont.truetype, path) if path else ImageFont.load_default
    rough = font(100)
    none = bytes(rough.getmask('\U0010ffff'))            # what this font shows for a letter that it doesn't have
    lost = [c for c in dict.fromkeys(text) if not c.isspace() and bytes(rough.getmask(c)) in (none, b'')]
    if lost:
        raise SystemExit(f'TITLE: {os.path.basename(path or "the font")} has no {" ".join(lost)}')
    f = font(max(round(100 * capital / -rough.getbbox('H', anchor='ls')[1]), 1))
    lines, step, pad = text.split('\n'), 1.75 * capital, math.ceil(capital)
    boxes = [f.getbbox(line, anchor='ms') for line in lines]                                  # x from its middle, y from its base
    left, right = min(b[0] for b in boxes) - pad, max(b[2] for b in boxes) + pad
    top = min(k * step + b[1] for k, b in enumerate(boxes)) - pad
    bottom = max(k * step + b[3] for k, b in enumerate(boxes)) + pad
    img = Image.new('L', (math.ceil(right - left), math.ceil(bottom - top)))
    for k, line in enumerate(lines):
        ImageDraw.Draw(img).text((-left, k * step - top), line, 255, f, anchor='ms')
    letters = np.array(img)
    # tight around the letters: a wide soft shadow loses white letters on a white wall
    dark = np.clip(cv2.GaussianBlur(letters, (0, 0), 0.18 * capital) * 2.4, 0, 255).astype(np.uint8)
    return letters, dark, (-left, ((len(lines) - 1) * step - capital) / 2 - top)


def draw(img, titles, t, seconds, folder='.'):
    """The picture [H, W, 3] of the second t of a shot that lasts so many seconds -> the same with its titles.
    folder: where the fonts lie that a title names"""
    h, w = img.shape[:2]
    left, right, usual = WIDE if w >= h else TALL
    for s in titles:
        if callable(s):
            img = s(img, t)
            continue
        if s.begin >= seconds:
            raise SystemExit(f'TITLE: {s.text!r} begins at {s.begin:g} s, but the shot has only {seconds:g} s')
        there = ramp(t - s.begin, (seconds if s.end is None else s.end) - s.begin, s.fade)
        if not there:
            continue
        (x, y), path, capital = s.at or usual, font_file(s.font, folder), s.size * min(w, h)
        letters, dark, middle = lettering(s.text, path, capital)
        wide, room = letters.shape[1] - 2 * math.ceil(capital), 2 * w * min(x - left, right - x)
        if wide > room > 0:
            letters, dark, middle = lettering(s.text, path, capital * room / wide)
        a, b = round(x * w - middle[0]), round(y * h - middle[1])
        x0, y0, x1, y1 = max(a, 0), max(b, 0), min(a + letters.shape[1], w), min(b + letters.shape[0], h)
        if x0 >= x1 or y0 >= y1:
            continue
        cut = slice(y0 - b, y1 - b), slice(x0 - a, x1 - a), None
        img = np.array(img)                              # the renderer's own picture can only be read
        part = img[y0:y1, x0:x1] * (1 - dark[cut] / 255.0 * (s.shadow * there))
        part += (np.array(list(bytes.fromhex(s.colour.lstrip('#')))) - part) * (letters[cut] / 255.0 * there)
        img[y0:y1, x0:x1] = part.round()
    return img
