# Map atlas and map doctor (reading existing maps)

Two tools that read compiled UT99 maps (`.unr`, also the `Cache\<GUID>.uxx` copies downloaded from servers) without
the editor and without starting the game. Both only read files. The atlas needs `python -m pip install numpy
pillow shapely`; the doctor needs nothing beyond Python.

| Tool | What it answers |
|---|---|
| `tools/mapatlas/map_atlas.py` | What does this map look like from above, per floor? Where are the weapons, health, armor, power-ups, player starts, flags, teleporters, jump pads and lifts? How do the bots move through it? |
| `tools/mapatlas/map_doctor.py` | Why does this map show black or default textures, refuse to load, or clash with another version of a texture package? |

```powershell
python tools\mapatlas\map_atlas.py CTF-Face                       # -> output\atlas\CTF-Face\ (PNG + SVG + JSON)
python tools\mapatlas\map_atlas.py CTF-Face DM-Deck16][ --paths    # several maps, with the bots' path network
python tools\mapatlas\map_atlas.py --all --prefix CTF-             # every CTF map in Maps\ and the cache
python tools\mapatlas\map_doctor.py CTF-SomeMap                    # dependency report for one map
python tools\mapatlas\map_doctor.py --all-maps --quiet --json report.json
```

Not a plan but a picture of the whole map at an angle, textured and lit, with a view into its rooms:
`python tools\blender\ut_studio_map.py DM-Deck16][ OUT.png --above` ([CLOUD-FILMS.md](CLOUD-FILMS.md) section 3).

## 1. The atlas

`atlas_read.py` writes `<map>.atlas.json`; `atlas_draw.py` draws the sheets from it; `map_atlas.py` runs both for any
number of maps. The JSON is the stable part: draw your own sheets, feed Blender, or build a website from it.

What is read, and from where:
- **Floors and walls**: the level BSP (the same reader as `tools/blender/ut_map.py`). A floor is a visible surface whose
  normal points up by at least 45 degrees; invisible, non-solid, portal and fake-backdrop surfaces are skipped.
  Floor islands without any item, start or navigation point near them (skybox floors, build leftovers) are dropped.
- **Things**: every actor export with a `Location`, sorted by class into weapon, ammo, health, armor, power-up, spawn,
  flag, teleporter and jump pad (`CATS` in `atlas_read.py`). Unknown custom classes fall back to keywords in the
  class name (`...Health...` is health). Player starts and flag bases keep their team, teleporters their URL/Tag
  (linked to the exit in the same map), jump pads (`Kicker`) their kick velocity.
- **Lifts and doors**: every `Mover`. Its brush is a small BSP of its own (the export carries a state frame, skip it
  before reading); its points are placed with the mover's `PrePivot`, `Rotation` and `Location`. `KeyPos[n]` are the
  offsets it travels to; a mostly vertical travel of more than 48 uu makes it a lift.
- **Bot paths**: the `Level` export's ReachSpec list. Layout after the tagged properties: actor list as two int32
  (count, max) and that many object indexes; the URL (four strings, an option list, port, valid flag); the BSP model
  index; then the ReachSpecs (compact count; each: int32 distance, start, end, int32 radius, height, reach flags, one
  byte bPruned). Pruned links are kept apart: the bots never use them.

### Levels (separate plans for stacked floors)

`split_levels` cuts a map into height bands: floor area per 32 uu height bin; a stretch of at least 96 uu with no floor
separates two height clusters; tiny clusters join their neighbour; and a cut stays only where floors really stack
(over half of the upper floors lie above lower floors, and that overlap is a noticeable share of the map). Levels
joined by ramps or stairs have no empty height gap, so they stay one level, and their ramps show as a colour
gradient. When the automatic cut is not what you want, give the heights: `--levels -1215,-799`.
A level whose floors cover a small part of the map (a tower floor) is framed on its own floors; the floors below
always show through faintly.

### Sheets

One sheet per level (`<map>_L<n>`) and, for maps with several levels, `<map>_all` with everything. PNG and SVG come
from the same list of shapes (`Sheet` in `atlas_draw.py`), so they always agree. The PNG is drawn at twice the size and
scaled down. Fonts: Bahnschrift (Windows), else DejaVu Sans, else Pillow's default. CTF maps are turned so the map's
long axis runs left to right with the red base on the left (`--no-rotate` keeps Unreal's X to the right; seen from
above, Unreal's Y points down on the sheet).

Real player routes: `tools/mapgen/match_trails.py` turns your demo scans into trails; pass that JSON with `--routes`.

## 2. The doctor

A map names most of what it shows: textures, sounds, music and classes, as `Package.Group.Name`. UT finds those
packages when the map loads. `map_doctor.py` reads the map's import table, opens every package it needs (System,
Maps, Textures, Sounds, Music, then the download cache named by `Cache\cache.ini`) and checks every imported object in
every copy it finds.

| Status | Meaning |
|---|---|
| `MISSING PACKAGE` | No file of that name anywhere. |
| `MISSING OBJECTS` | The package is there, but no copy has everything the map uses (an edited or older package). |
| `VERSION CONFLICT` | Several different packages share the name; some have everything, some don't. Which one loads is not the map's choice (online the server's version, by GUID; offline the first one found), so the same map can look fine one day and broken the next. |
| `ok (several versions)` | Several copies, all complete. |

For missing textures it counts the map surfaces that use them: that number is the "black textures" a player sees.
`--search DIR` looks in other folders (an old backup, a friend's install) for a copy that has everything.

Package names are not unique across file types: a `pain.utx` and a `PAIN.umx` are both the package `pain`, and a map
that wants one can get the other.

Getting a missing or matching package: `tools/install_packages.py` installs files by GUID into the cache the way UT's own
download does, and `tools/unrealarchive.py` can fetch them from Unreal Archive (ask first; see `docs/PORTABLE.md`).

### Repairing a map (not automated yet)

Embedding the textures a map needs into the map itself (into its `MyLevel` package, so it no longer depends on a
shared texture pack) is the classic fix. It needs an UnrealEd round trip: export the right texture versions, import
them with `PACKAGE=MyLevel`, point the surfaces at them, rebuild. `docs/MAPGEN.md` has the scripted UnrealEd and
`MyLevel` import steps the toolkit uses for its own maps. A repaired map is a different file: release it under a new
name, or players who still have the old version get a version mismatch online. Ask the map's author first.

## 3. Traps

- Many shipped `.uax`/`.utx` files are package version 61-63: their name table has zero-terminated names without a
  length prefix. `unrpkg.Pkg` reads both; `ut_mesh.Package` reads only version 64+.
- `Core` and `Engine` classes such as `Model`, `Polys` and `Level` are built into the executable and have no export
  in `Engine.u`; the doctor does not report them as missing.
- Exports with `RF_HasStack` (0x02000000) start with a state frame; skip it before the tagged properties. Mover
  brushes have it.
- What a mapper deleted can still be in the file, marked `bDeleteMe` (AS-Overlord: over 1,000 path nodes, items and
  starts). The level's own actor list does not name it and the game never shows it, so every reader must skip it.
- A map file in the cache is `<GUID>.uxx`; its real name is in `cache.ini`. Use that name in reports.
