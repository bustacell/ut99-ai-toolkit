"""Turn the sound file the game wrote itself (OpenAL Soft's "wave" output) into the WAV that Complete-Take.ps1 expects.

    python tools/mapgen/al_sound.py take.al.wav take.wav

Film-Map.ps1 -Sound calls it. The game's file is 32-bit float and can go over full scale in a big fight: it is turned
down here so that nothing clips. Writes take.wav (stereo, 16 bit) and take.wav.json with the wall-clock time of the
first sample, as loop_rec.py does. A file the game never closed (it was stopped) is read too.
"""
import json
import os
import struct
import sys
import wave

import numpy as np

# The file exists a moment before the first sound is written to it, so by its creation time alone the sound runs early:
# 40 to 50 ms, measured in two takes on muzzle flashes and on logged kills against the announcer.
LAG = 0.05


def read(path):
    """(samples as float32 [n, channels], sample rate); sizes in the header may be missing."""
    with open(path, 'rb') as fh:
        b = fh.read()
    if b[:4] not in (b'RIFF', b'RF64') or b'fmt ' not in b[:200] or b'data' not in b[:400]:
        raise ValueError(f'not a wave file: {path}')
    f = b.index(b'fmt ') + 8
    tag, ch, rate, _, _, bits = struct.unpack('<HHIIHH', b[f:f + 16])
    if tag == 0xFFFE:
        tag = struct.unpack('<H', b[f + 24:f + 26])[0]
    kind = {(3, 32): '<f4', (1, 16): '<i2'}.get((tag, bits))
    if not kind:
        raise ValueError(f'sound format {tag} with {bits} bit is not supported')
    d = b.index(b'data', f) + 8
    size = struct.unpack('<I', b[d - 4:d])[0]
    end = d + size if 0 < size <= len(b) - d else len(b)
    step = ch * bits // 8
    x = np.frombuffer(b[d:d + (end - d) // step * step], kind).astype(np.float32).reshape(-1, ch)
    return (x if kind == '<f4' else x / 32768), rate


def created(path):
    s = os.stat(path)
    return getattr(s, 'st_birthtime', s.st_ctime)


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 2
    src, out = argv
    x, rate = read(src)
    if x.shape[1] != 2 or not len(x):
        raise ValueError(f'{len(x)} samples with {x.shape[1]} channels, expected stereo sound')
    peak = float(np.abs(x).max())
    x = x * min(1.0, 0.97 / max(peak, 1e-6))
    with wave.open(out, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype('<i2').tobytes())
    with open(out + '.json', 'w') as fh:
        json.dump({'start_epoch': created(src) + LAG, 'seconds': len(x) / rate, 'peak': peak}, fh)
    print(f'game sound: {len(x) / rate:.1f} s, loudest sample {peak:.2f} of full scale'
          + (f', turned down by {20 * np.log10(peak / 0.97):.1f} dB' if peak > 0.97 else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
