"""Map check: small maps with one deliberate mistake each, and z-fighting on hand-made polygons."""
import os
import sys
import unittest

from helpers import TOOLS, run, tempdir

sys.path[:0] = [TOOLS, os.path.join(TOOLS, "mapgen")]
import map_check  # noqa: E402
import zfight  # noqa: E402
from t3d import Map  # noqa: E402


def arena(edit=None, starts=4, flags=(0, 1), start_z=40):
    """A 3000 x 1000 room with two flags; edit(m) adds the mistake."""
    m = Map("Test", "Test")
    m.box("CSG_Subtract", (-1500, -500, 0), (1500, 500, 512), "T")
    if edit:
        edit(m)
    for team, s in ((0, -1), (1, 1)):
        if team in flags:
            m.actor("FlagBase", (s * 1300, 0, 64), Team=team)
        for k in range(starts):
            m.actor("PlayerStart", (s * 1000, -300 + 200 * k, start_z), TeamNumber=team)
        m.actor("PathNode", (s * 800, 0, 48))
        m.actor("AlternatePath", (s * 600, 300, 48), Team=team)
    return m


class Layout(unittest.TestCase):
    def check(self, m, **kw):
        path = os.path.join(tempdir(self), "map.t3d")
        m.write(path)
        self.path = path
        return map_check.check_t3d(path, "CTF-Test", **kw)

    def has(self, rep, level, check, text=""):
        self.assertTrue(any(text in i["text"] for i in rep.find(level, check)), rep.items)

    def test_good_map_passes(self):
        rep = self.check(arena())
        self.assertEqual([i for i in rep.items if i["level"] != "NOTE"], [])

    def test_exit_codes(self):
        self.check(arena())
        tool = os.path.join(TOOLS, "mapgen", "map_check.py")
        self.assertEqual(run([tool, self.path]).returncode, 0)
        self.check(arena(flags=(0,)))
        self.assertEqual(run([tool, self.path]).returncode, 1)

    def test_spawn_in_solid(self):
        rep = self.check(arena(lambda m: m.box("CSG_Add", (-1050, -350, 0), (-950, -250, 200), "T")))
        self.has(rep, "ERROR", "spawn", "PlayerStart0 is inside solid")

    def test_spawn_in_the_floor(self):
        self.has(self.check(arena(start_z=20)), "ERROR", "spawn", "inside solid")

    def test_nonsolid_brush_does_not_block(self):
        rep = self.check(arena(lambda m: m.box("CSG_Add", (-1050, -350, 0), (-950, -250, 200), "T", {"PolyFlags": 8})))
        self.assertEqual(rep.find("ERROR", "spawn"), [])

    def test_telefrag(self):
        rep = self.check(arena(lambda m: m.actor("PlayerStart", (-1000, -290, 40), TeamNumber=0)))
        self.has(rep, "ERROR", "spawn", "telefrags")

    def test_missing_flag(self):
        self.has(self.check(arena(flags=(0,))), "ERROR", "flags", "0 blue")

    def test_flags_too_close(self):
        self.has(self.check(arena(), min_flag_dist=3000), "WARN", "flags")

    def test_curb_blocks_the_route(self):
        for height, blocked in ((24, False), (48, True)):
            rep = self.check(arena(lambda m: m.box("CSG_Add", (-20, -500, 0), (20, 500, height), "T")))
            self.assertEqual(bool(rep.find("ERROR", "route")), blocked, height)

    def test_low_beam_blocks_the_route(self):
        rep = self.check(arena(lambda m: m.box("CSG_Add", (-20, -500, 70), (20, 500, 512), "T")))
        self.has(rep, "ERROR", "route")

    def test_blocked_route_with_teleporter_is_a_warning(self):
        def edit(m):
            m.box("CSG_Add", (-20, -500, 0), (20, 500, 512), "T")
            m.actor("Teleporter", (-200, 0, 48))
        rep = self.check(arena(edit))
        self.assertEqual(rep.find("ERROR", "route"), [])
        self.has(rep, "WARN", "route", "Teleporter")

    def test_stairs_are_walkable_and_need_headroom(self):
        def edit(m, ceiling=512):
            m.box("CSG_Add", (-200, -500, 0), (200, 500, 96), "T")
            m.stairs((-328, 0), "+x", 4, 24, 32, 1000, "T", "T")
            m.stairs((328, 0), "-x", 4, 24, 32, 1000, "T", "T")
            if ceiling < 512:
                m.box("CSG_Add", (-400, -500, ceiling), (400, 500, 512), "T")
        rep = self.check(arena(edit))
        self.assertEqual(rep.find("ERROR", "route") + rep.find("WARN", "headroom"), [])
        rep = self.check(arena(lambda m: edit(m, 190)))
        self.has(rep, "WARN", "headroom")

    def test_long_drop(self):
        def edit(m):
            m.box("CSG_Subtract", (-100, -500, -900), (100, 0, 0), "T")
        self.has(self.check(arena(edit)), "WARN", "drop", "900")

    def test_path_node_in_solid(self):
        rep = self.check(arena(lambda m: m.box("CSG_Add", (-820, -20, 0), (-780, 20, 80), "T")))
        self.has(rep, "WARN", "bot path", "inside solid")

    def test_builder_brush(self):
        m = arena()
        del m._brushes[0]
        self.has(self.check(m), "ERROR", "builder brush")

    def test_bent_polygon(self):
        def edit(m):
            m.poly_brush("CSG_Add", [([(0, 0, 10), (50, 0, 10), (50, 50, 30), (0, 50, 10)], "T", None)])
        self.has(self.check(arena(edit)), "ERROR", "polygon", "not flat")


def quad(z, x0=0, x1=100, y0=0, y1=100, up=True, **kw):
    v = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
    return dict(dict(v=v, n=(0, 0, 1 if up else -1), two=False, opaque=True, name=f"z{z}"), **kw)


def closed_box(lo, hi):
    """Six one-sided faces seen from outside."""
    (a, b, c), (d, e, f) = lo, hi
    sides = [((0, 0, -1), [(a, b, c), (d, b, c), (d, e, c), (a, e, c)]),
             ((0, 0, 1), [(a, b, f), (d, b, f), (d, e, f), (a, e, f)]),
             ((0, -1, 0), [(a, b, c), (d, b, c), (d, b, f), (a, b, f)]),
             ((0, 1, 0), [(a, e, c), (d, e, c), (d, e, f), (a, e, f)]),
             ((-1, 0, 0), [(a, b, c), (a, e, c), (a, e, f), (a, b, f)]),
             ((1, 0, 0), [(d, b, c), (d, e, c), (d, e, f), (d, b, f)])]
    return [dict(v=v, n=n, two=False, opaque=True, name="box") for n, v in sides]


class ZFighting(unittest.TestCase):
    def find(self, *polys, **kw):
        return zfight.find(list(polys), map_check.MIN_GAP, map_check.MIN_AREA, **kw)

    def test_same_plane(self):
        hit, = self.find(quad(0), quad(0, 50, 150))
        self.assertAlmostEqual(hit["area"], 5000)
        self.assertTrue(hit["visible"])

    def test_gap(self):
        self.assertEqual(len(self.find(quad(0), quad(0.5))), 1)
        self.assertEqual(self.find(quad(0), quad(1)), [])        # what stock maps use for overlays

    def test_neighbours_only_touch(self):
        self.assertEqual(self.find(quad(0), quad(0, 100, 200)), [])

    def test_pieces_of_one_surface(self):
        self.assertEqual(self.find(quad(0, surf=3), quad(0, surf=3)), [])

    def test_back_to_back(self):
        self.assertEqual(self.find(quad(0), quad(0, up=False)), [])
        self.assertEqual(len(self.find(quad(0), quad(0, up=False, two=True))), 1)

    def test_crossing_surfaces_are_fine(self):
        wall = dict(v=[(50, 0, -50), (50, 100, -50), (50, 100, 50), (50, 0, 50)], n=(1, 0, 0), two=True, opaque=True,
                    name="wall")
        self.assertEqual(self.find(quad(0), wall), [])

    def test_only_sides_a_camera_can_see(self):
        pair = (quad(0), quad(0))
        self.assertEqual(len(self.find(*pair, eyes=[(50, 50, 500)])), 1)
        self.assertEqual(self.find(*pair, eyes=[(50, 50, -500)]), [])

    def test_buried_overlap_is_not_visible(self):
        hit, = self.find(quad(0), quad(0), *closed_box((-50, -50, -50), (150, 150, 50)))
        self.assertFalse(hit["visible"])

    def test_model_standing_on_its_plinth(self):
        plinth = closed_box((-50, -50, -60), (150, 150, 0))
        self.assertTrue(any(h["visible"] for h in self.find(quad(0), *plinth)))
        self.assertEqual(self.find(quad(2), *plinth), [])

    def test_map_without_surfaces_is_an_error(self):
        self.assertTrue(map_check.check_polys([]).find("ERROR", "z-fighting"))

    def test_report(self):
        rep = map_check.check_polys([quad(0), quad(0)])
        self.assertEqual(len(rep.find("ERROR", "z-fighting")), 1)


if __name__ == "__main__":
    unittest.main()
