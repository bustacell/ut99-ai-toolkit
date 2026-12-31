# Staged scenes in the real game

`tools/mapgen/stage.py` films a scene you planned: figures that stand where you put them, hold a weapon and turn on
cue, a camera on a set path with cuts, and a sky you can stop. It is the game's own picture, with moving skies,
flags and water. Use it for the shot no demo and no bot match gives you. For a fight use `/bot-film`, for light and
materials beyond the game use Blender.

```powershell
.\tools\Build-DDStage.ps1                                                   # once, UT closed: adds DDStage.u to System
python tools\mapgen\stage.py docs\examples\stage-face.json --check          # reads the scene, starts nothing
python tools\mapgen\stage.py docs\examples\stage-face.json take.mp4         # films it (UT owns the screen, quits itself)
```

Needs PowerShell 7, FFmpeg 8 or newer and an unlocked screen; `--sound` works with muted speakers. Your own
`UnrealTournament.ini` and `User.ini` are not changed. Esc ends a take.

## The scene file

All times are seconds from the start of the scene, places are the map's own units (`/map-atlas` shows them), angles degrees.

| Key | Meaning |
|---|---|
| `map`, `seconds` | the map and the length of the scene |
| `shots` | the first starts at 0, each lasts until the next. `keys`: `[x, y, z, look x, look y, look z, fov, roll]`, evenly spread over the shot and joined by a smooth curve; one key = a still camera. Or `file`: a `.shot.json` ([SHOT-FORMAT.md](SHOT-FORMAT.md)), relative to the scene file; one with a single frame is a still camera |
| `figures` | up to 16, see below |
| `sky` | `stop` (when it starts to brake), `brake` (how long that takes), `restart` (optional), `rest` (optional: the resting rotation in rotation units, so that every take shows the same sky; the game log prints the one it used) |
| `events` | `at`, `tag`: triggers everything in the map with that tag, e.g. a door |
| `high_detail` | `false` = the low detail setting |
| `hide_items` | `true` = no weapons, ammo or health lying in the map |
| `game` | game class, by default from the map's prefix |

A figure: `who` (Blake, Gorn, Nikolai, Brock, Johnson, Malcolm, Othello, Anna, or `[body, skin, face]` for any other),
`team`, `at` (it stands on the floor below that point), `yaw`, `gun`, `pose`, and optionally `turn`
(`at`, `seconds`, `yaw`, `pose`), `back` (`at`, `seconds`: the first pose again), `show`, `hide`.
Poses: `aim`, `rest`, `rest2`, `ready` (weapon up, breathing), or `["Animation", rate]`.

The example, `docs/examples/stage-face.json`, has all of it: four players lower their guns and turn away from each
other while the sky of CTF-Face comes to rest, then both start again.

Look at a take before you use it: a contact sheet, the first and last picture of every shot, and once at normal speed.

## What makes a staged figure look alive

- **Aim with `StillFrRp` at a rate of about 0.04.** At its normal rate this animation is the recoil of firing, and a
  figure that only aims twitches.
- **Don't use `TurnLg`/`TurnSm`.** They are two running steps and look like shuffling. Turn the body and blend the pose.
- **One eased move for turn and pose together.** The engine's own blend between two animations is linear and starts
  and stops with a jolt. `DDStageConsole.Move` sets the blend itself: `AnimFrame` runs from -1/frames to 0.
- `Breath1` and `Breath2` point the weapon at the ground; `Breath1L` and `Breath2L` keep it up. The female body keeps
  hers half up in all of them.
- **Give a figure only weapons that lie in that map.** Players who know the map notice a Minigun on CTF-Face at once.
  `/map-atlas` lists every pickup. This holds for figures built in Blender too.
- Start the turns of a group at different times. Two figures that move together look like a machine.

## Camera

- **The engine turns its camera in steps of 4 rotation units**, about half a pixel at 1080p. In a very slow pan or tilt
  that shows as small hitches. Keep the direction fixed and move only the camera, or turn faster than about 1.3
  degrees a second. `stage.py` warns.
- **A cut between two zooms can show one wrong picture:** the new zoom reaches the screen one picture before the new
  place. The stage sets the zoom one tick late; check the first picture of every shot if you build your own camera.
- When you record with OBS instead: on a 60 Hz screen, display sync on and no frame limit gave the most even motion
  (2 uneven pictures of 359; a limit of 240 gave 28). With this tool's own recorder sync makes no difference.

- **To film the view of an old screenshot** let `tools/xray/xray_spot.py` work out the camera
  ([XRAY.md](XRAY.md#where-was-this-picture-taken)); its shot file goes straight into `shots` as `file`.

## Skies

- A map can have several sky boxes. `bHighDetail` on a `SkyZoneInfo` makes the game choose by the detail setting:
  CTF-Face has a sky for each. Film both with `high_detail` true and false before you say what "the" sky looks like.
- The sky turns because its `SkyZoneInfo` turns (`RotationRate`). Meshes in the sky box, such as asteroids, also turn
  by themselves; the stage stops both.
- **An actor without a `DrawScale` in the map file uses the default of its class, not 1** (the asteroids' class has
  0.25). Read the class default when you rebuild a map outside the game.

## Recording

- **Now and then the screen capture delivers only a few new pictures a second and reports no error** (2 of 9 takes in
  one test, on an idle PC; the cause is unknown, and covering the window did not bring it about). `stage.py` measures
  the share of new pictures and records once more; `Film-Map.ps1` warns.
- The game writes its sound into a file itself, so muted speakers don't matter and you hear nothing while it runs. More, and
  what to do when a take is silent: [GAME-SOUND.md](GAME-SOUND.md).
- **Something in the map can spoil a planned hit.** On AS-Frigate the ship's own automatic guns shoot its big shells down
  after about two seconds, far in front of the gate. Watch where a shot really ends, not only when; if a map actor gets in
  the way, switch it off in your own game package, never in the map file.
- **Let nothing else work while the game records.** Sixteen small FFmpeg jobs beside it cut the share of new pictures from 98
  to 68 percent.
- **A flag at home is drawn by its stand** (`FlagBase`), not by the flag. In a package of your own, hide both.
- `stage.py` finds the start of the scene by two seconds of black. A scene that starts almost black gets a warning.
