r"""Even out the stepped view of a first-person slow motion that was recorded from a demo.

  python tools\steady_slowmo.py CLIP.mp4 OUT.mp4 --from 2.1 --to 6.0 [--dot 960,540,12] [--zoom 1.045] [--smooth 7]

A demo stores the recorder's place and aim only about 78 times a second. At slomo 0.25 that is one step of up to 60
pixels every third or fourth picture: the view jumps, stands still, jumps again, and jump_check.py lists it as a row of
jumps. Everything else (balls, players, blasts) moves on in every picture, so only the view has to be repaired:
 1. find the steps: tracked points move much more there than in the pictures around it,
 2. measure every step: a plane motion (homography) plus the small rest that depth makes (dense flow after alignment),
 3. smooth the staircase over time and move every picture by the missing share of a step, forward or back,
 4. fill what a moved picture lacks at its edge from the picture on the other side of the step. When a blast lights only
    one of the two, that would leave a coloured rim for one or two pictures, so there the edge mirrors its own picture.

--from/--to: seconds of the slow part (default: the whole clip). Leave normal speed out, it has a new view every picture.
--dot X,Y,R: a crosshair dot that has to stay in the middle: taken out before the move and put back after it.
--zoom:      crop in a little when something close to the camera (a flag pole, a door frame) leaves a torn edge.
--smooth:    how finely the depth movement is followed, in pixels. 16 keeps a thin pole straight, 3 follows small things.
The report names the unevenness before and after (pixels) and steps it could not measure. Look at pictures from the
middle of a blast and at both ends of the slow part before using the result. Needs opencv-python, numpy, ffmpeg.
"""
import argparse
import subprocess
import sys

import cv2
import numpy as np


def track(a, b):
    """points of gray picture a found again in b (both half size), as full-size coordinates"""
    h, w = a.shape
    mask = np.full(a.shape, 255, np.uint8)
    mask[h // 2 - 15:h // 2 + 15, w // 2 - 15:w // 2 + 15] = 0          # a crosshair does not move with the view, and as the
    p = cv2.goodFeaturesToTrack(a, 400, .006, 14, mask=mask)            # sharpest corner it would crowd out a plain wall
    if p is None or len(p) < 12:
        return None
    opt = dict(winSize=(31, 31), maxLevel=5)
    q, s, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, **opt)
    r, t, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **opt)
    m = (s.ravel() == 1) & (t.ravel() == 1) & (np.linalg.norm((r - p).reshape(-1, 2), axis=1) < 1.)
    return (p[m].reshape(-1, 2) * 2, q[m].reshape(-1, 2) * 2) if m.sum() >= 12 else None


def length(pair):
    return 0. if pair is None else float(np.median(np.linalg.norm(pair[1] - pair[0], axis=1)))


def fit(pair, a, b):
    """homography of a step, or (None, ratio). Something close to the camera needs a looser fit; that one only counts
    if it really lines the two pictures up."""
    M, m = cv2.findHomography(*pair, cv2.RANSAC, 3.)
    if M is not None and m.mean() >= .45:
        return M / np.cbrt(np.linalg.det(M)), 0.
    M, m = cv2.findHomography(*pair, cv2.RANSAC, 8., maxIters=5000)
    if M is None:
        return None, 1.
    T = np.diag([.5, .5, 1.])
    inner = (slice(40, -40), slice(40, -40))
    raw = np.abs(a.astype(int) - b)[inner].mean()
    moved = cv2.warpPerspective(a, T @ M @ np.linalg.inv(T), a.shape[::-1])
    ratio = np.abs(moved.astype(int) - b)[inner].mean() / max(raw, 1e-6)
    return (M / np.cbrt(np.linalg.det(M)), ratio) if ratio <= .72 else (None, ratio)


def part(H, share, w):
    """a share of the motion H (its matrix power), by the series of log and exp. In units of the picture width a step is
    a small motion, so both converge in a few terms"""
    N = np.diag([1 / w, 1 / w, 1.])
    X = N @ H @ np.linalg.inv(N) - np.eye(3)
    L, P = np.zeros((3, 3)), np.eye(3)
    for i in range(1, 40):
        P = P @ X
        L += P / i * (1 if i % 2 else -1)
    E, P = np.eye(3), np.eye(3)
    for i in range(1, 20):
        P = P @ (share * L) / i
        E += P
    return np.linalg.inv(N) @ E @ N


class Mover:
    def __init__(self, w, h, smooth):
        self.w, self.h, self.smooth = w, h, smooth
        self.yy, self.xx = np.mgrid[0:h, 0:w].astype(np.float32)
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    def rest(self, a, b, H):
        """depth movement left after the plane motion, for every pixel of gray picture a"""
        hw, hh = a.shape[1], a.shape[0]
        S = np.diag([.5, .5, 1.])
        Hh = S @ H @ np.linalg.inv(S)
        inv = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        bb = cv2.warpPerspective(b, Hh, (hw, hh), flags=inv, borderMode=cv2.BORDER_REPLICATE)
        inside = cv2.warpPerspective(np.full_like(b, 255), Hh, (hw, hh), flags=inv) > 250
        f, g = self.flow.calc(a, bb, None), self.flow.calc(bb, a, None)
        X, Y = np.meshgrid(np.arange(hw, dtype=np.float32), np.arange(hh, dtype=np.float32))
        back = cv2.remap(g, X + f[..., 0], Y + f[..., 1], cv2.INTER_LINEAR)
        good = (np.linalg.norm(f + back, axis=2) < 1.5) & (np.linalg.norm(f, axis=2) < 22) & inside
        k = cv2.GaussianBlur(good.astype(np.float32), (0, 0), self.smooth) + 1e-3
        f = cv2.GaussianBlur(f * good[..., None], (0, 0), self.smooth) / k[..., None]
        f *= np.clip(k * 1.5, 0, 1)[..., None]
        return cv2.resize(f, (self.w, self.h), interpolation=cv2.INTER_LINEAR) * 2

    def move(self, x, H, rest, share, mode):
        """picture x moved by a share of the step H; returns the picture and where it had something to show"""
        M = part(H, -share, self.w)
        d = M[2, 0] * self.xx + M[2, 1] * self.yy + M[2, 2]
        u = ((M[0, 0] * self.xx + M[0, 1] * self.yy + M[0, 2]) / d).astype(np.float32)
        v = ((M[1, 0] * self.xx + M[1, 1] * self.yy + M[1, 2]) / d).astype(np.float32)
        r = cv2.remap(rest, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        u -= share * r[..., 0]
        v -= share * r[..., 1]
        y = cv2.remap(x, u, v, mode, borderMode=cv2.BORDER_REFLECT_101).astype(np.float32)
        return y, (u > 1) & (v > 1) & (u < self.w - 2) & (v < self.h - 2)

    def blend(self, y, ok, z, ok2):
        """fill the edge of y from z, unless the light differs too much; returns the picture and True if it was filled"""
        both = (ok & ok2).astype(np.float32)
        both[self.h // 12:-self.h // 12, self.w // 12:-self.w // 12] = 0
        soft = cv2.GaussianBlur(both, (0, 0), 12) + 1e-3
        dif = np.abs(cv2.GaussianBlur((y - z) * both[..., None], (0, 0), 12)).mean(2) / soft
        if float((dif * both).sum() / max(1., both.sum())) > 5:
            return y, False
        a = cv2.erode(ok.astype(np.float32), np.ones((13, 13), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=1)
        a = np.where(ok2[..., None], cv2.GaussianBlur(a, (0, 0), 3)[..., None], 1.)
        return y * a + z * (1 - a), True


def shares(steps, size, n, k0, k1):
    """for every picture the share of the next (+) or last (-) step that is missing for an even movement.
    steps = picture numbers right after a step, size[k] = length of the step in pixels"""
    st = np.zeros(n, np.float32)
    st[steps] = 1
    count = np.cumsum(st).astype(int)
    way = np.cumsum(np.where(st > 0, size, 0.))
    every = 1 / np.clip(cv2.GaussianBlur(st.reshape(1, -1), (0, 0), 6).ravel(), .2, 1)      # pictures from step to step
    on = np.zeros(n, np.float32)
    on[k0:k1 + 1] = 1
    on = np.minimum(on, cv2.GaussianBlur(on.reshape(1, -1), (0, 0), 3).ravel())
    sig = on * np.clip(.65 * every, 1.2, 3.)
    d = np.zeros(n)
    for k in range(k0, k1 + 1):
        if sig[k] <= .3:
            continue
        m = int(np.ceil(3 * sig[k]))
        J = np.arange(max(0, k - m), min(n, k + m + 1))
        q = np.exp(-.5 * ((J - k) / sig[k]) ** 2)
        go, j = (q * way[J]).sum() / q.sum() - way[k], count[k]
        if go > 0 and j < len(steps):
            d[k] = min(1., go / size[steps[j]])
        if go < 0 and j > 0:
            d[k] = max(-1., go / size[steps[j - 1]])
    return d, count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('clip')
    ap.add_argument('out')
    ap.add_argument('--from', dest='t0', type=float, default=0.)
    ap.add_argument('--to', dest='t1', type=float, default=1e9)
    ap.add_argument('--dot', default='')
    ap.add_argument('--zoom', type=float, default=1.)
    ap.add_argument('--smooth', type=float, default=7.)
    o = ap.parse_args()
    c = cv2.VideoCapture(o.clip)
    fps, F = c.get(cv2.CAP_PROP_FPS), []
    while True:
        ok, x = c.read()
        if not ok:
            break
        F.append(x)
    n = len(F)
    if n < 8:
        sys.exit(f'{o.clip}: no pictures')
    h, w = F[0].shape[:2]
    mv = Mover(w, h, o.smooth)
    G = [cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (w // 2, h // 2), interpolation=cv2.INTER_AREA) for x in F]
    k0, k1 = max(1, round(o.t0 * fps)), min(n - 1, round(o.t1 * fps))
    P = {k: track(G[k - 1], G[k]) for k in range(k0, k1 + 1)}
    size = np.zeros(n)
    for k, p in P.items():
        size[k] = length(p)
    H, bad = {}, []
    for k in range(k0, k1 + 1):
        if size[k] < 1. or size[k] < .33 * size[max(0, k - 6):k + 7].max():
            continue
        M, ratio = fit(P[k], G[k - 1], G[k])
        if M is None:
            bad.append((k, round(float(ratio), 2)))
        else:
            H[k] = M
    S = sorted(H)
    if not S:
        sys.exit('no steps found, nothing to do')
    d, count = shares(S, size, n, k0, k1)
    dot = np.zeros((h, w), np.uint8)
    if o.dot:
        cx, cy, r = (int(v) for v in o.dot.split(','))
        cv2.circle(dot, (cx, cy), r, 255, -1)
    keep = cv2.GaussianBlur(dot, (0, 0), 1.2)[..., None] / 255.
    clean = (lambda x: cv2.inpaint(x, dot, 3, cv2.INPAINT_TELEA)) if o.dot else (lambda x: x)
    R = {}

    def rests(s):
        if s not in R:
            for old in [a for a in R if a < s - 30]:
                del R[old]
            R[s] = (mv.rest(G[s - 1], G[s], H[s]), mv.rest(G[s], G[s - 1], np.linalg.inv(H[s])))
        return R[s]

    e = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{w}x{h}', '-r', str(fps),
                          '-i', '-', '-i', o.clip, '-map', '0:v', '-map', '1:a?', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '12',
                          '-pix_fmt', 'yuv420p', '-c:a', 'copy', o.out], stdin=subprocess.PIPE)
    moved, mirrored, after = 0, [], []
    for k in range(n):
        x, a, s, j = F[k], d[k], None, count[k]
        if a > .03 and j < len(S):
            s = S[j]
        if a < -.03 and j > 0:
            s = S[j - 1]
        if s is not None:
            Hs, Hi, (rb, ra) = H[s], np.linalg.inv(H[s]), rests(s)
            near, far = ((Hs, rb), (Hi, ra)) if a > 0 else ((Hi, ra), (Hs, rb))
            y, ok = mv.move(clean(x), *near, abs(a), cv2.INTER_LANCZOS4)
            if not ok.all():
                z, ok2 = mv.move(clean(F[s] if a > 0 else F[s - 1]), *far, 1 - abs(a), cv2.INTER_LINEAR)
                y, filled = mv.blend(y, ok, z, ok2)
                if not filled:
                    mirrored.append(k)
            x = np.clip(y * (1 - keep) + x * keep, 0, 255).astype(np.uint8)
            moved += 1
        if k0 <= k <= k1:
            after.append(cv2.resize(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (w // 2, h // 2), interpolation=cv2.INTER_AREA))
        if o.zoom > 1:
            M = np.float32([[o.zoom, 0, (1 - o.zoom) * w / 2], [0, o.zoom, (1 - o.zoom) * h / 2]])
            y = cv2.warpAffine(clean(x), M, (w, h), flags=cv2.INTER_LANCZOS4)
            x = np.clip(y * (1 - keep) + x * keep, 0, 255).astype(np.uint8)
        e.stdin.write(x.tobytes())
    e.stdin.close()
    if e.wait():
        sys.exit('ffmpeg failed')
    new = np.array([0.] + [length(track(p, q)) for p, q in zip(after, after[1:])])
    old = size[k0:k1 + 1]
    rough = lambda q: float(np.abs(q[2:-1] - (q[1:-2] + q[3:]) / 2).mean()) if len(q) > 4 else 0.
    print(f'{o.out}: {n} pictures, {len(S)} steps, {moved} pictures moved, unevenness {rough(old):.1f} -> {rough(new):.1f} px')
    if bad:
        print('  steps that could not be measured (picture, how much is left after alignment):', bad)
    if mirrored:
        print('  edge mirrored (different light on both sides of the step):', mirrored)


if __name__ == '__main__':
    main()
