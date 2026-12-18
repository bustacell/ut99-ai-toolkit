# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Blender script: render one still of a glTF export (a character mid-run, or a map from above) to check it.

  blender -b --factory-startup -P tools\\gltf_preview.py -- FILE.gltf OUT.png character|map

Run by tools\\unrealizer.py --preview. Characters play the middle frame of a run animation if they have one; maps
are framed from above at an angle. Backfaces are culled so a map's sky box does not hide the level.
"""
import math, sys
import bpy, mathutils

argv = sys.argv[sys.argv.index('--') + 1:]
src, out, kind = argv[0], argv[1], argv[2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
sc = bpy.context.scene
for m in bpy.data.materials:
    m.use_backface_culling = True

if kind == 'character':
    acts = sorted(bpy.data.actions, key=lambda a: ('run' not in a.name.lower(), a.name))
    for ob in sc.objects:
        if ob.type == 'ARMATURE' and acts:
            ob.animation_data_create()
            ob.animation_data.action = acts[0]
            r = acts[0].frame_range
            sc.frame_set(int((r[0] + r[1]) / 2))
bpy.context.view_layer.update()

pts = [ob.matrix_world @ mathutils.Vector(c) for ob in sc.objects if ob.type == 'MESH' for c in ob.bound_box]
if not pts:
    raise SystemExit('nothing to render: the glTF has no meshes')
lo = mathutils.Vector([min(p[i] for p in pts) for i in range(3)])
hi = mathutils.Vector([max(p[i] for p in pts) for i in range(3)])
if kind == 'map':
    # frame where the geometry is dense (the level), not the few big faces of a far-away sky box: quantiles of
    # the vertices themselves (a UE1 level's whole BSP is one object, so object bounds would include the sky)
    verts = []
    for ob in sc.objects:
        if ob.type == 'MESH':
            mw, vs = ob.matrix_world, ob.data.vertices
            step = max(1, len(vs) // 20000)
            verts += [mw @ vs[i].co for i in range(0, len(vs), step)]
    axes = [sorted(p[i] for p in verts) for i in range(3)]
    q = lambda i, f: axes[i][int(f * (len(verts) - 1))]
    lo = mathutils.Vector([q(i, 0.1) for i in range(3)])
    hi = mathutils.Vector([q(i, 0.9) for i in range(3)])
mid, size = (lo + hi) / 2, max((hi - lo).length, 0.01)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam)
sc.camera = cam
if kind == 'character':
    cam.location = mid + mathutils.Vector((0.8, -2.2, 0.35)).normalized() * size * 1.3
    cam.data.lens = 50
else:
    # stand outside everything (a box around the whole map, such as a space or sky hull, then only shows its
    # culled back faces) and zoom in on the dense part
    full = max((mathutils.Vector([max(abs(p[i] - mid[i]) for p in pts) for i in range(3)])).length, size)
    dist = full * 1.05 + size * 0.2
    cam.location = mid + mathutils.Vector((0.9, -1.0, 1.1)).normalized() * dist
    cam.data.sensor_width = 36
    cam.data.lens = max(10.0, 18.0 * dist / (size * 0.62))
    cam.data.clip_start = dist * 0.001
    cam.data.clip_end = dist * 4
cam.rotation_euler = (mid - cam.location).to_track_quat('-Z', 'Y').to_euler()
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
sun.data.energy = 3
sun.rotation_euler = (math.radians(50), 0, math.radians(30))
sc.collection.objects.link(sun)
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (0.35, 0.37, 0.42, 1)
engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
sc.render.engine = 'BLENDER_EEVEE' if 'BLENDER_EEVEE' in engines else 'BLENDER_EEVEE_NEXT'
sc.render.resolution_x, sc.render.resolution_y = (800, 800) if kind == 'character' else (1280, 720)
sc.render.filepath = out
bpy.ops.render.render(write_still=True)
print('PREVIEW', out)
