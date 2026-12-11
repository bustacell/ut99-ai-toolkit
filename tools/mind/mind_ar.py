"""3D world-space overlays for in-game frames: a bot's collision cylinder and headshot slice, and a shock blast sphere.

Every shape is projected through the frame's camera (mind_overlay.Cam, from the pose logged with the frame), so the
lines sit on the real geometry of the picture instead of being drawn flat on top of it. Units are Unreal units (uu);
the pixel size comes from the canvas the caller draws on.

  from PIL import Image, ImageDraw
  from mind_ar import cam_for, draw_hitbox, draw_shock_sphere
  cam = cam_for(pose_line, width, height)
  img = Image.new('RGBA', (width, height), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
  draw_hitbox(d, cam, bot_location)            # R 17 x H 78 uu, top 19% (z > +24.18) marked as the headshot slice
  draw_shock_sphere(d, cam, blast_centre, r)   # 70 uu plasma, expanding up to 250 uu SuperExplosion

Values checked against UT99's source (Botpack HumanBotPlus: CollisionRadius 17, CollisionHeight 39; ShockRifle trace
range and the SuperExplosion radius of the shock projectile). The on-screen wording is the toolkit's own.
"""
import math
import os

from PIL import ImageFont

from mind_overlay import Cam, parse_pose

CYAN = (82, 212, 255)
AMBER = (255, 182, 42)
WHITE = (238, 244, 250)
DIM = (170, 184, 200)

HITBOX_RADIUS = 17.0
HITBOX_HALF_HEIGHT = 39.0
HEAD_FRACTION = 0.62          # z above 0.62 * 39 = +24.18 uu is the headshot slice (top 19% of the 78 uu cylinder)
PLASMA_RADIUS = 70.0
SUPER_RADIUS = 250.0


def cam_for(pose_line, width, height):
    """The camera for one logged pose line (`loc=..|rot=..|fov=..`), projecting into a width x height canvas."""
    return Cam(parse_pose(pose_line), width, height)


def load_font(size):
    """A TrueType font when one can be found (MIND_AR_FONT, else a common system face), else PIL's default."""
    names = [os.environ.get('MIND_AR_FONT', ''), 'bahnschrift.ttf', 'segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf']
    for name in names:
        if not name:
            continue
        for path in (name, os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts', name)):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:          # Pillow older than 10.1
        return ImageFont.load_default()


def _col(rgb, alpha):
    return tuple(rgb[:3]) + (max(0, min(255, int(alpha))),)


def polyline(d, pts, fill, width=2):
    pts = [p for p in pts if p is not None]
    if len(pts) >= 2:
        d.line([(x, y) for x, y, *_ in pts], fill=fill, width=width, joint='curve')


def world_ring(d, cam, centre, radius, z_off, fill, width=2, segs=36, poly_fill=None):
    """A horizontal circle around `centre` at height z_off. Returns its projected points, or None if any is behind."""
    pts = []
    for k in range(segs + 1):
        ang = 2 * math.pi * k / segs
        p = cam.project([centre[0] + radius * math.cos(ang), centre[1] + radius * math.sin(ang), centre[2] + z_off])
        if p is None:
            return None
        pts.append(p)
    if poly_fill:
        d.polygon([(x, y) for x, y, *_ in pts[:-1]], fill=poly_fill)
    polyline(d, pts, fill, width)
    return pts


def draw_hitbox(d, cam, loc, radius=HITBOX_RADIUS, half_height=HITBOX_HALF_HEIGHT, head_fraction=HEAD_FRACTION,
                alpha=1.0, labels=True, font_size=22):
    """The collision cylinder of a bot standing at `loc` (its centre), with the headshot slice shaded amber.

    `font_size` sets the label size in pixels; the geometry always comes from the camera.
    """
    a = max(0.0, min(1.0, alpha))
    if a <= 0.02:
        return
    z_split = head_fraction * half_height
    body, head = _col(CYAN, 215 * a), _col(AMBER, 245 * a)
    p_bot = world_ring(d, cam, loc, radius, -half_height, body, 2, poly_fill=_col(CYAN, 22 * a))
    p_mid = world_ring(d, cam, loc, radius, 0.0, _col(CYAN, 110 * a), 1)
    p_split = world_ring(d, cam, loc, radius, z_split, head, 3, poly_fill=_col(AMBER, 55 * a))
    p_top = world_ring(d, cam, loc, radius, half_height, head, 3, poly_fill=_col(AMBER, 55 * a))
    if not (p_bot and p_split and p_top):
        return
    for k in range(0, 36, 4):                       # eight vertical ribs, the top slice in amber
        polyline(d, [p_bot[k], p_split[k]], _col(CYAN, 155 * a), 1)
        polyline(d, [p_split[k], p_top[k]], _col(AMBER, 235 * a), 2)
    xs = [p[0] for p in p_top]
    i_l, i_r = min(range(len(xs)), key=xs.__getitem__), max(range(len(xs)), key=xs.__getitem__)
    d.polygon([(p[0], p[1]) for p in (p_split[i_l], p_top[i_l], p_top[i_r], p_split[i_r])], fill=_col(AMBER, 48 * a))
    if labels:
        f_big, f_small = load_font(font_size), load_font(max(8, font_size * 13 // 22))
        top_r, split_r = p_top[i_r], p_split[i_r]
        hy = (top_r[1] + split_r[1]) * 0.5
        hx = max(top_r[0], split_r[0]) + 14
        polyline(d, [(hx, top_r[1]), (hx + 10, top_r[1]), (hx + 10, split_r[1]), (hx, split_r[1])],
                 _col(AMBER, 235 * a), 2)
        polyline(d, [(hx + 10, hy), (hx + 52, hy)], _col(AMBER, 235 * a), 2)
        d.text((hx + 62, hy - 22), 'HEADSHOT SLICE  TOP 19%', font=f_big, fill=_col(AMBER, 250 * a))
        d.text((hx + 62, hy + 8), 'z above +24.18 uu', font=f_small, fill=_col(WHITE, 215 * a))
        by = (split_r[1] + p_bot[i_r][1]) * 0.5
        bx = min(p_bot[i_l][0], p_split[i_l][0]) - 14
        polyline(d, [(bx, split_r[1]), (bx - 10, split_r[1]), (bx - 10, p_bot[i_l][1]), (bx, p_bot[i_l][1])],
                 _col(CYAN, 200 * a), 2)
        polyline(d, [(bx - 10, by), (bx - 52, by)], _col(CYAN, 200 * a), 2)
        d.text((bx - 62, by - 20), 'BODY CYLINDER', font=f_big, fill=_col(CYAN, 240 * a), anchor='ra')
        d.text((bx - 62, by + 8), 'radius 17 uu  height 78 uu', font=f_small, fill=_col(WHITE, 205 * a), anchor='ra')


def draw_shock_sphere(d, cam, centre, radius_now, normal=PLASMA_RADIUS, super_max=SUPER_RADIUS, alpha=1.0,
                      labels=True, font_size=24):
    """A shock blast drawn as three great circles (plus two meridians) around `centre`.

    The amber sphere is the normal plasma blast (70 uu). The cyan one is the SuperExplosion, growing from the centre
    up to 250 uu. Pass `radius_now` as the current blast radius in uu.
    """
    a = max(0.0, min(1.0, alpha))
    if a <= 0.02:
        return

    def great_circle(r, plane, segs):
        pts = []
        for k in range(segs + 1):
            ang = 2 * math.pi * k / segs
            c, s = math.cos(ang), math.sin(ang)
            if plane == 'xy':
                w = (centre[0] + r * c, centre[1] + r * s, centre[2])
            elif plane == 'xz':
                w = (centre[0] + r * c, centre[1], centre[2] + r * s)
            elif plane == 'yz':
                w = (centre[0], centre[1] + r * c, centre[2] + r * s)
            else:                                      # 45-degree meridian
                w = (centre[0] + r * c * 0.707, centre[1] + r * c * 0.707, centre[2] + r * s)
            p = cam.project(w)
            if p:
                pts.append(p)
        return pts if len(pts) > 8 else []

    for plane in ('xy', 'xz', 'yz'):
        polyline(d, great_circle(normal, plane, 36), _col(AMBER, 180 * a), 2)
    r = min(radius_now, super_max)
    for plane in ('xy', 'xz', 'yz'):
        polyline(d, great_circle(r, plane, 48), _col(CYAN, 235 * a), 3)
    for sgn in (-1, 1):
        pts = []
        for k in range(49):
            ang = 2 * math.pi * k / 48
            c, s = math.cos(ang), math.sin(ang)
            p = cam.project((centre[0] + r * c * 0.707, centre[1] + sgn * r * c * 0.707, centre[2] + r * s))
            if p:
                pts.append(p)
        if len(pts) > 8:
            polyline(d, pts, _col(CYAN, 130 * a), 1)
    pc = cam.project(centre)
    if pc is None:
        return
    d.ellipse([pc[0] - 5, pc[1] - 5, pc[0] + 5, pc[1] + 5], fill=_col(WHITE, 240 * a))
    pe = cam.project((centre[0] + r, centre[1], centre[2]))
    if pe:
        polyline(d, [pc, pe], _col(CYAN, 210 * a), 2)
    if labels:
        side = 'la' if pc[0] < cam.w * 0.55 else 'ra'          # label on the side with more room
        x = pc[0] + (60 if side == 'la' else -60)
        y = pc[1] - 145
        d.text((x, y), f'{int(round(r))} UU BLAST', font=load_font(font_size), fill=_col(CYAN, 250 * a), anchor=side)
        d.text((x, y + 34), f'SUPER EXPLOSION up to {int(super_max)} uu  /  plasma {int(normal)} uu',
               font=load_font(max(8, font_size * 14 // 24)), fill=_col(DIM, 220 * a), anchor=side)
