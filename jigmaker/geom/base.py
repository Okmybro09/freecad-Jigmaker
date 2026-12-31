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
        clean = tidy(shape)    # coplanar split faces (left by booleans) break offsets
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
                g = tidy(g)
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


EXACT = ("Line", "LineSegment", "Circle", "ArcOfCircle")      # section edges kept as they are; the rest flattened
FLAT_FINE = 0.3             # mm: a free-form section is sampled this finely first...
FLAT_TOL = 0.04             # ... then thinned to the points a straight chord can't skip by more than this
FLAT_GROW = FLAT_TOL + FLAT_FINE * FLAT_FINE / (8 * 0.5) + 0.005   # how much more it's grown: past every chord


def _thin(pts, tol):
    """Douglas-Peucker on an open polyline: the fewest points that stay within tol of it."""
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        a, b = pts[i], pts[j]
        ab = b - a
        L2 = ab.dot(ab)
        best, k = -1.0, -1
        for m in range(i + 1, j):
            q = pts[m] - a
            if L2 < 1e-18:
                d = q.Length
            else:
                t = max(0.0, min(1.0, q.dot(ab) / L2))
                d = (q - ab * t).Length
            if d > best:
                best, k = d, m
        if k > 0 and best > tol:
            keep[k] = True
            stack += [(i, k), (k, j)]
    return [p for p, f in zip(pts, keep) if f]


def _thin_loop(pts, tol):
    """A closed loop thinned: split at the point farthest from the first, each half thinned."""
    if len(pts) < 8:
        return pts
    far = max(range(len(pts)), key=lambda m: (pts[m] - pts[0]).Length)
    one = _thin(pts[:far + 1], tol)
    two = _thin(pts[far:] + [pts[0]], tol)
    return one[:-1] + two[:-1]


def _is_arc(e):
    """A circle or arc by its shape (whatever its curve says it is): 5 points on it all one distance from the centre
    the first three give, and flat."""
    try:
        if e.Length < 1e-6:
            return True
        q = e.discretize(5)
        a, b, c = q[0], q[2], q[4]
        ab, ac = b - a, c - a
        n = ab.cross(ac)
        if n.Length < 1e-9:
            return False                    # three in a line: a straight edge, not an arc (lines are in EXACT)
        # circumcentre of a, b, c
        cen = a + (n.cross(ab) * ac.dot(ac) + ac.cross(n) * ab.dot(ab)) * (1.0 / (2.0 * n.dot(n)))
        r = (a - cen).Length
        nn = unit(n)
        return all(abs((p - cen).Length - r) < 1e-6 * max(1.0, r) and abs((p - a).dot(nn)) < 1e-6 for p in q)
    except Exception:
        return False


ROUND_TOL = 0.01            # mm: a spline section this close to a circle is taken as the circle


def _as_circle(w):
    """(centre, radius, spread) if the closed wire is a circle to within ROUND_TOL (whatever its curves say: a
    revolved spline's slice comes back a spline), else None."""
    try:
        pts = w.discretize(72)
        if len(pts) > 2 and (pts[0] - pts[-1]).Length < 1e-6:
            pts = pts[:-1]
        cen = App.Vector(0, 0, 0)
        for q in pts:
            cen = cen + q
        cen = cen * (1.0 / len(pts))
        rs = [(q - cen).Length for q in pts]
        if max(rs) - min(rs) > ROUND_TOL or max(abs(q.z - cen.z) for q in pts) > 1e-4 or min(rs) < 0.05:
            return None
        return cen, rs
    except Exception:
        return None


def _round_face(face):
    """A section face whose every outline is (nearly) a circle, as true circles - the outside its largest radius,
    holes their smallest (never smaller than it was): prisms with a few round faces fuse in no time; as 50-sided
    polygons a revolved part's (a mushroom's) 58 slices had 5,000 faces and the fuse ran past 3 minutes."""
    try:
        outer = face.OuterWire
        ws = [outer] + [x for x in face.Wires if not x.isSame(outer)]
        circles, spread = [], 0.0
        for k, w in enumerate(ws):
            c = _as_circle(w)
            if c is None:
                return None
            cen, rs = c
            spread = max(spread, max(rs) - min(rs))
            r = max(rs) if k == 0 else min(rs)
            circles.append(Part.Wire(Part.makeCircle(r, cen, App.Vector(0, 0, 1))))
        f = Part.Face(circles[0]) if len(circles) == 1 else Part.makeFace(circles, "Part::FaceMakerBullseye").Faces[0]
        if not f.isValid() or f.Area < 0.5 * face.Area:
            return None
        return f, spread + 0.005
    except Exception:
        return None


def flatten(face, tol=None):
    """A section face with free-form edges (splines, and the ellipses / hyperbolas a slanted slice through a cylinder
    or cone gives) as a fine polygon a little bigger than it: prisms with spline
    sides fused by the dozen (a lofted or swept part's clamshell) took minutes and often failed; flat-sided ones
    are quick and solid. Returns (face, extra growth) - (face, 0) if it's only lines and arcs."""
    try:
        if all(e.Curve.__class__.__name__ in EXACT or _is_arc(e) for e in face.Edges):
            return face, 0.0
        circ = _round_face(face)
        if circ is not None:
            return circ
        wires = []
        for w in [face.OuterWire] + [x for x in face.Wires if not x.isSame(face.OuterWire)]:
            step = max(FLAT_FINE, w.Length / 3000.0)
            pts = w.discretize(Distance=step)
            # drop repeats (a wire's discretize repeats each edge's end as the next one's start), and the closing one
            pts = [p for k, p in enumerate(pts) if k == 0 or (p - pts[k - 1]).Length > 1e-6]
            if len(pts) > 1 and (pts[0] - pts[-1]).Length < 1e-6:
                pts = pts[:-1]
            pts = _thin_loop(pts, FLAT_TOL if tol is None else tol)
            if len(pts) < 3:
                return face, 0.0
            wires.append(Part.makePolygon(pts + [pts[0]]))
        f = Part.Face(wires[0]) if len(wires) == 1 else Part.makeFace(wires, "Part::FaceMakerBullseye").Faces[0]
        if f.Area < 0.5 * face.Area:
            return face, 0.0
        return f, FLAT_GROW + ((tol - FLAT_TOL) if tol is not None and tol > FLAT_TOL else 0.0)
    except Exception:
        return face, 0.0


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


def fresh2d(sh, tol=1e-4):
    """Flat faces rebuilt from their corners: the area a slice-by-slice union has covered so far, without the history
    every boolean adds to it. In FreeCAD 1.x each fuse also names every edge of the result (its topological naming);
    on a lofted part's dozens of slices the covered area's unions took the real FreeCAD past 3 GB. Straight-edged
    faces only (the slices are flattened first) - anything else comes back as it was. Only points in a straight line
    go (tol tiny): thinned any more, the covered area grew past what was really covered, and the next slice's prism
    left a strip out - plastic in a lofted blob (0.2 mm3)."""
    if sh is None:
        return None
    try:
        faces = []
        for f in sh.Faces:
            # by name only: testing a curved edge for straightness (discretizing it) took a lying cone's offset
            # section edge past 3 GB in the real FreeCAD
            if not all(_curve_name(e) in ("Line", "LineSegment") for e in f.Edges):
                return bare(sh)
            wires = []
            for w in [f.OuterWire] + [x for x in f.Wires if not x.isSame(f.OuterWire)]:
                if not hasattr(w, "OrderedVertexes"):
                    return bare(sh)                     # corners in no particular order: no polygon to be had
                pts = [v.Point for v in w.OrderedVertexes]
                pts = [q for k, q in enumerate(pts) if k == 0 or (q - pts[k - 1]).Length > 1e-7]
                if len(pts) > 1 and (pts[0] - pts[-1]).Length < 1e-7:
                    pts = pts[:-1]
                pts = _thin_loop(pts, tol)
                if len(pts) < 3:
                    continue
                wires.append(Part.makePolygon(pts + [pts[0]]))
            if not wires:
                continue
            nf = Part.Face(wires[0]) if len(wires) == 1 else Part.makeFace(wires, "Part::FaceMakerBullseye").Faces[0]
            faces.append(nf)
        if not faces:
            return bare(sh)
        out = faces[0] if len(faces) == 1 else Part.makeCompound(faces)
        if abs(out.Area - sh.Area) > 1e-4 * max(sh.Area, 1e-6):
            return bare(sh)                             # rebuilt wrong: the boolean's own, history dropped
        return out
    except Exception:
        return bare(sh)


def bare(sh):
    """The same shape without its history: in the real FreeCAD every boolean's result carries the names of all it
    came from, and a covered area handed back with them grew each union until one fuse of two small polygons took a
    lying cone's build past 3.5 GB. Written out and read back (BREP, in memory) it is exact and carries none."""
    try:
        if hasattr(sh, "exportBrepToString"):
            n = Part.Shape()
            n.importBrepFromString(sh.exportBrepToString())
            if not n.isNull():
                return n
    except Exception:
        pass
    return sh


def _curve_name(e):
    try:
        return e.Curve.__class__.__name__
    except Exception:
        return ""


def union2d(a, b):
    """Union of flat faces (2D): fuse + tidy, or None."""
    if a is None:
        return b
    try:
        r = merge2d(a.fuse(b))
        return r if r.Faces else a
    except Exception:
        return a


def tidy(sh):
    """removeSplitter, safely: in the real FreeCAD (26.3, OCC 8) it can change the shape it is called on - a lying
    cone's valid contoured jig half came back broken ("unorientable"), and so was the half it was called on. So it
    runs on a copy, and a broken result gives back the shape as it was."""
    try:
        if sh is None or not hasattr(sh, "removeSplitter"):
            return sh
        r = sh.copy().removeSplitter()
        if r.isNull():
            return sh
        try:
            if not r.isValid() and sh.isValid():
                return sh
        except Exception:
            pass
        return r
    except Exception:
        return sh


def merge2d(r):
    """Touching flat faces made one: removeSplitter does nothing to a loose compound of faces (the real FreeCAD),
    so a slice-by-slice union piled up hundreds of side-by-side pieces - each union slower than the last (a bent
    rod's lower half: 995 pieces by its 130th slice, 2 s a slice). Made a shell first, they merge."""
    try:
        fs = r.Faces
        if len(fs) < 2:
            return r
        m = Part.Shell(fs).removeSplitter()
        if m.Faces and len(m.Faces) < len(fs) and abs(m.Area - r.Area) <= 1e-3 * max(r.Area, 1e-6):
            return m.Faces[0] if len(m.Faces) == 1 else Part.makeCompound(m.Faces)
    except Exception:
        pass
    try:
        return tidy(r)
    except Exception:
        return r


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


def _solid_enough(t):
    try:
        return t.Volume > 1e-4
    except Exception:
        return False


def cut_each(shape, tool):
    """shape minus a cutting tool that may be several overlapping solids (tools_of), one solid at a time. Cut in
    one go, OCC 8.0.2 (FreeCAD 26.3) can leave the overlap of two tool solids behind as a loose solid of its own -
    a round bar's clamshell got a bar-shaped lump inside its top half and a guide-hole column 1.8 m long."""
    ts = tools_of(tool)
    if len(ts) < 2:
        return shape.cut(ts)
    ts = [t for t in ts if _solid_enough(t)]
    # all at once first: pieces that only touch (a stepped cavity's rings) cut fine together, and one at a time
    # they leave faces on faces that make the next cut fail. OCC's slips: with OVERLAPPING tools a loose extra
    # solid; with 89 touching pieces passed as a list, a valid result that cut nothing at all (a finger-grip
    # handle's clamshell came out solid). So each try must be valid, add no solid and take something out - the
    # pieces as one compound first (that cut the handle right), then as a list.
    try:
        n0, v0 = len(shape.Solids), shape.Volume
        bbs = shape.BoundBox
        inside = sum(t.Volume for t in ts if t.BoundBox.intersect(bbs))
    except Exception:
        n0, v0, inside = 1, None, 0.0

    def ok(r):
        try:
            if r.isNull() or not r.isValid() or not r.Solids or len(r.Solids) > max(1, n0):
                return False
            return v0 is None or inside <= 1e-6 or (v0 - r.Volume) >= 0.02 * min(inside, v0)
        except Exception:
            return False
    # (then the compound with a little fuzz: touching faces are what trips OCC - one at a time, a finger-grip
    # handle's 40-odd pieces took the real FreeCAD minutes per half)
    for tools, tol in ((Part.makeCompound(ts), None), (ts, None), (Part.makeCompound(ts), 1e-4)):
        try:
            r = shape.cut(tools) if tol is None else shape.cut(tools, tol)
            if ok(r):
                return r
        except Exception:
            pass
    out = shape
    for t in ts:
        # pieces that touch each other (a stepped cavity's rings) leave faces lying on the next one's: a plain cut
        # can fail there - a little fuzz lets OCC treat them as the same face
        done = False
        for tol in (None, 1e-4, 1e-3):
            try:
                r = out.cut(t) if tol is None else out.cut(t, tol)
                if not r.isNull() and r.Solids and r.isValid():
                    out, done = r, True
                    break
            except Exception:
                continue
        if not done:
            raise RuntimeError("couldn't cut the cavity piece by piece")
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


STEP_GAP = 0.3             # mm: the most a clamshell's stepped cavity may stand off a sloping surface
MAX_LEVELS = 90


def refine_levels(levels, sections):
    """More levels where the cavity's steps would stand off the part by more than STEP_GAP: each step reaches the
    next level (so it never cuts into the part), and over a gently sloping surface (a ball's top) a step stands
    off it by up to a whole level - loose. The gap of a step ~ dz * w / hypot(w, dz), w the ring's width (how much
    the section grows from one level to the next, as an equivalent radius). Straight walls (w ~ 0) need none."""
    info = {}

    def outline(z):
        if z not in info:
            fs = sections(z)
            a = sum(f.Area for f in fs)
            try:
                c = App.Vector()
                for f in fs:
                    c = c + f.CenterOfMass * f.Area
                c = c * (1.0 / a) if a > 1e-9 else None
            except Exception:
                c = None
            info[z] = (math.sqrt(max(a, 0.0) / math.pi), c)
        return info[z]

    def width(a, b):
        """How far the outline moves from level a to b: its change in size (as an equivalent radius), or how far
        its middle drifts sideways (a curved or leaning part), whichever is more."""
        (ra, ca), (rb, cb) = outline(a), outline(b)
        drift = (App.Vector(cb.x - ca.x, cb.y - ca.y, 0)).Length if (ca is not None and cb is not None) else 0.0
        return max(abs(rb - ra), drift)

    zs = sorted(levels)
    if len(zs) < 2:
        return zs
    work = True
    while work and len(zs) < MAX_LEVELS:
        work = False
        out = [zs[0]]
        for a, b in zip(zs, zs[1:]):
            dz, w = b - a, width(a, b)
            if dz > 0.1 and dz * w / max(math.hypot(w, dz), 1e-9) > STEP_GAP and len(zs) + len(out) < 2 * MAX_LEVELS:
                m = round(0.5 * (a + b), 6)
                out.append(m)
                work = True
            out.append(b)
        zs = out
    return zs


COARSE_TOL = 0.25           # a jig's outside (coarse=True): chords this far off, 8 levels - it only sets the walls


def silhouette_sweep(shape, z_lo, z_hi, sign, grow2d=0.0, raise_by=0.0, n=24, smear=(), coarse=False,
                     reach_next=True):
    """Volume 'shadowed' by shape when a jig half is pulled off along sign*Z.
    sign=+1: every section between z_lo and z_hi is extruded down to z_lo-1.
    sign=-1: every section is extruded up to z_hi+1.
    Inner voids (tube bores etc.) are filled so the jig never plugs into them.
    Sections are taken from the far end first and only the part of each section not already
    covered gets a prism, so there are no stacks of coincident faces to upset the booleans."""
    secs = {}

    def sections(z):
        if z not in secs:
            secs[z] = outer_faces(shape, z)
        return secs[z]

    levels = z_levels(shape, z_lo, z_hi, 8) if coarse else refine_levels(z_levels(shape, z_lo, z_hi, n), sections)
    levels = sorted(levels, reverse=(sign > 0))
    # (each level's whole section extruded and all fused at once was tried for free-form parts: the real FreeCAD
    # took over 150 s fusing a bent rod's 40-odd overlapping prisms, the rings 16 s - rings it is)
    nested = False
    seen = set()
    covered = None
    prisms = []
    for i, z in enumerate(levels):
        # each prism reaches the NEXT level out (or the part's end): between two levels a curved surface keeps
        # rising (a ball's top, any dome) - stopped at its own level plus the clearance, the steps left the
        # surface poking through them, a skin of plastic inside the part. Flat faces have a level just each side
        # of them (z_levels), so a flat top stays tight.
        if sign > 0:
            reach = levels[i - 1] if i > 0 else min(z_hi, _tbb(shape).ZMax)
        else:
            reach = levels[i - 1] if i > 0 else max(z_lo, _tbb(shape).ZMin)
        for f in sections(z):
            f, more = flatten(f, COARSE_TOL if coarse else FLAT_TOL)
            if grow2d + more > 1e-6 and more > 0:
                try:
                    f = offset2d(f, grow2d + more, 2)       # mitred: a polygon stays a polygon
                except Exception:
                    pass
            elif grow2d > 1e-6:
                try:
                    f = offset2d(f, grow2d, 0)
                except Exception:
                    pass
            for v in smear or ():          # run on sideways (a datum push's room) - the slice and a shifted copy
                try:
                    f2 = f.copy()
                    f2.translate(App.Vector(v.x, v.y, 0))
                    u_ = union2d(f, f2)
                    if u_ is not None and u_.Faces:
                        f = u_.Faces[0] if len(u_.Faces) == 1 else u_
                except Exception:
                    pass
            try:
                g = f.copy()
                g.translate(App.Vector(0, 0, -_tbb(g).ZMin))
                if nested:
                    sig = (round(g.Area, 3), tuple(round(c, 3) for c in (g.CenterOfMass.x, g.CenterOfMass.y)))
                    if sig in seen:
                        continue               # the same section again (a straight stretch): its prism adds nothing
                    seen.add(sig)
                    new = g
                else:
                    new = g if covered is None else g.cut(covered)
                if new.isNull() or new.Area < 1e-3:
                    continue
                if not nested:
                    covered = fresh2d(union2d(covered, g))
                if not reach_next:      # (the outside of a jig grown from an exact offset: its own level, as before)
                    reach = z
                if sign > 0:
                    a, b = z_lo - 1.0, max(z, reach) + raise_by
                else:
                    a, b = min(z, reach) - raise_by, z_hi + 1.0
                if b - a < 1e-6:
                    continue
                for nf in new.Faces:
                    if nf.Area < 1e-3:
                        continue            # a sliver left by the 2D cut: a solid of nothing breaks the booleans
                    h = nf.copy()
                    h.translate(App.Vector(0, 0, a))
                    pr = extrude(h, App.Vector(0, 0, b - a))
                    try:
                        if pr.isValid() and pr.Volume > 1e-3:
                            prisms.append(pr)
                    except Exception:
                        pass
            except Exception:
                continue
    if not prisms:
        return None
    return fuse_nested(prisms) if nested else fuse_disjoint(prisms)


def fuse_nested(prisms):
    """Fuse prisms that overlap (each level's whole section): checked - valid, no smaller than the biggest, no
    bigger than them all - else the compound (cut_each takes them one at a time; overlapping tools are fine so)."""
    r = safe_fuse(prisms)
    try:
        vols = [x.Volume for x in prisms]
        if r is not None and not r.isNull() and r.isValid() and r.Solids and \
                max(vols) - 1e-3 <= r.Volume <= sum(vols) + 1e-3:
            return r
    except Exception:
        pass
    return Part.makeCompound(prisms)


def fuse_disjoint(prisms):
    """Fuse pieces that only touch (a stepped cavity's rings): the union's volume must be theirs added up, and it
    must be valid - OCC can 'succeed' with something else (a finger-grip handle's top cavity came back as five
    zero-volume slivers, its bottom one invalid, and the jig halves with it). Otherwise the pieces as a compound:
    cut_each takes them out one at a time."""
    total = sum(x.Volume for x in prisms)

    def good(r, want):
        try:
            return (r is not None and not r.isNull() and r.isValid() and bool(r.Solids) and
                    r.Volume >= want - max(1.0, 0.005 * want))
        except Exception:
            return False
    # many pieces: fused in pairs, then pairs of pairs - one fuse of a lying mushroom's 58 polygon rings ran past 3
    # minutes in the real FreeCAD, the pairs took 56 s
    r = tree_fuse(prisms) if len(prisms) > 12 else safe_fuse(prisms)
    if good(r, total):
        return r
    if len(prisms) > 12:
        r2 = safe_fuse(prisms) if r is None or abs(r.Volume - total) > max(1.0, 0.005 * total) else r
        r = r2
    # the right volume but flagged invalid (a finger-grip handle's 92 rings in the real FreeCAD): tidied, it's valid
    try:
        if r is not None and not r.isNull() and r.Solids and abs(r.Volume - total) <= max(1.0, 0.005 * total):
            t_ = tidy(r)
            if good(t_, total):
                return t_
    except Exception:
        pass
    if len(prisms) > 12:
        # (the grown re-fuse below took a finger-grip handle's 40-odd pieces over 2 minutes in the real FreeCAD; the
        # pieces as they are do the same job as a cutting tool)
        return Part.makeCompound(prisms)
    # touching faces are what OCC gets wrong: each piece grown 0.01 mm so they overlap instead (overlaps it handles)
    grown = []
    for x in prisms:
        try:
            g = x.makeOffsetShape(0.01, 1e-4, False, False, 0, 2)
            g = g.Solids[0] if g.Solids else x
            grown.append(g if g.isValid() and g.Volume >= x.Volume else x)
        except Exception:
            grown.append(x)
    r = safe_fuse(grown)
    if good(r, total):
        return r
    return Part.makeCompound(grown)


def tree_fuse(shapes):
    """Neighbours fused in pairs, then the pairs in pairs... (slices come in order, so each fuse is of two
    touching pieces); None if a step fails."""
    lvl = [x for x in shapes if x is not None and not x.isNull()]
    if not lvl:
        return None
    try:
        while len(lvl) > 1:
            nxt = []
            for i in range(0, len(lvl), 2):
                nxt.append(lvl[i] if i + 1 >= len(lvl) else lvl[i].fuse(lvl[i + 1]))
            lvl = nxt
        return lvl[0]
    except Exception:
        return None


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
            out = tidy(out)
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
