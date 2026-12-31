"""Saw cuts: which faces a hacksaw can cut along, from which side, in what order, and the fences."""
import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from . import flushblock as FB
from . import guide as GD
from ..geom.faces import face_frame, face_points, span, slab_hits, halfspace, side_name, describe_face, face_by_name, AXIS_DIRS
from ..geom.bbox import tight as _tbb  # noqa: E402
from ..geom.base import tidy


def saw_faces(stock_shape, model_shape, direction, min_len=5.0):
    """Flat faces of the part, square to the cutting side (so a saw coming from that side
    cuts along them), with waste in front of them: [(face_local, normal, depth)]."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(H.fill_holes(model_shape), frame)
    top = _tbb(S).ZMax
    out = []
    for f in M.Faces:
        if not isinstance(f.Surface, Part.Plane):
            continue
        try:
            u0, u1, v0, v1 = f.ParameterRange
            c = f.valueAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            n = G.unit(f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)))
        except Exception:
            continue
        if abs(n.z) > 1e-6:
            continue                     # not square to the cutting side
        bb = _tbb(f)
        if max(bb.XLength, bb.YLength) < min_len:
            continue
        probe = c + n * 0.5
        if not S.isInside(probe, 1e-6, False) or M.isInside(probe, 1e-6, True):
            continue                     # no waste in front of it (stock edge, or a hole wall)
        # the face must be open to the top: nothing of the part above it
        if M.isInside(App.Vector(probe.x, probe.y, min(bb.ZMax + 0.5, top - 0.1)), 1e-6, True):
            continue
        out.append((f, n, top - bb.ZMin))
    return out, frame, S


_PLAN_CACHE = {}


def waste_faces(stock_shape, model_shape, chunks=None):
    """Names of the part's flat faces with waste in front of them (metal of the stock that isn't part and isn't a
    hole) - the faces a saw cut could follow. chunks: only faces touching these pieces of waste."""
    M = H.fill_holes(model_shape)
    out = []
    for i, f in enumerate(model_shape.Faces):
        if not isinstance(f.Surface, Part.Plane):
            continue
        try:
            c, n = face_frame(f)
        except Exception:
            continue
        pts = [p + n * 0.3 for p in face_points(f)] + [c + n * 0.3]
        if not any(stock_shape.isInside(p, 1e-6, False) and not M.isInside(p, 1e-6, True) for p in pts):
            continue
        if chunks is not None and not any(f.distToShape(ch)[0] < 1e-3 for ch in chunks):
            continue
        out.append("Face%d" % (i + 1))
    return out


def unfreed(stock_shape, model_shape, names, prefer=None):
    """After the picked cuts, waste that's still held on: (pieces of waste the picked faces touch but the cuts
    don't free, [faces of the part along them that aren't picked]). ([], []) when everything comes off."""
    try:
        M = H.fill_holes(model_shape)
        waste = stock_shape.cut(M)
        picked = [face_by_name(model_shape, nm) for nm in names]
        picked = [f for f in picked if f is not None]
        rel = [w for w in waste.Solids if w.Volume > 0.5 and any(f.distToShape(w)[0] < 1e-3 for f in picked)]
        if not rel:
            return [], []
        rem = saw_removal(stock_shape, model_shape, names, prefer=prefer)
        left = []
        for w in rel:
            got = 0.0
            if rem is not None and not rem.isNull():
                try:
                    got = w.common(rem).Volume
                except Exception:
                    got = 0.0
            if got < 0.95 * w.Volume:
                left.append(w)
        if not left:
            return [], []
        missing = [nm for nm in waste_faces(stock_shape, model_shape, left) if nm not in names]
        return left, missing
    except Exception:
        return [], []


def _key(stock_shape, model_shape, names, prefer, finish):
    return (H.shape_key(stock_shape), H.shape_key(model_shape), tuple(names),
            None if prefer is None else (round(prefer.x, 6), round(prefer.y, 6), round(prefer.z, 6)), finish)


def saw_plan(stock_shape, model_shape, names, prefer=None, finish=None):
    """Cached: the op's program, warnings and template all ask for the same plan."""
    finish = finish or SAW_FILE
    try:
        key = _key(stock_shape, model_shape, names, prefer, finish)
    except Exception:
        got = _saw_plan(stock_shape, model_shape, names, prefer, finish)
        return list(got[0]), list(got[1])
    got = _PLAN_CACHE.get(key)
    if got is None:
        got = _saw_plan(stock_shape, model_shape, names, prefer, finish)
        if len(_PLAN_CACHE) > 32:
            _PLAN_CACHE.clear()
        _PLAN_CACHE[key] = got
    return list(got[0]), list(got[1])


def file_plan(stock_shape, model_shape, names, prefer=None, finish=None):
    """The faces with too little waste in front to saw (under FILE_UNDER mm): each gets a file-only block - its top
    face IS the finished face; file flush. [(name, face, normal, D, depth)] like saw_plan: D = the side the file
    can sweep in from, depth = how far in it goes (to the line - where the block's two posts guide the file's
    smooth edge - or right across)."""
    finish = finish or SAW_FILE
    saw_plan(stock_shape, model_shape, names, prefer, finish)
    got = None
    try:
        got = _PLAN_CACHE.get(_key(stock_shape, model_shape, names, prefer, finish))
    except Exception:
        pass
    if got is None:
        got = _saw_plan(stock_shape, model_shape, names, prefer, finish)
    return list(got[2])


FILE_UNDER = 2.0       # less waste than this in front of a flat face: it's filed flush, not sawn
# how a saw cut's face is finished (the Saw cut operation's Finish; Auto-program asks for each side)
SAW_FILE, SAW_ONLY, FILE_ONLY = "Saw then file flush", "Saw only", "File only"
FINISHES = [SAW_FILE, SAW_ONLY, FILE_ONLY]
SAW_SET = 0.15         # a hacksaw's teeth stand this far out past the blade: a saw-only block's top is that much up
SAW_THINNEST = 1.0     # less than this to take off can't be sawn at all - it's filed whatever you chose
FILE_LOTS = 3.0        # more than this to file off by hand: sawing it first is quicker


def _through_first(stock_shape, M, c, n):
    """Sort key for the ways into a face: for a face on the part's outside (sawing / filing the bar to size)
    everything past its plane is waste, so a cut right across the bar comes first - one that stops short of the
    far side leaves a lip if the next side is skipped, and puts its stop posts on a thin rim. Then the shortest."""
    try:
        outer = abs(c.dot(n) - span(M, n)[1]) < 1e-3
    except Exception:
        outer = False

    def key(c_):
        if not outer:
            return (0, c_[1])
        sl, sh = span(stock_shape, c_[2])
        return (0 if c_[1] >= (sh - sl) - 0.05 else 1, c_[1])
    return key


def _axis(v, tol=1e-6):
    """v is along X, Y or Z."""
    return max(abs(v.x), abs(v.y), abs(v.z)) > 1.0 - tol


def _plane_span(shape, p, n, D, fallback):
    """How far along D the shape's section by the plane through p (normal n) reaches: its high end."""
    try:
        pts = []
        for w in shape.slice(n, p.dot(n)):
            for e in w.Edges:
                pts += e.discretize(24) if not isinstance(e.Curve, Part.Line) else [v.Point for v in e.Vertexes]
        return max(q.dot(D) for q in pts) if pts else fallback
    except Exception:
        return fallback


def _saw_plan(stock_shape, model_shape, names, prefer=None, finish=SAW_FILE):
    """For each selected flat face of the part: which side the saw comes from and how deep it cuts.
    The saw runs in the face's plane, so it comes from a side square to the face's normal; of the
    sides it can reach the face from without hitting the part, the one with the shortest cut wins
    (prefer = the operation's own direction, used when it is one of those).
    Returns ([(name, face, normal, D, depth)], warnings).
    Holes are drilled before anything is sawn (holes come before shaping), so a hole the blade's path crosses is
    air, not part - the part is tested as it is, holes open."""
    M = model_shape
    out, warnings, filed = [], [], []
    for name in names:
        f = face_by_name(model_shape, name)
        if f is None or not isinstance(f.Surface, Part.Plane):
            warnings.append("%s is not a flat face of the part - a saw cut follows a flat face." % name)
            continue
        c, n = face_frame(f)
        pts = [p + n * 0.4 for p in face_points(f)]
        if not any(stock_shape.isInside(p, 1e-6, False) for p in pts):
            warnings.append("%s has no stock in front of it - nothing to saw there." % name)
            continue
        cands = []
        dirs = list(AXIS_DIRS)
        for a in (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)):
            x = n.cross(a)
            if x.Length > 1e-6:
                x = G.unit(x)
                dirs += [x, x * -1]
        seen = []
        for D in dirs:
            if abs(D.dot(n)) > 1e-6 or any((D - e).Length < 1e-6 for e in seen):
                continue
            seen.append(D)
            s_lo, s_hi = span(stock_shape, D)
            f_lo, f_hi = span(f, D)
            # a sloped face (a V-notch's side): the blade comes in where the face's own plane leaves the stock,
            # not at the stock's farthest corner along D - a 5 mm deep 90-degree notch read "saw 31.8 mm deep"
            if not _axis(n) or not _axis(D):
                s_hi = min(s_hi, _plane_span(stock_shape, c + n * 0.3, n, D, s_hi))
            depth = s_hi - f_lo
            # the blade runs in the face's plane, a hair into the waste, and sweeps its whole stroke
            # across the cut from where it comes in (the stock's side) down to the bottom of the cut.
            # That strip must be clear of the part: a channel closed at one end can't be sawn along
            # its walls.  One thin slab and one boolean per side.
            S = G.unit(n.cross(D))
            s0, s1 = span(stock_shape, S)
            hit = lambda d_: slab_hits(M, c + n * 0.3, n, D, S, d_ - c.dot(D), s_hi - c.dot(D) + 1.0,
                                        s0 - c.dot(S) - 1.0, s1 - c.dot(S) + 1.0, 0.2)
            blocked = hit(f_lo + 0.2)
            stop = None
            if blocked and f_hi - f_lo > 1.5:
                # can the blade at least come in part of the way and stop at a line?  (a lip's
                # underside that runs on as a channel's ceiling: saw to where the part starts)
                lo, hi = f_lo + 0.2, f_hi - 0.3
                if not hit(hi):
                    for _ in range(9):
                        mid = 0.5 * (lo + hi)
                        if hit(mid):
                            lo = mid
                        else:
                            hi = mid
                    if f_hi - hi > 1.0:
                        stop = hi
            cands.append((blocked, depth, D, stop))
        if not cands:
            continue
        # how much stock is there outside this face at all? A sliver isn't sawn - it's filed
        try:
            o_lo, o_hi = span(stock_shape, n)
            thick = o_hi - c.dot(n)
        except Exception:
            thick = 99.0
        # File only: every face filed; Saw only: only what's too thin for a saw at all
        limit = {FILE_ONLY: 1e9, SAW_ONLY: SAW_THINNEST}.get(finish, FILE_UNDER)
        if thick < limit:
            open_f = [c_ for c_ in cands if not c_[0]]
            if open_f:          # a file-only block: sweep in from the side with the shortest reach
                # - but a face on the part's outside is filed right across the bar (no stop posts on a thin rim)
                _, depth, D, _ = min(open_f, key=_through_first(stock_shape, M, c, n))
                filed.append((name, f, n, D, depth))
                if finish == SAW_ONLY:
                    warnings.append("%s: only %.1f mm to take off - too thin for a saw to bite, so it's filed in "
                                    "its block instead." % (name, max(thick, 0.0)))
                elif finish == FILE_ONLY and thick > FILE_LOTS:
                    warnings.append("%s: %.1f mm to file off by hand - that's a lot of filing. Saw it first "
                                    "(Finish: %s) and it's quicker." % (name, thick, SAW_FILE))
            elif finish == FILE_ONLY and thick >= FILE_UNDER:
                warnings.append("%s: closed in, so a file can't sweep across it from a block - it's sawn instead."
                                % name)
                limit = None
            else:
                warnings.append("%s: only %.1f mm of stock outside it - too thin to saw, and closed in so a file "
                                "can't sweep across it from a block; file / sand it to the line by hand."
                                % (name, max(thick, 0.0)))
            if limit is not None:
                continue
        open_ = [c_ for c_ in cands if not c_[0]]
        if prefer is not None:
            pf = [c_ for c_ in open_ if (c_[2] - prefer).Length < 1e-6]
            if pf:
                open_ = pf
        if open_:
            # a face on the part's outside (sawing the bar to size): everything past its plane is waste, so the
            # blade goes right across the bar - a shorter cut that stops short of the far side would leave a lip
            # there if the next side isn't cut (skipped), and its stop posts would stand on a thin rim
            _, depth, D, _ = min(open_, key=_through_first(stock_shape, M, c, n))
            # the operation's own side can't take the whole face but can saw most of it: add that cut
            # as well (a wall beside a lip: two short cuts from the sides free the corners, one from
            # the bottom up to the lip frees the middle)
            if prefer is not None and (D - prefer).Length > 1e-6:
                pc = [c_ for c_ in cands if (c_[2] - prefer).Length < 1e-6 and c_[0] and c_[3] is not None]
                if pc:
                    p_lo, p_hi = span(f, prefer)
                    stop = pc[0][3]
                    if (p_hi - stop) >= 0.3 * (p_hi - p_lo):
                        out.append((name, f, n, D, depth))
                        _, ps_hi = span(stock_shape, prefer)
                        D, depth = prefer, ps_hi - stop
                        warnings.append("%s takes two cuts: from the %s (%.1f mm deep), then from the %s up "
                                        "to the scribed line (%.1f mm deep) - the part is in the way past it."
                                        % (name, side_name(out[-1][3]), out[-1][4], side_name(D), depth))
        else:
            part_ = [c_ for c_ in cands if c_[3] is not None]
            if not part_:
                warnings.append("%s can't be sawn: from every side the blade (or its stroke) would cut into "
                                "the part. Chain-drill it, or use a Dremel pocket / filing guide for that face."
                                % name)
                continue
            # the side that saws the most of the face
            _, _, D, stop = max(part_, key=lambda c_: span(f, c_[2])[1] - c_[3])
            s_lo, s_hi = span(stock_shape, D)
            depth = s_hi - stop
            f_lo, f_hi = span(f, D)
            warnings.append("%s: only part of it can be sawn - come in from the %s, saw %.1f mm deep and stop "
                            "at the scribed line (past that the blade would hit the part). The other %.1f mm "
                            "of that face is finished another way (file / Dremel / the next cut)."
                            % (name, side_name(D), depth, stop - f_lo))
        out.append((name, f, n, D, depth))
    # two faces in one plane cut from the same side are one saw cut (the walls either side of a slot
    # opening, sawn from the bottom)
    uniq = []
    for e in out:
        c_, n_ = face_frame(e[1])
        same = [u for u in uniq if (e[3] - u[3]).Length < 1e-6 and abs(abs(n_.dot(u[2])) - 1) < 1e-6
                and abs((c_ - face_frame(u[1])[0]).dot(n_)) < 1e-3]
        if same:
            warnings.append("%s's cut from the %s is the same saw cut as %s's - one cut does both."
                            % (e[0], side_name(e[3]), same[0][0]))
            continue
        uniq.append(e)
    if prefer is not None:      # the operation's own side first: the same order as the fences
        uniq.sort(key=lambda e: 0 if (e[3] - prefer).Length < 1e-6 else 1)
    if finish == FILE_ONLY and len(filed) > 1:
        # a step's wall and floor hold the same waste: file it from the face with the least to take off - that
        # block's posts guide the file's safe edge along the other face, so it's made too
        def thick_of(e):
            try:
                return span(stock_shape, e[2])[1] - face_frame(e[1])[0].dot(e[2])
            except Exception:
                return 99.0
        keep = []
        for e in sorted(filed, key=thick_of):
            if any(abs(e[2].dot(k[2])) < 1e-6 and e[1].distToShape(k[1])[0] < 1e-3 for k in keep):
                continue
            keep.append(e)
        dropped = [e for e in filed if e not in keep]
        filed = [e for e in filed if e in keep]
        for e in dropped:
            for w in list(warnings):
                if w.startswith(e[0] + ":") and "a lot of filing" in w:
                    warnings.remove(w)
    if filed:   # a saw cut too shallow to bite (under the file threshold) is the file's job: its block does it
        uniq = [e for e in uniq if e[4] >= (SAW_THINNEST if finish == SAW_ONLY else FILE_UNDER)]
    return uniq, warnings, filed


def _probe_points(f, k=4):
    """Points on a face, each with the face's outward normal there (corners pulled in a little)."""
    u0, u1, v0, v1 = f.ParameterRange
    out = []
    for a in range(k + 1):
        for b in range(k + 1):
            uu = u0 + (u1 - u0) * (0.05 + 0.9 * a / float(k))
            vv = v0 + (v1 - v0) * (0.05 + 0.9 * b / float(k))
            try:
                pt = f.valueAt(uu, vv)
                if f.isInside(pt, 1e-4, True):
                    out.append((pt, G.unit(f.normalAt(uu, vv))))
            except Exception:
                pass
    return out


def _freed_by(chunk, M, planes):
    """True if sawing along the given planes really frees this chunk: everywhere it touches the
    part, it touches it on one of those planes. (Two saw cuts down the walls of a slot don't free
    the slot - its floor still holds it.)"""
    # probed at points across each face, not just its middle: a hole drilled through the middle of a slot's
    # floor would put the only probe in air and call the slot freed (its floor still holds it all round)
    for f in chunk.Faces:
        try:
            c, n = face_frame(f)
        except Exception:
            continue
        for p, nn in [(c, n)] + _probe_points(f):
            if not M.isInside(p + nn * 0.05, 1e-6, True):
                continue                            # stock surface or air: fine
            on_cut = any(abs(abs(nn.dot(pn)) - 1) < 1e-6 and abs((p - pc).dot(pn)) < 0.1 for pc, pn in planes)
            if not on_cut:
                return False
    return True


def saw_removal(stock_shape, model_shape, names, prefer=None, finish=None):
    """The metal the chosen saw cuts free. Every planned cut is a thin kerf, in the face's plane on
    the waste side, from the side the blade comes in down to where the cut stops (a partial cut stops
    at its line).  The waste (stock minus part) is split by those kerfs; a piece counts as removed
    only if it no longer touches the part anywhere except along the cut faces (two cuts down a
    slot's walls don't free the slot - its floor still holds it; two shallow cuts from either
    side of a wall leave the middle joined)."""
    plan, _ = saw_plan(stock_shape, model_shape, names, prefer=prefer, finish=finish)
    plan = plan + file_plan(stock_shape, model_shape, names, prefer=prefer, finish=finish)
    if not plan:
        return Part.Shape()
    M = H.fill_holes(model_shape)
    try:
        waste = stock_shape.cut(M)
    except Exception:
        return Part.Shape()
    kerfs, planes = [], []
    for nm, f, n, D, depth in plan:
        c, _n = face_frame(f)
        S = G.unit(n.cross(D))
        s0, s1 = span(stock_shape, S)
        _, s_hi = span(stock_shape, D)
        d0, d1 = s_hi - depth - 0.5, s_hi + 1.0
        corners = [c + D * (d - c.dot(D)) + S * (u - c.dot(S)) for d, u in ((d0, s0 - 1), (d1, s0 - 1),
                                                                             (d1, s1 + 1), (d0, s1 + 1))]
        try:
            kerfs.append(Part.Face(Part.makePolygon(corners + [corners[0]])).extrude(n * 0.06))
        except Exception:
            continue
        planes.append((c, n))
    if not kerfs:
        return Part.Shape()
    try:
        cut = waste
        for k in kerfs:
            cut = cut.cut(k)
    except Exception:
        return Part.Shape()
    # the waste leaves the holes out (the drill takes those), but where a piece of waste meets a hole it meets
    # air - the hole is drilled before the saw comes - so "touching the part" is tested on the real part
    chunks = [x for x in cut.Solids if x.Volume > 0.5 and _freed_by(x, model_shape, planes)]
    if not chunks:
        return Part.Shape()
    # the kerf itself is metal the blade turns to dust: give each freed chunk back the bits of kerf
    # it borders, so it reaches right to the cut face (not 0.06 mm short of it)
    slivers = []
    for k in kerfs:
        try:
            for x in waste.common(k).Solids:
                if x.Volume > 1e-6 and any(x.distToShape(c_)[0] < 1e-4 for c_ in chunks):
                    slivers.append(x)
        except Exception:
            pass
    if slivers:
        try:
            fused = tidy(chunks[0].fuse(chunks[1:] + slivers))
            if fused.Solids and fused.isValid():
                chunks = list(fused.Solids)
        except Exception:
            pass
    return chunks[0] if len(chunks) == 1 else Part.makeCompound(chunks)


def saw_fences(stock_shape, model_shape, direction, p, kerf, allowance, faces=None):
    """A fence for each straight saw cut: a cap on the stock that stops at the cut line, so
    the blade runs against its face. faces = names of faces chosen on the part (each cut from
    its own side); none = every straight cut from `direction`.
    Returns (shape, warnings, notes, names)."""
    warnings, notes, names, solids = [], [], [], []
    if faces:
        plan, warnings = saw_plan(stock_shape, model_shape, faces, prefer=G.unit(direction))
        cuts = [(D, nm, f, n, depth) for nm, f, n, D, depth in plan]
        pref = G.unit(direction)
        cuts.sort(key=lambda c_: 0 if (c_[0] - pref).Length < 1e-6 else 1)   # the op's own side first
    else:
        loc, frame, S = saw_faces(stock_shape, model_shape, direction)
        inv = frame.inverse()
        cuts = []
        for f, n, depth in loc:
            fg = G.xform(f, inv)
            cuts.append((G.unit(direction), "", fg, G.unit(inv.Rotation.multVec(n)), depth))
    if not cuts:
        return Part.Shape(), warnings + ["No straight cuts from this side - a saw cut follows a flat face of "
                                         "the part that runs straight down from this side. Select the faces to "
                                         "cut along (e.g. the wall and floor of a step)."], notes, names
    q = dict(p, GuideStyle="Bosses", MinStickout=0.0, TopThickness=max(p.get("TemplateThickness", 6.0), 12.0),
             CoverDepth=p.get("CoverDepth") or 6.0, JigStyle="Cap", Pegs=[])
    caps = {}
    y_off = 0.0
    big = 4 * (_tbb(stock_shape).DiagonalLength + 100)
    for k, (D, nm, f, n, depth) in enumerate(cuts):
        key = "%.4f,%.4f,%.4f" % (D.x, D.y, D.z)
        if key not in caps:
            cap, pieces, w = GD.build_one(stock_shape, [], D, q)
            warnings += [x for x in w if not x.startswith("INFO: ") and "rock" not in x]
            caps[key] = cap
        cap = caps[key]
        c, _ = face_frame(f)
        o = c + n * allowance                        # fence face: in the waste by the allowance
        try:
            fence = cap.cut(halfspace(o, n, big))
            fence = max(fence.Solids, key=lambda x: x.Volume) if fence.Solids else fence
        except Exception as ex:
            warnings.append("Saw fence %d could not be made: %s" % (k + 1, ex))
            continue
        if fence.isNull() or fence.Volume < 1.0:
            warnings.append("Saw fence %d came out empty - the cap doesn't reach the cut line." % (k + 1))
            continue
        if solids:                                     # lay the fences out side by side
            y_off += _tbb(solids[-1]).YLength + 15.0
            fence.translate(App.Vector(0, -y_off, 0))
        solids.append(fence)
        names.append("cut%d" % (k + 1))
        side = side_name(D)
        what = (" - along " + describe_face(model_shape, nm)) if nm else ""
        end = span(f, D)[0]                            # where this cut stops, along D (the face's far end)
        met = [i + 1 for i, (Dp, _, fp, np_, _) in enumerate(cuts[:k])
               if abs(abs(np_.dot(D)) - 1) < 1e-6 and abs(end - face_frame(fp)[0].dot(D)) < 1.0]
        stop = ("until you meet cut %d" % met[-1]) if met else ("%.1f mm deep, to the line" % depth)
        notes.append("cut %d%s: clamp fence %d on the stock (from the %s), hold the blade flat against its "
                     "face and saw %s (about %.1f mm); %.1f mm is left to file"
                     % (k + 1, what, k + 1, side, stop, depth, allowance))
    if not solids:
        return Part.Shape(), warnings + ["Could not make any saw fences."], notes, names
    if len(solids) > 1:
        notes.insert(0, "%d saw fences (one per cut), shown side by side - make the cuts in this order"
                     % len(solids))
    return Part.makeCompound(solids), warnings, notes, names


# ====================================================================== saw blocks (1.7)

def _footprint(stock_shape, F, S, z_lo, z_hi, tilted=False, top_extra=0.0):
    """The socket's outline. Drilled holes come out of it: a bar tilted to a slope is cut across at an angle, so
    its holes leave little bites in the outline that the clearance offset can't follow ("could not offset the
    socket outline" - a V-notch in a drilled bar fell back to slow saw fences). The part sits in the socket by
    its outside; its holes don't matter there."""
    if tilted:
        # up to the block's top, not just the line: a slanted bar crossing the spacer's height above the
        # line is wider there (0.6 mm at 45 degrees) and ran into the block's rim
        return FB.projected_footprint(S, z_lo, z_hi + top_extra)
    try:
        if H.find_holes(stock_shape):
            filled = G.xform(H.fill_holes(stock_shape), F)
            foot = FB.footprint(filled, z_lo, z_hi)
            if foot is not None:
                return foot
    except Exception:
        pass
    return FB.footprint(S, z_lo, z_hi)


def cut_stop(stock_shape, D, depth):
    """Where a cut stops along D (the side the saw comes from), or None if it goes right through."""
    s_lo, s_hi = span(stock_shape, D)
    stop = s_hi - depth
    return None if stop <= s_lo + 0.3 else stop


def saw_blocks(stock_shape, model_shape, direction, p, allowance, faces, finish=None):
    """One flush-cut block per saw cut (see flushblock): the part bottoms out in the socket with the cut plane a
    spacer-thickness below the top face, the saw rides flat on the top face, a cut that stops part way stops at two
    posts. Returns (shape, warnings, notes, names, bench) - or None when a block can't do it (no faces picked, or a
    socket too deep to print), so the caller falls back to fences."""
    if not faces:
        return None
    finish = finish or SAW_FILE
    plan, warnings = saw_plan(stock_shape, model_shape, faces, prefer=G.unit(direction), finish=finish)
    filed = file_plan(stock_shape, model_shape, faces, prefer=G.unit(direction), finish=finish)
    if not plan and not filed:
        return None
    clr = p.get("Clearance", 0.25)
    only = finish == SAW_ONLY
    # saw then file: the top a spacer above the line (filed down to it on the spacer); saw only: the teeth's set
    # above it, so the cut lands on the line and stays as sawn
    sp = 0.0 if only else FB.spacer_for(allowance)
    lift = SAW_SET if only else sp
    pieces, names, bench, notes = [], [], [], []
    partial = []
    for k, (nm, f, n, D, depth) in enumerate(plan):
        c, _ = face_frame(f)
        F = FB.frame_for(n, D)
        S = G.xform(stock_shape, F)
        sb = _tbb(S)
        plane = F.multVec(c).z
        if plane - sb.ZMin + lift + FB.FLOOR > FB.MAX_DEPTH:
            return None
        foot = _footprint(stock_shape, F, S, sb.ZMin, plane, tilted=not (_axis(n) and _axis(D)), top_extra=lift + 0.1)
        if foot is None:
            return None
        stop = cut_stop(stock_shape, D, depth)
        posts = None
        if stop is not None:
            # the stop line in block coordinates (+X = the side the saw comes from), a spacer short of the line
            posts = F.multVec(c + D * (stop - c.dot(D))).x + sp
            partial.append(k + 1)
        try:
            block, plate, bn = FB.build([FB.Socket(foot, sb.ZMin)], plane + lift, clr, posts=posts, spacer=sp)
        except Exception as ex:
            warnings.append("Saw block %d could not be made: %s" % (k + 1, ex))
            return None
        inv = F.inverse()
        pieces.append(G.xform(block, inv))
        names.append("cut%d" % (k + 1))
        bench.append(F)
        if plate is not None:
            pieces.append(G.xform(plate, inv))
            names.append("cut%d spacer" % (k + 1))
            bench.append(F)
        if "windows" in bn and not any("windows" in x for x in notes):
            notes.append("Deep sockets have windows in their long walls to save filament - they still print standing "
                         "up with no supports (use a brim); grip them by the solid band under the top face")
        side = side_name(D)
        what = describe_face(model_shape, nm) if nm else "the cut"
        end_txt = ("until the blade touches the two posts (%.1f mm deep)" % depth) if posts is not None else \
            "right through - the waste falls off"
        notes.append("block %d - %s: part in, the end that stays down to the bottom, push it toward the notched "
                     "corner and clamp the block in the vise. Saw in from the part's %s side with the blade flat on the top face, %s"
                     % (k + 1, what, side, end_txt))
    for k2, (nm, f, n, D, depth) in enumerate(filed):    # file-only blocks: the top face IS the finished face
        k = len(plan) + k2
        c, _ = face_frame(f)
        F = FB.frame_for(n, D)
        S = G.xform(stock_shape, F)
        sb = _tbb(S)
        plane = F.multVec(c).z
        if plane - sb.ZMin + FB.FLOOR > FB.MAX_DEPTH:
            return None
        foot = _footprint(stock_shape, F, S, sb.ZMin, plane, tilted=not (_axis(n) and _axis(D)), top_extra=0.1)
        if foot is None:
            return None
        stop = cut_stop(stock_shape, D, depth)
        posts = F.multVec(c + D * (stop - c.dot(D))).x if stop is not None else None
        try:
            block, _plate, bn = FB.build([FB.Socket(foot, sb.ZMin)], plane, clr, posts=posts, spacer=0.0)
        except Exception as ex:
            warnings.append("File block %d could not be made: %s" % (k + 1, ex))
            return None
        pieces.append(G.xform(block, F.inverse()))
        names.append("cut%d" % (k + 1))
        bench.append(F)
        try:
            _lo, _hi = span(stock_shape, n)
            thick = _hi - c.dot(n)
        except Exception:
            thick = 0.0
        what = describe_face(model_shape, nm) if nm else "the face"
        lead = ("%.1f mm to take off, filed (Finish: %s), not sawn" % (max(thick, 0.0), FILE_ONLY)
                if finish == FILE_ONLY and thick >= FILE_UNDER else
                "only %.1f mm to take off, so this one is filed, not sawn" % max(thick, 0.0))
        notes.append("block %d - %s: %s. Part in, down to the bottom, toward the notched corner, block in the vise; "
                     "file flush with the top face - it's the finished face%s"
                     % (k + 1, what, lead, ": keep the file's smooth (safe) edge against the two posts" if posts
                        is not None else ""))
    if not plan:
        notes.insert(0, "%d file block%s - the top face of each is the finished face: file flush with it."
                     % (len(filed), "" if len(filed) == 1 else "s"))
        return Part.makeCompound(pieces), warnings, notes, names, bench
    if only:
        notes.insert(0, "%d saw block%s - one cut each, always flush along the block's top face. Saw only: each top "
                        "sits %.2f mm above the finished face (a hacksaw's teeth stand that far out past the blade), "
                        "so the cut lands on the line and is left as sawn - no filing, no spacer."
                     % (len(plan), "" if len(plan) == 1 else "s", SAW_SET))
        return Part.makeCompound(pieces), warnings, notes, names, bench
    notes.insert(0, "%d saw block%s - one cut each, always flush along the block's top face. Each block's top sits "
                    "%.1f mm above the finished face (the saw can't touch the part); its spacer then lifts the part "
                    "that much so you file flush with the top and land on the line."
                    % (len(plan), "" if len(plan) == 1 else "s", sp))
    if partial:
        notes.append("When the waste is off: back into %s with the spacer under the part, and file each cut face "
                     "flush with the top (a safe-edge file - its smooth edge toward the face that stays)."
                     % ("each block" if len(plan) > 1 else "the block"))
    else:
        notes.append("After each cut: spacer in under the part, file flush with the top.")
    return Part.makeCompound(pieces), warnings, notes, names, bench
