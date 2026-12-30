"""Faces of a part in words and numbers: which way they look, how big, where along an axis."""
import FreeCAD as App
import Part

from . import base as G
from . import holes as H
from .bbox import tight as _tbb  # noqa: E402


SIDE_NAMES = {(1, 0, 0): "right (+X)", (-1, 0, 0): "left (-X)", (0, 1, 0): "back (+Y)",
              (0, -1, 0): "front (-Y)", (0, 0, 1): "top", (0, 0, -1): "bottom"}


def side_name(D):
    for k, v in SIDE_NAMES.items():
        if (App.Vector(*k) - D).Length < 1e-6:
            return v
    return slant_name(D)


def slant_name(D):
    """A slanting direction in words, as you'd hold the saw: 'top-right, 45 degrees off vertical'. The two biggest
    components name the sides it comes between; the angle is off the nearest axis."""
    import math
    words = (("right", "left"), ("back", "front"), ("top", "bottom"))
    comps = sorted(((abs(c), i, c) for i, c in enumerate((D.x, D.y, D.z))), reverse=True)
    near = [(words[i][0] if c > 0 else words[i][1]) for a, i, c in comps if a > 0.05]
    if not near:
        return "direction (%.2f, %.2f, %.2f)" % (D.x, D.y, D.z)
    order = sorted(near[:2], key=lambda w: 0 if w in ("top", "bottom") else 1)
    if abs(D.z) > 0.05:                    # tilted: from vertical, the way you'd tilt the saw
        return "%s, %.0f degrees off vertical" % ("-".join(order), math.degrees(math.acos(min(1.0, abs(D.z)))))
    main = comps[0]
    return "%s, %.0f degrees round from the %s" % ("-".join(order), math.degrees(math.acos(min(1.0, main[0]))),
                                                    words[main[1]][0 if main[2] > 0 else 1])


def describe_face(shape, name):
    """'the flat face looking right (+X), 60.0 x 15.0 mm, at X 40.0' - what you'd recognise at the vise."""
    f = face_by_name(shape, name)
    if f is None:
        return name
    try:
        c, n = face_frame(f)
    except Exception:
        return name
    bb = _tbb(f)
    axis = max(range(3), key=lambda i: abs((n.x, n.y, n.z)[i]))
    dims = sorted([d for i, d in enumerate((bb.XLength, bb.YLength, bb.ZLength)) if i != axis], reverse=True)
    if abs(abs((n.x, n.y, n.z)[axis]) - 1) > 1e-6:
        return "%s (sloping face, %.1f x %.1f mm)" % (name, dims[0], dims[1])
    look = side_name(G.unit(App.Vector(*[round(v) for v in (n.x, n.y, n.z)])))
    kind = "floor" if axis == 2 and n.z > 0 else ("underside" if axis == 2 else "wall")
    return "the %s looking %s, %.1f x %.1f mm, at %s %.1f" % (
        kind, look if look != "top" else "up", dims[0], dims[1], "XYZ"[axis], (c.x, c.y, c.z)[axis])


def face_by_name(shape, name):
    try:
        return shape.Faces[int(name[4:]) - 1] if name.startswith("Face") else None
    except (ValueError, IndexError):
        return None


def face_frame(f):
    u0, u1, v0, v1 = f.ParameterRange
    c = f.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
    n = G.unit(f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)))
    return c, n


def face_points(f, k=4):
    """A few points on the face (corners pulled in a little, plus the middle)."""
    u0, u1, v0, v1 = f.ParameterRange
    pts = []
    for a in [i / float(k) for i in range(k + 1)]:
        for b in [i / float(k) for i in range(k + 1)]:
            uu = u0 + (u1 - u0) * (0.05 + 0.9 * a)
            vv = v0 + (v1 - v0) * (0.05 + 0.9 * b)
            try:
                pt = f.valueAt(uu, vv)
                if f.isInside(pt, 1e-4, True):
                    pts.append(pt)
            except Exception:
                pass
    return pts or [face_frame(f)[0]]


def span(shape, D):
    """Extent of a shape along direction D. Not just its corners: a round bar's only vertices sit on
    its seam, so curved edges are sampled too."""
    vals = [v.Point.dot(D) for v in shape.Vertexes]
    for e in shape.Edges:
        try:
            if isinstance(e.Curve, Part.Line) if hasattr(Part, "Line") else False:
                continue
            vals += [q.dot(D) for q in e.discretize(36)]
        except Exception:
            pass
    if not vals:
        b = _tbb(shape)
        return min(b.XMin * D.x, b.XMax * D.x) + min(b.YMin * D.y, b.YMax * D.y) + min(b.ZMin * D.z, b.ZMax * D.z), \
            max(b.XMin * D.x, b.XMax * D.x) + max(b.YMin * D.y, b.YMax * D.y) + max(b.ZMin * D.z, b.ZMax * D.z)
    return min(vals), max(vals)


def slab_hits(M, o, n, D, S, d0, d1, s0, s1, thick):
    """Does a thin slab (thick along n, from o) spanning [d0, d1] along D and [s0, s1] along S
    overlap the solid M?"""
    if d1 <= d0 or s1 <= s0:
        return False
    corners = [o + D * d + S * u for d, u in ((d0, s0), (d1, s0), (d1, s1), (d0, s1))]
    try:
        slab = Part.Face(Part.makePolygon(corners + [corners[0]])).extrude(n * thick)
        com = M.common(slab)
        return com.Volume > 1e-3
    except Exception:
        return False


def halfspace(o, n, big):
    """Solid box filling the half-space in front of the plane through o with normal n."""
    box = Part.makeBox(big, big, big)
    box.Placement = App.Placement(App.Vector(), App.Rotation(App.Vector(1, 0, 0), n))
    R = box.Placement.Rotation
    box.Placement = App.Placement(o - R.multVec(App.Vector(0, big / 2, big / 2)), R)
    return box


def face_groups(model_shape, faces):
    """Faces that share an edge (the wall and floor of one step) belong to one cut-out."""
    groups = []
    for nm, f in faces:
        hit = [g for g in groups if any(any(e1.isSame(e2) for e1 in f.Edges for e2 in g2.Edges) for _, g2 in g)]
        merged = [(nm, f)]
        for g in hit:
            merged += g
            groups.remove(g)
        groups.append(merged)
    return groups


AXIS_DIRS = [App.Vector(1, 0, 0), App.Vector(-1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, -1, 0),
             App.Vector(0, 0, 1), App.Vector(0, 0, -1)]


def coaxial_cylinders(model, c, a, tol=0.02):
    """Outer (convex) cylinders of the part on the axis (c, a): [(radius, t0, t1)] sorted by t."""
    out = []
    for f in model.Faces:
        su = f.Surface
        if not isinstance(su, Part.Cylinder):
            continue
        if abs(abs(G.unit(su.Axis).dot(a)) - 1) > 1e-6:
            continue
        off = su.Center - c
        if (off - a * off.dot(a)).Length > tol:
            continue
        if H.concave(f):
            continue
        ts = [(v.Point - c).dot(a) for v in f.Vertexes] or [0.0]
        try:
            for e in f.Edges:
                for q in G.edge_pts(e, 5):
                    ts.append((q - c).dot(a))
        except Exception:
            pass
        out.append((su.Radius, min(ts), max(ts)))
    out.sort(key=lambda z: z[1])
    merged = []
    for r, t0, t1 in out:          # a cylinder cut by a flat is several faces: one span
        if merged and abs(merged[-1][0] - r) < 1e-4 and t0 <= merged[-1][2] + 1e-4:
            merged[-1] = (r, merged[-1][1], max(merged[-1][2], t1))
        else:
            merged.append((r, t0, t1))
    return merged
