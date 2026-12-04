"""Draw one bot's mind over a rendered UT frame (test/style frames for INSIDE THE MIND).

  python mind_overlay.py MIND.json FRAME.png OUT.png --t 79.26 --bot 1
         --pose "loc=x,y,z|rot=pitch,yaw,roll|fov=90"     (a DD|POSE line from DDCam pose=1; extra fields ignored)

Projects the logged world points with the exact camera pose (UT: X forward, Y right, Z up, 65536 units = 360 deg,
horizontal FOV) and draws: the bot's state above it, its route to Destination, the enemy where the bot last saw it
(ghost) and where it really is. Lines may run through walls on purpose (the mind's X-ray).
"""
import argparse
import json
import math

from PIL import Image, ImageDraw, ImageFont

FONT = 'C:/Windows/Fonts/bahnschrift.ttf'
STATE_WORDS = {
    'Roaming': 'ROAMING', 'Wandering': 'WANDERING', 'Acquisition': 'ACQUIRING', 'Attacking': 'ATTACKING',
    'TacticalMove': 'TACTICAL MOVE', 'Charging': 'CHARGING', 'Hunting': 'HUNTING', 'StakeOut': 'STAKING OUT',
    'Retreating': 'RETREATING', 'Fallback': 'FALLING BACK', 'Holding': 'HOLDING', 'Hold': 'HOLDING',
    'RangedAttack': 'RANGED ATTACK', 'ImpactJumping': 'IMPACT JUMP', 'TakeHit': 'HIT', 'Dying': 'DYING',
}
TEAM = [(235, 70, 60), (70, 140, 255)]
GHOST = (255, 255, 255)


def parse_pose(s):
    kv = dict(p.split('=', 1) for p in s.split('|') if '=' in p)
    loc = [float(v) for v in kv['loc'].split(',')]
    pitch, yaw, roll = (float(v) for v in kv['rot'].split(','))
    return loc, pitch, yaw, roll, float(kv.get('fov', 90))


class Cam:
    def __init__(self, pose, w, h):
        self.loc, pitch, yaw, roll, fov = pose
        if pitch > 32768:
            pitch -= 65536
        p, y, r = (a * math.pi / 32768 for a in (pitch, yaw, roll))
        self.f = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
        # UT GetAxes for roll 0 (roll is applied as a rotation of right/up around forward)
        right0 = (-math.sin(y), math.cos(y), 0.0)
        up0 = (-math.sin(p) * math.cos(y), -math.sin(p) * math.sin(y), math.cos(p))
        self.r = tuple(math.cos(r) * a + math.sin(r) * b for a, b in zip(right0, up0))
        self.u = tuple(math.cos(r) * b - math.sin(r) * a for a, b in zip(right0, up0))
        self.w, self.h = w, h
        self.k = (w / 2) / math.tan(math.radians(fov) / 2)

    def project(self, pt):
        d = [a - b for a, b in zip(pt, self.loc)]
        z = sum(a * b for a, b in zip(d, self.f))
        if z < 8:
            return None
        x = sum(a * b for a, b in zip(d, self.r))
        y = sum(a * b for a, b in zip(d, self.u))
        return (self.w / 2 + x / z * self.k, self.h / 2 - y / z * self.k, z)


def at(samples, t):
    return min(samples, key=lambda s: abs(s['t'] - t))


def line(draw, cam, a, b, fill, width, dash=0, steps=40):
    """Draw a world-space segment, clipped where it goes behind the camera; dash = on/off length in px."""
    pts = [cam.project([a[i] + (b[i] - a[i]) * k / steps for i in range(3)]) for k in range(steps + 1)]
    run, acc = 0.0, 0.0
    for p, q in zip(pts, pts[1:]):
        if p is None or q is None:
            continue
        seg = math.dist(p[:2], q[:2])
        if dash:
            on = int(run // dash) % 2 == 0
            run += seg
            if not on:
                continue
        draw.line([p[:2], q[:2]], fill=fill, width=width)
        acc += seg


def label(draw, xy, big, small, color, size):
    fb = ImageFont.truetype(FONT, size)
    fs = ImageFont.truetype(FONT, int(size * 0.42))
    x, y = xy
    bw = draw.textlength(big, font=fb)
    draw.text((x - bw / 2 + 2, y + 2), big, font=fb, fill=(0, 0, 0, 150))
    draw.text((x - bw / 2, y), big, font=fb, fill=color)
    if small:
        sw = draw.textlength(small, font=fs)
        draw.text((x - sw / 2 + 1, y + size * 1.08 + 1), small, font=fs, fill=(0, 0, 0, 150))
        draw.text((x - sw / 2, y + size * 1.08), small, font=fs, fill=(235, 235, 235))


def ring(draw, p, rad, fill, width):
    draw.ellipse([p[0] - rad, p[1] - rad, p[0] + rad, p[1] + rad], outline=fill, width=width)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mind')
    ap.add_argument('frame')
    ap.add_argument('out')
    ap.add_argument('--t', type=float, required=True)
    ap.add_argument('--bot', required=True)
    ap.add_argument('--pose', required=True)
    a = ap.parse_args()
    d = json.load(open(a.mind, encoding='utf-8'))
    img = Image.open(a.frame).convert('RGBA')
    over = Image.new('RGBA', img.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(over)
    cam = Cam(parse_pose(a.pose), *img.size)
    s = at(d['samples'][a.bot], a.t)
    me = d['bots'][a.bot]
    col = TEAM[int(me['team']) % 2]
    sc = img.size[0] / 1920
    loc = s['loc']
    # route: where its legs are taking it (Destination / MoveTarget)
    if 'dest' in s:
        line(dr, cam, [loc[0], loc[1], loc[2] - 30], [s['dest'][0], s['dest'][1], s['dest'][2] - 30],
             col + (230,), max(2, int(4 * sc)))
        pd = cam.project(s['dest'])
        if pd:
            ring(dr, (pd[0], pd[1]), 10 * sc, col + (230,), max(2, int(3 * sc)))
    # enemy: belief (last seen) vs reality
    en = s.get('en', '-')
    if en != '-' and en in d['samples']:
        ename = d['bots'].get(en, {}).get('name', en)
        pron = 'she' if 'Female' in d['bots'].get(en, {}).get('class', '') else 'he'
        real = at(d['samples'][en], a.t)['loc']
        ls = s.get('ls')
        if ls:
            line(dr, cam, loc, ls, GHOST + (200,), max(1, int(2 * sc)), dash=14 * sc)
            pg = cam.project(ls)
            if pg:
                ring(dr, (pg[0], pg[1]), 26 * sc * 600 / max(pg[2], 300), GHOST + (220,), max(1, int(2 * sc)))
                ago = a.t - s['lst'] if 'lst' in s else 0
                label(dr, (pg[0], pg[1] - 70 * sc), ename.upper(), f'last seen here {ago:.1f} s ago', GHOST + (235,),
                      int(30 * sc))
        pr = cam.project(real)
        if pr:
            ring(dr, (pr[0], pr[1]), 30 * sc * 600 / max(pr[2], 300), TEAM[1 - int(me['team']) % 2] + (240,),
                 max(2, int(3 * sc)))
            label(dr, (pr[0], pr[1] - 80 * sc), ename.upper(), f'where {pron} really is', TEAM[1 - int(me['team']) % 2] + (240,),
                  int(26 * sc))
    # the state, above the bot
    head = cam.project([loc[0], loc[1], loc[2] + 70])
    if head:
        word = STATE_WORDS.get(s['st'], s['st'].upper())
        orders = s.get('ord', '')
        label(dr, (head[0], head[1] - 92 * sc), word, f"{me['name']}  ·  orders: {orders.lower()}", (255, 255, 255, 255),
              int(54 * sc))
    Image.alpha_composite(img, over).convert('RGB').save(a.out)
    print('wrote', a.out, 'state', s['st'], 'sample t', s['t'])


if __name__ == '__main__':
    main()
