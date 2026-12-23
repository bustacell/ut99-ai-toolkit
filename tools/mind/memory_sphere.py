"""Memory sphere: a blast in the deserted map opens the match inside it.

Two passes of the same camera, shot with Shoot-MindSequence.ps1 (frame-exact, on the demo clock):
  past   -Exec 'ddnogore 1'                  the demo as it was
  now    -Exec 'ddempty flags','ddnogore 1'  the same path, nobody there
The map's own geometry gives every pixel its real distance from the blast, so the front runs along floors and walls
instead of being a circle on the picture. Before the blast only the shock ball can come out of the past ("ball").

python tools/mind/memory_sphere.py cfg.json out_dir [--first 0] [--last 99999] [--step 1] [--width 3840]

cfg.json: map (.unr), past, now (folders of the two passes), c [x,y,z] (blast), R [[demo time, radius], ...],
          optional edge (thickness of the front, 55), glow (1.0), now_look {sat, gain, fog}, past_look {sat, gain},
          ball {t0, t1, p0, p1, r} (shock ball from p0 to p1 between two demo times).
Test a few pictures first: --step 40 --width 1280.
"""
import argparse
import json
import math
import os
import re
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("blender", "mapatlas"):
    sys.path.insert(0, os.path.join(HERE, "..", sub))
import ut_map  # noqa: E402
import ut_mesh  # noqa: E402

INVISIBLE, PORTAL = 0x1, 0x4000000


def load_polys(path):
    """World polygons of a map: [(points, normal)], without invisible and portal surfaces."""
    p = ut_mesh.Package(path)
    ut_map.load_full_imports(p)
    models = [e for e in p.exports if p.class_name(e) == "Model"]
    verts, points, nodes, surfs, wedges = ut_map.read_model(p, max(models, key=lambda e: e["size"]))
    out = []
    for first, surf, n in nodes:
        if n < 3 or surf >= len(surfs) or surfs[surf][1] & (INVISIBLE | PORTAL):
            continue
        out.append((np.array([points[wedges[first + k]] for k in range(n)], float), np.array(verts[surfs[surf][3]], float)))
    return out


def axes(rot):
    """Unreal rotation (pitch, yaw, roll in 65536ths) -> forward, right, up."""
    p, y, r = (a * 2 * math.pi / 65536 for a in rot)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    return (np.array([cp * cy, cp * sy, sp]),
            np.array([sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp]),
            np.array([-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp]))


class Depth:
    """Z-buffer of the map geometry: depth and world position of every pixel for a camera pose."""

    def __init__(self, polys, w=960, h=540):
        self.w, self.h, self.polys = w, h, polys
        self.center = np.array([p.mean(0) for p, _ in polys])
        self.normal = np.array([n for _, n in polys])

    def world(self, loc, rot, fov, near=4.0):
        loc = np.array(loc, float)
        fwd, right, up = axes(rot)
        f = self.w / 2 / math.tan(math.radians(fov) / 2)
        iz = np.full((self.h, self.w), 1e-6)
        side = ((self.center - loc) * self.normal).sum(1)
        for i, (pts, n) in enumerate(self.polys):
            q = pts - loc
            c = np.stack([q @ fwd, q @ right, q @ up], 1)
            if c[:, 0].max() < near:
                continue
            if c[:, 0].min() < near:
                clipped = []
                for a, b in zip(c, np.roll(c, -1, 0)):
                    if a[0] >= near:
                        clipped.append(a)
                    if (a[0] >= near) != (b[0] >= near):
                        clipped.append(a + (b - a) * (near - a[0]) / (b[0] - a[0]))
                if len(clipped) < 3:
                    continue
                c = np.array(clipped)
            x, y = c[:, 1] / c[:, 0] * f + self.w / 2, -c[:, 2] / c[:, 0] * f + self.h / 2
            x, y = np.clip(x, -3e4, 3e4), np.clip(y, -3e4, 3e4)
            x0, x1 = int(max(0, math.floor(x.min()))), int(min(self.w, math.ceil(x.max()) + 1))
            y0, y1 = int(max(0, math.floor(y.min()))), int(min(self.h, math.ceil(y.max()) + 1))
            if x1 <= x0 or y1 <= y0:
                continue
            mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
            cv2.fillPoly(mask, [np.round(np.stack([x - x0 - .5, y - y0 - .5], 1) * 16).astype(np.int32)], 1, shift=4)
            d = side[i]
            if abs(d) < 1e-3:
                continue
            u = (np.arange(x0, x1) + .5 - self.w / 2) / f
            v = (np.arange(y0, y1) + .5 - self.h / 2) / f
            inv = (n @ fwd + (n @ right) * u[None, :] - (n @ up) * v[:, None]) / d      # plane: n.(ray * z) = d
            view = iz[y0:y1, x0:x1]
            hit = (mask > 0) & (inv > view)
            view[hit] = inv[hit]
        z = 1 / iz
        u, v = np.meshgrid((np.arange(self.w) + .5 - self.w / 2) / f, (np.arange(self.h) + .5 - self.h / 2) / f)
        ray = fwd + right * u[..., None] - up * v[..., None]
        return z, loc + ray * z[..., None]


def read_poses(folder):
    out = []
    with open(os.path.join(folder, "frames.txt"), encoding="utf-8", errors="replace") as fh:
        for line in fh:
            d = dict(k.split("=", 1) for k in line.strip().split("|") if "=" in k)
            out.append(dict(loc=[float(x) for x in d["loc"].split(",")], rot=[float(x) for x in d["rot"].split(",")],
                            fov=float(d["fov"]), t=float(d["want"]), pawns=d.get("pawns", "")))
    return out


def luma(im):
    return im @ np.array([.0722, .7152, .2126], np.float32)


def look_now(im, z, o):
    """Drained and dim, with a haze that grows with the distance."""
    g = luma(im)[..., None]
    a = (g + (im - g) * o.get("sat", .22)) * np.array([1.10, .98, .86], np.float32) * o.get("gain", .62)
    f = (1 - np.exp(-np.maximum(z - 600, 0) / o.get("fog", 5200)))[..., None]
    return a * (1 - f) + np.array([58, 44, 34], np.float32) * f


def look_past(im, o):
    g = luma(im)[..., None]
    return np.clip((g + (im - g) * o.get("sat", 1.16)) * np.array([.95, 1., 1.06], np.float32) * o.get("gain", 1.08), 0, 255)


def compose(cfg, depth, now, past, pose, radius, width, ball=None):
    w, h = width, width * 9 // 16
    s = w / 3840
    fwd, right, up = axes(pose["rot"])
    f = w / 2 / math.tan(math.radians(pose["fov"]) / 2)
    z, pos = depth.world(pose["loc"], pose["rot"], pose["fov"])
    d = np.where(z > 9e5, 1e5, np.linalg.norm(pos - np.array(cfg["c"], float), axis=2)).astype(np.float32)
    grow = cv2.INTER_LANCZOS4 if w > 1920 else cv2.INTER_AREA
    now, past = (cv2.resize(a, (w, h), interpolation=grow).astype(np.float32) for a in (now, past))
    z, d = (cv2.resize(a, (w, h)) for a in (np.minimum(z, 9000).astype(np.float32), d))
    for m in re.findall(r"-?\d+:(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)", pose["pawns"]):
        # a player has their own distance, not that of the wall behind them
        q = np.array([float(x) for x in m])
        v = q - np.array(pose["loc"])
        zp = v @ fwd
        if zp < 60:
            continue
        cx, cy, r = w / 2 + v @ right / zp * f, h / 2 - v @ up / zp * f, 62 / zp * f
        x0, x1, y0, y1 = int(max(cx - r, 0)), int(min(cx + r, w)), int(max(cy - r, 0)), int(min(cy + r, h))
        if x1 > x0 and y1 > y0:
            own = np.abs(past[y0:y1, x0:x1] - now[y0:y1, x0:x1]).max(2) > 14
            part = d[y0:y1, x0:x1]
            part[own] = np.minimum(part[own], float(np.linalg.norm(q - np.array(cfg["c"]))))
    a, b = look_now(now, z, cfg.get("now_look", {})), look_past(past, cfg.get("past_look", {}))
    e, wd = radius - d, cfg.get("edge", 55) * (1 + radius / 2500)
    t = np.clip(e / (wd * .5) + .5, 0, 1)
    m = (t * t * (3 - 2 * t))[..., None]
    if ball:
        v = np.array(ball["at"]) - np.array(pose["loc"])
        zb = v @ fwd
        if zb > 40:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            q = np.hypot(xx - (w / 2 + v @ right / zb * f), yy - (h / 2 - v @ up / zb * f)) * zb / f
            m = np.maximum(m, (np.exp(-(q / ball["r"]) ** 4) * ball["on"])[..., None])
    ring, glow = np.exp(-(e / wd) ** 2), cfg.get("glow", 1.0)
    if ring.max() > .01:                             # the front bends what lies behind it
        gy, gx = np.gradient(cv2.GaussianBlur(np.minimum(d, radius + 4 * wd), (0, 0), 4 * s + 1))
        k = ring * 26 * s * glow / (np.sqrt(gx * gx + gy * gy) + 1e-4)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        mx, my = (xx - gx * k).astype(np.float32), (yy - gy * k).astype(np.float32)
        a, b = (cv2.remap(i, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT) for i in (a, b))
    out = a * (1 - m) + b * m
    tex = (luma(b) / 255)[..., None] * .7 + .3
    trail = np.where(e > 0, np.exp(-np.maximum(e, 0) / (wd * 6)), 0)
    ahead = np.where(e < 0, np.exp(np.minimum(e, 0) / (wd * 9)), 0)
    for part, color, gain in ((ring, (255, 150, 120), 1.05), (np.exp(-(e / (wd * .22)) ** 2), (255, 235, 225), .85),
                              (trail, (230, 110, 90), .32)):
        out += part[..., None] * np.array(color, np.float32) * gain * glow * tex
    out += a * ahead[..., None] * np.array([1.5, .8, .6], np.float32) * glow
    return np.clip(out, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cfg")
    ap.add_argument("out")
    ap.add_argument("--first", type=int, default=0)
    ap.add_argument("--last", type=int, default=99999)
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--width", type=int, default=3840)
    o = ap.parse_args()
    cv2.setNumThreads(2)
    with open(o.cfg, encoding="utf-8") as fh:
        cfg = json.load(fh)
    os.makedirs(o.out, exist_ok=True)
    depth, poses = Depth(load_polys(cfg["map"])), read_poses(cfg["past"])
    n = min(o.last, len(poses), len(read_poses(cfg["now"])))
    for i in range(o.first, n, o.step):
        t, b, ball = poses[i]["t"], cfg.get("ball"), None
        if b and b["t0"] <= t < b["t1"] + .06:
            u = (t - b["t0"]) / (b["t1"] - b["t0"])
            ball = dict(at=[p + (q - p) * u for p, q in zip(b["p0"], b["p1"])], r=b.get("r", 95), on=min(1, (t - b["t0"]) / .04))
        now, past = (cv2.imread(os.path.join(cfg[k], "frames", f"{i:05d}.jpg")) for k in ("now", "past"))
        if now is None or past is None:
            raise SystemExit(f"picture {i} is missing in one of the passes")
        im = compose(cfg, depth, now, past, poses[i], float(np.interp(t, *zip(*cfg["R"]))), o.width, ball)
        cv2.imwrite(os.path.join(o.out, f"{i:05d}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 93])
        if i % 50 == 0:
            print(f"{i}/{n} t={t:.3f}", flush=True)


if __name__ == "__main__":
    main()
