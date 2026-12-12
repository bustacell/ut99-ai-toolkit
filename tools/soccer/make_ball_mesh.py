"""Generate UT99 SoccerBall vertex mesh (_a.3d, _d.3d), classic 32-panel texture,
and a modulated ground shadow disc mesh + texture.

Usage:
  python tools/soccer/make_ball_mesh.py [ut/UTSoccer]
"""
import math
import os
import struct
import sys

import numpy as np
from PIL import Image


def write_mesh(base, verts, tris):
    os.makedirs(os.path.dirname(base), exist_ok=True)
    with open(base + "_d.3d", "wb") as f:
        f.write(struct.pack("<4H", len(tris), len(verts), 0, 0))
        f.write(b"\0" * 40)
        for (a, b, c, typ, uv, tex) in tris:
            f.write(struct.pack("<3H2B", a, b, c, typ, 0))
            for (u, v) in uv:
                f.write(struct.pack("<2B", max(0, min(255, int(round(u)))), max(0, min(255, int(round(v))))))
            f.write(struct.pack("<2B", tex, 0))
    with open(base + "_a.3d", "wb") as f:
        f.write(struct.pack("<2H", 1, len(verts) * 4))
        for (x, y, z) in verts:
            xi = int(round(x * 8)) & 0x7FF
            yi = int(round(y * 8)) & 0x7FF
            zi = int(round(z * 4)) & 0x3FF
            f.write(struct.pack("<I", xi | (yi << 11) | (zi << 22)))


def make_sphere_mesh(base, stacks=12, slices=20, radius=100.0):
    verts = []
    for i in range(stacks + 1):
        lat = -math.pi * 0.5 + math.pi * i / stacks
        cl, sl = math.cos(lat), math.sin(lat)
        for j in range(slices + 1):
            lon = 2.0 * math.pi * j / slices
            x = radius * cl * math.cos(lon)
            y = radius * cl * math.sin(lon)
            z = radius * sl
            verts.append((x, y, z))

    def idx(i, j):
        return i * (slices + 1) + j

    tris = []
    for i in range(stacks):
        v0 = 255.0 * (1.0 - i / stacks)
        v1 = 255.0 * (1.0 - (i + 1) / stacks)
        for j in range(slices):
            u0 = 255.0 * (j / slices)
            u1 = 255.0 * ((j + 1) / slices)
            a = idx(i, j)
            b = idx(i, j + 1)
            c = idx(i + 1, j + 1)
            d = idx(i + 1, j)
            if i > 0:
                tris.append((a, c, b, 1, ((u0, v0), (u1, v1), (u1, v0)), 1))
            if i < stacks - 1:
                tris.append((a, d, c, 1, ((u0, v0), (u0, v1), (u1, v1)), 1))
    write_mesh(base, verts, tris)
    return len(verts), len(tris)


def make_shadow_quad_mesh(base):
    """Flat horizontal XY quad (facing +Z) for STY_Modulated ground shadow disc."""
    verts = [(-100.0, -100.0, 0.0), (100.0, -100.0, 0.0), (100.0, 100.0, 0.0), (-100.0, 100.0, 0.0)]
    # Two-sided polygon type 2 (or 1 facing +Z)
    tris = [
        (0, 2, 1, 1, ((0, 0), (255, 255), (255, 0)), 1),
        (0, 3, 2, 1, ((0, 0), (0, 255), (255, 255)), 1),
        (0, 1, 2, 1, ((0, 0), (255, 0), (255, 255)), 1),
        (0, 2, 3, 1, ((0, 0), (255, 255), (0, 255)), 1),
    ]
    write_mesh(base, verts, tris)


def make_ball_texture(path, size=256):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    ico = []
    for s1 in (-1.0, 1.0):
        for s2 in (-1.0, 1.0):
            ico.append((0.0, s1, s2 * phi))
            ico.append((s1, s2 * phi, 0.0))
            ico.append((s2 * phi, 0.0, s1))
    ico = np.array(ico, dtype=np.float32)
    ico /= np.linalg.norm(ico, axis=1, keepdims=True)

    u = (np.arange(size) + 0.5) / size
    v = (np.arange(size) + 0.5) / size
    lon = u[None, :] * 2.0 * math.pi
    lat = (0.5 - v[:, None]) * math.pi

    px = np.cos(lat) * np.cos(lon)
    py = np.cos(lat) * np.sin(lon)
    pz = np.sin(lat) * np.ones_like(lon)
    pts = np.stack([px, py, pz], axis=-1)

    dots = np.tensordot(pts, ico, axes=([-1], [1]))
    part = np.sort(dots, axis=-1)
    d1 = part[..., -1]
    d2 = part[..., -2]

    img = np.full((size, size, 3), [242, 244, 246], dtype=np.float32)
    hex_seam = np.abs(d1 - d2) < 0.014
    img[hex_seam] = [165, 168, 174]
    pent = d1 > 0.916
    pent_border = (d1 > 0.903) & (~pent)
    img[pent_border] = [95, 98, 104]
    img[pent] = [26, 28, 34]
    pent_center = d1 > 0.968
    img[pent_center] = [44, 48, 56]

    pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), mode="RGB")
    q = pil.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q.save(path)


def make_shadow_texture(path, size=128):
    """STY_Modulated shadow disc: 128 = transparent, darker center = smooth grass shadow."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    y, x = (np.mgrid[0:size, 0:size] - (size - 1) * 0.5) / ((size - 1) * 0.5)
    r = np.hypot(x, y)
    # 128 outside r >= 0.92, smooth darkening down to 36 at center
    darkness = np.exp(-((r / 0.54) ** 2)) * (r < 0.92)
    val = np.clip(128.0 - darkness * 92.0, 32.0, 128.0)
    rgb = np.stack([val, val, val], axis=-1).astype(np.uint8)
    pil = Image.fromarray(rgb, mode="RGB")
    q = pil.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q.save(path)


def make_blood_texture(path, size=128):
    """STY_Modulated organic crimson blood splatter pool (128 = transparent on grass)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rng = np.random.default_rng(666)
    y, x = (np.mgrid[0:size, 0:size] - (size - 1) * 0.5) / ((size - 1) * 0.5)
    r = np.hypot(x, y)
    a = np.arctan2(y, x)
    # Organic multi-lobe splatter silhouette + droplets
    lobe = 0.54 + 0.14 * np.sin(a * 5 + 0.7) + 0.10 * np.cos(a * 8 - 1.2) + 0.06 * np.sin(a * 13)
    mask = np.clip((lobe - r) / 0.12, 0.0, 1.0)
    # Add satellite blood droplets around main pool
    for _ in range(18):
        ang = rng.uniform(0, 2 * math.pi)
        dist = rng.uniform(0.45, 0.86)
        dx, dy = dist * math.cos(ang), dist * math.sin(ang)
        dr = rng.uniform(0.03, 0.085)
        drop = np.clip((dr - np.hypot(x - dx, y - dy)) / 0.02, 0.0, 1.0)
        mask = np.maximum(mask, drop)
    mask *= (r < 0.94)
    # STY_Masked (FLAGS=2): palette index 0 = 100% transparent cutout;
    # indices 1..63 = vivid crimson-to-scarlet blood ramp so pools stay bright red on green grass!
    rng_tex = np.random.default_rng(1337)
    detail = rng_tex.uniform(-0.08, 0.12, size=(size, size))
    # Subtle brighter crimson core + darker coagulated rim
    shade = np.clip(0.28 + 0.62 * mask + detail - 0.25 * (r / np.maximum(lobe, 0.2)), 0.0, 1.0)
    idx = np.zeros((size, size), dtype=np.uint8)
    solid = mask >= 0.34
    idx[solid] = np.clip(1 + (shade[solid] * 62.0).astype(np.int32), 1, 63).astype(np.uint8)

    pal = [0, 0, 0]  # index 0: transparent masked key
    for i in range(1, 64):
        t = (i - 1) / 62.0
        # Dark coagulated crimson (92, 8, 12) -> vivid arterial crimson (192, 16, 20) -> glossy wet highlight (224, 34, 38)
        if t < 0.75:
            u = t / 0.75
            rc = int(92 + u * (192 - 92))
            gc = int(8 + u * (16 - 8))
            bc = int(12 + u * (20 - 12))
        else:
            u = (t - 0.75) / 0.25
            rc = int(192 + u * (224 - 192))
            gc = int(16 + u * (34 - 16))
            bc = int(20 + u * (38 - 20))
        pal.extend([rc, gc, bc])
    pal.extend([0, 0, 0] * (256 - 64))

    q = Image.fromarray(idx, mode="P")
    q.putpalette(pal)
    q.save(path)


if __name__ == "__main__":
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pkg_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(repo, "ut", "UTSoccer")
    nv, nt = make_sphere_mesh(os.path.join(pkg_dir, "Models", "soccerball"))
    make_ball_texture(os.path.join(pkg_dir, "Textures", "soccerball.bmp"))
    make_shadow_quad_mesh(os.path.join(pkg_dir, "Models", "ballshadow"))
    make_shadow_texture(os.path.join(pkg_dir, "Textures", "ballshadow.bmp"))
    make_blood_texture(os.path.join(pkg_dir, "Textures", "bloodpool.bmp"))
    print(f"Generated SoccerBall ({nv} verts, {nt} tris) + BallShadow + BloodPool in {pkg_dir}")
