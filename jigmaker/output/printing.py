# -*- coding: utf-8 -*-
"""Can each printed piece actually be printed on an ordinary FDM printer, without supports?

orient(shape)  -> the piece turned onto its best face (least support, fits the bed), at the origin.
check(shape)   -> list of (level, message) for a piece already lying as it will be printed.

Rules (PLA / PETG, 0.4 mm nozzle):
  * fits the bed (either way round) and under the height limit
  * stands on a flat face (first layer area)
  * nothing faces down steeper than 45 deg except bridges (flat ceilings) up to BRIDGE mm across
  * horizontal holes bigger than SAG_D mm across will sag at the top
  * walls at least MIN_WALL mm (3 perimeters would be 1.2 mm)
  * a tall narrow piece needs a brim
"""
import math

import FreeCAD as App
import Part

from ..geom import base as G

BRIDGE = 20.0       # mm a flat ceiling may span with no support
OVERHANG = 0.707    # cos 45: a face whose normal points down more than this needs support
SAG_D = 12.0        # a horizontal hole up to this size prints fine (drooping a little at the top)
MIN_WALL = 1.0      # mm
MIN_FACE = 2.0      # mm2: smaller downward bits are ignored (edge chamfers, slicer handles them)
STRIP = 10.0        # mm: a ceiling narrower than this is a strip, bridged along its length
LONG_BRIDGE = 60.0  # mm: longest strip bridge an ordinary printer manages
CEIL_BRIDGE = 45.0  # mm: a flat ceiling this wide still bridges (fan on) - it sags a few tenths, so only over a gap
                    # that allows for it (a guide's tunnel roof); worth it to keep big guide holes upright
NARROW = 2.0        # mm: faces narrower than this (engraving walls, feather edges) don't count as walls


def bed_size():
    from ..shop import settings
    x, y = settings.bed()
    return x, y, 250.0


def _face_normal(f):
    u0, u1, v0, v1 = f.ParameterRange
    return f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)), f.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))


def stand_faces(shape):
    """[(area, outward normal)] of flat faces the piece can stand on (nothing sticks out past them)."""
    out = []
    pts = [v.Point for v in shape.Vertexes]
    for f in shape.Faces:
        if not isinstance(f.Surface, Part.Plane):
            continue
        try:
            n, p0 = _face_normal(f)
        except Exception:
            continue
        if max((q - p0).dot(n) for q in pts) > 1e-3:
            continue
        if not any((n - m).Length < 1e-6 for _, m in out):
            out.append((f.Area, n))
        else:
            k = [i for i, (_, m) in enumerate(out) if (n - m).Length < 1e-6][0]
            out[k] = (out[k][0] + f.Area, out[k][1])
    out.sort(key=lambda x: -x[0])
    return out


def place(shape, n):
    """Turn the piece so the face with outward normal n is on the bed, corner at the origin."""
    s = shape.copy()
    rot = App.Rotation(n, App.Vector(0, 0, -1))
    s.Placement = App.Placement(App.Vector(), rot).multiply(s.Placement)
    b = s.BoundBox
    s.translate(App.Vector(-b.XMin, -b.YMin, -b.ZMin))
    return s


def _width(f):
    """Rough width of a face: 4 x area / perimeter (a strip of width w -> ~2w, a square side a -> a)."""
    try:
        per = sum(e.Length for e in f.Edges)
        return 4.0 * f.Area / per if per > 1e-9 else 0.0
    except Exception:
        return 0.0


def _concave_cyl(f):
    try:
        from ..geom.holes import concave
        return concave(f)
    except Exception:
        return True


def support_report(s):
    """For a piece lying on the bed (z = 0): what would need support.
    Returns dict(contact, support=[(area, why)], sag=[dia], bridge=[(area, span, z)])."""
    contact, support, sag, bridge = 0.0, [], [], []
    for f in s.Faces:
        b = f.BoundBox
        surf = f.Surface
        if isinstance(surf, Part.Plane):
            try:
                n, _ = _face_normal(f)
            except Exception:
                continue
            if n.z < -0.999:
                if b.ZMax < 0.02:
                    contact += f.Area
                    continue
                width = _width(f)
                span = min(b.XLength, b.YLength)
                if width <= STRIP:
                    # a narrow strip (the wall over a saw slot, the edge of a bore): bridged along
                    # its length from end to end
                    span = max(b.XLength, b.YLength) if width < 0.5 * span else span
                    if span > LONG_BRIDGE and f.Area > MIN_FACE:
                        support.append((f.Area, "a %.0f mm bridge at %.1f mm up" % (span, b.ZMin)))
                elif span > CEIL_BRIDGE and f.Area > MIN_FACE:
                    support.append((f.Area, "a flat ceiling %.0f mm across at %.1f mm up" % (span, b.ZMin)))
                elif span > BRIDGE and f.Area > MIN_FACE:
                    bridge.append((f.Area, span, b.ZMin))
            elif n.z < -OVERHANG and f.Area > MIN_FACE and b.ZMin > 0.02:
                ang = math.degrees(math.acos(max(-1.0, min(1.0, -n.z))))
                support.append((f.Area, "a face sloping %.0f deg past vertical at %.1f mm up" % (90 - ang, b.ZMin)))
        elif isinstance(surf, Part.Cylinder):
            a = surf.Axis
            if abs(a.z) < 0.3 and 2 * surf.Radius > SAG_D and _concave_cyl(f):
                sag.append(2 * surf.Radius)
    return dict(contact=contact, support=support, sag=sag, bridge=bridge)


def _score(s, bed):
    bb = s.BoundBox
    fits = (bb.XLength <= bed[0] + 1e-6 and bb.YLength <= bed[1] + 1e-6) or \
           (bb.YLength <= bed[0] + 1e-6 and bb.XLength <= bed[1] + 1e-6)
    fits = fits and bb.ZLength <= bed[2] + 1e-6
    r = support_report(s)
    sup = sum(a for a, _ in r["support"])
    br = sum(a for a, _, _ in r["bridge"])
    return ((0 if fits else 1), round(sup, 1), len(r["sag"]), round(br, 0), -round(r["contact"], 0), bb.ZLength), r


def orient(shape, bed=None, prefer=None):
    """The piece on its best face: fits the bed, needs the least support, then the biggest first layer,
    then the lowest. Falls back to the shape as it is.
    prefer = a Placement that stands the piece the way it's used (a saw / length block: top face up). It wins if it
    fits the bed and needs no support - a socket printed standing has true walls and a clean top face."""
    bed = bed or bed_size()
    if prefer is not None:
        try:
            s = G.xform(shape, prefer)
            b = s.BoundBox
            s.translate(App.Vector(-b.XMin, -b.YMin, -b.ZMin))
            sc, r = _score(s, bed)
            if sc[0] == 0 and sc[1] == 0 and r["contact"] >= 1.0:
                return s
        except Exception:
            pass
    try:
        cands = stand_faces(shape)[:8]
        best = None
        for area, n in cands:
            s = place(shape, n)
            sc, _ = _score(s, bed)
            if best is None or sc < best[0]:
                best = (sc, s)
        if best is not None:
            return best[1]
        b = shape.BoundBox
        s = shape.copy()
        s.translate(App.Vector(-b.XMin, -b.YMin, -b.ZMin))
        return s
    except Exception:
        return shape


def wall_thickness(s, limit=MIN_WALL):
    """Thin spots: [(thickness, where)] measured straight in from each flat face's middle."""
    from ..geom.holes import ray_segments
    out = []
    boxes = None                     # every face's box, once (as numbers): tried from each face's ray
    for f in s.Faces:
        if not isinstance(f.Surface, Part.Plane) or f.Area < 1.0 or _width(f) < NARROW:
            continue
        try:
            n, p = _face_normal(f)
            if not f.isInside(p, 1e-4, True):
                continue
            if boxes is None:
                boxes = _face_boxes(s)
            segs = _short_ray(s, f, p + n * 0.01, n * -1, limit + 2.0, lo=0.01, boxes=boxes)
            if segs is None:
                segs = ray_segments(s, p + n * 0.01, n * -1, maxlen=limit + 2.0)
        except Exception:
            continue
        if segs and segs[0][0] < 0.05:
            t = segs[0][1] - segs[0][0]
            if abs(n.z) > 0.99 and t >= 0.4 - 1e-3:
                continue        # a flat skin, thin only in the layer direction (a spacer plate): 2+ layers print fine
            if t < limit - 1e-3:
                out.append((t, p))
    return out


def _face_boxes(s):
    out = []
    try:
        for g in s.Faces:
            b = g.BoundBox
            out.append((g, (b.XMin, b.YMin, b.ZMin, b.XMax, b.YMax, b.ZMax)))
    except Exception:
        return None
    return out


def _short_ray(s, own, start, d, length, lo=0.0, boxes=None):
    """[(lo, t)] - the ray in from a face (crossed at lo) leaves the solid at t, the first other face it crosses - or [] if it
    crosses none within length (thicker than that), or None (work it out the slow way). Only the faces whose box the
    short ray passes through are tried: a contoured jig has hundreds of small step faces, and a boolean of the whole
    solid with a line from each one took its check over half a minute in the real FreeCAD."""
    try:
        end = start + d * length
        seg = Part.LineSegment(start, end).toShape()
        e = 0.02
        lo_ = (min(start.x, end.x) - e, min(start.y, end.y) - e, min(start.z, end.z) - e)
        hi_ = (max(start.x, end.x) + e, max(start.y, end.y) + e, max(start.z, end.z) + e)
        best = None
        for g, b in boxes if boxes is not None else _face_boxes(s):
            if b[0] > hi_[0] or b[3] < lo_[0] or b[1] > hi_[1] or b[4] < lo_[1] or b[2] > hi_[2] or b[5] < lo_[2]:
                continue
            if g.isSame(own):
                continue
            for v in g.section(seg).Vertexes:
                t = (v.Point - start).dot(d)
                if t > 1e-4 and (best is None or t < best):
                    best = t
        if best is None:
            return []
        if not s.isInside(start + d * (0.5 * best), 1e-6, True):
            return []               # the ray went out of the solid, not in (a face the wrong way round)
        return [(lo, best)]
    except Exception:
        return None


def check(s, bed=None, name="", walls=True):
    """[(level, message)] for a piece already lying as it will be printed."""
    bed = bed or bed_size()
    out = []
    who = (name + ": ") if name else ""
    bb = s.BoundBox
    if not s.isValid():
        out.append(("error", who + "the shape isn't a valid solid - the STL may have holes. Regenerate the jig."))
    try:
        if any(not sh.isClosed() for sh in s.Shells):
            out.append(("error", who + "the surface isn't closed - the STL will have holes."))
    except Exception:
        pass
    flat = sorted((bb.XLength, bb.YLength))
    if not ((flat[0] <= min(bed[:2]) + 1e-6) and (flat[1] <= max(bed[:2]) + 1e-6)):
        out.append(("error", who + "%.0f x %.0f mm doesn't fit the %.0f x %.0f mm bed - turn on tiles (Split for "
                    "bed) or change the bed size in Settings." % (bb.XLength, bb.YLength, bed[0], bed[1])))
    if bb.ZLength > bed[2] + 1e-6:
        out.append(("error", who + "%.0f mm tall - more than the printer's %.0f mm." % (bb.ZLength, bed[2])))
    r = support_report(s)
    if r["contact"] < 1.0:
        out.append(("error", who + "nothing flat sits on the bed - it can't be printed without supports."))
    sup = sum(a for a, _ in r["support"])
    if sup > 0:
        worst = max(r["support"])[1]
        out.append(("warn", who + "needs supports under %.0f mm2 (e.g. %s). Print it with supports, or report it "
                    "(this should not happen)." % (sup, worst)))
    if r["bridge"]:
        span = max(x for _, x, _ in r["bridge"])
        out.append(("ok", who + "bridges a flat ceiling %.0f mm across - fine with the part-cooling fan on; it sags a "
                    "few tenths, which the gap over the part allows for." % span))
    if r["sag"]:
        out.append(("warn", who + "horizontal hole%s of Ø%s mm will sag a little at the top - check the fit, "
                    "clean it up with a round file." % ("s" if len(r["sag"]) > 1 else "",
                                                        ", ".join("%.0f" % d for d in sorted(set(r["sag"]))))))
    if r["contact"] > 0 and bb.ZLength > 30 and bb.ZLength > 4 * math.sqrt(r["contact"]):
        out.append(("ok", who + "tall and narrow on the bed (%.0f mm high on %.0f mm2) - use a brim."
                    % (bb.ZLength, r["contact"])))
    if walls:
        thin = wall_thickness(s)
        if thin:
            t = min(x for x, _ in thin)
            out.append(("warn", who + "%d wall%s thinner than %.1f mm (thinnest %.2f mm) - it may print weak or "
                        "not at all." % (len(thin), "" if len(thin) == 1 else "s", MIN_WALL, t)))
    return out


def check_jig(jig, bed=None, walls=True):
    """Check every printed piece of a jig as post process will export it."""
    out = []
    sh = jig.Shape
    if sh.isNull():
        return out
    sols = sh.Solids or [sh]
    frames = bench_frames(jig, len(sols))
    for i, so in enumerate(sols):
        name = jig.Label + (" piece %d" % (i + 1) if len(sols) > 1 else "")
        out += check(orient(so, bed, frames[i]), bed, name, walls)
    return out


def bench_frames(jig, n):
    """Per piece: its bench Placement (BenchFrames), or None."""
    fr = list(getattr(jig, "BenchFrames", None) or [])
    if len(fr) != n:
        return [None] * n
    from ..doc.jig import frame_of
    try:
        return [frame_of(t) for t in fr]
    except Exception:
        return [None] * n
