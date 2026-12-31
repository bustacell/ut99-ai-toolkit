<!-- Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync. -->
# X-ray: a level from outside

For archive contact sheets, a comparison of two firing positions, a cutaway movie or a frame-matched
4K remaster, see [Sightlines](SIGHTLINES.md). Those tools work without Blender.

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

## Blueprint: a level that draws itself, glowing paths, marks
`tools/xray/xray_marks.py` adds what an explaining shot needs: the edges of the level, which can grow from the middle
outwards, a glowing path that draws itself, crosses and rings. For the blue look, tint the level and turn its light down.

```python
import numpy as np
import xray_marks as M
from xray_camera import view
E = M.outline(L.pos[L.solid])
MID = L.pos[L.solid].reshape(-1, 3).mean(0)               # or any place the picture should turn around
s = np.linspace(0, 2 * np.pi, 300)
WAY = MID + np.stack([4500 * np.cos(s), 900 * np.sin(2 * s), 1500 + 300 * np.sin(3 * s)], 1)
blue = dict(gain=1.1, ambient=.02, tint=(.10, .34, .95, 1), shell=(.10, .30, .75, .13))
kept = {}
def shot(t):
    eye, look = MID + (0, 300 * t - 13000, 9000), MID
    axes, now = view(eye, look, 46, 16 / 9)[1], round(t * 60)
    if now not in kept:                                 # once per picture, not once per sample
        kept.clear()
        kept[now] = [(M.edges(E, eye, 10, grown=M.wave(E, MID, t)), False), *M.path(WAY, (1.5, .42, .08), 40, eye, 0, t / 4),
                     *M.cross(WAY[200], 250, (3, .1, .1), eye, axes)]
    return dict(cam=(eye, look, 46), levels=[(L, blue)], lines=[x for x in kept[now] if x[0]], bg=(.003, .012, .04))
```

Give the path many points (every 10 to 50 units): the strip turns towards the camera at every point.

## Where was this picture taken?
`tools/xray/xray_spot.py` finds the camera of an old screenshot, so that today's game can show the same view: fly into the
menu picture of a map, or put 1999 beside today. It needs no Blender.

```
python tools\xray\xray_spot.py marks DM-Morpheus --picture output\spot\old.png          the glowing lamps, the menu picture
python tools\xray\xray_spot.py solve output\spot\points.json --out output\spot\old.shot.json --overlay output\spot\check.png
```

`points.json` says which lamp is where in the picture:

```json
{"map": "DM-Morpheus", "picture": "old.png",
 "points": [["Light277", 915, 155], ["Light280", 430, 105], ["Light13", 42, 280], ["Light356", 432, 383], ["Light340", 92, 494]]}
```

- **Lamps with a glow are the best marks:** their middle is easy to hit and their place is in the map file. Corners of walls
  work too (`[x, y, z]` instead of a name), but they are easily read off a few pixels wrong.
- **Start with five or six sure points, look at the overlay, add the lamps it shows** (yellow), solve again. Points at
  different distances count more than many on one wall.
- Don't know which lamp is which? Try the few possible orders; a wrong one misses by far more than the right one.
- **Trust "left out" and the units behind it, not "middle".** With points read off roughly the middle error still looks
  fine while the camera is 150 units off. The tool then says ROUGH.
- A map without glowing lamps: `marks MAP --all` lists items, player starts and flags. The maps of UT99 carry their menu
  picture, those of Unreal don't; there you bring your own screenshot.
- Menu pictures are often a piece cut from the side of a larger view. The film camera looks straight ahead, so it gets a
  wider field of view and the old picture lies somewhere in its frame: `picture_in_film` in the shot file.
- Checked in the running game: on DM-Morpheus, with 14 lamps, the old picture and the new one differ by about 1.5 pixels of
  the 256 the original has. Today's game is brighter than the old pictures; match the colours in the edit.

## Things that cost time once
- **Build lines once per picture.** `frame` calls the shot once per sample. Keeping the batches for one picture, as in
  the example above, saved a fifth of the time with a few thousand edges. What really hurts is a Python loop over the
  points of a path: work on whole arrays.
- **Numbers for the graphics card must lie in plain row order.** Blender copies the raw memory of a numpy array and
  ignores its strides, so an array made with `broadcast_to` or a transpose arrives scrambled (one path was glaring
  white from its first bend on, without any error). Pass everything through `X.packed`.
- **Not too many 4K renders at once.** Each one feeds its own FFmpeg. With 16 GB of memory three at a time worked; with
  more, FFmpeg ran out of memory and Python only said `OSError: [Errno 22] Invalid argument` while writing.
- Brighten a dark render with FFmpeg's `curves`, not `eq=gamma`: that turned the black areas grey.
- Blender's exit code is 0 even when a script fails. `xray.py` ends with 1; your own script should too.
- **Keep GPU objects on something that lives.** A framebuffer holds no reference to its depth texture. Python threw it
  away, and every wall shone through every other without any error message.
- A light in a map file may carry no state frame, for example after the map was edited again. A reader that takes the
  flag for "this is an actor" loses those lights, and the level turns dark.
- Smooth moves: put the camera on a curve through a few keys with zero speed at both ends, and look at a still of every
  key first. When the camera passes through a wall, the picture jumps from inside to outside; cut there or fade.
- Render a long film in parts and to temporary names; `X.Video` already renames the file when it is complete.
