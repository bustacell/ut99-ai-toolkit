r"""The sound of a UT Studio film, written beside its shots: sounds and voices straight out of the game's packages, its
music, and a mix at the loudness of YouTube.

  python tools\blender\ut_studio_film.py FILM.py sound MIX.wav                      renders nothing, so it takes seconds
  python tools\blender\ut_studio_film.py FILM.py join FOLDER OUT.mp4 --audio MIX.wav
  python tools\av_sync.py OUT.mp4 --at MIX.json --audio MIX_effects.wav             does every hit sound when it is seen?

In the film file (whole film: docs/examples/ut-studio/arena.py), where a shot is built, not in its scene(t). Times are
seconds of the shot; use the variables that move the picture, then the two cannot drift apart:
  from ut_studio_sound import Song, Sound, Voice, steps
  stage.sounds = [Sound(fired, 'UnrealShare.Eightball.Ignite', -18, at=muzzle),
                  Sound(fired + flight, 'UnrealShare.General.Explo1', -14, at=wall, sub=0),
                  Voice(2.0, 'voices/line4.wav', at=head, text='Die, human.')]
  stage.sounds += steps(xan.model.landings('RunLgFr', 17, 3.0), at=feet)            a step wherever a foot lands
  stage.room = 1.2, -14                                                             its hall: seconds, dB (None = dry)
and beside SHOTS:
  MUSIC = [Song('Godown', -21)]

A name is Package.Group.Name as in the game's scripts (Package.Name will do), or a sound file beside the film in any
format that FFmpeg reads. The packages come from utRoot in config.json, or from UT = 'folder' in the film file.
docs/CLOUD-FILMS.md section 8 has the names for weapons, players and pickups; ut_export.py PACKAGE --list shows them all.

Levels are LUFS while the sound sounds, whatever the file; values to start from are in that section too. A place (at)
sets only left or right as the camera sees it, not the level. The finished mix has -14 LUFS and a true peak below -1 dB;
the gain that took is printed. While a Voice speaks, music goes down by 8 dB and effects by 3.

Written: MIX.wav; MIX_effects.wav without music and voices, and MIX.json with the time of every sound, both for
av_sync.py; MIX.srt with the subtitles, if a Voice has a text. Needs numpy, and FFmpeg for songs and files.
"""
import dataclasses
import json
import math
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE, os.path.join(os.path.dirname(HERE), 'mapatlas')]
import map_music  # noqa: E402
import weapon_music as wm  # noqa: E402
from assetpaths import MUSIC  # noqa: E402
from unrpkg import Install  # noqa: E402
from weapon_music import SR, db  # noqa: E402

STEREO = 10 * math.log10(2)                              # dB that a sound gains when both sides play it
DUCK = dict(music=-8.0, effects=-3.0)                    # dB while somebody speaks
STONE = 'Botpack.stone02', 'Botpack.stone04', 'Botpack.stone05'                               # of all players and bots


@dataclasses.dataclass
class Sound:
    t: float                                             # second of the shot in which it is first heard
    name: str
    level: float = -18.0
    at: object = None                                    # place in the scene, or function second -> place
    pan: float = 0.0                                     # without a place: -1 left .. 1 right
    up: float = 0.0                                      # semitones higher (and shorter)
    cut: float = None                                    # seconds after which it has faded away
    loop: float = None                                   # seconds for which it repeats; for the game's ambient sounds
    fade: tuple = (0.002, 0.02)                          # seconds in and out
    low: float = 30.0                                    # Hz below which nothing is left
    high: float = None                                   # Hz above which nothing is left; 700 = behind a wall
    sub: float = None                                    # a deep sweep under a bang, this many dB louder than the bang
    peak: bool = False                                   # t is its loudest moment, not its first
    reverse: bool = False                                # backwards, and t is its end: a swell before a hit


@dataclasses.dataclass
class Voice(Sound):
    """Somebody speaks: everything else makes room"""
    level: float = -17.0
    text: str = None                                     # for the subtitles


@dataclasses.dataclass
class Song:
    name: str                                            # file of the Music folder without its ending, or your own file
    level: float = -20.0
    begin: object = None                                 # shot, or (shot, second); None = first picture of the film
    end: object = None                                   # the same; there it has faded out. None = last picture
    start: float = 0.0                                   # second inside the song; it loops at its end
    fade: tuple = (0.05, 1.5)


def steps(times, *names, level=-28.0, **more):
    """Footsteps, each a little different from the one before: two equal ones in a row sound like a machine. Without
    names: those of UT's players and bots"""
    names = names or STONE
    return [Sound(t, names[i % len(names)], level + 1.5 * math.sin(2.4 * i), up=0.8 * math.sin(1.7 * i), **more)
            for i, t in enumerate(times)]


# --- one sound -----------------------------------------------------------------------------------------------

def decode(data, name, channels):
    """Any sound file -> float32 [samples, channels] at 48 kHz"""
    try:
        r = subprocess.run(['ffmpeg', '-v', 'error', '-i', 'pipe:0', '-vn', '-ac', str(channels), '-ar', str(SR), '-f', 'f32le',
                            '-'], input=data, capture_output=True)
    except FileNotFoundError:
        raise SystemExit('SOUND: FFmpeg not found') from None
    if r.returncode or not r.stdout:
        raise SystemExit(f'SOUND: FFmpeg cannot read {name}: {r.stderr.decode(errors="replace").strip()[-200:]}')
    return np.frombuffer(r.stdout, '<f4').reshape(-1, channels)


class Shelf:
    """Sounds and songs by name: files beside the film first, then the packages of the game"""

    def __init__(self, folder, ut):
        self.folder, self.ut, self.install, self.packages, self.known, self.songs = folder, ut, None, {}, {}, {}

    def file(self, name, channels):
        path = os.path.join(self.folder, name)
        if not os.path.isfile(path):
            return None
        with open(path, 'rb') as f:
            return decode(f.read(), name, channels)

    def sound(self, name, loop=False):
        if (name, loop) not in self.known:
            x = self.file(name, 1)
            self.known[name, loop] = self.packed(name, loop) if x is None else x[:, 0].astype(float)
        return self.known[name, loop]

    def packed(self, name, loop):
        package, _, rest = name.partition('.')
        self.install = self.install or Install(self.ut or '')
        found = self.install.candidates(package)
        if not rest or not found:
            raise SystemExit(f'SOUND: {name}: no such file in {self.folder} and no package {package} in the UT folder '
                             f'({self.ut or "not set: utRoot in config.json, or UT in the film file"})')
        key = package.lower()
        try:
            self.packages[key] = self.packages.get(key) or wm.Sounds([found[0][0]])
            return self.packages[key](rest, loop)
        except wm.ScoreError as e:
            raise SystemExit(f'SOUND: {package}: {e}') from None

    def song(self, name):
        if name not in self.songs:
            x = self.file(name, 2)
            music = os.path.join(self.ut, 'Music') if self.ut else None
            self.songs[name] = map_music.load_song(name, MUSIC, music)[0] if x is None else x
        return self.songs[name]


def band(x, low=None, high=None):
    """Second-order filters, applied to the spectrum; causal, so nothing sounds before its time"""
    n = 1 << (len(x) + SR // 5).bit_length()
    f, h = 1j * np.fft.rfftfreq(n, 1 / SR), 1.0
    for hz, power in ((low, 2), (high, 0)):
        if hz:
            s = f / hz
            h = h * s ** power / (s * s + math.sqrt(2) * s + 1)
    return np.fft.irfft(np.fft.rfft(x, n) * h, n)[:len(x)]


def sweep(seconds=1.1):
    """The part of an explosion that you feel: a sine that falls from 90 to 30 Hz"""
    t = np.arange(int(seconds * SR)) / SR
    return wm.fade(np.sin(2 * np.pi * np.cumsum(30 + 60 * np.exp(-5 * t)) / SR) * np.exp(-3.5 * t), 0.004, 0.1)


def play(shelf, s):
    """-> (mono samples at the level of the sound, number of the sample that belongs to the second s.t)"""
    x = shelf.sound(s.name, bool(s.loop))
    if s.loop:
        x = np.resize(x, max(int(s.loop * SR * 2 ** (s.up / 12)), 1))
    if s.up:
        x = wm.resample(x, round(SR * 2 ** (s.up / 12)))
    first = 0 if s.loop else wm.onset(x)
    x = band(x, s.low, s.high)
    if s.cut:
        x = wm.fade(x[:first + int(s.cut * SR)], end=0.3 * s.cut)
    x = wm.fade(x, *s.fade)
    if s.reverse:
        x, first = x[::-1], len(x)
    loud = wm.loudness(x)
    if loud < -90:
        raise SystemExit(f'SOUND: {s.name} is silent' + (' between low and high' if s.high else ''))
    if s.sub is not None:
        deep = sweep()
        deep *= db(loud + s.sub - wm.loudness(deep))
        x = np.pad(x, (0, max(first + len(deep) - len(x), 0)))
        x[first:first + len(deep)] += deep
    if s.peak:
        first = int(np.argmax(np.convolve(x * x, np.ones(480), 'same')))
    return x * db(s.level - STEREO - loud), first


def side(camera, place):
    """Where the camera sees a place: -1 left .. 1 right, 0.7 at the edge of the picture"""
    way = np.asarray(place, float) - camera.eye
    across = float(way @ camera.axes()[0]) / max(float(np.linalg.norm(way)), 1e-9)
    return min(max(0.7 * across / math.sin(math.radians(min(camera.fov, 170)) / 2), -1), 1)


def spread(x, first, s, scene, seconds):
    """Mono -> both sides, as loud on one side as in the middle. A place is followed while the sound lasts."""
    if s.at is None:
        pan = min(max(s.pan, -1), 1)
    else:
        when = np.append(np.arange(-first, len(x) - first, SR // 10), len(x) - first) / SR + s.t
        inside = np.clip(when, 0, max(seconds - 0.001, 0))
        pan = np.interp(np.arange(len(x)), (when - s.t) * SR + first,
                        [side(scene(t), s.at(t) if callable(s.at) else s.at) for t in inside.tolist()])
    angle = (np.asarray(pan) + 1) * math.pi / 4
    return np.stack([x * np.cos(angle), x * np.sin(angle)], 1) * math.sqrt(2)


# --- the whole mix -------------------------------------------------------------------------------------------

def put(bus, at, x):
    """Adds sound to a longer one; what hangs over at the ends is left out."""
    a, b = max(at, 0), min(at + len(x), len(bus))
    if a < b:
        bus[a:b] += x[a - at:b - at]


def loudness(x):
    """LUFS of a whole stereo mix (ITU-R BS.1770: blocks of 0.4 s, without those that are 10 dB quieter than the rest)"""
    tenth = SR // 10
    x = np.pad(x, ((0, max(4 * tenth - len(x), 0)), (0, 0)))
    n = len(x) // tenth
    power = np.zeros(n)
    for a in range(0, n, 100):                           # ten seconds at a time: faster, and small for long films
        lead = min(a, 2)                                 # tenths that the filter needs to settle
        part = np.stack([wm.weighted(x[(a - lead) * tenth:min(a + 100, n) * tenth, c]) for c in (0, 1)], 1)
        power[a:a + 100] = (part[lead * tenth:].reshape(-1, tenth, 2) ** 2).mean(1).sum(1)
    blocks = np.convolve(power, np.ones(4) / 4, 'valid')
    blocks = blocks[blocks > 10 ** ((0.691 - 70) / 10)]
    return -0.691 + 10 * math.log10(blocks[blocks > blocks.mean() / 10].mean()) if len(blocks) else -math.inf


BETWEEN = [np.sinc(np.arange(-15, 17) - part) * np.hanning(34)[1:-1] for part in (0.25, 0.5, 0.75)]


def peaks(x):
    """Highest value of every millisecond, also between the samples (true peak), where a player's converter meets it"""
    ms = SR // 1000
    top = np.zeros(-(-len(x) // ms))
    for c in (0, 1):
        for y in [x[:, c]] + [np.convolve(x[:, c], h, 'same')[:len(x)] for h in BETWEEN]:
            top = np.maximum(top, np.pad(np.abs(y), (0, len(top) * ms - len(y))).reshape(-1, ms).max(1))
    return top


def limit(x, top, ceiling=-1.3):
    """Turns down what would go over the ceiling, from 4 ms before it and back up within a tenth of a second.
    top: peaks(x) -> (sound, gain of every millisecond)"""
    need = np.pad(np.minimum(1, db(ceiling) / np.maximum(top, 1e-9)), (4, 4), constant_values=1.0)
    gain = np.min([np.roll(need, k) for k in range(-3, 4)], 0).tolist()
    now = 1.0
    for i, g in enumerate(gain):
        now = gain[i] = min(g, now + (1 - now) * 0.025)
    gain = np.convolve(gain, np.ones(5) / 5, 'same')[4:-4]
    ms = SR // 1000
    return x * np.interp(np.arange(len(x)) / ms - 0.5, np.arange(len(gain)), gain)[:, None], gain


def master(x, target=-14.0):
    """-> (the mix at the target, gain in dB, how far the limiter went at most in dB, and the second where)"""
    total, top = target - loudness(x), peaks(x)
    if total == math.inf:
        raise SystemExit('SOUND: there is nothing to hear')
    for _ in range(9):                                   # two or three, unless the limiter has much to do
        y, gain = limit(x * db(total), top * db(total))
        off = target - loudness(y)
        if abs(off) < 0.05:
            break
        total += off
    return y, total, 20 * math.log10(max(gain.min(), 1e-9)), int(np.argmin(gain)) / 1000


def quieter(length, spans, amount):
    """Gain over the film that is down by so many dB while somebody speaks; it starts before the first word."""
    t = np.arange(0, length + SR // 100, SR // 100) / SR
    down = np.zeros(len(t))
    for a, b in spans:
        down = np.maximum(down, np.clip(np.minimum((t - a + 0.25) / 0.2, (b + 0.5 - t) / 0.5), 0, 1))
    return np.interp(np.arange(length) / SR, t, db(amount * down * down * (3 - 2 * down)))[:, None]


def mix(film, folder, ut, log=print):
    """film: Film of ut_studio_film.py -> (mix before the last gain, effects alone, sounds as [{t, name, ...}])"""
    starts, count = {}, 0
    for name in film.shots:
        starts[name], count = count, count + film.pictures(name)
    sample = lambda pictures: round(pictures * SR / film.fps)

    def moment(m, default):
        shot, second = (m, 0) if isinstance(m, str) else m or (None, 0)
        if shot is not None and shot not in starts:
            raise SystemExit(f'SOUND: a song needs the shot {shot}, there are: {", ".join(starts)}')
        return default if shot is None else sample(starts[shot]) + round(second * SR)

    shelf, length = Shelf(folder, ut), sample(count)
    bus = {k: np.zeros((length, 2), 'f4') for k in ('effects', 'voices', 'music')}
    said, spans, out, before = [], [], [], 0
    for name in film.only:
        stage, scene = film.shot(name)
        seconds, start, parts = film.pictures(name) / film.fps, sample(starts[name]), []
        for s in sorted(stage.sounds, key=lambda s: s.t):
            if not 0 <= s.t < seconds:
                raise SystemExit(f'SOUND: {s.name} at {s.t:g} s, but the shot {name} has only {seconds:g} s')
            x, first = play(shelf, s)
            parts.append((isinstance(s, Voice), round(s.t * SR) - first, spread(x, first, s, scene, seconds)))
            end = first + int(np.nonzero(np.abs(x[first:]) > 0.02 * np.abs(x).max())[0].max(initial=0))
            entry = dict(t=round(before / film.fps + float(s.t), 4), name=f'{name}: {s.name}', level=round(float(s.level), 1),
                         seconds=round((end - first) / SR, 3), loop=bool(s.loop), voice=isinstance(s, Voice))
            if entry['voice']:
                entry['text'], span = s.text, (start / SR + s.t, start / SR + s.t + (end - first) / SR)
                if spans and span[0] < spans[-1][1]:
                    log(f'  {name} {s.t:.2f}: {s.name} starts while another voice still speaks')
                spans.append(span)
            said.append(entry)
            log(f'  {entry["t"]:7.2f}  {entry["name"]:<52} {s.level:5.1f} LUFS  {entry["seconds"]:.1f} s')
        for voice in (False, True):                      # one hall for each, or a voice would push its own echo down
            mine = [p for p in parts if p[0] == voice]
            if mine:
                at = min(p[1] for p in mine)
                local = np.zeros((max(p[1] + len(p[2]) for p in mine) - at, 2))
                for _, a, x in mine:
                    put(local, a - at, x)
                put(bus['voices' if voice else 'effects'], start + at, wm.hall(local, *stage.room) if stage.room else local)
        out.append((start, sample(starts[name] + film.pictures(name))))
        before += film.pictures(name)
    for song in film.music:
        a, b = moment(song.begin, 0), min(moment(song.end, length), length)
        if a >= b:
            raise SystemExit(f'SOUND: the song {song.name} ends before it begins')
        x = map_music.piece(shelf.song(song.name), round(song.start * SR), b - a).astype(float)
        loud = loudness(x)
        if loud == -math.inf:
            raise SystemExit(f'SOUND: the song {song.name} is silent from its second {song.start:g} on: choose another start')
        x *= db(song.level - loud)
        put(bus['music'], a, np.stack([wm.fade(x[:, c], *song.fade) for c in (0, 1)], 1))
        log(f'  {a / SR:7.2f}  {"music: " + song.name:<52} {song.level:5.1f} LUFS  {(b - a) / SR:.1f} s')
    bus['music'] *= quieter(length, spans, DUCK['music'])
    bus['effects'] *= quieter(length, spans, DUCK['effects'])
    cut = lambda x: np.concatenate([x[a:b] for a, b in out])                                  # only the shots of --shots
    return cut(bus['effects'] + bus['voices'] + bus['music']).astype(float), cut(bus['effects']).astype(float), said


def subtitles(said):
    """SRT text: every Voice that has a text, for at least a second"""
    def stamp(seconds):
        ms = round(seconds * 1000)
        return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'
    lines = [e for e in said if e.get('text')]
    ends = [e['t'] + max(e['seconds'] + 0.3, 1.0) for e in lines]
    ends = [min(end, nxt['t']) for end, nxt in zip(ends, lines[1:])] + ends[-1:]              # never two at once
    return '\n'.join(f'{i}\n{stamp(e["t"])} --> {stamp(end)}\n{e["text"]}\n' for i, (e, end) in enumerate(zip(lines, ends), 1))


def hits(said, near=0.15):
    """The sounds that av_sync.py can compare with the picture. It looks for the largest change of the picture and the
    steepest rise of the sound within so many seconds of a moment: of two hits that lie closer together, such as a beam
    and the explosion it causes, it would take the picture of one and the sound of the other. So those stay out, unless
    the neighbour is 10 dB quieter. Voices and loops hit nothing."""
    can = [e for e in said if not e['voice'] and not e['loop']]
    return [e for e in can if not any(0.02 < abs(e['t'] - o['t']) < near and o['level'] > e['level'] - 10 for o in can)]


def write(film, out, folder, ut):
    """The job sound of ut_studio_film.py -> what to tell"""
    base = os.path.splitext(out)[0]
    whole, effects, said = mix(film, folder, ut)
    y, gain, deepest, when = master(whole)
    ends = np.clip(np.minimum(np.arange(len(y)) / (0.005 * SR), np.arange(len(y))[::-1] / (0.1 * SR)), 0, 1)[:, None]
    wm.write_wav(out, y * ends)
    wm.write_wav(f'{base}_effects.wav', limit(effects * db(gain), peaks(effects) * db(gain))[0])
    with open(f'{base}.json', 'w', encoding='utf-8') as f:
        json.dump(hits(said), f, indent=0)
    if any(e.get('text') for e in said):
        with open(f'{base}.srt', 'w', encoding='utf-8') as f:
            f.write(subtitles(said))
    told = (f'{out}: {len(y) / SR:.2f} s, {len(said)} sounds, {len(film.music)} songs; {loudness(y):.1f} LUFS after '
            f'{gain:+.1f} dB, true peak {20 * math.log10(peaks(y).max()):.1f} dB')
    if deepest < -6:
        told += f'\n  the limiter turns {when:.2f} s down by {-deepest:.0f} dB: lower the loudest sound there, or raise the rest'
    return told
