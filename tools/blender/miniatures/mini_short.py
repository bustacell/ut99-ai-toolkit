r"""MINIATURES Short: one vertical (9:16) pull-back from the player figure past every model to the whole row (in Blender).

  blender -b <take.blend> -P mini_short.py -- [save=short.blend] [render=0] [out=FRAMES_DIR] [res=100] [samples=32]
                                             [phrase=2.8559] [lead=1.5] [hold=1.28] [glide=1.58]

<take.blend> is the gallery saved by the single take (`mini_take.py ... render=0 save=take.blend`), so the Short shows
exactly the film's models, lights and fixes. This script changes only its own copy: the figure waves at the camera,
two lights for it, floor and background fade into the same near-black (a tall picture shows far more floor), a new
camera. Writes WORK\short_timeline.json (key times, music offset, checks) for mini_shortfilm.py, which adds the type
and the music.

Timing: one model per musical phrase. The defaults fit "Foregone" (8-beat phrases of 2.8559 s at 168 bpm, drops at
45.68 s and 68.53 s): with nine models the first drop lands on the first model, the second on the last. Another song:
measure its phrase length and its drop and pass phrase= (and mini_shortfilm.py --music-at).
Checks, like the take: no surface crossed between frames, nothing closer than 6 % of the viewing distance, turn rate.
"""
import bpy, json, math, os, sys
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import WORK  # noqa: E402

O = dict(save='', render=0, out='', res=100, samples=32, lens=35.0, fstop=10.0, clear=1.2, turn=3.5,
         phrase=2.8559, lead=1.5, hold=1.28, glide=1.58, drop=45.68)
for a in sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []:
    k, v = a.split('=', 1)
    O[k] = type(O[k])(v)
FPS = 24
sc = bpy.context.scene
TL = json.load(open(os.path.join(WORK, 'take_timeline.json'), encoding='utf-8'))
NAMES = [m['key'] for m in TL['models']]
# per model: azimuth (deg, 0 = camera beyond the model on the row axis, negative = on its -y side) and elevation.
# Tall models are seen from lower down. Models not listed get the default.
VIEW = {'fractal': (-62, 30), 'stalwart': (-58, 40), 'codex': (-56, 38), 'hyperblast': (-56, 30), 'deck': (-56, 36),
        'phobos': (-56, 16), 'morpheus': (-58, 18), 'face': (-60, 18), 'lavagiant': (-56, 34)}
VIEW_DEFAULT = (-58, 32)
FILL_W, FILL_H = 0.95, 0.60                             # how much of the picture width / height a model may fill
# a ground plate or thin arms may leave the picture: what matters is the tower / the station
FILL = {'morpheus': (1.28, 0.72), 'phobos': (1.12, 0.68)}
ROW = (-14, 44)                                          # the last view: the row runs up the picture
HFOV_T = 18.0 * 9 / 16 / O['lens']                       # tan of the half angles: the sensor (36 mm) spans the height
VFOV_T = 18.0 / O['lens']

# ---------------------------------------------------------------- set dressing (this copy only)
pl = bpy.data.objects['Player']
YAW = -62.0
pl.rotation_euler = (0, 0, math.radians(YAW))
mod = pl.modifiers['UTAnim']
# a .blend that was copied or moved can't find its MeshCache any more (the path is relative): the figure then shows
# the first pose of the file, without any error
pc2 = bpy.path.abspath(mod.filepath)
if not os.path.exists(pc2):
    pc2 = os.path.join(WORK, 'cache', 'Player.pc2')
if not os.path.exists(pc2):
    raise SystemExit('SHORT stopped: the figure\'s animation cache is missing (Player.pc2 next to the .blend or in '
                     'WORK\\cache)')
mod.filepath = pc2
W0, WN = 343, 15                                         # UT sequence "Wave" of the Commando mesh: 15 frames at 15 fps
for f in range(1, 121):                                  # one key per frame: no easing between the poses
    mod.eval_frame = W0 + min(((f - 1) / FPS * 15) % WN, WN - 1.001)
    mod.keyframe_insert('eval_frame', frame=f)
shape = []
for f in (1, 13):
    sc.frame_set(f)
    me = pl.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    shape.append([v.co.copy() for v in me.vertices])
moved = max((a - b).length for a, b in zip(*shape))
print(f'SHORT wave moves up to {moved:.2f} m between frames 1 and 13')
if moved < 0.1:
    raise SystemExit('SHORT stopped: the figure does not move')
sc.frame_set(13)
dg = bpy.context.evaluated_depsgraph_get()


def spot(name, at, to, energy, color, angle, soft):
    l_ = bpy.data.lights.new(name, 'SPOT')
    l_.energy, l_.color, l_.spot_size, l_.spot_blend, l_.shadow_soft_size = energy, color, math.radians(angle), 0.6, soft
    l_.use_shadow = False
    o = bpy.data.objects.new(name, l_)
    sc.collection.objects.link(o)
    o.location = at
    o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat('-Z', 'Y').to_euler()


ev = pl.evaluated_get(dg)
pp = [ev.matrix_world @ v.co for v in ev.data.vertices[:-3]]   # the waving figure, without UT's 3 weapon vertices
PC = Vector((pl.location.x, pl.location.y, min(p.z for p in pp) + 0.9))
spot('ShortKey', PC + Vector((-0.6, -4.6, 2.6)), PC, 1300, (1.0, 0.88, 0.72), 34, 0.4)
spot('ShortRim', PC + Vector((2.2, 2.8, 2.6)), PC, 1100, (0.55, 0.72, 1.0), 34, 0.3)

# floor and background end in the same near-black: no grey band and no edge in a tall picture. The background keeps
# lighting the models as before, only what the camera sees directly changes.
DARK = (0.0010, 0.0012, 0.0020, 1)
nt = sc.world.node_tree
out = next(n for n in nt.nodes if n.type == 'OUTPUT_WORLD')
bg = next(n for n in nt.nodes if n.type == 'BACKGROUND')
lp, bg2, mx = nt.nodes.new('ShaderNodeLightPath'), nt.nodes.new('ShaderNodeBackground'), nt.nodes.new('ShaderNodeMixShader')
bg2.inputs['Color'].default_value = DARK
nt.links.new(lp.outputs['Is Camera Ray'], mx.inputs[0])
nt.links.new(bg.outputs[0], mx.inputs[1])
nt.links.new(bg2.outputs[0], mx.inputs[2])
nt.links.new(mx.outputs[0], out.inputs['Surface'])
row_hi = max((bpy.data.objects[n].matrix_world @ Vector(c)).x for n in NAMES for c in bpy.data.objects[n].bound_box)
nt = bpy.data.materials['Floor'].node_tree
out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
new = nt.nodes.new
geo, sep, clamp, sub, com, ln, mr = (new('ShaderNodeNewGeometry'), new('ShaderNodeSeparateXYZ'), new('ShaderNodeClamp'),
                                     new('ShaderNodeMath'), new('ShaderNodeCombineXYZ'), new('ShaderNodeVectorMath'),
                                     new('ShaderNodeMapRange'))
em, mx = new('ShaderNodeEmission'), new('ShaderNodeMixShader')
clamp.inputs['Min'].default_value, clamp.inputs['Max'].default_value = 0.0, round(row_hi, -1)
sub.operation, ln.operation = 'SUBTRACT', 'LENGTH'
mr.interpolation_type = 'SMOOTHSTEP'
mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = 220.0, 1100.0   # metres from the row
em.inputs['Color'].default_value = DARK
for a_, b_ in ((geo.outputs['Position'], sep.inputs[0]), (sep.outputs['X'], clamp.inputs['Value']),
               (sep.outputs['X'], sub.inputs[0]), (clamp.outputs[0], sub.inputs[1]), (sub.outputs[0], com.inputs['X']),
               (sep.outputs['Y'], com.inputs['Y']), (com.outputs[0], ln.inputs[0]),
               (ln.outputs['Value'], mr.inputs['Value']), (bsdf.outputs[0], mx.inputs[1]),
               (em.outputs[0], mx.inputs[2]), (mx.outputs[0], out.inputs['Surface'])):
    nt.links.new(a_, b_)
# from low cameras the far floor is a thin strip: also fade by viewing angle (Incoming.z = sine of the angle)
sep2, mr2, big = new('ShaderNodeSeparateXYZ'), new('ShaderNodeMapRange'), new('ShaderNodeMath')
mr2.interpolation_type = 'SMOOTHSTEP'
mr2.inputs['From Min'].default_value, mr2.inputs['From Max'].default_value = 0.0, 0.16
mr2.inputs['To Min'].default_value, mr2.inputs['To Max'].default_value = 1.0, 0.0
big.operation = 'MAXIMUM'
for a_, b_ in ((geo.outputs['Incoming'], sep2.inputs[0]), (sep2.outputs['Z'], mr2.inputs['Value']),
               (mr.outputs[0], big.inputs[0]), (mr2.outputs[0], big.inputs[1]), (big.outputs[0], mx.inputs[0])):
    nt.links.new(a_, b_)


# ---------------------------------------------------------------- key views
def corners(o):
    return [o.matrix_world @ Vector(c) for c in o.bound_box]


def direction(az, el):
    a, e = math.radians(az), math.radians(el)
    return Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e)))


def fit(pts, aim, d, fw, fh, down=0.12):
    """Distance at which pts fill at most fw / fh of the picture, and the aim point that puts them `down` lower
    (the name sits above the model)."""
    f = -d
    r = f.cross(Vector((0, 0, 1))).normalized()
    u = r.cross(f)
    lo, hi = 0.5, 20000.0
    for _ in range(60):
        m = (lo + hi) / 2
        cam = aim + d * m
        w = h = 0.0
        ok = True
        for p in pts:
            q = p - cam
            z = q.dot(f)
            if z < 0.5:
                ok = False
                break
            w = max(w, abs(q.dot(r)) / z / HFOV_T)
            h = max(h, abs(q.dot(u)) / z / VFOV_T)
        if ok and w <= fw and h <= fh:
            hi = m
        else:
            lo = m
    return hi, aim + u * (hi * VFOV_T * down * 2)


keys = []                                                # (key, aim, camera)
print('SHORT figure height', round(max(p.z for p in pp) - min(p.z for p in pp), 2))
pc = sum(pp, Vector()) / len(pp)
d = direction(YAW + 4, 6)
dist, aim = fit(pp, pc, d, 0.8, 0.50, 0.07)
keys.append(['player', aim, aim + d * dist])
for n in NAMES:
    pts = corners(bpy.data.objects[n])
    c = sum(pts, Vector()) / 8
    d = direction(*VIEW.get(n, VIEW_DEFAULT))
    dist, aim = fit(pts, c, d, *FILL.get(n, (FILL_W, FILL_H)))
    keys.append([n, aim, aim + d * dist])
allp = [p for n in NAMES for p in corners(bpy.data.objects[n])]
c = sum(allp, Vector()) / len(allp)
d = direction(*ROW)
dist, aim = fit(allp, c, d, 0.94, 0.62, 0.0)
keys.append(['row', aim, aim + d * dist])

# ---------------------------------------------------------------- timing: one model per phrase
P, LEAD = O['phrase'], O['lead'] * O['phrase']
T = [(0.0, LEAD - O['glide'])]
T += [(LEAD + i * P, LEAD + i * P + O['hold']) for i in range(len(NAMES))]
T.append((LEAD + len(NAMES) * P, LEAD + (len(NAMES) + 1.5) * P))
TOTAL = T[-1][1]
N = int(round(TOTAL * FPS))


def param(t):
    """Position on the key line: never quite still, eased between the keys (C1)."""
    knots = []
    for i, (a, b) in enumerate(T):
        e = 0.07
        knots += [(a, i - (e if i else 0)), (b, i + (e if i < len(T) - 1 else 0))]
    for (t0, s0), (t1, s1) in zip(knots, knots[1:]):
        if t <= t1 or (t1, s1) == knots[-1]:
            break
    x = max(0.0, min(1.0, (t - t0) / (t1 - t0)))
    j = knots.index((t0, s0))
    slope = []
    for q in (j, j + 1):                                 # the drift speed of the hold each end belongs to
        a, b = T[q // 2]
        slope.append((knots[2 * (q // 2) + 1][1] - knots[2 * (q // 2)][1]) / (b - a))
    h = t1 - t0
    return (s0 * (2 * x**3 - 3 * x**2 + 1) + slope[0] * h * (x**3 - 2 * x**2 + x)
            + s1 * (3 * x**2 - 2 * x**3) + slope[1] * h * (x**3 - x**2))


def catmull(vals, s):
    i = max(0, min(len(vals) - 2, int(math.floor(s))))
    x = s - i
    p0, p1, p2, p3 = (vals[max(0, min(len(vals) - 1, i + k))] for k in (-1, 0, 1, 2))
    m1, m2 = (p2 - p0) * 0.5, (p3 - p1) * 0.5
    return (p1 * (2 * x**3 - 3 * x**2 + 1) + m1 * (x**3 - 2 * x**2 + x) + p2 * (3 * x**2 - 2 * x**3)
            + m2 * (x**3 - x**2))


aims = [k[1] for k in keys]
offs = [k[2] - k[1] for k in keys]
ldist = [math.log(o_.length) for o_ in offs]
dirs = [o_.normalized() for o_ in offs]
pos, aimp = [], []
for f in range(N):
    s = param(f / FPS)
    # the aim moves with the size of the view: interpolating straight would race away from a small model
    i = max(0, min(len(keys) - 2, int(math.floor(s))))
    x = s - i
    ld = catmull(ldist, s)
    e0, e1 = math.exp(ldist[i]), math.exp(ldist[i + 1])
    w = x if abs(e1 - e0) < 0.02 * e0 else (math.exp(ldist[i] + (ldist[i + 1] - ldist[i]) * x) - e0) / (e1 - e0)
    a = aims[i].lerp(aims[i + 1], max(-0.1, min(1.1, w)))
    dv = Vector([catmull([q[k] for q in dirs], s) for k in range(3)]).normalized()
    aimp.append(a)
    pos.append(a + dv * math.exp(ld))


def smooth(v, sig):
    r = int(sig * 3)
    ker = [math.exp(-0.5 * (k / sig) ** 2) for k in range(-r, r + 1)]
    out_ = []
    for i in range(len(v)):
        acc, tot = Vector(), 0.0
        for k, g in zip(range(-r, r + 1), ker):
            j = i + k
            if j < 0:
                q = v[0] * 2 - v[min(-j, len(v) - 1)]
            elif j >= len(v):
                q = v[-1] * 2 - v[max(0, 2 * len(v) - 2 - j)]
            else:
                q = v[j]
            acc += q * g
            tot += g
        out_.append(acc / tot)
    return out_


# smooth the view direction and the log distance, not the raw position (the scale changes 500-fold)
aimp = smooth(aimp, 4)
off = [p - a for p, a in zip(pos, aimp)]
ld = smooth([Vector((math.log(o_.length), 0, 0)) for o_ in off], 4)
dv = smooth([o_.normalized() for o_ in off], 4)
pos = [a + v.normalized() * math.exp(l_.x) for a, v, l_ in zip(aimp, dv, ld)]

# ---------------------------------------------------------------- checks
dirs26 = [Vector((x, y, z)).normalized() for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) != (0, 0, 0)]
cross, near = [], []
for f in range(N):
    if f:
        seg = pos[f] - pos[f - 1]
        if seg.length > 1e-6 and sc.ray_cast(dg, pos[f - 1], seg.normalized(), distance=seg.length)[0]:
            cross.append(f + 1)
    lim = max(O['clear'], 0.06 * (pos[f] - aimp[f]).length)
    if any(sc.ray_cast(dg, pos[f], v, distance=lim)[0] for v in dirs26):
        near.append(f + 1)
quats = []
for p, a in zip(pos, aimp):
    q = (a - p).to_track_quat('-Z', 'Y')
    if quats and quats[-1].dot(q) < 0:
        q.negate()
    quats.append(q)
turn = [0.0] + [math.degrees(2 * math.acos(min(1.0, abs(x.dot(y))))) for x, y in zip(quats, quats[1:])]
print(f'SHORT {TOTAL:.2f} s, {N} frames; crossings {len(cross)} {cross[:8]}; too near {len(near)} {near[:8]}; '
      f'fastest turn {max(turn):.2f} deg/frame')
for (n, a, p), (t0, t1) in zip(keys, T):
    print('SHORT key', n, f'{t0:.2f}-{t1:.2f} s, distance {(p - a).length:.1f}')
bad = cross or near or max(turn) > O['turn']

# ---------------------------------------------------------------- camera
for o in [x for x in sc.objects if x.type == 'CAMERA']:
    bpy.data.objects.remove(o)
cd = bpy.data.cameras.new('ShortCam')
cam = bpy.data.objects.new('ShortCam', cd)
sc.collection.objects.link(cam)
sc.camera = cam
cd.lens, cd.sensor_fit, cd.sensor_height, cd.sensor_width = O['lens'], 'VERTICAL', 36.0, 36.0
cam.rotation_mode = 'QUATERNION'
cd.dof.use_dof = True
for f in range(N):
    fr = f + 1
    cam.location = pos[f]
    cam.rotation_quaternion = quats[f]
    dist = (aimp[f] - pos[f]).length
    # the near plane grows with the distance (the checks keep every surface beyond 6 % of it). A fixed near plane of
    # 0.45 m leaves about 1 m of depth precision at 2.7 km: a trim 0.2 m below a plinth top flashed through it.
    cd.clip_start = max(0.2, 0.03 * dist)
    cd.dof.focus_distance = max(0.5, dist)
    cd.dof.aperture_fstop = max(O['fstop'] / max(1.0, dist * 1.02), 0.002)
    cam.keyframe_insert('location', frame=fr)
    cam.keyframe_insert('rotation_quaternion', frame=fr)
    cd.keyframe_insert('clip_start', frame=fr)
    cd.dof.keyframe_insert('focus_distance', frame=fr)
    cd.dof.keyframe_insert('aperture_fstop', frame=fr)
cd.clip_end = 12000
sc.frame_start, sc.frame_end, sc.render.fps = 1, N, FPS
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1080, 1920, O['res']
sc.eevee.shadow_pool_size = '1024'
sc.eevee.taa_render_samples = O['samples']
sc.render.use_motion_blur = True
sc.render.motion_blur_shutter = 0.12
tl = dict(fps=FPS, frames=N, total=TOTAL, music_at=O['drop'] - LEAD,
          keys=[dict(key=k[0], t0=a, t1=b) for k, (a, b) in zip(keys, T)],
          check=dict(crossings=cross, too_near=near, max_turn=max(turn)))
json.dump(tl, open(os.path.join(WORK, 'short_timeline.json'), 'w', encoding='utf-8'), indent=1)
if O['save']:
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(O['save']))
if O['render']:
    if bad:
        raise SystemExit('SHORT stopped: the camera crosses or nears a surface, or turns too fast (see above)')
    if not O['out']:
        raise SystemExit('SHORT: render=1 needs out=FRAMES_DIR')
    sc.render.filepath = os.path.join(os.path.abspath(O['out']), '')
    sc.render.use_overwrite = False                      # resumable: run it again after a stop
    sc.render.use_placeholder = True
    bpy.ops.render.render(animation=True)
print('SHORT done')
