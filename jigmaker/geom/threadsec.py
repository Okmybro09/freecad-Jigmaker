"""Modelled threads in imported parts (a STEP's helical faces): find them, take a 2D section through the thread's
axis and measure it - pitch, major and minor diameter - so the hole can be matched to a tap.

A STEP file has no "threaded hole" feature, only the surfaces. A modelled thread shows up as faces that aren't
planes, cylinders or cones, wound round an axis. Sliced by a plane through that axis, the thread is a zigzag on
each side of the hole: its peaks are the major diameter (where the tap cuts to), its valleys the minor diameter
(the crests left in the metal), and the zigzag repeats once per pitch."""
import math

import FreeCAD as App
import Part

from .base import vec, unit
from .bbox import tight as _tbb  # noqa: E402

# surfaces that are never a thread (a fillet's torus, a ball end...)
_ROUND = ("Plane", "Cylinder", "Cone", "Sphere", "Toroid", "SurfaceOfRevolution")
AXES = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))
MAX_DEPTH = 0.45          # thread depth / radius: deeper than this isn't a thread
MIN_TURNS = 1.5           # a modelled thread shorter than this can't be measured


def _round_surface(s):
    return any(isinstance(s, getattr(Part, n)) for n in _ROUND if hasattr(Part, n))


def _mesh(f):
    """(points, triangles as point triples) of a face, finely: the section is cut through these."""
    try:
        pts, tris = f.tessellate(0.02)
        pts = [vec(p) for p in pts]
        return pts, [(pts[i], pts[j], pts[k]) for i, j, k in tris]
    except Exception:
        return [], []


def _clusters(shape):
    """Groups of touching non-round faces: [(face names, points)]."""
    cand = []
    for i, f in enumerate(shape.Faces):
        try:
            if _round_surface(f.Surface):
                continue
            bb = _tbb(f)
            cand.append(("Face%d" % (i + 1), f, (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)))
        except Exception:
            continue
    if not cand:
        return []
    parent = list(range(len(cand)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    g = 0.2
    for i in range(len(cand)):
        a = cand[i][2]
        for j in range(i + 1, len(cand)):
            b = cand[j][2]
            if all(a[k] - g <= b[k + 3] and b[k] - g <= a[k + 3] for k in range(3)):
                parent[root(i)] = root(j)
    groups = {}
    for i, c in enumerate(cand):
        groups.setdefault(root(i), []).append(c)
    out = []
    for cs in groups.values():
        pts, tris = [], []
        for _n, f, _b in cs:
            p_, t_ = _mesh(f)
            pts += p_
            tris += t_
        out.append(([n for n, _f, _b in cs], pts, tris))
    return out


def _perp(a):
    u = App.Vector(1, 0, 0) if abs(a.x) < 0.9 else App.Vector(0, 1, 0)
    u = u - a * u.dot(a)
    return unit(u)


def _circle(xy):
    """Least-squares circle through 2D points: (cx, cy, r)."""
    n = float(len(xy))
    sx = sum(x for x, _ in xy); sy = sum(y for _, y in xy)
    sxx = sum(x * x for x, _ in xy); syy = sum(y * y for _, y in xy); sxy = sum(x * y for x, y in xy)
    sz = [x * x + y * y for x, y in xy]
    szx = sum(z * x for z, (x, _) in zip(sz, xy)); szy = sum(z * y for z, (_, y) in zip(sz, xy)); szz = sum(sz)
    # x^2 + y^2 + D x + E y + F = 0
    M = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, n]]
    rhs = [-szx, -szy, -szz]

    def det(m):
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    d0 = det(M)
    if abs(d0) < 1e-12:
        return None
    sol = []
    for k in range(3):
        mk = [row[:] for row in M]
        for r in range(3):
            mk[r][k] = rhs[r]
        sol.append(det(mk) / d0)
    D, E, F = sol
    cx, cy = -D / 2.0, -E / 2.0
    r2 = cx * cx + cy * cy - F
    return (cx, cy, math.sqrt(r2)) if r2 > 0 else None


def _fit(pts):
    """The axis (one of X / Y / Z) the points wind round: (centre on that axis at 0, axis, r min, r max, t min,
    t max), or None."""
    best = None
    for a in AXES:
        u = _perp(a)
        w = a.cross(u)
        xy = [(p.dot(u), p.dot(w)) for p in pts]
        c = _circle(xy)
        if c is None:
            continue
        cx, cy, r = c
        ds = [math.hypot(x - cx, y - cy) for x, y in xy]
        lo, hi = min(ds), max(ds)
        if r <= 0.2 or hi - lo > MAX_DEPTH * hi:
            continue
        bins = {int((math.degrees(math.atan2(y - cy, x - cx)) + 180.0) // 30) % 12 for x, y in xy}
        if len(bins) < 11:                      # not wound all the way round
            continue
        score = (hi - lo) / hi
        if best is None or score < best[0]:
            ts = [p.dot(a) for p in pts]
            best = (score, u * cx + w * cy, a, lo, hi, min(ts), max(ts))
    return best[1:] if best else None


def _crossings(prof, mid):
    up, down = [], []
    for (t0, s0), (t1, s1) in zip(prof, prof[1:]):
        if t1 - t0 <= 1e-9:
            continue
        if s0 < mid <= s1:
            up.append(t0 + (mid - s0) * (t1 - t0) / (s1 - s0))
        elif s0 >= mid > s1:
            down.append(t0 + (mid - s0) * (t1 - t0) / (s1 - s0))
    return up, down


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2]))


def section(tris, c, a, r_lo, r_hi, t_lo, t_hi):
    """The 2D section through the axis, cut through the thread faces' fine mesh (an exact plane section of helical
    faces takes OCC seconds): {"plus": [(t, s)], "minus": [(t, s)]} - s the distance from the axis of the metal's
    edge on each side, t along the axis. Only the thread's band is kept."""
    u = _perp(a)
    n = unit(a.cross(u))
    k0 = c.dot(n)
    sides = {"plus": [], "minus": []}
    band = 0.15 + 0.1 * (r_hi - r_lo)

    def keep(p):
        d = p - c
        t, s = d.dot(a), d.dot(u)
        if t_lo - 1e-6 <= t <= t_hi + 1e-6 and r_lo - band <= abs(s) <= r_hi + band:
            sides["plus" if s > 0 else "minus"].append((t, abs(s)))
    for tri in tris:
        ds = [p.dot(n) - k0 for p in tri]
        if min(ds) > 0 or max(ds) < 0:
            continue
        for i in range(3):
            p, q = tri[i], tri[(i + 1) % 3]
            dp, dq = ds[i], ds[(i + 1) % 3]
            if (dp < 0) != (dq < 0) and dp != dq:
                keep(p + (q - p) * (dp / (dp - dq)))
            elif dp == 0:
                keep(p)
    for k in sides:
        sides[k] = sorted(set((round(t, 5), round(s, 5)) for t, s in sides[k]))
    return sides


def measure(shape, names, pts, tris):
    """One modelled thread from its faces: dict(center, axis, major, minor, pitch, t0, t1, faces, profile,
    external) or None if it isn't one."""
    fit = _fit(pts)
    if fit is None:
        return None
    c, a, lo, hi, t0, t1 = fit
    external = False
    try:
        external = shape.isInside(c + a * (0.5 * (t0 + t1)), 1e-4, False)
    except Exception:
        pass
    try:
        sides = section(tris, c, a, lo, hi, t0, t1)
    except Exception:
        sides = {"plus": [], "minus": []}
    pitches = []
    for prof in sides.values():
        if len(prof) < 8:
            continue
        ss = [s for _t, s in prof]
        mn, mx = min(ss), max(ss)
        if mx - mn < 0.05:
            continue
        up, down = _crossings(prof, 0.5 * (mn + mx))
        for cr in (up, down):
            pitches += [b - a_ for a_, b in zip(cr, cr[1:]) if b - a_ > 0.1]
    pitch = _median(pitches)
    major, minor = 2 * hi, 2 * lo
    if pitch is not None:
        if (t1 - t0) < MIN_TURNS * pitch:
            pitch = None
        else:
            # peaks / valleys one pitch at a time, away from the ends (the faces the thread breaks out of, a blind
            # hole's floor): the median of each is the major / minor diameter
            tops, bottoms = [], []
            w0 = t0 + 0.25 * pitch
            while w0 + pitch <= t1 - 0.25 * pitch + 1e-9:
                for prof in sides.values():
                    ss = [s for t, s in prof if w0 <= t <= w0 + pitch]
                    if len(ss) >= 4:
                        tops.append(max(ss))
                        bottoms.append(min(ss))
                w0 += pitch
            if tops:
                major, minor = 2 * _median(tops), 2 * _median(bottoms)
    return dict(center=c, axis=a, major=major, minor=minor, pitch=pitch, t0=t0, t1=t1, faces=names,
                profile=sides["plus"], external=external)


def find(shape):
    """Every modelled thread in the shape (internal and external), each measured from its 2D section."""
    out = []
    for names, pts, tris in _clusters(shape):
        if len(pts) < 30:
            continue
        try:
            th = measure(shape, names, pts, tris)
        except Exception:
            th = None
        if th is not None:
            out.append(th)
    return out


def zone(h, grow=0.02):
    """The solid round a hole's modelled thread out to its major diameter: what the tap (and its drill) work in."""
    th = h.thread
    return Part.makeCylinder(th["major"] / 2.0 + grow, th["t1"] - th["t0"], h.point(th["t0"]), h.axis)
