---
name: bot-film
description: Film a bot match on any UT99 map with the UT99 AI Toolkit, without a demo and without OBS - a director follows the bots and cuts to whoever is fighting (first person, chase camera, gliding camera, fixed TV cameras), ffmpeg records the game window at 60 fps and real game speed, and a picker cuts the best moments of several takes into a highlight reel. Use when the user wants gameplay footage, a trailer clip or a highlight reel of a UT99 map (stock, downloaded or generated), has no demos to film, or asks to "film the bots". For movies from recorded demos use frag-movie.
---

# Bot film (UT99 AI Toolkit)

Three tools, one chain: **director** (the game package `ut/DDFilm`) -> **recorder** (`tools/mapgen/Film-Map.ps1`)
-> **picker** (`tools/mapgen/film_pick.py`). Read `CLAUDE.md` first. Talk to the user in plain words.

Needs: PowerShell 7, ffmpeg 8 or newer on PATH (`gfxcapture`), Python with `opencv-python` and `numpy`, and `DDFilm.u` in
UT's `System` folder. Build that once with the game closed: `.\tools\Build-DDFilm.ps1`. It adds one package to the UT
install; say so first. `UnrealTournament.ini` and `User.ini` stay untouched (the run uses copies).

A planned shot instead of a fight (figures in set places, a set camera path): `tools/mapgen/stage.py`, `docs/STAGE.md`.

## Steps

1. **Record takes.** Each take is one bot match:
   `.\tools\mapgen\Film-Map.ps1 -Map DM-Morpheus -Seconds 200 -Bots 6 -Skill 7`
   The game window takes the screen for the whole take and quits by itself; tell the user, and that the screen must
   stay unlocked. Esc ends a take early, and what was filmed is kept. Record 2-3 takes.
   The game type comes from the map's prefix (DM, CTF, DOM); name any other with `-Game`. `-Mutators Botpack.InstaGibDM`
   makes it an instagib match. Use 8-10 bots on CTF and Domination maps. `-Sound` adds the game's sound (see Traps).
   Output: `output\mapgen\film\<Map>\take-<time>.mp4` + `.cuts.txt` (every cut: game seconds, bot, shot type; every
   kill: `ForgeFilm kill <seconds> <killer|victim|off> <killer> > <victim>`, where the third word says whether the bot
   on camera made the kill, died, or the kill happened elsewhere).
2. **Check the takes** before anything else: pull a frame every few seconds into a contact sheet and look at it
   (start, middle, the last seconds). A take must show only the game.
3. **Reel.** `python tools\mapgen\film_pick.py reel.mp4 take1.mp4 take2.mp4 --seconds 60 --clip 4.5`
   Writes the reel (1920x1080, 60 fps, fades) and `reel_sheet.png` (middle frame of every clip). Encoding takes a minute or
   two. Look at the sheet; rerun with other takes or settings if clips show walls or nothing happening. Kills on camera
   raise a clip's score (`--kill 0.6`; 0 = judge by the picture only).
4. **Before a film goes out** (a reel, or anything cut from it), check the finished file:
   `python tools\flash_check.py reel.mp4` (too many flashes can trigger seizures) and, if it has sound,
   `python tools\av_sync.py reel.mp4`. Exit code 1 = fix it first; 2 from `av_sync.py` = **not measured, not passed**.
   `python tools\frame_check.py reel.mp4 --sheet odd.jpg` shows faults that last only one to three pictures; with subtitles,
   `python tools\subtitle_preview.py reel.mp4 reel.srt` shows what they cover.
   What to do then, and tips for longer films: `docs/FINISH-A-FILM.md`.

## Director

Every few seconds it scores the bots (sees its enemy +5, firing +3, carries the flag +3, health, a little chance, the
current bot less) and cuts to the best one. It stays 1.3 s on a death and 1 s after a kill. Shot types:
- **pov** (share `-Pov`, default 0.45): through the bot's eyes with its weapon, the view slightly smoothed.
- **chase**: behind the bot, pulled in at once when a wall comes between and let out slowly.
- **drone**: glides around the bot at a spot with a clear view of it.
- **fixed**: a TV camera above a path node of the bots, which pans and zooms after the bot. No actors in the map needed.
HUD, messages and crosshair are off. The bots' names are UT's own, in a random order.

The director is UnrealScript; change it in `ut/DDFilm/Classes/DDFilmSpectator.uc` and build again.

## Traps

- **A match of bots alone starts by itself** only when the one human is a spectator (`OverrideClass=`). Never put a
  spectator class into `?Class=`: UT saves it as the player's class in User.ini.
- **`PlayerTick` in a spectator class never runs:** the state `CheatFlying` has its own. The mutator's `Tick` drives
  the director instead; the camera itself is placed in `PlayerCalcView`.
- UT's Game Speed default is 1.1x: 180 game seconds are about 164 s of video. The take plays at true speed (wall-clock
  timestamps), and the log's `rate` line tells the picker the factor.
- A demo scan can leave a fast-forward `GameSpeed` in the ini; the recorder sets 1 in its copy.
- The recorder is gfxcapture: it records the game's own window, so a pop-up never lands in a take. The whole window must
  be on the screen: what hangs over the edge is recorded as an old, frozen picture. On a 1920x1080 screen use at most
  `-Width 1824 -Height 1026`. A locked screen or a minimized game gives no video.
- **Smooth takes on a slow PC:** `-Speed 0.25` runs the game at a quarter of its speed while it is recorded. Then
  `ffmpeg -i take.mp4 -vf "setpts=0.25*PTS,fps=60" -an smooth.mp4`, or keep it as slow motion.
- Game sound: with `-Sound` the game writes its own sound into a file. Muted speakers don't matter, no other program gets
  into the take, and the user hears nothing while it records; say so. The map's music is off, because it would jump at
  every cut of the reel; `-Music` keeps it. If the game doesn't play through ALAudio, or with `-Speakers`, the default output
  device is recorded instead (`pip install soundcard`): then a muted device records silence and everything the computer
  plays lands in the take. Ask before unmuting anything. The recorder warns when a take is silent.
- **The installed announcer can be modded** (another voice). `-Announcer <folder>\Announcer.uax` uses the user's original
  for this take only; check it with `tools\sound_match.py`. Before a piece of one take's sound goes under another picture,
  list the bot calls in it with the same tool. Both: `docs/GAME-SOUND.md`.
- **"NOT SMOOTH":** now and then the screen capture delivers too few new pictures, or hangs for a moment, without any
  error. The warning names the place (`tools\take_smooth.py` measures it): look there and record the take again. For one
  long take without cuts plan several tries.
- Black faces in old maps (crates on Deck16) are surfaces without light in the map itself, not a camera fault.
- The picker says "not certain" when it cannot match the log to the video (very short takes, few cuts): it then uses the
  cuts it sees and ignores the kills. Takes of two minutes and more match reliably.
- A take that went wrong keeps its raw MKV/WAV; `Complete-Take.ps1` can finish them. `-KeepRaw` always keeps them.
