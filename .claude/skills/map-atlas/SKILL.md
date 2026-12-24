---
name: map-atlas
description: Read existing Unreal Tournament 99 maps with the UT99 AI Toolkit, without the editor or the game - top-down floor plans (PNG + SVG, one sheet per level) with weapons, items, spawns, flags, teleporters, lifts and bot paths for one map, a list or every map of an install, and a map doctor that finds out why a map shows black textures, refuses to load or clashes with another package version. Use when the user asks for UT99 floor plans, map overviews, item or route comparisons, or why a map is broken.
---

# Map atlas and map doctor (UT99 AI Toolkit)

Read `CLAUDE.md` and `docs/MAPATLAS.md` first. Both tools only read the game install. Talk to the user in plain words.

Needs: Python with `numpy`, `pillow` and `shapely` (the doctor needs nothing beyond Python) and the UT99 folder in
`config.json`. If something is missing, run `python tools/start.py` and fix what it reports.

## Floor plans

- One or more maps: `python tools/mapatlas/map_atlas.py CTF-Face "DM-Deck16][" --paths` (quote names with brackets;
  `--paths` draws the bots' network)
- Every map of a kind, download cache included: `python tools/mapatlas/map_atlas.py --all --prefix CTF-`. Run it in
  the background; a big collection takes a while.
- A cut between floors in the wrong place: give the heights yourself, `--levels -1215,-799` (one map).
- Not a plan but a picture of the whole map at an angle, textured and lit, with a view into its rooms:
  `python tools/blender/ut_studio_map.py "DM-Deck16][" OUT.png --above` (needs `moderngl` and `opencv-python`).
- Real player routes from demo scans: `tools/mapgen/match_trails.py` writes a JSON, pass it with `--routes`.

Results are in `output/atlas/<map>/`: `<map>_all` shows everything and `<map>_L<n>` one level (a map with a
single level has just `<map>.png`); `<map>.atlas.json` is the data.
Look at the PNGs before you report: missing floors or scenery drawn as floor show at a glance. Answer questions about
items, distances or routes from the JSON, not from the picture.

## Map doctor

`python tools/mapatlas/map_doctor.py CTF-SomeMap` lists every package the map needs and what is wrong with it;
`--all-maps --quiet` shows only the maps with problems. `docs/MAPATLAS.md` section 2 explains each status. Tell the
user what they see in the game (how many surfaces are black) and which file would fix it. Ask before downloading or
installing a package, and never overwrite a stock file.
