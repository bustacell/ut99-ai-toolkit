r"""Make silenced copies of UT sound packages, so a demo plays without them (tools\Render-Clip.ps1 -MuteSounds).

A demo only plays with exactly the packages it was recorded with, so an Announcer.uax with other voices is refused. A copy
that keeps the package ID and the size, and only has silence where the sounds were, is accepted.

  python tools\mute_sounds.py Announcer SomeServerPack --game C:\UnrealTournament --out muted

A package is a name (looked up in Sounds\, System\ and the download cache), a cache ID (32 hex digits) or a file. When there
are several versions of a name, the tool lists their IDs. The game's files are only read. EVERY sound in the package goes
silent, not only the voices. Used with the game: docs\GAME-SOUND.md.
"""
import argparse
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from install_packages import package_guid  # noqa: E402

PCM, FLOAT, EXTENSIBLE = 1, 3, 0xFFFE


def mute(data):
    """(silenced copy of a package's bytes, number of sounds). Same length; only the samples change."""
    b, n, i = bytearray(data), 0, 0
    while (i := b.find(b'RIFF', i)) >= 0:
        if b[i + 8:i + 12] != b'WAVE':
            i += 4
            continue
        end = min(len(b), i + 8 + struct.unpack_from('<I', b, i + 4)[0])
        p, bits = i + 12, None
        while p + 8 <= end:
            tag, size = bytes(b[p:p + 4]), struct.unpack_from('<I', b, p + 4)[0]
            if tag == b'fmt ' and p + 24 <= end:
                kind, bits = struct.unpack_from('<H', b, p + 8)[0], struct.unpack_from('<H', b, p + 22)[0]
                if kind not in (PCM, FLOAT, EXTENSIBLE):
                    raise ValueError(f'a sound at byte {i} is compressed (WAV format {kind}): cannot silence it')
            elif tag == b'data':
                if bits is None:
                    raise ValueError(f'a sound at byte {i} has no format')
                size = min(size, end - p - 8)
                b[p + 8:p + 8 + size] = (b'\x80' if bits == 8 else b'\0') * size   # 8-bit samples rest at 128
                n += 1
            p += 8 + size + (size & 1)
        i = max(p, i + 12) if p <= end else end
    return bytes(b), n


def cached(game):
    """{ID: file name} from Cache\\cache.ini."""
    p, out = os.path.join(game, 'Cache', 'cache.ini'), {}
    if os.path.isfile(p):
        with open(p, encoding='latin-1') as fh:
            for line in fh:
                if m := re.match(r'\s*([0-9A-Fa-f]{32})\s*=\s*(\S.*?)\s*$', line):
                    out[m[1].upper()] = m[2]
    return out


def find(name, game):
    """(source file, file name for the copy) of a package given as a file, a cache ID or a name."""
    names = cached(game) if game else {}

    def in_cache(guid):
        return os.path.join(game, 'Cache', guid + '.uxx')
    if os.path.isfile(name):
        stem, ext = os.path.splitext(os.path.basename(name))
        if ext.lower() != '.uxx':
            return name, os.path.basename(name)
        known = names.get(stem.upper()) or cached(os.path.dirname(os.path.dirname(os.path.abspath(name)))).get(stem.upper())
        if not known:
            raise ValueError(f'{name}: its real name is not in cache.ini')
        return name, os.path.basename(known)
    if not game:
        raise ValueError(f'{name}: no such file (give --game to look it up by name)')
    if re.fullmatch('[0-9A-Fa-f]{32}', name):
        if name.upper() not in names or not os.path.isfile(in_cache(name.upper())):
            raise ValueError(f'{name}: not in the download cache')
        return in_cache(name.upper()), os.path.basename(names[name.upper()])
    want, hits = os.path.splitext(name)[0].lower() if name.lower().endswith(('.uax', '.u')) else name.lower(), {}
    for folder, ext in (('Sounds', '.uax'), ('System', '.u')):
        d = os.path.join(game, folder)
        for f in os.listdir(d) if os.path.isdir(d) else ():
            if f.lower() == want + ext:
                hits.setdefault(package_guid(os.path.join(d, f)), (os.path.join(d, f), f))
    for guid, f in names.items():
        if os.path.splitext(f)[0].lower() == want and os.path.isfile(in_cache(guid)):
            hits.setdefault(guid, (in_cache(guid), os.path.basename(f)))
    if not hits:
        raise ValueError(f'{name}: no such package in {game}')
    if len(hits) > 1:
        raise ValueError(f'{name}: several versions. Give the file or the ID the demo uses (the "USES GUID=" lines in '
                         'System\\UnrealTournament.log after it started):\n' +
                         '\n'.join(f'  {g}  {p}' for g, (p, _) in hits.items()))
    return next(iter(hits.values()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('packages', nargs='+')
    ap.add_argument('--game', help='UT folder, to look packages up by name or ID')
    ap.add_argument('--out', required=True, help='folder for the copies (never a folder of the game)')
    a = ap.parse_args(argv)
    try:
        out = os.path.realpath(a.out)
        if a.game and os.path.commonprefix([os.path.normcase(out) + os.sep, os.path.normcase(os.path.realpath(a.game)) + os.sep]) \
                == os.path.normcase(os.path.realpath(a.game)) + os.sep:
            raise ValueError('--out is inside the game folder')
        done = []
        for name in a.packages:                 # everything is checked before the first file is written
            src, fname = find(name, a.game)
            if package_guid(src) is None:
                raise ValueError(f'{src}: not a UT package')
            dst = os.path.join(out, fname)
            if os.path.exists(dst) and os.path.samefile(src, dst):
                raise ValueError(f'{src}: the copy would replace it')
            if any(dst.lower() == d.lower() for d, _, _ in done):
                raise ValueError(f'{fname}: given twice')
            with open(src, 'rb') as fh:
                b, n = mute(fh.read())
            if not n:
                raise ValueError(f'{src}: no sounds in it')
            done.append((dst, b, n))
    except (ValueError, OSError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return 1
    os.makedirs(out, exist_ok=True)
    for dst, b, n in done:
        with open(dst, 'wb') as fh:
            fh.write(b)
        print(f'{dst}: {n} sounds silenced')
    return 0


if __name__ == '__main__':
    sys.exit(main())
