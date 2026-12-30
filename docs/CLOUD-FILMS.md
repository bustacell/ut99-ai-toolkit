# Films in a cloud session: no game, no Blender, no graphics card

Notes from four vertical Shorts and two 4K films made in a cloud container (4 cores, 13 GB of memory for all
processes together, about 1 GB of free disk). They use UT's own models, skins, sounds and music, but neither the
running game nor Blender. The tools work the same on Windows and on a small home computer.

What this is good for: films built around figures, weapons and props, on a set of your own or in one place of a map.
Showpieces that live from their light stay with Blender ([BLENDER.md](BLENDER.md)): light doesn't bounce here, at most 8
lamps cast shadows and reflections are coarse. Real matches belong to the Demo Director. The table that decides is at
the top of the [Blender studio skill](../.claude/skills/blender-studio/SKILL.md).

## 1. Tools

| Job | Tool |
|---|---|
| Textures, sounds and songs out of a package, without `ucc` | `tools/blender/ut_export.py` |
| Thumbnails, cut-outs, turntables, whole scenes | `tools/blender/ut_studio.py` |
| A map as the set, with its own lamps | `tools/blender/ut_studio_map.py` |
| Smoke, fire, beams, explosions | `tools/blender/ut_studio_fx.py` |
| Weapons with real openings in their barrels | `tools/blender/ut_studio_guns.py` |
| Contact sheets; a whole film in pieces, with several processes | `tools/blender/ut_studio_film.py` |
| The sound of that film, written beside its shots | `tools/blender/ut_studio_sound.py` |
| Titles and fades | `tools/blender/ut_studio_title.py` |
| Skins at 1024 instead of 256 pixels for close-ups | `tools/blender/sharpen_skins.py` |
| A tune played by shock rifles and flak cannons | `tools/weapon_music.py` |
| Does the film flash too fast? | `tools/flash_check.py` |
| Does every hit sound when it is seen? | `tools/av_sync.py` |
| A copy that fits a size limit (chat, mail) | `tools/fit_size.py` |

Needed: Python with `numpy opencv-python-headless pillow moderngl shapely` (shapely: open barrels), FFmpeg, and on Linux OpenGL in software
(`apt install libegl1 libgl1-mesa-dri`). Game files come from the user's own copy, never from the internet: a player
model needs `System/Botpack.u` (mesh, weapons) and the skin package of its mesh (`Textures/SoldierSkins.utx`,
`BossSkins.utx`, ...). Monsters and animals carry their skins in `UnrealShare.u` and `UnrealI.u`.

## 2. `ucc` on Linux: five traps

`ut_export.py` reads packages directly, byte for byte the same as `ucc` (checked on 5,800 files). If you use `ucc`:

- **"Commandlet batchexport not found"** means that the folder `SystemLocalized/int` is missing, not the commandlet.
- **Two `ucc` at the same time destroy their settings.** Both write `~/.utpg/System/UnrealTournament.ini`; afterwards
  it is 30 bytes long, and every package fails with "Can't find file for package". Delete the file (it is made again
  from `Default.ini`) and give every process its own `HOME`.
- **One missing package blocks others.** It refuses a package when any package named in it is missing: without
  `Female2Voice.uax` there is no Botpack.
- **Pictures 1 or 2 pixels wide are broken** (the rows of the BMP lack their padding).
- **Fire and water have no picture.** They are computed by the game; the package holds 0 bytes, `ucc` writes black.

## 3. UT Studio

Start with the command line (`ut_studio.py --help`). For a scene, copy
[`docs/examples/ut-studio/pasture.py`](examples/ut-studio/pasture.py): two figures, a run, a lamp, a moving camera with
a focus pull, in 70 lines. A scene is one function of the time that sets everything and returns the camera, so every
picture can be rendered alone, in any order and by several processes.

A map, armour that mirrors it, lamps with shadows, a rocket and a shock combo, with sound, a title and fades:
[`docs/examples/ut-studio/arena.py`](examples/ut-studio/arena.py), a film of two shots for `ut_studio_film.py`.

**Lamps.** `Lamp(place, (r, g, b), reach, size)` casts shadows, softer with its size; a plain tuple `(place, light,
reach)` casts none and is cheaper. At most 8 at a time. They may change with every moment, so a rocket can carry one.
`aim=(x, y, z)` and `cone=30` make a spotlight of a `Lamp`. Without a map, the lit part of the floor lies under the
figures; `stage.pool = (x, y, radius)` holds it in place while they walk.

**Reflections.** `actor.mirror = True` for armour, chrome and visors. It is one small picture of the surroundings from the
middle of the figure, without the figure itself: right for curved metal, wrong for a mirror on a wall.

**A map as the set.** `MapSet(stage, 'DM-Morpheus', middle)` builds the walls with their textures and the map's own
lamps. The strongest lamps near `middle` cast real shadows, the others are baked into the walls in seconds.

- Find a place first: `ut_studio_map.py MAP --list` prints spawns and flags, `ut_studio_map.py MAP OUT.png --eye X,Y,Z
  --at X,Y,Z` shows it. Coordinates are those of the game with y turned round (y to -y).
- `floor(place)` gives the height for the feet, `first_wall(a, b)` the end of a shot and of a camera move. Ask
  `first_wall` from the figure to the camera as well: a wall between them hides the figure.
- Walls have one side, as in the game: a camera inside a wall or outside the map looks through them. By accident that
  ruins a shot, so every render names the first such camera; `is_open(place)` tells beforehand.
- On purpose it opens a map like a doll's house: `ut_studio_map.py MAP OUT.png --above` (another side: `--above 150`;
  cut out for a thumbnail: `--alpha`), in a film `arena.above()`. For a flight from there into a room set
  `stage.is_open = None`, and keep the path clear: the ceiling of a room is invisible from above; upper floors and the
  roofs of buildings in the open are not.
- Missing: lifts, doors and everything that stands around (trees, torches, items), the painted sky behind sky windows
  (a plain sky instead), fire textures (plain grey; the tool names them). Lava, water and slime are there but lie still:
  move a lamp or put `smoke` over them if they fill the picture. Add your own props with
  `Model.load`. If the shot needs these things, film it in the game or build it in Blender.
- UT's light maps are not read. The light has the colours and places of the game, but not its exact brightness: `power`.
  Lamps that a trigger switches on are off, as at the start of a match.

**Effects.** `stage.effects` takes `smoke`, `trail`, `fire`, `flame`, `orb` (shock core), `beam` and `shell` (pressure
wave); `explosion(place, age)` returns the effects and the lamp of a rocket that goes off: a second of fire, then smoke
that tears into wisps, 2.4 seconds in all. Each is a function of its age, so nothing needs a run-up. Another `seed` is
another shape: choose one that looks good from your camera. A light effect lights nothing by itself: give it a lamp.
Smoke throws no shadow.

**Titles and fades.** `stage.titles = [Title('FACING WORLDS', 0.4, 2.6)]` and `stage.fade = 0.5, 0`, where the shot is
built. Place and size are parts of the picture, so a small rehearsal shows them as in 4K; in a tall picture they keep to
the area that YouTube leaves free on a Short. Reading takes about a second, plus one for every 15 letters. For lettering
of your own, put a function into the same list. Fonts and logos that aren't free stay outside this repository.

What makes figures from 1999 hold up in a close-up:

1. **Soft light from everywhere plus one warm sun.** The darkness under a foot on the floor does more than any texture.
2. **Rounded triangles** (`round=4`). Boxes, blades and weapons keep their edges (`--hard`, or `crease=38`).
3. **Skins at four times the size.** Without them, a 4K close-up shows the single pixels of the skin.
4. **Relief and gloss out of the painted skin.** Rivets and folds were painted with light and shadow in 1999.
5. **Depth of field** hides that there is no background.

**Light a figure from three sides**, or it turns into a black cut-out in a dark scene: a warm lamp beside the camera, a
cool one behind the figure on the other side, and something darker behind it than its lit edge. Check the face first,
then the rest. In a wide shot open the lens less (small `blur`), or the set looks like a model railway.

Facts that cost time:

- **Left and right.** UT counts left-handed. One mirror (y to -y) makes it right-handed; without it everything looks
  fine except lettering. Proof with stock meshes: the banner `utbannerM`, the letters on `WarHead`, the globe `earth1`.
  The number on Xan's helmet is mirrored in the original skin; leave it.
- **A single reversed emblem.** When the rest of the set reads correctly, check which face of the mesh the camera
  sees. A thin mesh or a cloud of sparks can read perfectly from the back, only reversed. Compare a front reference
  with a frame from the delivery file. On the classic U the two small spikes point left and the top arc opens to
  the right. Check both features. If the camera sees the back, turn just that object half a turn about its local
  up axis. For Z-up particles centred on the origin, `points[:, :2] *= -1` before translation does this. Leave the
  camera, surrounding bursts and coordinate conversion alone.
- **Feet.** `Model.stride('RunLgFr')` measures how far a figure must move per frame so that its feet grip: Malcom's run
  fits 328 units a second. Faster or slower and they slide. `Model.low()` gives the height of the floor; the first frame
  of a run may be in mid-air.
- **Masked skins.** Palette entry 0 is the hole. A colour key on near-black also cuts dark pixels out of the skin, and
  the key colour (often magenta) bleeds into the rim unless the holes are filled with the nearest colour first.
- **Weapons in the hand** are the meshes named `...Hand` (`ASMD2hand`, `EightHand`, `FlakHand`); `hold()` puts them on
  the triangle in the figure's hand. Most fit as they are; `PulseGun3rd` is far too big: `hold(gun).place = move(size=0.4)`.
- **Barrels are closed in the game's models:** a flat plate with the holes painted on, which shines like a lid. Load weapons
  with `gun(BOTPACK, 'FlakHand')` from `ut_studio_guns.py`: it cuts the holes open and puts dark tubes behind them. It knows
  the eight weapons of `Botpack.u` that have a barrel; `--weapon` and `--hard` use it too. Needs `shapely` 2.1. See them
  all: `ut_studio_guns.py OUT.jpg` (`--closed` for the originals). For another weapon: `opened(model, [(y, z, a, b)])`. Look
  into a new hole from both sides: a tube wider than the weapon behind the plate lets its outer walls show through.
- **Footsteps.** The game marks in its animations when a foot lands: in `RunLgFr` at frames 2.5 and 7.5 of 10.
  `Model.landings('RunLgFr', 17, seconds)` gives the moments, `steps()` puts a sound on each (section 8). UT's own
  players walk without a sound, so their walks have no marks. All five models land at about 5 and 12.5 of 15:
  `landings('WalkLgFr', 18, seconds, marks=(5, 12.5))`.
- **Aim before firing.** Flash, rocket and beam start at the muzzle in the pose of that moment, not at the hand. Blend
  into the firing pose first, or the shot comes out of a lowered gun. End a flight at the first wall on its way.

If you change the renderer (moderngl):

- Measure in parts of the picture, not in pixels. A glow 40 pixels wide is a haze over everything in a small rehearsal and
  hardly there in 4K.
- Look up a mesh by name and class. In the game a class often has the name of its mesh (`ImpactHammer`), and whichever
  comes first in the package is found.
- Smoke takes 8 points along the way in every exposure. With 4, fire and thin trails are up to 21 of 255 levels off, and
  more exposures don't repair it: each works out for itself how much it hides.
- A graphics driver allows a job some 2 seconds. In 4K, a dozen large clouds in one picture took longer: the driver gave up
  without an error, and every later picture of that process was black. Above 1080p each effect is now a job of its own
  (`gl.finish()`), every picture ends with a test that the driver still draws, and `work` stops at a black picture that is
  not faded out (`--black` if you want one).
- Judge smoke with several seeds. A lump that reaches the limit of its cloud is cut off along a hard circle, and lumps
  made on a grid have straight edges. Some clouds show neither.
- Effects are drawn by distance, one after the other. Fire inside smoke needs the same middle, or the two change places
  from one picture to the next, and the whole explosion jumps.
- What goes to the graphics card once (places on the baked light, skins) must be complete before `stage.add()`. Set
  later, it changes nothing and gives no error: a whole map then had the same light everywhere, and still looked good.
- Walls of a map don't meet exactly. Sky and sun shine through the gaps as bright hairlines, so the backdrop is drawn
  only through real sky windows, and a map without any gets no sun.
- `color_mask` and `depth_mask` take effect only at the next `use()` of the framebuffer.
- An array uniform is written as a whole (`program['Lamp'].write(...)`); `program['Lamp[0]']` does not exist.
- `pow(1. - dot(a, b), 5.)` is NaN when the dot product is a hair above 1. One NaN pixel spreads through the glow into a
  black square. Clamp first.
- `smoothstep(1., .8, x)`, the larger limit first, is undefined in GLSL. Write `1. - smoothstep(.8, 1., x)`.
- Decide front or back with `gl_FrontFacing`. Smoothed normals look past the rim; taking them for the back of a surface
  draws a black line around every low-poly figure.
- A wide blur out of few exposures shows as dots. Let every exposure read the texture as softly as the exposures lie
  apart; 16 exposures then look like 256.
- Use one OpenGL context for everything.

## 4. Long renders

Measured on 4 cores of a 2.1 GHz Xeon, without a graphics card:

| Picture | Seconds |
|---|---|
| `ut_studio.py`: one figure, 1080p still / 4K still (64 exposures) | 4 / 9 |
| `ut_studio.py`: one figure, 1080p clip (16 exposures) | 0.8 a frame |
| `ut_studio.py`: two figures, 720p clip with a moving camera (the example) | 0.8 a frame |
| The renderer of one film (not in this repo: sets, snow, crowds), 4K, all four cores | 2.8 a frame |
| The same film at 640 pixels, to check the cut | 0.2 to 0.4 a frame |
| Blender Cycles on 8 cores, 1080p ([LINUX-FINDINGS.md](LINUX-FINDINGS.md)) | 24 to 154 a frame |

The example `arena.py` (a map, one figure with reflections, four or five lamps with shadows), seconds a picture in a
quiet moment and in an explosion with smoke: the more of the picture it fills, the longer. Radeon: the graphics chip
inside a laptop processor (AMD, Windows). Four cores: a 2.3 GHz Xeon without a graphics card.

| Picture | Radeon: quiet | explosion | Four cores: quiet | explosion |
|---|---|---|---|---|
| 640x360 clip (4 exposures), to check the cut | | | 0.3 to 0.4 | 0.4 to 0.5 |
| 1080p clip (16 exposures) | 0.2 | 0.4 | 3 to 5 | 5 to 9 |
| 1080p still (64 exposures) | 0.8 | 1.3 | | |
| 4K clip (16 exposures) | 0.4 | 1.0 | 10 | 18 to 33 |
| 4K still (64 exposures) | 1.4 | 3.2 | | |

Start-up and the map take 5 and 10 seconds more. So a minute of 1080p with 60 pictures a second is about a quarter of an
hour on the Radeon and 4 to 5 hours without a graphics card. There, set the smoke where it counts, and render the finished
film once.

**Order of work.** Each step decides something the next one only repeats:

1. The idea in one sentence, something to see in the first two seconds, and the last picture.
2. A shot list with seconds, in one file that picture and sound both read. Type no moment twice: a shot that moves then
   takes its sounds along. One thing to see needs 2 to 4 seconds. Cut on the beat (`60 / BPM`).
3. Contact sheets of every shot, small: framing, poses, light.
4. The whole film small, with the real sound (below).
5. One large still per shot, looked at in full size: feet on the floor, faces lit, nothing poking through hats or walls,
   lettering clear of faces.
6. The long render, then the checks in section 5.

Make every shot a pure function of its time: no state from frame to frame, no random numbers without a seed (Python's
`hash()` changes with every start, `zlib.crc32` does not). Only then can processes share the work and a piece be repeated.

- **Rehearse small.** Render the whole film at 640 pixels with the real sound first. Every cut, pose and joke is decided
  there; the 4K run only repeats it (a film of 10,000 frames: about 8 hours).
- **Pieces of 75 frames.** `ut_studio_film.py FILM.py work FOLDER` renders what is missing and says after ten pictures
  how long that will take, `join` puts it together. Each process looks for a piece that nobody has and locks it (Windows
  and Linux; the system frees the lock when the process dies). A piece gets its final name when it is complete. After a
  crash or a restart, start the same command again. When the look of a shot changed: `work FOLDER --shots NAME --again`.
- **Warm up.** If anything carries over from frame to frame (smoothing over time, snow, smoke), let every piece begin 10
  frames early and throw those away. Otherwise each joint blinks.
- **No frames on the disk.** A 4K PNG has 7 MB. The pieces are 10-bit H.264 with `-crf 9`; `join` encodes the delivery
  once.
- **Memory counts for all processes together.** Going over it can end the session itself. Start heavy helpers with
  `choom -n 900 -- python ...`: then the system stops the helper first.
- **Side by side is not always faster.** Three render processes share four cores well. Three neural networks with four
  threads each do not: a skin took 110 seconds instead of 13.
- **The container can restart at any time.** Everything needed to go on belongs in files: the plan, the numbers, the
  command that is running.

## 5. Checks before a film goes out

```
python tools/flash_check.py FILM.mp4
python tools/av_sync.py FILM.mp4 --audio EFFECTS.wav
python tools/jump_check.py FILM.mp4 --cuts PLAN.json
python tools/youtube_delivery.py FILM.mp4 --out FOLDER
python tools/fit_size.py FILM.mp4 --mb 30
```

- **Flashes.** UT is full of them: muzzle flashes, shock combos, strobes. More than three a second over a quarter of the
  central view can trigger seizures (WCAG 2.2, criterion 2.3.1). Fixes that keep the shot alive, best first: fewer
  flashes, a smaller or softer area, a slower fade. **Smoke in front of a light flickers too:** its lumps drift past a
  spot as bright, dark, bright. Halving the light made the shot dull; less contrast between the lumps and 20 % less
  light solved it and kept the look.
- **Sync.** Late sound is less noticeable than early sound (EBU R 37: at most 40 ms early, 60 ms late). Measure in the
  finished file, after the last cut and the last encode. Give the tool the effects without the music: in a
  finished mix with loud music it often finds no common rhythm (exit code 2, not a pass). Then name some hits with `--at`.
  A UT Studio film has both already: `--at MIX.json --audio MIX_effects.wav`, written together with the mix.
  Hits less than 0.15 seconds apart (a beam and its explosion) can't be told apart and are left out: look at those yourself.
- **Look at every shot** as a contact sheet at full height, not only at the frames a script picked.
- **4K upload.** On one 4K film, H.265 with 10 bits was 2.7 dB better than H.264 at the same size. Dark gradients break
  into bands first: use 10 bits and `aq-mode=3`, which gives dark areas more of the data.

### Check a revision against the file the viewer gets

1. Rebuild the affected shot and any titles baked into it. Invalidate cached pieces covering the change. When
   a rerender looks identical, check which module the render process imported (`print(module.__file__)`).
   Starting a symlinked Python entry point can load helpers from the old working directory.
2. Keep the mix continuous across cuts. For a picture-only change with unchanged timing, copy the approved
   audio stream when assembling the master. For a text change, edit the card, each translated SRT and the
   still together. Keep each caption track separate from the picture.
3. Extract the same moment from the finished film under a fresh filename, especially if a preview was cached.
   For example, the following commands compare a square reference, the centre of a 16:9 still and the same
   area in the encoded movie. Set the time and crops to the shot. Use a frame where the whole mark is visible.

```
ffmpeg -v error -ss 12.5 -i film.mp4 -frames:v 1 review-frame.png
ffmpeg -v error -i front.png -i still.jpg -i review-frame.png -filter_complex "[0:v]scale=480:480,setsar=1[a];[1:v]crop=ih:ih,scale=480:480,setsar=1[b];[2:v]crop=ih:ih,scale=480:480,setsar=1[c];[a][b][c]hstack=inputs=3" -frames:v 1 review-row.png
```

4. For a captioned MP4 and a kit with the same SRTs, run the delivery tool with one `--caption` per language.

```
python tools/youtube_delivery.py film.mp4 --out upload --caption eng=film.en.srt --caption deu=film.de.srt --zip
```

Use plain UTF-8 SRT with consecutive numbers starting at 1, millisecond times and no overlapping cues. Supply
every language you want in the MP4. The tool reads the embedded tracks back, compares text and times with
the SRTs and reports language and cue counts in `verification.json`. The ZIP includes the originals for
separate upload. `--extra` alone only adds files to the ZIP. A successful comparison still needs human review
of the words on screen and the translation. For an editable project, also [test the extracted edit](BLENDER.md#hand-over-an-editable-sequencer-project).

## 6. Tricks that work with UT figures

**Pause the video and the figure is gone.** The picture consists only of thousands of small items (weapons, armour,
logos). Those of the background drift, those of the figure stick to its triangles. Nothing else may differ, or a still
gives it away: draw as many items per screen area on the figure as beside it, in every pose (each triangle shows a share
of its items that follows its area on screen), always draw items whole, no shading, no outline. Test it by numbers:
brightness, contrast, sharpness and edge direction inside the silhouette against the same silhouette everywhere else in
the picture (a correlation; within about 2 standard deviations it is hidden). **Test the compressed file as well.**
Codecs soften what moves: at 4 Mbit/s the paused figure had 77 % of the sharpness around it in H.264, 105 % in VP9.

**The staircase that always goes up.** A real spiral of 16 steps; the end lies above the start exactly along the line
of sight, so a camera without perspective sees a closed ring. With the camera `el` degrees high and the ends `d` units
apart in x and in y, seen diagonally, one step rises `d * sqrt(2) * tan(el) / 16`. Let the wall texture repeat every
four steps, or the seam shows. The runner jumps from the end back to the start unseen, because both look the same from
there. Turning the camera away reveals the gap.

**The zoetrope.** Statues on a turntable, each one a frame of the animation. The table has 26 sectors, and the film
shows only the moments of the flashes, one sector apart. A ring with 26 statues runs on the spot, a ring with 22 moves
on, one with 28 the other way: the step from flash to flash is `360/statues - 360/26` degrees. Do not film dark gaps
between the flashes. The film then has no strobe at all and passes the flash check.

**One heap of weapons, three shadows.** Three lamps throw three different figures. Search the poses first: only points
that lie inside all three silhouettes may hold a weapon, so change pose, turn, place and size of all three figures (a
small voxel grid, random steps) until these points fill every silhouette. A compact heap could not fill the outlines, a
wide cloud could: a part only has to respect a lamp while it stands in its light. Check the finished film by tracing
every wall pixel back to its lamp; with 96 to 98 % of a figure filled, its outline reads clean.

**Music from weapons.** `weapon_music.py` plays a text score with the game's own samples
([example](examples/weapon-music/shchedryk.txt)). Use melodies that are in the public domain; UT's own songs can bring
a copyright claim on YouTube, so tell the user. **Singing grunts:** a jump grunt keeps its voice when the WORLD vocoder
(`pip install pyworld`) replaces its pitch: analyse with `harvest`, `cheaptrick` and `d4c`, hold the vowel, write the
pitch of the note with a little glide and vibrato.

**Then and now.** The same place in the look of 1999 right before or after the new one: 640x480, 256-pixel textures
without smoothing between mipmaps, light maps, 16-bit colours with the ordered dither of the old graphics cards, and
the HUD.

## 7. Thumbnails

- Render them, don't grab them: a figure at 4K with `--alpha`, light from the side, on a plain background.
- Judge at 320 pixels wide with a grey pill over the lower right corner (YouTube puts the length there).
- Heads stay free of lettering, and the focus lies on the eyes.
- JPEG below 2 MB; `youtube_delivery.py --thumbs` checks it.

## 8. Sound

`ut_studio_film.py FILM.py sound MIX.wav` makes the sound of a UT Studio film from what the film file says: `stage.sounds`
where a shot is built, with the variables that move the picture, and `MUSIC` beside `SHOTS`. It renders nothing, so it
takes seconds: change a shot, make its sound again, listen. It sets the levels, puts every sound left or right as the
camera sees it, makes room for voices, brings the mix to -14 LUFS and writes subtitles. How to write it: the head of
[`ut_studio_sound.py`](../tools/blender/ut_studio_sound.py), and the example `arena.py`.

**Levels to start from.** Loudness of each sound while it sounds, in LUFS. They come from one mix that was measured, not
judged by ear, so adjust them and let the user listen:

| Sound | Level | Sound | Level |
|---|---|---|---|
| Voices | -17 | Big explosion | -14 |
| Music alone | -16 | Shots | -17 to -20 |
| Music under voices | -23 | Steps | -25 to -30 |
| The finished film | -14, true peak below -1 dB | Wind | -40 |

**What sounds how in the game** (from the default values of its classes; `ut_export.py PACKAGE --list` shows all names of
a package):

| For | Sounds |
|---|---|
| Rocket launcher: shot, flight, explosion | `UnrealShare.Eightball.Ignite`, `Botpack.RocketLauncher.RocketFly1`, `UnrealShare.General.Explo1` |
| Shock rifle: beam, ball, combo | `UnrealShare.ASMD.TazerFire`, `UnrealShare.ASMD.TazerAltFire`, `UnrealShare.General.SpecialExpl` with `up=-9` |
| Flak cannon: shot, shell | `UnrealShare.flak.shot1`, `UnrealShare.flak.Explode1` |
| Minigun: slow, fast, running down | `Botpack.minigun2.M2RegFire`, `Botpack.minigun2.M2AltFire`, `Botpack.minigun2.M2WindDown` |
| Pulse gun: shots, beam | `Botpack.PulseGun.PulseFire`, `Botpack.PulseGun.PulseBolt` |
| Sniper rifle, Enforcer, bio rifle | `Botpack.SniperRifle.SniperFire`, `Botpack.enforcer.E_Shot`, `UnrealI.BioRifle.GelShot` |
| Ripper, impact hammer | `UnrealI.Razorjack.StartBlade`, `Botpack.ASMD.ImpactAltFireRelease` |
| Redeemer: shot, flight | `Botpack.Redeemer.WarheadShot`, `Botpack.Redeemer.WarFly` |
| Translocator: throw, return | `Botpack.Translocator.ThrowTarget`, `Botpack.Translocator.ReturnTarget` |
| Picked up: weapon, health, armour, damage amplifier | `UnrealShare.Pickups.WeaponPickup`, `Botpack.Pickups.UTHealth`, `Botpack.Pickups.ArmorUT`, `Botpack.Pickups.AmpPickup` |
| Flag: alarm at the base, returned, red scores, blue scores | `Botpack.CTF.flagtaken` with `loop=5`, `Botpack.CTF.ReturnSound`, `Botpack.CTF.CaptureSound2`, `Botpack.CTF.CaptureSound3` |
| Jump, pain, death: men | `Botpack.jump1`, `Botpack.injurL2`, `Botpack.deathc1` |
| ... women | `Botpack.Fjump1`, `Botpack.linjur2`, `Botpack.death1d` |
| ... Xan | `Botpack.Boss.BJump1`, `Botpack.Boss.BInjur1`, `Botpack.Boss.BDeath1` |
| Steps: players and bots; Skaarj and cows | `Botpack.stone02`, `Botpack.stone04`, `Botpack.stone05` (what `steps()` takes by itself); `UnrealShare.Cow.walkC` |

- **Voices are the dialogue.** Let the picture set something up and a taunt, an order or the announcer answer it. Some
  taunts swear; leave those out unless the user wants them.
- Music and effects get quieter while someone speaks (the tool does it for every `Voice`). Raise the line before you lower
  the world.
- Explosions need a low sine sweep underneath (`sub=0`: about 90 to 30 Hz), or they sound like the 22 kHz samples they are.
- Repeated steps and shots vary by 1 to 2 dB and a little in pitch (`steps()` does it).
- A sound that swells towards a hit (`reverse=True`) ends about 50 ms before it. The short silence makes the hit.
- Some samples start late: the time of a `Sound` is the moment it is first heard. Place a hit by its loudest moment
  (`peak=True`) when it swells, and check with `av_sync.py`.
- Flights, hums and the sounds of monsters at rest are made to repeat: `loop=seconds`.

## 9. You see this: the cause is that

| You see | Cause and fix |
|---|---|
| The whole shot is black | The exposure or a fade is at 0, or the camera looks past the map: `ut_studio_map.py MAP OUT.png --eye ... --at ...` |
| Black from one picture to the next, or `the graphics driver has given up` | The driver dropped a job that took too long (section 3): start `work` again; at the same place again: fewer `--samples`, less smoke near the camera |
| A weapon looks as if its barrel had a lid | Load it with `gun()` (section 3) |
| Walls are missing, other rooms show through | The camera stands inside a wall or outside the map (the render says so): `is_open`, `first_wall` |
| A map is too dark or too bright | `MapSet(..., power=)`; light a figure with your own lamps, not with `power` |
| Parts of a map are plain grey | Fire textures and a few waters, or a texture package that isn't installed: the tool names them |
| A lamp throws no shadow | It is a plain tuple: use `Lamp(...)` |
| The light on the floor wanders with a walking figure | Hold it in place: `stage.pool` (section 3) |
| Sound and picture part after a shot was changed | A time was typed twice: `stage.sounds` takes the variable of the shot |
| An explosion or beam looks pasted in | It has no lamp of its own (`explosion` returns one) |
| A spot on the floor or wall is burnt out | A lamp stands too close to it: move it away or make it weaker |
| Figures are black cut-outs | No light from the camera's side (section 3) |
| Weapon in the left hand, lettering reversed | The mirror from left-handed to right-handed is missing (section 3) |
| A figure floats or sinks | Wrong floor height: use `Model.low()` of the pose; a new size changes the height as well |
| Feet slide | Speed and animation don't match: `Model.stride()` |
| Hair, crest or helmet pokes through a hat | Press the vertices under the hat together in every frame of the pose |
| A model is grey or white | Its texture comes from another package or is computed by the game: name a skin yourself |
| Pale skin looks like chrome | The rule "colourless paint is metal" caught it: `Model.load(..., metal=0)` |
| Separate copies instead of motion blur | Too few exposures for the distance: more `--samples`, or draw a streak |
| Snow looks like balls near the lens | Give the flakes streaks and leave out those close to the camera |
| Black square or growing black spots | NaN in the shader (section 3) |
| Every joint between pieces blinks | Something carries over from frame to frame (section 4) |
| A piece differs from run to run | Random numbers without a seed, `hash()`, or a light the shot before left on |
| FFmpeg: "Unable to parse option value .5" | Write `0.5` |
| Washed-out or shifted colours | Colour tags missing: name all four (`-colorspace`, `-color_primaries`, `-color_trc` as `bt709`, `-color_range tv`) |
| The first picture repeats after seeking | `-fps_mode passthrough` |
