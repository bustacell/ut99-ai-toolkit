r"""Read everything a map atlas needs from a compiled UT99 map (.unr): walkable floors, walls, items, spawns, flags,
teleporters, jump pads, lifts and doors (movers), and the bots' path network. Writes one JSON file.

  python tools\mapatlas\atlas_read.py CTF-Face out\CTF-Face.atlas.json [--levels auto|z1,z2,...]

Geometry comes from the level BSP (the same reader as tools\blender\ut_map.py). A floor is a visible surface whose
normal points up by at least FLOOR_NZ (45 degrees, steeper is a wall for a walking player). Mover brushes are read
from their own small BSP and placed with the mover's Location, Rotation and PrePivot; a lift also gets its KeyPos
offsets (where it travels to).
The path network is the level's ReachSpec list: every walk/jump/lift link the editor's "Build paths" found between
navigation points. Links pruned by the editor (bPruned) are kept apart, the bots ignore them.

Levels (separate floor plans for stacked maps): floor area is histogrammed by height, and the map is cut at the
height bands where little floor lies and floors really stack above each other (see split_levels). --levels gives the
cut heights by hand.

JSON (Unreal units, Unreal axes: X forward, Y right, Z up; seen from above Y grows downwards on screen):
  map, bounds [minx, miny, minz, maxx, maxy, maxz], levels [{name, z0, z1}],
  floors [{v: [[x,y,z]...], z: mean height, slope: 0..1}], walls [{v: [[x,y,z]...]}],
  things [{kind, cat, cls, name, loc, yaw, ...}], movers [{name, cls, poly: [[x,y]...], z, travel: [[dx,dy,dz]...],
  lift}], nav {points: {name: {cls, loc}}, links: [[from, to, flags, dist]], pruned: [[from, to]]}
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), 'blender')]
import unrpkg  # noqa: E402
from ut_mesh import Reader  # noqa: E402
from ut_map import read_model, read_props, signed  # noqa: E402

FLOOR_NZ = 0.70
RF_HAS_STACK = 0x02000000
PF_INVISIBLE, PF_NOTSOLID, PF_FAKEBACKDROP, PF_PORTAL = 0x1, 0x8, 0x80, 0x4000000

# What a thing is, by class. Custom classes fall back to KEYWORDS on the class name.
CATS = {
    'weapon': 'ShockRifle SuperShockRifle UT_FlakCannon UT_Eightball SniperRifle PulseGun ripper UT_BioRifle minigun2 '
              'enforcer doubleenforcer WarheadLauncher ImpactHammer Translocator ChainSaw Stinger ASMD Eightball '
              'FlakCannon Rifle Razorjack GESBioRifle Minigun AutoMag DispersionPistol QuadShot',
    'ammo': 'ShockCore SuperShockCore FlakAmmo FlakBox RocketPack RocketCan BulletBox RifleShell PAmmo BladeHopper '
            'BioAmmo Sludge MiniAmmo EClip miniammo ASMDAmmo Shells StingerAmmo RazorAmmo FlakShellAmmo WarHeadAmmo',
    'health': 'MedBox HealthPack HealthVial TournamentHealth Health Bandages NaliFruit SuperHealth',
    'armor': 'Armor2 ThighPads UT_ShieldBelt Armor KevlarSuit ShieldBelt Thighpads PowerShield',
    'powerup': 'UDamage UT_invisibility UT_JumpBoots UT_Stealth Invisibility JumpBoots Amplifier Flare Seeds '
               'Flashlight SearchLight Translator ForceField VoiceBox',
    'spawn': 'PlayerStart',
    'flag': 'FlagBase',
    'teleporter': 'Teleporter VisibleTeleporter FavoritesTeleporter',
    'jumppad': 'Kicker',
}
CAT_OF = {c.lower(): k for k, v in CATS.items() for c in v.split()}
KEYWORDS = [('health', 'health'), ('medbox', 'health'), ('vial', 'health'), ('armor', 'armor'), ('shield', 'armor'),
            ('thigh', 'armor'), ('ammo', 'ammo'), ('core', 'ammo'), ('pack', 'ammo'), ('udamage', 'powerup'),
            ('damage', 'powerup'), ('boots', 'powerup'), ('invis', 'powerup'), ('kicker', 'jumppad'),
            ('teleport', 'teleporter'), ('rifle', 'weapon'), ('gun', 'weapon'), ('cannon', 'weapon'),
            ('launcher', 'weapon')]
NAV = set('PathNode InventorySpot LiftCenter LiftExit JumpSpot DefensePoint AlternatePath AmbushPoint TranslocStart '
          'TranslocDest SpectatorCam ButtonMarker TriggerMarker WarpZoneMarker PlayerStart FlagBase Teleporter '
          'VisibleTeleporter Kicker QueenDest BlockedPath'.split())
SKIP = set('Brush Light TubeLight Spotlight TriggerLight ZoneInfo SkyZoneInfo LevelInfo LevelSummary Model Polys '
           'Level Texture Palette Camera Sound Music AmbientSound'.split())


def category(cls):
    c = CAT_OF.get(cls.lower())
    if c:
        return c
    low = cls.lower()
    for key, cat in KEYWORDS:
        if key in low:
            return cat
    return None


def actor_props(pkg, e):
    r = Reader(pkg.data, e['off'])
    if e['flags'] & RF_HAS_STACK:
        node = r.idx()
        r.idx()
        r.raw(8)
        r.i32()
        if node != 0:
            r.idx()
    return read_props(pkg, r), r.p


def rot_yaw(v, yaw):
    a = yaw * math.pi / 32768.0
    c, s = math.cos(a), math.sin(a)
    return (v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2])


def rot_full(v, rot):
    """Unreal rotator (pitch, yaw, roll) applied to a local vector: roll about X, pitch about Y, yaw about Z."""
    p, y, r = (x * math.pi / 32768.0 for x in rot)
    x0, y0, z0 = v
    cr, sr = math.cos(r), math.sin(r)
    y1, z1 = y0 * cr - z0 * sr, y0 * sr + z0 * cr
    cp, sp = math.cos(p), math.sin(p)
    x2, z2 = x0 * cp - z1 * sp, x0 * sp + z1 * cp
    cy, sy = math.cos(y), math.sin(y)
    return (x2 * cy - y1 * sy, x2 * sy + y1 * cy, z2)


def model_polys(pkg, exp, skip_stack=False):
    """[(points, normal, flags, texture ref)] of the visible BSP polygons of a Model export."""
    off = exp['off']
    if skip_stack and exp['flags'] & RF_HAS_STACK:
        r = Reader(pkg.data, off)
        node = r.idx()
        r.idx()
        r.raw(8)
        r.i32()
        if node != 0:
            r.idx()
        off = r.p
    vectors, points, nodes, surfs, verts = read_model(pkg, dict(off=off))
    out = []
    for i_vert_pool, i_surf, n in nodes:
        if n < 3 or i_surf >= len(surfs):
            continue
        tex, flags, p_base, v_normal = surfs[i_surf][:4]
        pts = [points[verts[i_vert_pool + k]] for k in range(n)]
        out.append((pts, vectors[v_normal], flags, tex))
    return out


def read_level_specs(pkg):
    """[(dist, start name, end name, radius, height, flags, pruned)] from the Level export."""
    lev = [e for e in pkg.exports if pkg.class_name(e) == 'Level'][0]
    r = Reader(pkg.data, lev['off'])
    if lev['flags'] & RF_HAS_STACK:
        node = r.idx()
        r.idx()
        r.raw(8)
        r.i32()
        if node != 0:
            r.idx()
    read_props(pkg, r)
    n = r.i32()
    r.i32()
    for _ in range(n):
        r.idx()
    for _ in range(4):           # URL: protocol, host, map, portal
        r.raw(r.idx())
    for _ in range(r.idx()):     # URL options
        r.raw(r.idx())
    r.i32()
    r.i32()                      # port, valid
    r.idx()                      # model
    specs = []
    for _ in range(r.idx()):
        d, s, e = r.i32(), r.idx(), r.idx()
        rad, hgt, fl, pruned = r.i32(), r.i32(), r.i32(), r.u8()
        specs.append((d, pkg.obj_name(s), pkg.obj_name(e), rad, hgt, fl, pruned))
    return specs


def split_levels(floors, cuts=None, bin_size=32.0, min_gap=96.0, min_share=0.004, max_levels=6):
    """Height bands of a map. cuts = explicit cut heights. Otherwise:
    1. floor area per height bin; a stretch of at least min_gap without floor area separates two height clusters
       (ramps and stairs fill such gaps, so levels joined by ramps stay one cluster),
    2. clusters with less than min_share of the floor area join the cluster below,
    3. a cut between two clusters stays only where floors really stack: some floor area above the cut lies over
       floor area below it, seen from the top. Without stacking one plan shows everything.
    At most max_levels levels; the smallest-overlap cuts go first."""
    zs = [f['z'] for f in floors]
    if not zs:
        return [dict(name='Level 1', z0=-1e9, z1=1e9)]
    if cuts is None:
        cuts = auto_cuts(floors, bin_size, min_gap, min_share, max_levels)
    edges = [-1e9] + sorted(cuts) + [1e9]
    return [dict(name=f'Level {i + 1}', z0=edges[i], z1=edges[i + 1]) for i in range(len(edges) - 1)]


def auto_cuts(floors, bin_size, min_gap, min_share, max_levels):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    polys = []
    for f in floors:
        try:
            pg = Polygon([(x, y) for x, y, _ in f['v']]).buffer(0)
        except Exception:
            continue
        if pg.area > 1:
            polys.append((f['z'], pg))
    if not polys:
        return []
    total = sum(pg.area for _, pg in polys)
    lo = min(z for z, _ in polys)
    nb = int((max(z for z, _ in polys) - lo) / bin_size) + 1
    hist = [0.0] * nb
    for z, pg in polys:
        hist[int((z - lo) / bin_size)] += pg.area
    empty = [h < 1e-4 * total for h in hist]
    # clusters = runs of bins separated by >= min_gap of empty bins
    need = max(1, int(round(min_gap / bin_size)))
    clusters, cur, run = [], [0, 0], 0
    for i in range(nb):
        if empty[i]:
            run += 1
            continue
        if run >= need and i > 0:
            clusters.append((cur[0], cur[1]))
            cur = [i, i]
        cur[1] = i
        run = 0
    clusters.append((cur[0], cur[1]))
    # merge small clusters into the one below (the lowest into the one above)
    def area(c):
        return sum(hist[c[0]:c[1] + 1])
    changed = True
    while changed and len(clusters) > 1:
        changed = False
        for k, c in enumerate(clusters):
            if area(c) < min_share * total:
                if k == 0:
                    clusters[1] = (c[0], clusters[1][1])
                else:
                    clusters[k - 1] = (clusters[k - 1][0], c[1])
                del clusters[k]
                changed = True
                break
    # candidate cuts between clusters, kept where floors stack
    cands = []
    for c0, c1 in zip(clusters, clusters[1:]):
        z = lo + ((c0[1] + 1 + c1[0]) / 2.0) * bin_size
        below = unary_union([pg for zz, pg in polys if zz < z])
        above = unary_union([pg for zz, pg in polys if zz >= z and zz < lo + (c1[1] + 1) * bin_size])
        ov = below.intersection(above).area if not below.is_empty and not above.is_empty else 0.0
        # real stacking: a good part of the upper floors lies over lower ones, and that is a sizeable area
        # (crate tops and small ledges over a floor are not a level of their own)
        if ov > 0.5 * above.area and ov > 0.006 * total:
            cands.append((ov, z))
    cands.sort(reverse=True)
    return sorted(z for _, z in cands[:max_levels - 1])


def read_map(path, cuts=None):
    pkg = unrpkg.open_package(path)
    imports = unrpkg.read_imports(pkg)
    models = [e for e in pkg.exports if pkg.class_name(e) == 'Model']
    level_model = max(models, key=lambda e: e['size'])
    floors, walls = [], []
    for pts, n, flags, tex in model_polys(pkg, level_model):
        if flags & (PF_INVISIBLE | PF_FAKEBACKDROP | PF_PORTAL):
            continue
        if flags & PF_NOTSOLID:
            continue  # decals, foliage sheets, glass panes you walk through
        v = [list(map(float, p)) for p in pts]
        if n[2] >= FLOOR_NZ:
            floors.append(dict(v=v, z=sum(p[2] for p in v) / len(v), slope=round(1.0 - n[2], 3)))
        elif abs(n[2]) < FLOOR_NZ:
            walls.append(dict(v=v))

    things, movers, navpts = [], [], {}
    for e in pkg.exports:
        cls = pkg.class_name(e)
        if cls in SKIP or e['size'] <= 0:
            continue
        cat = category(cls)
        is_mover = 'mover' in cls.lower() or cls.lower().endswith('elevator')
        if not cat and not is_mover and cls not in NAV:
            continue
        try:
            props, _ = actor_props(pkg, e)
        except Exception:
            continue
        if props.get('bDeleteMe'):
            continue  # deleted by the mapper but still in the file: the game never shows it
        loc = props.get('Location')
        if loc is None:
            continue
        yaw = (props.get('Rotation') or [0, 0, 0])[1]
        if cls in NAV:
            navpts[e['name']] = dict(cls=cls, loc=loc)
        if is_mover:
            movers.append(mover_shape(pkg, e, props))
            continue
        if not cat:
            continue
        t = dict(kind=cat, cat=cat, cls=cls, name=e['name'], loc=loc, yaw=yaw)
        if cat in ('spawn', 'flag'):
            t['team'] = props.get('TeamNumber', props.get('Team', 0))
        if cat == 'teleporter':
            t['url'] = props.get('URL', '')
            t['tag'] = props.get('Tag', '')
        if cat == 'jumppad':
            t['kick'] = kick_vector(props)
        things.append(t)
    link_teleporters(things)

    links, pruned = [], []
    try:
        for d, s, e2, rad, hgt, fl, pr in read_level_specs(pkg):
            if s in navpts and e2 in navpts:
                (pruned if pr else links).append([s, e2, fl, d] if not pr else [s, e2])
    except Exception as ex:
        print('  path network not read:', ex)

    floors = playable_floors(floors, [t['loc'] for t in things] + [p['loc'] for p in navpts.values()])
    allv = [p for f in floors for p in f['v']]
    bounds = [min(p[i] for p in allv) for i in range(3)] + [max(p[i] for p in allv) for i in range(3)]
    levels = split_levels(floors, cuts)
    return dict(map=os.path.splitext(os.path.basename(path))[0], bounds=bounds, levels=levels, floors=floors,
                walls=walls, things=things, movers=[m for m in movers if m], nav=dict(points=navpts, links=links,
                                                                                    pruned=pruned))


def playable_floors(floors, marks, reach=320.0, zreach=400.0):
    """Drop floor islands nobody plays on (skybox floors, closed-off build leftovers): connected groups of floor
    polygons (touching, or a step apart) that have no item, start or navigation point near them."""
    from shapely.geometry import Point, Polygon
    from shapely.strtree import STRtree
    geoms = []
    for f in floors:
        try:
            geoms.append(Polygon([(x, y) for x, y, _ in f['v']]).buffer(24))
        except Exception:
            geoms.append(Polygon())
    tree = STRtree(geoms)
    parent = list(range(len(floors)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, g in enumerate(geoms):
        if g.is_empty:
            continue
        for j in tree.query(g):
            j = int(j)
            if j > i and abs(floors[i]['z'] - floors[j]['z']) < 260 and g.intersects(geoms[j]):
                parent[find(i)] = find(j)
    keep_roots = set()
    for m in marks:
        pt = Point(m[0], m[1]).buffer(reach)
        for j in tree.query(pt):
            j = int(j)
            if abs(floors[j]['z'] - m[2]) < zreach and geoms[j].intersects(pt):
                keep_roots.add(find(j))
    if not keep_roots:
        return floors
    return [f for i, f in enumerate(floors) if find(i) in keep_roots]


def kick_vector(props):
    """A jump pad's KickVelocity as [x, y, z]. Custom kickers may use the same name for a plain number: then the
    direction is unknown and [0, 0, 0] is returned."""
    kick = props.get('KickVelocity')
    if isinstance(kick, (list, tuple)) and len(kick) == 3:
        return [float(v) for v in kick]
    return [0.0, 0.0, 0.0]


def link_teleporters(things):
    """Teleporter.URL names the Tag of the destination teleporter in the same map ("Tag" or "Map#Tag" leaves it)."""
    by_tag = {}
    for t in things:
        if t['cat'] == 'teleporter' and t.get('tag'):
            by_tag.setdefault(t['tag'].lower(), t)
    for t in things:
        if t['cat'] != 'teleporter':
            continue
        url = (t.get('url') or '').strip()
        if url and '#' not in url and '/' not in url:
            dest = by_tag.get(url.lower())
            if dest is not None and dest is not t:
                t['dest'] = dest['loc']


def mover_shape(pkg, e, props):
    brush = props.get('Brush')
    m = next((x for x in pkg.exports if x['name'] == brush and pkg.class_name(x) == 'Model'), None)
    if m is None:
        return None
    try:
        polys = model_polys(pkg, m, skip_stack=True)
    except Exception:
        return None
    loc = props['Location']
    rot = props.get('Rotation') or [0, 0, 0]
    pivot = props.get('PrePivot') or [0, 0, 0]
    scale = props.get('MainScale')
    pts = []
    for poly, _, _, _ in polys:
        for p in poly:
            q = (p[0] - pivot[0], p[1] - pivot[1], p[2] - pivot[2])
            q = rot_full(q, rot)
            pts.append((q[0] + loc[0], q[1] + loc[1], q[2] + loc[2]))
    if not pts:
        return None
    from shapely.geometry import MultiPoint
    hull = MultiPoint([(x, y) for x, y, _ in pts]).convex_hull
    if hull.geom_type != 'Polygon':
        return None
    travel = [props[k] for k in sorted(props) if k.startswith('KeyPos[')]
    lift = any(abs(t[2]) > 48 and abs(t[2]) > 2 * math.hypot(t[0], t[1]) for t in travel)
    return dict(name=e['name'], cls=pkg.class_name(e), poly=[list(c) for c in hull.exterior.coords],
                z=max(p[2] for p in pts), zmin=min(p[2] for p in pts), travel=travel, lift=lift,
                tag=props.get('Tag', ''))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('map')
    ap.add_argument('out')
    ap.add_argument('--ut')
    ap.add_argument('--levels', default='auto')
    a = ap.parse_args(signed(argv, '--levels'))
    from map_doctor import ut_root_default
    inst = unrpkg.Install(a.ut or ut_root_default())
    cuts = None if a.levels == 'auto' else [float(z) for z in a.levels.split(',') if z.strip()]
    atlas = read_map(inst.find_map(a.map), cuts)
    if not os.path.isfile(a.map):  # a cache file is <GUID>.uxx: keep the map's real name
        atlas['map'] = a.map[:-4] if a.map.lower().endswith('.unr') else a.map
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, 'w') as f:
        json.dump(atlas, f)
    from collections import Counter
    print(atlas['map'], 'floors', len(atlas['floors']), 'walls', len(atlas['walls']),
          'levels', [(round(l['z0']), round(l['z1'])) for l in atlas['levels']])
    print('  things', dict(Counter(t['cat'] for t in atlas['things'])), 'movers', len(atlas['movers']),
          'lifts', sum(m['lift'] for m in atlas['movers']))
    print('  nav points', len(atlas['nav']['points']), 'links', len(atlas['nav']['links']),
          'pruned', len(atlas['nav']['pruned']))


if __name__ == '__main__':
    main()
