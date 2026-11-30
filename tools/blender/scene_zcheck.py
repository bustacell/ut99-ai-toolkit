r"""Look for z-fighting (flickering surfaces) in a Blender scene before a long render.

  blender -b scene.blend -P scene_zcheck.py -- [gap=0.01] [area=0.01] [step=24]      exit code 1 when something fights

or inside a scene script, after the camera is animated:

  import scene_zcheck
  scene_zcheck.report(bpy.context.scene, gap=0.05)                                    # returns the visible overlaps

Surfaces of all rendered mesh objects are compared in world space, also across objects (a model on its plinth), as
they are on the current frame. Only sides that the scene camera can look at on some frame (every `step`-th) count;
without a camera every side counts. Materials without backface culling show both sides, except on closed meshes,
whose inside is never seen. gap / area are in Blender units: choose the gap for the farthest view, because depth
precision gets worse with distance (and with a very small camera clip_start).

Not covered: moving objects on other frames, hair, curves, instances, and flicker with other causes (fine textures
that shimmer in the distance, noisy lights).
"""
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import zfight  # noqa: E402


def _closed(me):
    """Every edge has exactly two faces: the mesh has an inside."""
    if not me.polygons:
        return False
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get('edge_index', loops)
    return bool(np.all(np.bincount(loops, minlength=len(me.edges)) == 2))


def _flat_convex(v):
    n = zfight.newell(v)
    if n is None:
        return False
    if len(v) == 3:
        return True
    e = np.roll(v, -1, axis=0) - v
    size = np.abs(e).max()
    turn = np.cross(e, np.roll(e, -1, axis=0)) @ n
    return bool(np.abs((v - v[0]) @ n).max() < 1e-4 * size and turn.min() > -1e-6 * size * size)


def scene_polys(scene):
    """Polygons of all rendered meshes in world space, as zfight.find wants them."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.hide_render:
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        M = np.array(ev.matrix_world)
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get('co', co)
        co = co.reshape(-1, 3).astype(float) @ M[:3, :3].T + M[:3, 3]
        flip = -1.0 if np.linalg.det(M[:3, :3]) < 0 else 1.0
        closed = _closed(me)
        mats = [s.material for s in ev.material_slots]
        tris = {}
        for p in me.polygons:
            mat = mats[min(p.material_index, len(mats) - 1)] if mats else None
            idx = list(p.vertices)
            n = zfight.newell(co[idx])
            if n is None:
                continue
            base = dict(n=n * flip, surf=(ob.name, p.index), name=f'{ob.name} / {mat.name if mat else "no material"}',
                        two=not (closed or (mat and mat.use_backface_culling)),
                        opaque=not mat or getattr(mat, 'surface_render_method', 'DITHERED') != 'BLENDED')
            if _flat_convex(co[idx]):
                out.append(dict(base, v=co[idx]))
                continue
            if not tris:                                  # bent or concave faces: compare their triangles
                me.calc_loop_triangles()
                for t in me.loop_triangles:
                    tris.setdefault(t.polygon_index, []).append(list(t.vertices))
            for t in tris.get(p.index, ()):
                tn = zfight.newell(co[t])
                if tn is not None:
                    out.append(dict(base, v=co[t], n=tn * flip))
        ev.to_mesh_clear()
    return out


def camera_spots(scene, step=24):
    cam = scene.camera
    if not cam:
        return None
    now = scene.frame_current
    spots = []
    for f in sorted({*range(scene.frame_start, scene.frame_end + 1, max(1, step)), scene.frame_end}):
        scene.frame_set(f)
        spots.append(tuple(cam.matrix_world.translation))
    scene.frame_set(now)
    return spots


def report(scene, gap=0.01, area=0.01, step=24, limit=20):
    """Print the visible overlaps per pair of surfaces and return them."""
    eyes = camera_spots(scene, step)
    bpy.context.view_layer.update()
    polys = scene_polys(scene)
    hits = [h for h in zfight.find(polys, gap, area, eyes) if h['visible']]
    pairs = {}
    for h in hits:
        pairs.setdefault(tuple(sorted((h['a']['name'], h['b']['name']))), []).append(h)
    for (a, b), hs in sorted(pairs.items(), key=lambda kv: -sum(h['area'] for h in kv[1]))[:limit]:
        print(f'ZCHECK {a}  <->  {b}: {len(hs)} overlaps, {sum(h["area"] for h in hs):.2f} square units, '
              f'{min(h["gap"] for h in hs):.4f} apart, e.g. at {[round(float(c), 2) for c in hs[0]["at"]]}')
    if len(pairs) > limit:
        print(f'ZCHECK ... and {len(pairs) - limit} more pairs')
    print(f'ZCHECK {len(hits)} visible overlaps closer than {gap} in {len(polys)} polygons')
    return hits


if __name__ == '__main__':
    opts = dict(gap=0.01, area=0.01, step=24)
    for a in sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []:
        k, v = a.split('=', 1)
        opts[k] = type(opts[k])(v)
    try:
        code = 1 if report(bpy.context.scene, **opts) else 0
    except Exception:
        import traceback
        traceback.print_exc()
        code = 2                                          # a crashed check must not look like a clean scene
    sys.stdout.flush()
    sys.exit(code)
