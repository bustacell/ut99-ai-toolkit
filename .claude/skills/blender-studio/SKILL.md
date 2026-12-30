---
name: blender-studio
description: Render scripted scenes from UT99's own assets in Blender with the Blender studio of the UT99 AI Toolkit - extract maps, character meshes, animations, skins, voices and music from the user's install, then build skits, taunt movies, animated shorts, demo moments rebuilt with free cameras, hologram and miniature map showcases, thumbnails and 9:16 Shorts. Use when the user wants something the game can't film (characters talking or staring into the lens, props, maps as holograms or museum models, a demo moment from any angle) or asks for a Blender scene / skit / animated short / map showcase.
---

# Blender studio (UT99 AI Toolkit)

This module never records the game. It reads UT99's maps, meshes, animations, textures, sounds and music from the
user's own install, rebuilds them (headless, driven from Python) and renders scripted scenes. Read `CLAUDE.md` (rules)
first. Then choose the renderer below and read only what belongs to it:
- **Blender:** `docs/BLENDER.md` completely (setup, file formats, the axis conversion and the traps already solved).
- **UT Studio:** `docs/CLOUD-FILMS.md` section 3; its other sections when you get there (4 long renders, 5 checks, 8 sound,
  9 "you see this: the cause is that"). `docs/BLENDER.md` isn't needed.

Talk to the user in plain words: they may not be technical. You never need to open the Blender UI.

## Choose the renderer first: Blender or UT Studio

The toolkit has two. **UT Studio** (`tools/blender/ut_studio.py`) is fast (seconds a frame or less, no Blender), but fast is not a
reason to pick it for a film that lives from its light. Decide by what the picture needs:

| Choose | When |
|---|---|
| **Blender** | A showpiece whose light makes the film (like MINIATURES); a map seen whole or flown through; crowds; bounced light; exact mirrors, glass or water; many lamps with shadows; hands that touch props |
| **UT Studio** | Shorts, quick ideas, thumbnails, cut-outs and turntables with a few figures, weapons and props, on a set of your own or in one place of a map; a quick look into a whole map from above (`ut_studio_map.py MAP OUT.png --above`); rockets, smoke, beams and explosions; rehearsals of a cut; computers or cloud sessions without Blender or a graphics card |

- **What UT Studio can't do:** light doesn't bounce; more than 8 lamps at a time; exact mirrors (armour reflects the room
  coarsely); glass and water; shadows of smoke; lifts, doors, trees and other things that stand in a map; the painted sky
  of a map. If the idea needs one of these, use Blender.
- **A map seen from outside or cut open** (how it is built, what lies behind a wall, where a fall ends): the X-ray renderer,
  `docs/XRAY.md`. It is fast, uses the map's own light, and shows no players or decoration.
- If the user names a renderer, use that one. If both fit, say in one sentence which one you take and why.
- For a big film where it is unclear, render the same key picture with both and let the user choose before the long render.
- If Blender is the right one but isn't installed, say so and offer the setup; don't switch to the fast one silently.
- Both can serve one film: rehearse the cut with UT Studio, then render the final in Blender.

Pick the right reference before you start; each has its own workflow and its own traps:
- **Skit, taunt movie, dialog, a data-driven multi-chapter film:** `docs/BLENDER.md` (section 6: TAUNT ACADEMY engine,
  `tools/blender/academy/`; single skits like `tools/blender/scenes/my_house.py`). Literal Voice Pack style skits:
  `docs/LINUX-FINDINGS.md` and `docs/LVPS-VOL2-FINDINGS.md` .. `docs/LVPS-VOL4-FINDINGS.md` (also on Windows:
  `docs/LVPS-VOL4-WINDOWS.md`). Cinematic UHD scenes with weapon effects: `docs/APOGEE.md`. A dramatic Deck16 scene:
  `docs/THE-OTHER-END.md`.
- **A demo moment rebuilt with free cameras:** `tools/blender/demo_tracks.py` (player tracks from a rich scan log) +
  `tools/blender/scenes/demo_moment.py`. The demos must be scanned first (`/frag-movie`, step 1).
- **Hologram showcase** (several maps as glowing holograms, one of the user's combos replayed in each, then a flash
  of the real footage): `docs/HOLOGRAM.md`, `tools/hologram/`.
- **Miniatures** (stock maps as museum models, one camera through the gallery without a cut): `docs/MINIATURES.md`,
  `tools/blender/miniatures/`. Its vertical Short ("This is you." and a pull-back past every map, to scale, on the
  beat): `mini_short.py` + `mini_shortfilm.py`, `docs/MINIATURES.md` section 6.
- **An animated short where a UT character holds, pushes or touches props:** `docs/THE-CLEANER.md`,
  `tools/blender/cleaner/`. Read its sections 3-4 before animating any hands.
- **Bot portraits, yearbook pages, 9:16 Shorts:** `docs/BOT-YEARBOOK-FINDINGS.md`, `docs/BOT-YEARBOOK-SHORTS.md`.
- **A documentary about one frag-movie run (4K, narration, arena shots from scan data):** `docs/MAKINGOF.md`.
- **Headless Linux box (Cycles on CPU, case-sensitive texture names):** `docs/LINUX.md`.
- **UT Studio (thumbnails, turntables, films with a few figures), optical illusions, a cloud session:**
  `docs/CLOUD-FILMS.md`; start from `docs/examples/ut-studio/pasture.py` (own set) or `arena.py` (a map, effects, sound, a title). Sound, titles
  and fades are written beside the shots; don't build them in a second program.

Work in this order and tell the user what happens at each step. Long renders run in the background for hours; say
so before you start them, and keep the PC awake (`tools\Keep-AwakeWhile.ps1 blender` in a hidden pwsh).

## 0. Setup (once)

- **Blender 5.x** portable zip from https://www.blender.org/download/ (Windows x64 *portable .zip*, ~400 MB). Ask
  before downloading; say what it is, where it comes from and how big it is. Check the SHA-256 against the
  `.sha256` file next to it. Extract to `..\blender\` or set `"blender"` in `config.json`.
- Python 3.10+ with numpy and Pillow (some films also need SciPy), FFmpeg with libopenmpt.
- **Extract the assets from the user's own install** (about 1 minute, ~1 GB, goes to `assets\ut`):
  ```powershell
  python tools\blender\extract_assets.py
  python tools\blender\extract_assets.py --maps DM-Fractal CTF-Face      # these maps instead of the default list
  python tools\blender\extract_assets.py --map-file X:\path\CTF-Some.unr  # a map that isn't in UT\Maps
  ```
  A downloaded map lives in `Cache\<GUID>.uxx` (`cache.ini` names it): copy it to `<Map>.unr` first, then compare its
  FlagBase locations with the scan's `FLAGBASE` lines to make sure it is the same map version.
- The game files come from the user's own copy. Never download UT content from anywhere.

## 1. Pitch first

Before any code, pitch the idea in a few lines: the story or structure, the maps and characters, the length, the
look, the music (the maps' own UT songs), and what real footage (if any) appears. Let the user change it. For a film
for an outside audience, explain every game term on screen and invent no facts.

## 2. Scout the set

- `blender.exe -b -P tools\blender\academy\scout.py -- MAP OUT`, then `python tools\blender\academy\scout_sheet.py OUT`:
  a contact sheet of every spawn and flag with an openness score. Openness is not floor: probe a floor grid with ray
  casts (`blender.exe -b -P tools\blender\academy\grid_scan.py -- MAP X Y Z RADIUS STEP OUTPREFIX`) before you place
  anyone. "The most open direction" can point over a cliff.
- **Ray-cast the ground before creating characters**, otherwise the ray hits the character's own head and they float.
- Read the map's real coordinates from `tools\blender\ut_map.py <map>.unr geo.json`; don't guess.

## 3. Block, probe, look, fix (seconds per round)

1. Write the scene as data (a chapter in `academy/chapters.py`, a scene script, a lineup or config JSON).
2. Render **low-res probe frames** of every scene (640x360, a few frames per shot) and put them on one contact sheet
   (`tools\sheet.py`, the film's own preview scripts). Look at every frame: cameras inside walls, floating or
   sunken feet, hands that miss what they hold, faces with the wrong skin, black frames.
3. Fix and repeat until the sheet is clean. This is where the film is made; the long render only executes it.

Conventions you will need (details in `docs/BLENDER.md` section 3):
- Unreal -> Blender is `(x, -y, z) * 0.02` (50 UU = 1 m); yaw 65536 = 360 deg clockwise -> Z rotation `-yaw/65536*2pi`.
- Characters: `utblend.Character`, `play(seq, f0, f1, fps)`, `bake()`; UT sequence names (`Run`, `Taunt1`, `Wave`,
  `Victory1`, `Dead1`..). Skins with `skins_for(mesh, skin, face, team)`; Commando keeps its face in slot 1, the other
  standard models in slot 3.
- Run scripts as `blender.exe -b -P script.py -- args`; probe frames of a built file with `-b X.blend -f 1,50,100`.
- Blender 5: compositor glare goes through `scene.compositing_node_group` (the old `scene.node_tree` is gone).

## 4. Style frames, then a draft, then the long render

- Show the user **style frames** (2-6 full-quality stills of every new look, type design and effect) before any
  long render, and wait for their verdict. In past films half of the first looks needed changes.
- **Show the riskiest detail first.** Every elaborate shot has one detail that can sink it (a weapon in a hand, a
  contact, a flag on a back). Review it as a 1-second loop at the final camera angle before the full-scene still: a
  beautiful wide still made an upside-down rifle easy to overlook. Rifles: `check_weapon_pose` (docs/BLENDER.md).
- **Test a time jump on someone who doesn't know the timeline.** Play a replay, rewind or flashback cut with sound off
  and ask only "Where are we in the run now?" If they read the pickup as a second attempt, the transition needs work.
  After hours on a sequence, its editor is the least reliable judge of whether the chronology is obvious.
- When the user asks to remove a stat or line, try leaving the space empty before writing a replacement: an image the
  viewer already saw being built often lands better as silence than as one more line of copy.
- For animation, render an **animatic** first (Workbench, fast) and assemble it with temp sound. Gate every long
  render behind an approved animatic.
- **Check for z-fighting before every long render:** `blender.exe -b X.blend -P tools\blender\scene_zcheck.py -- gap=0.05`
  (exit code 1 = surfaces will flicker). Fix what it names, then render a few *consecutive* full-quality frames and
  compare them: flicker never shows in a single still. Any `Shadow buffer full` in the log means missing shadows:
  raise `eevee.shadow_pool_size` until a test of the heaviest spot logs none. Check that the camera never turns more
  than a few degrees per frame (it flips when it looks straight down) and key it with quaternions.
- A film rendered in pieces: list them in a jobs file and run `python tools\segment_cache.py jobs.json` (see the
  script). It skips a segment only when the bytes of its inputs, its settings and its command are unchanged, so a fixed
  plate or script never leaves a stale segment in the master.
- **After every long render:** `python tools\flicker_check.py FRAMES_DIR`, then look at the frames it names next to
  their neighbours before you assemble anything.
- Then the final render in the background. The render scripts are resumable (they skip finished frames); say how
  long it will take (measure seconds per frame on a few frames first).
- After a crash or a full disk: delete 0-byte placeholder PNGs (claims of a dead worker) and verify every frame with
  PIL (`Image.open(p).verify()`); a full disk leaves truncated PNGs that are not empty. Then resume.
- Assemble with the film's assembler (`assemble_skit.py`, `academy/assemble.py`, `hologram/film_holo.py`,
  `miniatures/mini_takefilm.py`, `cleaner/assemble.py`). Most of them build a draft from a half-rendered film, so you
  can check timing mid-render.

## 5. Review and deliver

- For a logo or lettering seen through particles, compare the front reference, delivered still and a fresh frame
  from the encoded film side by side. Check the camera sees the front before changing any axes
  (`docs/CLOUD-FILMS.md` sections 3 and 5).
- For an editable sequencer handoff, extract the archive elsewhere. Run
  `blender -b --disable-autoexec edit.blend --python-exit-code 1 -P tools/blender/check_portable.py` on that copy.
  A sound strip can retain an absolute path even when its sound data looks relative (`docs/BLENDER.md` section 6).
- Contact sheet of the final: `ffmpeg -i <film> -vf "fps=1/3,scale=320:-1,tile=8x8" -frames:v 1 sheet.png`. Then
  full-res frames of transitions, effects and the ending; look for one-frame glitches (a camera clipping through
  something shows as one dark or odd frame).
- Flashes and sync of the finished film: `python tools\flash_check.py <film>` (more than three a second can trigger
  seizures; it names the second) and `python tools\av_sync.py <film> --audio <effects.wav>` (does every hit sound when
  it is seen?). Exit code 1 = fix it before you hand the film over; 2 from `av_sync.py` = nothing measured, name
  moments with `--at` (`docs/CLOUD-FILMS.md` section 5). A UT Studio film brings both along: `--at MIX.json --audio
  MIX_effects.wav`.
- Loudness: `ffmpeg -i <film> -af ebur128=peak=true -f null NUL` (about -14 LUFS, true peak under -1 dB). You can't
  listen: say so, and offer to rebalance music, voices and effects.
- Hand over the MP4 path with an honest list of what is still imperfect (with numbers: cm, frames). Replace single
  shots rather than re-rendering everything.
- Publishing help only if asked: 3 thumbnails from real frames of the film, a title, a description and tags. Don't
  upload anything yourself.
- A film over many maps can carry each map's own music: `python tools\map_music.py plan.json --out mix.wav` (plan:
  fps, total frames, each map's first frame; songs come from the extracted maps). Give the mix to the finishing step
  (`--mix`) and use the cue sheet for the description's music credits.
- Before handing over an upload: `python tools\youtube_delivery.py <film> --out <folder> [--mix <film.wav>]
  --listing <kit.txt> --thumbs a.jpg b.jpg c.jpg` makes the upload file and checks what YouTube would reject or hide:
  loudness and peak of the encoded AAC (re-encoded lower when the peak goes above -1 dBTP), frame count, full decode,
  fast start, title / description / tag limits, chapter lines (00:00 first, at least 3, each at least 10 s, or YouTube
  shows none), thumbnail size. `--check-listing kit.txt` checks only the text. Films piped from RGB frames carry no
  colour tags: the report says so; `--rematrix` converts them to BT.709 (a full encode). `--chapters-from-listing`
  embeds the description's chapters (the master needs none; without it, master chapters that differ from the
  listing are reported). `--reference <clip> --ref-at <s>` compares a stretch that must match its source (gameplay at
  game speed, a replay) frame by frame. `--zip --caption eng=film.en.srt --caption deu=film.de.srt` embeds
  selectable tracks, verifies the text and timings and includes the SRTs in the kit. Use `--extra` for ZIP-only files.

## Key traps (all solved, don't rediscover them)

- **Cameras in or near geometry.** Any clipped, brushed or dissolving wall reads as a glitch. Keep cameras above and
  away from the geometry around them with a margin, check the view cone and not just the camera point, and check
  every frame of a move before a long render (`docs/MINIATURES.md` section 2; for paths in built maps
  `tools\mapgen\cam_check.py`). `unblock` pulls the eye in front of the first wall; turn it off for close flyovers.
- **UT arms are short.** Shoulders sit ~0.17 m behind the body centre and reach ~0.40 m to the palm. Measure every
  grip (`PALM-MISS` lines in the bake log), let props follow the real palm, and design poses around the reach
  (`docs/THE-CLEANER.md` sections 3-5).
- **Demo rebuilds:** a player can die twice in one window; the kill feed arrives ~25 ms before the COMBO line (pin
  deaths near a combo to the combo time); a logged SHOT `at` is a beam segment near the shooter, not the hit point;
  no view rotation is logged.
- **Real footage shows other players' names and chat.** Check every frame of real footage you put in a film (console
  top left, centre messages, kill messages) and blur what isn't checked. Crop the kill feed out of thumbnails.
- **On-screen type:** no chip plates, no filler sentences or trivia counts; real title design with one type family,
  hairlines and motion with intent (`docs/HOLOGRAM.md` section 3).
- Blender render output paths must be absolute (a relative path silently renders nothing).
- Write JSON as UTF-8 explicitly; write Windows paths in Python as raw strings (`'C:\Windows\Fonts\b...'` has a `\b`).
- PowerShell variable names ignore case: a loop `$w` overwrites the work folder `$W`.
- Disk: a 4K PNG is ~6.6 MB; a 4-minute 4K film can need ~75 GB of frames. Check free space first.
- Extracted assets, `.blend` files, frames and renders are UT content (© Epic Games): they stay in `assets\` and
  `output\` on the user's machine and are never committed or uploaded by you.
