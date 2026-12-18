# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
r"""Blender script: fly a camera along a shot file (tools\shotfile.py) over a map exported with tools\unrealizer.py.

  blender -b --factory-startup -P tools\shot_camera.py -- SHOT.shot.json --scene MAP.gltf --out DIR
          [--frames 0,120,240 | --every 60 | --video] [--res 1280x720] [--ambient 1.5] [--blend file.blend]

Stills are written as DIR\<shot>_<frame>.png, --video renders the whole shot to DIR\<shot>.mp4 (Eevee, the shot's
fps). --blend saves the scene with the animated camera for work by hand. Without --scene only the camera is made
(add it to your own scene with --blend).

Coordinates: Unrealizer's glTF uses 1 uu = 0.01 m and, once imported, Blender position = (X, -Y, Z) * 0.01 of the
game's (X, Y, Z); the camera uses the same mapping, so it lines up with the exported map. The game's FOV is the
horizontal angle (sensor fit HORIZONTAL); roll is applied about the view axis.
"""
import argparse, json, math, os, sys
import bpy, mathutils

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shotfile  # noqa: E402

S = 0.01  # Unrealizer glTF scale: metres per Unreal unit


def ue_to_blender(v):
    return mathutils.Vector((v[0] * S, -v[1] * S, v[2] * S))


def place(cam, f):
    p, at = ue_to_blender(f['p']), ue_to_blender(f['at'])
    q = (at - p).to_track_quat('-Z', 'Y')
    roll = math.radians(f.get('roll', 0.0))
    if roll:
        q = q @ mathutils.Quaternion((0, 0, 1), -roll)  # UE roll turns the picture clockwise; mirrored axes flip it
    cam.location = p
    cam.rotation_mode = 'QUATERNION'
    cam.rotation_quaternion = q
    cam.data.angle_x = math.radians(max(1.0, min(170.0, f.get('fov', 90.0))))


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    ap = argparse.ArgumentParser(prog='shot_camera.py')
    ap.add_argument('shot')
    ap.add_argument('--scene')
    ap.add_argument('--out', default='.')
    ap.add_argument('--frames')
    ap.add_argument('--every', type=int)
    ap.add_argument('--video', action='store_true')
    ap.add_argument('--res', default='1280x720')
    ap.add_argument('--blend')
    ap.add_argument('--ambient', type=float, default=1.5, help='world light strength (0 = only the map lights)')
    a = ap.parse_args(argv)
    shot = shotfile.load(a.shot)
    name = shot.get('name') or os.path.basename(a.shot).split('.')[0]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    if a.scene:
        bpy.ops.import_scene.gltf(filepath=a.scene)
    cam = bpy.data.objects.new('ShotCamera', bpy.data.cameras.new('ShotCamera'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.sensor_fit = 'HORIZONTAL'
    cam.data.clip_start, cam.data.clip_end = 0.05, 2000.0
    fps = shot['fps']
    sc.render.fps = int(round(fps))
    sc.render.fps_base = sc.render.fps / fps
    frames = shot['frames']
    for i, f in enumerate(frames):
        place(cam, f)
        cam.keyframe_insert('location', frame=i)
        cam.keyframe_insert('rotation_quaternion', frame=i)
        cam.data.keyframe_insert('lens', frame=i)
    sc.frame_start, sc.frame_end = 0, len(frames) - 1
    if cam.animation_data and cam.animation_data.action:
        for fc in getattr(cam.animation_data.action, 'fcurves', []):
            for k in fc.keyframe_points:
                k.interpolation = 'LINEAR'

    w, h = (int(v) for v in a.res.lower().split('x'))
    sc.render.resolution_x, sc.render.resolution_y = w, h
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
    sc.render.engine = 'BLENDER_EEVEE' if 'BLENDER_EEVEE' in engines else 'BLENDER_EEVEE_NEXT'
    if sc.world is None:
        sc.world = bpy.data.worlds.new('w')
    sc.world.use_nodes = True  # soft ambient light, so interiors that the map's own lights barely reach are readable
    bg = sc.world.node_tree.nodes.get('Background')
    if bg:
        bg.inputs[0].default_value = (0.55, 0.55, 0.58, 1)
        bg.inputs[1].default_value = a.ambient
    if a.scene and not any(o.type == 'LIGHT' for o in sc.objects):
        sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
        sun.data.energy = 3
        sun.rotation_euler = (math.radians(50), 0, math.radians(30))
        sc.collection.objects.link(sun)
    os.makedirs(a.out, exist_ok=True)
    if a.blend:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(a.blend))
        print('SAVED', a.blend)
    if a.video:
        sc.render.image_settings.file_format = 'FFMPEG'
        sc.render.ffmpeg.format, sc.render.ffmpeg.codec = 'MPEG4', 'H264'
        sc.render.filepath = os.path.join(os.path.abspath(a.out), name + '.mp4')
        bpy.ops.render.render(animation=True)
        print('VIDEO', sc.render.filepath)
        return
    if a.frames:
        picks = [int(x) for x in a.frames.split(',')]
    elif a.every:
        picks = list(range(0, len(frames), a.every))
    else:
        picks = [0, len(frames) // 2, len(frames) - 1] if a.scene else []
    for i in picks:
        sc.frame_set(min(max(i, 0), len(frames) - 1))
        sc.render.filepath = os.path.join(os.path.abspath(a.out), f'{name}_{i:05d}.png')
        bpy.ops.render.render(write_still=True)
        print('STILL', sc.render.filepath)


main()
