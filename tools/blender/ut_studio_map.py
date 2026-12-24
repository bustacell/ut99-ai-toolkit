r"""A UT99 map as the set of a UT Studio scene: its walls, its textures and its own lamps, from your installed game.

  python tools\blender\ut_studio_map.py DM-Morpheus --list                              its spawns, flags and size
  python tools\blender\ut_studio_map.py DM-Morpheus OUT.png --above              the whole map, looking into its rooms
  python tools\blender\ut_studio_map.py DM-Morpheus OUT.png --eye 1138,-302,1810 --at 300,-500,1780          one place

In a script (whole scene: docs/examples/ut-studio/arena.py):
  stage = Stage(1920, 1080)
  arena = MapSet(stage, 'DM-Morpheus', middle=(100, 200, 300))         middle: where the scene plays
  z = arena.floor((100, 200, 300))                                     height of the floor below a point
  end, wall = arena.first_wall(muzzle, target)                         where a shot ends and where that wall faces
  arena.is_open(place)                                                 False inside walls and outside the map
  camera = arena.above()                                               the whole map, looking into its rooms
  stage.lamps = arena.lamps + [...]                                    the map's lamps that matter there, with shadows
  spawns = arena.places('PlayerStart')                                 [(place, degrees)]
A map with sky windows gets the sun and sky of the stage; one without has neither (the stage's are set to black).
A map name is looked up in the UT folder (utRoot in config.json, or --ut); the path of a .unr file works too.

The lamps of the map: the strongest near middle become real lamps that throw the shadows of figures. All others are
baked into a picture of light for the walls when the set is made (seconds on a graphics card), and light the figures
softly from all around. UT's own light maps are not read: brighter, softer and with finer shadows than in the game. As
at the start of a match, a TriggerLight is off unless it is bInitiallyOn; nothing flickers or pulses.

Coordinates: x and z as in the game, y = minus the y of the game, degrees to the left (ut_studio.py). here() converts.

What is missing: things that move or stand in a map (lifts, doors, trees, torches, items: only the built walls are read),
the room behind sky windows (they show the backdrop), fire textures (computed by the game: they get a plain colour),
walls you can't see but bump into. Lava, water and slime lie still, in the picture that the game lets ripple.
"""
import argparse
import colorsys
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'mapatlas')]
import ut_export  # noqa: E402
import ut_map  # noqa: E402
from assetpaths import CFG  # noqa: E402
from unrpkg import Install, import_chain, read_imports  # noqa: E402
from ut_studio import (LAMP_SHADOW, MASKED, TRANSLUCENT, UNLIT, Camera, Lamp, Model, Stage, in_ball, put,  # noqa: E402
                       save, unit)

INVISIBLE, NOT_SOLID, MODULATED, BACKDROP, TWO_SIDED, PORTAL = 0x1, 0x8, 0x40, 0x80, 0x100, 0x4000000
LAMP_CLASSES = {'Light': {}, 'Spotlight': dict(LightEffect=12), 'TriggerLight': {},
                'TorchFlame': dict(LightBrightness=40, LightRadius=32)}                       # what differs from Light
LIGHT = dict(LightType=1, LightBrightness=64, LightHue=0, LightSaturation=255, LightRadius=64, LightEffect=0,
             LightCone=128, Rotation=(0, 0, 0))          # values that a map leaves out because they are the usual ones
SPOTS = 8, 12                                            # LightEffect: LE_StaticSpot, LE_Spotlight
GREY = np.full((8, 8, 4), (120, 120, 125, 255), np.uint8)
CELL = 48.0                                              # units between two places where the baked light is measured

BAKE = ('''#version 330
in vec3 p, n; in vec2 at; out vec3 P, N;
void main() { P = p; N = n; gl_Position = vec4(at * 2. - 1., 0, 1); }''', '''#version 330
in vec3 P, N; out vec4 o; uniform sampler2DShadow LampMap; uniform vec4 At, Aim; uniform vec3 Light;
uniform vec2 LampSide;
uniform float Seed, Half;
float noise(vec2 q) { return fract(52.9829189 * fract(dot(q, vec2(.06711056, .00583715)))); }''' + LAMP_SHADOW + '''
void main() {
    vec3 l = At.xyz - P, g = normalize(N); float d2 = dot(l, l), e = clamp(1. - d2 / (At.w * At.w), 0., 1.);
    l /= sqrt(d2); e *= e * lamp_cone(Aim, l);
    o = vec4(0, 0, 0, 1);
    if (e > 0. && dot(g, l) > 0.) o.rgb = Light * e / (1. + d2 / (Half * Half)) * dot(g, l) * lamp_free(0, At, P, g);
}''')


def here(p):
    """A place of the game -> the same place in the studio (and back)"""
    return np.asarray(p, float) * (1, -1, 1)


def pieces(polys):
    """Number of the connected piece that every polygon belongs to (they share a corner, to 32 units)"""
    parent = list(range(len(polys)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    owner = {}
    for i, p in enumerate(polys):
        for v in p['v']:
            j = owner.setdefault(tuple(round(c / 32) for c in v), i)
            parent[find(i)] = find(j)
    return np.array([find(i) for i in range(len(polys))])


def without_sky_room(data):
    """The polygons without the small room that the game shows behind every sky window"""
    polys = data['polys']
    skies = [a['Location'] for a in data['actors'] if a['class'] == 'SkyZoneInfo' and 'Location' in a]
    if not skies or not polys:
        return polys
    # by its zone: suns, moons and mountains hang free in that room, touch nothing and would be left over
    zones = lambda kind: {a.get('zone', 0) for a in data['actors'] if a['class'] == kind}
    sky = zones('SkyZoneInfo') - zones('PlayerStart') - {0}
    polys = [p for p in polys if p.get('zone') not in sky]
    if not polys:
        return polys
    piece = pieces(polys)
    names, count = np.unique(piece, return_counts=True)
    for name in names[np.argsort(count)][:-1]:           # never the biggest piece: that is the map
        corners = np.array([v for p, k in zip(polys, piece) if k == name for v in p['v']])
        if any((corners.min(0) - 64 <= s).all() and (corners.max(0) + 64 >= s).all() for s in skies):
            polys, piece = [p for p, k in zip(polys, piece) if k != name], piece[piece != name]
    return polys


class Walls:
    """Triangles to ask: what is below, what is in the way? tris [T, 3, 3], normal [T, 3] into the open space"""

    def __init__(self, tris, normal):
        self.a, self.n = tris[:, 0], normal
        self.e, self.f = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]

    def hits(self, a, b):
        """Parts 0..1 of the way from a to b for every triangle, inf = no hit"""
        d = b - a
        h = np.cross(d, self.f)
        det = (self.e * h).sum(1)
        with np.errstate(divide='ignore', invalid='ignore'):
            q = a - self.a
            u = (q * h).sum(1) / det
            r = np.cross(q, self.e)
            v = (r @ d) / det
            t = (self.f * r).sum(1) / det
            on = (np.abs(det) > 1e-9) & (u > -1e-6) & (v > -1e-6) & (u + v < 1 + 1e-6) & (t > 1e-5) & (t <= 1)
        return np.where(on, t, np.inf)

    def first(self, a, b):
        a, b = np.asarray(a, float), np.asarray(b, float)
        t = self.hits(a, b)
        i = int(np.argmin(t)) if len(t) else 0
        return (b, None) if not len(t) or t[i] == np.inf else (a + (b - a) * t[i], self.n[i])


class MapSet:
    """middle: where the scene plays (studio coordinates); span: how far around it sun shadows are sharp; lamps: how many
    lamps of the map become real ones; power: strength of all of them; ambient: light everywhere as a part of the mean
    light on the walls (it stands for the light that walls throw back); texel: units per pixel of baked light;
    textures: 'game' or False (plain grey, for a first look)"""

    def __init__(self, stage, name, middle=None, span=600.0, lamps=3, power=1.0, ambient=0.35, texel=12.0,
                 textures='game', ut=None, log=print):
        root = ut or CFG.get('utRoot') or ''
        if os.path.isfile(name) and not ut:
            root = os.path.dirname(os.path.dirname(os.path.abspath(name)))
        self.stage, self.log = stage, log or (lambda *a: None)
        self.install = Install(root)
        try:
            self.path = self.install.find_map(name)
        except FileNotFoundError as e:
            raise SystemExit(f'STUDIO: {e} (UT folder: {root or "not set, use --ut"})') from None
        data, _ = ut_map.read_map(self.path)
        self.things = [a for a in data['actors'] if 'Location' in a]
        polys = without_sky_room(data)
        if not polys:
            raise SystemExit(f'STUDIO: {self.path} has no walls (built?)')
        solid = [p for p in polys if not p['flags'] & (NOT_SOLID | PORTAL)]
        self.walls = Walls(*self.triangles(solid)[:2])
        shell = [p for p in solid if not p['flags'] & (INVISIBLE | MODULATED | TWO_SIDED)]
        self.shell = Walls(*self.triangles(shell)[:2])
        # a PORTAL that isn't INVISIBLE is the surface of lava, water or slime, or a pane of glass
        seen = [p for p in polys if not p['flags'] & (INVISIBLE | BACKDROP | MODULATED)]
        seen += [dict(p, n=[-c for c in p['n']], surf=-1 - p.get('surf', i)) for i, p in enumerate(seen)
                 if p['flags'] & TWO_SIDED]              # the back of a fence: a face of its own
        stage.windows = self.triangles([p for p in polys if p['flags'] & BACKDROP])[0]
        self.model = self.build(seen, data['textures'], textures and not stage.dry)
        at, self.side = self.charts(texel)
        self.model.light_at[:] = at / self.side       # before the stage takes the model over
        self.actor = stage.add(self.model)
        self.actor.one_sided = True                      # as in the game
        corners = self.model.frames[0]
        self.size = corners.min(0), corners.max(0)
        self.middle = (self.size[0] + self.size[1]) / 2 if middle is None else np.asarray(middle, float)
        stage.floor, stage.closed, stage.open_sky = None, True, True
        if not len(stage.windows):                       # sealed: whatever sun got in came through a gap
            stage.sun_colour = stage.top = stage.horizon = stage.ground = (0.0, 0.0, 0.0)
        stage.focus = self.middle, span
        lights = self.lights(power)
        self.lamps = self.strongest(lights, lamps)
        self.rest = [q for q in lights if q not in self.lamps]
        self.measured, self.ambient = {}, np.zeros(3)
        if not stage.dry:
            self.actor.baked = self.bake(ambient)
        stage.around, stage.is_open = self.light_at, self.is_open

    # --- shape

    @staticmethod
    def triangles(polys):
        """-> corners [T, 3, 3] in the studio, normals [T, 3], number of the polygon [T]. Counter-clockwise from the open
        side, whatever the order in the file"""
        tris, normals, source = [], [], []
        for i, p in enumerate(polys):
            v, n = here(p['v']), here(p['n'])
            for k in range(1, len(v) - 1):
                a, b, c = v[0], v[k], v[k + 1]
                turn = np.cross(b - a, c - a)
                if turn @ turn < 1e-4:
                    continue                             # a corner on a straight edge
                tris.append((a, b, c) if turn @ n > 0 else (a, c, b))
                normals.append(n)
                source.append(i)
        return np.array(tris, float).reshape(-1, 3, 3), np.array(normals, float).reshape(-1, 3), np.array(source, int)

    def build(self, polys, names, textures):
        tris, normal, source = self.triangles(polys)
        skins, slots, plain = {}, {None: 0}, []
        for key in dict.fromkeys(p['tex'] for p in polys):
            if key is None:
                continue
            slots[key] = len(slots)
            skin = self.texture(**names[key]) if textures else None
            if skin is None and textures:
                plain.append(key)
            skins[slots[key]] = GREY if skin is None else skin
        skins[0] = GREY
        if plain:
            self.log(f'  {len(plain)} textures without a picture in this UT folder stay grey: {", ".join(sorted(plain)[:6])}'
                     + (' ...' if len(plain) > 6 else ''))
        slot = np.array([slots[p['tex']] for p in polys])[source]
        flags = np.array([p['flags'] & (MASKED | TRANSLUCENT | UNLIT) for p in polys])[source]
        axes = np.array([[here(p['u']), here(p['v_'])] for p in polys])[source]
        base = np.array([here(p['base']) for p in polys])[source]
        pan = np.array([p['pan'] for p in polys], float)[source]
        size = np.array([skins[s].shape[1::-1] for s in range(len(slots))], float)[slot]
        uv = (np.einsum('tcx,tax->tca', tris - base[:, None], axes) + pan[:, None]) / size[:, None]
        uv -= np.floor(uv.min(1, keepdims=True))         # small numbers stay exact on the graphics card
        self.surface = np.array([p.get('surf', i) for i, p in enumerate(polys)])[source]
        self.tris, self.normal = tris, normal
        return Model(tris.reshape(1, -1, 3), np.arange(len(tris) * 3).reshape(-1, 3), uv, slot, flags, skins, name='map',
                     round=1, crease=0, bump=0.3, metal=0.25, tile=True, detail=2, light_at=np.zeros((len(tris), 3, 2)))

    def texture(self, package, name, depth=0):
        """-> uint8 RGBA, or None (not installed, or computed by the game). Lava, slime and most water are a stored picture
        that the game lets ripple (WetTexture, IceTexture): they get that picture, at rest"""
        files = [self.path] if package == 'MyLevel' else [p for p, _ in self.install.candidates(package)]
        self.packages = getattr(self, 'packages', {})
        for path in files:
            if path not in self.packages:
                pkg = ut_export.open_package(path)
                self.packages[path] = pkg, {n.split('.')[-1].lower(): e for _, n, e in ut_export.objects(pkg, ('texture',))}
            pkg, inside = self.packages[path]
            e, got = inside.get(name.lower()), None
            try:
                got = ut_export.read_texture(pkg, e) if e else None
                still = ut_export.open_object(pkg, e)[1].get('SourceTexture', 0) if e and not got and depth < 4 else 0
            except (ValueError, IndexError):
                still = 0
            if still > 0:
                rgba = self.texture(os.path.splitext(os.path.basename(path))[0] if package != 'MyLevel' else package,
                                    pkg.exports[still - 1]['name'], depth + 1)
            elif still:
                chain = import_chain(read_imports(pkg), -still - 1)
                rgba = self.texture(chain[0], chain[-1], depth + 1)
            if still and rgba is not None:
                return rgba
            if got:
                return np.dstack([got[0], np.where(got[1], 0, 255).astype(np.uint8)])
        return None

    # --- light

    def lights(self, power):
        """The lamps of the map. UT dims a lamp evenly up to its radius, ours a little faster: half of the light is left
        at a quarter of it. power 1 looks about as bright as the game."""
        out = []
        for a in self.things:
            if a['class'] not in LAMP_CLASSES or (a['class'] == 'TriggerLight' and not a.get('bInitiallyOn')):
                continue
            a = {**LIGHT, **LAMP_CLASSES[a['class']], **a}
            spot = a['LightEffect'] in SPOTS
            if not a['LightType'] or not a['LightBrightness'] or (spot and not a['LightCone']):
                continue                                 # switched off
            reach = 25.0 * (a['LightRadius'] + 1)
            rgb = colorsys.hsv_to_rgb(a['LightHue'] / 255, 1 - a['LightSaturation'] / 255, 1)
            k = power * 20 * a['LightBrightness'] / 255
            at, aim, cone = here(a['Location']), None, 45.0
            if spot:                                     # it shines the way the actor looks
                up, turn = (v * math.pi / 32768 for v in a['Rotation'][:2])
                aim = tuple(here((math.cos(up) * math.cos(turn), math.cos(up) * math.sin(turn), math.sin(up))).tolist())
                cone = math.degrees(math.acos(1 - a['LightCone'] / 255))
            if (at > self.size[0] - 100).all() and (at < self.size[1] + 100).all():
                out.append(Lamp(tuple(at), tuple(k * c ** 1.5 for c in rgb), reach, 6.0, True, reach / 4, aim, cone))
        return out

    @staticmethod
    def strength(lamp, p):
        way = np.asarray(p, float) - lamp.at
        d2 = float(way @ way)
        return max(1 - d2 / lamp.reach ** 2, 0) ** 2 / (1 + d2 / lamp.half ** 2) * lamp.part(way)

    def strongest(self, lights, count):
        p = self.middle + (0, 0, 30)
        order = sorted(lights, key=lambda q: -max(q.light) * self.strength(q, p))
        near = [q for q in order[:40] if self.strength(q, p) > 0 and self.first_wall(p, q.at)[1] is None]
        return near[:count]

    def charts(self, texel):
        """Lays every surface of the map flat on one picture -> places of the corners (pixels), side of the picture"""
        _, first, chart = np.unique(self.surface, return_index=True, return_inverse=True)
        n = self.normal[first]
        x = unit(np.cross(n, np.where(np.abs(n[:, 2:]) < 0.9, (0, 0, 1.0), (1.0, 0, 0))))
        axes = np.stack([x, np.cross(n, x)], 1)[chart.ravel()]
        flat = np.einsum('tcx,tax->tca', self.tris, axes)
        lo, hi = np.full((len(first), 2), np.inf), np.full((len(first), 2), -np.inf)
        for c in range(3):
            np.minimum.at(lo, chart.ravel(), flat[:, c])
            np.maximum.at(hi, chart.ravel(), flat[:, c])
        for side in (1024, 2048, 4096):
            while True:
                size = np.ceil((hi - lo) / texel).astype(int) + 4                             # two pixels of rim
                corner, x_, y_, row, fits = np.zeros_like(size), 0, 0, 0, True
                for i in np.argsort(-size[:, 1]):
                    if x_ + size[i, 0] > side:
                        x_, y_, row = 0, y_ + row, 0
                    corner[i] = x_, y_
                    x_, row = x_ + size[i, 0], max(row, size[i, 1])
                    fits &= x_ <= side and y_ + row <= side
                if fits or side < 4096:
                    break
                texel *= 1.25                            # a huge map: coarser light
            if fits:
                break
        self.texel = texel
        return (flat - lo[chart.ravel()][:, None]) / texel + 2 + corner[chart.ravel()][:, None], side

    def bake(self, ambient, soft=4):
        """Light of the other lamps on every wall -> a texture. soft: places inside each lamp, for soft shadows"""
        stage, gl, mg = self.stage, self.stage.gl, self.stage.mg
        side = self.side
        program = gl.program(*BAKE)
        data = np.concatenate([self.tris, np.repeat(self.normal[:, None], 3, 1), self.model.light_at], 2)
        shape = gl.vertex_array(program, [(gl.buffer(data.astype('f4').tobytes()), '3f 3f 2f', 'p', 'n', 'at')])
        target = gl.framebuffer([gl.texture((side, side), 4, dtype='f4')])
        target.clear()
        gl.disable(mg.CULL_FACE)
        others, stage.actors = stage.actors, [self.actor]
        self.actor.settle()
        for lamp in self.rest or [Lamp((0, 0, 0), (0, 0, 0), 2.0)]:
            for k, shift in enumerate(in_ball(soft)):
                gl.enable(mg.DEPTH_TEST)
                gl.depth_func = '<='
                rows, sides = stage.light_lamps([lamp._replace(size=10.0)], 1, [shift])
                target.use()
                gl.disable(mg.DEPTH_TEST)
                gl.enable(mg.BLEND)
                gl.blend_func = mg.ONE, mg.ONE
                stage.lamp_map[0].use(0)
                put(program, LampMap=0, At=rows[0, 0], Light=np.array(lamp.light) / soft, LampSide=sides,
                    Half=lamp.half, Aim=lamp.rim(), Seed=float(k))
                shape.render(mg.TRIANGLES)
        stage.actors = others
        got = np.frombuffer(target.read(components=4, dtype='f4'), 'f4').reshape(side, side, 4)
        covered = got[:, :, 3] > 0
        mean = got[covered][:, :3].mean(0) if covered.any() else np.zeros(3)
        self.ambient = ambient * (0.5 * mean + 0.5 * mean.mean())
        out = np.zeros((side, side, 4), 'f2')
        out[:, :, :3] = filled(got[:, :, :3], covered) + self.ambient
        self.log(f'  {len(self.tris)} triangles, {len(self.rest)} lamps baked at {self.texel:.0f} units a pixel, '
                 f'{len(self.lamps)} left as real lamps')
        t = gl.texture((side, side), 4, out.tobytes(), dtype='f2')
        t.filter = mg.LINEAR, mg.LINEAR
        t.repeat_x = t.repeat_y = False
        return t

    def light_at(self, place):
        """Baked light around a place in the open: the mean of what comes from all sides. Measured on a grid and blended
        in between, so a figure that walks doesn't blink."""
        p = np.asarray(place, float) / CELL
        low = np.floor(p).astype(int)
        part, total, weight = p - low, np.zeros(3), 0.0
        for corner in np.ndindex(2, 2, 2):
            cell = tuple(low + corner)
            if cell not in self.measured:
                self.measured[cell] = self.measure(np.array(cell) * CELL)
            light = self.measured[cell]
            if light is not None:
                w = float(np.prod(np.where(corner, part, 1 - part))) + 1e-6
                total, weight = total + light * w, weight + w
        return total / weight if weight else self.ambient

    def measure(self, p):
        """None inside a wall"""
        _, wall = self.first_wall(p, p + (0.13, 0.07, 1e5))
        if wall is not None and wall[2] > 0:             # the next surface shows its back
            return None
        light = self.ambient.copy()
        for q in self.rest:
            k = self.strength(q, p)
            if k * max(q.light) > 0.004 and self.first_wall(p, q.at)[1] is None:
                light += np.array(q.light) * k * 0.4     # a figure turns only one side to a lamp
        return light

    # --- questions

    def floor(self, place):
        """Height of the first floor below a place (which may stand up to 20 units inside it); None = no floor"""
        a = np.asarray(place, float) + (0, 0, 20)
        t = np.where(self.walls.n[:, 2] > 0.3, self.walls.hits(a, a - (0, 0, 1e5)), np.inf)
        return None if not len(t) or t.min() == np.inf else float(a[2] - 1e5 * t.min())

    def first_wall(self, a, b):
        """-> (place, direction the wall faces) of the first wall on the way from a to b, or (b, None): the way is free.
        Sky windows count as walls, as in the game."""
        return self.walls.first(a, b)

    def is_open(self, place):
        """False: inside a wall, under the floor or beyond the map. A camera there looks through the walls around it"""
        up = (2 * np.arange(14) + 1) / 14 - 1            # evenly in all directions
        turn, flat = np.arange(14) * 2.399963, np.sqrt(1 - up * up)
        ways = np.stack([flat * np.cos(turn), flat * np.sin(turn), up], 1)
        walls = [(self.shell.first(place, place + way * 1e5)[1], way) for way in ways]
        facing = [wall @ way < 0 for wall, way in walls if wall is not None]
        return 2 * sum(facing) > len(facing)             # a few walls may be missing or have two sides

    def above(self, fov=35.0, turn=60.0, down=50.0):
        """Camera that just holds the whole map. It sees the roofs from behind, so it looks into every room.
        turn: degrees it looks towards, down: degrees below the horizon"""
        turn, down = math.radians(turn), math.radians(down)
        ahead = np.array([math.cos(turn) * math.cos(down), math.sin(turn) * math.cos(down), -math.sin(down)])
        right = unit(np.cross(ahead, (0, 0, 1.0)))
        side = np.stack([right, np.cross(right, ahead)])
        w, h = self.stage.size
        half = math.tan(math.radians(fov) / 2) * np.array([1, h / w])
        corners = self.tris.reshape(-1, 3)
        middle = (self.size[0] + self.size[1]) / 2
        for _ in range(8):
            away, flat = (corners - middle) @ ahead, (corners - middle) @ side.T
            far = (np.abs(flat) / half - away[:, None]).max() * 1.03                          # a little air around it
            seen = flat / (far + away)[:, None]
            middle = middle + (seen.min(0) + seen.max(0)) / 2 * far @ side
        return Camera(middle - ahead * far, middle, fov)

    def places(self, kind):
        """[(place, degrees)] of all things of a class: PlayerStart, FlagBase, Teleporter ..."""
        return [(here(a['Location']), -a.get('Rotation', (0, 0, 0))[1] * 360 / 65536)
                for a in self.things if a['class'] == kind]


def filled(picture, covered):
    """Every pixel without a value takes that of the nearest one with a value"""
    import cv2
    if covered.all() or not covered.any():
        return picture
    label = cv2.distanceTransformWithLabels((~covered).astype(np.uint8), cv2.DIST_L2, 5,
                                            labelType=cv2.DIST_LABEL_PIXEL)[1]
    values = np.zeros((label.max() + 1, picture.shape[2]), picture.dtype)
    values[label[covered]] = picture[covered]
    return values[label]


def triple(text):
    p = [float(v) for v in text.split(',')]
    if len(p) != 3:
        raise argparse.ArgumentTypeError('three numbers: x,y,z')
    return np.array(p)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('map', help='name (DM-Morpheus) or .unr file')
    ap.add_argument('out', nargs='?', help='.png or .jpg')
    ap.add_argument('--list', action='store_true', help='size of the map, spawns, flags; places in studio coordinates')
    ap.add_argument('--eye', type=triple, metavar='X,Y,Z', help='place of the camera (default: the first spawn)')
    ap.add_argument('--at', type=triple, metavar='X,Y,Z', help='what it looks at')
    ap.add_argument('--above', type=float, nargs='?', const=60.0, metavar='DEGREES',
                    help='the whole map from above, looking into its rooms; from another side with DEGREES')
    ap.add_argument('--alpha', action='store_true', help='transparent where there is no wall (.png)')
    ap.add_argument('--fov', type=float, help='default: 75, with --above 35')
    ap.add_argument('--size', default='1280x720')
    ap.add_argument('--samples', type=int, default=32)
    ap.add_argument('--lamps', type=int, default=3, help='lamps of the map with real shadows (0 to 8)')
    ap.add_argument('--power', type=float, default=1.0, help='strength of the lamps of the map')
    ap.add_argument('--grey', action='store_true', help='without textures')
    ap.add_argument('--ut', help='UT folder (default: utRoot in config.json)')
    a = ap.parse_args(ut_map.signed(argv, '--eye', '--at'))
    if not a.list and not a.out:
        ap.error('output file missing')
    stage = Stage(*((8, 8) if a.list else (int(v) for v in a.size.lower().split('x'))), samples=a.samples)
    if a.list:
        arena = MapSet(stage, a.map, lamps=0, texel=400, textures=False, ut=a.ut, log=None)
        print('size', *(','.join(f'{v:.0f}' for v in p) for p in arena.size))
        for kind in sorted({t['class'] for t in arena.things} - set(LAMP_CLASSES)):
            for place, turn in arena.places(kind):
                print(f'{kind} {",".join(f"{v:.0f}" for v in place)} turn {turn % 360:.0f}')
        return 0
    look = dict(lamps=a.lamps, power=a.power, textures=False if a.grey else 'game', ut=a.ut)
    if a.above is not None:
        arena = MapSet(stage, a.map, **look)
        stage.lamps, stage.windows, stage.open_sky, stage.is_open = arena.lamps, None, False, None
        save(a.out, stage.picture(arena.above(a.fov or 35, a.above), a.alpha))
        print(f'OK {a.out}')
        return 0
    eye, at = a.eye, a.at
    if eye is None:
        probe = MapSet(Stage(8, 8, 1, 256), a.map, lamps=0, texel=400, textures=False, ut=a.ut, log=None)
        starts = probe.places('PlayerStart')
        if not starts:
            raise SystemExit('STUDIO: this map has no spawn, name a place with --eye')
        place, turn = starts[0]
        eye = place + (0, 0, 30)
        if at is None:
            at = eye + 200 * np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn)), -0.05])
    if at is None:
        raise SystemExit('STUDIO: --eye needs --at')
    ahead = at - eye
    middle = eye + ahead * min(1, 300 / np.linalg.norm(ahead))
    arena = MapSet(stage, a.map, middle, **look)
    stage.lamps = arena.lamps
    save(a.out, stage.picture(Camera(eye, at, a.fov or 75), a.alpha))
    print(f'OK {a.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
