"""Slots and windows through the wall of a round tube.

A tube's opening is found as the metal the finished part hasn't got, between the tube's outer and inner surface,
with its holes (a slot's round ends, a cross hole) taken out - those are drilled. Each opening has a side: the
direction straight out through the wall at its middle (the drill goes in square to the wall there). It is roughed
out with a row of holes down its middle (or round its inside, a wide window), each right through the wall, and
filed to the line through a sleeve with a window the exact shape of the opening.
"""
import math

import FreeCAD as App
import Part

from .base import Z, fuse2d, offset2d, section_faces, setup_frame, unit, xform, z_levels
from .bbox import tight as _tbb
from . import holes as H

DIRS = {"+X (Right)": App.Vector(1, 0, 0), "-X (Left)": App.Vector(-1, 0, 0), "+Y (Back)": App.Vector(0, 1, 0),
        "-Y (Front)": App.Vector(0, -1, 0), "+Z (Top)": App.Vector(0, 0, 1), "-Z (Bottom)": App.Vector(0, 0, -1)}
SNAP_DEG = 0.5            # an opening this close to square to X / Y / Z gets that side, else Custom
MIN_VOL = 0.05            # mm3: less is a sliver left by the booleans, not an opening


def side_of(n):
    """('+Z (Top)', vector) for a direction within SNAP_DEG of an axis, else ('Custom', n)."""
    for name, v in DIRS.items():
        if n.dot(v) > math.cos(math.radians(SNAP_DEG)):
            return name, v
    return "Custom", n


def tube_axis(shape):
    """(centre, axis, r_out, r_in, u0, u1) if the part is a round tube (an outer cylinder and, down its axis, a
    bore through its whole length), else None. u0..u1: the tube's ends along the axis."""
    from ..plan.features import round_axis
    try:
        ra = round_axis(shape)
    except Exception:
        ra = None
    if not ra:
        return None
    c, a, cyl = ra
    a = unit(a)
    r_out = max(r for r, _, _ in cyl)
    pts = [v.Point for v in shape.Vertexes]
    us = [(q - c).dot(a) for q in pts]
    u0, u1 = min(us), max(us)
    try:
        line = Part.makeLine(c + a * (u0 - 1.0), c + a * (u1 + 1.0))
        for f in (0.25, 0.5, 0.75):
            if shape.isInside(c + a * (u0 + (u1 - u0) * f), 1e-6, True):
                return None              # metal on the axis: a bar, not a tube
        r_in = shape.distToShape(line)[0]
    except Exception:
        return None
    if r_in < 0.5 or r_out - r_in < 0.2:
        return None
    return c, a, r_out, r_in, u0, u1


def outer_radius(shape, c, a, default):
    """How far the shape (the stock as it is) reaches from the tube's axis - a sleeve round it must clear that."""
    best = 0.0
    try:
        for e in shape.Edges:
            for q in e.discretize(24):
                d_ = q - c
                best = max(best, (d_ - a * d_.dot(a)).Length)
    except Exception:
        return default
    return max(best, default) if best > 0 else default


def box_tube(shape):
    """A square / rectangular tube: dict(i=axis index, a=axis, c=centre on the axis, u/v=the other two indices,
    W/H=outside along u/v, iw/ih=its bore along u/v, t=thinnest wall, u0/u1=its ends), or None. Its outside: flat
    faces at its box on all four sides; its bore: an empty rectangle down the axis, its whole length."""
    from .stock import part_hollow
    from ..plan.features import round_axis
    try:
        if round_axis(shape):
            return None
    except Exception:
        pass
    bb = _tbb(shape)
    lo = [bb.XMin, bb.YMin, bb.ZMin]
    hi = [bb.XMax, bb.YMax, bb.ZMax]
    ext = [hi[k] - lo[k] for k in range(3)]
    best = None
    for i in sorted(range(3), key=lambda k: -ext[k]):
        u, v = [k for k in range(3) if k != i]
        cen = [(lo[k] + hi[k]) / 2 for k in range(3)]
        hol = part_hollow(shape, i, cen)
        if not hol or hol[0] < 0.5 or hol[1] < 0.5:
            continue
        tu, tv = (ext[u] - hol[0]) / 2, (ext[v] - hol[1]) / 2
        if min(tu, tv) < 0.2 or tu > 0.45 * ext[u] or tv > 0.45 * ext[v]:
            continue
        # a frame cut from plate (a square plate with a big window) is a very short "tube" along its thickness:
        # it's a plate. A tube is at least 0.4 x its width long (a 25 mm length of 40 mm square tube is).
        if ext[i] < 0.4 * max(ext[u], ext[v]):
            continue
        # walls a tube's, not a block's with a hole down it (a 30 x 30 block with a Ø5 hole read as tube)
        if tu > 0.3 * ext[u] or tv > 0.3 * ext[v]:
            continue
        # the outside: flat faces on its box, all four sides, over most of the length
        outer = 0.0
        per = {}
        for f in shape.Faces:
            try:
                if type(f.Surface).__name__ != "Plane":
                    continue
                n = unit(f.normalAt(0, 0))
                fc = f.CenterOfMass
                for k in (u, v):
                    nk = [n.x, n.y, n.z][k]
                    pk = [fc.x, fc.y, fc.z][k]
                    if abs(abs(nk) - 1) < 1e-6 and (abs(pk - lo[k]) < 1e-3 or abs(pk - hi[k]) < 1e-3):
                        outer += f.Area
                        key = (k, pk > 0.5 * (lo[k] + hi[k]))
                        per[key] = per.get(key, 0.0) + f.Area
            except Exception:
                pass
        if outer < 0.5 * 2 * (ext[u] + ext[v]) * ext[i]:
            continue
        # each of the four inside walls there, where a tube's is (half its bore from the middle): a block with a
        # step right across it read as a tube, its step the "bore" (rays escaping out of the open side were let
        # through for a slot - so look from beside the middle too: a slot the whole length is still found)
        walls_ok = True
        for k, other, hk, ho in ((u, v, hol[0], hol[1]), (v, u, hol[1], hol[0])):
            for sgn in (1, -1):
                found = False
                tol = 0.02 + 0.005 * hk
                for f_ in (0.2, 0.5, 0.8):
                    # a flat wall: the same distance from the middle and from beside it (a round bore isn't);
                    # two of the three rays are enough (the middle one can go out through a slot)
                    ds = []
                    for off in (0.0, 0.35 * ho, -0.35 * ho):
                        q = list(cen)
                        q[i] = lo[i] + ext[i] * f_
                        q[other] += off
                        dv = [0.0, 0.0, 0.0]
                        dv[k] = float(sgn)
                        try:
                            segs = H.ray_segments(shape, App.Vector(*q), App.Vector(*dv))
                        except Exception:
                            segs = []
                        d = min((sg[0] for sg in segs if sg[1] > 1e-6), default=None)
                        if d is not None:
                            ds.append(d)
                    if len(ds) >= 2 and all(abs(d - 0.5 * hk) < tol for d in ds):
                        found = True
                        break
                if not found:
                    walls_ok = False
        if not walls_ok:
            continue
        # each of the four sides mostly wall (a U channel - open along one side - isn't a tube)
        if any(per.get((k, sd), 0.0) < 0.3 * ext[i] * ext[v if k == u else u] for k in (u, v) for sd in (False, True)):
            continue
        ax = [0.0, 0.0, 0.0]
        ax[i] = 1.0
        best = dict(i=i, a=App.Vector(*ax), c=App.Vector(*cen), u=u, v=v, W=ext[u], H=ext[v], iw=hol[0], ih=hol[1],
                    t=min(tu, tv), u0=lo[i] - cen[i], u1=hi[i] - cen[i])
        break
    return best


def _box_blank(bx, length_pad=0.0):
    i, u, v, c = bx["i"], bx["u"], bx["v"], bx["c"]
    def box(su, sv):
        size = [0.0, 0.0, 0.0]
        size[i], size[u], size[v] = bx["u1"] - bx["u0"] + 2 * length_pad, su, sv
        o = [c.x, c.y, c.z]
        o[i] += bx["u0"] - length_pad
        o[u] -= su / 2
        o[v] -= sv / 2
        return Part.makeBox(size[0], size[1], size[2], App.Vector(*o))
    return box(bx["W"], bx["H"]).cut(box(bx["iw"], bx["ih"]))


def openings(shape, stock_shape=None):
    """The openings through a tube's wall: dicts with solid (the metal that comes out, a slot's round ends and
    all - chain points that land in a drilled hole are left out by Chain drill),
    n (out through the wall at its middle), side / vector (the setup side), open (reaches an end of the tube),
    u (along the tube, min/max), len / wid (its size seen from its side). [] if the part isn't a tube."""
    ta = tube_axis(shape)
    bx = box_tube(shape) if ta is None else None
    if ta is None and bx is None:
        return []
    if ta is not None:
        c, a, r_out, r_in, u0, u1 = ta
        L = u1 - u0
        blank = Part.makeCylinder(r_out, L, c + a * u0, a).cut(Part.makeCylinder(r_in, L, c + a * u0, a))
    else:
        c, a, u0, u1 = bx["c"], bx["a"], bx["u0"], bx["u1"]
        r_out = 0.5 * max(bx["W"], bx["H"])
        r_in = 0.5 * min(bx["iw"], bx["ih"])
        blank = _box_blank(bx)
    if stock_shape is not None:
        try:
            blank = blank.common(stock_shape)       # a part you have: only what it has now can come out
        except Exception:
            pass
    try:
        waste = blank.cut(shape)
    except Exception:
        return []
    # the holes are drilled (a slot's round ends, a cross hole): what's left between them is the opening
    cyls = []
    try:
        for h in H.find_holes(shape):
            ax = unit(h.axis)
            # right across the tube, centred where the hole's axis passes the tube's (its own centre point can be
            # anywhere on the axis - a cross hole through both walls had it 30 mm out, and its top half stayed)
            mid = h.center + ax * (c - h.center).dot(ax)
            span = 2 * r_out + 10
            cyls.append(Part.makeCylinder(h.radius + 1e-3, 2 * span, mid - ax * span, ax))
    except Exception:
        pass
    out = []
    for so in waste.Solids:
        if so.Volume < MIN_VOL:
            continue
        rest = so
        if cyls:
            try:
                rest = so.cut(cyls)
            except Exception:
                pass
        if rest.isNull() or rest.Volume < MIN_VOL:
            continue                             # only holes: Drill makes them
        if bx is not None:
            o_ = _box_opening(so, bx)
            if o_ is not None:
                out.append(o_)
            continue
        rs, us, angs = [], [], []
        cm = so.CenterOfMass
        nvec = cm - c - a * (cm - c).dot(a)
        if nvec.Length < 1e-6:
            continue
        n = unit(nvec)
        side_v = n.cross(a)
        for e in so.Edges:
            try:
                for q in e.discretize(24):
                    d_ = q - c
                    rad = d_ - a * d_.dot(a)
                    rs.append(rad.Length)
                    us.append(d_.dot(a))
                    angs.append(math.degrees(math.atan2(rad.dot(side_v), rad.dot(n))))
            except Exception:
                pass
        if not rs:
            continue
        through = min(rs) <= r_in + 0.05 and max(rs) >= r_out - 0.05
        span = max(angs) - min(angs)
        if not through or span > 300.0:
            continue                             # a groove, a chamfer round the end: not a hole in the wall
        cut = cut_direction(shape, so, n, a)
        if cut is not None:
            n = cut
        side, vec = side_of(n)
        lo_u, hi_u = min(us), max(us)
        chord = 2 * r_out * math.sin(math.radians(min(179.0, span) / 2.0))
        out.append(dict(solid=so, n=n, side=side, vector=vec, axis=a, centre=c, r_out=r_out, r_in=r_in,
                        open=lo_u <= u0 + 0.05 or hi_u >= u1 - 0.05, u=(lo_u, hi_u), len=hi_u - lo_u,
                        wid=chord, span=span))
    for o in out:
        o["part"] = shape                             # (footprint trims ends that lean by it)
    return out


def cut_direction(shape, so, n, a, tol=0.02):
    """The way the opening was cut, from its own walls: a slot's round ends' axis, or square to its flat walls
    (two that aren't parallel: along their crossing; parallel ones: in their plane, square to the tube's axis) -
    out of the tube, on the opening's side. None: they don't say (the wall's own curve, n, is used). A slot cut
    straight down beside the tube's axis has walls parallel to the drill, not square to the wall where it is."""
    planes, axes = [], []
    for f in shape.Faces:
        try:
            if f.distToShape(so)[0] > tol or so.distToShape(Part.Vertex(f.CenterOfMass))[0] > tol:
                continue
            kind = type(f.Surface).__name__
            if kind == "Plane":
                planes.append(unit(f.normalAt(0, 0)))
            elif kind == "Cylinder" and abs(unit(f.Surface.Axis).dot(a)) < 0.999:
                axes.append(unit(f.Surface.Axis))
        except Exception:
            pass
    cands = []
    if axes:
        cands.append(axes[0])
    elif planes:
        for i in range(len(planes)):
            for j in range(i + 1, len(planes)):
                cr = planes[i].cross(planes[j])
                if cr.Length > 0.2:
                    cands.append(unit(cr))
        if not cands:
            w = planes[0].cross(a)              # parallel walls: in their plane, square to the tube's axis
            if w.Length > 1e-6:
                cands.append(unit(w))
    for d in cands:
        if abs(d.dot(a)) > 0.02:
            continue                             # along the tube: not a way in through the wall
        d = d if d.dot(n) > 0 else d * -1
        if d.dot(n) > math.cos(math.radians(60.0)):
            return d
    return None


def _box_opening(so, bx):
    """An opening in one flat wall of a box tube (through it, inside to outside), else None. One that goes round a
    corner (into two walls) comes back with corner=True - no sleeve window can be filed square to both."""
    i, u, v, c = bx["i"], bx["u"], bx["v"], bx["c"]
    b = _tbb(so)
    lo = [b.XMin, b.YMin, b.ZMin]
    hi = [b.XMax, b.YMax, b.ZMax]
    cc = [c.x, c.y, c.z]
    walls = []
    for k, outer, inner in ((u, bx["W"] / 2, bx["iw"] / 2), (v, bx["H"] / 2, bx["ih"] / 2)):
        for sgn in (1, -1):
            a_in, a_out = cc[k] + sgn * inner, cc[k] + sgn * outer
            lo_k, hi_k = min(a_in, a_out), max(a_in, a_out)
            if lo[k] <= lo_k + 0.05 and hi[k] >= hi_k - 0.05:
                n = [0.0, 0.0, 0.0]
                n[k] = float(sgn)
                walls.append(App.Vector(*n))
    if not walls:
        return None                                  # not through a wall: a groove, a chamfer
    n = walls[0]
    side, vec = side_of(n)
    us = (lo[i] - cc[i], hi[i] - cc[i])
    wid_k = v if abs(n[u]) > 0.5 else u
    return dict(solid=so, n=n, side=side, vector=vec, axis=bx["a"], centre=c, r_out=0.5 * max(bx["W"], bx["H"]),
                r_in=0.5 * min(bx["iw"], bx["ih"]), open=us[0] <= bx["u0"] + 0.05 or us[1] >= bx["u1"] - 0.05,
                u=us, len=us[1] - us[0], wid=hi[wid_k] - lo[wid_k], span=0.0, box=bx, corner=len(walls) > 1)


def tube_of(shape):
    """('round', tube_axis) or ('box', box_tube) or None."""
    ta = tube_axis(shape)
    if ta is not None:
        return "round", ta
    bx = box_tube(shape)
    return ("box", bx) if bx is not None else None


def faces_of(shape, opening, tol=0.02):
    """The part's faces round an opening (its walls): names like Face3."""
    so = opening["solid"]
    out = []
    for i, f in enumerate(shape.Faces):
        try:
            if f.distToShape(so)[0] < tol and f.Area > 1e-3:
                cm = f.CenterOfMass
                if so.distToShape(Part.Vertex(cm))[0] < tol:
                    out.append("Face%d" % (i + 1))
        except Exception:
            pass
    return out


def footprint(opening, frame):
    """The opening seen from its side, in the setup frame (its side = +Z): one flat face (or None)."""
    so = xform(opening["solid"], frame)
    b = _tbb(so)
    try:
        fu = fuse2d([f for z in z_levels(so, b.ZMin, b.ZMax, 6) for f in section_faces(so, z)])
    except Exception:
        return None
    if fu is None or not fu.Faces:
        return None
    f = max(fu.Faces, key=lambda f_: f_.Area) if len(fu.Faces) > 1 else fu.Faces[0]
    # ends that lean (a wrapped slot - a Groove round the tube, its ends radial): straight through at the outside
    # edge runs into metal the part keeps near the bore. Stop the outline where the inside ends - the rest of each
    # end is filed out to the scribed line by eye (JM-W448). (Chain holes at the ends cut the part.)
    part = opening.get("part")
    if part is not None:
        try:
            P = f.copy()
            P.translate(App.Vector(0, 0, b.ZMin - 0.02 - _tbb(P).ZMin))
            K = P.extrude(App.Vector(0, 0, b.ZMax - b.ZMin + 0.04)).common(xform(part, frame))
            cut = []
            for k in K.Solids:
                if k.Volume < 1e-3:
                    continue
                kb = _tbb(k)
                cut.append(Part.makeBox(kb.XLength + 0.04, kb.YLength + 0.04, b.ZMax - b.ZMin + 10,
                                        App.Vector(kb.XMin - 0.02, kb.YMin - 0.02, b.ZMin - 5)))
            if cut:
                g = P.extrude(App.Vector(0, 0, 1.0)).cut(cut)
                faces = [x for x in g.Faces if abs(unit(x.normalAt(0, 0)).z + 1) < 1e-6]
                if faces:
                    f = max(faces, key=lambda x: x.Area)
                    opening["leans"] = True
        except Exception:
            pass
    return f


def chain_points(opening, frame, d, web, allow, holes=()):
    """(x, y) in the setup frame for chain holes of drill d: down the middle of a narrow opening (one row, end
    to end), round the inside of a wide one; kept allow + the drill's radius inside the line, and a web clear of
    the drilled holes (holes: (x, y, radius) in the frame - a slot's round ends). [] if no hole fits."""
    f = footprint(opening, frame)
    if f is None:
        return []
    r = 0.5 * d
    pitch = d + web
    try:
        inner = offset2d(f, -(r + allow), 0)
    except Exception:
        return []
    if inner is None or inner.isNull() or not inner.Faces:
        # narrower than the drill + allowance each side: one row down the middle still fits if the opening is
        # at least the drill wide (the drill then reaches into the allowance - the file takes it to the line)
        return _centre_row(f, pitch, d, inset=r + 0.5 * allow, holes=holes, r=r, web=web)
    pts = []
    for g in inner.Faces:
        b = _tbb(g)
        wide = min(b.XLength, b.YLength)
        if wide < 0.5 * pitch:
            pts += _centre_row(g, pitch, 0.0, inset=0.0, holes=holes, r=r, web=web)
            continue
        w = g.OuterWire
        n = max(3, int(math.floor(w.Length / pitch + 1e-6)))
        if n % 2:
            n -= 1 if n > 3 else -1
        try:
            ds = w.discretize(Number=n + 1)[:-1]
        except Exception:
            ds = []
        pts += [(q.x, q.y) for q in ds if _clear(q.x, q.y, holes, r, web)]
    return pts


def _clear(x, y, holes, r, web):
    return all(math.hypot(x - hx, y - hy) >= hr + r + web - 1e-6 for hx, hy, hr in holes)


def _centre_row(f, pitch, min_w, inset=0.0, holes=(), r=0.0, web=0.0):
    """One row down the long middle of f, end to end less inset; the stretches next to drilled holes (a slot's
    round ends) left a web clear of them; holes at least a pitch apart and never closer than the drill + 0.3."""
    b = _tbb(f)
    long_x = b.XLength >= b.YLength
    Lg, wd = (b.XLength, b.YLength) if long_x else (b.YLength, b.XLength)
    if wd < min_w - 1e-6:
        return []
    cx, cy = 0.5 * (b.XMin + b.XMax), 0.5 * (b.YMin + b.YMax)
    lo, hi = ((b.XMin, b.XMax) if long_x else (b.YMin, b.YMax))
    lo, hi = lo + inset, hi - inset
    if hi < lo - 1e-6:
        return []
    # along the row, the stretches a hole's centre can't be in: within a web of a drilled hole on the row
    blocked = []
    for hx, hy, hr in holes:
        off = (hy - cy) if long_x else (hx - cx)
        along = hx if long_x else hy
        reach = hr + r + web
        if abs(off) < reach:
            half = math.sqrt(max(0.0, reach * reach - off * off))
            blocked.append((along - half, along + half))
    free = [(lo, hi)]
    for a_, b_ in sorted(blocked):
        nxt = []
        for s_, e_ in free:
            if b_ <= s_ or a_ >= e_:
                nxt.append((s_, e_))
                continue
            if a_ > s_:
                nxt.append((s_, a_))
            if b_ < e_:
                nxt.append((b_, e_))
        free = nxt
    out = []
    dmin = 2 * r + 0.3
    for s_, e_ in free:
        Ls = e_ - s_
        if Ls < -1e-6:
            continue
        n = int(round(Ls / pitch)) if pitch > 0 else 0
        while n > 0 and Ls / n < max(dmin, 1e-6) - 1e-6:
            n -= 1
        ts = [0.5 * (s_ + e_)] if n == 0 else [s_ + Ls * k / n for k in range(n + 1)]
        for t in ts:
            out.append((t, cy) if long_x else (cx, t))
    return out
