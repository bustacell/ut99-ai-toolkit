<!-- Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync. -->
# From a map archive to a sightline comparison

## Find candidates

```
python tools/xray/xray_screen.py output/survey local-maps --rifles
```

Pass one or more local .unr files, ZIPs or folders. Each folder is scanned one level deep. Use trusted
UE1 packages (versions 60–69). No game launch, network access or texture packs are needed.
The output directory must be new. NumPy and Pillow are required.

Open index.csv first. Every map gets a row. A ZIP timestamp describes the member and can differ from its
publication date. Identical map bytes share a SHA-256 and one tile, even under different names. Two builds
with the same name can have different layouts. Keep the original ZIPs, readmes and provenance separately.
Review error rows, including any map over 128 MiB. The CSV contains local paths and belongs with the research.

Each sheet holds 36 numbered floor plans. The brightest surfaces are highest. White squares mark PlayerStart
exports, red dots mark Rifle or SniperRifle exports. Remove --rifles to include layouts without either weapon.
This is a screening aid. Overlapping floors, sky rooms and custom pickup classes need a second look in game.

## Compare two viewpoints

Use [X-ray](XRAY.md) to choose world coordinates. Start at eye height and specify one common target.
Save this example as scene.json beside your own map and adjust the coordinates to its geometry.

```json
{
  "map": "Example.unr", "fps": 24, "seconds": 6, "size": [1920,1080],
  "clip_z": 900, "sky_z": 2000, "target": [0,0,40],
  "rays": [
    {"name":"upper", "from":[900,250,460], "color":[1,0.18,0.06], "on":0, "fire":0.6,
     "travel":0.5, "ghost":0.8, "dim":3, "dim_to":0.5},
    {"name":"lower", "from":[-870,360,240], "color":[0.12,0.82,1], "on":3, "fire":3.5,
     "travel":0.8, "ghost":0.8, "dim":6, "dim_to":1}
  ],
  "camera": [
    {"t":0, "eye":[1600,-1800,1300], "look":[550,100,300], "fov":46},
    {"t":3, "eye":[350,-2200,1150], "look":[0,0,200], "fov":50},
    {"t":6, "eye":[-1450,-1800,900], "look":[-340,100,150], "fov":44}
  ]
}
```

```
python tools/xray/xray_sightline.py scene.json
python tools/xray/xray_sightline.py scene.json proof.png --at 0 1.8 3 5
python tools/xray/xray_sightline.py scene.json shot.mp4
```

The first command only needs NumPy. It prints each ray's first obstruction in Unreal coordinates or a clear
result. It checks both faces of solid world polygons, excluding portals, backdrops and non-solid surfaces.
Endpoints are open. Invisible blocking geometry still counts. The largest model is assumed to be the world.
Movers, player collision and mesh actors are outside this calculation. Verify decisive positions with the
engine's FastTrace and Trace. One blocked position says little about a player who steps sideways.

Drawing requires ModernGL with OpenGL 3.3, Pillow for sheets and FFmpeg with libx264 for movies.
Use a new output name. The camera interpolates eye, look and vertical field of view in degrees.
Times are seconds. The marker appears at on, the beam starts at fire and takes travel seconds.
After a hit the dashed continuation illustrates the intended path. Set ghost to zero to omit it.
At dim the beam fades toward dim_to. Colors are RGB values between zero and one.

The renderer clips above clip_z and drops triangles entirely above sky_z. Neither setting changes the
trace. Keep the relevant walls visible. For UHD use [3840,2160] at the default sampling. For smaller
frames try --ss 2 to draw twice the width and height before resolving. This takes roughly four times
the working image memory. Check the cutaway at several key times before rendering the full clip.

## Replace a locked picture

Redo titles and diagrams at delivery size, then composite them over scaled footage. Keep every cut on
the same frame. Render the picture as one constant-rate MP4, beginning at zero. Compare framing and
motion with the approved edit before reusing its mix.

```
python tools/remaster.py locked.mp4 picture-4k.mp4 release-4k.mp4
```

FFmpeg copies the new video, original audio, captions and millisecond chapters. This tool is for MP4s
with optional subtitles. It clears the subtitle track enable flag, so the viewer can opt in. Avoid it
for forced subtitles. FFprobe verifies frame timestamps, count, rate, track codecs and languages,
chapter titles and boundaries. It cannot detect a cut moved inside a shot. Check the audio sync and
read the captions across cuts. Follow [the finishing checks](FINISH-A-FILM.md) on the final encode.
