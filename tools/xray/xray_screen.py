# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Inventory local UE1 maps and make contact sheets of their floor plans."""

import argparse
import csv
import hashlib
from pathlib import Path
import struct
import tempfile
import zipfile

import numpy as np
from PIL import Image, ImageDraw
import xray_level as level
from xray_sightline import surfaces

LIMIT = 128 * 1024**2
WIDTH, HEIGHT, COLS, ROWS = 256, 150, 6, 6
FIND = {'rifle', 'sniperrifle', 'playerstart'}


def inventory(path):
    pkg = level.Package(path)
    floors = [pts for pts, normal in surfaces(pkg) if normal[2] >= 0.7]
    rifles, starts = [], []
    for entry in pkg.exports:
        kind = pkg.class_of(entry).lower()
        if kind in FIND and entry['size'] > 0:
            loc = pkg.open(entry)[1].get('Location', [0.0, 0.0, 0.0])
            (starts if kind == 'playerstart' else rifles).append(loc)
    return floors, rifles, starts


def plan(floors, rifles, starts, label):
    tile = Image.new('RGB', (WIDTH, HEIGHT), '#0b111a')
    draw = ImageDraw.Draw(tile)
    draw.text((6, 3), label[:38].encode('ascii', 'replace').decode(), fill='white')
    points = np.vstack(floors)
    lo, hi = points.min(axis=0), points.max(axis=0)
    scale = min((WIDTH - 14) / max(1, hi[0] - lo[0]), (HEIGHT - 28) / max(1, hi[1] - lo[1]))

    def xy(p):
        return ((np.asarray(p)[:2] - (hi + lo)[:2] / 2) * scale + [WIDTH / 2, HEIGHT / 2 + 8]).tolist()

    for face in sorted(floors, key=lambda p: p[:, 2].mean()):
        t = int(126 * (face[:, 2].mean() - lo[2]) / max(1, hi[2] - lo[2]))
        draw.polygon([tuple(xy(p)) for p in face], fill=(34 + t, 58 + t, 82 + t))
    for group in (starts, rifles):
        for p in group:
            x, y = xy(p)
            if 2 <= x < WIDTH - 2 and 19 <= y < HEIGHT - 2:
                if group is starts:
                    draw.rectangle((x - 1, y - 1, x + 1, y + 1), 'white')
                else:
                    draw.ellipse((x - 3, y - 3, x + 3, y + 3), '#ff4c29')
    return tile


def safe(text):
    # These cells can be controlled by the author of a downloaded archive.
    return (
        "'" + text
        if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n'))
        else text
    )


def screen(paths, out, only_rifles=False):
    out.mkdir(parents=True, exist_ok=False)
    seen = {}
    number = 0
    page = None
    with (
        tempfile.TemporaryDirectory() as work,
        (out / 'index.csv').open('w', encoding='utf-8-sig', newline='') as f,
    ):
        writer = csv.writer(f)
        writer.writerow(['source', 'member', 'member_timestamp', 'sha256', 'rifles', 'starts', 'tile', 'status'])

        def record(path, member=None, read=None):
            nonlocal number, page
            name = member.filename if member else path.name
            stamp = '%04d-%02d-%02d %02d:%02d:%02d' % member.date_time if member else ''
            row = [safe(str(path)), safe(name), stamp, '', '', '', '']
            try:
                if (member.file_size if member else path.stat().st_size) > LIMIT:
                    raise ValueError('map over 128 MiB')
                data = read(member) if member else path.read_bytes()
                sha = row[3] = hashlib.sha256(data).hexdigest()
                if sha in seen:
                    writer.writerow(row[:4] + seen[sha] + ['duplicate'])
                    return
                # Never extract a member under a name taken from its archive.
                temp = Path(work) / 'input.unr'
                temp.write_bytes(data)
                floors, guns, starts = inventory(temp)
                row[4:6] = [len(guns), len(starts)]
                if not floors:
                    status = 'no floors'
                elif only_rifles and not guns:
                    status = 'filtered'
                else:
                    tile = plan(floors, guns, starts, f'{number + 1} {Path(name).stem}')
                    index = number % (COLS * ROWS)
                    if index == 0:
                        page = Image.new('RGB', (WIDTH * COLS, HEIGHT * ROWS))
                    page.paste(tile, (WIDTH * (index % COLS), HEIGHT * (index // COLS)))
                    number += 1
                    row[6] = number
                    status = 'ok'
                    if index == COLS * ROWS - 1:
                        page.save(out / f'plans-{number // (COLS * ROWS):03}.png')
                        page = None
                seen[sha] = row[4:]
            except (
                ValueError,
                IndexError,
                struct.error,
                OverflowError,
                OSError,
                RuntimeError,
                zipfile.BadZipFile,
            ) as exc:
                status = 'error: ' + type(exc).__name__ + ' ' + str(exc)
            writer.writerow(row + [status])

        for path in paths:
            if path.suffix.lower() == '.unr':
                record(path)
            elif path.suffix.lower() == '.zip':
                try:
                    with zipfile.ZipFile(path) as archive:
                        maps = [m for m in archive.infolist() if m.filename.lower().endswith('.unr')]
                        if not maps:
                            writer.writerow([safe(str(path))] + [''] * 6 + ['no maps'])
                        for member in maps:
                            record(path, member, archive.read)
                except (zipfile.BadZipFile, OSError, ValueError) as exc:
                    writer.writerow([safe(str(path))] + [''] * 6 + ['error: ' + str(exc)])
            else:
                raise ValueError(f'Expected a .zip or .unr file, got {path}')
        if page is not None:
            page.save(out / f'plans-{1 + number // (COLS * ROWS):03}.png')
    return number


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path, help='New directory for index.csv and numbered PNG sheets')
    parser.add_argument('inputs', type=Path, nargs='+', help='Local .unr files, .zip files or folders')
    parser.add_argument('--rifles', action='store_true', help='Only draw plans with standard rifles')
    args = parser.parse_args()
    paths = []
    for src in args.inputs:
        if src.is_dir():
            paths.extend(sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() in ('.unr', '.zip')))
        else:
            paths.append(src)
    if not paths:
        parser.error('No maps or archives found')
    print(screen(paths, args.out, args.rifles), 'plans written. See index.csv for skipped maps.')
