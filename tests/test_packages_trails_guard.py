"""Package installer (GUID check, cache.ini), trail ribbons (arc length, jumps) and the render guard (black frames,
stall restart). Offline: fake packages, fake Blender."""
import os
import struct
import sys
import textwrap
import unittest

from helpers import TOOLS, tempdir, write_json

sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(TOOLS, "blender"))
import install_packages as IP  # noqa: E402
import render_guard as RG  # noqa: E402
import trail_ribbons as TR  # noqa: E402

GUID = "0F3B4CEC45137BC284FBB4A5C48288CA"


def fake_package(path, guid=GUID, size=200):
    g = [int(guid[i:i + 8], 16) for i in range(0, 32, 8)]
    head = struct.pack("<IHHI6I4I", IP.PKG_TAG, 69, 0, 1, 0, 0, 0, 0, 0, 0, *g)
    with open(path, "wb") as f:
        f.write(head + b"\0" * (size - len(head)))
    return path


class Packages(unittest.TestCase):
    def setUp(self):
        self.d = tempdir(self)

    def test_guid_read_as_ut_logs_it(self):
        p = fake_package(os.path.join(self.d, "X.u"))
        self.assertEqual(IP.package_guid(p), GUID)
        self.assertEqual(IP.check_package(p, GUID.lower(), 200), "")
        self.assertIn("other version", IP.check_package(p, "0" * 32))
        self.assertIn("size", IP.check_package(p, GUID, 201))

    def test_not_a_package(self):
        p = os.path.join(self.d, "junk.u")
        open(p, "wb").write(b"<html>404</html>" * 10)
        self.assertEqual(IP.check_package(p, GUID), "not a UT package")

    def test_cache_ini_adds_into_cache_section_once(self):
        ini = os.path.join(self.d, "cache.ini")
        open(ini, "w").write("[Cache]\nAAAA=Old.u\n\n[Other]\nk=v\n")
        self.assertTrue(IP.add_to_cache_ini(ini, GUID.lower(), "New.u"))
        self.assertFalse(IP.add_to_cache_ini(ini, GUID, "New.u"))
        lines = open(ini).read().splitlines()
        self.assertEqual(lines[:3], ["[Cache]", "AAAA=Old.u", f"{GUID}=New.u"])
        self.assertIn("k=v", lines)
        self.assertEqual(IP.read_cache_ini(ini), {"AAAA", GUID})

    def test_cache_ini_created_when_missing(self):
        ini = os.path.join(self.d, "cache.ini")
        IP.add_to_cache_ini(ini, GUID, "New.u")
        self.assertEqual(open(ini).read().splitlines(), ["[Cache]", f"{GUID}=New.u"])

    def test_missing_list_merges_demos_and_names_files(self):
        m = write_json(os.path.join(self.d, "m.json"), {
            "demo1": [{"pkg": "ModA", "guid": GUID, "size": 5, "fname": "ModA.u"}],
            "demo2": [{"pkg": "ModA", "guid": GUID, "size": 5, "fname": "ModA.u"},
                      {"pkg": "MapB", "guid": "1" * 32, "size": 9, "fname": "1" * 32 + ".uxx"}]})
        got = IP.load_missing(m)
        self.assertEqual(got[GUID]["demos"], ["demo1", "demo2"])
        self.assertEqual(IP.file_names(got["1" * 32])[:2], ["MapB.u", "MapB.utx"])
        self.assertEqual(IP.file_names(got[GUID]), ["ModA.u"])
        self.assertEqual(IP.find_local(self.d, "ModA.u"), None)
        fake_package(os.path.join(self.d, "ModA.u"))
        self.assertTrue(IP.find_local(self.d, "ModA.u").endswith("ModA.u"))


class Trails(unittest.TestCase):
    def test_split_at_teleport(self):
        s = [(0, (0, 0, 0)), (1, (1, 0, 0)), (2, (2, 0, 0)), (3, (50, 0, 0)), (4, (51, 0, 0)), (5, (90, 0, 0))]
        segs = TR.split_at_jumps(s, max_step=6.5)
        self.assertEqual([[p[0] for p in seg] for seg in segs], [[0, 1, 2], [3, 4]])   # lone sample 5 dropped

    def test_fraction_follows_distance_not_point_count(self):
        # slow start (short steps), then fast (long step): halfway in time is NOT halfway along the curve
        t = [0.0, 1.0, 2.0, 3.0]
        pts = [(0, 0, 0), (1, 0, 0), (2, 0, 0), (10, 0, 0)]
        cum = TR.cumulative_lengths(pts)
        self.assertEqual(cum, [0, 1, 2, 10])
        self.assertAlmostEqual(TR.arc_frac_at(t, cum, 2.0), 0.2)
        self.assertAlmostEqual(TR.arc_frac_at(t, cum, 2.5), 0.6)
        self.assertEqual(TR.arc_frac_at(t, cum, -1), 0.0)
        self.assertEqual(TR.arc_frac_at(t, cum, 9), 1.0)

    def test_comet_window(self):
        t, cum = [0.0, 1.0, 2.0], [0.0, 5.0, 10.0]
        self.assertEqual(TR.trail_window(t, cum, 1.5), (0.0, 0.75))
        s, e = TR.trail_window(t, cum, 1.5, tail=0.5)
        self.assertAlmostEqual(s, 0.5)
        self.assertAlmostEqual(e, 0.75)

    def test_zero_length_segment(self):
        self.assertEqual(TR.arc_frac_at([0, 1], [0, 0], 0.5), 0.0)


FAKE_BLENDER = textwrap.dedent('''
    import os, sys
    from PIL import Image
    a = sys.argv[sys.argv.index("--") + 1:]
    out, frames = a[0], [int(x) for x in a[1].split(",")]
    state = os.path.join(out, "_runs")
    runs = int(open(state).read()) if os.path.exists(state) else 0
    open(state, "w").write(str(runs + 1))
    for f in frames:
        p = os.path.join(out, "f_%04d.png" % f)
        if os.path.exists(p):
            continue
        if runs == 0 and f == 3:          # first run: hangs at frame 3
            import time; time.sleep(60)
        black = runs == 0 and f == 2      # first run: frame 2 comes out black
        Image.new("RGB", (64, 36), (0, 0, 0) if black else (120, 90, 60)).save(p)
''')


class Guard(unittest.TestCase):
    def setUp(self):
        self.d = tempdir(self)

    def test_frames_spec(self):
        self.assertEqual(RG.parse_frames("1-3,7,5-5"), [1, 2, 3, 5, 7])

    def test_restarts_stall_and_rerenders_black(self):
        fake = os.path.join(self.d, "fake_blender.py")
        open(fake, "w").write(FAKE_BLENDER)
        out = os.path.join(self.d, "frames")
        logs = []
        RG.render_frames("scene.blend", [1, 2, 3, 4], out, command=[sys.executable, fake], stall=1.5, poll=0.2,
                         attempts=3, log=logs.append)
        self.assertEqual(RG.bad_frames(out, [1, 2, 3, 4]), {})
        text = "\n".join(logs)
        self.assertIn("restarting Blender", text)
        self.assertIn("frame 2: black", text)

    def test_dark_ok_frames_pass(self):
        from PIL import Image
        os.makedirs(self.d, exist_ok=True)
        Image.new("RGB", (64, 36), (0, 0, 0)).save(RG.frame_path(self.d, 1))
        self.assertIn(1, RG.bad_frames(self.d, [1]))
        self.assertEqual(RG.bad_frames(self.d, [1], dark_ok=[1]), {})


if __name__ == "__main__":
    unittest.main()
