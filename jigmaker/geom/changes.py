"""Modify mode: the changes you picked on your finished part, and the part as it is now worked out from them.

You model the part as it will be (a new hole, a notch...) and pick what you changed. Picking one face takes the
whole feature: a hole's wall takes the whole hole (its countersink / counterbore too), a countersink's cone only
the cone (the plain hole is already there), and any other face grows across the inside corners round it - a
notch's two walls, a slot's four, a pocket's walls and floor, a V-notch's two slopes; a chamfer or a rounded
corner is a face of its own. The part as it is now is the finished part with those faces taken away and the gap
healed from the faces round them (OCC's defeaturing - FreeCAD's Part > Defeaturing).

Picks are kept as face fingerprints (kind, area, centre, normal), not just as FaceN names: change the model and
FreeCAD renumbers the faces - the fingerprint finds each face again.
"""
import FreeCAD as App
import Part

from . import base as G
from . import holes as H
from .base import tidy

SIG_TOL = 0.05          # mm (centre), mm2 / 2 % (area) - a face found again after the model was edited


# ------------------------------------------------------------------------------------------- fingerprints
def _kind(f):
    try:
        return f.Surface.__class__.__name__
    except Exception:
        return "?"


def _normal(f):
    u0, u1, v0, v1 = f.ParameterRange
    try:
        return G.unit(f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)))
    except Exception:
        return App.Vector(0, 0, 0)


def face_sig(shape, name):
    """'Face7|Plane|area|cx|cy|cz|nx|ny|nz'."""
    f = shape.Faces[int(name[4:]) - 1]
    c, n = f.CenterOfMass, _normal(f)
    return "%s|%s|%.4f|%.4f|%.4f|%.4f|%.4f|%.4f|%.4f" % (name, _kind(f), f.Area, c.x, c.y, c.z, n.x, n.y, n.z)


def _parse(sig):
    p = sig.split("|")
    if len(p) != 9:
        return p[0], None
    return p[0], (p[1], float(p[2]), App.Vector(*map(float, p[3:6])), App.Vector(*map(float, p[6:9])))


def _matches(f, want, any_size=False):
    kind, area, c, n = want
    if _kind(f) != kind:
        return False
    if not any_size and abs(f.Area - area) > max(SIG_TOL, 0.02 * area):
        return False
    if (f.CenterOfMass - c).Length > SIG_TOL:
        return False
    return kind != "Plane" or _normal(f).dot(n) > 0.999


def resolve(shape, sigs):
    """(face names now, how many picks weren't found) - each pick by its name if that face still fits its
    fingerprint, else the face that does."""
    names, missing = [], 0
    faces = shape.Faces
    for s in sigs or []:
        nm, want = _parse(s)
        if want is None:                             # a bare FaceN (made by a script)
            if nm.startswith("Face") and nm[4:].isdigit() and int(nm[4:]) <= len(faces):
                names.append(nm)
            else:
                missing += 1
            continue
        try:
            i = int(nm[4:]) - 1
            if 0 <= i < len(faces) and _matches(faces[i], want):
                names.append(nm)
                continue
        except Exception:
            pass
        hit = next(("Face%d" % (j + 1) for j, f in enumerate(faces) if _matches(f, want)), None)
        if hit is None and want[0] != "Plane":
            # the same place, another size: a hole made bigger in the model after it was picked (its wall's centre
            # stays on the axis)
            hit = next(("Face%d" % (j + 1) for j, f in enumerate(faces) if _matches(f, want, any_size=True)), None)
        if hit:
            names.append(hit)
        else:
            missing += 1
    return list(dict.fromkeys(names)), missing


def sigs_for(shape, names):
    return [face_sig(shape, n) for n in dict.fromkeys(names)]


# ------------------------------------------------------------------------------------------- one pick -> a feature
def _hole_of(shape, name):
    for h in H.find_holes(shape):
        if name in h.faces:
            return h
    return None


def expand_pick(shape, name):
    """The faces of the feature that face `name` belongs to (see the module notes)."""
    faces = shape.Faces
    f = faces[int(name[4:]) - 1]
    h = _hole_of(shape, name)
    if h is None and _kind(f) == "Cone":
        h = _hole_round(shape, name)
        if h is not None:
            return [name]                              # a countersink on a hole that's already there
    if h is not None:
        if _kind(f) == "Cylinder" and abs(f.Surface.Radius - h.radius) > 0.01:
            return _cbore_faces(shape, h, f, name)     # a counterbore on a hole that's already there
        return hole_faces_all(shape, h)
    hole_faces = {fn for x in H.find_holes(shape) for fn in hole_faces_all(shape, x)}
    out, todo = [name], [name]
    while todo:
        cur = todo.pop()
        fc = faces[int(cur[4:]) - 1]
        for e in fc.Edges:
            for j, g in enumerate(faces):
                gn = "Face%d" % (j + 1)
                if gn in out or gn in hole_faces:
                    continue
                if not any(e.isSame(e2) for e2 in g.Edges):
                    continue
                if concave(fc, g, e):
                    out.append(gn)
                    todo.append(gn)
        if len(out) > 40:
            break                                       # grew into the whole part: keep what was picked
    return out if len(out) <= 40 else [name]


def _touch(a, b):
    return any(e.isSame(e2) for e in a.Edges for e2 in b.Edges)


def _hole_round(shape, name):
    """The hole a cone face (a countersink, a drill point) belongs to: one whose wall it touches."""
    f = shape.Faces[int(name[4:]) - 1]
    for h in H.find_holes(shape):
        if any(_touch(f, shape.Faces[int(fn[4:]) - 1]) for fn in h.faces):
            return h
    return None


def hole_faces_all(shape, h):
    """All of a hole's faces: its walls, and the cones (countersink, drill point) and counterbore floors touching
    them - the hole finder keeps the cones and floors apart."""
    own = list(h.faces)
    walls = [shape.Faces[int(fn[4:]) - 1] for fn in own]
    for j, g in enumerate(shape.Faces):
        gn = "Face%d" % (j + 1)
        if gn in own:
            continue
        k = _kind(g)
        n_touch = sum(1 for w in walls if _touch(g, w))
        floor = k == "Plane" and n_touch and all(any(e.isSame(e2) for w in walls for e2 in w.Edges)
                                                 for e in g.Edges)
        if (k == "Cone" and n_touch) or (k == "Plane" and n_touch >= 2) or floor:
            # a cone on the hole (countersink, drill point), the ring between a counterbore and the hole, or a flat
            # bottom (a disc whose every edge is on the hole)
            own.append(gn)
    return own


def _cbore_faces(shape, h, cyl, name):
    """A counterbore's wall and its floor (the flat ring between it and the hole)."""
    out = [name]
    walls = [shape.Faces[int(fn[4:]) - 1] for fn in h.faces if fn != name]
    for j, g in enumerate(shape.Faces):
        gn = "Face%d" % (j + 1)
        if gn not in out and _kind(g) == "Plane" and _touch(g, cyl) and any(_touch(g, w) for w in walls):
            out.append(gn)
    return out


def concave(f, g, e, eps=0.05):
    """Is the edge e between faces f and g an inside corner (the two faces fold toward each other's open side -
    a notch's walls, a step's wall and floor)?"""
    try:
        p = e.valueAt(0.5 * (e.FirstParameter + e.LastParameter))
        t = G.unit(e.tangentAt(0.5 * (e.FirstParameter + e.LastParameter)))
    except Exception:
        return False
    nf, ng = _normal_near(f, p), _normal_near(g, p)
    if nf is None or ng is None or abs(nf.dot(ng)) > 0.999:
        return False                                   # tangent faces (a fillet into a wall): not a corner
    d = G.unit(nf.cross(t))
    if not f.isInside(p + d * eps, 1e-3, True):
        d = d * -1.0
        if not f.isInside(p + d * eps, 1e-3, True):
            return False
    return d.dot(ng) > 1e-6


def _normal_near(f, p, n=12):
    """f's normal at the point of f nearest p (a coarse grid of its parameters, enough for a corner test)."""
    try:
        if _kind(f) == "Plane":
            return _normal(f)
        u0, u1, v0, v1 = f.ParameterRange
        best, bn = None, None
        for i in range(n + 1):
            for j in range(n + 1):
                uu, vv = u0 + (u1 - u0) * i / n, v0 + (v1 - v0) * j / n
                d = (f.valueAt(uu, vv) - p).Length
                if best is None or d < best:
                    best, bn = d, G.unit(f.normalAt(uu, vv))
        return bn
    except Exception:
        return None


# ------------------------------------------------------------------------------------------- the part as it is now
class BeforeError(Exception):
    pass


def _holds(out, shape):
    """out is a part as it was: valid, holds all of the finished part, and puts some metal back."""
    try:
        return (not out.isNull() and out.isValid() and out.Volume >= shape.Volume + 1e-3 and
                shape.cut(out).Volume <= max(0.5, 1e-4 * shape.Volume))
    except Exception:
        return False


def _in_box(out, shape):
    """Holes filled in can't make the part bigger than it is: whatever of the healed part lies outside the
    finished part's own box is trimmed off (OCC healing two angled holes in a knob left it 0.4 mm taller on top
    and 1 mm below - Add suggested then planned filing the top and bottom to size)."""
    try:
        from .bbox import tight
        bb, ob = tight(shape), tight(out)
        if ob.XMin >= bb.XMin - 1e-4 and ob.YMin >= bb.YMin - 1e-4 and ob.ZMin >= bb.ZMin - 1e-4 and \
                ob.XMax <= bb.XMax + 1e-4 and ob.YMax <= bb.YMax + 1e-4 and ob.ZMax <= bb.ZMax + 1e-4:
            return out
        box = Part.makeBox(bb.XLength, bb.YLength, bb.ZLength, App.Vector(bb.XMin, bb.YMin, bb.ZMin))
        r = out.common(box)
        sol = r.Solids
        if sol and r.isValid():
            return sol[0] if len(sol) == 1 else r
    except Exception:
        pass
    return out


def _plug_holes(shape, holes):
    """The holes filled over the whole length of their walls: on a curved face (a cone's side, a ball, a lofted
    part) the plug stands a little proud of the surface round the hole's mouth rather than short of it - the jig
    built round it just gets a little more room there, never plastic where the metal is."""
    plugs = []
    for h in holes:
        try:
            lo, hi = h.t0, h.t1
            for fn in h.faces:
                f = shape.Faces[int(fn[4:]) - 1]
                for e in f.Edges:
                    for q in e.discretize(16):
                        t = (q - h.center).dot(h.axis)
                        lo, hi = min(lo, t), max(hi, t)
            r = max([h.radius] + [0.5 * c for c in h.counterbores])
            plugs.append(Part.makeCylinder(r, hi - lo, h.point(lo), h.axis))
        except Exception:
            continue
    if not plugs:
        return None
    # ... but never past the part's own box: an angled hole's plug is square to the hole, so at a flat face it
    # stuck out by r x tan(angle) - the part "before" came out taller, and Add suggested planned filing its top
    # and bottom to size (two angled holes in a knob, real FreeCAD)
    try:
        from .bbox import tight
        bb = tight(shape)
        box = Part.makeBox(bb.XLength, bb.YLength, bb.ZLength, App.Vector(bb.XMin, bb.YMin, bb.ZMin))
        cut_ = [q.common(box) for q in plugs]
        plugs = [q for q in cut_ if q.Solids and q.Volume > 1e-6] or plugs
    except Exception:
        pass
    try:
        out = shape.fuse(plugs)
        try:
            out = tidy(out)
        except Exception:
            pass
        sol = out.Solids
        return sol[0] if len(sol) == 1 else out
    except Exception:
        return None


def before(shape, names):
    """The finished part with the picked features taken away (the part as it is now). Raises BeforeError if OCC
    can't heal it. Holes alone that defeaturing can't heal (one on a cone's side, a ball, a lofted part: OCC hands
    the part back as it was) are plugged instead."""
    if not names:
        return shape.copy()
    faces = [shape.Faces[int(n[4:]) - 1] for n in names]
    why = None
    hs = [h for h in H.find_holes(shape) if set(h.faces) <= set(names)]
    rest = set(names) - {fn for h in hs for fn in hole_faces_all(shape, h)}
    holes_only = bool(hs) and not rest
    try:
        out = shape.defeaturing(faces)
        sol = out.Solids
        if sol:
            out = sol[0] if len(sol) == 1 else out
        if holes_only:
            out = _in_box(out, shape)
        if _holds(out, shape):
            return out
        if not out.isNull() and out.isValid() and out.Volume - shape.Volume < 1e-3:
            why = ("taking those faces away puts no metal back - an outside face, like an end sawn shorter, has "
                   "nothing round it to rebuild it from")
        else:
            why = "the healed part doesn't hold the finished one"
    except Exception as ex:
        why = str(ex) or "defeaturing failed"
    # holes alone: plug them (what fill_holes does for a blank), over their whole walls if that doesn't hold
    if holes_only:
        try:
            out = _in_box(H.fill_holes(shape, hs), shape)
            if _holds(out, shape):
                return out
        except Exception:
            pass
        out = _plug_holes(shape, hs)
        if out is not None and _holds(out, shape):
            return out
    # slots / windows through a tube's wall (round or square): put back the opening's own metal - the tube's blank
    # inside the opening (defeaturing a square tube's slot gave nothing back: "an outside face... no metal back")
    try:
        from . import tubeslot as TS
        picked = set(names)
        back = [o["solid"] for o in TS.openings(shape) if set(TS.faces_of(shape, o)) & picked]
        if back:
            out = shape.fuse(back)
            try:
                out = tidy(out)
            except Exception:
                pass
            sol = out.Solids
            out = sol[0] if len(sol) == 1 else out
            if _holds(out, shape):
                return out
    except Exception:
        pass
    raise BeforeError(why)


def features(shape, names, units="mm"):
    """The picks as features: [(words, [face names])] - one row per hole, countersink, notch..."""
    out = []
    allf = {h.key: hole_faces_all(shape, h) for h in H.find_holes(shape)}
    used = set()
    for h in H.find_holes(shape):
        mine = [n for n in names if n in allf[h.key]]
        if not mine:
            continue
        used.update(mine)
        whole = set(h.faces) <= set(names)
        d = ('%.3f"' % (h.diameter / 25.4)) if units == "inch" else "%.2f mm" % h.diameter
        out.append((("Hole Ø%s" % d) if whole else ("Countersink / counterbore on the Ø%s hole" % d), mine))
    for g in _groups(shape, [n for n in names if n not in used]):
        fs = [shape.Faces[int(n[4:]) - 1] for n in g]
        sloped = all(_kind(f) == "Plane" and not _axis(_normal(f)) for f in fs)
        if len(g) == 1:
            what = "Sloped face (a chamfer)" if sloped else ("Rounded corner" if not _kind(fs[0]) == "Plane"
                                                            else "A face")
        elif sloped:
            what = "V-notch"
        else:
            what = "Notch / step / pocket"
        out.append(("%s (%s)" % (what, ", ".join(g)), g))
    return out


def describe(shape, names):
    """'3 holes (Ø5.50), a notch / step (2 faces), a sloped face' - what was picked, in words."""
    allf = {h.key: hole_faces_all(shape, h) for h in H.find_holes(shape)}
    hs = [h for h in H.find_holes(shape) if set(allf[h.key]) & set(names)]
    whole = [h for h in hs if set(h.faces) <= set(names)]
    part = [h for h in hs if h not in whole]
    rest = [n for n in names if not any(n in allf[h.key] for h in hs)]
    bits = []
    if whole:
        bits.append("%d hole(s) (%s)" % (len(whole), ", ".join(sorted({"Ø%.2f" % h.diameter for h in whole}))))
    if part:
        bits.append("a countersink / counterbore on %d hole(s) it has" % len(part))
    if rest:
        groups = _groups(shape, rest)
        for g in groups:
            fs = [shape.Faces[int(n[4:]) - 1] for n in g]
            sloped = all(_kind(f) == "Plane" and _axis(_normal(f)) is False for f in fs)
            if len(g) == 1:
                bits.append("a sloped face (chamfer)" if sloped else "a face (%s)" % g[0])
            elif sloped:
                bits.append("a V-notch (%d sloped faces)" % len(g))
            else:
                bits.append("a notch / step / pocket (%d faces)" % len(g))
    return ", ".join(bits) if bits else "nothing"


def _axis(n):
    return max(abs(n.x), abs(n.y), abs(n.z)) > 1 - 1e-6


def _groups(shape, names):
    """The picked non-hole faces in connected bunches (one per feature)."""
    left, out = list(names), []
    while left:
        g, todo = [left.pop(0)], None
        todo = [g[0]]
        while todo:
            cur = shape.Faces[int(todo.pop()[4:]) - 1]
            for n in list(left):
                f = shape.Faces[int(n[4:]) - 1]
                if any(e.isSame(e2) for e in cur.Edges for e2 in f.Edges):
                    left.remove(n)
                    g.append(n)
                    todo.append(n)
        out.append(g)
    return out


# ------------------------------------------------------------------------------------------- longer / wider now
SIDES = [("+X (Right)", (1, 0, 0)), ("-X (Left)", (-1, 0, 0)), ("+Y (Back)", (0, 1, 0)), ("-Y (Front)", (0, -1, 0)),
         ("+Z (Top)", (0, 0, 1)), ("-Z (Bottom)", (0, 0, -1))]


def parse_extra(entry):
    """'+X (Right)|20' -> ('+X (Right)', Vector(1, 0, 0), 20.0); None if it isn't one."""
    try:
        side, mm = entry.rsplit("|", 1)
        vec = dict(SIDES)[side]
        L = float(mm)
        return (side, App.Vector(*vec), L) if L > 0 else None
    except Exception:
        return None


def extended(shape, d, L, skin=0.5):
    """shape made L longer on side d: its end there (the cross-section, holes and all) carried straight on - the
    part as it is now when the change is an end sawn off. Raises BeforeError if there's no end to carry on.
    (The tight box: FreeCAD's quick BoundBox can be ~1 mm loose, and then no face sits at its end.)"""
    from .bbox import tight
    b = tight(shape)
    ax = max(range(3), key=lambda i: abs((d.x, d.y, d.z)[i]))
    pos = (b.XMax, b.YMax, b.ZMax)[ax] if (d.x, d.y, d.z)[ax] > 0 else (b.XMin, b.YMin, b.ZMin)[ax]
    try:
        # the end face(s): faces of the shape lying in the end plane, looking out along d
        ends = []
        for f in shape.Faces:
            if not _kind(f) == "Plane":
                continue
            fb = tight(f)
            span = (fb.XMin, fb.YMin, fb.ZMin)[ax], (fb.XMax, fb.YMax, fb.ZMax)[ax]
            if abs(span[0] - pos) < 1e-4 and abs(span[1] - pos) < 1e-4 and _normal(f).dot(d) > 0.999:
                ends.append(f)
        if not ends:
            raise BeforeError("its %s end isn't flat - nothing to carry on" % ("+-"[(d.x, d.y, d.z)[ax] < 0] +
                                                                              "XYZ"[ax]))
        add = [f.extrude(d * L) for f in ends]
        out = tidy(shape.fuse(add))
        sol = out.Solids
        return sol[0] if len(sol) == 1 else out
    except BeforeError:
        raise
    except Exception as ex:
        raise BeforeError(str(ex) or "couldn't make it longer")


def extra_words(entry, units="mm"):
    e = parse_extra(entry)
    if e is None:
        return entry
    side, _, L = e
    amount = ('%.3f"' % (L / 25.4)) if units == "inch" else "%.1f mm" % L
    return "%s extra at the %s - to come off" % (amount, side.split("(")[1].rstrip(")").lower())
