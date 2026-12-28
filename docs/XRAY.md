<!-- Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync. -->
# X-ray: a level from outside

The game only shows a level from inside. `tools/xray` draws the real map, with its own textures and its own light, from
anywhere: from outside with the rooms lying open, from below, as a slow turn or along a stored camera move. The game
doesn't have to run. You need Blender 4.5 or newer (tested with 5.2), FFmpeg and a graphics card.

```
blender -b --factory-startup -P tools\xray\xray.py -- CTF-Face output\face.png --size 960x540
blender -b --factory-startup -P tools\xray\xray.py -- CTF-Face output\face.mp4 --seconds 12
blender -b --factory-startup -P tools\xray\xray.py -- CTF-Face output\move.mp4 --shot move.shot.json --sky
```

The head of `xray.py` lists every option. The first run reads the map (seconds) and keeps the result in `output\xray`.

## Choosing the picture
- **Walls are only visible from their front**, as in the game. From above you look past the ceilings onto the floors.
  Where a roof is a solid block with a top of its own it stays closed: go lower, look from below (`--height -25`), or
  take the upper floors off with `--cut Z`.
- **Too dark?** Some maps are. Raise `--gain` first; `--ambient` also lifts the shadows and makes the picture flat.
- **Far-away rooms** (sky room, rooms behind a teleporter, leftovers) are left out, because they would make the level
  tiny in the picture. `--all` brings back everything but the sky room.
- **From inside** add `--sky`, or sky surfaces stay empty.
- Camera moves come as `*.shot.json` ([SHOT-FORMAT.md](SHOT-FORMAT.md)), in the game's own coordinates.
- Decoration, weapons and players are missing, and animated textures such as fire are one flat colour.

## Your own script
Several levels at once, marks, moving doors and fades need a few lines of Python:

```python
import sys; sys.path[:0] = [r'tools\xray', 'tools']
import xray_level, xray_render as X
L = X.Level(xray_level.prepare('CTF-Face', r'output\xray'))
R = X.Renderer(1920, 1080, samples=8)
video = X.Video(r'output\marks.mp4', 1920, 1080)
def shot(t):                                            # a function of time and nothing else
    eye = (0, -9000 + 300 * t, 3000)
    path = X.ribbons([[(-3000, 0, 300), (3000, 0, 300)]], [[(0, 2, 3, 1), (0, 2, 3, 1)]], 30, eye)
    return dict(cam=(eye, (0, 0, 0), 60), levels=[(L, dict(gain=2.8, ambient=.03))], lines=[(path, False)])
for i in range(240):
    video.add(R.frame(shot, i / 60))
video.close()
```

Run it with `blender -b --factory-startup -P my_shot.py` from the toolkit folder. The head of `xray_render.py` lists
all settings. A mover is moved with `L.offset[L.group('Mover3')] = (0, 0, 128)`.

## Things that cost time once
- Blender's exit code is 0 even when a script fails. `xray.py` ends with 1; your own script should too.
- **Keep GPU objects on something that lives.** A framebuffer holds no reference to its depth texture. Python threw it
  away, and every wall shone through every other without any error message.
- A light in a map file may carry no state frame, for example after the map was edited again. A reader that takes the
  flag for "this is an actor" loses those lights, and the level turns dark.
- Smooth moves: put the camera on a curve through a few keys with zero speed at both ends, and look at a still of every
  key first. When the camera passes through a wall, the picture jumps from inside to outside; cut there or fade.
- Render a long film in parts and to temporary names; `X.Video` already renames the file when it is complete.
