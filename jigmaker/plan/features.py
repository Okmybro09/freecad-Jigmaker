"""What a part is made of, seen as shop work: a round part (its diameters and flats), steps and pockets of a
block (with their floors and walls), a plate's outline and windows, and its holes by axis."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from ..geom.faces import coaxial_cylinders, face_frame, face_points
from ..jigs import pocket as JP
from ..geom.bbox import tight as _tbb  # noqa: E402


AXES = [("+X", App.Vector(1, 0, 0)), ("-X", App.Vector(-1, 0, 0)), ("+Y", App.Vector(0, 1, 0)),
        ("-Y", App.Vector(0, -1, 0)), ("+Z", App.Vector(0, 0, 1)), ("-Z", App.Vector(0, 0, -1))]


SIDE = {"+X": "+X (Right)", "-X": "-X (Left)", "+Y": "+Y (Back)", "-Y": "-Y (Front)", "+Z": "+Z (Top)",
        "-Z": "-Z (Bottom)"}


def round_axis(shape):
    """(centre, unit axis, [(r, t0, t1)]) of the part's longest run of outer coaxial cylinders, or None."""
    groups = []
    for f in shape.Faces:
        su = f.Surface
        if not isinstance(su, Part.Cylinder) or H.concave(f):
            continue
        a = G.unit(su.Axis)
        c = su.Center
        for g in groups:
            if abs(abs(g[1].dot(a)) - 1) < 1e-6:
                off = c - g[0]
                if (off - g[1] * off.dot(g[1])).Length < 0.02:
                    g[2].append(f)
                    break
        else:
            groups.append([c, a, [f]])
    best, best_len = None, 0.0
    for c, a, fs in groups:
        cyl = coaxial_cylinders(shape, c, a)
        L = sum(t1 - t0 for _, t0, t1 in cyl)
        if L > best_len:
            best, best_len = (c, a, cyl), L
    if best is None:
        return None
    c, a, cyl = best
    pts = [(v.Point - c).dot(a) for v in shape.Vertexes]
    length = max(pts) - min(pts)
    rmax = max(r for r, _, _ in cyl)
    # a turned part: the round faces run most of its length, and nothing sticks out past the biggest one
    if best_len < 0.6 * length:
        return None
    for v in shape.Vertexes:
        off = v.Point - c
        if (off - a * off.dot(a)).Length > rmax + 0.05:
            return None
    return best


def axis_name(v):
    for n, a in AXES:
        if (G.unit(v) - a).Length < 1e-6:
            return n
    return None


def flats(shape, c, a, rmax):
    """Flats / keyways on a round part: flat faces along the axis, inside the biggest radius."""
    out = []
    for i, f in enumerate(shape.Faces):
        if not isinstance(f.Surface, Part.Plane):
            continue
        p0, n = face_frame(f)
        if abs(n.dot(a)) > 1e-6:
            continue
        off = p0 - c
        d = (off - a * off.dot(a)).dot(n)
        if d >= rmax - 0.02:
            continue
        walls = []
        ts = [(v.Point - c).dot(a) for v in f.Vertexes]
        mid = 0.5 * (max(ts) + min(ts))
        for j, g in enumerate(shape.Faces):
            if j == i or not isinstance(g.Surface, Part.Plane):
                continue
            q0, m = face_frame(g)
            if abs(abs(m.dot(a)) - 1) > 1e-6:
                continue
            # a shoulder looks back along the flat; the bar's end face beside it looks away (nothing to saw)
            if m.dot(a) * (mid - (q0 - c).dot(a)) <= 0:
                continue
            if any(e1.isSame(e2) for e1 in f.Edges for e2 in g.Edges):
                walls.append("Face%d" % (j + 1))
        out.append(dict(face="Face%d" % (i + 1), normal=n, depth=rmax - d, length=max(ts) - min(ts), walls=walls))
    return out


def prismatic_features(shape, stock_shape=None, axes=None):
    """Steps and pockets of a non-round part: [dict(kind 'step' | 'pocket', D axis name, floor, walls,
    depth)]. A floor is a flat face looking along an axis with air above it inside the stock; a step's
    waste runs out to a side of the stock, a pocket's is closed in."""
    bb = _tbb(shape)
    if stock_shape is None:
        stock_shape = Part.makeBox(bb.XLength, bb.YLength, bb.ZLength, App.Vector(bb.XMin, bb.YMin, bb.ZMin))
    try:
        hole_faces = {fn for h in H.find_holes(shape) for fn in h.faces}
    except Exception:
        hole_faces = set()
    M = H.fill_holes(shape)
    out = []
    faces = shape.Faces
    for i, f in enumerate(faces):
        name = "Face%d" % (i + 1)
        if name in hole_faces or not isinstance(f.Surface, Part.Plane):
            continue
        c, n = face_frame(f)
        an = axis_name(n)
        if an is None or (axes is not None and an.strip("+-") not in axes):
            continue
        top = max(v.Point.dot(n) for v in shape.Vertexes)
        if c.dot(n) >= top - 1e-6:
            continue                                     # an outside face of the part
        try:
            pts = face_points(f)
        except Exception:
            pts = [c]
        if not pts or any(M.isInside(q + n * 0.3, 1e-6, True) for q in pts[:3]):
            continue
        try:
            reg = JP.pocket_regions(stock_shape, shape, n, [name])
            rem = reg["removal"]
            if rem is None or rem.isNull() or rem.Volume < 0.5:
                continue
        except Exception:
            continue
        rb = _tbb(rem)
        lateral = []
        # open on a side when the waste runs out to the part's own edge there (past it is only bar)
        for ax, lo, hi, slo, shi in ((App.Vector(1, 0, 0), rb.XMin, rb.XMax, bb.XMin, bb.XMax),
                                     (App.Vector(0, 1, 0), rb.YMin, rb.YMax, bb.YMin, bb.YMax),
                                     (App.Vector(0, 0, 1), rb.ZMin, rb.ZMax, bb.ZMin, bb.ZMax)):
            if abs(ax.dot(n)) > 0.5:
                continue
            lateral += [lo <= slo + 0.05, hi >= shi - 0.05]
        walls = []
        for j, g in enumerate(faces):
            if j == i or not isinstance(g.Surface, Part.Plane):
                continue
            gc, m = face_frame(g)
            if abs(m.dot(n)) > 1e-6:
                continue
            if not any(e1.isSame(e2) for e1 in f.Edges for e2 in g.Edges):
                continue
            # a real wall of the step faces into the waste over the floor (the part's outside faces
            # beside the floor face away from it)
            q = gc + m * 0.5 + n * 0.5
            if rb.XMin - 1e-3 <= q.x <= rb.XMax + 1e-3 and rb.YMin - 1e-3 <= q.y <= rb.YMax + 1e-3 and \
                    rb.ZMin - 1e-3 <= q.z <= rb.ZMax + 1e-3:
                walls.append("Face%d" % (j + 1))
        out.append(dict(kind="step" if any(lateral) else "pocket", D=an, floor=name, walls=walls,
                        depth=top - c.dot(n), normal=n, region=rem))
    return out


def plate_axis(shape):
    """The thin direction of a plate / sheet part (thickness well under its other sizes), or None."""
    bb = _tbb(shape)
    dims = sorted([(bb.XLength, "X"), (bb.YLength, "Y"), (bb.ZLength, "Z")])
    if dims[0][0] <= 0.3 * dims[1][0]:
        return dims[0][1]
    return None


def slice_level(shape, v, lo, hi):
    """Where to slice a plate across its thin axis v for its outline: not at a flat face's height (a slice lying
    on a face is ambiguous - a tenon's top at half the thickness showed up as a second 'window', or the outline
    went missing), but in the middle of the band between flat-face heights with the fullest outline. A plain
    plate has one band: its middle, as before."""
    levels = {lo, hi}
    for f in shape.Faces:
        try:
            if type(f.Surface).__name__ == "Plane":
                u0, u1, v0, v1 = f.ParameterRange
                n = f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
                if abs(n.dot(v)) > 0.999:
                    levels.add(round(f.CenterOfMass.dot(v), 6))
        except Exception:
            pass
    levels = sorted(x for x in levels if lo - 1e-6 <= x <= hi + 1e-6)
    bands = [(a, b) for a, b in zip(levels, levels[1:]) if b - a > 0.05]
    mid = 0.5 * (lo + hi)
    if len(bands) <= 1:
        return mid if not bands else 0.5 * sum(bands[0])
    best, key = mid, None
    for a, b in bands:
        z = 0.5 * (a + b)
        try:
            area = max(abs(Part.Face(w).Area) for w in shape.slice(v, z) if w.isClosed())
        except Exception:
            continue
        k = (-round(area), abs(z - mid))
        if key is None or k < key:
            best, key = z, k
    return best


def outline(shape, axis):
    """(windows, curved, differs) of a plate's outline seen along its thin axis: through openings
    that aren't round holes, whether the outline has curves, whether it differs from a rectangle."""
    bb = _tbb(shape)
    v = dict(X=App.Vector(1, 0, 0), Y=App.Vector(0, 1, 0), Z=App.Vector(0, 0, 1))[axis]
    lo, hi = dict(X=(bb.XMin, bb.XMax), Y=(bb.YMin, bb.YMax), Z=(bb.ZMin, bb.ZMax))[axis]
    mid = slice_level(shape, v, lo, hi)
    wires = shape.slice(v, mid)
    if not wires:
        return 0, False, False
    areas = []
    for w in wires:
        try:
            if not w.isClosed():
                continue
            areas.append((abs(Part.Face(w).Area), w))
        except Exception:
            pass
    if not areas:
        return 0, False, False
    areas.sort(key=lambda a_: -a_[0])
    outer_a, outer = areas[0]
    windows = 0
    for a_, w in areas[1:]:
        per = sum(e.Length for e in w.Edges)
        # round (a drilled hole) when its area is a circle's for that perimeter
        if per <= 0 or 4 * math.pi * a_ / (per * per) < 0.97:
            windows += 1

    def straight(e):
        vs = e.Vertexes
        if len(vs) < 2:
            return False
        return abs((vs[0].Point - vs[-1].Point).Length - e.Length) < 1e-3 * max(1.0, e.Length)
    curved = not all(straight(e) for e in outer.Edges)
    w_, h_ = [x for k_, x in zip("XYZ", (bb.XLength, bb.YLength, bb.ZLength)) if k_ != axis]
    differs = outer_a < 0.995 * w_ * h_
    return windows, curved, differs


FILE_ONLY_MM3 = 300.0     # a corner radius / chamfer up to this much metal is filed to the template: no router


def outline_file_only(shape, axis):
    """Is everything outside the plate's outline (inside its bounding rectangle) in small pieces - rounded or
    chamfered corners - that a file takes off in a minute or two? Then routing with a Dremel first is just more
    work (and another jig)."""
    try:
        bb = _tbb(shape)
        v = dict(X=App.Vector(1, 0, 0), Y=App.Vector(0, 1, 0), Z=App.Vector(0, 0, 1))[axis]
        thick = dict(X=bb.XLength, Y=bb.YLength, Z=bb.ZLength)[axis]
        mid = slice_level(shape, v, *dict(X=(bb.XMin, bb.XMax), Y=(bb.YMin, bb.YMax), Z=(bb.ZMin, bb.ZMax))[axis])
        wires = shape.slice(v, mid)
        outer = max((Part.Face(w) for w in wires if w.isClosed()), key=lambda f_: abs(f_.Area))
        ob = _tbb(outer)
        lo = dict(X=bb.XMin, Y=bb.YMin, Z=bb.ZMin)[axis]
        prof = Part.Face(outer.OuterWire)
        prof.translate(v * (lo - mid))
        body = G.extrude(prof, v * thick)
        box = Part.makeBox(ob.XLength if axis != "X" else thick, ob.YLength if axis != "Y" else thick,
                           ob.ZLength if axis != "Z" else thick,
                           App.Vector(ob.XMin if axis != "X" else lo, ob.YMin if axis != "Y" else lo,
                                      ob.ZMin if axis != "Z" else lo))
        pieces = [x for x in box.cut(body).Solids if x.Volume > 1e-3]
        return bool(pieces) and all(x.Volume <= FILE_ONLY_MM3 for x in pieces)
    except Exception:
        return False


def dedupe(features, stock_shape, shape):
    """A step's wall looks like a floor from the side too: keep one feature per chunk of waste."""
    kept = []
    for ft in features:
        reg = ft.get("region")
        dup = False
        if reg is not None and not reg.isNull():
            for k in kept:
                r2 = k.get("region")
                if r2 is None or r2.isNull():
                    continue
                try:
                    if reg.common(r2).Volume > 0.5 * min(reg.Volume, r2.Volume):
                        dup = True
                        if ft["floor"] not in k["walls"]:
                            k["walls"].append(ft["floor"])
                        break
                except Exception:
                    pass
        if not dup:
            kept.append(ft)
    return kept


def plan(shape, stock_shape=None, allow_round=True):
    """allow_round=False: a round part cut from square / flat stock (a disc from flat bar) is planned like any
    plate - its round outline is shaped (round-bar planning has no outline step: it was left square)."""
    out = dict(round=None, flats=[], holes={}, size=None, features=[], plate=None, outline=None)
    bb = _tbb(shape)
    out["size"] = (bb.XLength, bb.YLength, bb.ZLength)
    ra = round_axis(shape) if allow_round else None
    if ra:
        c, a, cyl = ra
        rmax = max(r for r, _, _ in cyl)
        nm = axis_name(a) or axis_name(a * -1)
        out["round"] = dict(c=c, a=a, cyl=cyl, rmax=rmax, axis=nm.strip("+-") if nm else None)
        out["flats"] = flats(shape, c, a, rmax)
    else:
        pa = plate_axis(shape)
        out["plate"] = pa
        try:
            feats = prismatic_features(shape, stock_shape, axes=[pa] if pa else None)
            order = ["+Z", "-Z", "+Y", "-Y", "+X", "-X"]
            feats.sort(key=lambda ft: order.index(ft["D"]) if ft["D"] in order else 9)
            out["features"] = dedupe(feats, stock_shape if stock_shape is not None else
                                      Part.makeBox(bb.XLength, bb.YLength, bb.ZLength,
                                                   App.Vector(bb.XMin, bb.YMin, bb.ZMin)), shape)
        except Exception:
            out["features"] = []
        if pa:
            try:
                out["outline"] = outline(shape, pa)
                out["outline_file"] = bool(out["outline"] and out["outline"][2]) and outline_file_only(shape, pa)
            except Exception:
                out["outline"] = None
    try:
        for h in H.find_holes(shape):
            d = G.unit(h.axis)
            name = axis_name(d) or axis_name(d * -1) or "angled"
            out["holes"].setdefault(name.strip("+-"), []).append(h)
    except Exception:
        pass
    return out
