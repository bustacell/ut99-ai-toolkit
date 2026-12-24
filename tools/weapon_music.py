r"""Music played by the game's own weapons: a text score in, a stereo WAV and the time of every shot out.

  python tools\weapon_music.py docs\examples\weapon-music\shchedryk.txt OUT.wav --events OUT.json
  options: --sounds FOLDER_OR_PACKAGE ...   where the sounds are (default: System\*.u of the UT folder in config.json)

Playing a gunshot faster or slower does not make a note: it has no pitch to shift. Here the first moment of the shot
strikes a resonator that is tuned to the note, as a hammer strikes a string, and the shot itself is mixed in on top.
So a shock rifle sings in tune and still sounds like one.

The score is a text file:

  beat 180                       beats per minute, a note without a length lasts one beat
  bar 3                          beats per bar (optional): every bar between | must then add up, or its number is named
  room 1.1 -14                   seconds and level of the hall
  voice tune  enforcer.E_Shot  up 12  pan -0.1  decay 0.25
  voice drum  Eightball.Ignite  level -2  cut 0.5
  tune | Bb4 A4:.5 Bb4:.5 G4 | [C5 -:2 | D5+F5! C5:2 |]x2      flats b, sharps #, - rest, + chord, ! accent
  tune <-6> | G4:3 |             the voice goes on; quieter by 6 dB from here
  drum | -:12 | [x:3 |]x4        x = the plain sound, without a note

Voice settings: up (semitones), level (dB), pan (-1 left .. 1 right), decay (seconds a note rings, at most its length),
bright (0.5 dull .. 0.9 sharp), blast (dB of the shot on top of its note, -3; off = only the note), low (Hz, cuts the
rumble below), cut (seconds after which a plain sound ends).

OUT.json lists every shot as {"t", "name", "note", "seconds", "sound", "pan", "level"}: let the muzzle flashes, lamps
and cuts of the picture follow the same list, then tools\av_sync.py --at OUT.json can check them in the finished film.

Limits: weapons are short, so long notes fade; write repeated notes instead of holding one. Low notes (below about C3)
get lost in the shot. Use music that is free to use: the example is the melody of 1916, not the later English song.
Needs numpy; for packages (.u, .uax) nothing else, not even an installed game.
"""
import argparse
import functools
import glob
import json
import math
import os
import re
import struct
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 48000
STEPS = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
DEFAULTS = dict(up=0, level=0, pan=0, decay=0.3, bright=0.72, blast=-3, low=120, cut=2.5)
ACCENT = 4                                               # dB of a !


class ScoreError(Exception):
    pass


# --- the score -----------------------------------------------------------------------------------------------

def midi(name):
    m = re.fullmatch(r'([a-gA-G])([#b]*)(-?\d)', name)
    if not m:
        raise ScoreError(f'"{name}" is not a note (examples: C4, F#3, Bb4)')
    return 12 * (int(m[3]) + 1) + STEPS[m[1].lower()] + m[2].count('#') - m[2].count('b')


def unfold(text):
    """[ ... ]x3 written out."""
    while True:
        new = re.sub(r'\[([^\[\]]*)\]x(\d+)', lambda m: (m[1] + ' ') * int(m[2]), text)
        if new == text:
            if '[' in text or ']' in text:
                raise ScoreError('a [ ... ]x2 is not complete')
            return text
        text = new


def read_line(text, voice, bar):
    """Adds the notes of one line to the voice."""
    for word in re.findall(r'\||<[^<>]*>|[^\s|<>]+', unfold(text)):
        if word == '|':
            used = voice['at'] - voice['bar_at']
            if bar and used and abs(used - bar) > 1e-6:
                raise ScoreError(f'{voice["name"]}, bar {voice["bars"] + 1}: {used:g} beats instead of {bar:g}')
            voice['bars'] += used > 0
            voice['bar_at'] = voice['at']
            continue
        if word[0] == '<':
            voice['gain'] = float(word[1:-1])
            continue
        what, _, length = word.partition(':')
        beats = float(length or 1)
        loud = voice['gain'] + ACCENT * what.endswith('!')
        what = what.rstrip('!')
        if beats <= 0:
            raise ScoreError(f'{word}: a length must be above 0')
        if what != '-':
            for n in what.split('+'):
                voice['notes'].append((voice['at'], beats, None if n == 'x' else midi(n), loud))
        voice['at'] += beats


def read_score(text):
    """-> (settings, {voice name: voice}) with voice['notes'] = [(beat, beats, midi or None, dB)]"""
    head, voices = dict(beat=120.0, bar=0.0, room=(0.9, -14.0)), {}
    for number, line in enumerate(text.splitlines(), 1):
        words = re.sub(r'(^|\s)#(\s.*|$)', '', line).split()                                  # "# text", but not F#4
        if not words:
            continue
        key = words[0]
        try:
            if key in ('beat', 'bar'):
                head[key] = float(words[1])
            elif key == 'room':
                head[key] = float(words[1]), float(words[2])
            elif key == 'voice':
                name, sound, rest = words[1], words[2], words[3:]
                v = dict(DEFAULTS, name=name, sound=sound, notes=[], at=0.0, bar_at=0.0, bars=0, gain=0.0)
                for k, val in zip(rest[::2], rest[1::2]):
                    if k not in DEFAULTS:
                        raise ScoreError(f'unknown setting "{k}"')
                    v[k] = None if val == 'off' else float(val)
                voices[name] = v
            elif key in voices:
                read_line(' '.join(words[1:]), voices[key], head['bar'])
            else:
                raise ScoreError(f'"{key}" is neither a setting nor a voice')
        except (IndexError, ValueError):
            raise ScoreError(f'line {number}: cannot read "{line.strip()}"') from None
        except ScoreError as e:
            raise ScoreError(f'line {number}: {e}') from None
    if not any(v['notes'] for v in voices.values()):
        raise ScoreError('there are no notes in it')
    return head, voices


# --- the sounds ----------------------------------------------------------------------------------------------

def resample(x, rate, loop=False):
    """To 48 kHz through the spectrum (the sounds are short). loop: the end runs on into the start"""
    if rate == SR:
        return x
    g = math.gcd(SR, rate)
    n = len(x) if loop else -(-(len(x) + rate // 20) // (rate // g)) * (rate // g)
    m = round(n * SR / rate)
    s = np.fft.rfft(x, n)
    keep = min(len(s), m // 2 + 1)
    out = np.zeros(m // 2 + 1, complex)
    out[:keep] = s[:keep]
    return np.fft.irfft(out, m)[:m if loop else len(x) * SR // rate] * (m / n)


def decode(data, loop=False):
    """A PCM WAV file, 8, 16 or 24 bit -> mono samples at 48 kHz"""
    fmt = pcm = None
    at = 12
    while at + 8 <= len(data):
        tag, size = data[at:at + 4], struct.unpack_from('<I', data, at + 4)[0]
        if tag == b'fmt ':
            fmt = struct.unpack_from('<HHIIHH', data, at + 8)
        elif tag == b'data':
            pcm = data[at + 8:at + 8 + size]
        at += 8 + size + size % 2
    if data[:4] != b'RIFF' or not fmt or pcm is None or fmt[0] not in (1, 0xFFFE) or fmt[5] not in (8, 16, 24):
        raise ScoreError('is not a plain PCM WAV')
    channels, rate, bits = fmt[1], fmt[2], fmt[5]
    pcm = pcm[:len(pcm) // (channels * bits // 8) * (channels * bits // 8)]
    if bits == 8:
        x = np.frombuffer(pcm, np.uint8).astype(float) / 128 - 1
    elif bits == 16:
        x = np.frombuffer(pcm, '<i2') / 32768
    else:
        b = np.frombuffer(pcm, np.uint8).reshape(-1, 3).astype(np.int32)
        x = ((b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16) ^ 0x800000) / 0x800000 - 1
    return resample(x.reshape(-1, channels).mean(1), rate, loop)


class Sounds:
    """Finds a sound by its name (enforcer.E_Shot or just E_Shot) in folders of WAV files and in UT packages."""

    def __init__(self, places):
        self.known = {}
        for place in places:
            if os.path.isdir(place):
                for path in sorted(glob.glob(os.path.join(place, '**', '*.wav'), recursive=True)):
                    self.add(os.path.splitext(os.path.basename(path))[0], path, None)
            else:
                sys.path[:0] = [p for p in (os.path.join(HERE, 'blender'),) if p not in sys.path]
                import ut_export
                pkg = ut_export.open_package(place)
                for _, name, e in ut_export.objects(pkg, ('sound',)):
                    self.add(name, pkg, e)

    def add(self, name, where, e):
        for key in (name, name.split('.')[-1]):
            self.known.setdefault(key.lower(), (where, e))

    def __call__(self, name, loop=False):
        if name.lower() not in self.known:
            near = [k for k in self.known if name.split('.')[-1].lower()[:4] in k][:6]
            raise ScoreError(f'the sound {name} is not there' + (f' (similar: {", ".join(near)})' if near else ''))
        where, e = self.known[name.lower()]
        if e is None:
            with open(where, 'rb') as f:
                data = f.read()
        else:
            import ut_export
            data = ut_export.read_file(where, e)[1]
        try:
            return decode(data, loop)
        except ScoreError as err:
            raise ScoreError(f'the sound {name} {err}') from None


def default_places():
    try:
        import ddconfig
    except SystemExit:
        raise ScoreError('there is no config.json, so name the sounds: --sounds FOLDER_OR_PACKAGE') from None
    return [p for p in (os.path.join(ddconfig.UT, 'System', n) for n in ('Botpack.u', 'UnrealShare.u', 'UnrealI.u'))
            if os.path.isfile(p)]


# --- the instrument ------------------------------------------------------------------------------------------

def db(x):
    return 10 ** (x / 20)


def fade(x, start=0.0005, end=0.03):
    a, b = min(max(int(start * SR), 1), len(x)), min(max(int(end * SR), 1), len(x))
    x = x.copy()
    x[:a] *= np.linspace(0, 1, a)
    x[-b:] *= np.linspace(1, 0, b) ** 2
    return x


def convolve(x, h):
    n = 1 << (len(x) + len(h) - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(h, n), n)[:len(x) + len(h) - 1]


def highpass(x, hz):
    """Second-order Butterworth, applied to the spectrum; causal, so nothing sounds before the shot."""
    n = 1 << (len(x) + SR // 5).bit_length()
    s = 1j * np.fft.rfftfreq(n, 1 / SR) / hz
    return np.fft.irfft(np.fft.rfft(x, n) * s * s / (s * s + math.sqrt(2) * s + 1), n)[:len(x)]


@functools.lru_cache(2)
def ear(n):
    """K weighting of ITU-R BS.1770 for the spectrum of n samples"""
    z = np.exp(-2j * np.pi * np.fft.rfftfreq(n))
    return ((1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z)
            / (1 - 1.69065929318241 * z + 0.73248077421585 * z * z)
            * (1 - 2 * z + z * z) / (1 - 1.99004745483398 * z + 0.99007225036621 * z * z))


def weighted(x):
    """As the ear weighs it"""
    n = 1 << (len(x) + 4800).bit_length()
    return np.fft.irfft(np.fft.rfft(x, n) * ear(n), n)[:len(x)]


def loudness(x):
    """dB as the ear weighs it, over the parts within 20 dB of the loudest 0.1 s"""
    e, w = weighted(x) ** 2, SR // 10
    e = e[:len(e) // w * w].reshape(-1, w).mean(1) if len(e) >= w else np.array([e.sum() / w])
    e = e[e > e.max() * 0.01] if e.max() > 0 else e
    return -0.691 + 10 * math.log10(e.mean() + 1e-12)


def onset(x):
    """First sample that belongs to the shot, not to the silence before it."""
    e = np.convolve(np.abs(x), np.ones(240) / 240)[:len(x)]
    return max(int(np.argmax(e > 0.12 * e.max())) - 240, 0)


def ring(shot, note, seconds, v):
    """The resonator: harmonics of the note, the higher ones die away sooner, struck by 50 ms of the shot."""
    f = 440 * 2 ** ((note - 69) / 12)
    decay = min(v['decay'], seconds)
    t = np.arange(int(4 * decay * SR)) / SR
    body = np.zeros(len(t))
    for h in range(1, 10):
        if f * h < 11000:
            body += v['bright'] ** h * np.sin(2 * np.pi * f * h * t + 1.7 * h) * np.exp(-t / decay * h ** 0.55)
    return fade(convolve(fade(shot[:int(0.05 * SR)], end=0.03), body)[:len(t)], end=0.02)


def play(shot, note, seconds, v):
    """One shot, 20 dB below full scale before the voice's level."""
    if note is None:
        y = fade(shot[:int(v['cut'] * SR)], end=0.4 * min(v['cut'], len(shot) / SR))
        return y * db(-20 - loudness(y))
    y = ring(shot, note + v['up'], seconds, v)
    y *= db(-20 - loudness(y))
    if v['blast'] is not None:
        blast = fade(shot[:int(0.15 * SR)], end=0.08)
        blast *= db(-20 + v['blast'] - loudness(blast))
        y = np.pad(y, (0, max(len(blast) - len(y), 0)))
        y[:len(blast)] += blast
    return y


def hall(x, seconds, level):
    """Adds a hall to stereo sound: noise that dies away, duller towards its end."""
    if level <= -60:
        return x
    n = int(seconds * SR)
    rng, t = np.random.default_rng(1999), np.arange(n) / SR
    out = np.zeros((len(x) + n, 2))
    out[:len(x)] = x
    mono = x.mean(1)
    for c in range(2):
        noise = rng.standard_normal(n)
        dull = np.convolve(noise, np.ones(12) / 12, 'same') * 3
        mix = np.clip(t / seconds * 2, 0, 1)
        h = (noise * (1 - mix) + dull * mix) * np.exp(-6.9 * t / seconds)
        h[:int(0.012 * SR)] = 0
        h /= math.sqrt((h ** 2).sum())
        wet = convolve(0.6 * x[:, c] + 0.4 * mono, h)
        out[:len(wet), c] += wet[:len(out)] * db(level)
    return out


def limit(x, ceiling=-1.0):
    """Turns the loudest peaks down for a few milliseconds instead of clipping them."""
    top, w = db(ceiling), SR // 200
    peak = np.pad(np.abs(x).max(1), (w, w))
    held = np.lib.stride_tricks.sliding_window_view(peak, 2 * w + 1).max(1)                   # looks ahead and back
    gain = np.minimum(1, top / np.maximum(held, 1e-9))
    gain = np.convolve(np.pad(gain, (w // 2, w // 2), 'edge'), np.ones(2 * (w // 2) + 1) / (2 * (w // 2) + 1), 'valid')
    return np.clip(x * gain[:, None], -top, top)


def perform(head, voices, sounds, target=-16.0):
    """-> (stereo samples, list of shots)"""
    beat, events, cache = 60 / head['beat'], [], {}
    end = max(at + beats for v in voices.values() for at, beats, _, _ in v['notes']) * beat
    mix = np.zeros((int((end + 3) * SR), 2))
    for v in voices.values():
        if not v['notes']:
            continue
        x = sounds(v['sound'])
        shot = highpass(x[onset(x):], v['low'] or 20)
        angle = (min(max(v['pan'], -1), 1) + 1) * math.pi / 4
        sides = np.array([math.cos(angle), math.sin(angle)]) * math.sqrt(2)
        for at, beats, note, loud in v['notes']:
            key = v['name'], note, beats
            if key not in cache:
                cache[key] = play(shot, note, beats * beat, v)
            y, i = cache[key], round(at * beat * SR)
            y = y[:len(mix) - i]
            mix[i:i + len(y)] += y[:, None] * sides * db(v['level'] + loud)
            events.append(dict(t=round(at * beat, 4), name=v['name'], note=note, seconds=round(beats * beat, 4),
                               sound=v['sound'], pan=v['pan'], level=v['level'] + loud))
    mix = hall(mix, *head['room'])
    mix *= db(target - loudness(mix.sum(1) / math.sqrt(2)))
    heard = np.nonzero(np.abs(mix).max(1) > db(-60))[0]                                       # no silence at the end
    mix = mix[:min(heard[-1] + SR // 4, len(mix))]
    return limit(mix), sorted(events, key=lambda e: (e['t'], e['name']))


def write_wav(path, x):
    """16 bit stereo with a little noise against rounding errors in the quiet end."""
    rng = np.random.default_rng(1)
    pcm = np.clip(np.round(x * 32767 + rng.random(x.shape) - rng.random(x.shape)), -32768, 32767).astype('<i2')
    with wave.open(path, 'wb') as f:
        f.setparams((2, 2, SR, 0, 'NONE', ''))
        f.writeframes(pcm.tobytes())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('score')
    ap.add_argument('out', help='.wav file')
    ap.add_argument('--sounds', nargs='+', metavar='PLACE', help='folders with .wav files or UT packages (.u, .uax)')
    ap.add_argument('--events', help='.json file for the time of every shot')
    a = ap.parse_args()
    try:
        with open(a.score, encoding='utf-8') as f:
            head, voices = read_score(f.read())
        x, events = perform(head, voices, Sounds(a.sounds or default_places()))
    except (ScoreError, OSError) as e:
        raise SystemExit(f'MUSIC: {e}')
    write_wav(a.out, x)
    if a.events:
        with open(a.events, 'w', encoding='utf-8') as f:
            json.dump(events, f, indent=0)
    print(f'{a.out}: {len(x) / SR:.1f} s, {len(events)} shots, {len(voices)} voices')
    return 0


if __name__ == '__main__':
    sys.exit(main())
