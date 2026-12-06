r"""Render frames from a .blend unattended: restart Blender when it stalls, and re-render black frames.

Long EEVEE renders fail in two quiet ways. Blender stops making progress without exiting (a driver hang, a lost GPU
context after the screen locks), and single frames come out black or nearly black (VRAM running out, mostly at 4K or
with two Blender processes on one GPU; the compositor's Glare can drop out the same way). A finished render then has
a hole or a black flash that only shows when someone watches it. This runner:

- keeps Windows awake while it runs (no display-off, no sleep; the request ends with the process),
- watches the number of finished frames and kills + restarts Blender when none came for --stall seconds,
- checks every frame (tiny decoded size, or mean brightness below --min-luma on a 0..255 scale) and renders the bad
  ones again, up to --attempts rounds. Frames that are meant to be dark (fades, black cards) go in --dark-ok.

  python tools\blender\render_guard.py scene.blend --frames 1-900 --out D:\film\frames
  python tools\blender\render_guard.py scene.blend --frames 1-900 --out frames --workers 2 --res 1920x1080
  python tools\blender\render_guard.py --check frames --dark-ok 1-24       only list bad frames in a folder

Frames are written as <out>\f_0001.png. Existing good frames are kept, so a rerun continues where it stopped.
--workers > 1 splits the frames across several Blender processes: faster at 1080p, but keep 1 at 4K (see
docs/BLENDER.md). As a library: render_frames(...), bad_frames(...), mean_luma(path).
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time

MIN_BYTES = 64   # an empty or cut-off file; real frames are far bigger

WORKER = r'''
import os, sys, bpy
a = sys.argv[sys.argv.index("--") + 1:]
out, frames = a[0], [int(x) for x in a[1].split(",")]
w, h, samples = int(a[2]), int(a[3]), int(a[4])
sc = bpy.context.scene
if w and h:
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
if samples:
    sc.eevee.taa_render_samples = samples
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
for f in frames:
    p = os.path.join(out, "f_%04d.png" % f)
    if os.path.isfile(p):
        continue
    sc.frame_set(f)
    sc.render.filepath = p + ".part.png"
    bpy.ops.render.render(write_still=True)
    os.replace(p + ".part.png", p)
'''


def parse_frames(spec):
    """'1-900', '1-100,200-250', '5' -> sorted list of frame numbers."""
    out = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    return sorted(out)


def frame_path(out_dir, f):
    return os.path.join(out_dir, "f_%04d.png" % f)


def mean_luma(path):
    """Mean brightness 0..255 of an image (from a 32x18 thumbnail), or -1 if it cannot be read."""
    from PIL import Image, ImageStat
    try:
        with Image.open(path) as im:
            return ImageStat.Stat(im.convert("L").resize((32, 18))).mean[0]
    except Exception:
        return -1.0


def bad_frames(out_dir, frames, min_luma=3.0, dark_ok=()):
    """{frame: reason} for frames that are missing, too small, unreadable or black (except those in dark_ok)."""
    dark_ok = set(dark_ok)
    bad = {}
    for f in frames:
        p = frame_path(out_dir, f)
        if not os.path.isfile(p):
            bad[f] = "missing"
        elif os.path.getsize(p) < MIN_BYTES:
            bad[f] = "too small"
        elif f not in dark_ok:
            lum = mean_luma(p)
            if lum < 0:
                bad[f] = "unreadable"
            elif lum < min_luma:
                bad[f] = f"black (luma {lum:.1f})"
    return bad


def keep_awake(on):
    """Ask Windows to keep the system and display on while we run (temporary; no power settings change)."""
    if os.name != "nt":
        return
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED if on else 0)
    ctypes.windll.kernel32.SetThreadExecutionState(flags)


def _count_done(out_dir, frames):
    return sum(1 for f in frames if os.path.isfile(frame_path(out_dir, f)))


def render_frames(blend, frames, out_dir, blender="blender", workers=1, res=(0, 0), samples=0, stall=240.0,
                  attempts=5, min_luma=3.0, dark_ok=(), poll=5.0, command=None, log=print):
    """Render `frames` of `blend` into out_dir until every frame passes bad_frames(). Returns the frames list; raises
    RuntimeError with the frames still bad after `attempts` rounds. `command` (a list) replaces [blender, "-b"] (tests)."""
    os.makedirs(out_dir, exist_ok=True)
    out_dir = os.path.abspath(out_dir)
    fd, worker = tempfile.mkstemp(suffix="_render_guard_worker.py")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(WORKER)
    keep_awake(True)
    try:
        for attempt in range(1, attempts + 1):
            bad = bad_frames(out_dir, frames, min_luma, dark_ok)
            if not bad:
                return frames
            for f, why in bad.items():
                if why != "missing":
                    log(f"  frame {f}: {why}, rendering it again")
                    os.remove(frame_path(out_dir, f))
            todo = sorted(bad)
            n = max(1, min(workers, len(todo)))
            parts = [todo[i::n] for i in range(n)]
            base = command or [blender, "-b"]
            procs = [subprocess.Popen(base + [blend, "-P", worker, "--", out_dir, ",".join(map(str, part)),
                                              str(res[0]), str(res[1]), str(samples)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for part in parts]
            log(f"round {attempt}/{attempts}: {len(todo)} frame(s) in {n} Blender process(es)")
            done, last = _count_done(out_dir, frames), time.time()
            while any(p.poll() is None for p in procs):
                time.sleep(poll)
                now_done = _count_done(out_dir, frames)
                if now_done > done:
                    done, last = now_done, time.time()
                elif time.time() - last > stall:
                    log(f"  no new frame for {stall:.0f} s ({done}/{len(frames)} done): restarting Blender")
                    for p in procs:
                        p.kill()
                    break
            for p in procs:
                p.wait()
        bad = bad_frames(out_dir, frames, min_luma, dark_ok)
        if bad:
            raise RuntimeError(f"{len(bad)} frame(s) still bad after {attempts} rounds: "
                               + ", ".join(f"{f} ({w})" for f, w in sorted(bad.items())[:12]))
        return frames
    finally:
        keep_awake(False)
        os.remove(worker)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("blend", nargs="?")
    ap.add_argument("--frames", help="e.g. 1-900 or 1-100,200-250")
    ap.add_argument("--out", help="frames folder")
    ap.add_argument("--check", metavar="DIR", help="only report bad frames in DIR (all f_NNNN.png, or --frames)")
    ap.add_argument("--blender", default=None, help="Blender executable (default: config.json 'blender', else PATH)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--res", help="WxH override, e.g. 3840x2160")
    ap.add_argument("--samples", type=int, default=0, help="EEVEE samples override")
    ap.add_argument("--stall", type=float, default=240.0, help="seconds without a new frame before a restart")
    ap.add_argument("--attempts", type=int, default=5)
    ap.add_argument("--min-luma", type=float, default=3.0)
    ap.add_argument("--dark-ok", default="", help="frames allowed to be dark, e.g. 1-24,880-900")
    a = ap.parse_args(argv)
    dark = parse_frames(a.dark_ok)
    if a.check:
        frames = parse_frames(a.frames) if a.frames else sorted(
            int(n[2:6]) for n in os.listdir(a.check) if n.startswith("f_") and n.endswith(".png") and n[2:6].isdigit())
        bad = bad_frames(a.check, frames, a.min_luma, dark)
        for f, why in sorted(bad.items()):
            print(f"f_{f:04d}.png  {why}")
        print(f"{len(bad)} bad of {len(frames)}")
        return 1 if bad else 0
    if not (a.blend and a.frames and a.out):
        ap.error("blend, --frames and --out are needed (or --check DIR)")
    blender = a.blender
    if not blender:
        try:
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            import ddconfig
            blender = ddconfig.CFG.get("blender") and ddconfig._abs(ddconfig.CFG["blender"])
        except SystemExit:
            blender = None
    w, h = (int(x) for x in a.res.lower().split("x")) if a.res else (0, 0)
    render_frames(a.blend, parse_frames(a.frames), a.out, blender or "blender", a.workers, (w, h), a.samples,
                  a.stall, a.attempts, a.min_luma, dark)
    print("all frames good")
    return 0


if __name__ == "__main__":
    sys.exit(main())
