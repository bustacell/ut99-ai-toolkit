r"""Renders a whole UT Studio film in pieces: stop it, start it again, or let several processes share the work.

  python tools\blender\ut_studio_film.py FILM.py sheet SHEET.jpg --size 480x270                    look at every shot
  python tools\blender\ut_studio_film.py FILM.py sheet SHEET.jpg --at rocket:0,1.2 beam:0.5            these moments
  python tools\blender\ut_studio_film.py FILM.py still rocket 1.2 OUT.png --size 3840x2160
  python tools\blender\ut_studio_film.py FILM.py work FOLDER --size 3840x2160                      render what is missing
  python tools\blender\ut_studio_film.py FILM.py sound MIX.wav                      its sound: see ut_studio_sound.py
  python tools\blender\ut_studio_film.py FILM.py join FOLDER OUT.mp4 --audio MIX.wav
  options: --shots rocket beam (only these)   --samples 16   work: --again (render these --shots once more)
                                                                    --black (don't stop at a black picture)
                                                                    text after -- goes to the film (sys.argv)

FILM.py is a Python file with the list SHOTS (example: docs/examples/ut-studio/arena.py):
  FPS = 60
  SHOTS = [('rocket', 3.0, rocket), ('beam', 2.0, beam)]           name, seconds, function
A function gets an empty Stage, builds its set once and returns scene(t): it sets everything for the second t of the
shot and returns the Camera. Nothing may carry over from one picture to the next, or the joints between pieces blink.
Its titles and fades: ut_studio_title.py. Also read, if they are there: SAMPLES = 16, MUSIC = [Song(...)] and
UT = folder of the game (default: config.json).

work cuts every shot into pieces of 75 pictures and soon says how long all of them will take. A process locks the piece
it renders; the system frees the lock when the process ends for any reason, so nothing has to be cleaned up after a crash
or a restart: start the same command again. A piece gets its final name only when it is complete. Pieces are 10-bit
H.264, nearly lossless. Start two or three processes side by side when one doesn't fill the machine. The folder remembers
size, picture rate, samples and shot lengths: join takes them from there, work refuses others. It doesn't notice that a
shot looks different now: that is what --again is for. Give --again once: every start with it throws the finished pieces
away, so restart and help without.
"""
import argparse
import contextlib
import gc
import importlib.util
import json
import math
import os
import subprocess
import sys
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from assetpaths import CFG  # noqa: E402
from ut_studio import BT709, Stage, clip, save  # noqa: E402
from ut_studio_title import draw, ramp  # noqa: E402

PIECE = 75                                               # pictures


@contextlib.contextmanager
def locked(path, wait=False):
    """Holds a file that only one process at a time can hold -> True, or False when another one has it"""
    f = open(path, 'a+b')
    try:
        while True:
            f.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if not wait:
                    yield False
                    return
                time.sleep(0.1)
        try:
            yield True
        finally:
            if os.name == 'nt':
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        f.close()                                        # on Linux this frees the lock


class Film:
    def __init__(self, path, size, samples=None, only=None, dry=False):
        """dry: nothing will be drawn, only the times and places of the shots are wanted (sound)"""
        spec = importlib.util.spec_from_file_location('film', path)
        module = importlib.util.module_from_spec(spec)
        self.folder = os.path.dirname(os.path.abspath(path))
        sys.path.insert(0, self.folder)
        spec.loader.exec_module(module)
        self.size, self.fps = size, getattr(module, 'FPS', 60)
        self.samples = samples or getattr(module, 'SAMPLES', 16)
        self.music, self.ut, self.dry = getattr(module, 'MUSIC', []), getattr(module, 'UT', '') or CFG.get('utRoot'), dry
        self.shots = {name: (seconds, build) for name, seconds, build in module.SHOTS}
        if len(self.shots) != len(module.SHOTS):
            raise SystemExit('FILM: two shots have the same name')
        for name in only or []:
            if name not in self.shots:
                raise SystemExit(f'FILM: no shot {name}, there are: {", ".join(self.shots)}')
        self.only = [n for n in self.shots if not only or n in only]
        self.built, self.black = (None, None, None), False                                    # black: may be

    def pictures(self, name):
        return round(self.shots[name][0] * self.fps)

    def shot(self, name):
        """-> (stage, scene) of one shot; the last one stays ready"""
        if self.built[0] != name:
            self.built = None, None, None
            gc.collect()                                 # now, not some time: stage and actors know each other, and one
                                                         # shot holds hundreds of MB in 4K
            stage = Stage(*self.size, samples=self.samples, shadow=1024 if self.samples < 32 else 2048)
            stage.dry = self.dry
            self.built = name, stage, self.shots[name][1](stage)
        return self.built[1:]

    def picture(self, name, seconds, blur=True):
        stage, scene = self.shot(name)
        open_, length = stage.shutter / self.fps if blur else 0, self.shots[name][0]
        stage.dim = ramp(seconds, length, stage.fade)
        img = stage.picture(lambda s: scene(seconds + s * open_))
        return draw(img, stage.titles, seconds, length, self.folder)

    def pieces(self, only=None):
        """[(shot, first picture, end)]"""
        return [(n, a, min(a + PIECE, self.pictures(n))) for n in only or self.shots for a in range(0, self.pictures(n), PIECE)]


def piece_name(folder, piece):
    return os.path.join(folder, f'{piece[0]}_{piece[1]:05d}.mkv')


def same_film(film, folder):
    """The pieces in a folder belong to one size, rate and set of shots."""
    now = dict(size=list(film.size), fps=film.fps, samples=film.samples,
               shots={n: film.pictures(n) for n in film.shots})
    path = os.path.join(folder, 'film.json')
    with locked(os.path.join(folder, 'film.lock'), wait=True):
        if not os.path.exists(path):
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(now, f, indent=1)
            return
        with open(path, encoding='utf-8') as f:
            before = json.load(f)
        lengths, others = before.pop('shots'), now.pop('shots')
        if before != now:
            raise SystemExit(f'FILM: {folder} holds pieces of {before}, this is {now}: take another folder')
        changed = [n for n in lengths if n in others and lengths[n] != others[n]
                   and any(f.startswith(n + '_') and f.endswith('.mkv') for f in os.listdir(folder))]
        if changed:
            raise SystemExit(f'FILM: the length of {", ".join(changed)} changed: run work --again --shots {" ".join(changed)}')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(dict(now, shots=others), f, indent=1)


def planned(folder):
    """What the pieces in a folder are like. join renders nothing, so it takes size and exposures from here."""
    path = os.path.join(folder, 'film.json')
    if not os.path.exists(path):
        return {}
    with locked(os.path.join(folder, 'film.lock'), wait=True), open(path, encoding='utf-8') as f:
        return json.load(f)


def forget(film, folder):
    """--again: the pieces of these shots go"""
    known = {f'{n}_{a:05d}' for n in film.only for a in range(0, 10 ** 5, PIECE)}
    gone = [f for f in os.listdir(folder) if f.endswith('.mkv') and f[:-4] in known]
    for f in os.listdir(folder):                         # its piece would come back with the old look
        if f.endswith('.lock') and f[:-5] in known:
            with locked(os.path.join(folder, f)) as free:
                if not free:
                    raise SystemExit(f'FILM: another process is rendering {f[:-5]}. To help it, start work without --again; '
                                     'to begin anew, stop it first')
    for f in gone:
        os.remove(os.path.join(folder, f))
    print(f'{len(gone)} pieces of {", ".join(film.only)} removed')


def pictures(film, piece, left=0):
    """The pictures of a piece. left: how many the whole job has; says how long that takes once it is known. A piece
    alone can take minutes, and nothing else shows that something is going on"""
    name, first, end = piece
    for i in range(first, end):
        img = film.picture(name, i / film.fps)
        if not film.black and film.built[1].dim > 0.3 and img[::4, ::4].max() < 3:
            raise SystemExit(f'FILM: picture {i} of {name} ({i / film.fps:.2f} s) is black, though it is not faded out. '
                             'Usually the graphics driver has given up: start the same command again. If it is meant to '
                             'be black: --black')
        yield img
        if i == first:
            start = time.time()                          # the set is built now
        elif i == first + 10 and left:
            each = (time.time() - start) / 10
            print(f'{time.strftime("%H:%M:%S")} {name}: {each:.2f} s a picture, {left} to do: '
                  f'about {math.ceil(each * left / 60)} min for one process alone', flush=True)


def work(film, folder):
    """Renders pieces until none is free -> number of pieces that others are still working on"""
    os.makedirs(folder, exist_ok=True)
    same_film(film, folder)
    told = False
    while True:
        todo = [p for p in film.pieces(film.only) if not os.path.exists(piece_name(folder, p))]
        todo.sort(key=lambda p: p[0] != film.built[0])   # stay with the shot that is built
        for piece in todo:
            final = piece_name(folder, piece)
            with locked(final[:-4] + '.lock') as mine:
                if not mine or os.path.exists(final):
                    continue
                name, first, end = piece
                start, part = time.time(), final[:-4] + '.part.mkv'
                left = 0 if told else sum(b - a for _, a, b in todo)
                clip(part, pictures(film, piece, left), film.size, film.fps, piece=True)
                os.replace(part, final)
                told = True
                print(f'{time.strftime("%H:%M:%S")} {name} {first}-{end}: '
                      f'{(time.time() - start) / (end - first):.2f} s a picture', flush=True)
                break
        else:
            return len(todo)


def join(film, folder, out, audio=None):
    pieces = film.pieces(film.only)
    missing = [os.path.basename(piece_name(folder, p)) for p in pieces if not os.path.exists(piece_name(folder, p))]
    if missing:
        raise SystemExit(f'FILM: {len(missing)} of {len(pieces)} pieces are missing ({missing[0]} ...): run work first')
    same_film(film, folder)
    listing, part = os.path.join(folder, 'join.txt'), os.path.splitext(out)[0] + '.part.mp4'
    with open(listing, 'w', encoding='utf-8') as f:
        f.writelines(f"file '{os.path.basename(piece_name(folder, p))}'\n" for p in pieces)
    sound = ['-i', audio, '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '384k', '-ar', '48000'] if audio else []
    count = sum(film.pictures(n) for n in film.only)
    done = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', listing, *sound, '-c:v', 'libx264',
                           '-preset', 'slow', '-crf', '15', '-x264-params', 'aq-mode=3', '-pix_fmt', 'yuv420p', *BT709,
                           '-r', str(film.fps), '-t', f'{count / film.fps:.6f}', '-movflags', '+faststart', part])
    if done.returncode:
        raise SystemExit('FILM: FFmpeg failed')
    seen = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                           'stream=nb_read_packets', '-of', 'csv=p=0', part], capture_output=True, text=True)
    if seen.stdout.strip().strip(',') != str(count):
        raise SystemExit(f'FILM: {part} has {seen.stdout.strip()} pictures, not {count}')
    os.replace(part, out)
    return count


def sheet(film, out, moments=None):
    """One row a shot, with its name and the second on every picture"""
    wanted = []
    for m in moments or film.only:
        name, _, at = m.partition(':')
        if name not in film.shots:
            raise SystemExit(f'FILM: no shot {name}, there are: {", ".join(film.shots)}')
        length = film.shots[name][0]
        wanted.append((name, [float(v) for v in at.split(',')] if at else [length * p for p in (0.05, 0.35, 0.65, 0.95)]))
    rows = []
    for name, times in wanted:
        row = []
        for t in times:
            img = np.ascontiguousarray(film.picture(name, t))
            for x, y, colour in ((5, 18, 0), (7, 18, 0), (6, 17, 0), (6, 19, 0), (6, 18, (255, 230, 90))):
                cv2.putText(img, f'{name} {t:.2f}', (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1, cv2.LINE_AA)
            row.append(img)
        rows.append(row)
    wide = max(map(len, rows))
    save(out, np.vstack([np.hstack(r + [np.zeros_like(r[0])] * (wide - len(r))) for r in rows]))


def main():
    argv = sys.argv[1:]
    own, rest = (argv[:argv.index('--')], argv[argv.index('--') + 1:]) if '--' in argv else (argv, [])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('film')
    jobs = ap.add_subparsers(dest='job', required=True)
    for job, targets in (('sheet', ['out']), ('still', ['shot', 'second', 'out']), ('work', ['folder']),
                         ('sound', ['out']), ('join', ['folder', 'out'])):
        p = jobs.add_parser(job)
        for t in targets:
            p.add_argument(t, type=float if t == 'second' else str)
        if job != 'sound':
            p.add_argument('--size', default={'sheet': '480x270', 'join': None}.get(job, '1920x1080'))
            p.add_argument('--samples', type=int, help='exposures per picture (default: SAMPLES of the film, or 16)')
        if job != 'still':
            p.add_argument('--shots', nargs='+')
        if job == 'sheet':
            p.add_argument('--at', nargs='+', metavar='SHOT:SECOND,SECOND')
        if job == 'work':
            p.add_argument('--again', action='store_true', help='render the shots named with --shots once more')
            p.add_argument('--black', action='store_true', help='pictures may be black without a fade')
        if job == 'join':
            p.add_argument('--audio')
    a = ap.parse_args(own)
    sys.argv = [a.film, *rest]
    if a.job == 'sound':
        import ut_studio_sound
        film = Film(a.film, (64, 36), 1, a.shots, dry=True)
        print('OK ' + ut_studio_sound.write(film, a.out, film.folder, film.ut))
        return 0
    plan = planned(a.folder) if a.job == 'join' else {}
    size = tuple(int(v) for v in a.size.lower().split('x')) if a.size else tuple(plan.get('size', (1920, 1080)))
    film = Film(a.film, size, a.samples or plan.get('samples'), getattr(a, 'shots', None))
    if a.job == 'still':
        if a.shot not in film.shots:
            raise SystemExit(f'FILM: no shot {a.shot}, there are: {", ".join(film.shots)}')
        save(a.out, film.picture(a.shot, a.second))
        print(f'OK {a.out}')
    elif a.job == 'sheet':
        sheet(film, a.out, a.at)
        print(f'OK {a.out}')
    elif a.job == 'join':
        print(f'OK {a.out}: {join(film, a.folder, a.out, a.audio)} pictures')
    else:
        if a.again:
            if not a.shots:
                ap.error('--again needs --shots')
            if os.path.isdir(a.folder):
                forget(film, a.folder)
        film.black = a.black
        left = work(film, a.folder)
        print(f'{left} pieces are still with other processes' if left else 'OK all pieces are there')
    return 0


if __name__ == '__main__':
    sys.exit(main())
