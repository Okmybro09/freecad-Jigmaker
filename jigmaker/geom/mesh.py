"""Turn an STL / mesh into a solid Jig Maker can program.

A mesh is only triangles: flat faces are easy to merge back, but every hole is a fan of thin
facets, so no hole can be found or drilled. This module
  1. sews the triangles into a solid and merges coplanar facets (refine),
  2. finds round features along X, Y and Z by slicing the solid and fitting circles to the
     faceted outlines (holes, slot ends, pocket ends),
  3. rebuilds each concave one as a true cylinder (cut with the circle through the facet corners),
so Jig Maker sees real holes with real diameters.
"""
import math

import FreeCAD as App
import Part
from .bbox import tight as _tbb  # noqa: E402
from .base import tidy

AXES = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))


# ------------------------------------------------------------------ loading

def load_mesh_shape(path, tol=0.05):
    """STL / OBJ / ... file -> refined Part solid (flat faces merged, holes still faceted)."""
    try:
        import Mesh                                    # inside FreeCAD
        m = Mesh.Mesh(path)
        return solid_from_mesh(m, tol)
    except ImportError:
        return _load_with_occ(path)                    # test harness without FreeCAD


def solid_from_mesh(mesh, tol=0.05):
    """A FreeCAD Mesh.Mesh (or Mesh::Feature's Mesh) -> refined solid."""
    sh = Part.Shape()
    sh.makeShapeFromMesh(mesh.Topology, tol)
    try:
        so = Part.Solid(Part.Shell(sh.Faces))
    except Exception:
        so = Part.makeSolid(sh)
    if so.Volume < 0:
        so.reverse()
    return tidy(so)


def _load_with_occ(path):
    from OCP.StlAPI import StlAPI_Reader
    from OCP.TopoDS import TopoDS_Shape, TopoDS
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.BRepLib import BRepLib
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    sh = TopoDS_Shape()
    StlAPI_Reader().Read(sh, path)
    sew = BRepBuilderAPI_Sewing(1e-3)
    sew.Add(sh)
    sew.Perform()
    ex = TopExp_Explorer(sew.SewedShape(), TopAbs_SHELL)
    so = BRepBuilderAPI_MakeSolid(TopoDS.Shell(ex.Current())).Solid()
    BRepLib.OrientClosedSolid_s(so)
    u = ShapeUpgrade_UnifySameDomain(so, True, True, True)
    u.Build()
    return Part._wrap(u.Shape())


# ------------------------------------------------------------------ circle fitting

def _fit_circle(pts):
    """Least-squares circle through 2D points: (cx, cy, r, rms)."""
    n = len(pts)
    sx = sy = sxx = syy = sxy = sxz = syz = sz = 0.0
    for x, y in pts:
        z = x * x + y * y
        sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y
        sxz += x * z; syz += y * z; sz += z
    # solve [sxx sxy sx; sxy syy sy; sx sy n] [a b c] = [sxz syz sz]   (x^2+y^2 = a x + b y + c)
    A = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, float(n)]]
    B = [sxz, syz, sz]
    try:
        sol = _solve3(A, B)
    except ZeroDivisionError:
        return None
    a, b, c = sol
    cx, cy = a / 2.0, b / 2.0
    r2 = c + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    rms = math.sqrt(sum((math.hypot(x - cx, y - cy) - r) ** 2 for x, y in pts) / n)
    return cx, cy, r, rms


def _solve3(A, B):
    M = [row[:] + [b] for row, b in zip(A, B)]
    for i in range(3):
        p = max(range(i, 3), key=lambda k: abs(M[k][i]))
        if abs(M[p][i]) < 1e-12:
            raise ZeroDivisionError
        M[i], M[p] = M[p], M[i]
        for k in range(3):
            if k != i:
                f = M[k][i] / M[i][i]
                M[k] = [a - f * b for a, b in zip(M[k], M[i])]
    return [M[i][3] / M[i][i] for i in range(3)]


def _ordered_loop(wire):
    """Corner points of a sliced polygon wire, in order."""
    segs = []
    for e in wire.Edges:
        vs = e.Vertexes
        if len(vs) == 2:
            segs.append((vs[0].Point, vs[1].Point))
    if not segs:
        return []
    key = lambda p: (round(p.x, 5), round(p.y, 5), round(p.z, 5))
    nbr = {}
    for a, b in segs:
        nbr.setdefault(key(a), []).append(b)
        nbr.setdefault(key(b), []).append(a)
    start = segs[0][0]
    loop, prev, cur = [start], None, start
    for _ in range(len(segs) + 2):
        nxt = [q for q in nbr.get(key(cur), []) if prev is None or key(q) != key(prev)]
        if not nxt:
            break
        prev, cur = cur, nxt[0]
        if key(cur) == key(start):
            break
        loop.append(cur)
    return loop


def _arcs(pts2, min_pts=4, max_turn=35.0):
    """Runs of polygon corners that bend gently the same way: facetted arcs. -> [(points, closed)]."""
    n = len(pts2)
    if n < min_pts:
        return []
    turn = []
    for i in range(n):
        ax, ay = pts2[i - 1]; bx, by = pts2[i]; cx, cy = pts2[(i + 1) % n]
        a1 = math.atan2(by - ay, bx - ax); a2 = math.atan2(cy - by, cx - bx)
        d = math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)
        turn.append(d)
    gentle = [0.5 < abs(t) <= max_turn for t in turn]
    if all(gentle) and all((t > 0) == (turn[0] > 0) for t in turn):
        return [(list(pts2), True)]
    out = []
    i0 = next((i for i in range(n) if not gentle[i]), None)
    if i0 is None:
        return [(list(pts2), True)]
    # a run = the gently-turning corners only (the tangent points where an arc meets a straight
    # wall turn gently too, so they're in; the far ends of the straight walls are not)
    run, sign = [], 0
    for k in range(1, n + 1):
        i = (i0 + k) % n
        s = 1 if turn[i] > 0 else -1
        if gentle[i] and (not run or s == sign):
            if not run:
                sign = s
            run.append(pts2[i])
        else:
            if len(run) >= min_pts:
                out.append((run, False))
            run, sign = ([pts2[i]], s) if gentle[i] else ([], 0)
    if len(run) >= min_pts:
        out.append((run, False))
    return out


# ------------------------------------------------------------------ recognition

def recognize(shape, step=None):
    """Round features along X, Y and Z. -> list of dicts:
    axis (0/1/2), center (App.Vector on the axis line), r, lo, hi (along the axis), span (radians),
    concave (True: a hole / slot end; False: a rounded outside corner)."""
    bb = _tbb(shape)
    lims = ((bb.XMin, bb.XMax), (bb.YMin, bb.YMax), (bb.ZMin, bb.ZMax))
    verts = [v.Point for v in shape.Vertexes]
    found = []
    for a in range(3):
        lo, hi = lims[a]
        if hi - lo < 0.5:
            continue
        o = [i for i in range(3) if i != a]
        st = step or max(0.4, (hi - lo) / 90.0)
        t = lo + 0.5 * st
        while t < hi:
            try:
                wires = shape.slice(AXES[a], t)
            except Exception:
                wires = []
            for w in wires:
                loop = _ordered_loop(w)
                if len(loop) < 4:
                    continue
                pts2 = [((p.x, p.y, p.z)[o[0]], (p.x, p.y, p.z)[o[1]]) for p in loop]
                for run, closed in _arcs(pts2):
                    fit = _fit_circle(run)
                    if fit is None:
                        continue
                    cx, cy, r, rms = fit
                    if r < 0.3 or r > 200 or rms > 0.01 * r + 0.004:
                        continue
                    if closed:
                        span = 2 * math.pi
                    else:
                        angs = sorted(math.atan2(y - cy, x - cx) for x, y in run)
                        gaps = [b - a_ for a_, b in zip(angs, angs[1:])] + [angs[0] + 2 * math.pi - angs[-1]]
                        span = 2 * math.pi - max(gaps)
                    found.append((a, cx, cy, r, span, t))
            t += st
    # cluster across slices
    groups = []
    for a, cx, cy, r, span, t in found:
        for g in groups:
            if g["axis"] == a and abs(g["cx"] - cx) < 0.03 and abs(g["cy"] - cy) < 0.03 and abs(g["r"] - r) < 0.03:
                g["n"] += 1
                g["span"] = max(g["span"], span)
                break
        else:
            groups.append(dict(axis=a, cx=cx, cy=cy, r=r, span=span, n=1))
    feats = []
    for g in groups:
        # a real round feature shows up in more than one slice and turns a fair way round;
        # free-form curves (a lip, a spline) fit a different circle at every slice - skip them
        if g["n"] < 2 or g["span"] < math.radians(100):
            continue
        a = g["axis"]
        o = [i for i in range(3) if i != a]
        # exact extent and radius from the mesh corners that lie on this circle
        on = []
        for p in verts:
            c = (p.x, p.y, p.z)
            d = math.hypot(c[o[0]] - g["cx"], c[o[1]] - g["cy"])
            if abs(d - g["r"]) < 0.02 * g["r"] + 0.01:
                on.append((c[a], d))
        if len(on) < 4:
            continue
        lo = min(z for z, _ in on)
        hi = max(z for z, _ in on)
        ds = sorted(d for _, d in on)
        r_v = ds[len(ds) // 2]                         # facet corners sit on the true circle
        cen = [0.0, 0.0, 0.0]
        cen[o[0]], cen[o[1]], cen[a] = g["cx"], g["cy"], 0.5 * (lo + hi)
        cen = App.Vector(*cen)
        concave = not shape.isInside(cen, 1e-6, True)
        feats.append(dict(axis=a, center=cen, r=r_v, lo=lo, hi=hi, span=g["span"], concave=concave,
                          slices=g["n"]))
    return feats


def _disk_is_void(shape, f):
    """Is the whole disk of this circle empty along its length? (Then cutting the full cylinder
    only replaces facets - it can't eat into the part.)"""
    a = f["axis"]
    o = [i for i in range(3) if i != a]
    for z in (f["lo"] + 0.15 * (f["hi"] - f["lo"]), 0.5 * (f["lo"] + f["hi"]), f["hi"] - 0.15 * (f["hi"] - f["lo"])):
        for rr in (0.0, 0.45 * f["r"], 0.85 * f["r"]):
            for k in range(8 if rr else 1):
                ang = 2 * math.pi * k / 8.0
                c = [0.0, 0.0, 0.0]
                c[a] = z
                c[o[0]] = (f["center"].x, f["center"].y, f["center"].z)[o[0]] + rr * math.cos(ang)
                c[o[1]] = (f["center"].x, f["center"].y, f["center"].z)[o[1]] + rr * math.sin(ang)
                if shape.isInside(App.Vector(*c), 1e-6, False):
                    return False
    return True


def rebuild_cylinders(shape, feats=None):
    """Replace facetted holes / slot ends with true cylinders. Returns (solid, report lines)."""
    feats = recognize(shape) if feats is None else feats
    report, tools = [], []
    for f in feats:
        if not f["concave"] or f["hi"] - f["lo"] < 0.2:
            continue
        if f["span"] < 1.9 * math.pi and (f["span"] < math.radians(150) or not _disk_is_void(shape, f)):
            continue
        a = f["axis"]
        base = App.Vector(f["center"])
        setattr(base, "xyz"[a], f["lo"])
        tools.append(Part.makeCylinder(f["r"] + 1e-4, f["hi"] - f["lo"], base, AXES[a]))
        kind = "hole" if f["span"] >= 1.9 * math.pi else "slot / pocket end"
        report.append("%s Ø%.3f mm along %s, %.2f mm long" % (kind, 2 * f["r"], "XYZ"[a], f["hi"] - f["lo"]))
    out = shape
    for t in tools:
        try:
            out = out.cut(t)
        except Exception:
            continue
    try:
        out = tidy(out)
    except Exception:
        pass
    if out.Solids:
        out = out.Solids[0] if len(out.Solids) == 1 else max(out.Solids, key=lambda s: s.Volume)
    return out, report


CAD_EXT = (".step", ".stp", ".iges", ".igs", ".brep", ".brp")


def load_cad_shape(path):
    """A STEP / IGES / BREP file -> its biggest solid (exact geometry: nothing to rebuild)."""
    import Part
    sh = Part.read(path)
    sols = sh.Solids
    if not sols:
        try:
            sols = [Part.Solid(Part.Shell(sh.Faces))]
        except Exception:
            raise ValueError("No solid in %s" % path)
    return max(sols, key=lambda x: x.Volume)


def part_from_file(path):
    """Any part file -> (solid, report). CAD files come in exact; meshes get their round features rebuilt."""
    import os
    if os.path.splitext(path)[1].lower() in CAD_EXT:
        so = load_cad_shape(path)
        return so, ["%d faces, exact geometry (no rebuilding needed)" % len(so.Faces)]
    return part_from_mesh_file(path)


def part_from_mesh_file(path):
    """The whole import: file -> (clean solid, report)."""
    so = load_mesh_shape(path)
    clean, rep = rebuild_cylinders(so)
    return clean, ["%d faces after merging flats" % len(so.Faces)] + rep
