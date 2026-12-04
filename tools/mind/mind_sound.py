"""Film sound for remapped game footage (freezes, rewinds, slow motion) plus a small sound-design kit.

The picture runs on anchors (film s -> demo s). Plain tape-style slowing (asetrate) makes slow motion sound
smeared and alien; cutting the sound into overlapping grains repeats every shot several times (a stutter). This
module follows film practice instead, and every sample of the source is used at most once:

  - real speed (>= 0.85x): the sound itself, resampled (an unnoticeable pitch change)
  - mild slow motion (0.5-0.85x): pitch-preserving time-stretch (rubberband through FFmpeg)
  - deep slow motion (< 0.5x): only the strongest sound events, each one played ONCE at normal speed at the film
    moment its picture shows, cut before the next event of the source, with a dark reverb bloom; under them a
    quiet, low-passed, pitch-preserving stretch of the whole span (the "time-dilation" air)
  - freeze: a spectral freeze of the last instant (a shimmer that dies away), not a hard cut to silence
  - rewind: the span reversed, band-limited, quiet (tape-style)

  shot_sound(audio, audio_start, anchors, tail=0) -> float32 (N, 2) at 48 kHz, length = last anchor's film time
                                                    (+ tail seconds of reverb/freeze ring-out when tail > 0)

Sound design kit (all synthesized, deterministic with a seed): whoosh, sub_hit, riser, tape_rewind, reverb,
spectral_freeze. Metering: lufs() (ITU-R BS.1770 integrated loudness), true_peak().
"""
import subprocess

import numpy as np
from scipy import signal

SR = 48000


# --- I/O ---------------------------------------------------------------------------------------------------------
def load(path, sr=SR):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', path, '-f', 'f32le', '-ac', '2', '-ar', str(sr), '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def write_wav(path, x, sr=SR):
    import wave
    y = np.clip(x, -1, 1)
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((y * 32767).astype('<i2').tobytes())


def ffilter(x, af, sr=SR):
    """Run a stereo float array through an FFmpeg audio filter chain (pipes, no temp files)."""
    if len(x) == 0:
        return x
    p = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'f32le', '-ar', str(sr), '-ac', '2', '-i', '-', '-af', af,
                        '-f', 'f32le', '-ar', str(sr), '-ac', '2', '-'],
                       input=np.ascontiguousarray(x, np.float32).tobytes(), capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32).reshape(-1, 2).copy()


def stretch(x, n_out, pitch=1.0, smooth=False):
    """Pitch-preserving time-stretch to exactly n_out samples (rubberband)."""
    if n_out <= 0 or len(x) < 64:
        return np.zeros((max(n_out, 0), 2), np.float32)
    tempo = len(x) / n_out
    opts = 'transients=smooth:window=long:detector=soft' if smooth else 'transients=mixed'
    y = ffilter(x, f'rubberband=tempo={tempo:.6f}:pitch={pitch:.6f}:{opts}')
    if len(y) >= n_out:
        return y[:n_out]
    return np.concatenate([y, np.zeros((n_out - len(y), 2), np.float32)])


def resample(x, n_out):
    if n_out <= 0:
        return np.zeros((0, 2), np.float32)
    if len(x) < 2:
        return np.zeros((n_out, 2), np.float32)
    src = np.linspace(0, len(x) - 1, n_out)
    return np.stack([np.interp(src, np.arange(len(x)), x[:, c]) for c in range(2)], 1).astype(np.float32)


# --- filters -----------------------------------------------------------------------------------------------------
def _sos(kind, f, order=2, sr=SR):
    return signal.butter(order, f, btype=kind, fs=sr, output='sos')


def lowpass(x, f, order=2, sr=SR):
    return signal.sosfilt(_sos('lowpass', f, order, sr), x, axis=0).astype(np.float32) if len(x) else x


def highpass(x, f, order=2, sr=SR):
    return signal.sosfilt(_sos('highpass', f, order, sr), x, axis=0).astype(np.float32) if len(x) else x


def bandpass(x, lo, hi, order=2, sr=SR):
    return signal.sosfilt(_sos('bandpass', [lo, hi], order, sr), x, axis=0).astype(np.float32) if len(x) else x


def fade(x, fin=0.0, fout=0.0, sr=SR, power=True):
    """Equal-power (sin/cos) fades in place; returns x."""
    n = len(x)
    a, b = min(int(fin * sr), n), min(int(fout * sr), n)
    if a:
        x[:a] *= (np.sin(np.linspace(0, np.pi / 2, a)) if power else np.linspace(0, 1, a))[:, None]
    if b:
        x[n - b:] *= (np.cos(np.linspace(0, np.pi / 2, b)) if power else np.linspace(1, 0, b))[:, None]
    return x


def db(v):
    return 10 ** (v / 20)


# --- metering (ITU-R BS.1770-4) ------------------------------------------------------------------------------------
_K1 = ([1.53512485958697, -2.69169618940638, 1.19839281085285], [1.0, -1.69065929318241, 0.73248077421585])
_K2 = ([1.0, -2.0, 1.0], [1.0, -1.99004745483398, 0.99007225036621])


def lufs(x, sr=SR):
    """Integrated loudness (LUFS) of a stereo float array at 48 kHz (gated, BS.1770-4)."""
    if len(x) < sr // 2:
        return -70.0
    y = signal.lfilter(*_K1, x, axis=0)
    y = signal.lfilter(*_K2, y, axis=0)
    blk, hop = int(0.4 * sr), int(0.1 * sr)
    p = (y ** 2).sum(1)
    c = np.concatenate([[0], np.cumsum(p)])
    starts = np.arange(0, len(p) - blk + 1, hop)
    ms = (c[starts + blk] - c[starts]) / blk
    lk = -0.691 + 10 * np.log10(ms + 1e-12)
    g = ms[lk > -70]
    if not len(g):
        return -70.0
    rel = -0.691 + 10 * np.log10(g.mean()) - 10
    g2 = ms[(lk > -70) & (lk > rel)]
    return float(-0.691 + 10 * np.log10(g2.mean() + 1e-12))


def short_term(x, sr=SR, win=3.0, hop=0.5):
    """Short-term loudness curve: list of (t, LUFS) over win-second windows."""
    y = signal.lfilter(*_K2, signal.lfilter(*_K1, x, axis=0), axis=0)
    p = (y ** 2).sum(1)
    c = np.concatenate([[0], np.cumsum(p)])
    w, h = int(win * sr), int(hop * sr)
    return [(i / sr, -0.691 + 10 * np.log10((c[i + w] - c[i]) / w + 1e-12)) for i in range(0, len(p) - w, h)]


def true_peak(x):
    if not len(x):
        return 0.0
    return float(np.abs(signal.resample_poly(x, 4, 1, axis=0)).max())


# --- sound design kit ----------------------------------------------------------------------------------------------
def _noise(n, seed, ch=2):
    return np.random.default_rng(seed).standard_normal((n, ch)).astype(np.float32)


def reverb_ir(rt60=1.8, sr=SR, seed=7, damp=5000.0, predelay=0.018):
    """Stereo impulse response: decorrelated noise with an exponential decay that darkens over time."""
    n = int(rt60 * 1.2 * sr)
    t = np.arange(n) / sr
    ir = _noise(n, seed)
    early = lowpass(ir, damp * 1.6, 1)
    late = lowpass(ir, damp * 0.45, 1)
    mix = np.clip(t / (rt60 * 0.5), 0, 1)[:, None]
    ir = early * (1 - mix) + late * mix
    ir *= np.exp(-6.9 * t / rt60)[:, None]
    ir = np.concatenate([np.zeros((int(predelay * sr), 2), np.float32), ir])
    return ir / np.sqrt((ir ** 2).sum(0, keepdims=True))


def reverb(x, rt60=1.8, wet=1.0, seed=7, damp=5000.0):
    """Wet signal only (same length + the tail)."""
    if not len(x):
        return x
    ir = reverb_ir(rt60, seed=seed, damp=damp)
    y = np.stack([signal.fftconvolve(x[:, c], ir[:, c]) for c in range(2)], 1).astype(np.float32)
    return y * wet


def whoosh(dur, f0=300.0, f1=3500.0, seed=1, sr=SR, peak=0.6):
    """Air whoosh: noise through a band-pass whose centre glides f0 -> f1, swelling to the end then cut short."""
    n = int(dur * sr)
    x = _noise(n, seed)
    out = np.zeros_like(x)
    seg = 1024
    for i in range(0, n, seg):
        u = i / max(n - 1, 1)
        fc = f0 * (f1 / f0) ** u
        lo, hi = max(fc / 1.8, 30), min(fc * 1.8, sr / 2 - 100)
        out[i:i + seg] = signal.sosfilt(_sos('bandpass', [lo, hi], 2, sr), x[max(0, i - 4096):i + seg], axis=0)[-len(x[i:i + seg]):]
    t = np.linspace(0, 1, n)
    env = (t ** 2.2) * np.clip((1 - t) / 0.08, 0, 1)
    out *= env[:, None]
    return (out / (np.abs(out).max() + 1e-9) * peak).astype(np.float32)


def sub_hit(dur=1.6, f0=72.0, f1=32.0, sr=SR, peak=0.9, click=0.25, seed=3):
    """Cinematic low hit: a sine sweeping down with an exponential tail, plus a soft dark transient."""
    n = int(dur * sr)
    t = np.arange(n) / sr
    f = f1 + (f0 - f1) * np.exp(-t * 5)
    ph = 2 * np.pi * np.cumsum(f) / sr
    body = np.sin(ph) * np.exp(-t * 2.2) * np.clip(t / 0.004, 0, 1)
    tr = lowpass(_noise(n, seed, 1), 900, 2)[:, 0] * np.exp(-t * 40) * click
    y = (body + tr)[:, None].repeat(2, 1).astype(np.float32)
    return y / (np.abs(y).max() + 1e-9) * peak


def riser(dur, seed=5, sr=SR, peak=0.5):
    """Tension riser: noise band climbing in pitch and level plus a gliding sine pair, ends at full level."""
    n = int(dur * sr)
    t = np.linspace(0, 1, n)
    w = whoosh(dur, 200, 6000, seed=seed, peak=1.0)
    f = 110 * 2 ** (t * 2)
    tone = (np.sin(2 * np.pi * np.cumsum(f) / sr) + 0.5 * np.sin(2 * np.pi * np.cumsum(f * 1.5) / sr)) * t ** 3
    y = w * 0.7 + tone[:, None] * 0.3
    return (y / (np.abs(y).max() + 1e-9) * peak).astype(np.float32)


def tape_rewind(src, n_out, seed=9):
    """VHS-style rewind: the reversed source squeezed into n_out samples (pitch follows speed), band-limited,
    with a faint mechanical whirr."""
    if len(src) < 64 or n_out <= 0:
        return np.zeros((max(n_out, 0), 2), np.float32)
    y = resample(src[::-1], n_out)
    y = bandpass(y, 250, 5000, 2)
    t = np.linspace(0, 1, n_out)
    whirr = bandpass(_noise(n_out, seed), 1500, 4000, 2) * (0.04 + 0.03 * np.sin(2 * np.pi * 9 * t))[:, None]
    return (y * 0.6 + whirr).astype(np.float32)


def spectral_freeze(x, at, dur, sr=SR, nfft=4096, seed=11, cutoff=3500.0, floor=0.0):
    """Freeze the sound at sample index `at`: its magnitude spectrum held with random phases, decaying over dur
    towards `floor` (0 = to silence, 0.1 = a quiet held room tone)."""
    n = int(dur * sr)
    if n <= 0:
        return np.zeros((0, 2), np.float32)
    a = max(0, at - nfft)
    seg = x[a:a + nfft]
    if len(seg) < nfft:
        seg = np.concatenate([np.zeros((nfft - len(seg), 2), np.float32), seg])
    win = np.hanning(nfft)
    mag = np.abs(np.fft.rfft(seg * win[:, None], axis=0))
    rng = np.random.default_rng(seed)
    hop = nfft // 4
    out = np.zeros((n + nfft, 2), np.float32)
    for i in range(0, n, hop):
        ph = np.exp(1j * rng.uniform(0, 2 * np.pi, mag.shape))
        fr = np.fft.irfft(mag * ph, n=nfft, axis=0) * win[:, None]
        out[i:i + nfft] += fr
    out = out[:n]
    t = np.arange(n) / sr
    tau = min(max(dur, 0.1), 2.5)
    out *= ((floor + (1 - floor) * np.exp(-t * 3.0 / tau)) * np.clip(t / 0.03, 0, 1))[:, None]
    out = lowpass(out, cutoff, 2)
    rms_src = np.sqrt((seg ** 2).mean()) + 1e-9
    rms_out = np.sqrt((out[:min(n, sr // 10)] ** 2).mean()) + 1e-9
    return (out * (rms_src / rms_out) * 0.8).astype(np.float32)


# --- events --------------------------------------------------------------------------------------------------------
def onsets(x, sr=SR, hop=256, win=1024, k=3.0, min_gap=0.05):
    """(times s, strengths) of sound events: peaks of positive spectral flux above a running median."""
    m = x.mean(1)
    if len(m) < win * 2:
        return np.array([]), np.array([])
    n = (len(m) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(n)[:, None]
    spec = np.log1p(np.abs(np.fft.rfft(m[idx] * np.hanning(win), axis=1)) * 10)
    flux = np.concatenate([[0], np.maximum(spec[1:] - spec[:-1], 0).sum(1)])
    w = int(0.5 * sr / hop)
    med = signal.medfilt(flux, 2 * w + 1)
    mad = signal.medfilt(np.abs(flux - med), 2 * w + 1) + 1e-6
    ts, ss, last = [], [], -1e9
    for i in range(1, n - 1):
        if flux[i] > med[i] + k * mad[i] and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            t = i * hop / sr
            if t - last >= min_gap:
                ts.append(t)
                ss.append(flux[i])
                last = t
    return np.array(ts), np.array(ss)


def slow_events(raw, span, sp, n, sr=SR, min_film_gap=0.16, max_len=0.6, keep=0.45, bloom=0.32):
    """Deep slow motion: the strongest events of `raw` (source seconds [0, span]) placed at film time t / sp,
    each played once (cut before the next source event), plus a reverb bloom. Returns (n + tail, 2)."""
    ts, ss = onsets(raw, sr)
    tail = int(2.4 * sr)
    out = np.zeros((n + tail, 2), np.float32)
    if not len(ts):
        return out
    sel = ts < span
    ts, ss = ts[sel], ss[sel]
    if not len(ts):
        return out
    thr = np.quantile(ss, 1 - keep) if len(ss) > 3 else 0
    last_film = -1e9
    dry = np.zeros_like(out)
    for i, (t, s) in enumerate(zip(ts, ss)):
        if s < thr:
            continue
        ft = t / sp
        if ft - last_film < min_film_gap:
            continue
        last_film = ft
        nxt = ts[i + 1] if i + 1 < len(ts) else t + max_len
        ln = min(max_len, max(0.04, nxt - t - 0.004))
        g = raw[max(0, int(t * sr) - 96): int((t + ln) * sr)].copy()
        if len(g) < 64:
            continue
        g = fade(g, 0.002, min(0.03, ln * 0.4), power=False)
        g *= float(np.clip((s / (ss.max() + 1e-9)) ** 0.5, 0.45, 1.0))
        at = int(round(ft * sr))
        e = min(len(out), at + len(g))
        if at < len(out):
            dry[at:e] += g[:e - at]
    wet = reverb(dry, rt60=2.2, damp=3500.0)[:len(out)] * bloom
    out += dry + wet[:len(out)]
    return out


# --- shots ---------------------------------------------------------------------------------------------------------
def shot_sound(audio, audio_start, anchors, tail=0.0, normalise=0.8, bed_gain=0.22, freeze_gain=0.35):
    a = load(audio) if isinstance(audio, str) else audio
    pk = float(np.abs(a).max()) if len(a) else 0.0
    if pk > 1e-5 and normalise:
        a = a * (normalise / pk)                       # OBS captures are quiet: peak-normalise every source
    total = anchors[-1][0]
    n_tot = int(round(total * SR))
    out = np.zeros((n_tot + int(tail * SR) + int(3 * SR), 2), np.float32)

    def src(d0, d1):
        i0, i1 = int(round((d0 - audio_start) * SR)), int(round((d1 - audio_start) * SR))
        i0, i1 = max(i0, 0), max(min(i1, len(a)), 0)
        return a[i0:i1] if i1 > i0 else np.zeros((0, 2), np.float32)

    def put(o0, seg, fin=0.012, fout=0.012):
        seg = fade(seg.copy(), fin, fout, power=False)
        e = min(len(out), o0 + len(seg))
        out[o0:e] += seg[:e - o0]

    segs = list(zip(anchors, anchors[1:]))
    for k, ((f0, d0), (f1, d1)) in enumerate(segs):
        dur = f1 - f0
        if dur <= 0:
            continue
        o0, n = int(round(f0 * SR)), int(round(dur * SR))
        sp = abs(d1 - d0) / dur
        if sp < 0.06 and d1 >= d0:                     # freeze (or almost): the instant rings out into a held room
            at = int(round((d0 - audio_start) * SR))
            last = k == len(segs) - 1
            fz = spectral_freeze(a, at, dur + (tail if last else 0.35), floor=0.12) * freeze_gain
            fz = fade(fz, 0.004, 0.6 if last else 0.35)
            if sp > 0:                                 # a creeping shot: its few events still land, once each
                ev = slow_events(src(d0, d1 + 0.6), d1 - d0, sp, n)
                m = min(len(ev), len(fz))
                fz[:m] += ev[:m]
            put(o0, fz, 0.004, 0.0)
            continue
        if d1 < d0:                                    # rewind
            put(o0, tape_rewind(src(d1, d0), n) * 0.55, 0.05, 0.08)
        elif sp >= 0.85:
            put(o0, resample(src(d0, d1), n))
        elif sp >= 0.5:
            put(o0, stretch(src(d0, d1), n))
        else:
            raw = src(d0, d1 + 0.6)
            body = src(d0, d1)
            bed = lowpass(stretch(body, n, pitch=0.89, smooth=True), 1100, 2) * bed_gain
            ev = slow_events(raw, d1 - d0, sp, n)
            ev[:n] += bed[:n]
            put(o0, ev, 0.02, 0.4)
    keep = n_tot + int(tail * SR)
    return out[:keep] if keep <= len(out) else np.concatenate([out, np.zeros((keep - len(out), 2), np.float32)])
