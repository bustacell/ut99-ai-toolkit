"""INSIDE THE MIND style frames: draw a bot's mind over in-engine frames grabbed with Grab-MindFrame.ps1.

  python mind_style.py SPEC.json

SPEC: {"out": "A_style.png", "kind": "meet" | "belief" | "duel", "mind": "x.mind.json", "chapter": "01|MEET THE MIND",
       "shots": [{"png": "A.png", "pose": "A.pose.txt", "bot": "1"}],          # duel: two shots (left, right)
       "ghost": [x, y, z]}                                                      # belief: where the in-engine ghost is
One type family (Bahnschrift: bold condensed for the state word, light tracked caps for labels), hairlines and elbow
leaders instead of plates, colours: cold white, team red/blue, belief gold (= the ghost's shield-belt shell).
Everything shown comes from the logged mind (state, orders, enemy, last-seen spot, relative strength) and the
frame's own pose line (camera + every player's exact position in that frame). Drawn at 2x and scaled down.
"""
import json
import math
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from mind_overlay import Cam, parse_pose

FONT = 'C:/Windows/Fonts/bahnschrift.ttf'
WHITE = (236, 240, 244)
DIM = (196, 204, 212)
GOLD = (255, 196, 72)
FEAR = (255, 92, 92)
TEAM = [(236, 78, 64), (78, 150, 255)]
SS = 2                     # supersampling
WORD = {'Roaming': 'ROAMING', 'Wandering': 'WANDERING', 'Acquisition': 'ACQUIRING', 'Attacking': 'ATTACKING',
        'TacticalMove': 'TACTICAL MOVE', 'Charging': 'CHARGING', 'Hunting': 'HUNTING', 'StakeOut': 'STAKING OUT',
        'Retreating': 'RETREATING', 'Fallback': 'FALLING BACK', 'Holding': 'HOLDING', 'RangedAttack': 'RANGED ATTACK',
        'TakeHit': 'HIT', 'FallingState': 'FALLING'}
WEAPON = {'UT_FlakCannon': 'Flak Cannon', 'enforcer': 'Enforcer', 'doubleenforcer': 'Double Enforcer',
          'UT_Eightball': 'Rocket Launcher', 'minigun2': 'Minigun', 'ShockRifle': 'Shock Rifle', 'PulseGun': 'Pulse Gun',
          'ut_biorifle': 'Bio Rifle', 'Ripper': 'Ripper', 'SniperRifle': 'Sniper Rifle', 'ImpactHammer': 'Impact Hammer',
          'Translocator': 'Translocator', 'WarheadLauncher': 'Redeemer'}


def font(size, style='Regular'):
    f = ImageFont.truetype(FONT, int(size * SS))
    f.set_variation_by_name(style)
    return f


def text(d, xy, s, size, style='Regular', fill=WHITE, track=0.0, anchor='l'):
    """Draw s with letter spacing `track` (em); anchor l / r / m on x; y is the cap top. Returns the width (1x px)."""
    f = font(size, style)
    x, y = xy[0] * SS, xy[1] * SS
    w = sum(d.textlength(ch, font=f) for ch in s) + track * size * SS * max(len(s) - 1, 0)
    if anchor == 'r':
        x -= w
    elif anchor == 'm':
        x -= w / 2
    asc = f.getbbox('H')[1]
    for ch in s:
        d.text((x, y - asc), ch, font=f, fill=fill)
        x += d.textlength(ch, font=f) + track * size * SS
    return w / SS


def line(d, pts, fill, width=1.0):
    d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=max(1, int(round(width * SS))), joint='curve')


def dot(d, xy, r, fill=None, outline=None, width=1.0):
    x, y = xy[0] * SS, xy[1] * SS
    d.ellipse([x - r * SS, y - r * SS, x + r * SS, y + r * SS], fill=fill, outline=outline,
              width=max(1, int(width * SS)))


def pawns(pose):
    kv = dict(p.split('=', 1) for p in pose.split('|') if '=' in p)
    out = {}
    for e in filter(None, kv.get('pawns', '').split(';')):
        i, loc, yaw = e.split(':')
        out[i] = ([int(v) for v in loc.split(',')], int(yaw))
    return out


def near(samples, t):
    return min(samples, key=lambda s: abs(s['t'] - t))


def callout(d, head, big, small, color, side=1, rise=120, run=46, big_size=74, tiny=None, down=False, a=1.0):
    """Elbow leader from a head up (or from the feet down) and sideways; the state word on the shelf (under it when
    down), a light line next to it. a = opacity 0..1 (fades)."""
    if a <= 0.01:
        return
    A = lambda v: (int(v * a),)  # noqa: E731
    x, y = head
    ey = y + rise if down else y - rise
    ex = x + side * run
    dot(d, (x, y), 3.2, outline=color + A(255), width=1.6)
    line(d, [(x, y + (4 if down else -4)), (x, ey), (ex, ey)], color + A(235), 1.4)
    ax = 'l' if side > 0 else 'r'
    tx = ex + side * 10
    if down:
        text(d, (tx, ey - 8), small or '', 19, 'Light', WHITE + A(235), 0.14, ax)
        text(d, (tx, ey + 22), big, big_size, 'Bold Condensed', WHITE + A(255), 0.01, ax)
        if tiny:
            text(d, (tx, ey + 30 + big_size), tiny, 16, 'Light', DIM + A(220), 0.14, ax)
        return
    text(d, (tx, ey - big_size * 0.98), big, big_size, 'Bold Condensed', WHITE + A(255), 0.01, ax)
    if small:
        text(d, (tx, ey + 12), small, 19, 'Light', WHITE + A(235), 0.14, ax)
    if tiny:
        text(d, (tx, ey + 40), tiny, 16, 'Light', DIM + A(220), 0.14, ax)


def lock(d, a, b, color, gap=18):
    """Target line between two heads, kept clear of both ends, with a small open ring at the target."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1
    ux, uy = dx / n, dy / n
    line(d, [(a[0] + ux * gap, a[1] + uy * gap), (b[0] - ux * gap, b[1] - uy * gap)], color + (150,), 1.1)
    dot(d, b, gap * 0.6, outline=color + (230,), width=1.4)


def chapter(d, num, title):
    text(d, (64, 58), num, 15, 'Light', WHITE + (230,), 0.3)
    line(d, [(96, 66), (150, 66)], WHITE + (170,), 1)
    text(d, (162, 58), title, 15, 'Light', WHITE + (230,), 0.3)


def floor_dots(d, cam, pts, color):
    """Footprints along the bot's next seconds of travel (where its legs will take it)."""
    n = len(pts)
    for k, p in enumerate(pts):
        q = cam.project([p[0], p[1], p[2] - 38])
        if not q:
            continue
        r = max(1.8, min(7.0, 2600 / q[2]))
        a = int(235 * (1 - k / (n + 2)))
        dot(d, (q[0], q[1]), r, fill=color + (a,))


def head_of(cam, loc, tall=44):
    return cam.project([loc[0], loc[1], loc[2] + tall])


def compose(png, draw_fn):
    img = Image.open(png).convert('RGBA')
    w, h = img.size
    over = Image.new('RGBA', (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    # a soft bottom vignette so light type reads on bright floors
    shade = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(h):
        a = int(110 * max(0, (y - h * 0.62) / (h * 0.38)) ** 1.6 + 70 * max(0, (h * 0.22 - y) / (h * 0.22)) ** 1.6)
        sd.line([(0, y), (w, y)], fill=(0, 0, 0, a))
    img = Image.alpha_composite(img, shade)
    draw_fn(d, w, h)
    return Image.alpha_composite(img, halo(over, w, h))


def halo(over, w, h):
    """Scale the 2x overlay down and put a soft dark glow under every line and letter (readable on bright floors
    without plates)."""
    over = over.resize((w, h), Image.LANCZOS)
    a = over.getchannel('A').filter(ImageFilter.GaussianBlur(5)).point(lambda v: min(255, int(v * 1.6)))
    shadow = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    shadow.putalpha(a.point(lambda v: int(v * 0.8)))
    return Image.alpha_composite(shadow, over)


def load_shot(spec_shot, mind):
    pose = open(spec_shot['pose'], encoding='ascii').read().strip()
    cam_pose = parse_pose(pose)
    t = float(dict(p.split('=', 1) for p in pose.split('|') if '=' in p)['t'])
    return pose, cam_pose, t


def meet(spec, mind):
    sh = spec['shots'][0]
    pose, cp, t = load_shot(sh, mind)
    bot = sh['bot']
    me = mind['bots'][bot]
    col = TEAM[int(me['team']) % 2]
    s = near(mind['samples'][bot], t)
    loc = pawns(pose)[bot][0]
    fut = [near(mind['samples'][bot], t + 0.12 * k)['loc'] for k in range(1, 22)]

    def draw(d, w, h):
        cam = Cam(cp, w, h)
        floor_dots(d, cam, fut, col)
        if s.get('mtloc'):
            q = cam.project(s['mtloc'])
            if q:
                x, y = q[0], q[1]
                r = 9
                line(d, [(x, y - r), (x + r, y), (x, y + r), (x - r, y), (x, y - r)], col + (240,), 1.6)
                text(d, (x + 16, y - 6), s['mt'].replace('PathNode', 'PATH NODE ').upper(), 14, 'Light', WHITE + (220,),
                     0.2)
        hd = head_of(cam, loc)
        orders = s.get('ord', '').upper()
        callout(d, (hd[0], hd[1]), WORD.get(s['st'], s['st'].upper()), f"{me['name'].upper()}   ·   NO ENEMY IN MIND",
                col, side=1, tiny=f"ORDERS  {orders}")
        chapter(d, '01', 'MEET THE MIND')
        # who he is: the real personality numbers the game gave him
        x0, y0 = 64, h - 210
        text(d, (x0, y0), me['name'].upper(), 44, 'Light', WHITE + (255,), 0.18)
        rows = [('SKILL', float(me['skill']) / 3, f"{float(me['skill']):.0f} / 3"),
                ('ACCURACY', float(me['acc']), f"{float(me['acc']):.2f}"),
                ('AGGRESSION', float(me['aggr']), f"{float(me['aggr']):.2f}"),
                ('STRAFING', float(me['strafe']), f"{float(me['strafe']):.2f}")]
        for k, (lab, v, val) in enumerate(rows):
            yy = y0 + 66 + k * 26
            text(d, (x0, yy), lab, 13, 'Light', DIM + (235,), 0.28)
            line(d, [(x0 + 120, yy + 6), (x0 + 300, yy + 6)], WHITE + (70,), 1)
            line(d, [(x0 + 120, yy + 6), (x0 + 120 + 180 * max(0.02, min(1, v)), yy + 6)], col + (255,), 2.2)
            text(d, (x0 + 314, yy), val, 13, 'Regular', WHITE + (235,), 0.1)
    return compose(sh['png'], draw)


def belief(spec, mind):
    sh = spec['shots'][0]
    pose, cp, t = load_shot(sh, mind)
    bot = sh['bot']
    me = mind['bots'][bot]
    col = TEAM[int(me['team']) % 2]
    s = near(mind['samples'][bot], t)
    en = s['en']
    other = mind['bots'][en]
    P = pawns(pose)
    loc, eloc = P[bot][0], P[en][0]
    ghost = spec['ghost']
    ago = t - s['lst']

    def draw(d, w, h):
        cam = Cam(cp, w, h)
        hd, eh = head_of(cam, loc), head_of(cam, eloc, 58)
        g = cam.project([ghost[0], ghost[1], ghost[2] + 58])
        gf = cam.project([ghost[0], ghost[1], ghost[2] - 38])
        # his belief: a dashed gold thread from his head to the remembered spot
        if hd and g:
            n = 60
            for k in range(0, n, 2):
                a = [hd[0] + (g[0] - hd[0]) * k / n, hd[1] + (g[1] - hd[1]) * k / n]
                b = [hd[0] + (g[0] - hd[0]) * (k + 1) / n, hd[1] + (g[1] - hd[1]) * (k + 1) / n]
                line(d, [a, b], GOLD + (200,), 1.3)
        if g:
            dot(d, (gf[0], gf[1]), 26, outline=GOLD + (200,), width=1.2)
            callout(d, (g[0], g[1]), 'XAN?' if other['name'] == 'Xan' else other['name'].upper() + '?',
                    f"WHERE {me['name'].upper()} THINKS HE IS", GOLD, side=1, rise=150, run=40, big_size=58,
                    tiny=f"LAST SEEN {ago:.1f} S AGO")
        ef = cam.project([eloc[0], eloc[1], eloc[2] - 38])
        if ef:
            callout(d, (ef[0], ef[1]), other['name'].upper(), 'WHERE HE REALLY IS', TEAM[1 - int(me['team']) % 2],
                    side=-1, rise=150, run=40, big_size=58, down=True)
        if hd:
            callout(d, (hd[0], hd[1]), WORD.get(s['st'], s['st'].upper()), f"{me['name'].upper()}   ·   CAN'T SEE "
                    f"{other['name'].upper()}", col, side=-1, rise=260, run=50)
        chapter(d, '03', 'BELIEF')
    return compose(sh['png'], draw)


def duel(spec, mind):
    halves = []
    for sh in spec['shots']:
        pose, cp, t = load_shot(sh, mind)
        bot = sh['bot']
        me = mind['bots'][bot]
        s = near(mind['samples'][bot], t)
        en = s['en']
        P = pawns(pose)
        skill = float(me['skill'])
        aggr = float(me['aggr'])
        nerve = aggr + 0.2 - skill * 0.06       # DeathMatchPlus.AssessBotAttitude: fear if strength > this
        rs = s.get('rs', 0.0)
        col = TEAM[int(me['team']) % 2]
        afraid = rs > nerve

        rise = sh.get('rise', 100)

        def draw(d, w, h, cp=cp, P=P, bot=bot, me=me, s=s, en=en, nerve=nerve, rs=rs, col=col, afraid=afraid,
                 rise=rise):
            cam = Cam(cp, w, h)
            hd = head_of(cam, P[bot][0], 40)
            eh = head_of(cam, P[en][0], 40) if en in P else None
            cx = w / 2
            if hd and eh:
                lock(d, hd, eh, TEAM[1 - int(me['team']) % 2])
                text(d, (eh[0], eh[1] - 44), mind['bots'][en]['name'].upper(), 15, 'Light', WHITE + (235,), 0.3, 'm')
            if hd:
                callout(d, (hd[0], hd[1]), WORD.get(s['st'], s['st'].upper()), me['name'].upper(), col,
                        side=-1, rise=rise, run=80, big_size=70,
                        tiny=f"HEALTH {int(s['hp'])}   ·   {WEAPON.get(s.get('wp', ''), s.get('wp', '')).upper()}")
            # the nerve test, drawn as a scale: his opinion of the enemy (relative strength) against his nerve
            x0, x1, y = cx - 300, cx + 300, 190
            lo, hi = -1.0, 1.5
            X = lambda v: x0 + (x1 - x0) * (min(max(v, lo), hi) - lo) / (hi - lo)  # noqa: E731
            line(d, [(x0, y), (x1, y)], WHITE + (110,), 1)
            line(d, [(X(nerve), y - 16), (X(nerve), y + 16)], WHITE + (255,), 1.6)
            text(d, (X(nerve), y + 26), f"NERVE {nerve:.2f}", 13, 'Light', WHITE + (230,), 0.25, 'm')
            mk = FEAR if afraid else col
            line(d, [(X(min(rs, nerve)), y), (X(rs), y)], mk + (255,), 3)
            dot(d, (X(rs), y), 6, fill=mk + (255,))
            text(d, (X(rs), y - 40), f"{rs:+.2f}", 15, 'Regular', mk + (255,), 0.08, 'm')
            text(d, (x0, y - 40), 'HATE', 14, 'Light', WHITE + (200,), 0.3)
            text(d, (x1, y - 40), 'FEAR', 14, 'Light', FEAR + (230,), 0.3, 'r')
            text(d, (cx, y + 52), 'HOW DANGEROUS THE ENEMY LOOKS', 12, 'Light', DIM + (220,), 0.3, 'm')
        halves.append(compose(sh['png'], draw))
    w, h = halves[0].size
    out = Image.new('RGBA', (w, h))
    q = w // 4
    out.paste(halves[0].crop((q, 0, q + w // 2, h)), (0, 0))
    out.paste(halves[1].crop((q, 0, q + w // 2, h)), (w // 2, 0))
    d = ImageDraw.Draw(out)
    d.line([(w // 2, 0), (w // 2, h)], fill=(0, 0, 0, 255), width=4)
    d.line([(w // 2, 0), (w // 2, h)], fill=WHITE + (120,), width=1)
    over = Image.new('RGBA', (w * SS, h * SS), (0, 0, 0, 0))
    chapter(ImageDraw.Draw(over), '07', 'TWO MINDS')
    return Image.alpha_composite(out, halo(over, w, h))


def main(spec_path):
    spec = json.load(open(spec_path, encoding='utf-8'))
    mind = json.load(open(spec['mind'], encoding='utf-8'))
    img = {'meet': meet, 'belief': belief, 'duel': duel}[spec['kind']](spec, mind)
    img.convert('RGB').save(spec['out'])
    print('wrote', spec['out'])


if __name__ == '__main__':
    main(sys.argv[1])
