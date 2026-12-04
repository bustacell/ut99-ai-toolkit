"""Convert a capture's frames\\NNNNN.png to high-quality JPEG (q95, 4:4:4) and delete the PNGs.
A 1080p UT screenshot is ~3 MB as PNG, ~0.4 MB as JPEG; a two-minute film needs ~14,000 of them.

  python frames_to_jpg.py CAPTURE_DIR [CAPTURE_DIR ...]
"""
import glob
import os
import sys
from multiprocessing import Pool

from PIL import Image


def conv(p):
    Image.open(p).convert('RGB').save(p[:-4] + '.jpg', quality=95, subsampling=0)
    os.remove(p)


if __name__ == '__main__':
    for d in sys.argv[1:]:
        files = sorted(glob.glob(os.path.join(d, 'frames', '*.png')))
        with Pool(8) as pool:
            pool.map(conv, files, chunksize=16)
        print(d, len(files), 'converted')
