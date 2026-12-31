r"""Write with the game's own letters: reads a UT99 bitmap font out of a package and draws text with it.

  python tools\blender\ut_font.py X:\UT\Textures\LadderFonts.utx                                     lists its fonts
  python tools\blender\ut_font.py X:\UT\Textures\LadderFonts.utx UTLadder60 "FINAL MATCH" out.png --colour FFD700

The picture is transparent around the letters. "\n" in the text starts a new line, --scale 3 enlarges.
In a script: F = Font(path, 'UTLadder60'); F.shape('text', scale) -> how much of each pixel the letter covers, 0 to 1;
F.width('text') -> pixels, F.glyphs[ord('A')] -> that letter alone, for text that appears letter by letter.

Where the letters are (UT99): LadderFonts.utx the yellow ladder menu (UTLadder8 to 60), UWindowFonts.utx the menus and
windows (Tahoma, TahomaB, UTFont), Botpack.u the scoreboard digits (LEDFont). Some fonts hold capitals or digits only; a missing letter is named. A few tiny
ones (SmallFont of Engine.u, TinyFont of UnrealShare.u) are stored in another way and are refused.
Take a big size and enlarge little: a 14-pixel letter enlarged for 4K turns round and wobbly.

The fonts belong to the game. Use them in your pictures and films from your own copy; never put the font files or an
exported alphabet into a repository or a download.
"""
import argparse
import os
import struct
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'mapatlas')]
from unrpkg import open_package  # noqa: E402
from ut_export import open_object, read_texture  # noqa: E402


def names(pkg):
    return [e['name'] for e in pkg.exports if pkg.class_name(e) == 'Font' and e['size'] > 0]


def enlarge(a, scale):
    """Bigger letters with firm edges: enlarge softly, then make the edge steep again. Thin strokes are lifted first, or
    they would break (the middle of an X, the dot of an i)."""
    if scale == 1:
        return a
    from PIL import Image
    big = Image.fromarray((np.pad(a, 2) ** .7).astype(np.float32)).resize(
        ((a.shape[1] + 4) * scale, (a.shape[0] + 4) * scale), Image.BICUBIC)
    return np.clip((np.asarray(big)[2 * scale:-2 * scale, 2 * scale:-2 * scale] - .5) * scale * .8 + .5, 0, 1)


class Font:
    def __init__(self, path, name):
        pkg = open_package(path)
        e = next((e for e in pkg.exports if pkg.class_name(e) == 'Font' and e['size'] > 0 and e['name'].lower() == name.lower()), None)
        if e is None:
            raise ValueError(f'no font {name} in {os.path.basename(path)}; it has: {", ".join(names(pkg)) or "none"}')
        r, _ = open_object(pkg, e)
        self.name, self.glyphs = e['name'], []
        for _ in range(r.idx()):                          # pages: a texture and where each letter lies on it
            ref = r.idx()
            boxes = [struct.unpack('<4i', r.raw(16)) for _ in range(r.idx())]
            page = read_texture(pkg, pkg.exports[ref - 1]) if ref > 0 else None
            if page is None:
                raise ValueError(f'the letters of {self.name} lie in another package or are missing')
            ink = np.where(page[1], 0, page[0].max(-1)) / 255                                    # brightness = cover
            self.glyphs += [ink[v:v + h, u:u + w] for u, v, w, h in boxes]
        self.height = max((g.shape[0] for g in self.glyphs), default=0)

    def glyph(self, c):
        if ord(c) >= len(self.glyphs) or not self.glyphs[ord(c)].size and c != ' ':
            raise ValueError(f'{self.name} has no letter {c!r}')
        return self.glyphs[ord(c)]

    def width(self, line):
        return sum(self.glyph(c).shape[1] for c in line)

    def shape(self, text, scale=1):
        lines = text.split('\n')
        out = np.zeros((self.height * len(lines), max(1, *map(self.width, lines))))
        for i, line in enumerate(lines):
            x = 0
            for c in line:
                g = self.glyph(c)
                out[i * self.height:i * self.height + g.shape[0], x:x + g.shape[1]] = g
                x += g.shape[1]
        return enlarge(out, scale)


def main():
    ap = argparse.ArgumentParser(description="Text in the game's own letters.")
    ap.add_argument('package')
    ap.add_argument('font', nargs='?')
    ap.add_argument('text', nargs='?')
    ap.add_argument('out', nargs='?', metavar='OUT.png')
    ap.add_argument('--colour', default='FFFFFF', help='like FFD700')
    ap.add_argument('--scale', type=int, default=1)
    a = ap.parse_args()
    if not a.font:
        print('\n'.join(names(open_package(a.package))) or 'no fonts in this package')
        return
    try:
        colour = bytes.fromhex(a.colour.lstrip('#'))
    except ValueError:
        colour = b''
    if not a.out or a.scale < 1 or len(colour) != 3:
        ap.error('needs FONT "TEXT" OUT.png, --colour as six digits like FFD700 and --scale of at least 1')
    try:
        cover = Font(a.package, a.font).shape(a.text.replace('\\n', '\n'), a.scale)
    except ValueError as x:
        raise SystemExit(str(x))
    rgba = np.dstack([np.broadcast_to(np.frombuffer(colour, np.uint8), (*cover.shape, 3)), np.round(cover * 255).astype(np.uint8)])
    from PIL import Image
    Image.fromarray(rgba).save(a.out)
    print(f'written: {a.out}, {cover.shape[1]} x {cover.shape[0]}')


if __name__ == '__main__':
    main()
