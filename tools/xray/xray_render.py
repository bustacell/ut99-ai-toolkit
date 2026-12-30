# Shared file of the UT AI toolkits: one copy serves several games. Change it in the toolkit core, then sync.
"""Draws levels read by xray_level.py on the graphics card, inside Blender (background mode is enough).

Surfaces are only seen from their front, as in the game, so from outside every wall and ceiling that faces away is
open: you look into the rooms. Their backs show as a faint shell. The light is the map's own.

  import xray_render as X                         (in a script started with blender -b --factory-startup -P SCRIPT)
  level = X.Level('output/xray/CTF-Face.npz')
  R = X.Renderer(1920, 1080, samples=8)
  img = R.frame(lambda t: dict(cam=(eye, look, fov, roll), levels=[(level, dict(gain=2.8, ambient=.03))]), t, 1 / 60)
  X.save(img, 'still.png')

`frame` calls the shot function several times per picture, at slightly different times and sub-pixel positions: that is
the anti-aliasing and the motion blur. The picture must depend on nothing but t. A shot returns
  cam      (eye, look, horizontal fov[, roll])
  levels   [(Level, settings)]; settings, all optional:
             gain, ambient, gamma     brightness of the baked light, light added everywhere, exponent (smaller = lighter)
             shell                    (r, g, b, strength) of the backs; strength 0 = off
             sky                      True: look through the sky surfaces into the map's own sky room (one level only)
             fade, groupfade          brightness 0..1, for the level or {group: value}
             tint, grouptint          (r, g, b, amount) of one colour, for the level or {group: value}
             fog                      (r, g, b, distance)
             spot, spotc              (x, y, z, radius) and (r, g, b) of one extra lamp
  lines    [(batch, on_top)] from ribbons() and discs(): glowing marks
  bg, exposure, bloom, saturation, vignette, grain, near, far, gtime (time of moving textures; default t)
Level.origin moves a level; Level.offset[group] = (x, y, z[, (pivot x, y, z, angle)]) moves a door or lift;
Level.hide is a set of groups; Level.keep(mask) leaves out triangles; Level.group(NAME) finds a mover or 'sky room'.
"""
import json
import math
import os
import subprocess
import sys

import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xray_camera import halton, view                                                                 # noqa: E402

gpu.init()

VERT = '''
void main(){ vec3 p = pos;
  if (rot.w != 0.0) { float c=cos(rot.w), s=sin(rot.w); vec3 d=p-rot.xyz; p = rot.xyz + vec3(c*d.x - s*d.y, s*d.x + c*d.y, d.z); }
  p += off.xyz; wp = p; wn = nrm; tuv = uv; luvv = luv; fl = col; ex = extra; gl_Position = mvp * vec4(p, 1.0); }
'''
FRAG = '''
vec3 lin(vec3 c){ return pow(max(c, vec3(0.0)), vec3(2.2)); }
void main(){
  float bright = off.w; int flags = int(ex.x + 0.5); vec3 V = cam.xyz - wp; float dist = length(V); V /= max(dist, 1e-4); vec3 N = normalize(wn);
  float nv = dot(N, V); bool front = nv > 0.0 || (flags & 1) != 0;
  bool sky = (flags & 2) != 0; bool masked = (flags & 4) != 0; bool unlit = (flags & 8) != 0; bool transl = (flags & 16) != 0; bool modu = (flags & 32) != 0;
  vec4 c = texture(tex, tuv + ex.yz * misc.x);
  if (masked && c.a < 0.5) discard;
  if (int(misc.w + 0.5) == 2) {                    // the backs: a faint shell
    if (front || sky || transl) discard;
    float e = pow(1.0 - abs(nv), 3.0); vec3 g = shell.rgb * (0.10 + 0.9 * e) * shell.a + lin(c.rgb) * shell.a * 0.25;
    fragColor = vec4(g * bright, 1.0); return; }
  if (!front) discard;
  if (sky) { if (skyp.x < 0.5) discard; fragColor = vec4(texture(skyt, gl_FragCoord.xy / skyp.yz).rgb * bright, 1.0); return; }
  vec3 l;
  if (unlit) l = vec3(1.0);
  else if (luvv.x < -1.5) l = fl * light.x + light.y;
  else if (luvv.x < 0.0) l = vec3(light.y);
  else l = texture(lmap, luvv).rgb * light.x + light.y;
  vec3 o = pow(c.rgb * l * 1.216, vec3(light.z));  // the engine multiplies picture and light as they are, then brightens
  o = o / (1.0 + max(max(o.r, max(o.g, o.b)) - 0.9, 0.0) * 0.7);
  vec3 L = lin(o);
  if (transl) { fragColor = vec4(lin(pow(c.rgb, vec3(light.z / 0.62))) * bright * 0.9, 1.0); return; }
  if (modu) { fragColor = vec4(c.rgb * 2.0, 1.0); return; }
  if (spot.w > 0.0) { vec3 d = spot.xyz - wp; float r = length(d); float a = clamp(1.0 - r / spot.w, 0.0, 1.0); L += lin(c.rgb) * spotc.rgb * a * a * max(dot(N, d / max(r, 1.0)), 0.15); }
  if (tint.a > 0.0) L = mix(L, tint.rgb * (dot(L, vec3(0.3,0.6,0.1)) * 3.0 + 0.02), tint.a);
  if (fog.w > 0.0) L = mix(L, fog.rgb, 1.0 - exp(-max(dist - 500.0, 0.0) / fog.w));
  fragColor = vec4(L * bright, 1.0);
}
'''
QUAD = 'void main(){ q = pos*0.5+0.5; gl_Position = vec4(pos, 0.0, 1.0); }'
COPY = 'void main(){ o = texture(a, q) * k.x; }'
DOWN = '''void main(){ vec2 d = k.xy; vec3 s = texture(a, q).rgb*4.0; for(int i=0;i<4;i++){ vec2 e = vec2((i&1)*2-1, (i>>1)*2-1); s += texture(a, q + e*d).rgb*2.0; }
 s /= 12.0; if (k.z > 0.0) { float m = max(s.r, max(s.g, s.b)); s *= smoothstep(k.z, k.z*3.0, m); } o = vec4(s, 1.0); }'''
POST = '''
float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898,78.233)) + k2.w) * 43758.5453); }
void main(){ vec3 c = texture(a, q).rgb * k.x + (texture(b1, q).rgb*0.45 + texture(b2, q).rgb*0.3 + texture(b3, q).rgb*0.25) * k.y;
 c = (c*(2.51*c+0.03))/(c*(2.43*c+0.59)+0.14) * k2.x + c * (1.0 - k2.x);         // soft shoulder, mixed
 float l = dot(c, vec3(0.2126,0.7152,0.0722)); c = mix(vec3(l), c, k.z);
 vec2 v = q - 0.5; v.x *= 1.1; c *= 1.0 - k.w * smoothstep(0.25, 0.95, length(v) * 1.35);
 c = pow(clamp(c, 0.0, 1.0), vec3(1.0/2.2)); c += (h(gl_FragCoord.xy) - 0.5) * k2.y; o = vec4(c * k2.z, 1.0); }'''
# graphics cards only promise 128 bytes of quick values: the matrix and what changes per piece; the rest is a buffer
PIECE = 'off', 'rot', 'tint', 'misc'                                # off.w: brightness; misc: time, -, -, pass
SCENE = 'cam', 'light', 'shell', 'skyp', 'fog', 'spot', 'spotc'
NONE = (0., 0., 0., 0.)
SHELL = (.10, .16, .24, .10)


def level_shader():
    i = gpu.types.GPUStageInterfaceInfo('xray_level')
    for n in ('wp', 'wn'):
        i.smooth('VEC3', n)
    for n in ('tuv', 'luvv'):
        i.smooth('VEC2', n)
    i.flat('VEC3', 'fl')
    i.flat('VEC4', 'ex')
    s = gpu.types.GPUShaderCreateInfo()
    s.push_constant('MAT4', 'mvp')
    for n in PIECE:
        s.push_constant('VEC4', n)
    s.typedef_source('struct Scene { ' + ' '.join(f'vec4 {n};' for n in SCENE) + ' };')
    s.uniform_buf(0, 'Scene', 'scene')
    for k, n in enumerate(('tex', 'lmap', 'skyt')):
        s.sampler(k, 'FLOAT_2D', n)
    for k, (kind, n) in enumerate((('VEC3', 'pos'), ('VEC3', 'nrm'), ('VEC2', 'uv'), ('VEC2', 'luv'), ('VEC3', 'col'), ('VEC4', 'extra'))):
        s.vertex_in(k, kind, n)
    s.vertex_out(i)
    s.fragment_out(0, 'VEC4', 'fragColor')
    s.vertex_source(VERT)
    s.fragment_source(''.join(f'#define {n} scene.{n}\n' for n in SCENE) + FRAG)
    return gpu.shader.create_from_info(s)


def quad_shader(name, frag, consts, samplers):
    i, s = gpu.types.GPUStageInterfaceInfo('xray_' + name), gpu.types.GPUShaderCreateInfo()
    i.smooth('VEC2', 'q')
    for c in consts:
        s.push_constant('VEC4', c)
    for k, n in enumerate(samplers):
        s.sampler(k, 'FLOAT_2D', n)
    s.vertex_in(0, 'VEC2', 'pos')
    s.vertex_out(i)
    s.fragment_out(0, 'VEC4', 'o')
    s.vertex_source(QUAD)
    s.fragment_source(frag)
    return gpu.shader.create_from_info(s)


_shaders = {}


def shader(n):
    if n not in _shaders:
        _shaders[n] = {'level': level_shader, 'copy': lambda: quad_shader('copy', COPY, 'k', 'a'), 'down': lambda: quad_shader('down', DOWN, 'k', 'a'),
                       'post': lambda: quad_shader('post', POST, ('k', 'k2'), ('a', 'b1', 'b2', 'b3')),
                       'line': lambda: gpu.shader.from_builtin('SMOOTH_COLOR')}[n]()
    return _shaders[n]


def picture_texture(img, name):
    h, w = img.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True, float_buffer=False)
    im.colorspace_settings.name, im.alpha_mode = 'Non-Color', 'CHANNEL_PACKED'
    im.pixels.foreach_set((img.astype(np.float32) / 255).ravel())
    im.update()
    t = gpu.texture.from_image(im)
    for method, args in (('mipmap_mode', (True, True)), ('anisotropic_filter', (True,)), ('extend_mode', ('REPEAT',))):
        try:
            getattr(t, method)(*args)
        except (AttributeError, SystemError):                     # missing before 5.x; mipmap_mode is broken in 5.2
            pass
    return t


def light_texture(a):
    h, w = a.shape[:2]
    d = np.ones((h, w, 4), np.float32)
    d[..., :3] = a
    t = gpu.types.GPUTexture((w, h), format='RGBA16F', data=gpu.types.Buffer('FLOAT', w * h * 4, d.ravel()))
    t.filter_mode(True)
    return t


class Level:
    def __init__(self, npz, origin=(0, 0, 0)):
        z = np.load(npz)
        with open(os.path.splitext(npz)[0] + '.json', encoding='utf-8') as f:
            J = self.about = json.load(f)
        self.name, self.origin, self.offset, self.hide = J['name'], np.array(origin, float), {}, set()
        self.pos, self.zone, meta = z['pos'], z['zone'], z['meta'].copy()
        zones, T, flags = J['zones'], J['textures'], meta[:, 1]
        self.groups = [g.get('name') for g in J['groups']] + ['sky room']
        self.sky = next((a for a in J['actors'] if a['class'] == 'SkyZoneInfo' and 'Location' in a), None)
        sky_zone = np.array([i < len(zones) and zones[i].get('class') == 'SkyZoneInfo' for i in range(max(len(zones), self.zone.max() + 1))])
        meta[(meta[:, 2] == 0) & sky_zone[self.zone], 2] = len(self.groups) - 1
        self.meta = meta
        self.solid = (meta[:, 2] == 0) & (flags & 0x80 == 0)      # what the level's size is measured by

        def per_zone(key):
            return np.array([(zones[i] if i < len(zones) and zones[i] else J['level']).get(key, 1.) for i in range(len(sky_zone))])[self.zone]
        w, h, masked = (np.array([f(t) for t in T])[meta[:, 0]] for f in (lambda t: t['size'][0], lambda t: t['size'][1], lambda t: t['masked']))
        # two-sided, sky, masked, unlit, translucent, modulated
        kind = sum(((x != 0) * 2 ** i for i, x in enumerate((flags & 0x100, flags & 0x80, (flags & 2) | masked, flags & 0x400000, flags & 4, flags & 0x40))), 0)
        pan_u = np.where(flags & 0x200, per_zone('TexUPanSpeed') * 35 / w, 0)
        pan_v = np.where(flags & 0x400, per_zone('TexVPanSpeed') * 35 / h, 0)
        extra = np.repeat(np.stack([kind, pan_u, pan_v, 0 * pan_u], -1).astype(np.float32)[:, None], 3, 1)
        flat = np.repeat(z['flat'][:, None], 3, 1)
        self.light, self.tex = light_texture(z['atlas'].astype(np.float32)), [picture_texture(z[f'tex{i}'], f'{self.name}_{i}') for i in range(len(T))]
        # animated textures have no picture: fire and energy get a glow of their usual colour
        self.glow = {}
        for i, t in enumerate(T):
            for words, rgb in ((('fire', 'flame', 'torch', 'spark'), (2.2, .92, .22)), (('crystal', 'energy'), (.55, 2., 1.))):
                if t['flat'] and any(x in t['key'] for x in words):
                    self.glow.setdefault(i, (*rgb, .97))
        self.data = dict(pos=self.pos, nrm=z['nrm'], uv=z['uv'], luv=z['luv'], col=flat, extra=extra)
        self.keep(np.ones(len(meta), bool))

    def keep(self, which):
        """draw only these triangles (one bool each, see pos, zone and meta: texture, flags, group)"""
        flags, n = self.meta[:, 1], 4 * len(self.tex)
        layer = np.where(flags & 4, 2, np.where(flags & 0x40, 1, 0))
        key, self.batches = self.meta[:, 2] * n + self.meta[:, 0] * 4 + layer, []
        for k in np.unique(key[which]):
            m = which & (key == k)
            self.batches.append((int(k // n), int(k % n // 4), int(k % 4), batch_for_shader(
                shader('level'), 'TRIS', {name: d[m].reshape(-1, d.shape[-1]) for name, d in self.data.items()})))

    def actor(self, name):
        return next(a for a in self.about['actors'] if a['name'] == name)

    def group(self, name):
        return self.groups.index(name)


class Renderer:
    def __init__(self, w, h, samples=8):
        self.w, self.h, self.n = w, h, samples

        def target(w, h, depth=None, fmt='RGBA16F'):
            t = gpu.types.GPUTexture((w, h), format=fmt)
            t.filter_mode(True)
            return t, gpu.types.GPUFrameBuffer(color_slots=[t], **(dict(depth_slot=depth) if depth else {}))
        # keep it on self: a framebuffer holds no reference, and without one everything shines through everything
        depth = self.depth = gpu.types.GPUTexture((w, h), format='DEPTH_COMPONENT32F')
        self.scene, self.sky, self.sum, self.out = target(w, h, depth), target(w, h, depth), target(w, h), target(w, h, fmt='RGBA8')
        self.blur, a, b = [], w, h
        for _ in range(6):
            a, b = max(a // 2, 2), max(b // 2, 2)
            self.blur.append((*target(a, b), a, b))
            self.blur[-1][0].extend_mode('EXTEND')
        self.white, self.quads = light_texture(np.ones((2, 2, 3), np.float32)), {}

    def quad(self, name, textures, **consts):
        s = shader(name)
        if name not in self.quads:
            self.quads[name] = batch_for_shader(s, 'TRIS', {'pos': [(-1, -1), (3, -1), (-1, 3)]})
        s.bind()
        for n, t in textures.items():
            s.uniform_sampler(n, t)
        for n, v in consts.items():
            s.uniform_float(n, v)
        self.quads[name].draw(s)

    def level(self, L, mvp, eye, t, S, sky_room=False, sky=False):
        s, get, room = shader('level'), S.get, len(L.groups) - 1
        s.bind()
        shell = NONE if sky_room else get('shell', SHELL)
        values = dict(cam=(*eye, 1.), light=(get('gain', 2.8), get('ambient', .03), get('gamma', .52), 0), shell=shell, skyp=(float(sky), self.w, self.h, 0),
                         fog=NONE if sky_room else get('fog', NONE), spot=NONE if sky_room else get('spot', NONE), spotc=(*get('spotc', (0, 0, 0))[:3], 0))
        buf = gpu.types.GPUUniformBuf(gpu.types.Buffer('FLOAT', 4 * len(SCENE), [float(x) for n in SCENE for x in values[n]]))
        s.uniform_block('scene', buf)
        s.uniform_float('mvp', Matrix(mvp.tolist()))
        s.uniform_sampler('lmap', L.light)
        s.uniform_sampler('skyt', self.sky[0] if sky else self.white)
        origin = np.zeros(3) if sky_room else L.origin
        for layer, mode, blend in ((0, 1, 'NONE'), (1, 1, 'MULTIPLY'), (0, 2, 'ADDITIVE'), (2, 1, 'ADDITIVE')):
            if mode == 2 and shell[3] <= 0:
                continue
            gpu.state.blend_set(blend)
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.depth_mask_set(blend == 'NONE')
            s.uniform_float('misc', (t, 0, 0, float(mode)))
            for g, tex, at, batch in L.batches:
                if at != layer or (g == room) != sky_room or g in L.hide and not sky_room:
                    continue
                o = L.offset.get(g, (0, 0, 0))
                s.uniform_float('off', (*(origin + o[:3]), get('fade', 1.) * get('groupfade', {}).get(g, 1.)))
                s.uniform_float('rot', o[3] if len(o) > 3 else NONE)
                s.uniform_float('tint', L.glow.get(tex) or get('grouptint', {}).get(g, get('tint', NONE)))
                s.uniform_sampler('tex', L.tex[tex])
                batch.draw(s)
        gpu.state.blend_set('NONE')
        gpu.state.depth_mask_set(True)

    def frame(self, shot, t, dt=1 / 60, shutter=.5):
        """-> picture HxWx3 (uint8) at time t; dt: length of a frame; shutter: share of it that the lens is open"""
        aspect = self.w / self.h
        for i in range(self.n):
            S = shot(t + dt * shutter * ((i + .5) / self.n - .5))
            eye, look, fov, *roll = S['cam']
            shift = (halton(i + 1, 2) - .5) * 2 / self.w, (halton(i + 1, 3) - .5) * 2 / self.h
            M, axes = view(eye, look, fov, aspect, *roll[:1], near=S.get('near', 4.), far=S.get('far', 200000.), shift=shift)
            clock, with_sky = S.get('gtime', t), next(((L, s) for L, s in S['levels'] if s.get('sky') and L.sky), None)
            if with_sky:
                with self.sky[1].bind():
                    self.sky[1].clear(color=(0, 0, 0, 1), depth=1.)
                    at = with_sky[0].sky['Location']
                    self.level(with_sky[0], view(at, None, fov, aspect, near=2., shift=shift, axes=axes)[0], at, clock, with_sky[1], sky_room=True)
            with self.scene[1].bind():
                self.scene[1].clear(color=(*S.get('bg', (0, 0, 0)), 1), depth=1.)
                for L, s in S['levels']:
                    self.level(L, M, eye, clock, s, sky=bool(with_sky) and L is with_sky[0])
                if S.get('lines'):
                    gpu.state.blend_set('ADDITIVE')
                    gpu.state.depth_mask_set(False)
                    for batch, on_top in S['lines']:
                        gpu.state.depth_test_set('NONE' if on_top else 'LESS_EQUAL')
                        s = shader('line')
                        s.bind()
                        s.uniform_float('ModelViewProjectionMatrix', Matrix(M.tolist()))
                        batch.draw(s)
                    gpu.state.depth_mask_set(True)
            with self.sum[1].bind():
                if i == 0:
                    self.sum[1].clear(color=(0, 0, 0, 1))
                gpu.state.depth_test_set('NONE')
                gpu.state.blend_set('ADDITIVE_PREMULT')
                self.quad('copy', dict(a=self.scene[0]), k=(1 / self.n, 0, 0, 0))
                gpu.state.blend_set('NONE')
        source, px, get = self.sum[0], (1 / self.w, 1 / self.h), S.get
        for j, (tex, fb, a, b) in enumerate(self.blur):
            with fb.bind():
                self.quad('down', dict(a=source), k=(*px, 0. if j else .35, 0))
            source, px = tex, (1 / a, 1 / b)
        with self.out[1].bind():
            self.quad('post', dict(a=self.sum[0], b1=self.blur[2][0], b2=self.blur[3][0], b3=self.blur[5][0]),
                      k=(get('exposure', 1.), get('bloom', .5), get('saturation', 1.06), get('vignette', .3)),
                      k2=(.35, get('grain', .012), 1., float(int(t * 60) % 97)))
            buf = self.out[1].read_color(0, 0, self.w, self.h, 4, 0, 'UBYTE')
        return np.array(buf, dtype=np.uint8).reshape(self.h, self.w, 4)[::-1, :, :3]


def packed(a):
    """numbers for the graphics card, in plain row order: Blender copies the raw memory and ignores numpy's strides"""
    return np.ascontiguousarray(a, dtype=np.float32)


def ribbons(ends, colours, width, eye):
    """glowing strips that face the camera. ends (n, 2, 3), colours (n, 2, 4), width in game units (one or n)"""
    a, b = np.asarray(ends, float).transpose(1, 0, 2)
    c, d = np.asarray(colours, float).transpose(1, 0, 2)
    s = np.cross(b - a, np.asarray(eye) - (a + b) / 2)
    s = s / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-6) * np.reshape(width, (-1, 1)) / 2
    return batch_for_shader(shader('line'), 'TRIS', dict(pos=packed(np.stack([a - s, a + s, b + s, a - s, b + s, b - s], 1).reshape(-1, 3)),
                                                         color=packed(np.stack([c, c, d, c, d, d], 1).reshape(-1, 4))))


def discs(points, colours, radius, axes, n=20):
    """soft glowing discs that face the camera. colours (n, 4); axes: view(...)[1]"""
    angle = np.linspace(0, 2 * math.pi, n + 1)
    rim = np.cos(angle)[:, None] * axes[0] + np.sin(angle)[:, None] * axes[1]
    rings, P, C = ((0, 1.), (.18, .67), (.38, .36), (.62, .13), (.82, .03), (1., 0.)), [], []
    for p, c, q in zip(np.asarray(points, float), np.asarray(colours, float), np.broadcast_to(radius, len(points))):
        for (r0, a0), (r1, a1) in zip(rings, rings[1:]):
            g, h, k0, k1 = p + q * r0 * rim, p + q * r1 * rim, c * (1, 1, 1, a0), c * (1, 1, 1, a1)
            for i in range(n):
                P += [g[i], h[i], h[i + 1], g[i], h[i + 1], g[i + 1]]
                C += [k0, k1, k1, k0, k1, k0]
    return batch_for_shader(shader('line'), 'TRIS', dict(pos=np.array(P, np.float32), color=np.array(C, np.float32)))


RAW = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s']


def save(img, path):
    h, w = img.shape[:2]
    subprocess.run([*RAW, f'{w}x{h}', '-i', '-', '-frames:v', '1', '-update', '1', path], input=np.ascontiguousarray(img).tobytes(), check=True)


class Video:
    """writes to a temporary name and renames at the end, so an unfinished file is never taken for a finished one"""
    def __init__(self, path, w, h, fps=60, crf=14):
        self.path, self.part = path, '{0}.part{1}'.format(*os.path.splitext(path))
        bt709 = [x for k in ('colorspace', 'color_primaries', 'color_trc') for x in ('-' + k, 'bt709')]
        self.p = subprocess.Popen([*RAW, f'{w}x{h}', '-r', str(fps), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264',
                                   '-preset', 'veryfast', '-crf', str(crf), '-pix_fmt', 'yuv420p', *bt709, '-color_range', 'tv', self.part], stdin=subprocess.PIPE)

    def add(self, img):
        self.p.stdin.write(np.ascontiguousarray(img).tobytes())

    def close(self):
        self.p.stdin.close()
        if self.p.wait():
            raise RuntimeError('ffmpeg could not write ' + self.part)
        os.replace(self.part, self.path)
