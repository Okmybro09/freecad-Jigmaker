"""OCC helpers: frames, solids, offsets, 2D unions, extrusions."""
import math

import FreeCAD as App
import Part
from .bbox import tight as _tbb  # noqa: E402


Z = App.Vector(0, 0, 1)


LIN_TOL = 1e-3

# the six sides a jig can work from (approach direction = the way the tool points out of the part)
DIRECTIONS = {
    "+Z (Top)": (0, 0, 1), "-Z (Bottom)": (0, 0, -1),
    "+X (Right)": (1, 0, 0), "-X (Left)": (-1, 0, 0),
    "+Y (Back)": (0, 1, 0), "-Y (Front)": (0, -1, 0),
}
DIRECTION_NAMES = list(DIRECTIONS) + ["Custom"]


def direction_vector(name, custom=None):
    if name == "Custom" and custom is not None:
        return unit(custom)
    return App.Vector(*DIRECTIONS.get(name, (0, 0, 1)))


def direction_name(v, tol=1e-6):
    """'+X (Right)' for an axis vector, None for anything else."""
    v = unit(v)
    for name, d in DIRECTIONS.items():
        if (App.Vector(*d) - v).Length < tol:
            return name
    return None


def side_word(name):
    """'+X (Right)' -> 'right'."""
    return name.split("(")[-1].rstrip(")").lower() if "(" in name else name


def drop_specks(shape, min_vol=1.0):
    """Leave out slivers a boolean can leave behind (they'd be exported as junk STLs)."""
    try:
        sols = shape.Solids
        keep = [x for x in sols if x.Volume >= min_vol]
        if len(keep) == len(sols) or not keep:
            return shape
        return keep[0] if len(keep) == 1 else Part.makeCompound(keep)
    except Exception:
        return shape


def vec(v):
    return App.Vector(v.x, v.y, v.z)


def edge_pts(e, n):
    """Points along an edge; none for a degenerate one (the zero-length 'edge' at a cone's tip or a sphere's pole -
    real FreeCAD raises "Discretization of edge failed" on it, which used to make whole faces get skipped: a
    drill-point cone was missed and every blind drilled hole looked flat-bottomed)."""
    if getattr(e, "Degenerated", False):
        return []
    try:
        return e.discretize(n)
    except Exception:
        return []


def unit(v):
    v = vec(v)
    if v.Length < 1e-12:
        return App.Vector(0, 0, 1)
    v.normalize()
    return v


def xform(shape, placement):
    """Return a copy of shape moved by placement (exact, no geometry conversion)."""
    s = shape.copy()
    s.Placement = placement.multiply(s.Placement)
    return s


def local_frame(direction):
    """Placement that maps the approach direction onto +Z."""
    rot = App.Rotation(unit(direction), Z)
    return App.Placement(App.Vector(0, 0, 0), rot)


_SQUARE_CACHE = {}


def _square_up(fr, stock_shape):
    """A drill direction off the X / Y / Z axes (Custom): the frame turned about the drill so the stock lies square
    in it - its box across the drill as small as it goes, its straight edges along X / Y. local_frame alone leaves
    it at whatever angle the rotation happened to give (a hex bit drilled on a flat at 30 degrees lay diagonally:
    no sleeve, a twisted cap). Tried at the angles of the stock's straight edges across the drill."""
    try:
        key = (tuple(round(x, 6) for x in fr.Rotation.Q), len(stock_shape.Edges),
               round(stock_shape.Volume, 3), tuple(round(x, 3) for x in (stock_shape.BoundBox.Center)))
    except Exception:
        key = None
    if key is not None and key in _SQUARE_CACHE:
        return _SQUARE_CACHE[key]
    angs = {0.0}
    for e in stock_shape.Edges:
        try:
            if e.Curve.__class__.__name__ not in ("Line", "LineSegment") or e.Length < 0.5:
                continue
            d = fr.Rotation.multVec(e.Vertexes[-1].Point - e.Vertexes[0].Point)
        except Exception:
            continue
        if math.hypot(d.x, d.y) < 0.3 * d.Length:
            continue                                  # (nearly) along the drill
        angs.add(round(math.degrees(math.atan2(d.y, d.x)) % 90.0, 1))
    best, out = None, fr
    for a in sorted(angs)[:48]:
        f2 = App.Placement(App.Vector(), App.Rotation(Z, -a)).multiply(fr)
        try:
            bb = _tbb(xform(stock_shape, f2))
        except Exception:
            continue
        area = bb.XLength * bb.YLength
        if best is None or area < best - 1e-6:
            best, out = area, f2
    if key is not None:
        _SQUARE_CACHE[key] = out
    return out


def setup_frame(direction, stock_shape=None):
    """Local frame of a setup: drill direction -> +Z, and the stock's long side -> X
    (so drill charts are always drawn 'landscape' and sleeves slide along X)."""
    fr = local_frame(direction)
    if stock_shape is None:
        return fr
    dv = unit(direction)
    if max(abs(dv.x), abs(dv.y), abs(dv.z)) < 0.9999:       # Custom: turn the stock square to the frame first
        try:
            fr = _square_up(fr, stock_shape)
        except Exception:
            pass
    try:
        bb = _tbb(xform(stock_shape, fr))
    except Exception:
        return fr
    if bb.YLength > bb.XLength + 1e-6:
        fr = App.Placement(App.Vector(), App.Rotation(Z, 90)).multiply(fr)
    return fr


def has_flat_base(stock_local):
    """Does the stock have a flat face on its underside to rest on the drill press table?"""
    bb = _tbb(stock_local)
    for f in stock_local.Faces:
        if isinstance(f.Surface, Part.Plane) and _tbb(f).ZMax < bb.ZMin + 1e-3:
            if f.Area > 0.1 * bb.XLength * bb.YLength:
                return True
    return False


def is_boxlike(shape):
    bb = _tbb(shape)
    vb = bb.XLength * bb.YLength * bb.ZLength
    return len(shape.Faces) == 6 and vb > 0 and abs(shape.Volume - vb) < 1e-6 * vb + 1e-6


def point_inside(shape):
    """A point that is really inside a solid (just behind one of its faces) - the bound box
    centre isn't, for an L or a tube."""
    for f in shape.Faces:
        try:
            u0, u1, v0, v1 = f.ParameterRange
            u, v = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
            q = f.valueAt(u, v) - f.normalAt(u, v) * 1e-3
            if shape.isInside(q, 1e-7, False):
                return q
        except Exception:
            continue
    return None


def as_solid(shape, probe=None):
    """Offsets of complicated solids (holes, steps) often come back as a closed SHELL - hollow,
    so rays and booleans pass straight through it (that's how guide holes went missing).
    Turn closed shells into solids; returns None if it can't."""
    if shape is None or shape.isNull():
        return None
    if shape.Solids:
        return shape if len(shape.Solids) == 1 else Part.makeCompound(shape.Solids)
    out = []
    for sh in shape.Shells:
        try:
            so = Part.Solid(sh)
            if so.Volume < 0 or (probe is not None and not so.isInside(probe, 1e-4, True)):
                so = so.reversed() if hasattr(so, "reversed") else so
            if abs(so.Volume) > 1e-6:
                out.append(so)
        except Exception:
            continue
    if not out:
        return None
    if len(out) == 1:
        return out[0]
    # several closed shells: the biggest is the outside, shells inside it are voids (a tube's bore)
    out.sort(key=lambda x: -abs(x.Volume))
    big, rest = out[0], out[1:]
    inner = [x for x in rest if big.isInside(point_inside(x) or _tbb(x).Center, 1e-4, False)]
    others = [x for x in rest if x not in inner]
    if inner:
        try:
            big = big.cut(inner)
        except Exception:
            pass
    return big if not others else Part.makeCompound([big] + others)


def analytic(shape):
    """Every face a plane, cylinder, cone, sphere or torus. A grown bar with a flat gets offset / spline blends
    along the flat's edges; slicing those over and over (silhouette_sweep) can take OCC many minutes."""
    kinds = tuple(getattr(Part, n) for n in ("Plane", "Cylinder", "Cone", "Sphere", "Toroid") if hasattr(Part, n))
    try:
        return all(isinstance(f.Surface, kinds) for f in shape.Faces)
    except Exception:
        return False


def grow(shape, clearance):
    """Offset a solid outward by clearance (fit gap). Returns (solid, warning)."""
    if clearance <= 1e-6:
        return shape.copy(), None
    if is_boxlike(shape):
        bb = _tbb(shape)
        c = clearance
        return Part.makeBox(bb.XLength + 2 * c, bb.YLength + 2 * c, bb.ZLength + 2 * c,
                            App.Vector(bb.XMin - c, bb.YMin - c, bb.ZMin - c)), None
    try:
        clean = shape.removeSplitter()    # coplanar split faces (left by booleans) break offsets
    except Exception:
        clean = shape
    for join in (2, 0):
        try:
            g = as_solid(clean.makeOffsetShape(clearance, 1e-3, False, False, 0, join), point_inside(clean))
            if g is not None and g.isValid() and g.Volume > shape.Volume:
                return g, None
        except Exception:
            continue
    # fallback: sweep the shape a clearance each way along X, Y and Z (square corners, same gap)
    try:
        c = clearance
        copies = []
        for v in (App.Vector(c, 0, 0), App.Vector(-c, 0, 0), App.Vector(0, c, 0), App.Vector(0, -c, 0),
                  App.Vector(0, 0, c), App.Vector(0, 0, -c)):
            t = clean.copy()
            t.translate(v)
            copies.append(t)
        g = safe_fuse([clean.copy()] + copies)
        g = g.Solids[0] if len(g.Solids) == 1 else g
        if g.isValid() and g.Volume > shape.Volume:
            try:
                g = g.removeSplitter()
            except Exception:
                pass
            return g, None
    except Exception:
        pass
    return shape.copy(), "Offset of stock failed - cavity made with zero clearance."


def round_wire(w):
    """A hole's outline: a circle, or an ellipse (a hole met at an angle), whatever curve type the
    section came back as - tested by shape: area = pi/4 * width * height of its box."""
    try:
        if all(isinstance(e.Curve, Part.Circle) for e in w.Edges):
            return True
        f = Part.Face(w)
        bb = _tbb(f)
        a = abs(f.Area)
        if a < 1e-9:
            return True
        lx, ly = bb.XLength, bb.YLength
        return abs(a - math.pi / 4.0 * lx * ly) < 0.02 * a and \
            not any(isinstance(e.Curve, Part.Line) for e in w.Edges)
    except Exception:
        return True


def outer_faces(shape, z):
    """Cross-section of shape at height z. Round voids (holes, a tube's bore) are filled so a
    jig never plugs into them; other openings (a pocket cut into the stock, open to the jig's
    side) stay open, so the jig can reach down into them to guide holes on the pocket floor."""
    out = []
    try:
        wires = shape.slice(Z, z)
        if not wires:
            return out
        made = Part.makeFace(wires, "Part::FaceMakerBullseye")
        for f in made.Faces:
            inner = [w for w in f.Wires if not w.isSame(f.OuterWire) and not round_wire(w)]
            if not inner:
                out.append(Part.Face(f.OuterWire))
                continue
            try:
                g = Part.makeFace([f.OuterWire] + inner, "Part::FaceMakerBullseye")
                out += list(g.Faces) or [Part.Face(f.OuterWire)]
            except Exception:
                out.append(Part.Face(f.OuterWire))
    except Exception:
        pass
    return out


def z_levels(shape, z_lo, z_hi, n=24):
    bb = _tbb(shape)
    lo, hi = max(z_lo, bb.ZMin), min(z_hi, bb.ZMax)
    eps = 1e-3
    flats = []
    for f in shape.Faces:   # flat horizontal faces
        try:
            if isinstance(f.Surface, Part.Plane) and abs(abs(unit(f.Surface.Axis).z) - 1) < 1e-9:
                flats.append(_tbb(f).ZMin)
        except Exception:
            continue
    zs = set()
    if hi - lo > 2 * eps:
        for i in range(n + 1):
            z = lo + eps + (hi - lo - 2 * eps) * i / float(n)
            # never slice exactly through a flat face: the section there is degenerate
            if all(abs(z - zf) > 2 * eps for zf in flats):
                zs.add(round(z, 6))
    for zf in flats:        # ... but just below and just above each one
        for z in (zf - eps, zf + eps):
            if lo < z < hi:
                zs.add(round(z, 6))
    return sorted(zs)


def extrude(shape, v):
    """Extrude face(s) along v and always get proper (positive-volume) solids: a face whose
    normal points against v would otherwise give an inside-out solid that booleans and
    rays silently get wrong."""
    faces = shape.Faces if hasattr(shape, "Faces") else [shape]
    out = []
    for f in faces:
        try:
            u0, u1, v0, v1 = f.ParameterRange
            n = f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            if n.dot(v) < 0:
                f = f.reversed()
        except Exception:
            pass
        so = f.extrude(v)
        try:
            if so.Volume < 0:
                so = so.reversed()
        except Exception:
            pass
        out.append(so)
    if not out:
        return Part.Shape()
    return out[0] if len(out) == 1 else Part.makeCompound(out)


def union2d(a, b):
    """Union of flat faces (2D): fuse + tidy, or None."""
    if a is None:
        return b
    try:
        r = a.fuse(b)
        try:
            r = r.removeSplitter()
        except Exception:
            pass
        return r if r.Faces else a
    except Exception:
        return a


def safe_fuse(shapes):
    """Fuse solids robustly: a normal fuse, then a slightly fuzzy one (coincident faces), and if
    both fail a compound - which works just as well as a cutting tool."""
    shapes = [x for x in shapes if x is not None and not x.isNull()]
    if not shapes:
        return None
    if len(shapes) == 1:
        return shapes[0]
    for tol in (None, 1e-5, 1e-3):
        try:
            r = shapes[0].fuse(shapes[1:]) if tol is None else shapes[0].fuse(shapes[1:], tol)
            if not r.isNull() and r.Solids:
                return r
        except Exception:
            continue
    return Part.makeCompound(shapes)


def checked_fuse(a, others):
    """a fused with others, or None - checked: a union is never smaller than any piece of it. Real FreeCAD's OCC
    can return a 'valid' union smaller than one of its inputs when faces coincide (a straightedge template's
    lips on its own walls: 26,700 mm3 of pad + lips came back as 16,000). Tries a plain fuse, then slightly
    fuzzy ones, then one piece at a time."""
    others = [x for x in others if x is not None and not x.isNull()]
    if not others:
        return a

    def good(r, parts):
        try:
            return (not r.isNull() and r.isValid() and r.Solids and
                    r.Volume >= max(x.Volume for x in parts) - max(0.5, 1e-4 * r.Volume))
        except Exception:
            return False

    for tol in (None, 1e-5, 1e-3):
        try:
            r = a.fuse(others) if tol is None else a.fuse(others, tol)
            if good(r, [a] + others):
                return r
        except Exception:
            continue
    r = a
    for o in others:
        nxt = None
        for tol in (None, 1e-5, 1e-3):
            try:
                t = r.fuse(o) if tol is None else r.fuse(o, tol)
                if good(t, [r, o]):
                    nxt = t
                    break
            except Exception:
                continue
        if nxt is None:
            return None
        r = nxt
    return r


def tools_of(shape):
    """A cutting tool as a list: a compound of overlapping solids is not a valid single tool."""
    if shape is None:
        return []
    try:
        if len(shape.Solids) > 1:
            return list(shape.Solids)
    except Exception:
        pass
    return [shape]


def cut_each(shape, tool):
    """shape minus a cutting tool that may be several overlapping solids (tools_of), one solid at a time. Cut in
    one go, OCC 8.0.2 (FreeCAD 26.3) can leave the overlap of two tool solids behind as a loose solid of its own -
    a round bar's clamshell got a bar-shaped lump inside its top half and a guide-hole column 1.8 m long."""
    ts = tools_of(tool)
    if len(ts) < 2:
        return shape.cut(ts)
    out = shape
    for t in ts:
        out = out.cut(t)
    return out


def offset2d(face, d, join=0):
    """face.makeOffset2D(d) the way it's meant: d > 0 grows it, d < 0 shrinks it. Real FreeCAD offsets by the
    face's orientation - a section whose face came out reversed (a round bar's slices fused into one) grew INWARD:
    a sleeve's bore 14.75 mm in radius on a 15 mm bar, the jig 0.25 mm into the metal all round. So the result is
    checked by its area and the offset turned round if it went the wrong way. Raises like makeOffset2D.
    A compound holding one face is offset as that face."""
    try:
        if not isinstance(face, Part.Face) and len(face.Faces) == 1:
            face = face.Faces[0]
    except Exception:
        pass
    o = face.makeOffset2D(d, join, False, False, False)
    try:
        a0, a1 = face.Area, o.Area
        if abs(d) > 1e-9 and a0 > 1e-9 and ((d > 0 and a1 < a0 - 1e-6) or (d < 0 and a1 > a0 + 1e-6)):
            o2 = face.makeOffset2D(-d, join, False, False, False)
            if (d > 0 and o2.Area > a0) or (d < 0 and o2.Area < a0):
                return o2
    except Exception:
        pass
    return o


def silhouette_sweep(shape, z_lo, z_hi, sign, grow2d=0.0, raise_by=0.0, n=24):
    """Volume 'shadowed' by shape when a jig half is pulled off along sign*Z.
    sign=+1: every section between z_lo and z_hi is extruded down to z_lo-1.
    sign=-1: every section is extruded up to z_hi+1.
    Inner voids (tube bores etc.) are filled so the jig never plugs into them.
    Sections are taken from the far end first and only the part of each section not already
    covered gets a prism, so there are no stacks of coincident faces to upset the booleans."""
    levels = z_levels(shape, z_lo, z_hi, n)
    levels = sorted(levels, reverse=(sign > 0))
    covered = None
    prisms = []
    for z in levels:
        for f in outer_faces(shape, z):
            if grow2d > 1e-6:
                try:
                    f = offset2d(f, grow2d, 0)
                except Exception:
                    pass
            try:
                g = f.copy()
                g.translate(App.Vector(0, 0, -_tbb(g).ZMin))
                new = g if covered is None else g.cut(covered)
                if new.isNull() or new.Area < 1e-3:
                    continue
                covered = union2d(covered, g)
                if sign > 0:
                    a, b = z_lo - 1.0, z + raise_by
                else:
                    a, b = z - raise_by, z_hi + 1.0
                if b - a < 1e-6:
                    continue
                for nf in new.Faces:
                    h = nf.copy()
                    h.translate(App.Vector(0, 0, a))
                    prisms.append(extrude(h, App.Vector(0, 0, b - a)))
            except Exception:
                continue
    if not prisms:
        return None
    return safe_fuse(prisms)


def section_faces(shape, z):
    try:
        wires = shape.slice(Z, z)
        # a slice exactly on a flat face / edge can come back with an open wire: no section then (as before),
        # but checked first - making a face from it raised, and real FreeCAD prints every such error in the
        # Report view ("Wire is not closed", dozens per job) even though it's caught
        if not wires or not all(w.isClosed() for w in wires):
            return []
        return Part.makeFace(wires, "Part::FaceMakerBullseye").Faces
    except Exception:
        return []


def fuse2d(faces):
    """Union of flat faces seen from above (the footprint): every face is dropped onto the height of
    the first one, duplicates are skipped, then they are merged one by one. (Faces at different
    heights never merge - fusing them as they are just stacks copies.)"""
    if not faces:
        return None
    # the plane to drop everything onto: the first face's (sections may be horizontal - a footprint
    # - or vertical - a bar's cross-section)
    try:
        u0, u1, v0, v1 = faces[0].ParameterRange
        n0 = unit(faces[0].normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)))
    except Exception:
        n0 = Z
    p0 = faces[0].Vertexes[0].Point if faces[0].Vertexes else faces[0].CenterOfMass
    flat, seen = [], []
    for f in faces:
        try:
            g = f.copy()
            q = g.Vertexes[0].Point if g.Vertexes else g.CenterOfMass
            g.translate(n0 * (p0 - q).dot(n0))
            c = g.CenterOfMass
            key = (round(g.Area, 3), round(c.x, 3), round(c.y, 3), round(c.z, 3))
        except Exception:
            continue
        if key in seen:
            continue
        seen.append(key)
        flat.append(g)
    if not flat:
        return None
    out = None
    for g in sorted(flat, key=lambda x: -x.Area):
        if out is not None:
            try:
                if g.cut(out).Area < 1e-6:          # already covered
                    continue
            except Exception:
                pass
        out = union2d(out, g)
    if out is not None and len(out.Faces) > 1:
        try:
            out = out.removeSplitter()
        except Exception:
            pass
    return out


def dist2d(q, e):
    """Distance in the XY plane from point q to edge e (sampled)."""
    try:
        pts = e.discretize(24)
    except Exception:
        pts = [v.Point for v in e.Vertexes]
    best = min(math.hypot(a.x - q.x, a.y - q.y) for a in pts)
    for a, b in zip(pts, pts[1:]):
        vx, vy = b.x - a.x, b.y - a.y
        L2 = vx * vx + vy * vy
        if L2 < 1e-12:
            continue
        t = max(0.0, min(1.0, ((q.x - a.x) * vx + (q.y - a.y) * vy) / L2))
        best = min(best, math.hypot(a.x + t * vx - q.x, a.y + t * vy - q.y))
    return best


def rect_circle(x0, x1, y0, y1, c, r):
    nx = min(max(c.x, x0), x1)
    ny = min(max(c.y, y0), y1)
    return (nx - c.x) ** 2 + (ny - c.y) ** 2 < r * r


SIDE_NAMES = (((1, 0, 0), "+X (Right)"), ((-1, 0, 0), "-X (Left)"), ((0, 1, 0), "+Y (Back)"),
              ((0, -1, 0), "-Y (Front)"), ((0, 0, 1), "+Z (Top)"), ((0, 0, -1), "-Z (Bottom)"))


def side_name(n):
    """'+Y (Back)' for a direction along an axis (the names the Direction setting uses), else None."""
    for (x, y, z), name in SIDE_NAMES:
        if n.x * x + n.y * y + n.z * z > 0.999:
            return name
    return None
