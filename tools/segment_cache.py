r"""Render a film in segments and redo only the segments whose sources or settings changed.

A long film is easier to finish in pieces: each segment (a range of frames, one shot, one plate) renders on its own and
a crash costs one segment, not the night. Checking "is the file there, with the right size and frame count" is not
enough to skip a segment: after a fix to a source plate, a script or a setting, the old segment still looks complete
and slips into the master. Here every segment carries a signature of everything that made it (the bytes of each input
file, the settings, the command), stored next to the output. A segment renders again when that signature changed,
when its output is missing or fails its check, and never otherwise.

  python tools\segment_cache.py jobs.json [--dry-run] [--wait] [--only NAME ...]

jobs.json:
  {"segments": [{"name": "0134-0605",
                 "out": "edit-0134.mp4",                      relative to jobs.json
                 "command": ["python", "picture.py", "segment", "134", "605", "--out", "{out}"],
                 "inputs": ["picture.py", "plates/weave.png"],  files or folders that feed it (folders: every file)
                 "settings": {"crf": 14},                     anything else that changes the result
                 "frames": 471, "size": [3840, 2160]}]}       optional check of a video output (ffprobe)
`{out}` in the command is replaced by a temporary path (<out stem>.partial<ext>): the output is only put in place
after the command succeeded and the check passed, so a half-written file never counts as done. The command runs in the
folder of jobs.json. --wait: an input that doesn't exist yet (another job is still rendering it) is waited for instead
of failing, and taken once it hasn't changed for --settle seconds. --dry-run says what would render and why.

As a library: `Segment(...)`, `status(seg)` -> (done, reason), `run(segments, wait=False)`.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

HASH_INDEX = '.segment-hashes.json'


class Segment:
    def __init__(self, name, out, command=None, inputs=(), settings=None, frames=None, size=None, check=None,
                 build=None, cwd=None):
        self.name, self.out = name, os.path.abspath(out)
        self.command, self.build, self.check = command, build, check
        self.inputs = [os.path.abspath(p) for p in inputs]
        self.settings = settings or {}
        self.frames, self.size = frames, size
        self.cwd = cwd or os.path.dirname(self.out)

    @property
    def sidecar(self):
        return self.out + '.segment.json'

    @property
    def partial(self):
        stem, ext = os.path.splitext(self.out)
        return stem + '.partial' + ext


def _files(path):
    if os.path.isdir(path):
        for root, dirs, names in os.walk(path):
            dirs.sort()
            for n in sorted(names):
                yield os.path.join(root, n)
    else:
        yield path


class Hasher:
    """Content hashes of input files, remembered by (size, mtime) so big plates are read once."""

    def __init__(self, index_dir):
        self.path = os.path.join(index_dir, HASH_INDEX)
        try:
            with open(self.path, encoding='utf-8') as f:
                self.known = json.load(f)
        except (OSError, ValueError):
            self.known = {}
        self.dirty = False

    def file(self, path):
        st = os.stat(path)
        key = os.path.normcase(os.path.abspath(path))
        stamp = [st.st_size, st.st_mtime_ns]
        # a file written in the last 2 s can be rewritten with the same size and time stamp: read it every time
        racy = time.time_ns() - st.st_mtime_ns < 2_000_000_000
        hit = self.known.get(key)
        if hit and hit[0] == stamp and not racy:
            return hit[1]
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for block in iter(lambda: f.read(1 << 20), b''):
                h.update(block)
        if not racy:
            self.known[key] = [stamp, h.hexdigest()]
            self.dirty = True
        return h.hexdigest()

    def save(self):
        if self.dirty:
            tmp = self.path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(self.known, f)
            os.replace(tmp, self.path)
            self.dirty = False


def signature(seg, hasher):
    """sha256 over the command, the settings and the bytes of every input file (missing input -> None)."""
    h = hashlib.sha256()
    h.update(json.dumps(dict(command=seg.command, settings=seg.settings, frames=seg.frames, size=seg.size),
                        sort_keys=True, default=str).encode())
    for p in seg.inputs:
        if not os.path.exists(p):
            return None
        for f in _files(p):
            h.update(os.path.relpath(f, os.path.dirname(p)).replace('\\', '/').encode())
            h.update(hasher.file(f).encode())
    return h.hexdigest()


def probe_video(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries',
                        'stream=nb_read_packets,width,height', '-of', 'json', path], capture_output=True, text=True)
    if r.returncode:
        return None
    s = json.loads(r.stdout).get('streams') or [{}]
    return int(s[0].get('nb_read_packets', 0)), (s[0].get('width'), s[0].get('height'))


def output_ok(seg, path):
    """(ok, reason) of a finished output file."""
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        return False, 'no output'
    if seg.frames is not None or seg.size is not None:
        got = probe_video(path)
        if got is None:
            return False, 'output does not probe'
        if seg.frames is not None and got[0] != seg.frames:
            return False, f'output has {got[0]} frames, needs {seg.frames}'
        if seg.size is not None and tuple(got[1]) != tuple(seg.size):
            return False, f'output is {got[1][0]}x{got[1][1]}, needs {seg.size[0]}x{seg.size[1]}'
    if seg.check:
        why = seg.check(path)
        if why:
            return False, why
    return True, ''


def status(seg, hasher):
    """(done, reason): done when the output exists, passes its check and was made from exactly these inputs."""
    sig = signature(seg, hasher)
    if sig is None:
        missing = [p for p in seg.inputs if not os.path.exists(p)]
        return False, 'waiting for ' + ', '.join(os.path.basename(p) for p in missing)
    ok, why = output_ok(seg, seg.out)
    if not ok:
        return False, why
    try:
        with open(seg.sidecar, encoding='utf-8') as f:
            old = json.load(f).get('signature')
    except (OSError, ValueError):
        return False, 'no record of what made the output'
    if old != sig:
        return False, 'inputs or settings changed'
    return True, 'up to date'


def settled(seg, seconds):
    """Every input exists and has not changed for `seconds` (0: existing is enough; a file just written can carry a
    time stamp a moment ahead of time.time() on Windows)."""
    if not all(os.path.exists(p) for p in seg.inputs):
        return False
    if seconds <= 0:
        return True
    now = time.time()
    return all(now - os.path.getmtime(f) >= seconds for p in seg.inputs for f in _files(p))


def render(seg, hasher):
    sig = signature(seg, hasher)
    if os.path.exists(seg.partial):
        os.remove(seg.partial)
    if seg.build:
        seg.build(seg.partial)
    else:
        cmd = [str(c).replace('{out}', seg.partial) for c in seg.command]
        subprocess.run(cmd, cwd=seg.cwd, check=True)
    ok, why = output_ok(seg, seg.partial)
    if not ok:
        raise RuntimeError(f'segment {seg.name}: {why} (left as {os.path.basename(seg.partial)})')
    if signature(seg, hasher) != sig:
        raise RuntimeError(f'segment {seg.name}: an input changed while it rendered; run again')
    os.replace(seg.partial, seg.out)
    with open(seg.sidecar, 'w', encoding='utf-8') as f:
        json.dump(dict(name=seg.name, signature=sig, settings=seg.settings,
                       inputs=[os.path.basename(p) for p in seg.inputs],
                       made=time.strftime('%Y-%m-%d %H:%M:%S')), f, indent=1)


def run(segments, wait=False, settle=3.0, poll=6.0, dry_run=False, log=print):
    """Bring every segment up to date. Returns the names rendered (or, with dry_run, that would render)."""
    if not segments:
        return []
    hasher = Hasher(os.path.dirname(segments[0].out))
    todo, rendered = [], []
    for s in segments:
        done, why = status(s, hasher)
        log(f'{s.name:24s} {"ok    " if done else "RENDER"} {why}')
        if not done:
            todo.append(s)
    hasher.save()
    if dry_run:
        return [s.name for s in todo]
    while todo:
        ready = [s for s in todo if settled(s, settle)]
        if not ready:
            missing = sorted({os.path.basename(p) for s in todo for p in s.inputs if not os.path.exists(p)})
            if not wait:
                raise RuntimeError('inputs missing (use --wait if another job makes them): ' + ', '.join(missing))
            time.sleep(poll)
            continue
        s = ready[0]
        log(f'rendering {s.name} {time.strftime("%H:%M:%S")}')
        render(s, hasher)
        hasher.save()
        rendered.append(s.name)
        todo.remove(s)
    return rendered


def load_jobs(path):
    with open(path, encoding='utf-8') as f:
        spec = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    at = lambda p: p if os.path.isabs(p) else os.path.join(base, p)  # noqa: E731
    return [Segment(j['name'], at(j['out']), command=j['command'], inputs=[at(p) for p in j.get('inputs', [])],
                    settings=j.get('settings'), frames=j.get('frames'), size=j.get('size'), cwd=base)
            for j in spec['segments']]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('jobs')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--wait', action='store_true')
    ap.add_argument('--settle', type=float, default=3.0)
    ap.add_argument('--only', nargs='*')
    a = ap.parse_args()
    segs = load_jobs(a.jobs)
    if a.only:
        segs = [s for s in segs if s.name in a.only]
    try:
        done = run(segs, wait=a.wait, settle=a.settle, dry_run=a.dry_run)
    except (RuntimeError, subprocess.CalledProcessError) as e:
        print('FAILED:', e)
        return 1
    print(('would render: ' if a.dry_run else 'rendered: ') + (', '.join(done) or 'nothing'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
