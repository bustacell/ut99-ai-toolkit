"""Fast 4K overlay compositing: a soft dark halo under the overlay, a cinematic vignette, and an alpha blend.

The work is done in uint8 with OpenCV (SIMD) instead of float32 NumPy over the whole frame. On a 4K frame that is
about three times faster than the float reference below, and the two agree to within a rounding step (see
tests/test_mind_glow.py). Colours are RGB, alpha is the overlay's 4th channel, as PIL produces them.

  from mind_glow import halo_composite, vignette
  out = halo_composite(base_rgb, overlay_rgba, vig=vignette(h, w))   # uint8 HxWx3 in, uint8 HxWx3 out
"""
import cv2
import numpy as np


def vignette(h, w, top=0.28, bottom=0.42):
    """Precomputed top/bottom scrim as a uint8 HxWx3 multiplier (255 = keep the pixel)."""
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)
    bot = np.clip((y - 0.68) / 0.32, 0.0, 1.0) ** 1.7 * bottom
    up = np.clip((0.18 - y) / 0.18, 0.0, 1.0) ** 1.7 * top
    v = np.clip(np.round((1.0 - (bot + up)) * 255.0), 0, 255).astype(np.uint8)
    return np.broadcast_to(v[:, None, None], (h, w, 3)).copy()


def halo_composite(base_rgb, over_rgba, vig=None, halo=True):
    """Composite an RGBA overlay onto an RGB frame, with an optional vignette and a soft dark halo.

    The halo is the overlay's alpha, blurred at half resolution and scaled into a darkening of the frame just around
    the overlay, so text and lines stay readable on bright footage. `vig` is the output of vignette() for this size.
    """
    h, w = base_rgb.shape[:2]
    ov = np.asarray(over_rgba)
    a = ov[..., 3]
    img = base_rgb if vig is None else cv2.multiply(base_rgb, vig, scale=1.0 / 255.0)
    if halo:
        a_half = cv2.resize(a, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        sh_half = cv2.GaussianBlur(a_half, (0, 0), 5.0)
        sh = cv2.resize(cv2.min(cv2.multiply(sh_half, 1.55), 210), (w, h), interpolation=cv2.INTER_LINEAR)
        inv = cv2.subtract(255, sh)
        img = cv2.multiply(img, cv2.merge([inv, inv, inv]), scale=1.0 / 255.0)
    a3 = cv2.merge([a, a, a])
    inv_a = cv2.subtract(255, a3)
    return cv2.add(cv2.multiply(img, inv_a, scale=1.0 / 255.0),
                   cv2.multiply(ov[..., :3], a3, scale=1.0 / 255.0))


def composite_reference(base_rgb, over_rgba, vig=None, halo=True):
    """The same maths in float32 NumPy: the reference the SIMD path is tested and timed against."""
    h, w = base_rgb.shape[:2]
    ov = np.asarray(over_rgba).astype(np.float32)
    a = ov[..., 3:4] / 255.0
    img = base_rgb.astype(np.float32)
    if vig is not None:
        img = img * (vig.astype(np.float32) / 255.0)
    if halo:
        a_half = cv2.resize(ov[..., 3], (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        sh_half = cv2.GaussianBlur(a_half, (0, 0), 5.0)
        sh = np.minimum(sh_half * 1.55, 210.0)
        sh = cv2.resize(sh, (w, h), interpolation=cv2.INTER_LINEAR)
        img = img * ((255.0 - sh) / 255.0)[..., None]
    return np.clip(img * (1.0 - a) + ov[..., :3] * a, 0, 255).astype(np.uint8)
