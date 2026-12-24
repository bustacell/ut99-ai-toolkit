"""Map atlas and map doctor: package tables of hand-built packages, dependency checks in a fake UT install, level
splitting, playable floors, teleporter links and the PNG/SVG sheet writer. No game files needed."""
import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from unittest import mock

from helpers import TOOLS, tempdir

sys.path[:0] = [os.path.join(TOOLS, "mapatlas")]
import atlas_draw  # noqa: E402
import atlas_read  # noqa: E402
import map_doctor  # noqa: E402
import unrpkg  # noqa: E402


def cidx(v):
    """UT compact index."""
    neg, v = v < 0, abs(v)
    out = bytearray([(0x80 if neg else 0) | (0x40 if v >= 0x40 else 0) | (v & 0x3F)])
    v >>= 6
    while v:
        out.append((0x80 if v >= 0x80 else 0) | (v & 0x7F))
        v >>= 7
    return bytes(out)


def package(path, names, imports=(), exports=(), ver=69, guid=b"\x11" * 16):
    """imports: (class package, class name, outer, object name); exports: (class ref, outer, name)."""
    ni = {n: i for i, n in enumerate(names)}
    body = bytearray()
    name_off = 64
    for n in names:
        raw = n.encode("latin-1") + b"\0"
        body += (cidx(len(raw)) + raw) if ver >= 64 else raw
        body += struct.pack("<I", 0)
    imp_off = name_off + len(body)
    for cp, cn, outer, on in imports:
        body += cidx(ni[cp]) + cidx(ni[cn]) + struct.pack("<i", outer) + cidx(ni[on])
    exp_off = name_off + len(body)
    for cls, outer, on in exports:
        body += cidx(cls) + cidx(0) + struct.pack("<i", outer) + cidx(ni[on]) + struct.pack("<I", 0) + cidx(0)
    head = struct.pack("<IHHI", 0x9E2A83C1, ver, 0, 0)
    head += struct.pack("<6I", len(names), name_off, len(exports), exp_off, len(imports), imp_off)
    head += guid
    head = head.ljust(64, b"\0")
    with open(path, "wb") as f:
        f.write(head + bytes(body))
    return path


class Tables(unittest.TestCase):
    def test_compact_index(self):
        from ut_mesh import Reader
        for v in (0, 1, 63, 64, 300, 70000, -5, -300):
            self.assertEqual(Reader(cidx(v)).idx(), v)

    def test_new_and_old_name_tables(self):
        d = tempdir(self)
        for ver in (69, 61):
            p = package(os.path.join(d, f"t{ver}.utx"), ["None", "Core", "Engine", "Package", "Texture", "Wall",
                                                          "wall01", "Tex"],
                        exports=[(0, 0, "Wall"), (0, 1, "wall01")], ver=ver)
            pkg = unrpkg.open_package(p)
            self.assertEqual(pkg.names[6], "wall01")
            self.assertIn("wall.wall01", unrpkg.export_paths(pkg))
        self.assertEqual(unrpkg.package_guid(os.path.join(d, "t69.utx")), "11111111" * 4)


class Doctor(unittest.TestCase):
    def make_install(self):
        root = tempdir(self)
        for sub in ("Maps", "Textures", "System", "Cache"):
            os.makedirs(os.path.join(root, sub))
        names = ["None", "Core", "Package", "Engine", "Texture", "Wood", "Base", "plank", "Rock", "stone",
                 "Gone", "x1", "Level", "MyLevel"]
        # the map needs Wood.Base.plank, Rock.stone and Gone.x1
        imports = [("Core", "Package", 0, "Wood"), ("Core", "Package", -1, "Base"),
                   ("Engine", "Texture", -2, "plank"), ("Core", "Package", 0, "Rock"),
                   ("Engine", "Texture", -4, "stone"), ("Core", "Package", 0, "Gone"),
                   ("Engine", "Texture", -6, "x1")]
        package(os.path.join(root, "Maps", "CTF-Test.unr"), names, imports)
        tnames = ["None", "Base", "plank", "stone", "other"]
        # Wood: one complete copy in Textures, one without the plank in the cache (a manipulated pack)
        package(os.path.join(root, "Textures", "Wood.utx"), tnames, exports=[(0, 0, "Base"), (0, 1, "plank")])
        package(os.path.join(root, "Cache", "A" * 32 + ".uxx"), tnames, exports=[(0, 0, "Base"), (0, 1, "other")],
                guid=b"\x22" * 16)
        # Rock: present but without the texture
        package(os.path.join(root, "Textures", "Rock.utx"), tnames, exports=[(0, 0, "other")])
        with open(os.path.join(root, "Cache", "cache.ini"), "w") as f:
            f.write("[Cache]\n" + "A" * 32 + "=Wood.utx\n")
        return root

    def test_finds_missing_conflict_and_missing_objects(self):
        root = self.make_install()
        doc = map_doctor.Doctor(unrpkg.Install(root))
        rep = doc.check(unrpkg.Install(root).find_map("CTF-Test"))
        st = {p["package"]: p for p in rep["packages"]}
        self.assertEqual(st["Gone"]["status"], "MISSING PACKAGE")
        self.assertEqual(st["Rock"]["status"], "MISSING OBJECTS")
        self.assertEqual(st["Rock"]["missing"], ["Texture Rock.stone"])
        self.assertEqual(st["Wood"]["status"], "VERSION CONFLICT")
        self.assertEqual(len(st["Wood"]["copies"]), 2)
        self.assertEqual(rep["problems"], 3)

    def test_search_dir_offers_a_fitting_copy(self):
        root = self.make_install()
        extra = tempdir(self)
        package(os.path.join(extra, "Rock.utx"), ["None", "stone"], exports=[(0, 0, "stone")])
        rep = map_doctor.Doctor(unrpkg.Install(root), [extra]).check(os.path.join(root, "Maps", "CTF-Test.unr"))
        rock = next(p for p in rep["packages"] if p["package"] == "Rock")
        self.assertEqual(len(rock["found_elsewhere"]), 1)

    def test_cli_exit_code_and_json(self):
        root = self.make_install()
        out = os.path.join(tempdir(self), "r.json")
        self.assertEqual(map_doctor.main(["CTF-Test", "--ut", root, "--json", out, "--quiet"]), 1)
        self.assertEqual(json.load(open(out))[0]["map"], "CTF-Test")


def square(x, y, z, s=200):
    return dict(v=[[x, y, z], [x + s, y, z], [x + s, y + s, z], [x, y + s, z]], z=z, slope=0.0)


class Levels(unittest.TestCase):
    def test_stacked_floors_split(self):
        ground = [square(x, y, 0) for x in range(0, 2000, 200) for y in range(0, 1000, 200)]
        upper = [square(x, y, 512) for x in range(400, 1200, 200) for y in range(200, 800, 200)]
        levels = atlas_read.split_levels(ground + upper)
        self.assertEqual(len(levels), 2)
        self.assertTrue(0 < levels[0]["z1"] < 512)

    def test_side_by_side_heights_stay_one_level(self):
        low = [square(x, 0, 0) for x in range(0, 1000, 200)]
        high = [square(x, 0, 512) for x in range(2000, 3000, 200)]  # higher, but nothing underneath
        self.assertEqual(len(atlas_read.split_levels(low + high)), 1)

    def test_ramp_joins_levels(self):
        fl = [square(0, y, 0) for y in range(0, 1000, 200)]
        fl += [square(200, 0, z) for z in range(32, 512, 32)]  # stairs, no empty height gap
        fl += [square(0, y, 512) for y in range(0, 1000, 200)]
        self.assertEqual(len(atlas_read.split_levels(fl)), 1)

    def test_manual_cuts(self):
        levels = atlas_read.split_levels([square(0, 0, 0)], cuts=[300, 100])
        self.assertEqual([round(l["z1"]) for l in levels][:2], [100, 300])

    def test_cuts_below_zero_as_the_docs_write_them(self):
        import map_atlas
        root, out = tempdir(self), tempdir(self)
        os.makedirs(os.path.join(root, "Maps"))
        for main, words in ((atlas_read.main, ["DM-X", os.path.join(out, "x.json")]),
                            (map_atlas.main, ["DM-X", "--out", out])):
            for levels in (["--levels", "-1215,-799"], ["--levels=-1215,-799"]):
                with mock.patch.object(unrpkg.Install, "find_map", lambda *a: "DM-X.unr"), \
                        mock.patch.object(atlas_read, "read_map", side_effect=ValueError("enough")) as read, \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.suppress(ValueError):
                    main([*words, *levels, "--ut", root])
                self.assertEqual(read.call_args.args[1], [-1215, -799])


class Things(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(atlas_read.category("ShockRifle"), "weapon")
        self.assertEqual(atlas_read.category("MyCustomHealthVial"), "health")
        self.assertIsNone(atlas_read.category("Decoration"))

    def test_kick_that_is_a_number_has_no_direction(self):
        self.assertEqual(atlas_read.kick_vector({"KickVelocity": (100, 0, 900)}), [100.0, 0.0, 900.0])
        self.assertEqual(atlas_read.kick_vector({"KickVelocity": 750.0}), [0.0, 0.0, 0.0])
        self.assertEqual(atlas_read.kick_vector({}), [0.0, 0.0, 0.0])

    def test_playable_floors_drop_islands(self):
        main = [square(x, 0, 0) for x in range(0, 1000, 200)]
        sky = [square(9000, 9000, 4000)]
        kept = atlas_read.playable_floors(main + sky, [[100, 100, 40]])
        self.assertEqual(len(kept), len(main))

    def test_teleporter_links(self):
        a = dict(cat="teleporter", tag="A", url="B", loc=[0, 0, 0])
        b = dict(cat="teleporter", tag="B", url="", loc=[500, 0, 0])
        atlas_read.link_teleporters([a, b])
        self.assertEqual(a["dest"], [500, 0, 0])
        self.assertNotIn("dest", b)


class Deleted(unittest.TestCase):
    """What a mapper deleted can still be in the file, marked bDeleteMe. The game never shows it."""

    def test_deleted_things_stay_deleted(self):
        import ut_map
        rows = [('Model0', 'Model', {}), ('Start0', 'PlayerStart', {}), ('Start1', 'PlayerStart', dict(bDeleteMe=True)),
                ('Start2', 'PlayerStart', dict(bDeleteMe=False)), ('Lift1', 'Mover', dict(bDeleteMe=True))]
        props = [dict(p, Location=[250, 250, 50]) for _, _, p in rows]
        pkg = mock.Mock(data=b'', exports=[dict(name=n, cls=c, size=1, off=i, flags=0)
                                           for i, (n, c, _) in enumerate(rows)])
        pkg.class_name = lambda e: e['cls']
        floor = ([(0, 0, 0), (500, 0, 0), (500, 500, 0), (0, 500, 0)], (0, 0, 1), 0, None)
        with mock.patch.multiple(atlas_read, model_polys=lambda *a: [floor], read_level_specs=lambda p: [],
                                 actor_props=lambda p, e: (props[e['off']], 0)), \
                mock.patch.multiple(atlas_read.unrpkg, open_package=lambda p: pkg, read_imports=lambda p: []):
            got = atlas_read.read_map('DM-Test.unr')
        self.assertEqual([t['name'] for t in got['things']], ['Start0', 'Start2'])
        self.assertEqual((sorted(got['nav']['points']), got['movers']), (['Start0', 'Start2'], []))

        out = os.path.join(self.dir(), 'map.json')
        with mock.patch.multiple(ut_map, Package=lambda p: pkg, load_full_imports=lambda p: None,
                                 read_model=lambda p, e, tree: ([], [], [], [], []),
                                 read_props=lambda p, r: dict(props[r.p])), \
                mock.patch.object(sys, 'argv', ['ut_map.py', 'DM-Test.unr', out]), mock.patch('builtins.print'):
            ut_map.main()
        with open(out) as f:
            self.assertEqual([a['name'] for a in json.load(f)['actors']], ['Start0', 'Start2'])

    def dir(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return d.name


class Sheets(unittest.TestCase):
    def atlas(self):
        floors = [square(x, y, 0) for x in range(0, 2000, 200) for y in range(0, 800, 200)]
        floors += [square(x, 200, 400) for x in range(600, 1400, 200)]
        things = [dict(cat="flag", cls="FlagBase", name="f0", loc=[100, 400, 40], yaw=0, team=0),
                  dict(cat="flag", cls="FlagBase", name="f1", loc=[1900, 400, 40], yaw=0, team=1),
                  dict(cat="weapon", cls="ShockRifle", name="w", loc=[1000, 300, 440], yaw=0),
                  dict(cat="spawn", cls="PlayerStart", name="s", loc=[300, 300, 40], yaw=16384, team=0)]
        return dict(map="CTF-Test", bounds=[0, 0, 0, 2000, 800, 400], levels=atlas_read.split_levels(floors),
                    floors=floors, walls=[], things=things, movers=[],
                    nav=dict(points={"a": dict(cls="PathNode", loc=[100, 100, 40]),
                                     "b": dict(cls="PathNode", loc=[900, 100, 40])},
                             links=[["a", "b", 1, 800]], pruned=[]))

    def test_png_and_svg_per_level(self):
        a = self.atlas()
        self.assertEqual(len(a["levels"]), 2)
        d = tempdir(self)
        for i in range(2):
            base = atlas_draw.draw_sheet(a, i, os.path.join(d, f"L{i}"), width=640, paths=True)
            self.assertTrue(os.path.getsize(base + ".png") > 1000)
            svg = open(base + ".svg", encoding="utf-8").read()
            self.assertTrue(svg.startswith("<svg"))
            self.assertIn("CTF-TEST", svg)
        self.assertIn("SYMBOL LEGEND", open(os.path.join(d, "L1.svg"), encoding="utf-8").read())
        self.assertIn("SHOCK", open(os.path.join(d, "L1.svg"), encoding="utf-8").read())
        self.assertNotIn("SHOCK", open(os.path.join(d, "L0.svg"), encoding="utf-8").read())

    def test_labels_opt_in_and_svg_only(self):
        a = self.atlas()
        d = tempdir(self)
        base_clean = atlas_draw.draw_sheet(a, 1, os.path.join(d, "clean"), width=640, write_png=False)
        base_lbl = atlas_draw.draw_sheet(a, 1, os.path.join(d, "labeled"), width=640, show_labels=True, write_png=False)
        self.assertFalse(os.path.exists(base_clean + ".png"))
        self.assertTrue(os.path.exists(base_clean + ".svg"))
        svg_clean = open(base_clean + ".svg", encoding="utf-8").read()
        svg_lbl = open(base_lbl + ".svg", encoding="utf-8").read()
        # Clean sheet has Shock Rifle in the right-hand legend without halo-stroked on-map label text
        self.assertIn("SHOCK RIFLE", svg_clean)
        self.assertNotIn('paint-order="stroke"', svg_clean)
        # Opt-in show_labels=True restores halo-stroked on-map labels
        self.assertIn('paint-order="stroke"', svg_lbl)

    def test_red_base_on_the_left(self):
        a = self.atlas()
        a["things"][0]["loc"], a["things"][1]["loc"] = [1900, 400, 40], [100, 400, 40]
        v = atlas_draw.View(a, True, (0, 0, 1000, 500), [p[:2] for f in a["floors"] for p in f["v"]])
        self.assertLess(v(a["things"][0]["loc"][:2])[0], v(a["things"][1]["loc"][:2])[0])


if __name__ == "__main__":
    unittest.main()
