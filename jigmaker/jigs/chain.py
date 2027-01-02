"""Chain drilling: rows of holes round an outline or window and grids in pockets, to rough out waste
with only a drill press (break the webs, file to the line)."""
import math

import FreeCAD as App
import Part

from ..geom.base import Z, dist2d, fuse2d, offset2d, section_faces, setup_frame, unit, xform, z_levels
from ..geom.holes import fill_holes, ray_segments
from ..shop import drills as DR
from .steps import DrillOp, Feature, pick_drill
from ..geom.bbox import tight as _tbb  # noqa: E402


def chain_ops(model_shape, stock_shape, direction, p, region=None):
    """Drill points that rough out the part's outline and pockets from the stock:
    a chain of holes just outside every profile (webs are then broken and the edge
    filed to the line), plus a grid of holes inside blind pockets.
    region: only rough out this bit of waste (the pockets / steps the user picked)."""
    if region is not None:
        return chain_region(model_shape, stock_shape, direction, p, region)
    D = unit(direction)
    frame = setup_frame(D, stock_shape)
    back = frame.inverse()
    S = xform(stock_shape, frame)
    M = xform(fill_holes(model_shape), frame)
    R = S.cut(M)                              # waste material
    if R.Volume < 1e-3:
        return []
    d = DR.snap(p["ChainDiameter"], p.get("DrillSet", ""), "Nearest", p.get("MyDrills", ""))[1]
    r = 0.5 * d
    allow = p["FinishAllowance"]
    pitch = d + p["ChainWeb"]
    sbb, mbb = _tbb(S), _tbb(M)
    gdir = back.Rotation.multVec(Z)           # outward direction, global

    # profiles: footprint of the whole part + the top section (shows pockets)
    secs = [f for z in z_levels(M, mbb.ZMin, mbb.ZMax, 12) for f in section_faces(M, z)]
    foot = fuse2d(secs)
    top = fuse2d(section_faces(M, mbb.ZMax - 1e-3))
    wires, pocket_loops = [], []
    for region, is_top in ((foot, False), (top, True)):
        if region is None:
            continue
        for f in region.Faces:
            try:
                off = offset2d(f, r + allow, 0)
            except Exception:
                continue
            for of in off.Faces:
                wires.append(of.OuterWire)
                for w in of.Wires:
                    if not w.isSame(of.OuterWire):
                        wires.append(w)
                        if is_top:
                            pocket_loops.append(w)

    def probe(x, y):
        """(entry z, depth) of waste below (x, y), or None."""
        start = App.Vector(x, y, sbb.ZMax + 1.0)
        segs = ray_segments(R, start, -Z)
        if not segs:
            return None
        lo, hi = segs[0]
        if hi - lo < 0.2:
            return None
        return sbb.ZMax + 1.0 - lo, hi - lo

    pts = []      # (x, y, kind, pass)

    def add(x, y, kind, ps):
        for q in pts:
            if (q[0] - x) ** 2 + (q[1] - y) ** 2 < (0.6 * pitch) ** 2:
                return
        pts.append((x, y, kind, ps))

    def centre_line(w):
        """A narrow straight slot: its chain loop is a thin racetrack - one row of holes down the middle (end to
        end, a pitch apart) instead of two rows hugging its sides. None if the loop isn't one."""
        try:
            fb = _tbb(Part.Face(w))
        except Exception:
            return None
        long_x = fb.XLength >= fb.YLength
        L, wd = (fb.XLength, fb.YLength) if long_x else (fb.YLength, fb.XLength)
        if wd > 0.5 * pitch or L < pitch:
            return None
        n = max(1, int(round(L / pitch)))
        cx, cy = 0.5 * (fb.XMin + fb.XMax), 0.5 * (fb.YMin + fb.YMax)
        out = []
        for k in range(n + 1):
            t = -0.5 * L + L * k / n
            out.append(App.Vector(cx + t, cy, 0) if long_x else App.Vector(cx, cy + t, 0))
        return out

    for w in wires:
        line = centre_line(w) if w.isClosed() else None
        if line:
            for i, q in enumerate(line):
                add(q.x, q.y, "CHAIN", "A" if i % 2 == 0 else "B")
            continue
        try:
            n = max(2, int(math.ceil(w.Length / pitch)))
            if w.isClosed() and n % 2:
                n += 1            # even count so A/B alternate all the way round
            ds = w.discretize(Number=n + 1 if w.isClosed() else n)
        except Exception:
            continue
        if w.isClosed() and len(ds) > 1:
            ds = ds[:-1]
        for i, q in enumerate(ds):
            add(q.x, q.y, "CHAIN", "A" if i % 2 == 0 else "B")

    if p.get("ClearPockets", True):
        step = pitch * 1.05
        for w in pocket_loops:
            try:
                inner = offset2d(Part.Face(w), -0.9 * pitch, 0)
            except Exception:
                continue
            for f in inner.Faces:
                bb = _tbb(f)
                # square grid, checkerboard A/B: same-jig neighbours are a diagonal apart
                row, y = 0, bb.YMin
                while y <= bb.YMax + 1e-6:
                    col, x = 0, bb.XMin
                    while x <= bb.XMax + 1e-6:
                        if f.isInside(App.Vector(x, y, _tbb(f).ZMin), 1e-6, True):
                            add(x, y, "CLEAR", "A" if (row + col) % 2 == 0 else "B")
                        x += step
                        col += 1
                    y += step
                    row += 1

    def part_top_near(x, y, rad):
        """Highest point of the part under a ring round (x, y) - an island or a wall the drill would clip."""
        best = None
        for k in range(8):
            a = k * math.pi / 4
            segs = ray_segments(M, App.Vector(x + rad * math.cos(a), y + rad * math.sin(a), sbb.ZMax + 1.0), -Z)
            if segs:
                zt = sbb.ZMax + 1.0 - segs[0][0]
                best = zt if best is None else max(best, zt)
        return best

    tip = 0.5 * d / math.tan(math.radians(59.0))
    ops = []
    for x, y, kind, ps in pts:
        res = probe(x, y)
        if res is None:
            continue
        ze, depth = res
        through = ze - depth <= sbb.ZMin + 1e-3
        if kind == "CLEAR" and through:
            continue                      # windows: the chain frees the slug
        if not through:
            floor = ze - depth
            pt = part_top_near(x, y, r + 0.4 * allow) if kind == "CLEAR" else None
            if pt is not None and pt > floor + 0.05:
                continue                  # the drill would clip an island / wall of the part beside it
            depth -= tip                  # a blind pocket: the drill's point stops at the floor
            if depth < 0.5:
                continue
        op = DrillOp(Feature(kind, d), back.multVec(App.Vector(x, y, ze)), gdir, depth, through, d)
        op.kind, op.pass_ = kind, ps
        pick_drill(op, d, p, kind)
        ops.append(op)
    return ops


def chain_region(model_shape, stock_shape, direction, p, region):
    """A grid of holes over the chosen waste, each drilled as deep as the waste goes there, kept
    clear of the part by the finish allowance (a ring of rays round each hole checks every side).
    Checkerboard A/B so neighbours on one jig are a diagonal apart."""
    D = unit(direction)
    frame = setup_frame(D, stock_shape)
    back = frame.inverse()
    S = xform(stock_shape, frame)
    M = xform(fill_holes(model_shape), frame)
    parts = []
    for so in (xform(region, frame).Solids or []):      # one at a time: a compound in a boolean can
        try:                                            # quietly lose some of its solids
            parts += [x for x in so.common(S).Solids if x.Volume > 1e-3]
        except Exception:
            pass
    if not parts:
        return []
    R = parts[0] if len(parts) == 1 else Part.makeCompound(parts)
    d = DR.snap(p["ChainDiameter"], p.get("DrillSet", ""), "Nearest", p.get("MyDrills", ""))[1]
    r = 0.5 * d
    allow = p["FinishAllowance"]
    pitch = d + p["ChainWeb"]
    sbb = _tbb(S)
    gdir = back.Rotation.multVec(Z)
    feet = []                                   # footprint of each bit of waste on its own
    for so in R.Solids:
        b_ = _tbb(so)
        fu = fuse2d([f for z in z_levels(so, b_.ZMin, b_.ZMax, 6) for f in section_faces(so, z)])
        if fu is not None:
            feet += list(fu.Faces)
    if not feet:
        return []
    rr = r + 0.4 * allow                       # the hole's own edge, plus a little
    top = sbb.ZMax + 1.0

    def first_hit(shape, x, y):
        segs = []
        for so in (shape.Solids if shape is R else [shape]):
            segs += ray_segments(so, App.Vector(x, y, top), -Z)
        return min(segs) if segs else None

    ops, seen = [], []
    step = pitch * 1.05

    def hole_at(x, y, dd, rr, ps):
        """A clearing hole of drill dd at (x, y), as deep as the waste goes; None if it can't go in."""
        ent = first_hit(S, x, y)
        w = first_hit(R, x, y)
        if not (ent and w):
            return None
        ze = top - ent[0]
        # the guide needs a full wall of plastic round it: stock standing up right beside the entry
        # (a lip overhanging the spot) would leave only a skin - leave that bit to the file instead
        gw = 0.5 * dd + p.get("HoleCompensation", 0.1) + max(p.get("MinGuideWall", 1.2), 1.2)
        for k_ in range(12):
            a_ = k_ * math.pi / 6
            q_ = App.Vector(x + gw * math.cos(a_), y + gw * math.sin(a_), ze + 0.8)
            try:
                if S.isInside(q_, 1e-6, False):
                    return None
            except Exception:
                pass
        tip = 0.5 * dd / math.tan(math.radians(59.0))
        bottom = top - w[1] + allow + tip            # stop short of the floor - the drill's point too
        rg = [App.Vector(rr * math.cos(k * math.pi / 4), rr * math.sin(k * math.pi / 4), 0) for k in range(8)]
        for q in rg + [App.Vector()]:                # and of any part beside the hole
            m = first_hit(M, x + q.x, y + q.y)
            if m:
                bottom = max(bottom, top - m[0] + allow + tip)
        depth = ze - bottom
        if depth <= 1.0 or ze - depth >= top - w[0] - 0.5:
            return None
        through = bottom <= sbb.ZMin + 1e-3
        op = DrillOp(Feature("CLEAR", dd), back.multVec(App.Vector(x, y, ze)), gdir, depth, through, dd)
        op.kind, op.pass_ = "CLEAR", ps
        pick_drill(op, dd, p, "CLEAR")
        return op

    for f in feet:
        placed = 0
        try:
            inner = offset2d(f, -(r + allow), 0)
            inner_faces = list(inner.Faces)
        except Exception:
            inner_faces = []
        for g in inner_faces:
            bb = _tbb(g)
            # centre the grid in the opening (a narrow slot gets one line of holes down its middle)
            y0 = bb.YMin + 0.5 * (bb.YLength - step * math.floor(bb.YLength / step + 1e-9))
            x0 = bb.XMin + 0.5 * (bb.XLength - step * math.floor(bb.XLength / step + 1e-9))
            row, y = 0, y0
            while y <= bb.YMax + 1e-6:
                col, x = 0, x0
                while x <= bb.XMax + 1e-6:
                    if g.isInside(App.Vector(x, y, bb.ZMin), 1e-6, True) and \
                            not any((q[0] - x) ** 2 + (q[1] - y) ** 2 < (0.6 * pitch) ** 2 for q in seen):
                        seen.append((x, y))
                        op = hole_at(x, y, d, rr, "A" if (row + col) % 2 == 0 else "B")
                        if op is not None:
                            ops.append(op)
                            placed += 1
                    x += step
                    col += 1
                y += step
                row += 1
        if placed:
            continue
        # too narrow for the chosen drill (a hex nut pocket, a narrow slot end): one hole, the
        # biggest drill in the set that fits, at the point furthest from the edges
        try:
            fb = _tbb(f)
            best = None
            n_ = 12
            for i_ in range(n_ + 1):
                for j_ in range(n_ + 1):
                    q = App.Vector(fb.XMin + fb.XLength * i_ / n_, fb.YMin + fb.YLength * j_ / n_, fb.ZMin)
                    if not f.isInside(q, 1e-6, False):
                        continue
                    dist = min(dist2d(q, e_) for e_ in f.Edges)
                    if best is None or dist > best[0]:
                        best = (dist, q)
            if best is None:
                continue
            want = 2.0 * (best[0] - allow)
            if want < 1.0:
                continue
            name, dd, _ = DR.snap(want, p.get("DrillSet", ""), "Next smaller", p.get("MyDrills", ""))
            if dd > want + 1e-6 or dd < 1.0:
                continue
            q = best[1]
            if any((s_[0] - q.x) ** 2 + (s_[1] - q.y) ** 2 < (0.5 * dd) ** 2 for s_ in seen):
                continue
            seen.append((q.x, q.y))
            op = hole_at(q.x, q.y, dd, 0.5 * dd + 0.4 * allow, "A")
            if op is not None:
                op.notes.append("one hole as big as fits - file the corners to the line")
                ops.append(op)
        except Exception:
            pass
    return ops


def tube_faces_here(model_shape, direction, only=None):
    """Does the part (a round tube) have a slot / window through its wall facing this side?"""
    from ..geom import tubeslot as TS
    try:
        D = unit(direction)
        opens = [o for o in TS.openings(model_shape, None)
                 if o["n"].dot(D) > math.cos(math.radians(TS.SNAP_DEG + 0.5)) and not o.get("corner")]
        if only:
            opens = [o for o in opens if set(TS.faces_of(model_shape, o)) & set(only)]
        return bool(opens)
    except Exception:
        return False


def tube_chain_ops(model_shape, stock_shape, direction, p, only=None):
    """Chain holes for the slots / windows through a round tube's wall that face this side: each right through
    the wall (square to the setup side - the opening's own middle is), clear of the drilled holes by a web.
    only: face names - just the opening those faces bound. [] if the part isn't a tube or nothing faces here."""
    from ..geom import tubeslot as TS
    from ..geom import holes as H
    D = unit(direction)
    opens = [o for o in TS.openings(model_shape, None) if o["n"].dot(D) > math.cos(math.radians(TS.SNAP_DEG + 0.5))
             and not o.get("corner")]
    if only:
        opens = [o for o in opens if set(TS.faces_of(model_shape, o)) & set(only)]
    if not opens:
        return []
    frame = setup_frame(D, stock_shape)
    back = frame.inverse()
    d = DR.snap(p["ChainDiameter"], p.get("DrillSet", ""), "Nearest", p.get("MyDrills", ""))[1]
    allow = p["FinishAllowance"]
    web = p["ChainWeb"]
    gdir = back.Rotation.multVec(Z)
    holes = []
    try:
        for h in H.find_holes(model_shape):
            q = frame.multVec(h.center)
            holes.append((q.x, q.y, h.radius))
    except Exception:
        pass
    ops = []
    for o in opens:
        c, a, r_out, r_in = o["centre"], o["axis"], o["r_out"], o["r_in"]
        u0, u1 = o["u"]
        L = u1 - u0 + 20.0
        if stock_shape is not None:
            B = xform(stock_shape, frame)           # the tube as it is: the drill enters at its outside
        elif o.get("box"):
            B = xform(TS._box_blank(o["box"], 10.0), frame)
        else:
            B = xform(Part.makeCylinder(r_out, L, c + a * (u0 - 10.0), a).cut(
                Part.makeCylinder(r_in, L, c + a * (u0 - 10.0), a)), frame)
        top = _tbb(B).ZMax + 1.0
        pts = TS.chain_points(o, frame, d, web, allow, holes)
        for i, (x, y) in enumerate(pts):
            segs = ray_segments(B, App.Vector(x, y, top), -Z)
            if not segs:
                continue
            lo, hi = segs[0]
            ze = top - lo
            depth = hi - lo + 0.5                    # through the wall, and out into the bore
            op = DrillOp(Feature("CHAIN", d), back.multVec(App.Vector(x, y, ze)), gdir, depth, True, d)
            op.kind, op.pass_ = "CHAIN", "A" if i % 2 == 0 else "B"
            pick_drill(op, d, p, "CHAIN")
            ops.append(op)
    return ops
