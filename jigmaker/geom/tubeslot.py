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


def openings(shape, stock_shape=None):
    """The openings through a tube's wall: dicts with solid (the metal that comes out, a slot's round ends and
    all - chain points that land in a drilled hole are left out by Chain drill),
    n (out through the wall at its middle), side / vector (the setup side), open (reaches an end of the tube),
    u (along the tube, min/max), len / wid (its size seen from its side). [] if the part isn't a tube."""
    ta = tube_axis(shape)
    if ta is None:
        return []
    c, a, r_out, r_in, u0, u1 = ta
    L = u1 - u0
    blank = Part.makeCylinder(r_out, L, c + a * u0, a).cut(Part.makeCylinder(r_in, L, c + a * u0, a))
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
    if len(fu.Faces) > 1:
        return max(fu.Faces, key=lambda f: f.Area)
    return fu.Faces[0]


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
