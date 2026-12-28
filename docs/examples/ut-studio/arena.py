r"""Example film for UT Studio on a real map: Xan fires a rocket, then a shock beam into its own core.

  python tools\blender\ut_studio_film.py docs\examples\ut-studio\arena.py sheet SHEET.jpg          look at it first
  python tools\blender\ut_studio_film.py docs\examples\ut-studio\arena.py work FOLDER --size 1280x720
  python tools\blender\ut_studio_film.py docs\examples\ut-studio\arena.py sound MIX.wav
  python tools\blender\ut_studio_film.py docs\examples\ut-studio\arena.py join FOLDER OUT.mp4 --audio MIX.wav
  another map or UT folder: put  -- DM-Fractal X:\UT  at the end of each command

Shows a map as a set, figures in the light of its lamps, armour that mirrors the room, lamps with shadows, a rocket that
ends at the first wall, smoke, fire, a beam and a shock core, each with the sound it has in the game and at the moment
the picture gives, a title and a fade at both ends. It looks for a spawn with open space in front of it, so it runs on
most maps. For your own film choose the places yourself (ut_studio_map.py MAP --list, or a floor plan of /map-atlas).
"""
import functools
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, 'tools', 'blender'))
from assetpaths import CFG  # noqa: E402
from ut_studio import Camera, Lamp, Model, move, unit  # noqa: E402
from ut_studio_fx import beam, explosion, flame, orb, trail  # noqa: E402
from ut_studio_guns import gun  # noqa: E402
from ut_studio_map import MapSet  # noqa: E402
from ut_studio_sound import Song, Sound  # noqa: E402
from ut_studio_title import Title  # noqa: E402

MAP = sys.argv[1] if len(sys.argv) > 1 else 'DM-Deck16]['
UT = sys.argv[2] if len(sys.argv) > 2 else CFG.get('utRoot', '')
FPS = 60
BOTPACK, SKINS = os.path.join(UT, 'System', 'Botpack.u'), os.path.join(UT, 'Textures', 'BossSkins.utx')
UP = np.array((0, 0, 1.0))


def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


@functools.lru_cache(None)
def place():
    """-> (floor under a spawn, direction in degrees) with the most open space in front, up to 1100 units"""
    from ut_studio import Stage
    plan = MapSet(Stage(8, 8, 1, 256), MAP, lamps=0, texel=400, textures=False, ut=UT, log=None)
    best = None
    for spawn, turn in plan.places('PlayerStart'):
        ahead = np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn)), 0])
        side = np.cross(UP, ahead)
        room = [np.linalg.norm(plan.first_wall(spawn + 30 * UP, spawn + 30 * UP + way)[0] - spawn - 30 * UP) / full
                for way, full in ((ahead * 1100, 1100), (ahead * -170 + side * 70 + 60 * UP, 194), (side * -150, 150),
                                  (ahead * 240 - side * 125 + 20 * UP, 271))]                  # the camera of the beam
        ground = plan.floor(spawn)
        if ground is not None and (best is None or min(room) > best[0]):
            best = min(room), np.array([*spawn[:2], ground]), turn
    if best is None:
        raise SystemExit(f'{MAP} has no spawn')
    return best[1:]


def fighter(stage, weapon):
    """The set, Xan on his place with a weapon and two lamps that make him readable: warm beside the camera, cool behind"""
    ground, turn = place()
    ahead = np.array([math.cos(math.radians(turn)), math.sin(math.radians(turn)), 0])
    arena = MapSet(stage, MAP, ground + ahead * 200 + 40 * UP, power=0.7, ut=UT)
    mesh = Model.load(BOTPACK, 'Boss', {i: f'{SKINS}:boss{i + 1}' for i in range(4)})
    xan = stage.add(mesh, move(*ground, turn))
    xan.place[2, 3] -= mesh.low('StillLgFr')
    xan.mirror = True
    weapon = xan.hold(gun(BOTPACK, weapon))
    return arena, xan, weapon, ground, ahead, np.cross(UP, ahead)                              # ..., to his left


def rocket(stage):
    arena, xan, weapon, ground, ahead, left = fighter(stage, 'EightHand')
    eye = ground - ahead * 135 + left * 62 + 84 * UP
    lights = arena.lamps + [Lamp(ground - ahead * 60 + left * 130 + 120 * UP, (14, 10, 7), 700, 8),
                            Lamp(ground + ahead * 110 - left * 90 + 150 * UP, (3, 4.5, 8), 700, 8)]
    xan.pose('StillLgFr', 0)
    start, _ = weapon.muzzle()
    hit, wall = arena.first_wall(start, start + ahead * 750)
    wall = -ahead if wall is None else wall
    fired, flight = 0.5, np.linalg.norm(hit - start) / 900
    shell = Model.load(BOTPACK, 'UTRocket', round=1, crease=38)
    size = np.ptp(shell.frames[0], axis=0).max()
    flying = stage.add(shell)

    def tip(t):
        return start + (hit - start) * min(max(t - fired, 0) / flight, 1)
    stage.sounds = [Sound(fired, 'UnrealShare.Eightball.Ignite', -18, at=start),
                    Sound(fired, 'Botpack.RocketLauncher.RocketFly1', -26, at=tip, cut=flight),
                    Sound(fired + flight, 'UnrealShare.General.Explo1', -14, at=hit, sub=0)]
    stage.room = 1.2, -14
    stage.titles, stage.fade = [Title(MAP, 0.2, 2.6)], (0.4, 0)

    def scene(t):
        since, blast = t - fired, t - fired - flight
        kick = math.exp(-since * 9) * min(since * 40, 1) if since > 0 else 0
        xan.place[:3, 3] = ground - ahead * 5 * kick - UP * shell_low
        nose, way = tip(t), min(max(since, 0) / flight, 1)
        flying.hidden = not 0 < since < flight
        flying.place = move(*nose, place()[1], 26 / size)
        stage.lamps, stage.effects = list(lights), []
        if 0 < since < flight:
            stage.lamps.append(Lamp(nose - ahead * 22, (30, 15, 6), 420, 5))
            stage.effects.append(flame(nose - ahead * 12, nose - ahead * 52, 4, 1.5, 2, age=t))
        if since > 0 and way * 900 > 10:
            tail = [nose - ahead * (14 + d) for d in np.linspace(0, max(way * np.linalg.norm(hit - start) - 20, 1), 9)]
            old = max(blast, 0)                          # the smoke at the wall grows as wide as the rest
            stage.effects += trail(tail, 4 + 13 * ease(old / 0.5), 17 + 8 * old, 0.8 * math.exp(-old * 2.5), age=since,
                                   lumps=20)
        if 0 < since < 0.12:
            stage.effects.append(flame(start, start + ahead * 45, 9, 4, 3 * (1 - since / 0.12), age=t))
        effects, light = explosion(hit + wall * 20, blast, 1.4)
        stage.effects += effects
        stage.lamps += light
        shake = 3 * math.exp(-blast * 5) * np.array([math.sin(blast * 61), math.sin(blast * 73)]) if blast > 0 else (0, 0)
        at = ground + ahead * 420 + 58 * UP + left * shake[0] + UP * shake[1]
        return Camera(eye + ahead * 14 * ease(t / 3), at, 62, blur=0.8, focus=260)
    shell_low = xan.model.low('StillLgFr')
    return scene


def shock(stage):
    arena, xan, weapon, ground, ahead, left = fighter(stage, 'ASMD2hand')
    lights = arena.lamps + [Lamp(ground + ahead * 120 - left * 110 + 90 * UP, (13, 9, 6), 700, 8),
                            Lamp(ground - ahead * 90 + left * 80 + 130 * UP, (7, 10, 20), 700, 8)]
    xan.pose('StillLgFr', 0)
    start, _ = weapon.muzzle()
    meet = 1.1                                           # the beam meets the core
    stage.sounds = [Sound(0, 'UnrealShare.ASMD.TazerAltFire', -21, at=start),
                    Sound(meet - 0.06, 'UnrealShare.ASMD.TazerFire', -19, at=start),
                    Sound(meet, 'UnrealShare.General.SpecialExpl', -14, at=start + ahead * 75, up=-9, sub=-3)]
    stage.room, stage.fade = (1.2, -14), (0, 0.6)

    def scene(t):
        xan.pose('StillLgFr', 0)
        core = start + ahead * (25 + 50 * min(t / 1.0, 1))
        since = t - meet
        stage.lamps, stage.effects = list(lights), []
        if since < 0:
            stage.effects.append(orb(core, 13 * ease(t / 0.15), 1.4, age=t))
            stage.lamps.append(Lamp(core, (9, 5, 24), 420, 6))
        else:
            fade = math.exp(-since * 3.2) * ease((1.4 - since) / 0.5)
            stage.effects.append(orb(core, 14 + 62 * (1 - math.exp(-since * 5)), 1.4 * fade, age=t))
            stage.lamps.append(Lamp(core, (20 * fade, 11 * fade, 50 * fade), 700, 8))
        if 0 < since + 0.06 < 0.4:
            stage.effects.append(beam(start, core, 1.3, 2.5 * (1 - (since + 0.06) / 0.4), turns=3, around=5, age=t))
        eye = ground + ahead * (205 - 16 * t) - left * (105 - 6 * t) + 50 * UP
        at, face = ground + ahead * 55 + 50 * UP, ground + 62 * UP
        return Camera(eye, at, 50, blur=1, focus=float((face - eye) @ unit(at - eye)))         # sharp at the face
    return scene


SHOTS = [('rocket', 3.0, rocket), ('shock', 2.4, shock)]
MUSIC = [Song('Godown', -23)]                            # what the game plays on DM-Deck16][
