"""Holes in a part: finding them, where to enter, what is still to drill."""
import math

import FreeCAD as App
import Part

from .base import LIN_TOL, vec, unit, edge_pts
from . import threadsec as TS
from .base import tidy


class Hole(object):
    """A drilled hole found on the model (global coordinates)."""

    def __init__(self, key, faces, center, axis, radius, t0, t1):
        self.key = key            # name of first face, used as a stable-ish id
        self.faces = faces        # all face names belonging to the hole
        self.center = center
        self.axis = axis
        self.radius = radius
        self.t0 = t0
        self.t1 = t1
        self.open_lo = False
        self.open_hi = False
        self.reach_lo = None      # a drill can get to that end (None: as open) - an end opening into another
        self.reach_hi = None      # hole inside the part is open (the drill breaks into it) but no way in
        self.counterbores = []    # larger coaxial diameters (cbore / csink steps)
        self.cbore_info = []      # (diameter, t0, t1) of each counterbore step
        self.csinks = []          # (max diameter, included angle, t0, t1)
        self.open_side = False    # a U-slot / keyhole end: the drill breaks out of a side face
        self.point_bottom = False  # a blind hole modelled with a drill-point cone at the bottom
        self.thread = None        # a modelled thread measured from its 2D section (threadsec.measure), t in this
        #                           hole's own coordinates

    @property
    def diameter(self):
        return 2.0 * self.radius

    @property
    def length(self):
        return self.t1 - self.t0

    @property
    def through(self):
        return self.open_lo and self.open_hi

    @property
    def flat_bottom(self):
        """A blind hole with a flat floor (an end mill makes it; a drill leaves a cone)."""
        return (self.open_lo or self.open_hi) and not self.through and not self.point_bottom and \
            not self.open_side

    def point(self, t):
        return self.center + self.axis * t

    def entries(self):
        """Possible (entry point, outward direction, bottom point) triples."""
        out = []
        if self.open_hi and self.reach_hi is not False:
            out.append((self.point(self.t1), vec(self.axis), self.point(self.t0)))
        if self.open_lo and self.reach_lo is not False:
            out.append((self.point(self.t0), -vec(self.axis), self.point(self.t1)))
        return out

    def far_reachable(self, d):
        """Entered going against d (d = outward at the entry): is the far end a way out too (air to the outside),
        or does the hole break into a cavity inside the part there?"""
        up = d.dot(self.axis) > 0          # entered at the hi end: the far end is lo
        return (self.reach_lo is not False) if up else (self.reach_hi is not False)

    def best_entry(self, pref):
        cands = self.entries()
        if not cands:
            return None
        pref = unit(pref)
        return max(cands, key=lambda c: c[1].dot(pref))

    def label(self, units="mm"):
        """'Ø5.50 THRU @ (20.0, 10.0, 6.0)' - or in an inch job 'Ø0.217" THRU @ (0.787, 0.394, 0.236) in'."""
        c = self.point(0.5 * (self.t0 + self.t1))
        if units == "inch":
            kind = "THRU" if self.through else 'blind %.3f"' % (self.length / 25.4)
            return 'Ø%.3f" %s @ (%.3f, %.3f, %.3f) in' % (self.diameter / 25.4, kind, c.x / 25.4, c.y / 25.4,
                                                       c.z / 25.4)
        kind = "THRU" if self.through else "blind %.2f" % self.length
        return "Ø%.2f %s @ (%.1f, %.1f, %.1f)" % (self.diameter, kind, c.x, c.y, c.z)


def concave(face):
    """True if a cylindrical face is a hole wall (material outside, air inside)."""
    s = face.Surface
    u0, u1, v0, v1 = face.ParameterRange
    u, v = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    p = face.valueAt(u, v)
    n = face.normalAt(u, v)
    a = unit(s.Axis)
    d = p - vec(s.Center)
    radial = d - a * d.dot(a)
    return n.dot(radial) < 0


def coaxial(c1, a1, c2, a2):
    if abs(abs(a1.dot(a2)) - 1.0) > 1e-6:
        return False
    d = c2 - c1
    off = d - a1 * d.dot(a1)
    return off.Length < LIN_TOL * 10


_INSIDE_CACHE = {}


_RAYS = ((1.0, 0.01234, 0.00731), (0.00917, 1.0, 0.01377), (0.01111, 0.00653, 1.0))


def shape_key(shape):
    """A key for caching per-shape results. Size and face count aren't enough: moving a hole changes neither (that
    once left the drill program on the old position) - so every face's corners go in too (cheap, unlike areas, which
    cost milliseconds a face on an imported thread's helical faces)."""
    bb = shape.BoundBox
    faces = []
    for f in shape.Faces:
        try:
            vs = [v.Point for v in f.Vertexes]
            faces.append((type(f.Surface).__name__, len(vs), round(sum(p.x for p in vs), 3),
                          round(sum(p.y for p in vs), 3), round(sum(p.z for p in vs), 3)))
        except Exception:
            b = f.BoundBox
            faces.append(("?", 0, round(b.XMin + b.XMax, 3), round(b.YMin + b.YMax, 3), round(b.ZMin + b.ZMax, 3)))
    return (len(shape.Faces), round(bb.XMin, 4), round(bb.YMin, 4), round(bb.ZMin, 4),
            round(bb.XMax, 4), round(bb.YMax, 4), round(bb.ZMax, 4), hash(tuple(faces)))
    # (in face order: results name faces - FaceN - so the same solid with its faces numbered another way, a
    # Modify job's worked-out before and the next job's part, must not share them: it handed back the wrong faces)


def inside_test(shape, min_faces=150):
    """A function p -> bool (point strictly in the material, or within ~0.01 mm of its skin)."""
    if len(shape.Faces) < min_faces:
        return lambda p, on=True: shape.isInside(p, 1e-6, on)
    key = shape_key(shape)
    fn = _INSIDE_CACHE.get(key)
    if fn is not None:
        return fn
    try:
        import numpy as np
        pts, tris = shape.tessellate(0.01)
        P = np.array([[v.x, v.y, v.z] for v in pts], dtype=float)
        T = np.array(tris, dtype=int)
        A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
        E1, E2 = B - A, C - A
    except Exception:
        return lambda p, on=True: shape.isInside(p, 1e-6, on)
    rays = [np.array(r) / np.linalg.norm(r) for r in _RAYS]

    def crossings(o, d):
        pv = np.cross(d, E2)
        det = (E1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tv = o - A
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, E1)
        v = (qv * d).sum(1) * inv
        t = (qv * E2).sum(1) * inv
        return int(np.count_nonzero(ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-9)))

    bb = shape.BoundBox

    def fn(p, on=True):
        if not (bb.XMin - 1e-3 <= p.x <= bb.XMax + 1e-3 and bb.YMin - 1e-3 <= p.y <= bb.YMax + 1e-3
                and bb.ZMin - 1e-3 <= p.z <= bb.ZMax + 1e-3):
            return False
        o = np.array([p.x, p.y, p.z])
        votes = sum(crossings(o, d) % 2 for d in rays)
        return votes >= 2

    if len(_INSIDE_CACHE) > 16:
        _INSIDE_CACHE.clear()
    _INSIDE_CACHE[key] = fn
    return fn


_HOLE_CACHE = {}


BORE_RATIO = 0.7           # a coaxial through-bore wider than this share of the outside is the tube's own hollow


def find_holes(shape, min_d=0.0, max_d=1e9):
    """Find round holes in a solid. Returns list of Hole sorted by position.
    Cached per shape: every operation, the panel and the checks ask for the same part's holes."""
    try:
        key = (shape_key(shape), round(min_d, 4), round(max_d, 4))
    except Exception:
        return _find_holes(shape, min_d, max_d)
    got = _HOLE_CACHE.get(key)
    if got is None:
        got = _find_holes(shape, min_d, max_d)
        if len(_HOLE_CACHE) > 32:
            _HOLE_CACHE.clear()
        _HOLE_CACHE[key] = got
    return list(got)


def _split_by_metal(shape, g):
    """Coaxial faces of one radius are one hole - unless solid metal separates them along the axis (a hole
    drilled from each end of a spacer that don't meet): then each run is its own hole. A gap that is air (the
    hole crossing a slot or a window) keeps them together."""
    c, a = g["c"], g["a"]
    runs = []
    for name, pts, span in g["members"]:
        ts = [(q - c).dot(a) for q in pts] or [0.0]
        runs.append([min(ts), max(ts), [name], list(pts), span])
    runs.sort(key=lambda x: x[0])
    out = [runs[0]]
    for r in runs[1:]:
        cur = out[-1]
        gap = r[0] - cur[1]
        solid_between = False
        if gap > 0.05:
            try:
                for k in (0.25, 0.5, 0.75):
                    if shape.isInside(c + a * (cur[1] + k * gap), 1e-4, False):
                        solid_between = True
                        break
            except Exception:
                pass
        if solid_between:
            out.append(r)
        else:
            cur[1] = max(cur[1], r[1])
            cur[2] += r[2]
            cur[3] += r[3]
            cur[4] += r[4]
    return [dict(r=g["r"], c=c, a=a, faces=x[2], pts=x[3], span=x[4]) for x in out]


def _find_holes(shape, min_d=0.0, max_d=1e9):
    groups = []
    for i, f in enumerate(shape.Faces):
        s = f.Surface
        if not isinstance(s, Part.Cylinder):
            continue
        try:
            if not concave(f):
                continue
        except Exception:
            continue
        a = unit(s.Axis)
        c = vec(s.Center)
        r = s.Radius
        u0, u1 = f.ParameterRange[0:2]
        pts = []
        for e in f.Edges:
            try:
                pts.extend(e.discretize(9))
            except Exception:
                pass
        name = "Face%d" % (i + 1)
        member = (name, pts, abs(u1 - u0))
        for g in groups:
            if abs(g["r"] - r) < LIN_TOL and coaxial(g["c"], g["a"], c, a):
                g["members"].append(member)
                break
        else:
            groups.append(dict(r=r, c=c, a=a, members=[member]))
    groups = [x for g in groups for x in _split_by_metal(shape, g)]

    # fillets are partial cylinders -> not holes. But a half-round slot end whose whole circle is
    # empty (a U-slot / keyhole open to the side) is drilled like a hole that breaks out sideways
    open_groups = [g for g in groups if 0.95 * math.pi <= g["span"] <= 1.5 * math.pi and g["pts"]
                   and _circle_void(shape, g)]
    groups = [g for g in groups if g["span"] > 1.5 * math.pi and g["pts"]]

    # the bore of a tube / ring (coaxial with the outside, running its whole length, big) is
    # turned or bought that way - it isn't a drilled hole. Big means a thin wall (BORE_RATIO: catalog tubes are all
    # over 0.8): a thick-walled spacer or bush (Ø8.5 in Ø16) is drilled down its axis from bar
    outers = []
    for f in shape.Faces:
        sf = f.Surface
        if isinstance(sf, Part.Cylinder):
            try:
                if not concave(f):
                    a = unit(sf.Axis)
                    ts = [(q - vec(sf.Center)).dot(a) for e in f.Edges for q in edge_pts(e, 5)]
                    outers.append((vec(sf.Center), a, sf.Radius, max(ts) - min(ts)))
            except Exception:
                pass

    def _is_bore(g):
        ts = [(q - g["c"]).dot(g["a"]) for q in g["pts"]]
        L = max(ts) - min(ts)
        for c, a, R, Lo in outers:
            if R > g["r"] and coaxial(c, a, g["c"], g["a"]) and g["r"] > BORE_RATIO * R and L >= 0.9 * Lo:
                return True
        return False
    groups = [g for g in groups if not _is_bore(g)]

    # countersinks: concave cones (drill-point cones at blind bottoms are filtered out later)
    cones = []
    for f in shape.Faces:
        sf = f.Surface
        if not isinstance(sf, getattr(Part, "Cone", ())):
            continue
        try:
            u0, u1, v0, v1 = f.ParameterRange
            pm = f.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            n = f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            ax = unit(sf.Axis)
            dv = pm - vec(sf.Apex)
            radial = dv - ax * dv.dot(ax)
            if n.dot(radial) >= 0:
                continue
            pts = []
            for e in f.Edges:
                pts.extend(edge_pts(e, 9))
            rmax = max((q - vec(sf.Apex) - ax * (q - vec(sf.Apex)).dot(ax)).Length for q in pts)
            cones.append(dict(apex=vec(sf.Apex), a=ax, rmax=rmax, pts=pts,
                              angle=2 * abs(math.degrees(sf.SemiAngle))))  # (OCC: < 0 if it narrows along its axis)
        except Exception:
            continue

    # merge coaxial stacks (counterbores) -> drill the smallest diameter
    def _range(x, c, a):
        ts = [(q - c).dot(a) for q in x["pts"]] or [0.0]
        return min(ts), max(ts)

    def _joined(st, g):
        """g belongs to this stack: coaxial and not separated from it by solid metal along the axis."""
        c, a = st[0]["c"], st[0]["a"]
        if not coaxial(c, a, g["c"], g["a"]):
            return False
        lo = min(_range(x, c, a)[0] for x in st)
        hi = max(_range(x, c, a)[1] for x in st)
        g0, g1 = _range(g, c, a)
        gap0, gap1 = (hi, g0) if g0 > hi else ((g1, lo) if g1 < lo else (None, None))
        if gap0 is None or gap1 - gap0 <= 0.05:
            return True
        try:
            return not any(shape.isInside(c + a * (gap0 + k * (gap1 - gap0)), 1e-4, False) for k in (0.25, 0.5, 0.75))
        except Exception:
            return True

    stacks = []
    for g in sorted(groups, key=lambda g: g["r"]):
        for st in stacks:
            if _joined(st, g):
                st.append(g)
                break
        else:
            stacks.append([g])

    holes = []
    for st in stacks:
        g = st[0]
        a, c = g["a"], g["c"]
        allpts = [p for x in st for p in x["pts"]]
        ts = [(p - c).dot(a) for p in allpts]
        h = Hole(g["faces"][0], [f for x in st for f in x["faces"]], c, a, g["r"], min(ts), max(ts))
        h.counterbores = sorted(set(round(2 * x["r"], 3) for x in st[1:]))
        h.cbore_info = []
        for x in st[1:]:
            tx = [(q - c).dot(a) for q in x["pts"]]
            h.cbore_info.append((2 * x["r"], min(tx), max(tx)))
        for cn in cones:
            if coaxial(c, a, cn["apex"], cn["a"]) and cn["rmax"] > g["r"] + 1e-3:
                tx = [(q - c).dot(a) for q in cn["pts"]]
                h.csinks.append((2 * cn["rmax"], cn["angle"], min(tx), max(tx)))
            elif coaxial(c, a, cn["apex"], cn["a"]) and cn["rmax"] > 0.5 * g["r"]:
                h.point_bottom = True
        if not (min_d - 1e-6 <= h.diameter <= max_d + 1e-6):
            continue
        h.open_lo = _is_open(shape, h, h.t0, -1)
        h.open_hi = _is_open(shape, h, h.t1, +1)
        h.reach_lo = h.open_lo and _reachable(shape, h, h.t0, -1)
        h.reach_hi = h.open_hi and _reachable(shape, h, h.t1, +1)
        if h.reach_lo or h.reach_hi:
            holes.append(h)

    for g in open_groups:                       # never stacked: drilled on their own
        ts = [(q - g["c"]).dot(g["a"]) for q in g["pts"]]
        h = Hole(g["faces"][0], g["faces"], g["c"], g["a"], g["r"], min(ts), max(ts))
        h.open_side = True
        if not (min_d - 1e-6 <= h.diameter <= max_d + 1e-6):
            continue
        h.open_lo = _is_open(shape, h, h.t0, -1)
        h.open_hi = _is_open(shape, h, h.t1, +1)
        # (a way in too, like any hole: a slot's round end in a tube's far wall opens into the bore, but straight
        # on past that is the near wall - drilled from that side, the drill went through the tube's other side)
        h.reach_lo = h.open_lo and _reachable(shape, h, h.t0, -1)
        h.reach_hi = h.open_hi and _reachable(shape, h, h.t1, +1)
        if h.reach_lo or h.reach_hi:
            holes.append(h)

    _add_threads(shape, holes, min_d, max_d)
    _threaded_steps(holes)
    holes.sort(key=lambda h: (round(h.point(h.t1).z, 2), round(h.point(h.t1).y, 2), round(h.point(h.t1).x, 2)))
    return holes


def _add_threads(shape, holes, min_d, max_d):
    """Modelled threads (an imported STEP's helical faces): measured from a 2D section and put on the hole they're
    in - or, when there's no plain bore left to find (threaded the whole way), as a hole of their own at the minor
    diameter. External threads (a stud) are a die's job: left alone."""
    try:
        threads = TS.find(shape)
    except Exception:
        threads = []
    for th in threads:
        if th["external"]:
            continue
        c, a = th["center"], th["axis"]
        # the bore the thread is in: on its axis, along the same stretch, the size nearest its minor diameter (a
        # smaller hole on past it - a stepped hole - isn't it)
        host, best = None, None
        for h in holes:
            if not (th["minor"] / 2.0 - 0.4 <= h.radius <= th["major"] / 2.0 + 0.05):
                continue
            dc = h.center - c
            if abs(abs(h.axis.dot(a)) - 1.0) > 1e-4 or (dc - a * dc.dot(a)).Length > 0.05:
                continue
            sgn = 1.0 if h.axis.dot(a) > 0 else -1.0
            off = (h.center - c).dot(a)
            lo, hi = sorted((off + sgn * h.t0, off + sgn * h.t1))
            overlap = min(hi, th["t1"]) - max(lo, th["t0"])
            if overlap <= 0.2:
                continue
            score = (abs(h.radius - th["minor"] / 2.0), -overlap)
            if best is None or score < best:
                host, best = h, score
        if host is None:
            h = Hole(th["faces"][0], list(th["faces"]), c, a, th["minor"] / 2.0, th["t0"], th["t1"])
            if not (min_d - 1e-6 <= h.diameter <= max_d + 1e-6):
                continue
            h.open_lo = _is_open(shape, h, h.t0, -1)
            h.open_hi = _is_open(shape, h, h.t1, +1)
            if not (h.open_lo or h.open_hi):
                continue
            holes.append(h)
            host = h
        else:
            host.faces = list(host.faces) + [f for f in th["faces"] if f not in host.faces]
        _merge_coaxial(holes, host)
        sgn = 1.0 if host.axis.dot(a) > 0 else -1.0
        off = (c - host.center).dot(host.axis)
        ta, tb = sorted((off + sgn * th["t0"], off + sgn * th["t1"]))
        host.thread = dict(th, t0=max(ta, host.t0), t1=min(tb, host.t1),
                           profile=sorted((off + sgn * t, r) for t, r in th["profile"]))


def _threaded_steps(holes):
    """A stepped hole with a thread in its wide part (an M8 over an M5) isn't a screw head's counterbore: the hole
    finder records the wide bore as a counterbore of the narrow one. Drop those - counterboring would cut the
    thread."""
    threaded = [h for h in holes if getattr(h, "thread", None)]
    for h in holes:
        if not h.cbore_info:
            continue
        keep = []
        for c in h.cbore_info:
            dia, c0, c1 = c
            th = getattr(h, "thread", None)
            # its own thread sits in that step (an M5 threaded up into a narrower neck): a threaded bore
            hit = bool(th) and abs(dia - th["minor"]) <= 0.2 and min(th["t1"], c1) - max(th["t0"], c0) > 0.2
            for o in ([] if hit else threaded):
                if o is h or abs(abs(o.axis.dot(h.axis)) - 1.0) > 1e-4:
                    continue
                dc = o.center - h.center
                if (dc - h.axis * dc.dot(h.axis)).Length > 0.05 or abs(o.diameter - dia) > 0.15:
                    continue
                sgn = 1.0 if o.axis.dot(h.axis) > 0 else -1.0
                off = (o.center - h.center).dot(h.axis)
                lo, hi = sorted((off + sgn * o.t0, off + sgn * o.t1))
                if min(hi, c1) - max(lo, c0) > 0.2:
                    hit = True
                    break
            if not hit:
                keep.append(c)
        h.cbore_info = keep


THREAD_END_TIE = 0.1      # mm: a thread this close to both ends of a hole runs end to end


def thread_side_vector(h):
    """For a hole with a modelled thread: the way out of the end the thread starts at (a tap goes in there)."""
    th = getattr(h, "thread", None)
    if not th:
        return None
    # each end measured at the bore: a counterbore or countersink over the thread is the way in, not more hole
    lo_end, hi_end = h.t0, h.t1
    for _d, c0, c1 in h.cbore_info:
        if c1 >= h.t1 - 1e-3:
            hi_end = min(hi_end, c0)
        if c0 <= h.t0 + 1e-3:
            lo_end = max(lo_end, c1)
    for _d, _a, c0, c1 in h.csinks:
        if c1 >= h.t1 - 1e-3:
            hi_end = min(hi_end, c0)
        if c0 <= h.t0 + 1e-3:
            lo_end = max(lo_end, c1)
    lo_d = abs(th["t0"] - lo_end)
    hi_d = abs(hi_end - th["t1"])
    hi_ok = h.open_hi and h.reach_hi is not False
    lo_ok = h.open_lo and h.reach_lo is not False
    if hi_ok and lo_ok and abs(hi_d - lo_d) <= THREAD_END_TIE:
        return None          # threaded end to end: no end it starts at - tapped from the side it's drilled from
    if hi_ok and (hi_d <= lo_d or not lo_ok):
        return h.axis
    if lo_ok:
        return h.axis * -1
    return None


def _merge_coaxial(holes, host):
    """A thread over part of a bore splits its round faces: the plain bore on past it comes out as a second hole
    of the same size on the same axis. One hole it is (else the plain part gets tapped too, and drilled twice)."""
    for o in [x for x in holes if x is not host]:
        if abs(abs(o.axis.dot(host.axis)) - 1.0) > 1e-4 or abs(o.radius - host.radius) > 0.06:
            continue
        dc = o.center - host.center
        if (dc - host.axis * dc.dot(host.axis)).Length > 0.05:     # a thread's faces fit its axis to ~0.01
            continue
        sgn = 1.0 if o.axis.dot(host.axis) > 0 else -1.0
        off = (o.center - host.center).dot(host.axis)
        a, b = sorted((off + sgn * o.t0, off + sgn * o.t1))
        if a > host.t1 + 0.1 or b < host.t0 - 0.1:
            continue                                  # a separate hole further along the same axis
        lo_open = o.open_lo if sgn > 0 else o.open_hi
        hi_open = o.open_hi if sgn > 0 else o.open_lo
        if a < host.t0:
            host.t0, host.open_lo = a, lo_open
        if b > host.t1:
            host.t1, host.open_hi = b, hi_open
        host.faces = list(host.faces) + [f for f in o.faces if f not in host.faces]
        host.csinks = list(host.csinks) + [c for c in o.csinks if c not in host.csinks]
        host.cbore_info = list(host.cbore_info) + [c for c in o.cbore_info if c not in host.cbore_info]
        host.point_bottom = host.point_bottom or o.point_bottom
        holes.remove(o)


def _circle_void(shape, g):
    """Is the whole circle of this (partial) cylinder empty along its length?"""
    a, c, r = g["a"], g["c"], g["r"]
    ts = [(q - c).dot(a) for q in g["pts"]]
    u = a.cross(App.Vector(1, 0, 0)) if abs(a.x) < 0.9 else a.cross(App.Vector(0, 1, 0))
    u = unit(u)
    w = a.cross(u)
    ins = inside_test(shape)
    for t in (min(ts) + 0.2 * (max(ts) - min(ts)), 0.5 * (min(ts) + max(ts)), max(ts) - 0.2 * (max(ts) - min(ts))):
        for rr in (0.0, 0.5 * r, 0.85 * r):
            for k in range(8 if rr else 1):
                ang = 2 * math.pi * k / 8.0
                q = c + a * t + u * (rr * math.cos(ang)) + w * (rr * math.sin(ang))
                try:
                    if ins(q, False):
                        return False
                except Exception:
                    return False
    return True


def _is_open(shape, hole, t, sign):
    """Probe along the axis beyond the end; open if every probe point is in air.
    Several probes so a drill-point cone at a blind bottom is not mistaken for air."""
    r = hole.radius
    a = hole.axis
    u = unit(a.cross(App.Vector(1, 0, 0)) if abs(a.x) < 0.9 else a.cross(App.Vector(0, 1, 0)))
    w = a.cross(u)
    ring = [App.Vector(0, 0, 0)] + [(u * math.cos(k * math.pi / 2) + w * math.sin(k * math.pi / 2)) * (0.8 * r)
                                    for k in range(4)]
    # on the axis AND on a ring near the wall: a smaller hole carrying on below (a counterbore's
    # floor, a U-slot's floor) is air on the axis but metal on the ring
    ins = inside_test(shape)
    for dist in (0.3, r, 2.0 * r + 1.0):
        for off in ring:
            p = hole.point(t + sign * dist) + off
            try:
                if ins(p, True):
                    return False
            except Exception:
                return False
    return True


def _reachable(shape, hole, t, sign):
    """An open end is only a way in if a drill can get to it: straight on out along the axis there must be no
    more of the part (a hole that breaks into another hole inside the part opens into it, but past that is solid
    metal - drilling from that side would go through the part). A coaxial hole further along (both flanges of a
    channel) is air on the axis, so that's fine."""
    try:
        start = hole.point(t + sign * 0.3)
        return not [sg for sg in ray_segments(shape, start, hole.axis * sign) if sg[1] - max(sg[0], 0.0) > 0.05]
    except Exception:
        return True


def ray_segments(shape, start, d, maxlen=None):
    """Intervals [lo, hi] (distance from start along d) where the ray is inside shape."""
    d = unit(d)
    if maxlen is None:
        maxlen = shape.BoundBox.DiagonalLength + (start - shape.BoundBox.Center).Length + 10
    segs = []
    failed = False
    try:
        com = shape.common(Part.makeLine(start, start + d * maxlen))
        for e in com.Edges:
            ts = [(v.Point - start).dot(d) for v in e.Vertexes]
            if len(ts) >= 2:
                segs.append((min(ts), max(ts)))
    except Exception:
        failed = True
    # a ray that simply misses is the normal case - only sample when the intersection itself
    # failed, and then coarsely (sampling every 0.2 mm made jig generation crawl)
    if failed and shape.BoundBox.DiagonalLength > 0:
        step = max(0.25, maxlen / 600.0)
        n = int(maxlen / step)
        inside, lo = False, 0.0
        for i in range(n + 1):
            t = i * step
            ins = shape.isInside(start + d * t, 1e-4, True)
            if ins and not inside:
                lo, inside = t, True
            elif not ins and inside:
                segs.append((lo, t))
                inside = False
        if inside:
            segs.append((lo, maxlen))
    segs.sort()
    merged = []
    for lo, hi in segs:
        if merged and lo <= merged[-1][1] + 1e-4:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def first_segment(shape, start, d, max_gap):
    for lo, hi in ray_segments(shape, start, d):
        if hi > 1e-6 and lo <= max_gap:
            return (max(lo, 0.0), hi)
    return None


_STILL = {}


def still_to_drill(h, stock_shape):
    """_still_to_drill, remembered for the same hole and the same stock shape (each operation and jig asks
    again; on a STEP part each answer is up to 21 inside-tests through spline faces)."""
    try:
        c = h.point(0.5 * (h.t0 + h.t1))
        key = (round(c.x, 3), round(c.y, 3), round(c.z, 3), round(h.axis.x, 4), round(h.axis.y, 4),
               round(h.axis.z, 4), round(h.diameter, 3), round(h.t0, 3), round(h.t1, 3),
               len(stock_shape.Faces), len(stock_shape.Edges), _bb_key(stock_shape))
    except Exception:
        return _still_to_drill(h, stock_shape)
    if key not in _STILL:
        if len(_STILL) > 4096:
            _STILL.clear()
        _STILL[key] = _still_to_drill(h, stock_shape)
    return _STILL[key]


def _bb_key(sh):
    """Cheap: the quick box (a wobble only costs a cache miss)."""
    b = sh.BoundBox
    return (round(b.XMin, 3), round(b.YMin, 3), round(b.ZMin, 3), round(b.XMax, 3), round(b.YMax, 3), round(b.ZMax, 3))


def _still_to_drill(h, stock_shape):
    """True if the stock has metal anywhere in this hole's path - i.e. it still has to be drilled.
    (Sampling only the middle gets a hole through both flanges of a channel wrong: the middle is
    the open inside of the channel.)"""
    n = 9
    for i in range(n):
        t = h.t0 + (h.t1 - h.t0) * (0.03 + 0.94 * i / (n - 1.0))
        try:
            if stock_shape.isInside(h.point(t), 1e-4, False):
                return True
        except Exception:
            return True
    # the axis is open: a part you're modifying may have a smaller hole there already (drilled out 6.5 -> 8.5) -
    # its axis is air, but there's still a ring of metal to drill. Near the wall, at a few depths.
    a = unit(h.axis)
    u = unit(a.cross(App.Vector(0, 0, 1)) if abs(a.z) < 0.9 else a.cross(App.Vector(1, 0, 0)))
    w = a.cross(u)
    r = 0.42 * h.diameter
    for f in (0.2, 0.5, 0.8):
        t = h.t0 + (h.t1 - h.t0) * f
        for d in (u, u * -1.0, w, w * -1.0):
            try:
                if stock_shape.isInside(h.point(t) + d * r, 1e-4, False):
                    return True
            except Exception:
                return True
    return False


CONE_OVER = 0.03          # mm: a countersink's plug, this much bigger all round (off the part's own cone)


def _walls_cover(shape, h, gap=0.3):
    """The hole's own round walls (and cones) cover its length end to end - no stretch of air across it.
    Cheap: the walls' edges, measured along the axis."""
    spans = []
    try:
        for nm in h.faces:
            if not nm.startswith("Face"):
                continue
            f = shape.Faces[int(nm[4:]) - 1]
            ts = [(q - h.center).dot(h.axis) for e in f.Edges for q in edge_pts(e, 5)]
            if ts:
                spans.append((min(ts), max(ts)))
    except Exception:
        return False
    if not spans:
        return False
    spans.sort()
    reach = spans[0][0]
    if reach > h.t0 + gap:
        return False
    end = spans[0][1]
    for lo, hi in spans[1:]:
        if lo > end + gap:
            return False
        end = max(end, hi)
    return end >= h.t1 - gap


def metal_spans(shape, h, r):
    """The stretches [(t0, t1)] along a hole where it runs through metal: lines just outside it (r + 0.3, four
    ways round), parallel to its axis, through the part. A hole across both walls of a channel crosses the air
    between them - plugged end to end, the blank got a floating plug in the channel, and Check job read the hole
    as having '0.00 mm of metal between it and the edge'."""
    L = h.t1 - h.t0
    if L <= 1e-6:
        return []
    if _walls_cover(shape, h):
        return [(h.t0, h.t1)]            # the hole's own walls run its whole length: no gap (nearly every hole)
    a = unit(h.axis)
    u = a.cross(App.Vector(0, 0, 1)) if abs(a.z) < 0.9 else a.cross(App.Vector(1, 0, 0))
    u = unit(u)
    w = a.cross(u)
    spans = []
    try:
        for d in (u, u * -1.0, w, w * -1.0):
            start = h.point(h.t0 - 1.0) + d * (r + 0.3)
            for lo, hi in ray_segments(shape, start, a, maxlen=L + 2.0):
                lo, hi = max(h.t0, h.t0 - 1.0 + lo), min(h.t1, h.t0 - 1.0 + hi)
                if hi - lo > 1e-6:
                    spans.append((lo, hi))
    except Exception:
        spans = []
    if not spans:
        return [(h.t0, h.t1)]
    spans.sort()
    out = [list(spans[0])]
    for lo, hi in spans[1:]:
        if lo <= out[-1][1] + 0.3:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    if out[0][0] - h.t0 < 0.3:            # the ends: right to the hole's own ends (no lip left at an entry)
        out[0][0] = h.t0
    if h.t1 - out[-1][1] < 0.3:
        out[-1][1] = h.t1
    return [tuple(s) for s in out]


def fill_holes(shape, holes=None):
    """The blank before drilling: the part with every detected hole filled."""
    holes = find_holes(shape) if holes is None else holes
    plugs = []
    for h in holes:
        if getattr(h, "open_side", False):     # filling a U-slot end would bulge out of the side face
            continue
        r = max([h.radius] + [0.5 * c for c in h.counterbores])
        th = getattr(h, "thread", None)
        if th and not th.get("external"):
            # out to the thread's major diameter: the grooves are filled too (the blank before drilling), and
            # no helical faces are left for every slice and boolean after this to wade through (an imported M8
            # and M6 made Check job ~80 s)
            # ... and a third of a pitch more: FreeCAD's modelled thread starts with a full-depth groove where it meets
            # a countersink, past the major (3.28 on an M6) - 0.6 mm3 'not cut' that no tap makes
            r = max(r, 0.5 * th["major"] + max(0.02, th.get("pitch", 0.0) / 3.0))
        spans = metal_spans(shape, h, r)
        if th and spans:
            # a modelled thread runs on up into a countersink at its end (FreeCAD's does, ~1 mm): the plug goes
            # through the countersink's length too - it stopped where the cone starts, leaving the thread's
            # first turn in the cone 'not cut' (0.6 mm3)
            lo, hi = spans[0][0], spans[-1][1]
            for _dm, _ang, c0, c1 in getattr(h, "csinks", []):
                lo, hi = min(lo, c0, c1), max(hi, c0, c1)
            spans[0] = (lo, spans[0][1])
            spans[-1] = (spans[-1][0], hi)
        for a, b in spans:
            plugs.append(Part.makeCylinder(r, b - a, h.point(a), h.axis))
        for dmax, ang, c0, c1 in getattr(h, "csinks", []):
            try:   # cone plug: wide end at whichever end is further from the hole
                ends = sorted(((c0, abs(c0 - 0.5 * (h.t0 + h.t1))), (c1, abs(c1 - 0.5 * (h.t0 + h.t1)))),
                              key=lambda e: e[1])
                narrow, wide = ends[0][0], ends[1][0]
                dirn = h.axis if wide > narrow else -vec(h.axis)
                # CONE_OVER bigger all round: a plug lying exactly on the part's own cone (and on the
                # countersink's, in the leftover check) left OCC a sliver - 0.7 mm3 'not cut' round a modelled
                # thread under a countersink
                plugs.append(Part.makeCone(h.radius + CONE_OVER, dmax / 2 + CONE_OVER, abs(wide - narrow),
                                           h.point(narrow), dirn))
            except Exception:
                pass
    if not plugs:
        return shape.copy()
    try:
        return tidy(shape.fuse(plugs))
    except Exception:
        return shape.fuse(plugs)


def _outer_entry(h, d, e_part):
    """The point where hole h, entered along -d, opens onto the part's surface (its outermost step's end)."""
    a = unit(h.axis)
    ts = [h.t0, h.t1] + [x for c in (h.csinks or []) for x in (c[2], c[3])] + \
        [x for c in (h.cbore_info or []) for x in (c[1], c[2])]
    t = max(ts) if d.dot(a) > 0 else min(ts)
    p = h.point(t)
    # only if that's really out along d from the plain hole's end (not the far side)
    return p if (p - e_part).dot(d) > -1e-6 else e_part


def hole_step(h, stock_shape, D):
    """Where a hole is entered from direction D and how deep to drill it in the stock.
    Returns (entry, outward dir, depth, through, already_exists) or None if not reachable."""
    ent = h.best_entry(D)
    if ent is None:
        return None
    e_part, d, bottom = ent
    try:
        if not still_to_drill(h, stock_shape):
            # already there (a part you're modifying): enter where the hole meets the part's surface - out past
            # its countersinks / counterbores, which may be what's still to cut (the plain hole's own end is
            # the bottom of a new countersink: sinking it from there went 4 mm into the part)
            return _outer_entry(h, d, e_part), d, h.length, h.through, True
    except Exception:
        pass
    # the drill enters at the OUTERMOST stock surface on its line and goes through every bit of
    # stock on the way (a hole through both flanges of a channel crosses the air between them)
    out = [s_ for s_ in ray_segments(stock_shape, bottom + d * 1e-3, d) if s_[1] > 1e-6]
    if out:
        far = max(s_[1] for s_ in out)
        entry, depth = bottom + d * (1e-3 + far), far
    else:
        entry, depth = e_part, h.length
    if h.through and not h.far_reachable(d):
        # it breaks into a hole / cavity inside the part: drill until the full diameter is through, no further
        # (the stock is solid on past it, but the part isn't)
        return entry, d, depth + 0.5 * h.diameter / math.tan(math.radians(59.0)) + 0.5, True, False
    if h.through:
        back = [s_ for s_ in ray_segments(stock_shape, bottom - d * 1e-3, -d) if s_[1] > 1e-6]
        first_back = first_segment(stock_shape, bottom - d * 1e-3, -d, 0.05)
        if first_back:
            depth += first_back[1]
        elif back and not out:
            depth += max(s_[1] for s_ in back)
    return entry, d, depth, h.through, False


# preferred order when holes could be drilled from several sides
AXES = [((0, 0, 1), "+Z (Top)"), ((0, -1, 0), "-Y (Front)"), ((1, 0, 0), "+X (Right)"),
        ((-1, 0, 0), "-X (Left)"), ((0, 1, 0), "+Y (Back)"), ((0, 0, -1), "-Z (Bottom)")]


def plan_setups(holes, tol_deg=5.0):
    """Group holes into as few drilling directions as possible.
    Returns list of (direction Vector, axis name or None, [hole keys])."""
    cos_t = math.cos(math.radians(tol_deg))
    cands = []
    for v, name in AXES:
        cands.append((App.Vector(*v), name))
    for h in holes:
        for _, d, _ in h.entries():
            if not any(c[0].dot(d) > cos_t for c in cands):
                cands.append((vec(d), None))
    left = list(holes)
    plan = []
    while left:
        best, best_hits = None, []
        for c, name in cands:   # ties go to the earlier (preferred) direction
            hits = [h for h in left if any(d.dot(c) > cos_t for _, d, _ in h.entries())]
            if len(hits) > len(best_hits):
                best, best_hits = (c, name), hits
        if not best_hits:
            break
        plan.append((best[0], best[1], [h.key for h in best_hits]))
        left = [h for h in left if h not in best_hits]
    return plan


def edge_wall(model, h, filled=None):
    """How much metal is left between a hole and the outside of the part (holes filled, so it's the edge that
    counts): across the hole - in slices square to its axis along its length - the distance from the axis to the
    part's outline, minus the radius."""
    import Part
    filled = filled if filled is not None else fill_holes(model)
    a, b = h.t0, h.t1
    if b - a < 0.2:
        return None
    best = None
    for k in range(5):
        t = a + 0.1 + (b - a - 0.2) * (k + 0.5) / 5.0
        p = h.point(t)
        try:
            wires = filled.slice(h.axis, h.axis.dot(p))
        except Exception:
            continue
        for w in wires:
            try:
                d = w.distToShape(Part.Vertex(p))[0]
            except Exception:
                continue
            best = d if best is None else min(best, d)
    return None if best is None else best - h.radius
