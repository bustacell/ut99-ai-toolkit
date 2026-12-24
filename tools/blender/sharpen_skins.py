r"""UT skins and textures at four times the size for 4K close-ups: sharp instead of blurred.

  python tools\blender\sharpen_skins.py IN... OUT_DIR --model X:\UTDD\realesrgan\models\realesrgan-x4plus [--wrap]
  IN: picture files or folders (from a package: ut_export.py PACKAGE FOLDER --kind texture --png)

UT's skins have 256 x 256 pixels, so in a 4K close-up one of them covers a dozen screen pixels. The network Real-ESRGAN
redraws them at 1024 x 1024: edges, trims and lettering become crisp, the painting stays the original. It runs on the
processor (13 seconds and 1.7 GB per skin on four cores). The results work as skins in ut_studio.py and in Blender.

Needs `pip install ncnn` and the files realesrgan-x4plus.param and .bin from the official ZIP (docs/PORTABLE.md, 6c).

What it takes care of:
- Every result is shrunk back and compared with its original; one that differs too much is not written.
- It works in tiles with a common border, or a 1024-pixel texture would need many GB.
- --wrap for textures that repeat (floors, walls), or a seam shows at every repetition.
- Holes (alpha) are filled with the nearest colour before and cut out again after.
- One picture after the other: three processes with four threads each took 110 seconds per skin instead of 13.

Limits: a network guesses. Look at faces and lettering before you use them; it cannot read what the skin does not show.
"""
import argparse
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ut_studio import closed  # noqa: E402

TILE, BORDER, SCALE = 128, 12, 4
RMS, WORST = 14, 70                                      # largest accepted difference to the original, in 8-bit steps


def load_network(model, threads=0):
    """model: path of the two model files without their ending -> function: float32 [3, h, w] -> [3, 4h, 4w]"""
    try:
        import ncnn
    except ImportError:
        raise SystemExit('SHARPEN: ncnn is missing (pip install ncnn)') from None
    for ending in ('.param', '.bin'):
        if not os.path.isfile(model + ending):
            raise SystemExit(f'SHARPEN: {model + ending} not found (docs/PORTABLE.md, 6c)')
    net = ncnn.Net()
    net.opt.use_vulkan_compute = False
    if threads:
        net.opt.num_threads = threads
    net.load_param(model + '.param')
    net.load_model(model + '.bin')

    def enlarge(tile):
        run = net.create_extractor()
        tile = np.ascontiguousarray(tile)                # must live until extract() is done: Mat does not copy it
        run.input('data', ncnn.Mat(tile))
        return np.array(run.extract('output')[1])
    return enlarge


def sharpen(img, enlarge, wrap=False):
    """uint8 [h, w, 3 or 4] -> uint8 [4h, 4w, 3 or 4]"""
    (h, w), b = img.shape[:2], BORDER
    rgb = closed(img)[:, :, :3] if img.shape[2] == 4 else img
    wide = np.pad(rgb.astype(np.float32) / 255, ((b, b), (b, b), (0, 0)), 'wrap' if wrap else 'edge').transpose(2, 0, 1)
    out = np.zeros((h * SCALE, w * SCALE, 3), np.uint8)
    for y in range(0, h, TILE):
        for x in range(0, w, TILE):
            th, tw = min(TILE, h - y), min(TILE, w - x)
            big = enlarge(wide[:, y:y + th + 2 * b, x:x + tw + 2 * b])
            big = big[:, b * SCALE:(b + th) * SCALE, b * SCALE:(b + tw) * SCALE].transpose(1, 2, 0)
            out[y * SCALE:(y + th) * SCALE, x * SCALE:(x + tw) * SCALE] = np.clip(big * 255 + 0.5, 0, 255)
    if img.shape[2] == 4:
        alpha = cv2.resize(img[:, :, 3], (w * SCALE, h * SCALE), interpolation=cv2.INTER_CUBIC)
        out = np.dstack([out, alpha])
    return out


def difference(img, big):
    """How far the result, shrunk back, is from its original: (mean, worst places). Holes do not count."""
    small = cv2.resize(big[:, :, :3], img.shape[1::-1], interpolation=cv2.INTER_AREA).astype(float)
    d = small - img[:, :, :3]
    d = d[img[:, :, 3] >= 128] if img.shape[2] == 4 else d.reshape(-1, 3)
    if not len(d):
        return 0.0, 0.0
    return float(np.sqrt((d ** 2).mean())), float(np.percentile(np.abs(d).mean(1), 99.5))


def pictures(paths):
    for p in paths:
        if os.path.isdir(p):
            yield from (os.path.join(p, f) for f in sorted(os.listdir(p))
                        if f.lower().endswith(('.png', '.bmp', '.jpg', '.webp', '.tga')))
        else:
            yield p


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pictures', nargs='+', metavar='IN')
    ap.add_argument('out', metavar='OUT_DIR')
    ap.add_argument('--model', required=True, help='path of realesrgan-x4plus.param/.bin without the ending')
    ap.add_argument('--wrap', action='store_true', help='the textures repeat (floors, walls)')
    ap.add_argument('--threads', type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    enlarge, bad = None, 0
    for path in pictures(a.pictures):
        target = os.path.join(a.out, os.path.splitext(os.path.basename(path))[0] + '.png')
        if os.path.exists(target):
            print(f'  {target} exists, skipped')
            continue
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED) if os.path.isfile(path) else None
        if img is None or img.dtype != np.uint8:
            print(f'  CHECK {path}: not a picture with 8 bits')
            bad += 1
            continue
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img
        img[:, :, :3] = img[:, :, 2::-1].copy()          # the network wants red first
        enlarge = enlarge or load_network(a.model, a.threads)
        start = time.time()
        big = sharpen(img, enlarge, a.wrap)
        mean, worst = difference(img, big)
        text = f'{os.path.basename(path)}: {time.time() - start:.0f} s, difference to the original {mean:.1f}, ' \
               f'worst places {worst:.0f}'
        if mean > RMS or worst > WORST:
            print(f'  CHECK {text}: not written')
            bad += 1
            continue
        big[:, :, :3] = big[:, :, 2::-1].copy()
        cv2.imencode('.png', big)[1].tofile(target)
        print(f'  {text}')
    print('OK' if not bad else f'{bad} picture(s) to look at')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
