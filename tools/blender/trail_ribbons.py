"""Light trails that stay exactly on a moving player: the path drawn so far, or a comet tail of the last seconds.

A trail is a curve along the player's real path whose visible part grows with bevel_factor_start/end. Three traps:

1. Blender's default bevel factor mapping ('RESOLUTION') counts curve POINTS, not length. Demo samples are evenly
   spaced in time, not in distance, so whenever the player speeds up or slows down the trail tip runs ahead of the
   player or lags behind (metres at full speed). Mapping 'SPLINE' measures along the length: with the fraction from
   arc_frac_at() (distance travelled along the polyline at time t / total length) the tip sits exactly on the player.
2. A teleporter (or a respawn) is one sample step of many metres. Left in, the trail draws a straight streak through
   the level. split_at_jumps() cuts the path there; each piece is its own curve.
3. A curve whose visible part is (almost) zero still renders the round bevel cap as a blob. Hide the object
   (hide_render, keyed) while it is that short.

Pure Python except the two functions at the bottom (need bpy). Positions are whatever units the scene uses (convert
UU to metres first, e.g. utblend.u2b); max_step in the same units.

    segs = split_at_jumps([(t, (x, y, z)), ...], max_step=6.5)
    trails = [make_trail(f"Trail_{i}", seg, depth=0.04, material=mat, collection=coll) for i, seg in enumerate(segs)]
    for frame, t in frames:                       # t = demo/race time shown at this frame
        for tr in trails:
            key_trail(tr, frame, t_head=t)              # path so far
            # key_trail(tr, frame, t_head=t, tail=0.8)  # comet: only the last 0.8 s
"""
import bisect
import math


def split_at_jumps(samples, max_step):
    """[(t, (x, y, z)), ...] -> list of segments (same format, >= 2 samples each), cut wherever one step is longer
    than max_step (teleporter, respawn, a gap in the data). Single stray samples are dropped."""
    segs, cur = [], []
    for s in samples:
        if cur and math.dist(cur[-1][1], s[1]) > max_step:
            if len(cur) >= 2:
                segs.append(cur)
            cur = []
        cur.append(s)
    if len(cur) >= 2:
        segs.append(cur)
    return segs


def cumulative_lengths(points):
    """Distance travelled along the polyline up to each point (starts at 0)."""
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    return cum


def arc_frac_at(seg_t, cum, t):
    """Fraction 0..1 of the segment's length covered at time t (linear between samples). Pair with
    bevel_factor_mapping_start/end = 'SPLINE'."""
    total = cum[-1]
    if total <= 1e-9 or t <= seg_t[0]:
        return 0.0
    if t >= seg_t[-1]:
        return 1.0
    i = max(0, min(len(seg_t) - 2, bisect.bisect_right(seg_t, t) - 1))
    dt = seg_t[i + 1] - seg_t[i]
    u = (t - seg_t[i]) / dt if dt > 1e-9 else 0.0
    return max(0.0, min(1.0, (cum[i] + (cum[i + 1] - cum[i]) * u) / total))


def trail_window(seg_t, cum, t_head, tail=None):
    """(start, end) bevel factors for a trail whose tip is at t_head; tail=None draws everything since the start,
    tail=seconds only that last stretch (a comet tail)."""
    end = arc_frac_at(seg_t, cum, t_head)
    start = 0.0 if tail is None else arc_frac_at(seg_t, cum, t_head - tail)
    return start, end


# --- Blender --------------------------------------------------------------------------------------------------------
class Trail:
    def __init__(self, obj, curve, seg_t, cum):
        self.obj, self.curve, self.seg_t, self.cum = obj, curve, seg_t, cum
        self._last = None          # (start, end, visible) last keyed, to key only changes
        self._frame = None         # frame of the last bevel key


def make_trail(name, segment, depth, material, collection, resolution=2):
    """A POLY curve through one segment with SPLINE bevel mapping. Returns a Trail for key_trail()."""
    import bpy
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = depth
    cu.bevel_resolution = resolution
    cu.use_fill_caps = True
    cu.bevel_factor_mapping_start = "SPLINE"
    cu.bevel_factor_mapping_end = "SPLINE"
    sp = cu.splines.new("POLY")
    sp.points.add(len(segment) - 1)
    for i, (_, p) in enumerate(segment):
        sp.points[i].co = (p[0], p[1], p[2], 1.0)
    if material is not None:
        cu.materials.append(material)
    ob = bpy.data.objects.new(name, cu)
    ob.visible_shadow = False
    collection.objects.link(ob)
    return Trail(ob, cu, [s[0] for s in segment], cumulative_lengths([s[1] for s in segment]))


def key_trail(trail, frame, t_head, tail=None, min_visible=0.0005, force=False):
    """Key the trail's visible window (and hide_render) at this frame. Keys only what changed; pass force=True on the
    first and last frame so the curve is pinned at both ends of the shot."""
    s, e = trail_window(trail.seg_t, trail.cum, t_head, tail)
    vis = (e - s) > min_visible
    last = trail._last
    if force or last is None or vis != last[2]:
        trail.obj.hide_render = not vis
        trail.obj.hide_viewport = not vis
        trail.obj.keyframe_insert("hide_render", frame=frame)
        trail.obj.keyframe_insert("hide_viewport", frame=frame)
    if force or last is None or abs(s - last[0]) > 1e-4 or abs(e - last[1]) > 1e-4:
        # Keys are skipped while nothing changes. Blender's default (Bezier) interpolation would then drift across that
        # gap (a trail creeping out before its time): hold the old value with a key on the frame before.
        if last is not None and trail._frame is not None and trail._frame < frame - 1:
            trail.curve.bevel_factor_start, trail.curve.bevel_factor_end = last[0], last[1]
            trail.curve.keyframe_insert("bevel_factor_start", frame=frame - 1)
            trail.curve.keyframe_insert("bevel_factor_end", frame=frame - 1)
        trail.curve.bevel_factor_start = s
        trail.curve.bevel_factor_end = e
        trail.curve.keyframe_insert("bevel_factor_start", frame=frame)
        trail.curve.keyframe_insert("bevel_factor_end", frame=frame)
        trail._frame = frame
    trail._last = (s, e, vis)
