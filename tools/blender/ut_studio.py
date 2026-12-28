r"""UT Studio: pictures and short clips of UT99 models without Blender and without a graphics card.

  python tools\blender\ut_studio.py X:\UT\System\UnrealShare.u NaliCow --list            sequences and skin slots
  python tools\blender\ut_studio.py X:\UT\System\UnrealShare.u NaliCow OUT.png --pose Breath:3 --turn 35
  python tools\blender\ut_studio.py X:\UT\System\Botpack.u Soldier OUT.mp4 --pose Taunt1 --spin --seconds 4
         --skin 0=X:\UT\Textures\Soldierskins.utx:Blkt1 --skin 1=...:Blkt2 --weapon X:\UT\System\Botpack.u:ASMD2hand
  options: --size 1920x1080  --samples 64  --fps 60  --tilt 12  --zoom 1.2  --hard (keep the edges: weapons, boxes;
           the barrels of the weapons are open, ut_studio_guns.py)
           --alpha (cut-out for a thumbnail, .png)  --back 203040

For thumbnails, title props, turntables and short films in a cloud session or on a small computer. OpenGL runs in
software there (Mesa llvmpipe). One figure on four cores of a 2.1 GHz Xeon: a 1080p picture in 4 seconds with start-up,
a 4K picture in 9, a 1080p clip at 0.8 seconds a frame. With it belong ut_studio_map.py (a map as the set),
ut_studio_fx.py (smoke, fire, beams, explosions), ut_studio_film.py (whole films in pieces), ut_studio_sound.py (their
sound), ut_studio_title.py (titles and fades) and ut_studio_guns.py (weapons with open barrels). Blender stays the tool
for showpieces that live from their light, crowds and everything that needs its editor: light doesn't bounce here, at
most 8 lamps cast shadows and reflections are coarse. Which one when: .claude/skills/blender-studio/SKILL.md.

How the picture is made: the scene is drawn many times (--samples), every time with the camera shifted by a part of a
pixel, the sun moved inside its disc, another direction of the sky as a second light, another point of the lens and
another moment of the exposure. The mean has smooth edges, soft shadows, soft light in corners, depth of field and
motion blur, all from shadow maps and one plain shader. Every frame of a clip uses the same shifts, so nothing shimmers.

What makes the models of 1999 look good up close:
- round=4 cuts every triangle into 16 on a curved surface that follows the normals; no more corners in a shoulder.
- material() reads bumps, dull and shiny parts and bare metal out of the painted skin.
- Masked textures come straight from the package with their real holes (ut_export.py).

In a script:
  stage = Stage(1920, 1080)
  cow = stage.add(Model.load(r'X:\UT\System\UnrealShare.u', 'NaliCow'))
  cow.pose('Walk', 4.5)
  rgb = stage.picture(orbit(cow, turn=30))               # or a function of 0..1, the moment within the exposure
A scene with two figures, a path and a moving camera: docs/examples/ut-studio/pasture.py.

Light: stage.sun, .top, .horizon, .ground (the sky) and stage.lamps = [Lamp(place, (r, g, b), reach, size)]. A Lamp
casts shadows, softer with its size; with aim=(x, y, z) and cone=30 it is a spotlight; a plain tuple (place, light, reach)
is cheaper and casts no shadow. The lit part of the floor lies under the figures; stage.pool = (x, y, radius) nails it down
for a shot in which they walk. actor.mirror = True lets a figure reflect the things around it, as one blurred picture from
its middle: good for armour, not for a mirror.

Units and axes: Unreal units, x is where a figure looks, y its left, z up (y is mirrored against the game, which counts
left-handed). Needs numpy, OpenCV and moderngl (pip install moderngl); clips need FFmpeg.
"""
import argparse
import collections
import functools
import math
import os
import shutil
import subprocess
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'mapatlas')]
import ut_export  # noqa: E402
from ut_mesh import Package, read_mesh  # noqa: E402

MASKED, TRANSLUCENT, HAND, UNLIT = 0x2, 0x4, 0x8, 0x400000                                    # PolyFlags of a face

VERTEX = '''#version 330
in vec3 p; in vec3 n; in vec2 uv, at;
uniform mat4 View, Place;
out vec3 P, N; out vec2 U, L;
invariant gl_Position;
void main() { vec4 w = Place * vec4(p, 1); P = w.xyz; N = mat3(Place) * n; U = uv; L = at;
              gl_Position = View * w; }'''

WINDOW = '''#version 330
in vec3 p; uniform mat4 View; void main() { gl_Position = View * vec4(p, 1); }'''

DEPTH = '''#version 330
in vec2 U; uniform sampler2D Skin; uniform int Holes;
void main() { if (Holes == 1 && texture(Skin, U).a < 0.5) discard; }'''

BEHIND = '''#version 330
uniform vec3 Back; uniform float Edge; uniform vec2 Size;
vec3 behind() { return Back * mix(1.25, Edge, smoothstep(0., .8, length(gl_FragCoord.xy / Size - vec2(.5, .55)))); }
'''

HEAVEN = '''
vec3 heaven(vec3 d) { return d.z > 0. ? mix(Horizon, Top, sqrt(d.z)) : mix(Horizon, Ground, min(-d.z * 4., 1.)); }'''

LAMP_SHADOW = '''
float lamp_cone(vec4 aim, vec3 l) {                      // a spotlight: full light in its middle, none at its rim
    float s = clamp((dot(-l, aim.xyz) - aim.w) / (1. - aim.w), 0., 1.);                       // l: to the lamp, length 1
    return aim.w < -1. ? 1. : s * s;
}
float lamp_depth(int row, vec3 d, float far) {           // six pictures side by side, one for each way out of a lamp
    vec3 a = abs(d); float m = max(a.x, max(a.y, a.z)); int side; vec2 q;
    if (m == a.x) { side = d.x > 0. ? 0 : 1; q = d.yz; }
    else if (m == a.y) { side = d.y > 0. ? 2 : 3; q = d.zx; }
    else { side = d.z > 0. ? 4 : 5; q = d.xy; }
    q = clamp(q / m * .5 + .5, 1. / LampSide.x, 1. - 1. / LampSide.x);
    float z = (far + NEAR) / (far - NEAR) - 2. * far * NEAR / ((far - NEAR) * max(m, NEAR));
    return texture(LampMap, vec3((vec2(side, row) + q) / vec2(6., LampSide.y), z * .5 + .5));
}
float lamp_free(int row, vec4 lamp, vec3 P, vec3 g) {    // the part of a lamp that a point sees
    vec3 d = P - lamp.xyz; float wide = length(d) * 2. / LampSide.x;
    d += g * (wide * 1.5 + .3);
    vec3 x = normalize(abs(d.z) < .9 * length(d) ? cross(d, vec3(0, 0, 1)) : cross(d, vec3(1, 0, 0)));
    vec3 y = normalize(cross(d, x));
    float a = 6.2832 * noise(gl_FragCoord.xy + Seed * 5.588), v = 0.;
    for (int i = 0; i < 4; i++) {
        v += lamp_depth(row, d + (x * cos(a) + y * sin(a)) * sqrt((float(i) + .5) / 4.) * wide * 1.5, lamp.w);
        a += 2.39996;
    }
    return v / 4.;
}'''.replace('NEAR', '1.')                               # nothing closer to a lamp than this casts a shadow

SURFACE = BEHIND + '''
in vec3 P, N; in vec2 U, L; out vec4 o;
uniform sampler2D Skin, Stuff, Light; uniform sampler2DShadow SunMap, SkyMap, SunFar, SkyFar, LampMap;
uniform samplerCube Surround;
uniform mat4 SunView, SkyView, SunFarView, SkyFarView; uniform float Texel, TexelFar;      // near: sharp, far: everything
uniform vec3 Eye, Sun, SunColour, Sky, SkyColour, Top, Horizon, Ground, Tint;
uniform vec4 Lamp[8], LampColour[8], LampAim[8]; uniform float LampHalf[8]; uniform int Lamps;
uniform int Holes, Glow, Floor; uniform float Bump, Far, Seed; uniform vec2 Middle;
uniform vec3 Ahead, Around; uniform float Focus, Apart; uniform vec2 LampSide;               // LampSide: pixels, rows
uniform int Two, Closed, Baked, Mirror, Quick, Dark;       // Dark: neither sun nor sky
const float PI = 3.14159265;
float noise(vec2 q) { return fract(52.9829189 * fract(dot(q, vec2(.06711056, .00583715)))); }
float lit(sampler2DShadow map, mat4 view, float texel, vec3 to, vec3 g, float wide) {        // -1 = not on this map
    vec3 s = (view * vec4(P + (g * 1.5 + to) * texel, 1)).xyz * .5 + .5;
    if (abs(s.x - .5) > .498 || abs(s.y - .5) > .498) return -1.;
    float a = 6.2832 * noise(gl_FragCoord.xy + Seed * 5.588), v = 0.;
    for (int i = 0; i < 4; i++) {
        vec2 d = vec2(cos(a), sin(a)) * sqrt((float(i) + .5) / 4.) * wide / float(textureSize(map, 0).x);
        v += texture(map, vec3(s.xy + d, min(s.z, 1.)));
        a += 2.39996;
    }
    return v / 4.;
}
float sunny(vec3 g) {
    float v = lit(SunMap, SunView, Texel, Sun, g, 3.);
    if (v < 0. && Two == 1) v = lit(SunFar, SunFarView, TexelFar, Sun, g, 2.);
    return v < 0. ? 1. : v;
}
float open_to_sky(vec3 g) {
    float v = lit(SkyMap, SkyView, Texel, Sky, g, 6.);
    if (v < 0. && Two == 1) v = lit(SkyFar, SkyFarView, TexelFar, Sky, g, 2.);
    return v < 0. ? 1. : v;
}
''' + LAMP_SHADOW + '''
float edge(float x) { x = clamp(1. - x, 0., 1.); return x * x * x * x * x; }             // more mirror at the rim
''' + HEAVEN + '''
vec3 gleam(vec3 n, vec3 v, vec3 l, float a, vec3 f0) {   // GGX highlight, times the cosine
    vec3 h = normalize(l + v); float nl = max(dot(n, l), 0.), nv = max(dot(n, v), .03), nh = max(dot(n, h), 0.);
    float d = nh * nh * (a * a - 1.) + 1., k = a * .5;
    float s = a * a / (PI * d * d) * .25 / ((nl * (1. - k) + k) * (nv * (1. - k) + k) + 1e-4);
    return (f0 + (1. - f0) * edge(dot(v, h))) * min(s, 30.) * nl;
}
void main() {                                            // out of focus: as soft as the exposures lie apart, no dots
    float soft = log2(max(Apart * abs(1. / Focus - 1. / max(dot(P - Eye, Ahead), 1.)), 1.));
    vec4 skin = texture(Skin, U, soft);
    if (Holes == 1 && texture(Skin, U).a < .5) discard;
    vec3 colour = skin.rgb * Tint;
    if (Glow > 0) { o = vec4(colour * 1.5, Glow == 1 ? 1. : max(max(colour.r, colour.g), colour.b)); return; }
    vec3 v = normalize(Eye - P), g = normalize(gl_FrontFacing ? N : -N);                      // or a leaf from behind
    g = normalize(g + v * max(.2 - dot(g, v), 0.));      // smooth normals can look past the rim: a black line there
    vec4 stuff = texture(Stuff, U, soft);                // bump x, bump y, roughness, metal
    vec3 px = dFdx(P), py = dFdy(P); vec2 ux = dFdx(U), uy = dFdy(U);
    vec3 a = cross(py, g), b = cross(g, px), t = a * ux.x + b * uy.x, s = a * ux.y + b * uy.y;
    vec2 q = (stuff.xy * 2. - 1.) * Bump;
    vec3 n = normalize(g + (t * q.x + s * q.y) * inversesqrt(max(max(dot(t, t), dot(s, s)), 1e-20)));
    float rough = max(stuff.z, .12), metal = stuff.w, al = rough * rough;
    vec3 f0 = mix(vec3(.04), colour * 1.2, metal), dull = colour * (1. - .9 * metal) / PI, c = vec3(0);
    float nl = max(dot(n, Sun), 0.);
    if (nl > 0. && Dark == 0) c += SunColour * sunny(g) * (dull * nl + gleam(n, v, Sun, al, f0));
    float open = Dark == 1 ? 1. : open_to_sky(g);        // in the mean: the part of the sky that nothing hides
    if (Quick == 1) c += (Top + Horizon) * .5 * (Closed == 1 ? open : 1.) * dull * PI * (.5 + .5 * n.z);
    else c += SkyColour * open * dull * max(dot(n, Sky), 0.) * 2. * PI;
    c += Ground * dull * PI * (.5 - .5 * n.z) * (Closed == 1 ? open : 1.);
    vec3 room = Baked == 1 ? texture(Light, L).rgb : Around * (.8 + .2 * n.z);                // light of the map's lamps
    c += room * dull;
    vec3 r = reflect(-v, n), f = f0 + (max(vec3(1. - rough), f0) - f0) * edge(dot(n, v));
    if (Mirror == 1) c += textureLod(Surround, r, rough * 6.).rgb * f;
    else c += (mix(heaven(r), (Top + Horizon + Ground) / 3., rough) * (Closed == 1 ? open : mix(.3, 1., open))
               + room * (.5 / PI)) * f;
    for (int i = 0; i < Lamps; i++) {
        vec3 l = Lamp[i].xyz - P; float d2 = dot(l, l), e = clamp(1. - d2 / (Lamp[i].w * Lamp[i].w), 0., 1.);
        l /= sqrt(d2);
        float free = e * e / (1. + d2 / (LampHalf[i] * LampHalf[i])) * lamp_cone(LampAim[i], l);
        if (free <= 0. || dot(n, l) <= 0.) continue;
        if (LampColour[i].w >= 0.) free *= lamp_free(int(LampColour[i].w), Lamp[i], P, g);
        c += LampColour[i].rgb * free * (dull * dot(n, l) + gleam(n, v, l, al, f0));
    }
    if (Floor == 1) c = mix(c, behind(), smoothstep(Far * .2, Far * .7, length(P.xy - Middle)));
    o = vec4(c, 1);
}'''

SCREEN = '#version 330\nout vec2 q; void main() { q = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);'\
         ' gl_Position = vec4(q * 2. - 1., 1, 1); }'
BACKDROP = BEHIND + '''
out vec4 o; uniform mat4 Unview; uniform vec3 Eye, Top, Horizon, Ground; uniform int Open;
''' + HEAVEN + '''
void main() {
    if (Open == 0) { o = vec4(behind(), 0); return; }
    vec4 far = Unview * vec4(gl_FragCoord.xy / Size * 2. - 1., 1, 1);
    o = vec4(heaven(normalize(far.xyz / far.w - Eye)), 0);
}'''
ADD = '#version 330\nout vec4 o; uniform sampler2D Layer; void main() { o = texelFetch(Layer, ivec2(gl_FragCoord.xy), 0); }'
GLOW = '''#version 330
in vec2 q; out vec4 o; uniform sampler2D Sum; uniform float Count, Wide;
void main() { vec3 c = vec3(0); float w = 0.;
    for (int i = 0; i < 45; i++) {                       // five sizes, each a soft 3 x 3 blur
        float l = max(float(i / 9 + 3) + Wide, 0.), k = (i % 3 == 1 ? 2. : 1.) * (i / 3 % 3 == 1 ? 2. : 1.);
        vec2 d = vec2(i % 3 - 1, i / 3 % 3 - 1) * exp2(l) / vec2(textureSize(Sum, 0));
        c += textureLod(Sum, q + d, l).rgb * k; w += k; }
    o = vec4(c / w / Count, 1); }'''
FINISH = '''#version 330
in vec2 q; out vec4 o; uniform sampler2D Sum, Glow; uniform float Count, Exposure, Bloom, Dim; uniform int Alpha;
void main() {
    vec4 s = texture(Sum, q) / Count; vec3 c = mix(s.rgb, texture(Glow, q).rgb, Bloom) * Exposure;
    float a = clamp(s.a, 1e-4, 1.);
    if (Alpha == 1) c = s.rgb * Exposure / a;
    c = c * (2.51 * c + .03) / (c * (2.43 * c + .59) + .14);                    // film curve
    c = mix(c * 12.92, 1.055 * pow(max(c, vec3(0)), vec3(1. / 2.4)) - .055, step(.0031308, c));
    float n = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715)))) - .5;
    o = vec4(clamp(c, 0., 1.) * Dim + n / 255., Alpha == 1 ? a : 1.);
}'''


# --- models --------------------------------------------------------------------------------------------------

def rotation(rot):
    """Unreal rotator (pitch, yaw, roll) -> matrix for row vectors"""
    p, y, r = (a * math.pi / 32768 for a in rot)
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(r), math.sin(r)
    roll = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    pitch = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    return roll @ pitch @ np.array([[cy, sy, 0], [-sy, cy, 0], [0, 0, 1]])


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def corner_normals(v, tris, weld, crease=None):
    """Normal of every corner of every triangle [T, 3, 3], smooth across the seams of the skin (weld: vertex -> point).
    crease: edges sharper than this many degrees stay edges; 0 = every triangle is flat."""
    p = v[tris]
    flat = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    at = weld[tris]
    if crease == 0:
        return np.repeat(unit(flat)[:, None], 3, 1)
    if crease is None:
        total = np.zeros((weld.max() + 1, 3))
        for k in range(3):
            np.add.at(total, at[:, k], flat)
        return unit(total[at])
    face, limit = unit(flat), math.cos(math.radians(crease))
    around = [[] for _ in range(weld.max() + 1)]
    for f, corners in enumerate(at):
        for c in corners:
            around[c].append(f)
    out = np.zeros((len(tris), 3, 3))
    for f, corners in enumerate(at):
        for k, c in enumerate(corners):
            near = np.array(around[c])
            out[f, k] = flat[near[face[near] @ face[f] > limit]].sum(0) if flat[f].any() else (0, 0, 1)
    return unit(out)


def curved(p, n, uv, cuts, strength=0.8):
    """Every triangle becomes cuts x cuts smaller ones on a curved patch (point-normal triangles, Vlachos 2001)."""
    a, b, c = p[:, 0], p[:, 1], p[:, 2]
    na, nb, nc = n[:, 0], n[:, 1], n[:, 2]

    def edge(p0, p1, n0):
        return (2 * p0 + p1 - ((p1 - p0) * n0).sum(1, keepdims=True) * n0) / 3
    ab, ac, ba, bc, ca, cb = (edge(a, b, na), edge(a, c, na), edge(b, a, nb), edge(b, c, nb), edge(c, a, nc),
                              edge(c, b, nc))
    e = (ab + ba + bc + cb + ca + ac) / 6
    mid = e + (e - (a + b + c) / 3) / 2
    grid = [(i, j) for i in range(cuts + 1) for j in range(cuts + 1 - i)]
    index = {g: k for k, g in enumerate(grid)}
    v, w = (np.array(grid).T / cuts)[:, None, :, None]
    u = 1 - v - w
    a, b, c, ab, ba, bc, cb, ca, ac, mid = (x[:, None] for x in (a, b, c, ab, ba, bc, cb, ca, ac, mid))
    bent = (a * u**3 + b * v**3 + c * w**3 + 6 * mid * u * v * w
            + 3 * (ab * u * u * v + ba * u * v * v + bc * v * v * w + cb * v * w * w + ca * u * w * w + ac * u * u * w))
    flat = a * u + b * v + c * w
    bent = flat + (bent - flat) * strength
    normal = unit(n[:, None, 0] * u + n[:, None, 1] * v + n[:, None, 2] * w)
    tex = uv[:, None, 0] * u + uv[:, None, 1] * v + uv[:, None, 2] * w
    t = [(index[i, j], index[i + 1, j], index[i, j + 1]) for i, j in grid if i + j < cuts]
    t += [(index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]) for i, j in grid if i + j < cuts - 1]
    t = np.array(t)
    return bent[:, t].reshape(-1, 3, 3), normal[:, t].reshape(-1, 3, 3), tex[:, t].reshape(-1, 3, 2)


def groups(p, size=128):
    """Sorts triangles [T, 3, 3] into groups of neighbours -> their order, and of every group the lowest and the highest
    corner, the first triangle and how many there are"""
    middle = p.mean(1) - p.min((0, 1))
    cell = (middle / max(middle.max(), 1e-9) * 1023).astype(int)
    code = sum(((cell >> bit & 1) @ (1, 2, 4)) << 3 * bit for bit in range(10))               # a path through the space
    order = np.argsort(code, kind='stable')
    p, first = p[order], np.arange(0, len(p), size)
    return (order, np.minimum.reduceat(p.min(1), first), np.maximum.reduceat(p.max(1), first), first,
            np.diff(np.append(first, len(p))))


def closed(rgba):
    """The nearest painted colour fills the holes, or their key colour would show as a rim."""
    hole = (rgba[:, :, 3] < 128).astype(np.uint8)
    if hole.all() or not hole.any():
        return rgba
    label = cv2.distanceTransformWithLabels(hole, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)[1]
    colours = np.zeros((label.max() + 1, 3), np.uint8)
    colours[label[hole == 0]] = rgba[hole == 0][:, :3]
    return np.dstack([colours[label], rgba[:, :, 3]])


def material(rgba, bump=0.7, metal=0.6, size=1024, tile=False):
    """Skin (uint8 RGBA) -> (the skin, its material: bump x, bump y, roughness, metal), both size x size uint8 RGBA.
    Painted light and dark become relief, colourless mid-bright parts become metal, bright parts shine more.
    tile: the picture repeats, so its opposite edges belong together"""
    if tile:                                             # work on a wider picture, then cut the rim off again
        rim = [max(n // 8, 1) for n in rgba.shape[:2]]
        wide = np.pad(rgba, [(n, n) for n in rim] + [(0, 0)], 'wrap')
        square = round(size * max(w / n for w, n in zip(wide.shape, rgba.shape[:2])))
        rows, columns = ((((np.arange(size) + 0.5) / size * n + r) / w * square).astype(int)
                         for n, r, w in zip(rgba.shape, rim, wide.shape))
        return tuple(page[rows][:, columns] for page in material(wide, bump, metal, square))
    big = cv2.resize(rgba, (size, size), interpolation=cv2.INTER_CUBIC)
    rgb = big[:, :, :3].astype(np.float32)
    hi, lo = rgb.max(2), rgb.min(2)
    grey = (rgb / 255).mean(2)
    k = size / 1024
    h = 0.55 * cv2.GaussianBlur(grey, (0, 0), 1.2 * k) + 0.45 * cv2.GaussianBlur(grey, (0, 0), 3 * k)
    dx, dy = (cv2.Sobel(h, cv2.CV_32F, x, 1 - x, ksize=3) * 2.6 * bump / max(k, 0.25) ** 0.5 for x in (1, 0))
    q = 1 / np.sqrt(1 + dx * dx + dy * dy)
    bare = np.clip((0.42 - (hi - lo) / np.maximum(hi, 24)) / 0.22, 0, 1) * np.clip((hi - 26) / 50, 0, 1) * metal
    bare = cv2.GaussianBlur(bare, (0, 0), 1.6 * k)
    local = np.clip((grey - cv2.GaussianBlur(grey, (0, 0), 14 * k)) * 2.2 + 0.5, 0, 1)
    rough = 0.75 - 0.37 * np.clip(0.25 + 0.55 * local + 0.5 * bare, 0, 1)
    out = np.dstack([-dx * q * 0.5 + 0.5, -dy * q * 0.5 + 0.5, rough, bare])
    return big, np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def load_picture(where, holes=True):
    """An image file or PACKAGE:NAME -> uint8 RGBA; palette entry 0 is the hole of a masked texture."""
    path, _, name = where.rpartition(':')
    if len(path) > 1 and os.path.isfile(path):
        pkg = ut_export.open_package(path)
        found = [e for _, n, e in ut_export.objects(pkg, ('texture',))
                 if name.lower() in (n.lower(), n.split('.')[-1].lower())]
        try:
            pictures = [t for t in (ut_export.read_texture(pkg, e) for e in found) if t]
        except ValueError as e:
            raise SystemExit(f'STUDIO: cannot read the texture {name} in {path}: {e}') from None
        if not pictures:
            raise SystemExit(f'STUDIO: no texture {name} in {path}')
        rgb, hole, _ = max(pictures, key=lambda t: t[0].size)
        return np.dstack([rgb, np.where(hole & holes, 0, 255).astype(np.uint8)])
    img = cv2.imdecode(np.fromfile(where, np.uint8), cv2.IMREAD_UNCHANGED) if os.path.isfile(where) else None
    if img is None:
        raise SystemExit(f'STUDIO: cannot read the picture {where}')
    img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img
    alpha = img[:, :, 3:] if img.shape[2] == 4 else np.full(img.shape[:2] + (1,), 255, np.uint8)
    return np.dstack([img[:, :, 2::-1], alpha])


class Model:
    """A mesh with its skins: frames [F, V, 3], tris [T, 3], uv [T, 3, 2], slot [T], flags [T], skins {slot: RGBA}"""

    def __init__(self, frames, tris, uv, slot=None, flags=None, skins=None, sequences=None, hand=None, name='',
                 round=4, crease=None, bump=0.7, metal=0.6, tile=False, detail=4, light_at=None, notes=None):
        """round, crease, bump, metal: see the head of this file. tile: the skins repeat (walls); detail: a skin is
        drawn at this many times its size, at most 1024. light_at: places on a picture of baked light [T, 3, 2].
        notes: {sequence: [(part of it 0..1, what the game does there)]}"""
        self.frames, self.tris, self.uv = np.asarray(frames, float), np.asarray(tris), np.asarray(uv, float)
        self.slot = np.zeros(len(tris), int) if slot is None else np.asarray(slot)
        self.flags = np.zeros(len(tris), int) if flags is None else np.asarray(flags)
        self.skins = {0: np.full((8, 8, 4), 190, np.uint8)} if skins is None else skins
        self.sequences, self.notes, self.hand, self.name = sequences or {}, notes or {}, hand, name
        self.round, self.crease, self.bump, self.metal, self.used = round, crease, bump, metal, np.unique(self.tris)
        self.tile, self.detail, self.light_at = tile, detail, light_at
        some = self.frames[np.linspace(0, len(self.frames) - 1, 6).astype(int)]
        points = np.round(some.transpose(1, 0, 2).reshape(self.frames.shape[1], -1) * 8).astype(int)
        self.weld = np.unique(points, axis=0, return_inverse=True)[1].ravel()                 # one point, many vertices
        lo, hi = (np.median(x, 0) for x in (self.frames[:, self.used].min(1), self.frames[:, self.used].max(1)))
        self.middle, self.half = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2            # in most poses

    @classmethod
    def load(cls, path, name, skins=None, **kw):
        """A mesh out of a package. skins: {slot: file or PACKAGE:NAME}; the other slots use the mesh's own textures
        when they are in the same package."""
        pkg = Package(path)
        try:
            m = read_mesh(pkg, name)
        except KeyError:
            raise SystemExit(f'STUDIO: no mesh {name} in {path}') from None
        info = m['info']
        turn = rotation(info['rot_origin']) * (1, -1, 1)                                      # left- to right-handed
        slot, flags = m['mat_tex'][m['face_mat']], m['mat_flags'][m['face_mat']]
        keep = (flags & HAND) == 0
        uv = m['wedge_uv'] * (1, -1) + (0, 1)            # back to the picture's own direction: down
        out = cls(m['frames'] @ turn, m['wedge_v'][m['faces']][keep][:, ::-1], uv[m['faces']][keep][:, ::-1],
                  slot[keep], flags[keep], {}, {s[0]: s[2:] for s in info['seqs']},
                  (0, 1, 2) if info['special_verts'] >= 3 else None, name, notes=info['notes'], **kw)
        for s in map(int, np.unique(out.slot)):
            own = info['textures'][s] if 0 <= s < len(info['textures']) else None
            if skins and s in skins:
                out.skins[s] = load_picture(skins[s])
                continue
            try:
                out.skins[s] = load_picture(f'{path}:{own}')
            except SystemExit:
                n = int((out.slot == s).sum())
                print(f'  {name}: slot {s} has no skin here, {n} of {len(out.slot)} faces stay grey '
                      f'(--skin {s}=PACKAGE:NAME)')
                out.skins[s] = np.full((8, 8, 4), (150, 150, 155, 255), np.uint8)
        return out

    def low(self, sequence):
        """Height of the lowest point in a sequence. On the floor, the feet of a run neither sink in nor float."""
        start, count, _ = self.sequences[sequence]
        return float(self.frames[start:start + count][:, self.used, 2].min())

    def stride(self, sequence):
        """How far a figure must move per frame of a walk or run (looped) so that its feet slide least: the speed at
        which the points on the ground go backwards, every step with one vote."""
        start, count, _ = self.sequences[sequence]
        v = self.frames[start:start + count][:, self.used]
        then, low = np.roll(v, -1, 0), v[:, :, 2].min()
        back = (v - then)[:, :, 0]
        ground = low + 0.015 * (v[:, :, 2].max() - low)
        down = (np.maximum(v[:, :, 2], then[:, :, 2]) < ground) & (back > 0)
        steps = [b[d].mean() for b, d in zip(back, down) if d.any()]
        return float(np.mean(steps)) if steps else 0.0

    def landings(self, sequence, rate, seconds, frame=0.0, marks=None):
        """Seconds at which a foot lands while pose(sequence, frame + t * rate) runs for so many seconds: the moments
        that the game marks in its animations, or marks, the frames at which you see it on a contact sheet. For the sound
        of the steps (ut_studio_sound.steps)"""
        _, count, _ = self.sequences[sequence]
        marks = marks or [at * count for at, what in self.notes.get(sequence, ()) if 'step' in what.lower()]
        if not marks:
            raise SystemExit(f'STUDIO: the game marks no steps in {sequence} of {self.name}: give the frames as marks=')
        rounds = range(math.floor(frame / count) - 1, math.ceil((frame + seconds * rate) / count) + 1)
        times = sorted((k * count + m - frame) / rate for k in rounds for m in marks)
        return [t for t in times if 0 <= t < seconds]


class Actor:
    """A model in the scene. place: 4 x 4 matrix (move()); pose() picks the moment of the animation. mirror: True lets
    it reflect the things around it (one more picture of the scene in six directions); what it holds does the same."""

    def __init__(self, stage, model, place=None, holder=None):
        self.stage, self.model, self.holder = stage, model, holder
        self.place = np.eye(4) if place is None else np.asarray(place, float)
        self.parts, self.groups, self.hidden, self.tint = None, None, False, (1.0, 1.0, 1.0)
        self.mirror, self.baked = False, None            # baked: a texture of light for the places model.light_at
        self.one_sided = False                           # True: cameras look through its faces from behind (a map)
        self.show(model.frames[0])

    def pose(self, sequence, frame=0.0, loop=True):
        """Frame counts from the start of the sequence; parts of a frame lie between two frames."""
        if sequence not in self.model.sequences:
            raise SystemExit(f'STUDIO: {self.model.name} has no sequence {sequence}')
        start, count, _ = self.model.sequences[sequence]
        frame = frame % count if loop else min(max(frame, 0), count - 1)
        a = int(frame)
        b = (a + 1) % count if loop else min(a + 1, count - 1)
        f = self.model.frames
        self.show(f[start + a] * (1 - frame + a) + f[start + b] * (frame - a))
        return self

    def show(self, vertices):
        """Any shape of the model's own vertices."""
        m, self.vertices = self.model, vertices
        normal = corner_normals(vertices, m.tris, m.weld, m.crease)
        p, uv, slot, flags = vertices[m.tris], m.uv, m.slot, m.flags
        if m.round > 1:
            p, normal, uv = curved(p, normal, uv, m.round)
            slot, flags = np.repeat(slot, m.round ** 2), np.repeat(flags, m.round ** 2)
        self.stage.fill(self, np.concatenate([p, normal, uv], 2).astype('f4'), slot, flags)

    def grip(self):
        """Where a weapon belongs: the triangle in the hand of every player model gives direction, up and point."""
        a, b, c = self.vertices[list(self.model.hand)]
        x = unit(b - a)
        z = a - c
        z = unit(z - x * (z @ x))
        out = np.eye(4)
        out[:3, :3] = np.stack([x, np.cross(z, x), z], 1)
        out[:3, 3] = (a + c) / 2
        return out

    def hold(self, model):
        """Puts a weapon (the meshes named ...hand) into the hand; it follows every pose."""
        if self.model.hand is None:
            raise SystemExit(f'STUDIO: {self.model.name} has no hand')
        return self.stage.add(model, holder=self)

    def muzzle(self):
        """Front end of a weapon in a hand -> (place, direction): where shots, rockets and flashes start"""
        v, m = self.vertices[self.model.used], self.where()
        front = v[v[:, 0] > v[:, 0].max() - 0.04 * np.ptp(v[:, 0])]
        tip = (front.min(0) + front.max(0)) / 2
        return m[:3, :3] @ tip + m[:3, 3], unit(m[:3, 0])

    def where(self):
        return self.place if self.holder is None else self.holder.where() @ self.holder.grip() @ self.place

    def carried_by(self, other):
        return self is other or (self.holder is not None and self.holder.carried_by(other))

    def bounds(self):
        m = self.where()
        v = self.vertices[self.model.used] @ m[:3, :3].T + m[:3, 3]
        return v.min(0), v.max(0)

    def settle(self):
        """Place and boxes in this exposure: one box around a figure, one around every group of a map"""
        self.at, self.box = self.where(), self.bounds()
        self.boxes = self.box[0][None], self.box[1][None]
        if self.groups:
            lo, hi = self.groups[:2]
            m, half = (lo + hi) / 2 @ self.at[:3, :3].T + self.at[:3, 3], (hi - lo) / 2 @ np.abs(self.at[:3, :3]).T
            self.boxes = m - half, m + half


def move(x=0.0, y=0.0, z=0.0, turn=0.0, size=1.0):
    """Place matrix: turned about z by degrees, scaled, then moved."""
    c, s = math.cos(math.radians(turn)) * size, math.sin(math.radians(turn)) * size
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, size, z], [0, 0, 0, 1.0]])


# --- camera and stage ----------------------------------------------------------------------------------------

LAMPS = 8


class Lamp(collections.namedtuple('Lamp', 'at light reach size shadow half aim cone',
                                  defaults=(3.0, True, 50.0, None, 45.0))):
    """A lamp that casts shadows. at: place; light: (r, g, b), linear, any strength; reach: no light beyond it;
    size: radius of the glowing ball, larger = softer shadows; half: distance at which half of the light is left;
    aim: makes it a spotlight that shines this way (x, y, z) and ends cone degrees beside the middle of its light. A
    plain tuple (at, light, reach) casts no shadow."""

    @classmethod
    def of(cls, lamp):
        return lamp if isinstance(lamp, cls) else cls(*lamp, 0.0, False)

    def rim(self):
        """Way of a spotlight and cosine of its cone; -2 = a lamp that shines all around"""
        if self.aim is None:
            return (-2.0,) * 4
        return *unit(np.asarray(self.aim, float)), math.cos(math.radians(min(max(self.cone, 0.5), 180)))

    def part(self, way):
        """How much of its light a lamp sends this way, 0 to 1 (lamp_cone() in the shaders)"""
        *aim, edge = self.rim()
        return 1.0 if edge < -1 else max((float(unit(np.asarray(way, float)) @ aim) - edge) / (1 - edge), 0.0) ** 2


class Camera:
    """eye and at in Unreal units; fov: degrees across the picture; blur: radius of the lens (0 = all sharp), sharp at
    the distance focus (default: at); roll: degrees that the camera leans to its right"""

    def __init__(self, eye, at, fov=30.0, blur=0.0, focus=None, roll=0.0):
        self.eye, self.at, self.fov, self.blur = np.asarray(eye, float), np.asarray(at, float), fov, blur
        away = float(np.linalg.norm(self.at - self.eye))
        if not away > 1e-6:
            raise SystemExit(f'STUDIO: the camera must look at another place than its own, {self.eye.tolist()}')
        self.focus, self.roll = focus or away, math.radians(roll)

    def axes(self):
        """Where its right, its top and its lens point"""
        f = unit(self.at - self.eye)
        r = np.cross(f, (0, 0, 1.0))
        if r @ r < 1e-8:                                 # straight down or up: as seen by someone who stands at +x
            r = np.cross(f, (f[2], 0, 0))
        r = unit(r)
        u = np.cross(r, f)
        return r * math.cos(self.roll) - u * math.sin(self.roll), u * math.cos(self.roll) + r * math.sin(self.roll), f

    def matrix(self, aspect, shift, lens):
        r, u, f = self.axes()
        eye = self.eye + (r * lens[0] + u * lens[1]) * self.blur
        view = np.eye(4)
        view[:3, :3] = r, u, -f
        view[:3, 3] = -view[:3, :3] @ eye
        w = 1 / math.tan(math.radians(self.fov) / 2)
        proj = projection(w, w * aspect)
        proj[0, 2] = -shift[0] + w * lens[0] * self.blur / self.focus * -1
        proj[1, 2] = -shift[1] + w * aspect * lens[1] * self.blur / self.focus * -1
        return proj @ view, eye


NEAR, FAR = 2.0, 60000.0                                 # what the camera can see


def projection(across, down, near=NEAR, far=FAR):
    proj = np.zeros((4, 4))
    proj[0, 0], proj[1, 1], proj[3, 2] = across, down, -1
    proj[2, 2], proj[2, 3] = -(far + near) / (far - near), -2 * far * near / (far - near)
    return proj


def lamp_shapes(lamps):
    """What the shaders need besides place and light"""
    half, aim = np.ones(LAMPS, 'f4'), np.full((LAMPS, 4), -2, 'f4')
    for i, lamp in enumerate(map(Lamp.of, lamps)):
        half[i], aim[i] = lamp.half, lamp.rim()
    return dict(LampHalf=half.tobytes(), LampAim=aim.tobytes())


def lamp_sides(lo, hi, at, reach, rim=(-2.0,) * 4):
    """Which of the six pictures around a lamp can show something of these boxes [N, 3]? -> bool [N, 6]"""
    lo, hi = lo - at, hi - at
    near = np.linalg.norm(np.maximum(np.maximum(lo, -hi), 0), axis=1) < reach
    deep = np.stack([hi, -lo], 2).reshape(len(lo), 6)                                         # how far out on every side
    out = (deep > 0) & near[:, None]
    for k in (1, 2):
        across = (np.arange(6) // 2 + k) % 3
        out &= (lo[:, across] <= deep) & (hi[:, across] >= -deep)
    if rim[3] >= -1:                                     # a picture shows ways up to 54.8 degrees from its middle
        angle = np.arccos(np.clip(np.stack([rim[:3], np.negative(rim[:3])], 1).ravel(), -1, 1))
        out &= angle < math.acos(rim[3]) + math.radians(54.8)
    return out


def lamp_view(at, side, reach, near=1.0):
    """One of the six pictures around a lamp, laid out as lamp_depth() in the shader reads them"""
    axis, sign = side // 2, 1 - side % 2 * 2
    out = np.zeros((4, 4))
    out[0, (axis + 1) % 3] = out[1, (axis + 2) % 3] = 1
    out[2, axis], out[3, axis] = sign * (reach + near) / (reach - near), sign
    out[2, 3] = -2 * reach * near / (reach - near)
    shift = np.eye(4)
    shift[:3, 3] = -np.asarray(at, float)
    return out @ shift


def orbit(actors, turn=30.0, tilt=10.0, zoom=1.0, fov=26.0, blur=0.0, aspect=16 / 9, axis=None):
    """Camera around one or more actors, far enough to show them whole. turn 0 = they look into the lens.
    axis (x, y): they turn about this line and must stay in the picture all the way round."""
    actors = actors if isinstance(actors, (list, tuple)) else [actors]
    lo, hi = np.min([a.bounds()[0] for a in actors], 0), np.max([a.bounds()[1] for a in actors], 0)
    if axis is not None:
        reach = np.maximum(hi[:2] - axis, axis - lo[:2])
        lo[:2], hi[:2] = axis - reach, axis + reach
    at, half = (lo + hi) / 2, (hi - lo) / 2
    t, e = math.radians(turn), math.radians(min(max(tilt, -89.9), 89.9))                      # turn counts from above too
    d = np.array([math.cos(t) * math.cos(e), math.sin(t) * math.cos(e), math.sin(e)])
    wide = math.hypot(half[0], half[1])
    k = math.tan(math.radians(fov) / 2)
    away = max(half[2] / (k / aspect), wide / k) * 1.18 / zoom + wide * 0.6
    return Camera(at + d * away, at, fov, blur)


def spread(n, seed):
    """n evenly spread points of the unit square in random order"""
    i = np.arange(n)
    return np.stack([(i + 0.5) / n, i * 0.6180339887 % 1], 1)[np.random.default_rng(seed).permutation(n)]


def disc(p):
    r, a = np.sqrt(p[:, 0]), p[:, 1] * 2 * math.pi
    return np.stack([r * np.cos(a), r * np.sin(a)], 1)


def in_ball(n):
    """n points spread evenly over the surface of a ball of radius 1 (a lamp glows on its surface), in random order"""
    p = spread(n, 5)
    z, a = 1 - 2 * p[:, 0], p[:, 1] * 2 * math.pi
    return np.stack([np.sqrt(1 - z * z) * np.cos(a), np.sqrt(1 - z * z) * np.sin(a), z], 1)


def colour(c):
    """'8090ff' or (r, g, b) in 0..1 as seen on screen -> linear light"""
    if isinstance(c, str):
        c = [int(c.lstrip('#')[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


@functools.lru_cache(None)
def open_gl():
    """One context for all stages"""
    try:
        import moderngl
    except ImportError:
        raise SystemExit('STUDIO: moderngl is missing (pip install moderngl)') from None
    for how in ([dict(backend='egl')] if sys.platform.startswith('linux') else []) + [{}]:
        try:
            gl = moderngl.create_context(standalone=True, require=330, **how)
            gl.gc_mode = 'auto'
            gl.enable_direct(0x884F)                     # no seams between the six sides of a reflection
            return gl
        except Exception as e:                           # every backend has its own error types
            problem = e
    raise SystemExit(f'STUDIO: no OpenGL here ({problem}). On Linux: apt install libegl1 libgl1-mesa-dri')


class Stage:
    """Light, floor and backdrop. Change the attributes at any time."""

    def __init__(self, width, height, samples=64, shadow=2048):
        """samples: exposures per picture; shadow: pixels of a shadow map (1024 is faster and enough for clips)"""
        gl = open_gl()                                   # first: it says how to get moderngl when it is missing
        import moderngl as mg
        self.mg, self.gl, self.size, self.samples, self.shadow = mg, gl, (width, height), samples, shadow
        self.actors, self.exposure, self.bloom, self.shutter = [], 0.85, 0.06, 0.5
        self.sun, self.sun_colour, self.sun_size = (0.55, 0.65, 0.7), (6.0, 5.2, 4.2), 3.0         # size: degrees
        self.top, self.horizon, self.ground = (0.7, 0.85, 1.2), (0.55, 0.6, 0.75), (0.2, 0.17, 0.15)       # the sky
        self.back, self.edge = colour('2c3340'), 0.45                                    # backdrop, darker at the edge
        self.floor, self.floor_colour = 0.0, colour('40444c')                            # height (None = no floor)
        self.pool = None                                 # lit part of the floor: (x, y, radius); None = below the figures
        self.lamps = []                                  # up to 8: Lamp(...), or (place, (r, g, b), reach) = no shadow
        self.effects = []                                # smoke, fire, beams: ut_studio_fx.py
        self.sounds, self.room = [], None                # of this shot, and its hall: ut_studio_sound.py
        self.titles, self.fade = [], (0, 0)              # of this shot, seconds from and to black: ut_studio_title.py
        self.dim = 1.0                                   # 0 = black .. 1: the film tool sets it from fade
        self.dry = False                                 # nothing will be drawn (sound): a map skips its skins and light
        self.focus = None                                # (place, radius): sharp sun shadows here, coarse ones elsewhere
        self.closed = False                              # a map or room: the sky only lights what can see it
        self.open_sky = False                            # the backdrop is the sky (top, horizon, ground), not back
        self.windows = None                              # corners [T, 3, 3], counter-clockwise: the backdrop shows
                                                         # only through these
        self.around = None                               # function place -> light of a map's lamps there
        self.is_open = None                              # function place -> False inside the walls of a map
        self.depth, self.surface = (gl.program(VERTEX, f) for f in (DEPTH, SURFACE))
        self.window = gl.program(WINDOW, BACKDROP)
        self.backdrop, self.glow, self.finish, self.adding = (gl.program(SCREEN, f)
                                                              for f in (BACKDROP, GLOW, FINISH, ADD))
        self.maps = [self.shadow_map(shadow, shadow) for _ in range(2)]
        self.far_maps = self.lamp_map = self.layer = self.cube = self.painter = None          # made when needed
        self.sum = gl.texture((width, height), 4, dtype='f4')
        self.target = self.direct = gl.framebuffer([self.sum], gl.depth_renderbuffer((width, height)))
        self.soft = gl.texture((max(width // 4, 1), max(height // 4, 1)), 4, dtype='f2')
        self.soft_target = gl.framebuffer([self.soft])
        self.out = gl.framebuffer([gl.renderbuffer((width, height), 4)])
        self.test = gl.framebuffer([gl.renderbuffer((1, 1), 4)])
        self.sum.repeat_x = self.sum.repeat_y = self.soft.repeat_x = self.soft.repeat_y = False
        self.screen = {p: gl.vertex_array(p, []) for p in (self.backdrop, self.glow, self.finish, self.adding)}
        plain = np.array([[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]], 'f4')
        plain = np.c_[plain, np.zeros((6, 1)), np.tile((0, 0, 1.0), (6, 1)), plain]
        self.plane = gl.buffer(plain.astype('f4').tobytes())
        self.white = self.picture_texture(np.full((4, 4, 4), 255, np.uint8), True)
        self.dull = self.picture_texture(np.full((4, 4, 4), (128, 128, 230, 0), np.uint8), False)

    def shadow_map(self, width, height):
        t = self.gl.depth_texture((width, height))
        t.compare_func, t.repeat_x, t.repeat_y = '<=', False, False
        return t, self.gl.framebuffer(depth_attachment=t)

    def picture_texture(self, rgba, srgb, tile=False):
        h, w = rgba.shape[:2]
        t = self.gl.texture((w, h), 4, rgba.tobytes(), internal_format=0x8C43 if srgb else None)                  # sRGB
        t.build_mipmaps()
        t.filter = self.mg.LINEAR_MIPMAP_LINEAR, self.mg.LINEAR
        t.repeat_x = t.repeat_y = tile
        if tile:
            t.anisotropy = 8.0                           # floors seen at a flat angle stay sharp
        return t

    def add(self, model, place=None, holder=None):
        a = Actor(self, model, place, holder)
        self.actors.append(a)
        return a

    def fill(self, actor, corners, slot, flags):
        """Takes over new triangles of an actor, sorted by skin and kind of surface."""
        if actor.parts is None:
            m = actor.model
            kinds = np.stack([slot, flags & (MASKED | TRANSLUCENT | UNLIT)], 1)
            actor.order, actor.parts, at = [], [], 0
            actor.buffer = self.gl.buffer(reserve=corners.nbytes, dynamic=True)
            rows = np.unique(kinds, axis=0)              # what throws a full shadow first: drawn in one go
            for s, kind in rows[np.argsort((rows[:, 1] & (MASKED | TRANSLUCENT)) != 0, kind='stable')]:
                which = np.nonzero((kinds == (s, kind)).all(1))[0]
                skin = closed(m.skins[int(s)]) if kind & MASKED else m.skins[int(s)]
                pages = material(skin, m.bump, m.metal, min(1024, m.detail * max(skin.shape[:2])), m.tile)
                pages = self.picture_texture(pages[0], True, m.tile), self.picture_texture(pages[1], False, m.tile)
                actor.order.append(which)
                actor.parts.append((at * 3, len(which) * 3, int(kind), pages))
                at += len(which)
            actor.order = np.concatenate(actor.order)
            actor.solid = sum(n for _, n, kind, _ in actor.parts if not kind & (MASKED | TRANSLUCENT))
            layout = [(actor.buffer, '3f 3f 2f', 'p', 'n', 'uv')]
            if m.light_at is not None:
                actor.places = self.gl.buffer(np.asarray(m.light_at)[actor.order].astype('f4').tobytes())
                layout.append((actor.places, '2f', 'at'))
            actor.shape = self.gl.vertex_array(self.surface, layout)
            actor.shade = self.gl.vertex_array(self.depth, [(actor.buffer, '3f 12x 2f', 'p', 'uv')])
            if len(m.frames) == 1 and actor.solid > 1500:                                     # a map: groups of triangles
                order, *actor.groups = groups(corners[actor.order[:actor.solid // 3], :, :3])
                rows = self.gl.buffer((order[:, None] * 3 + (0, 1, 2)).astype('i4').tobytes())
                actor.grouped = self.gl.vertex_array(self.depth, [(actor.buffer, '3f 12x 2f', 'p', 'uv')], rows)
        else:
            actor.groups = None                          # they don't fit the new shape
        actor.buffer.write(corners[actor.order].tobytes())

    def draw(self, program, view, translucent=False, leave=None, only=None, camera=False):
        """All parts of all actors with one program. leave: this actor and what it holds stay out;
        only: {actor: numbers of the boxes that count (Actor.settle)}
        camera: seen by a camera, not by a lamp: walls have one side then"""
        put(program, View=view)
        for a in self.actors if only is None else only:
            if a.hidden or (leave is not None and a.carried_by(leave)):
                continue
            (self.gl.enable if camera and a.one_sided else self.gl.disable)(self.mg.CULL_FACE)
            put(program, Place=a.at)
            if program is self.surface:
                self.surroundings(a, leave is not None)
            elif a.solid and not translucent:
                put(program, Holes=0)
                if only is None or not a.groups:
                    a.shade.render(self.mg.TRIANGLES, a.solid, 0)
                else:
                    first, count = a.groups[2:]
                    for run in np.split(only[a], np.nonzero(np.diff(only[a]) > 1)[0] + 1):    # neighbours in one go
                        start = int(first[run[0]])
                        a.grouped.render(self.mg.TRIANGLES, (int(first[run[-1]] + count[run[-1]]) - start) * 3, start * 3)
            for first, count, kind, (skin, stuff) in a.parts:
                if bool(kind & TRANSLUCENT) != translucent or (program is self.depth and not kind & MASKED):
                    continue
                skin.use(0)
                put(program, Holes=int(bool(kind & MASKED)))
                if program is self.surface:
                    stuff.use(1)
                    put(program, Glow=2 if translucent else int(bool(kind & UNLIT)), Tint=a.tint)
                (a.shape if program is self.surface else a.shade).render(self.mg.TRIANGLES, count, first)
        self.gl.disable(self.mg.CULL_FACE)

    def surroundings(self, actor, capturing):
        """Baked light and reflections of one actor, for the surface program."""
        put(self.surface, Baked=int(actor.baked is not None), Around=(0, 0, 0))
        if actor.baked is not None:
            actor.baked.use(7)
        elif self.around is not None:
            put(self.surface, Around=self.around((actor.box[0] + actor.box[1]) / 2))
        shiny = actor
        while shiny is not None and not shiny.mirror:
            shiny = shiny.holder
        put(self.surface, Mirror=int(shiny is not None and not capturing))
        if shiny is not None and not capturing:
            shiny.reflection.use(8)

    def light_view(self, towards, centre, radius, middle=None, deep=None):
        """Shadow map of a ball. middle, deep: a larger ball that can throw shadows into it"""
        r = unit(np.cross(towards, (0, 0, 1.0) if abs(towards[2]) < 0.95 else (1.0, 0, 0)))
        out = np.eye(4)
        out[:3, :3] = np.stack([r, np.cross(r, towards) * -1, -np.asarray(towards)]) / radius
        out[:3, 3] = -out[:3, :3] @ centre
        if deep is not None:
            out[2, :3] = -np.asarray(towards) / deep
            out[2, 3] = -out[2, :3] @ middle
        return out

    def light_lamps(self, lamps, rows, shift=None):
        """Draws what every lamp sees, one row of six pictures for each of rows lamps with a shadow, and hands the
        lamps to the surface program. shift: moves each lamp inside its glowing ball -> what the bake needs"""
        side = max(self.shadow // 4, 256)
        data = np.zeros((2, LAMPS, 4), 'f4')
        if rows and (self.lamp_map is None or self.lamp_map[0].size[1] < rows * side):
            self.lamp_map = self.shadow_map(6 * side, rows * side)
        if rows:
            t, fbo = self.lamp_map
            fbo.viewport = (0, 0, *t.size)
            fbo.use()
            fbo.clear(depth=1.0)
            put(self.depth, Skin=0)
            seen = [a for a in self.actors if not a.hidden]
            lo, hi = (np.concatenate([np.zeros((0, 3))] + [a.boxes[k] for a in seen]) for k in (0, 1))
            ends = np.cumsum([0] + [len(a.boxes[0]) for a in seen])
        row = 0
        for i, lamp in enumerate(lamps):
            lamp = Lamp.of(lamp)
            at = np.asarray(lamp.at, float) + (0 if shift is None else shift[i] * lamp.size)
            data[0, i], data[1, i] = (*at, lamp.reach), (*lamp.light, row if lamp.shadow else -1)
            if not lamp.shadow:
                continue
            shown = lamp_sides(lo, hi, at, lamp.reach, lamp.rim())
            for side_ in range(6):
                only = {a: np.nonzero(shown[j:k, side_])[0] for a, j, k in zip(seen, ends, ends[1:])
                        if shown[j:k, side_].any()}
                if only:
                    fbo.viewport = (side_ * side, row * side, side, side)
                    fbo.use()
                    self.draw(self.depth, lamp_view(at, side_, lamp.reach), only=only)
            row += 1
        put(self.surface, Lamp=data[0].tobytes(), LampColour=data[1].tobytes(), **lamp_shapes(lamps))
        size = (side, self.lamp_map[0].size[1] / side) if self.lamp_map else (1, 1)
        put(self.surface, Lamps=len(lamps), LampSide=size)
        return data, size

    def reflect(self, actor, sides=128):
        """The scene without the actor, seen from its middle in six directions -> what it mirrors"""
        gl, mg = self.gl, self.mg
        if self.cube is None:
            colour_ = gl.texture((sides, sides), 4, dtype='f2')
            self.cube = colour_, gl.framebuffer([colour_], gl.depth_renderbuffer((sides, sides)))
        if getattr(actor, 'reflection', None) is None:
            actor.reflection = gl.texture_cube((sides, sides), 4, dtype='f2')
            actor.reflection.filter = mg.LINEAR_MIPMAP_LINEAR, mg.LINEAR
        eye, before = (actor.box[0] + actor.box[1]) / 2, self.target
        for program in (self.surface, self.backdrop, self.window):
            put(program, Size=(sides, sides))
        self.target = self.cube[1]
        put(self.surface, Eye=eye, Quick=1, Focus=1.0, Apart=0.0)
        for side, (ahead, up) in enumerate((((1, 0, 0), (0, -1, 0)), ((-1, 0, 0), (0, -1, 0)), ((0, 1, 0), (0, 0, 1)),
                                            ((0, -1, 0), (0, 0, -1)), ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, -1, 0)))):
            view = np.eye(4)
            view[:3, :3] = np.cross(ahead, up), up, -np.array(ahead, float)
            view[:3, 3] = -view[:3, :3] @ eye
            view = projection(1.0, 1.0) @ view
            gl.disable(mg.BLEND)
            self.write(colour=True, depth=True)
            self.target.clear(depth=1.0)
            self.draw(self.surface, view, leave=actor, camera=True)
            if self.floor is not None:
                self.draw_floor(view, self.spread)
            self.draw_backdrop(view, eye, True)
            gl.enable(mg.BLEND)
            gl.blend_func = mg.ONE, mg.ONE
            self.write(colour=True, depth=False)
            self.draw(self.surface, view, translucent=True, leave=actor, camera=True)
            actor.reflection.write(side, self.cube[0].read())
        actor.reflection.build_mipmaps()
        self.target = before
        put(self.surface, Quick=0)
        for program in (self.surface, self.backdrop, self.window):
            put(program, Size=self.size)

    def draw_backdrop(self, view, eye, sky):
        if self.windows is None:
            program, shape, count = self.backdrop, self.screen[self.backdrop], 3
        elif len(self.windows):                          # a hair-thin gap between two walls then stays dark
            if getattr(self, 'glass', None) is None or self.glass[0] is not self.windows:
                corners = self.gl.buffer(np.asarray(self.windows, 'f4').tobytes())
                self.glass = self.windows, self.gl.vertex_array(self.window, [(corners, '3f', 'p')])
            program, shape, count = self.window, self.glass[1], len(self.windows) * 3
        else:
            return
        put(program, Unview=np.linalg.inv(view), Eye=eye, Top=self.top, Horizon=self.horizon, Ground=self.ground,
            Open=int(sky), View=view)
        if program is self.window:
            self.gl.enable(self.mg.CULL_FACE)            # from above a map its sky isn't in the way
        shape.render(self.mg.TRIANGLES, count)
        self.gl.disable(self.mg.CULL_FACE)

    def picture(self, camera, alpha=False):
        """camera: a Camera, or a function of the moment 0..1 within the exposure that sets the scene and returns one.
        -> uint8 [height, width, 3], with alpha=True 4 channels and no floor or backdrop"""
        gl, mg, (w, h), n = self.gl, self.mg, self.size, self.samples
        shifts, lens, suns, skies, order = (spread(n, k) for k in range(5))
        angle = shifts[:, 1:] * 2 * math.pi              # pixel filter: a soft bell of about one pixel
        shifts = np.sqrt(-2 * np.log(1 - shifts[:, :1] * 0.98)) * 0.42 * np.hstack([np.cos(angle), np.sin(angle)])
        lens, suns, glows = disc(lens), disc(suns) * math.tan(math.radians(self.sun_size)), in_ball(n)
        gl.disable(mg.CULL_FACE)
        self.target = self.direct
        self.write(colour=True, depth=True)
        self.target.clear()
        for k in range(n):
            cam = camera(float(order[k, 0])) if callable(camera) else camera                  # may change everything
            if len(self.lamps) > LAMPS:
                raise SystemExit(f'STUDIO: {len(self.lamps)} lamps, at most {LAMPS}')
            if k == 0 and self.is_open and not self.is_open(cam.eye):
                self.is_open = None                      # said once
                print(f'STUDIO: at {",".join(f"{v:.0f}" for v in cam.eye)} the camera stands inside a wall or outside the '
                      'map and looks through its walls', flush=True)
            for program in (self.surface, self.backdrop, self.window):
                put(program, Back=self.back, Edge=self.edge, Size=(w, h))
            sun = unit(np.asarray(self.sun, float))
            side = unit(np.cross(sun, (0.1, 0.2, 1.0)))
            up = np.cross(side, sun)
            seen = [a for a in self.actors if not a.hidden]
            for a in seen:
                a.settle()
            if seen:
                lo, hi = np.min([a.box[0] for a in seen], 0), np.max([a.box[1] for a in seen], 0)
                centre, radius = (lo + hi) / 2, float(np.linalg.norm(hi - lo)) / 2 * 1.02
            else:                                        # only a floor, effects or the backdrop
                centre, radius = cam.at, max(float(np.linalg.norm(cam.at - cam.eye)) / 4, 1.0)
            to_sun = unit(sun + side * suns[k, 0] + up * suns[k, 1])
            z, a = 1 - skies[k, 0], skies[k, 1] * 2 * math.pi
            to_sky = np.array([math.cos(a) * math.sqrt(1 - z * z), math.sin(a) * math.sqrt(1 - z * z), z])
            gl.enable(mg.DEPTH_TEST)
            gl.depth_func = '<='
            put(self.depth, Skin=0)
            near = (centre, radius) if self.focus is None else (np.asarray(self.focus[0], float), self.focus[1])
            views = [self.light_view(d, *near, centre, radius) for d in (to_sun, to_sky)]
            far_views = [self.light_view(d, centre, radius) for d in (to_sun, to_sky)] if self.focus else []
            if far_views and self.far_maps is None:
                self.far_maps = [self.shadow_map(self.shadow, self.shadow) for _ in range(2)]
            dark = not np.any([self.sun_colour, self.top, self.horizon])                      # a sealed room
            for (_, fbo), view in zip(self.maps + (self.far_maps or []), views + far_views):
                fbo.use()
                fbo.clear(depth=1.0)
                if not dark:
                    self.draw(self.depth, view)
            glowing = sum(Lamp.of(lamp).shadow for lamp in self.lamps)
            self.light_lamps(self.lamps, glowing, [glows[(k + 7 * i) % n] for i in range(len(self.lamps))])
            view, eye = cam.matrix(w / h, shifts[k] * (2 / w, 2 / h), lens[k])
            for unit_, (t, _) in enumerate(self.maps + (self.far_maps or []), 2):
                t.use(unit_)
            if self.lamp_map:
                self.lamp_map[0].use(6)
            heaven = np.array(self.horizon) + (np.array(self.top) - self.horizon) * math.sqrt(z)
            self.spread, self.middle = self.lit_floor(seen, centre, radius)
            light = dict(Sun=to_sun, SunColour=self.sun_colour, SunMap=2, SunFar=4, SunView=views[0],
                         SunFarView=(far_views or views)[0], Two=int(bool(far_views)), Texel=2 * near[1] / self.shadow,
                         TexelFar=2 * radius / self.shadow, Top=self.top, Horizon=self.horizon, Ground=self.ground)
            put(self.surface, Skin=0, Stuff=1, SkyMap=3, SkyFar=5, LampMap=6, Light=7, Surround=8, SkyView=views[1],
                SkyFarView=(far_views or views)[1], Sky=to_sky, SkyColour=heaven, Closed=int(self.closed),
                Bump=1.0, Far=self.spread, Seed=float(k), Floor=0, Quick=0, Dark=int(dark), **light)
            if k == 0:                                   # one reflection serves the whole picture
                for a in seen:
                    if a.mirror:
                        self.reflect(a)
            put(self.surface, Eye=eye, Focus=cam.focus, Ahead=unit(cam.at - cam.eye),
                Apart=cam.blur * w / math.tan(math.radians(cam.fov) / 2) * 0.886 / math.sqrt(n))
            effects = [e for e in self.effects if e]
            if effects and self.layer is None:           # smoke hides what is behind it: every exposure on its own
                import ut_studio_fx
                self.layer = gl.texture((w, h), 4, dtype='f2'), gl.depth_texture((w, h))
                self.layer[1].compare_func = ''
                self.whole, self.flat = gl.framebuffer([self.layer[0]], self.layer[1]), gl.framebuffer([self.layer[0]])
                self.painter = ut_studio_fx.Painter(gl, mg)
            self.target = self.whole if effects else self.direct
            gl.disable(mg.BLEND)
            if effects:
                self.write(colour=True, depth=True)
                self.target.clear()
            self.write(colour=False, depth=True)
            self.target.clear(depth=1.0)                 # the colours stay: they are the sum so far
            self.draw(self.depth, view, camera=True)     # nearest surfaces first, so each pixel is shaded once
            self.write(colour=True, depth=False)
            gl.enable(mg.BLEND)
            gl.blend_func = mg.ONE, mg.ONE
            self.draw(self.surface, view, camera=True)
            if not alpha:
                if self.floor is not None:
                    self.draw_floor(view, self.spread)
                self.draw_backdrop(view, eye, self.open_sky)
            self.draw(self.surface, view, translucent=True, camera=True)
            if effects:
                self.flat.use()
                self.maps[0][0].use(2)
                if far_views:
                    self.far_maps[0][0].use(4)
                self.painter.draw(effects, view, eye, unit(cam.at - cam.eye), self.layer[1], (w, h), k, n, self.lamps,
                                  int(alpha), self.around, **light)
                self.target = self.direct
                self.write(colour=True, depth=False)
                gl.disable(mg.DEPTH_TEST)
                gl.enable(mg.BLEND)
                gl.blend_func = mg.ONE, mg.ONE
                self.layer[0].use(0)
                put(self.adding, Layer=0)
                self.screen[self.adding].render(mg.TRIANGLES, 3)
        return self.develop(alpha)

    def write(self, colour, depth):
        """What the next draws may change; moderngl applies the masks in use()."""
        self.target.color_mask, self.target.depth_mask = (colour,) * 4, depth
        self.target.use()

    def lit_floor(self, seen, centre, radius):
        """How far the light on the floor goes, and its middle. The poses don't count, or it would pulse with every step."""
        if self.pool is not None:
            return self.pool[2] / 0.7, self.pool[:2]     # it fades out between 0.2 and 0.7 of this (SURFACE)
        own = [(a.model, a.at) for a in seen if a.holder is None]
        if own:
            at = np.array([m[:3, :3] @ model.middle + m[:3, 3] for model, m in own])
            centre = (at.min(0) + at.max(0)) / 2
            radius = np.linalg.norm(np.ptp(at, axis=0)) / 2 + max(q.half * np.linalg.norm(m[:3, 0]) for q, m in own)
        return radius * 9, centre

    def draw_floor(self, view, far):
        gl, mg = self.gl, self.mg
        self.white.use(0)
        self.dull.use(1)
        x, y = self.middle[:2]
        around = self.around((x, y, self.floor + 20)) if self.around else (0, 0, 0)
        put(self.surface, Baked=0, Mirror=0, Around=around)
        put(self.surface, View=view, Place=move(x, y, self.floor) @ np.diag([far, far, 1, 1]), Holes=0, Glow=0,
            Tint=self.floor_colour, Floor=1, Bump=0.0, Middle=(x, y))
        if not hasattr(self, 'ground_shape'):
            self.ground_shape = gl.vertex_array(self.surface, [(self.plane, '3f 3f 2f', 'p', 'n', 'uv')])
        self.write(colour=True, depth=True)
        self.ground_shape.render(mg.TRIANGLES)
        self.write(colour=True, depth=False)
        put(self.surface, Floor=0, Bump=1.0)

    def alive(self):
        """Does the driver still draw? After it has dropped a job that took too long, it gives black and no error"""
        self.test.use()
        self.test.clear(0.2, 0.4, 0.6, 1.0)
        return self.test.read(components=3) == bytes((51, 102, 153))

    def develop(self, alpha):
        """Mean of the exposures, glow, film curve -> 8 bit"""
        gl, mg = self.gl, self.mg
        gl.disable(mg.BLEND | mg.DEPTH_TEST)
        self.sum.build_mipmaps()
        self.sum.filter = mg.LINEAR_MIPMAP_LINEAR, mg.LINEAR
        self.sum.use(0)
        self.soft_target.use()
        wide = math.log2(math.sqrt(self.size[0] * self.size[1] / (1920 * 1080)))             # rehearsal and 4K glow alike
        put(self.glow, Sum=0, Count=float(self.samples), Wide=wide)
        self.screen[self.glow].render(mg.TRIANGLES, 3)
        self.out.use()
        self.soft.use(1)
        put(self.finish, Sum=0, Glow=1, Count=float(self.samples), Exposure=self.exposure, Bloom=self.bloom,
            Dim=float(self.dim), Alpha=int(alpha))
        self.screen[self.finish].render(mg.TRIANGLES, 3)
        c = 4 if alpha else 3
        raw = np.frombuffer(self.out.read(components=c, alignment=1), np.uint8)
        if not self.alive():
            raise SystemExit('STUDIO: the graphics driver has given up, from here on every picture would be black. Start '
                             'again; if it happens at the same place, use fewer --samples or less smoke near the camera')
        return raw.reshape(self.size[1], self.size[0], c)[::-1]


def put(program, **values):
    """Sets uniforms; one that the shader does not use is skipped. bytes: a whole array"""
    for name, v in values.items():
        uniform = program.get(name, None)                # quicker than "in", which goes through all of them
        if uniform is None:
            continue
        if isinstance(v, bytes):
            uniform.write(v)
        elif isinstance(v, np.ndarray) and v.shape == (4, 4):
            uniform.write(v.T.astype('f4').tobytes())
        else:
            uniform.value = v if isinstance(v, (int, float)) else tuple(float(x) for x in v)


# --- command line --------------------------------------------------------------------------------------------

def save(path, img):
    ok, data = cv2.imencode(os.path.splitext(path)[1], cv2.cvtColor(img, cv2.COLOR_RGBA2BGRA if img.shape[2] == 4
                                                                    else cv2.COLOR_RGB2BGR))
    if not ok:
        raise SystemExit(f'STUDIO: cannot write {path}')
    data.tofile(path)


BT709 = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv']


def clip(path, frames, size, fps, piece=False):
    """Pictures (RGB) -> H.264 film, converted and marked as BT.709: players read HD that way, FFmpeg's default is not.
    piece: 10 bits and nearly lossless, for a part that is encoded again later (.mkv)"""
    if size[0] % 2 or size[1] % 2:
        raise SystemExit(f'STUDIO: a clip needs an even width and height, not {size[0]}x{size[1]}')
    if not shutil.which('ffmpeg'):
        raise SystemExit('STUDIO: FFmpeg not found')
    p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s',
                          f'{size[0]}x{size[1]}', '-r', str(fps), '-i', '-', '-vf',
                          f'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p{"10le" if piece else ""},setparams='
                          'range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709', '-c:v', 'libx264',
                          *(['-preset', 'medium', '-crf', '9'] if piece else ['-preset', 'slow', '-crf', '15',
                                                                              '-movflags', '+faststart']),
                          '-x264-params', 'aq-mode=3', *BT709, path], stdin=subprocess.PIPE)
    try:
        for f in frames:
            p.stdin.write(f.tobytes())
        p.stdin.close()
    except OSError:                                      # FFmpeg gave up; it has said why
        pass
    if p.wait():
        raise SystemExit('STUDIO: FFmpeg failed')


def split(where):
    """PACKAGE:NAME, with a drive letter or without"""
    path, _, name = where.rpartition(':')
    if not os.path.isfile(path):
        raise SystemExit(f'STUDIO: {where} is not PACKAGE:NAME')
    return path, name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('package')
    ap.add_argument('mesh', nargs='?')
    ap.add_argument('out', nargs='?', help='.png, .jpg or .mp4')
    ap.add_argument('--list', action='store_true', help='meshes of the package, or sequences and slots of the mesh')
    ap.add_argument('--skin', action='append', default=[], metavar='SLOT=FILE', help='picture file or PACKAGE:NAME')
    ap.add_argument('--weapon', metavar='PACKAGE:MESH', help='into the hand of a player model')
    ap.add_argument('--pose', default='', metavar='SEQUENCE[:FRAME]')
    ap.add_argument('--turn', type=float, default=30, help='degrees the model turns, 0 = looks into the lens')
    ap.add_argument('--tilt', type=float, default=10, help='degrees, how high the camera stands')
    ap.add_argument('--zoom', type=float, default=1.0)
    ap.add_argument('--spin', action='store_true', help='clip: once around')
    ap.add_argument('--seconds', type=float, default=4)
    ap.add_argument('--fps', type=int, default=60)
    ap.add_argument('--size', default='1920x1080')
    ap.add_argument('--hard', action='store_true', help='keep the edges of the model (weapons, boxes)')
    ap.add_argument('--samples', type=int, help='exposures per picture (64, clips 16)')
    ap.add_argument('--alpha', action='store_true', help='cut-out without floor and backdrop')
    ap.add_argument('--back', help='colour of the backdrop, e.g. 203040')
    a = ap.parse_args()
    if a.list:
        pkg = Package(a.package)
        if not a.mesh:
            print('\n'.join(e['name'] for e in pkg.exports if pkg.class_name(e) == 'LodMesh'))
            return 0
        m = read_mesh(pkg, a.mesh)
        slots = sorted(set(m['mat_tex'][m['face_mat']][(m['mat_flags'][m['face_mat']] & HAND) == 0].tolist()))
        for s in slots:
            print(f'slot {s}: {m["info"]["textures"][s] if s < len(m["info"]["textures"]) else None}')
        for sequence, _, _, count, rate in m['info']['seqs']:
            marks = ', '.join(f'{what} at {part * count:.3g}' for part, what in m['info']['notes'].get(sequence, ()))
            print(f'{sequence}: {count} frames at {rate:g} a second' + (f'; {marks}' if marks else ''))
        return 0
    if not a.out:
        ap.error('mesh and output file are needed')
    w, h = (int(v) for v in a.size.lower().split('x'))
    moving = a.out.lower().endswith('.mp4')
    stage = Stage(w, h, a.samples or (16 if moving else 64), 1024 if moving else 2048)
    if a.back:
        stage.back = colour(a.back)
    from ut_studio_guns import gun
    skins = {int(s.split('=', 1)[0]): s.split('=', 1)[1] for s in a.skin}
    model = gun(a.package, a.mesh, skins) if a.hard else Model.load(a.package, a.mesh, skins)
    actor = stage.add(model)
    if a.weapon:
        actor.hold(gun(*split(a.weapon)))
    sequence, _, first = a.pose.partition(':')
    if sequence:
        actor.pose(sequence, float(first or 0))
    actor.place = move(turn=-a.turn)
    stage.floor = model.low(sequence) if sequence and moving and not first else float(actor.bounds()[0][2])
    camera = orbit(stage.actors, 0, a.tilt, a.zoom, aspect=w / h, axis=(0, 0) if a.spin else None)
    if not moving:
        save(a.out, stage.picture(camera, a.alpha))
        print(f'OK {a.out}')
        return 0
    rate = (model.sequences[sequence][2] or 15) if sequence else 0
    n = round(a.seconds * a.fps)

    def moment(i):
        def scene(t):
            now = i + t * stage.shutter
            if sequence and not first:
                actor.pose(sequence, now / a.fps * rate)
            if a.spin:
                actor.place = move(turn=360 * now / n - a.turn)
            return camera
        return scene
    clip(a.out, (stage.picture(moment(i)) for i in range(n)), (w, h), a.fps)
    print(f'OK {a.out}: {n} frames')
    return 0


if __name__ == '__main__':
    sys.exit(main())
