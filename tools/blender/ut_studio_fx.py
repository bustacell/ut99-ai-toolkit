r"""Smoke, fire, beams and explosions for UT Studio (ut_studio.py).

  stage.effects = [smoke((0, 0, 60), 40, age=t), beam(muzzle, hit, 3, turns=6)]          set anew for every moment
  effects, lamps = explosion((0, 0, 40), age)            a fireball with smoke, a pressure wave and its light
  stage.effects += effects; stage.lamps += lamps
See all of them: docs/examples/ut-studio/arena.py.

Every effect fills a capsule: the line from a to b, with a radius at each end. Each exposure of a picture looks at a few
points along the way through it, always between those of the other exposures, so the mean is smooth. An effect is a
function of its age alone (seconds): any picture can be rendered without the ones before it, and the same age gives the
same picture. seed picks another shape.

Smoke is lit by the sun (with the shadows that fall into it), the sky and the lamps, and hides what is behind it. It
throws no shadow itself. All sizes are Unreal units.
"""
import collections
import math

import numpy as np

Effect = collections.namedtuple('Effect', 'kind a b ra rb colour power rough grain age seed heat turns')
KINDS = SMOKE, FIRE, FLAME, ORB, BEAM, SHELL = range(6)
STEPS = 8                                                # points per exposure along the way through an effect
LARGE = 1920 * 1080                                      # pixels; above it every effect is drawn as its own job

BOX = '''#version 330
in vec3 p; uniform mat4 View, Box; out vec3 P;
void main() { P = (Box * vec4(p, 1)).xyz; gl_Position = View * vec4(P, 1); }'''

VOLUME = '''#version 330
in vec3 P; out vec4 o;
uniform sampler2D Depth; uniform sampler3D Noise; uniform sampler2DShadow SunMap, SunFar;
uniform mat4 Unbox, SunView, SunFarView; uniform vec3 Eye, Ahead, A, B, Colour, Shift;
uniform vec3 Sun, SunColour, Top, Horizon, Ground, Around;
uniform vec4 Lamp[8], LampColour[8], LampAim[8]; uniform float LampHalf[8]; uniform int Lamps, Kind, Steps, Alpha, Two;
uniform float Ra, Rb, Power, Rough, Grain, Heat, Turns, Seed; uniform vec2 Range;
const float PI = 3.14159265;

float fine;                                              // the small lumps of the last noise
float noise(vec3 q) {
    fine = textureLod(Noise, q * 3.7 + .31, 0.).r;
    return textureLod(Noise, q, 0.).r * .72 + fine * .28;
}
float limit(float r, float soft) {                       // nothing beyond r = 1; frayed by small lumps, or it shows a circle
    return 1. - smoothstep(soft, 1., r + max(.7 - fine, 0.) * .5);
}
float dither(vec2 q) { return fract(52.9829189 * fract(dot(q, vec2(.06711056, .00583715)))); }
vec3 hot(float t) {                                      // glowing soot: dark red, orange, yellow, white
    t = max(t, 0.);
    return vec3(1., .30, .05) * min(t, 1.) * 1.3 + vec3(1., .62, .2) * pow(max(t - .5, 0.), 1.4) * 5.
         + vec3(.9, .95, 1.) * pow(max(t - 1.1, 0.), 1.6) * 10.;
}
float sunlit(vec3 q) {
    vec3 s = (SunView * vec4(q, 1)).xyz * .5 + .5;
    if (abs(s.x - .5) < .498 && abs(s.y - .5) < .498) return texture(SunMap, vec3(s.xy, min(s.z, 1.)));
    if (Two == 0) return 1.;
    s = (SunFarView * vec4(q, 1)).xyz * .5 + .5;
    return texture(SunFar, vec3(s.xy, min(s.z, 1.)));
}
vec3 light(vec3 q, vec3 face, float side) {              // on smoke; face: outwards, side: brighter towards the sun
    vec3 c = (mix(Ground, Top, .5 + .5 * face.z) * 2. + Horizon) * .33 + Around * .3 * (1. + .3 * face.z);
    if (SunColour != vec3(0)) c += SunColour * sunlit(q) * side * .16;                        // in a sealed room: no lookup
    for (int i = 0; i < Lamps; i++) {
        vec3 l = Lamp[i].xyz - q; float d2 = dot(l, l), e = clamp(1. - d2 / (Lamp[i].w * Lamp[i].w), 0., 1.);
        float s = clamp((dot(-l / sqrt(d2), LampAim[i].xyz) - LampAim[i].w) / (1. - LampAim[i].w), 0., 1.);
        if (LampAim[i].w < -1.) s = 1.;                  // no spotlight
        s *= s * (1. + .6 * dot(face, l) / sqrt(d2));    // a lit and a dark side
        c += LampColour[i].rgb * e * e / (1. + d2 / (LampHalf[i] * LampHalf[i])) * s * .16;
    }
    return c;
}
float nearest(vec3 d, vec3 from, vec3 to, out float h, out float t) {                         // of two lines
    vec3 u = to - from, w = Eye - from; float b = dot(d, u), c = dot(u, u), e = dot(d, w), f = dot(u, w);
    h = clamp((f - b * e) / max(c - b * b, 1e-6), 0., 1.);
    t = max(b * h - e, 0.);
    return length(w + d * t - u * h);
}
vec4 line(vec3 d, float far) {                           // a beam, with up to three strands around it
    float h, t, r = nearest(d, A, B, h, t); vec3 c = vec3(0);
    float w = Ra * (.65 + .9 * noise(mix(A, B, h) * Grain + Shift)), rim = max(1. - r * r / (196. * Ra * Ra), 0.);
    if (t < far) c = rim * rim * Colour * w * w / (r * r + w * w) + (Colour * .3 + .7) * pow(w * w / (r * r + w * w), 4.) * 3.;
    if (Turns > 0.) {
        vec3 u = normalize(B - A), x = normalize(cross(u, abs(u.z) < .9 ? vec3(0, 0, 1) : vec3(1, 0, 0))), y = cross(u, x);
        float size = length(B - A), thin = Ra * .35;
        for (int i = 0; i < 3; i++) {                    // the turn around the nearest point, as 12 straight pieces
            float gap = 1e9; vec3 last;
            for (int j = 0; j <= 12; j++) {
                float at = clamp(h + (float(j) / 12. - .5) / Turns, 0., 1.);
                float turn = (at * Turns + float(i) / 3.) * 2. * PI + Shift.x * 9., k, way;
                vec3 q = A + u * at * size + (x * cos(turn) + y * sin(turn)) * Rb;
                if (j > 0 && q != last) { float g = nearest(d, last, q, k, way); if (way < far) gap = min(gap, g); }
                last = q;
            }
            c += Colour * 1.5 * thin * thin / (gap * gap + thin * thin) * rim;
        }
    }
    float end = min(5. * Ra / length(B - A), .3);        // the glow fades out towards both ends
    return vec4(c * smoothstep(0., end, h) * (1. - smoothstep(1. - end, 1., h)), 0);
}
vec4 bubble(vec3 d, float near, float far) {             // a thin shell: as bright as the way through its skin is long
    vec3 k = Eye - A; float m = -dot(k, d), q = dot(k, k) - m * m, c = 0.;
    for (int i = 0; i < 2; i++) {
        float way = i == 0 ? -1. : 1., outer = sqrt(max(Ra * Ra - q, 0.)), inner = sqrt(max(Rb * Rb - q, 0.));
        float from = m + way * inner, to = m + way * outer, lo = max(min(from, to), 0.), hi = min(max(from, to), far);
        c += max(hi - lo, 0.) * (.5 + noise((k + d * (from + to) * .5) / Ra * 1.7 + Shift));
    }
    return vec4(Colour * c / Ra, 0);
}
void main() {
    vec3 d = normalize(P - Eye), from = (Unbox * vec4(Eye, 1)).xyz, way = (Unbox * vec4(d, 0)).xyz;
    way += vec3(equal(way, vec3(0))) * 1e-9;
    vec3 u = (-1. - from) / way, v = (1. - from) / way, lo = min(u, v), hi = max(u, v);
    float near = max(max(lo.x, max(lo.y, lo.z)), 0.), far = min(hi.x, min(hi.y, hi.z));
    float z = texelFetch(Depth, ivec2(gl_FragCoord.xy), 0).r * 2. - 1.;                       // what stands in front
    if (z < 1.) far = min(far, 2. * Range.x * Range.y / (Range.y + Range.x - z * (Range.y - Range.x)) / dot(d, Ahead));
    vec3 ab = B - A, c = vec3(0); float open = 1.;
    if (Kind != BEAM && Kind != SHELL) {                 // a box has empty corners: only the way through the round part
        vec3 axis = ab / max(length(ab), 1e-6), k = Eye - A, e = d - axis * dot(d, axis); k -= axis * dot(k, axis);
        float R = max(Ra, Rb), a = max(dot(e, e), 1e-9), b = dot(k, e), s = b * b - a * (dot(k, k) - R * R);
        if (s <= 0.) discard;
        near = max(near, (-b - sqrt(s)) / a); far = min(far, (-b + sqrt(s)) / a);
    }
    if (far <= near) discard;
    if (Kind == BEAM) { vec4 l = line(d, far); c = l.rgb; }
    else if (Kind == SHELL) { vec4 l = bubble(d, near, far); c = l.rgb; }
    else {
        float step_ = (far - near) / float(Steps), t = near + step_ * fract(dither(gl_FragCoord.xy) + Seed);
        for (int i = 0; i < Steps; i++, t += step_) {
            vec3 q = Eye + d * t; float h = clamp(dot(q - A, ab) / max(dot(ab, ab), 1e-6), 0., 1.);
            vec3 out_ = q - A - ab * h; float wide = mix(Ra, Rb, h), r = length(out_) / wide;
            if (r >= 1.) continue;
            if (Kind == SMOKE) {
                vec3 w = (A == B ? q - A : q) * Grain + Shift; float n = noise(w), small = fine;      // a trail: one pattern
                float thick = smoothstep(0., .4, 1. - r + (n - .5) * Rough - Rough * .22) * limit(r, .8);
                float a = 1. - exp(-thick * Power * 2. / wide * step_);
                float side = 0.;
                if (SunColour != vec3(0))
                    side = clamp(.55 + (n - noise(w + Sun * wide * Grain * .35)) * 3. + .35 * dot(out_ / wide, Sun), .05, 1.6);
                vec3 lit = light(q, out_ / wide, side) * (.3 + 1.05 * r * r) * (.5 + small);     // dark in its folds
                c += open * a * Colour * (lit + hot(Heat * (1.2 - r) * (.4 + 1.2 * n)) * step(.01, Heat));
                open *= 1. - a;
            } else if (Kind == FIRE) {
                vec3 w = (q - A) * Grain + Shift; float n = noise(w), s = 1. - r + (n - .6) * Rough;
                float thick = smoothstep(0., .18, s) * limit(r, .6), a = 1. - exp(-thick * Power * 5. / wide * step_);
                float warm = Heat * (.3 + 1.4 * s) + (noise(w * 1.9 + .4) - .5) * 3. * sqrt(Heat);       // embers last
                c += open * a * (hot(warm) * 2.2 * Colour + light(q, vec3(0), .5) * .12);
                open *= 1. - a;
            } else if (Kind == FLAME) {
                float n = noise(vec3((q - A - ab * h * .5) * Grain) + Shift);
                float s = max(1. - r * (1. + .7 * h) - h * .6 + (n - .5) * (.4 + 1.5 * h) * Rough, 0.);
                c += (Colour * s * s * 1.6 + vec3(1., .85, .6) * pow(s, 5.) * 5.) * step_ / wide;
            } else {                                     // ORB: a glowing middle and arcs on its skin
                vec3 k = (q - A) / Ra; float n = textureLod(Noise, k * .22 + Shift, 1.).r;
                float arc = pow(max(1. - abs(n - .5) * 14., 0.), 2.);
                float core = exp(-r * r * 14.), skin = exp(-pow((r - .72) / .09, 2.));
                c += (Colour * (skin * (.12 + 3.5 * arc) + arc * .8 * (1. - smoothstep(.3, 1., r)) + core * 1.5)
                      + (Colour * .3 + .7) * pow(core, 3.) * 8.) * (1. - smoothstep(.9, 1., r)) * step_ / wide;
            }
        }
    }
    if (Kind != SMOKE && Kind != FIRE) c *= Power;
    float cover = 1. - open;
    if (Alpha == 1) cover = max(cover, min(max(c.r, max(c.g, c.b)), 1.));                     // light needs a cut-out too
    o = vec4(c, cover);
}'''
for number, kind_ in enumerate(('SMOKE', 'FIRE', 'FLAME', 'ORB', 'BEAM', 'SHELL')):
    VOLUME = VOLUME.replace(f'Kind == {kind_}', f'Kind == {number}').replace(f'Kind != {kind_}', f'Kind != {number}')


# --- the effects ---------------------------------------------------------------------------------------------

def point(p):
    return tuple(float(x) for x in p)


def effect(kind, a, b, ra, rb, colour=(1, 1, 1), power=1.0, rough=1.0, grain=0.01, age=0.0, seed=0, heat=0.0, turns=0.0):
    if min(ra, rb) <= 0 or power <= 0:
        return None                                      # nothing left of it; the stage skips it
    return Effect(kind, point(a), point(b), float(ra), float(rb), point(colour), power, rough, grain, age, seed, heat, turns)


def smoke(at, radius, density=1.0, colour=(0.8, 0.78, 0.76), rough=1.3, age=0.0, seed=0, heat=0.0):
    """A cloud. density 1: hard to see through its middle; heat 0..1.5: it still glows inside"""
    return effect(SMOKE, at, at, radius, radius, colour, density, rough, 0.36 / radius, age, seed, heat)


def trail(points, start, end, density=1.0, colour=(0.6, 0.58, 0.57), rough=1.9, age=0.0, seed=0, lumps=None):
    """-> list. Smoke along a line of points, the first one is the youngest; start, end: its radius there. Many points
    make a smooth curve, every piece costs as much as a cloud. lumps: the radius their size belongs to (default: end).
    Set it when end changes from picture to picture: another size is another pattern, and the trail would flicker"""
    p = np.asarray(points, float)
    if len(p) < 2:
        return []
    along = np.linspace(0, 1, len(p))
    wide = start + (end - start) * along ** 0.6
    thin = density * (1 - 0.8 * along)
    return [effect(SMOKE, p[i], p[i + 1], wide[i], wide[i + 1], colour, (thin[i] + thin[i + 1]) / 2, rough,
                   0.3 / (lumps or end), age, seed) for i in range(len(p) - 1)]


def fire(at, radius, heat=1.0, density=1.0, colour=(1, 1, 1), rough=1.2, age=0.0, seed=0):
    """A ball of fire. heat 1.5: white inside, 0.5: dark red"""
    return effect(FIRE, at, at, radius, radius, colour, density, rough, 0.32 / radius, age, seed, heat)


def flame(a, b, start, end, power=1.0, colour=(1.0, 0.42, 0.1), rough=1.0, age=0.0, seed=0):
    """A tongue of fire from a to b: muzzle flash, exhaust, torch. start, end: its radius there"""
    return effect(FLAME, a, b, start, end, colour, power, rough, 0.3 / max(start, end), age, seed)


def orb(at, radius, power=1.0, colour=(0.42, 0.2, 1.0), age=0.0, seed=0):
    """A ball of light with arcs on its skin: the shock core, or a combo that grows"""
    return effect(ORB, at, at, radius, radius, colour, power, 1.0, 1.0, age, seed)


def beam(a, b, width, power=1.0, colour=(0.42, 0.22, 1.0), turns=0.0, around=None, age=0.0, seed=0):
    """A beam of light. turns: so many turns of three strands wind around it, at the distance around"""
    return effect(BEAM, a, b, width, around or width * 2.5, colour, power, 1.0, 0.02, age, seed, turns=turns)


def shell(at, radius, width, power=1.0, colour=(1.0, 0.8, 0.6), seed=0):
    """A pressure wave, brightest at its rim"""
    width = min(width, radius * 0.9)
    return effect(SHELL, at, at, radius, radius - width, colour, power * 6, 1.0, 1.0, 0.0, seed)


def explosion(at, age, size=1.0, seed=0, colour=(1.0, 0.52, 0.18)):
    """-> (effects, lamps) of a rocket that went off age seconds ago; size 1: fire about 150 units wide, that breaks up
    for a second, then dark smoke twice as wide, that tears into wisps and is gone after 2.4 s"""
    from ut_studio import Lamp
    if not 0 <= age < 2.4:
        return [], []
    p, k, grow = np.asarray(point(at)), size, 1 - math.exp(-age * 5)
    up = lambda z: p + (0, 0, z * k)
    middle = up(17 + 50 * age)                           # of both: the painter goes by distance, and two clouds that
                                                         # rise at their own speeds change places with a jump
    burnt = min(max((age - 0.3) / 0.6, 0), 1)
    dense = 1.6 * math.exp(-age * 2) * min(age * 12, 1) + 3.2 * burnt * burnt * (3 - 2 * burnt)
    out = [smoke(middle, (30 + 95 * grow + 45 * age) * k, dense * (1 - age / 2.4) ** 1.3, (0.19, 0.176, 0.167),
                 1.3 + 1.2 * max(age - 0.4, 0), age, seed, heat=0.9 * math.exp(-age * 4))]
    if age < 1.2:
        out.append(fire(middle, (24 + 75 * grow) * k, 1.7 * math.exp(-age * 2.9), 1.4 * (1 - age / 1.2) ** 2, age=age,
                        seed=seed + 1))
    if age < 0.3:
        out.append(shell(up(10), (25 + 600 * age) * k, (6 + 40 * age) * k, 0.18 * (1 - age / 0.3) ** 2, seed=seed))
    glow = 40 * math.exp(-age * 4.5) * min(age / 0.02 + 0.3, 1)                               # no hard flash: it fades
    return out, [Lamp(tuple(up(35)), tuple(c * glow for c in colour), 900 * k, 14 * k, True, 110 * k)] if glow > 0.05 else []


# --- drawing -------------------------------------------------------------------------------------------------

def cloud_noise(size=64, seed=7):
    """Soft lumps that repeat after size steps in every direction -> uint8 [size, size, size], mean and spread fixed.
    Made of waves in all directions: lumps that sit on a grid give smoke straight edges"""
    waves = np.fft.fftfreq(size) * size
    k = np.sqrt(waves[:, None, None] ** 2 + waves[:, None] ** 2 + waves[:size // 2 + 1] ** 2)
    k[0, 0, 0] = np.inf                                  # the mean
    strength = k ** -2.4 * (1 - np.exp(-(k / 1.7) ** 4)) * np.exp(-(k / 20) ** 2)
    white = np.random.default_rng(seed).standard_normal((size,) * 3)
    out = np.fft.irfftn(np.fft.rfftn(white) * strength, (size,) * 3, (0, 1, 2))
    return np.clip(127.5 + out / out.std() * 48, 0, 255).astype(np.uint8)


def box_around(e):
    """Matrix from the cube -1..1 to a box that holds the whole effect"""
    a, b = np.array(e.a), np.array(e.b)
    way = b - a
    size = np.linalg.norm(way)
    u = way / size if size > 1e-6 else np.array([1.0, 0, 0])
    x = np.cross(u, (0, 0, 1.0) if abs(u[2]) < 0.9 else (1.0, 0, 0))
    x /= np.linalg.norm(x)
    r = max(e.ra, e.rb) * (1.02 if e.kind != BEAM else 1)
    if e.kind == BEAM:                                   # the glow of a beam reaches far beyond its width
        r = max(e.ra * 14, e.rb * 1.5 if e.turns else 0)
    out = np.eye(4)
    out[:3, 0], out[:3, 1], out[:3, 2], out[:3, 3] = u * (size / 2 + r), x * r, np.cross(u, x) * r, (a + b) / 2
    return out


class Painter:
    """Draws the effects of one exposure over it."""

    def __init__(self, gl, mg):
        self.gl, self.mg = gl, mg
        self.program = gl.program(BOX, VOLUME)
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], 'f4')
        sides = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        order = [i for a, b, c, d in sides for i in (a, b, c, a, c, d)]
        self.box = gl.vertex_array(self.program, [(gl.buffer(corners[order].tobytes()), '3f', 'p')])
        noise = cloud_noise()
        self.noise = gl.texture3d(noise.shape[::-1], 1, noise.tobytes())
        self.noise.build_mipmaps()
        self.noise.filter = mg.LINEAR_MIPMAP_LINEAR, mg.LINEAR

    def draw(self, effects, view, eye, ahead, depth, size, exposure, exposures, lamps, alpha, around=None, **light):
        from ut_studio import FAR, NEAR, lamp_shapes, put
        gl, mg, program = self.gl, self.mg, self.program
        gl.disable(mg.DEPTH_TEST)
        gl.enable(mg.BLEND | mg.CULL_FACE)               # the far sides of the box: they show with the camera inside too
        gl.cull_face = 'front'
        gl.blend_func = mg.ONE, mg.ONE_MINUS_SRC_ALPHA
        depth.use(0)
        self.noise.use(1)
        data = np.zeros((2, 8, 4), 'f4')
        for i, lamp in enumerate(lamps):
            data[0, i], data[1, i] = (*lamp[0], lamp[2]), (*lamp[1], 0)
        # evenly spaced over the exposures, neighbours far apart: any other order leaves a pattern of dots
        turn = min((j for j in range(1, exposures + 1) if math.gcd(j, exposures) == 1), key=lambda j: abs(j / exposures - 0.618))
        put(program, View=view, Eye=eye, Ahead=ahead, Range=(NEAR, FAR), Depth=0, Noise=1, Steps=STEPS,
            Seed=exposure * turn % exposures / exposures, Lamps=len(lamps), Alpha=alpha, Lamp=data[0].tobytes(),
            LampColour=data[1].tobytes(), **lamp_shapes(lamps), **light)
        boxes = [(e, box_around(e)) for e in effects]
        for e, box in sorted(boxes, key=lambda x: -np.linalg.norm(x[1][:3, 3] - eye)):
            shift = np.random.default_rng(e.seed).random(3) * 7 + np.array((0.05, 0.03, -0.12)) * e.age
            put(program, Box=box, Unbox=np.linalg.inv(box), Kind=e.kind, A=e.a, B=e.b, Ra=e.ra, Rb=e.rb, Colour=e.colour,
                Power=float(e.power), Rough=float(e.rough), Grain=float(e.grain), Shift=shift, Heat=float(e.heat),
                Turns=float(e.turns), Around=around(box[:3, 3]) if around else (0, 0, 0))
            self.box.render(mg.TRIANGLES)
            if size[0] * size[1] > LARGE:
                gl.finish()                              # a job of its own: a graphics driver gives up on one that takes
                                                         # some 2 seconds, and all pictures after that are black
        gl.disable(mg.CULL_FACE)
        gl.cull_face = 'back'
