"""Sander pivot jigs: perfect round ends swung on a pin through the end hole."""
import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from ..geom.bbox import tight as _tbb  # noqa: E402


def radius_arcs(model_shape, direction, min_r=1.0):
    """Convex round ends (cylindrical faces whose axis is along the tool direction) that
    have a hole at their centre to pivot on. Returns list of (R, hole)."""
    D = G.unit(direction)
    holes = H.find_holes(model_shape)
    out = []
    for f in model_shape.Faces:
        s = f.Surface
        if not isinstance(s, Part.Cylinder):
            continue
        try:
            if H.concave(f):
                continue
        except Exception:
            continue
        a = G.unit(s.Axis)
        if abs(abs(a.dot(D)) - 1.0) > 1e-6 or s.Radius < min_r:
            continue
        pivot = None
        for h in holes:
            if H.coaxial(h.center, h.axis, G.vec(s.Center), a):
                pivot = h
                break
        out.append((s.Radius, pivot))
    uniq = []
    for R, h in out:
        if not any(abs(R - R2) < 1e-3 and (h is h2) for R2, h2 in uniq):
            uniq.append((R, h))
    return uniq


def sanded_away(stock_shape, model_shape, direction):
    """What the disc takes off: the waste round each round end that has a pivot hole (within 1.5 x its radius of
    the hole - the corners sawn off close to the line)."""
    D = G.unit(direction)
    try:
        waste = stock_shape.cut(model_shape)
    except Exception:
        return Part.Shape()
    reach = []
    bb = _tbb(stock_shape)
    L = bb.DiagonalLength + 2.0
    for R, h in radius_arcs(model_shape, direction):
        if h is None:
            continue
        c = G.vec(h.center) - D * (L / 2)     # right through the stock along the pin
        reach.append(Part.makeCylinder(1.5 * R, L, c, D))
    if not reach or waste.isNull():
        return Part.Shape()
    try:
        return waste.common(G.safe_fuse(reach))
    except Exception:
        return Part.Shape()


def sander_pivots(model_shape, direction, p, place_at):
    """One pivot plate + setting gauge for each (radius, pin) pair, laid out at place_at."""
    warnings, notes, shapes = [], [], []
    comp = p.get("HoleCompensation", 0.1)
    x = 0.0
    arcs = radius_arcs(model_shape, direction)
    if not arcs:
        return Part.Shape(), ["No round ends found from this side."], notes
    done = {}
    for R, h in arcs:
        if h is None:
            warnings.append("A R%.2f round end has no hole at its centre to pivot on - drill a temporary "
                            "pivot hole in the waste, or file it with a guide." % R)
            continue
        pin = h.diameter
        k = (round(R, 2), round(pin, 2))
        if k in done:                   # same radius on the same size pin: the same plate and setting
            done[k] += 1
            continue
        done[k] = 1
        plate = Part.makeBox(60, 40, 8, App.Vector(x, 0, 0))
        plate = plate.cut(Part.makeCylinder(pin / 2 + comp, 12, App.Vector(x + 30, 20, -1)))
        for sx in (x + 8, x + 52):            # clamp slots
            plate = plate.cut(Part.makeBox(6, 22, 12, App.Vector(sx - 3, 9, -1)))
        L = R + 10.0
        gauge = Part.makeBox(L, 14, 6, App.Vector(x, 50, 0))
        gauge = gauge.cut(Part.makeCylinder(pin / 2 + comp, 10, App.Vector(x + 10, 57, -1)))
        # gauge end face is exactly R from the pin centre: x + 10 + R
        shapes += [plate, gauge]
        notes.append("R%.2f round end on a Ø%.2f pin (the shank of a %.2f mm drill bit, pushed into the plate's "
                     "hole): put the gauge on the pin, push the plate until the gauge's end touches the disc (motor "
                     "OFF), clamp the plate, remove the gauge, put the part on the pin and swing it slowly against "
                     "the disc until it stops taking metal" % (R, pin, pin))
        x += 70.0
    for i, ((R, pin), n) in enumerate(done.items()):
        if n > 1:
            notes.append("The same plate and setting does all %d R%.2f ends - sand them one after another" % (n, R))
    if not shapes:
        return Part.Shape(), warnings, notes
    c = Part.makeCompound(shapes)
    c.translate(place_at)
    return c, warnings, notes
