"""Synthesize crisp, copyright-free 22050 Hz 16-bit mono PCM stadium audio (.wav) for UTSoccer.

Generates into ut/UTSoccer/Sounds/:
  - CrowdAmbience.wav  : Warm looping stadium murmur & subtle matchday atmosphere (5.0s)
  - CrowdGoalRoar.wav  : Massive stadium eruption + triumphant crowd cheer swell (3.8s)
  - CrowdOoh.wav       : Collective stadium gasp ("OOOOOH!") for woodwork & big saves (1.6s)
  - RefWhistle.wav     : Authentic referee pea-whistle with 30 Hz pea trill (0.48s)
  - RefWhistleFT.wav   : Authentic triple full-time whistle (peep! peep! PEEEEEP!) (1.65s)
  - BallKick.wav       : Punchy leather football thump (0.16s)
  - PostClang.wav      : Hollow resonant metallic goalpost clang (0.55s)

Usage:
  python tools/soccer/make_stadium_audio.py [ut/UTSoccer/Sounds]
"""
import math
import os
import sys
import wave

import numpy as np

SR = 22050


def write_wav(path: str, samples: np.ndarray, peak: float = 0.88):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mx = float(np.max(np.abs(samples)))
    if mx > 1e-6:
        samples = samples * (peak / mx)
    pcm = np.clip(samples * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def bandpass_fft(x: np.ndarray, f_lo: float, f_hi: float) -> np.ndarray:
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / SR)
    mask = np.exp(-0.5 * ((freqs - (f_lo + f_hi) * 0.5) / max(30.0, (f_hi - f_lo) * 0.5)) ** 2)
    mask *= (freqs >= max(20.0, f_lo * 0.4))
    return np.fft.irfft(spec * mask, n=len(x))


def make_crowd_ambience(path: str, dur: float = 5.0):
    rng = np.random.default_rng(1909)
    n = int(SR * dur)
    raw = rng.normal(0.0, 1.0, n)
    # Warm stadium roar bed: low rumble (140-480 Hz) + vocal murmur (550-1600 Hz)
    low = bandpass_fft(raw, 120.0, 460.0) * 1.15
    mid = bandpass_fft(rng.normal(0.0, 1.0, n), 500.0, 1550.0) * 0.55
    t = np.arange(n) / SR
    # Gentle breathing swell & distant rhythmic stadium drum pulse (seamless loop)
    swell = 0.86 + 0.14 * np.sin(2.0 * math.pi * t / dur * 2.0)
    drum = np.zeros(n)
    for beat in np.arange(0.0, dur, 0.625):
        i0 = int(beat * SR)
        blen = min(int(0.14 * SR), n - i0)
        bt = np.arange(blen) / SR
        drum[i0:i0 + blen] += np.sin(2.0 * math.pi * 78.0 * bt) * np.exp(-bt * 28.0) * 0.16
    sig = (low + mid) * swell + drum
    # Seamless circular crossfade on edges
    xf = int(0.25 * SR)
    ramp = np.linspace(0.0, 1.0, xf)
    sig[:xf] = sig[:xf] * ramp + sig[-xf:] * (1.0 - ramp)
    write_wav(path, sig, peak=0.42)


def make_crowd_goal_roar(path: str, dur: float = 3.6):
    rng = np.random.default_rng(2026)
    n = int(SR * dur)
    t = np.arange(n) / SR
    # Sharp eruption attack -> sustained roaring wall of sound -> smooth decay
    env = (1.0 - np.exp(-t * 14.0)) * np.exp(-np.maximum(0.0, t - 1.1) * 0.85)
    body = bandpass_fft(rng.normal(0.0, 1.0, n), 240.0, 1250.0) * 1.1
    cheers = bandpass_fft(rng.normal(0.0, 1.0, n), 1150.0, 2900.0) * 0.72
    bass = bandpass_fft(rng.normal(0.0, 1.0, n), 70.0, 240.0) * 0.65
    # Subtle stadium air-horn / brass triumph undertone for the first 1.2s
    horn_env = (1.0 - np.exp(-t * 22.0)) * np.exp(-t * 2.1)
    horn = (np.sin(2.0 * math.pi * 233.0 * t) + 0.5 * np.sin(2.0 * math.pi * 349.0 * t)
            + 0.3 * np.sin(2.0 * math.pi * 466.0 * t)) * horn_env * 0.18
    sig = (body + cheers + bass) * env + horn
    # Clean fade-out tail
    fade = int(0.35 * SR)
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    write_wav(path, sig, peak=0.90)


def make_crowd_ooh(path: str, dur: float = 1.55):
    rng = np.random.default_rng(777)
    n = int(SR * dur)
    t = np.arange(n) / SR
    env = (1.0 - np.exp(-t * 16.0)) * np.exp(-np.maximum(0.0, t - 0.35) * 2.4)
    # Vocal "OOOH" formants around 380 Hz and 820 Hz
    f1 = bandpass_fft(rng.normal(0.0, 1.0, n), 280.0, 520.0) * 1.15
    f2 = bandpass_fft(rng.normal(0.0, 1.0, n), 700.0, 1050.0) * 0.75
    f3 = bandpass_fft(rng.normal(0.0, 1.0, n), 1500.0, 2400.0) * 0.28
    sig = (f1 + f2 + f3) * env
    fade = int(0.18 * SR)
    sig[-fade:] *= np.linspace(1.0, 0.0, fade)
    write_wav(path, sig, peak=0.82)


def whistle_burst(dur: float, freq: float = 2860.0) -> np.ndarray:
    n = int(SR * dur)
    t = np.arange(n) / SR
    rng = np.random.default_rng(int(dur * 1000))
    # Authentic referee pea-whistle: dual close frequencies + 32 Hz pea-ball trill + airy breath
    trill = 0.68 + 0.32 * np.sin(2.0 * math.pi * 32.0 * t)
    fm = 1.0 + 0.018 * np.sin(2.0 * math.pi * 32.0 * t)
    phase = 2.0 * math.pi * np.cumsum(freq * fm) / SR
    tone = np.sin(phase) + 0.32 * np.sin(phase * 1.035) + 0.14 * np.sin(phase * 2.0)
    breath = bandpass_fft(rng.normal(0.0, 1.0, n), 2200.0, 4200.0) * 0.25
    env = np.minimum(1.0, t / 0.022) * np.minimum(1.0, (dur - t) / 0.045)
    return (tone * trill + breath) * np.clip(env, 0.0, 1.0)


def make_ref_whistle(path: str):
    write_wav(path, whistle_burst(0.46, 2880.0), peak=0.82)


def make_ref_whistle_ft(path: str):
    # Classic football full-time triple whistle: peep! peep! PEEEEEEP!
    b1 = whistle_burst(0.24, 2900.0)
    gap = np.zeros(int(SR * 0.16))
    b2 = whistle_burst(0.24, 2900.0)
    b3 = whistle_burst(0.82, 2840.0)
    write_wav(path, np.concatenate([b1, gap, b2, gap, b3]), peak=0.84)


def make_ball_kick(path: str):
    n = int(SR * 0.16)
    t = np.arange(n) / SR
    rng = np.random.default_rng(42)
    # Tight leather punch: fast-sweeping bass thump (175 Hz -> 62 Hz) + crisp leather slap
    f_sweep = 62.0 + 115.0 * np.exp(-t * 48.0)
    phase = 2.0 * math.pi * np.cumsum(f_sweep) / SR
    thump = np.sin(phase) * np.exp(-t * 26.0)
    slap = bandpass_fft(rng.normal(0.0, 1.0, n), 380.0, 1600.0) * np.exp(-t * 65.0) * 0.55
    write_wav(path, thump + slap, peak=0.88)


def make_post_clang(path: str):
    n = int(SR * 0.55)
    t = np.arange(n) / SR
    rng = np.random.default_rng(99)
    # Hollow aluminum goalpost ring: inharmonic metallic partials + sharp impact transient
    clang = (
        1.00 * np.sin(2.0 * math.pi * 412.0 * t) * np.exp(-t * 6.5)
        + 0.65 * np.sin(2.0 * math.pi * 985.0 * t) * np.exp(-t * 9.5)
        + 0.42 * np.sin(2.0 * math.pi * 1640.0 * t) * np.exp(-t * 14.0)
        + 0.25 * np.sin(2.0 * math.pi * 2410.0 * t) * np.exp(-t * 20.0)
    )
    hit = bandpass_fft(rng.normal(0.0, 1.0, n), 600.0, 2800.0) * np.exp(-t * 75.0) * 0.75
    write_wav(path, clang + hit, peak=0.90)


def generate_all(out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    make_crowd_ambience(os.path.join(out_dir, "CrowdAmbience.wav"))
    make_crowd_goal_roar(os.path.join(out_dir, "CrowdGoalRoar.wav"))
    make_crowd_ooh(os.path.join(out_dir, "CrowdOoh.wav"))
    make_ref_whistle(os.path.join(out_dir, "RefWhistle.wav"))
    make_ref_whistle_ft(os.path.join(out_dir, "RefWhistleFT.wav"))
    make_ball_kick(os.path.join(out_dir, "BallKick.wav"))
    make_post_clang(os.path.join(out_dir, "PostClang.wav"))
    print(f"Generated 7 stadium audio WAVs in {out_dir}")


if __name__ == "__main__":
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(repo, "ut", "UTSoccer", "Sounds")
    generate_all(out)
