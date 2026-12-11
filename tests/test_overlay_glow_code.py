"""Overlay compositing (mind_glow), 3D world overlays (mind_ar), code cards and the mobile thumbnail check.

No game and no Blender needed. The UT and Blender checks are run by hand (see docs), not here.
"""
import os
import shutil
import sys
import time
import unittest

import numpy as np
from PIL import Image, ImageDraw

from helpers import TOOLS, tempdir

MIND = os.path.join(TOOLS, "mind")
sys.path.insert(0, MIND)
sys.path.insert(0, TOOLS)
import code_card as C  # noqa: E402
import mind_ar as A  # noqa: E402
import mind_glow as G  # noqa: E402
import thumb_qa as T  # noqa: E402


class Glow(unittest.TestCase):
    def scene(self, h, w, seed=3):
        rng = np.random.default_rng(seed)
        base = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
        over = np.zeros((h, w, 4), dtype=np.uint8)
        yy, xx = np.mgrid[0:h, 0:w]
        disc = (xx - w * 0.4) ** 2 + (yy - h * 0.5) ** 2 < (min(h, w) * 0.25) ** 2
        over[disc] = (250, 180, 40, 230)
        over[h // 8: h // 8 + 6, w // 8: w - w // 8] = (90, 200, 255, 255)   # a hairline across the top
        return base, over

    def test_simd_matches_the_float_reference(self):
        base, over = self.scene(216, 384)
        vig = G.vignette(216, 384)
        for halo in (True, False):
            for v in (vig, None):
                fast = G.halo_composite(base, over, vig=v, halo=halo).astype(int)
                ref = G.composite_reference(base, over, vig=v, halo=halo).astype(int)
                self.assertLessEqual(np.abs(fast - ref).max(), 3, (halo, v is not None))

    def test_transparent_overlay_leaves_the_frame_alone_without_halo_or_vignette(self):
        base, _ = self.scene(64, 96)
        clear = np.zeros((64, 96, 4), dtype=np.uint8)
        self.assertTrue(np.array_equal(G.halo_composite(base, clear, halo=False), base))

    def test_speed_on_a_1080p_frame(self):
        base, over = self.scene(1080, 1920)
        vig = G.vignette(1080, 1920)
        t0 = time.perf_counter()
        for _ in range(3):
            G.halo_composite(base, over, vig=vig)
        fast = (time.perf_counter() - t0) / 3
        t0 = time.perf_counter()
        G.composite_reference(base, over, vig=vig)
        ref = time.perf_counter() - t0
        print(f"\n[glow] 1080p: SIMD {fast * 1000:.0f} ms, float reference {ref * 1000:.0f} ms")
        self.assertLess(fast, ref)


class WorldOverlays(unittest.TestCase):
    W, H = 640, 360

    def cam(self):
        # looking down +x from the origin, 90 degree field of view: 1 uu at 400 uu is 0.8 px
        return A.cam_for("loc=0,0,0|rot=0,0,0|fov=90", self.W, self.H)

    def bbox(self, img):
        a = np.asarray(img)[..., 3]
        ys, xs = np.nonzero(a)
        return (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None

    def test_hitbox_has_the_cylinder_size_at_that_distance(self):
        img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        A.draw_hitbox(ImageDraw.Draw(img), self.cam(), [400, 0, 0], labels=False)
        x0, y0, x1, y1 = self.bbox(img)
        # radius 17 uu at 400 uu is ~13.6 px, half-height 39 uu is ~31 px; the box spans about twice that
        self.assertTrue(20 <= x1 - x0 <= 36, (x0, x1))
        self.assertTrue(56 <= y1 - y0 <= 70, (y0, y1))
        self.assertTrue(abs((x0 + x1) / 2 - self.W / 2) < 4)

    def test_hitbox_behind_the_camera_draws_nothing(self):
        img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        A.draw_hitbox(ImageDraw.Draw(img), self.cam(), [-400, 0, 0], labels=False)
        self.assertIsNone(self.bbox(img))

    def test_headshot_slice_is_the_top_of_the_cylinder(self):
        self.assertAlmostEqual(A.HEAD_FRACTION * A.HITBOX_HALF_HEIGHT, 24.18, 2)

    def test_shock_sphere_grows_with_its_radius(self):
        small = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        big = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        A.draw_shock_sphere(ImageDraw.Draw(small), self.cam(), [400, 0, 0], 70, labels=False)
        A.draw_shock_sphere(ImageDraw.Draw(big), self.cam(), [400, 0, 0], 250, labels=False)
        bs, bb = self.bbox(small), self.bbox(big)
        self.assertIsNotNone(bs)
        self.assertGreater(bb[2] - bb[0], bs[2] - bs[0])

    def test_labels_render_with_a_font(self):
        img = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        A.draw_hitbox(ImageDraw.Draw(img), self.cam(), [400, 0, 0], labels=True)
        self.assertIsNotNone(self.bbox(img))


class CodeCards(unittest.TestCase):
    def test_tokens_keywords_numbers_and_comments(self):
        toks = C.tokenize("  var int Health; // the hit points")
        colours = dict(toks)
        self.assertEqual(colours["var"], C.CYAN)
        self.assertEqual(colours["Health"], C.WHITE)
        self.assertEqual(toks[-1], ("// the hit points", C.COMMENT))
        # the splitter breaks "42.5" at the dot, so the integer part is the number token here
        self.assertEqual(dict(C.tokenize("x = 42;"))["42"], C.AMBER)

    def test_card_size_follows_the_scale(self):
        lines = [f"function Demo{k}() {{ return {k}; }}" for k in range(1, 40)]
        small = C.render_card(lines, 5, 10, highlight=[7], title="Demo", caption="a caption", scale=1)
        self.assertEqual(small.shape, (1080, 1920, 3))
        self.assertGreater(small.mean(), 10)                   # not an empty plate
        big = C.render_card(lines, 5, 10, scale=2)
        self.assertEqual(big.shape, (2160, 3840, 3))

    def test_clip_is_written_from_piped_frames(self):
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            self.skipTest("FFmpeg not installed")
        import subprocess
        d = tempdir(self)
        out = os.path.join(d, "card.mp4")
        lines = ["class Demo extends Actor;", "var int X;", "defaultproperties", "{", "}"]
        C.render_clip(lines, 1, 1, out, fps=10, count=5, title="Demo", scale=1)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                    "default=nw=1:nk=1", out], capture_output=True, text=True).stdout)
        self.assertAlmostEqual(dur, 1.0, 1)


class MobileFeed(unittest.TestCase):
    def test_sheet_has_one_feed_tile_per_thumbnail(self):
        d = tempdir(self)
        paths = []
        for k, colour in enumerate([(200, 40, 40), (40, 40, 200)]):
            p = os.path.join(d, f"t{k}.png")
            Image.new("RGB", (1280, 720), colour).save(p)
            paths.append(p)
        sheet = T.sheet(paths, duration="12:34", labels=["A", "B"])
        self.assertEqual(sheet.size, (20 + 2 * 320 + 20 + 20, 20 + 180 + 28 + 20))
        # the first tile shows the first thumbnail's colour, scaled to feed size
        self.assertGreater(sheet.getpixel((100, 60))[0], 150)

    def test_the_duration_pill_covers_the_tiles_bottom_right_corner(self):
        d = tempdir(self)
        p = os.path.join(d, "white.png")
        Image.new("RGB", (1280, 720), (255, 255, 255)).save(p)
        a = np.asarray(T.sheet([p], duration="12:34").convert("RGB")).astype(int)
        tile = a[20:20 + 180, 20:20 + 320]
        dark = tile.sum(axis=2) < 60                  # the black pill on the white thumbnail
        ys, xs = np.nonzero(dark)
        self.assertTrue(len(xs))
        self.assertGreater(xs.min(), 320 - 80)        # right side
        self.assertGreater(ys.min(), 180 - 30)        # bottom
        self.assertLessEqual(ys.max(), 180 - 3)       # inside the tile, not below it
        self.assertLessEqual(xs.max(), 320 - 3)


if __name__ == "__main__":
    unittest.main()
