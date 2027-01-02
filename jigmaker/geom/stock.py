"""Building the stock solid around a part: catalog bar / plate / tube, a custom shape, a block or a cylinder."""
import math

import FreeCAD as App
import Part

from ..shop import catalog as C
from .base import unit, edge_pts
from .holes import concave
from . import holes as H
from .bbox import tight as _tbb  # noqa: E402
from .base import tidy


def part_radius(shape, a, center):
    """Largest distance of the part from the bar axis through center (for round stock)."""
    best = 0.0
    try:
        pts = [vx.Point for vx in shape.Vertexes]
        for e in shape.Edges:
            pts.extend(edge_pts(e, 24))
    except Exception:
        return None
    for p in pts:
        c = (p.x, p.y, p.z)
        best = max(best, sum((c[i] - center[i]) ** 2 for i in range(3) if i != a))
    return math.sqrt(best)


def part_bore(shape, a, center):
    """How far the bar axis through center is from the part: a part with a bore down that axis (a spacer, a bush)
    has room for a tube's hollow up to this radius; 0 when the axis runs through metal."""
    try:
        bb = _tbb(shape)
        lo = [bb.XMin, bb.YMin, bb.ZMin]
        hi = [bb.XMax, bb.YMax, bb.ZMax]
        p0, p1 = list(center), list(center)
        p0[a], p1[a] = lo[a] - 1.0, hi[a] + 1.0
        line = Part.makeLine(App.Vector(*p0), App.Vector(*p1))
        mid = list(center)
        for f in (0.25, 0.5, 0.75):
            mid[a] = lo[a] + (hi[a] - lo[a]) * f
            if shape.isInside(App.Vector(*mid), 1e-6, True):
                return 0.0
        return max(0.0, shape.distToShape(line)[0])
    except Exception:
        return None


def part_hollow(shape, a, center):
    """The empty rectangle (along u, along v) round the bar axis through center that the part keeps clear its whole
    length - a square / rectangular tube's bore; (0, 0) when the axis runs through metal."""
    try:
        bb = _tbb(shape)
        lo = [bb.XMin, bb.YMin, bb.ZMin]
        hi = [bb.XMax, bb.YMax, bb.ZMax]
        u, v = [i for i in range(3) if i != a]
        # (a ray that escapes - out through a slot or window in the wall - tells nothing: the wall's on the other
        # stations and the other side; a slotted square tube read as having no bore and got solid bar)
        hits = {u: [], v: []}
        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            mid = list(center)
            mid[a] = lo[a] + (hi[a] - lo[a]) * f
            P0 = App.Vector(*mid)
            if shape.isInside(P0, 1e-6, True):
                return 0.0, 0.0
            for i in (u, v):
                for sgn in (1, -1):
                    dv = [0.0, 0.0, 0.0]
                    dv[i] = sgn
                    segs = H.ray_segments(shape, P0, App.Vector(*dv))
                    d = min((sg[0] for sg in segs if sg[1] > 1e-6), default=None)
                    if d is not None:
                        hits[i].append(d)
        if not hits[u] or not hits[v]:
            return 0.0, 0.0
        return 2 * min(hits[u]), 2 * min(hits[v])
    except Exception:
        return None


def round_centre(part_shape, a, center):
    """Round stock goes on the part's own axis, not the middle of its box: a part with metal off one side along its
    whole length (a slot the length of a tube, a deep flat down a bar) has its box's middle off the axis - the
    stock came out a size up, off centre (a slotted Ø40 tube got 1-3/4" bar round it)."""
    try:
        from ..plan.features import round_axis
        ra = round_axis(part_shape)
        if not ra:
            return center
        c, ax, _cyl = ra
        ax = [ax.x, ax.y, ax.z]
        if abs(abs(ax[a]) - 1.0) > 1e-6:
            return center
        out = [c.x, c.y, c.z]
        out[a] = center[a]
        return out
    except Exception:
        return center


def round_bar_axis(part_shape, profile, bar_axis):
    """Round stock runs along the part's own round axis: a tube shorter than it is wide (a 25 mm length of Ø40
    tube) had its longest side taken for the bar's axis - nothing fitted, and it was planned as a plate."""
    if bar_axis != "Auto" or profile not in ("Round bar", "Round tube", "Square tube", "Rectangular tube"):
        return bar_axis
    if profile in ("Square tube", "Rectangular tube"):
        # (a square tube shorter than it is wide too: along its bore)
        try:
            from . import tubeslot as TS
            bx = TS.box_tube(part_shape)
            return C.AXES[bx["i"]] if bx else bar_axis
        except Exception:
            return bar_axis
    try:
        from ..plan.features import round_axis
        ra = round_axis(part_shape)
        if not ra:
            return bar_axis
        ax = ra[1]
        for name, v in zip(C.AXES, ((1, 0, 0), (0, 1, 0), (0, 0, 1))):
            if abs(abs(ax.x * v[0] + ax.y * v[1] + ax.z * v[2]) - 1.0) < 1e-6:
                return name
    except Exception:
        pass
    return bar_axis


def auto_size(part_shape, catalog, profile, bar_axis="Auto", turn="Auto"):
    """The smallest catalog size the part fits in: (name, dims) or None. A tube fits only if its hollow is clear of
    the part too (a thin-walled tube round a thick-walled spacer has the part sticking into its hollow)."""
    bb = _tbb(part_shape)
    ext = [bb.XLength, bb.YLength, bb.ZLength]
    bar_axis = round_bar_axis(part_shape, profile, bar_axis)
    a, _, _ = C.choose_axes(profile, ext, bar_axis)
    c = [bb.Center.x, bb.Center.y, bb.Center.z]
    if profile in ("Round bar", "Round tube"):
        c = round_centre(part_shape, a, c)
    r = part_radius(part_shape, a, c)
    bore = part_bore(part_shape, a, c) if profile == "Round tube" else None
    hollow = part_hollow(part_shape, a, c) if profile in ("Square tube", "Rectangular tube") else None
    return C.smallest_fit(catalog, profile, ext, r, bar_axis, turn, bore=bore, hollow=hollow)


def build(part_shape, catalog, profile, name, bar_axis="Auto", align="Flush to corner", turn="Auto", corner=0,
          allowance=1.5, dims=None, length=0.0, flush_corner=(-1, -1, -1)):
    """(shape, cut list, warning). Pass dims for a custom size (name is then only used in messages)."""
    if dims is None:
        dims = C.lookup(catalog, profile, name)
    if dims is None:
        return None, "", "Unknown stock size"
    if any(d <= 0 for d in dims):
        return None, "", "Enter all the stock dimensions (they must be above zero)."
    bb = _tbb(part_shape)
    lo = [bb.XMin, bb.YMin, bb.ZMin]
    hi = [bb.XMax, bb.YMax, bb.ZMax]
    ext = [hi[i] - lo[i] for i in range(3)]
    bar_axis = round_bar_axis(part_shape, profile, bar_axis)
    a, u, v = C.choose_axes(profile, ext, bar_axis)
    center = [(lo[i] + hi[i]) / 2 for i in range(3)]
    if profile in ("Round bar", "Round tube"):
        center = round_centre(part_shape, a, center)
    bore = part_bore(part_shape, a, center) if profile == "Round tube" else None
    hollow = part_hollow(part_shape, a, center) if profile in ("Square tube", "Rectangular tube") else None
    ok, swap = C.fits(profile, dims, ext, part_radius(part_shape, a, center), bar_axis, turn, bore=bore,
                      hollow=hollow)
    warn = "" if ok else "The part does not fit in %s %s." % (name, profile.lower())
    if ok is False and profile == "Round tube" and bore is not None and \
            C.fits(profile, dims, ext, part_radius(part_shape, a, center), bar_axis, turn)[0]:
        warn = ("The part does not fit in %s %s: its bore is only Ø%.1f, the tube's hollow is Ø%.1f - pick a "
                "thicker wall, or round bar and drill the bore." % (name, profile.lower(), 2 * bore,
                                                                    dims[0] - 2 * dims[1]))
    flush = str(align).startswith("Flush")

    def box(r):   # r = {axis index: (lo, hi)}
        p0 = [r[i][0] for i in range(3)]
        return Part.makeBox(r[0][1] - r[0][0], r[1][1] - r[1][0], r[2][1] - r[2][0], App.Vector(*p0))

    if profile == "Plate / sheet":
        t = dims[0]
        r = {u: (lo[u] - allowance, hi[u] + allowance), v: (lo[v] - allowance, hi[v] + allowance)}
        if flush:
            r[a] = (lo[a], lo[a] + t) if flush_corner[a] < 0 else (hi[a] - t, hi[a])
        else:
            r[a] = (center[a] - t / 2, center[a] + t / 2)
        return box(r), C.cut_list(profile, name, 0, catalog, (r[u][1] - r[u][0], r[v][1] - r[v][0])), warn

    a0, a1 = lo[a] - allowance, hi[a] + allowance
    if length > 0:
        a0, a1 = (lo[a], lo[a] + length) if flush else (center[a] - length / 2, center[a] + length / 2)
    W, H = C.cross_section(profile, dims)
    if swap:
        W, H = H, W
    if profile in ("Round bar", "Round tube"):
        axis = [0, 0, 0]
        axis[a] = 1
        base = list(center)
        base[a] = a0
        sh = Part.makeCylinder(W / 2, a1 - a0, App.Vector(*base), App.Vector(*axis))
        if profile == "Round tube":
            sh = sh.cut(Part.makeCylinder(W / 2 - dims[1], a1 - a0 + 2, App.Vector(*base) - App.Vector(*axis),
                                          App.Vector(*axis)))
        return sh, C.cut_list(profile, name, a1 - a0, catalog), warn

    if flush:
        u0 = lo[u] if flush_corner[u] < 0 else hi[u] - W
        v0 = lo[v] if flush_corner[v] < 0 else hi[v] - H
    else:
        u0, v0 = center[u] - W / 2, center[v] - H / 2
    if profile == "Angle":      # the legs hug the part: its corner on the part's matching corner
        u0 = hi[u] - W if corner in (1, 2) else lo[u]
        v0 = hi[v] - H if corner in (2, 3) else lo[v]
    elif profile == "Channel":  # the base hugs the part; centred across the width
        v0 = hi[v] - H if corner in (2, 3) else lo[v]
    outer = {a: (a0, a1), u: (u0, u0 + W), v: (v0, v0 + H)}
    if profile in ("Flat bar", "Square bar"):
        sh = box(outer)
    elif profile in ("Square tube", "Rectangular tube"):
        w = dims[-1]
        sh = box(outer).cut(box({a: (a0 - 1, a1 + 1), u: (u0 + w, u0 + W - w), v: (v0 + w, v0 + H - w)}))
    elif profile == "Channel":
        t = dims[2]
        base = {a: (a0, a1), u: (u0, u0 + W),
                v: ((v0 + H - t, v0 + H) if corner in (2, 3) else (v0, v0 + t))}
        sh = tidy(box(base).fuse([box({a: (a0, a1), v: (v0, v0 + H), u: (u0, u0 + t)}),
                             box({a: (a0, a1), v: (v0, v0 + H), u: (u0 + W - t, u0 + W)})]))
    else:   # Angle: which corner of the W x H rectangle the two legs meet in
        t = dims[2]
        leg_u = {a: (a0, a1), u: (u0, u0 + W), v: ((v0 + H - t, v0 + H) if corner in (2, 3) else (v0, v0 + t))}
        leg_v = {a: (a0, a1), v: (v0, v0 + H), u: ((u0 + W - t, u0 + W) if corner in (1, 2) else (u0, u0 + t))}
        sh = tidy(box(leg_u).fuse(box(leg_v)))
    return sh, C.cut_list(profile, name, a1 - a0, catalog), warn


def block(part_shape, ext):
    """A block round the part with extra material per side: ext = (x-, x+, y-, y+, z-, z+)."""
    bb = _tbb(part_shape)
    x0, y0, z0 = bb.XMin - ext[0], bb.YMin - ext[2], bb.ZMin - ext[4]
    sx, sy, sz = bb.XMax + ext[1] - x0, bb.YMax + ext[3] - y0, bb.ZMax + ext[5] - z0
    return Part.makeBox(sx, sy, sz, App.Vector(x0, y0, z0)), "Block %.1f x %.1f x %.1f mm" % (sx, sy, sz)


def round_axis(shape):
    """Axis ('X'/'Y'/'Z') of round stock for a part: its biggest round outside face's axis; failing that,
    the odd one out of its three sizes, else the longest."""
    best = None
    for f in shape.Faces:
        try:
            if isinstance(f.Surface, Part.Cylinder) and not concave(f):
                if best is None or f.Surface.Radius > best.Surface.Radius:
                    best = f
        except Exception:
            continue
    if best is not None:
        a = unit(best.Surface.Axis)
        comps = [abs(a.x), abs(a.y), abs(a.z)]
        if max(comps) > 0.99:
            return "XYZ"[comps.index(max(comps))]
    bb = _tbb(shape)
    dims = {"X": bb.XLength, "Y": bb.YLength, "Z": bb.ZLength}
    for k in dims:
        others = [v for kk, v in dims.items() if kk != k]
        if abs(others[0] - others[1]) < 0.01 * max(others) and abs(dims[k] - others[0]) > 0.01 * max(others):
            return k
    return max(dims, key=dims.get)


def cylinder(part_shape, axis="Auto", ext_radius=0.0, ext_length=0.0):
    """Round bar round the part: (shape, cut list)."""
    bb = _tbb(part_shape)
    ax = round_axis(part_shape) if axis == "Auto" else axis
    c = bb.Center
    e = ext_length
    if ax == "X":
        r, d, p, L = 0.5 * max(bb.YLength, bb.ZLength), App.Vector(1, 0, 0), App.Vector(bb.XMin - e, c.y, c.z), bb.XLength
    elif ax == "Y":
        r, d, p, L = 0.5 * max(bb.XLength, bb.ZLength), App.Vector(0, 1, 0), App.Vector(c.x, bb.YMin - e, c.z), bb.YLength
    else:
        r, d, p, L = 0.5 * max(bb.XLength, bb.YLength), App.Vector(0, 0, 1), App.Vector(c.x, c.y, bb.ZMin - e), bb.ZLength
    return (Part.makeCylinder(r + ext_radius, L + 2 * e, p, d),
            "Round bar %.1f mm, cut to %.1f mm" % (2 * (r + ext_radius), L + 2 * e))


def measure(part_shape, kind, bar_axis="Auto"):
    """Outside sizes of the part for the custom stock fields: (width, height, diameter, length)."""
    bb = _tbb(part_shape)
    ext = [bb.XLength, bb.YLength, bb.ZLength]
    a, u, v = C.choose_axes(C.CUSTOM[kind][0], ext, bar_axis)
    r = part_radius(part_shape, a, [bb.Center.x, bb.Center.y, bb.Center.z]) or 0.5 * max(ext[u], ext[v])
    return ext[u], ext[v], 2 * r, ext[a]


def sticks_out(part_shape, stock_shape):
    """mm3 of the part outside the stock (0 when it fits)."""
    try:
        out = part_shape.cut(stock_shape).Volume
    except Exception:
        return 0.0
    return out if out > max(1.0, 0.002 * part_shape.Volume) else 0.0
