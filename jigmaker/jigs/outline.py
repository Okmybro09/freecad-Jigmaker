"""Outline templates: Dremel profile templates, filing guides (the printed edge on the line) and straightedge
templates for an angle grinder / jigsaw. All in the setup frame (tool direction = +Z)."""
import FreeCAD as App
import Part

from ..geom import base as G
from ..geom.base import Z
from ..geom import holes as H
from ..geom import text as T
from . import guide as GD
from ..geom.bbox import tight as _tbb  # noqa: E402


def regions(stock_shape, model_shape, direction):
    """Outline and pocket regions of the part seen from the tool side (local frame).
    Returns dict(frame, S, M, keeper=[faces], windows=[faces], pockets=[faces])."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(H.fill_holes(model_shape), frame)
    mb = _tbb(M)
    secs = [f for z in G.z_levels(M, mb.ZMin, mb.ZMax, 12) for f in G.section_faces(M, z)]
    foot = G.fuse2d(secs)
    top = G.fuse2d(G.section_faces(M, mb.ZMax - 1e-3))
    keeper, windows, pockets = [], [], []
    if foot is not None:
        for f in foot.Faces:
            keeper.append(flat_faces(Part.Face(f.OuterWire), 0.0))
            for w in f.Wires:
                if not w.isSame(f.OuterWire):
                    windows.append(flat_faces(Part.Face(w), 0.0))
    if top is not None:
        for f in top.Faces:
            for w in f.Wires:
                if w.isSame(f.OuterWire):
                    continue
                fw = flat_faces(Part.Face(w), 0.0)
                if not any(abs(fw.Area - x.Area) < 1e-3 and (fw.CenterOfMass - x.CenterOfMass).Length < 1e-3
                           for x in windows):
                    pockets.append(fw)
    # everything below the top of the stock that isn't part: pockets, windows AND open steps /
    # rebates (shoulders open to the side), plus any border if the stock is bigger than the part
    opened = []
    try:
        stop = G.fuse2d([flat_faces(Part.Face(f.OuterWire), 0.0) for f in G.section_faces(S, _tbb(S).ZMax - 1e-3)])
        mtop = G.fuse2d([flat_faces(f, 0.0) for f in G.section_faces(M, mb.ZMax - 1e-3)])
        if stop is not None:
            diff = stop.cut(mtop) if mtop is not None else stop
            opened = [f for f in diff.Faces if f.Area > 1.0]
            if mb.ZMax < _tbb(S).ZMax - 1e-3:       # part lower than the stock: all of it is opened
                opened = [stop] if not opened else opened
    except Exception:
        opened = []
    return dict(frame=frame, S=S, M=M, keeper=keeper, windows=windows, pockets=pockets, opened=opened)


def flat_faces(face, z):
    f = face.copy()
    f.translate(App.Vector(0, 0, z - _tbb(f).ZMin))
    return f


def prism(faces, z0, z1):
    out = []
    for f in faces:
        g = flat_faces(f, z0)
        out.append(G.extrude(g, App.Vector(0, 0, z1 - z0)))
    if not out:
        return None
    return out[0] if len(out) == 1 else out[0].fuse(out[1:])


def offset_faces(faces, d, join=0):
    out = []
    for f in faces:
        if abs(d) < 1e-6:
            out.append(f)
            continue
        try:
            o = f.makeOffset2D(d, join, False, False, False)
            out.extend(o.Faces)
        except Exception:
            out.append(f)
    return out


def _offset_faces(faces, d):
    """2D offset of flat faces (arc corners), merged; [] when it closes up."""
    out = []
    for f in faces:
        try:
            out += list(f.makeOffset2D(d, 0, False, False, False).Faces)
        except Exception:
            if d < 0:
                continue                  # shrank to nothing
            out.append(f)
    if len(out) > 1:
        fu = G.fuse2d(out)
        out = list(fu.Faces) if fu is not None else out
    return out


def reach_limit(region_faces, tool_r):
    """The part of a 2D waste region a round tool of radius tool_r can sweep (morphological opening): what's
    narrower than the tool, and sharp inside corners, stay."""
    if tool_r <= 1e-3 or not region_faces:
        return region_faces
    shrunk = _offset_faces(region_faces, -tool_r)
    return _offset_faces(shrunk, tool_r) if shrunk else []


def removal(stock_shape, model_shape, direction, which, tool_r=0.0):
    """Material an operation takes away (for previews and the simulation), global coords.
    which: 'outline' (outside the part's outline), 'pockets' (windows + pockets),
    'ends' (beyond the part's ends along the bar). tool_r: a round cutter's radius - it can't get into gaps
    narrower than itself or into sharp inside corners, so those stay."""
    r = regions(stock_shape, model_shape, direction)
    S, M = r["S"], r["M"]
    bb = _tbb(S)
    waste = S.cut(M)
    z0, z1 = bb.ZMin - 1, bb.ZMax + 1
    if which in ("outline", "file"):
        kp = prism(r["keeper"], z0, z1)
        res = waste.cut(kp) if kp else waste
        if which == "outline" and tool_r > 1e-3 and kp:
            # where the bit's centre can go: outside the part grown by the bit radius; it sweeps that grown back
            m = tool_r + 2.0 + max(bb.XLength, bb.YLength) * 0.05
            box = Part.Face(Part.makePolygon([App.Vector(bb.XMin - m, bb.YMin - m, 0),
                                              App.Vector(bb.XMax + m, bb.YMin - m, 0),
                                              App.Vector(bb.XMax + m, bb.YMax + m, 0),
                                              App.Vector(bb.XMin - m, bb.YMax + m, 0),
                                              App.Vector(bb.XMin - m, bb.YMin - m, 0)]))
            try:
                grown = _offset_faces(r["keeper"], tool_r)
                centre = box.cut(grown) if grown else box
                swept = _offset_faces(list(centre.Faces), tool_r)
                sp = prism(swept, z0, z1) if swept else None
                if sp is not None:
                    res = res.common(sp)
            except Exception:
                pass
        if which == "file" and r["windows"]:       # filing also finishes inside cut-outs
            wp = prism(r["windows"], z0, z1)
            if wp:
                try:
                    res = G.safe_fuse([res, waste.common(wp)]) if not res.isNull() else waste.common(wp)
                except Exception:
                    pass
    elif which == "pockets":
        pp = prism(reach_limit(r["opened"] or (r["windows"] + r["pockets"]), tool_r), z0, z1)
        res = waste.common(pp) if pp else Part.Shape()
    else:
        mb = _tbb(M)
        big = 10 * bb.DiagonalLength
        ends = []
        if mb.XMin > bb.XMin + 1e-3:
            ends.append(Part.makeBox(mb.XMin - bb.XMin + 1, big, big, App.Vector(bb.XMin - 1, -big / 2, -big / 2)))
        if mb.XMax < bb.XMax - 1e-3:
            ends.append(Part.makeBox(bb.XMax - mb.XMax + 1, big, big, App.Vector(mb.XMax, -big / 2, -big / 2)))
        res = waste.common(ends[0].fuse(ends[1:]) if len(ends) > 1 else ends[0]) if ends else Part.Shape()
    try:
        if res.Volume < 1e-6:
            return Part.Shape()
    except Exception:
        return Part.Shape()
    return G.xform(res, r["frame"].inverse())


def _template_pegs(plate, pegs, frame, p, warnings, notes):
    """Printed pegs / loose-pin holes for a template that sits on top of the part."""
    adds, cuts = [], []
    for pg in pegs:
        e = frame.multVec(pg["entry"])
        d = G.unit(frame.Rotation.multVec(pg["dir"]))
        seg = H.first_segment(plate, e, d, 40.0)      # a loose pin reaches a hole on a lower floor too
        if seg is None:
            if pg.get("auto") and not pg.get("optional"):
                notes.append("peg %s isn't under this template, so it isn't used" % pg["label"])
            elif not pg.get("optional"):
                warnings.append("Peg %s is not under the template - skipped." % pg["label"])
            continue
        lo, hi = seg
        if p.get("PegStyle", "Loose").startswith("Printed") and d.z > 0.9995 and lo < 3.0:
            L = max(1.5, min(p.get("PegLength", 6.0), pg["depth"] - 0.5))
            adds.append(GD.make_peg(pg["radius"] - p.get("PegClearance", 0.15), e + d * (lo + 0.5), -d, lo + 0.5 + L))
            notes.append("printed peg into %s" % pg["label"])
        else:
            cuts.append(Part.makeCylinder(pg["radius"] + p.get("HoleCompensation", 0.1), hi + 4, e - d * 2, d))
            notes.append("loose pin into %s (%s drill shank or dowel)" % (pg["label"], pg.get("pin_name", "")))
    if adds:
        plate = plate.fuse(adds)
    if cuts:
        plate = plate.cut(cuts)
    return plate


def _finish(j, frame, p, warnings, tag_pos=None):
    if p.get("Engrave", True) and p.get("SetupTag"):
        font = T.find_font()
        if font:
            bb = _tbb(j)
            pos = tag_pos or App.Vector(bb.XMin + 4, bb.YMin + 4, 0)
            j = T.engrave(j, [(p["SetupTag"], pos, 0.0, p.get("LabelHeight", 3.5) * 1.3, [])], font,
                          p.get("EngraveDepth", 0.6), warnings)
    try:
        j = j.removeSplitter()
    except Exception:
        pass
    return G.xform(j, frame.inverse())


def _side_lips(plate, r, p, frame, ztop):
    """No holes to peg into: lips down the stock's sides that the cut never touches (a slot in the middle of a bar
    leaves all four) - the datum sides touching the part, the far ones with the clearance. Returns (plate, sides)."""
    S, M = r["S"], r["M"]
    sb = _tbb(S)
    clr = p.get("Clearance", 0.25)
    wall = p.get("WallThickness", 4.0)
    cover = max(p.get("CoverDepth") or 4.0, 3.0)
    try:
        waste = S.cut(M)
    except Exception:
        return plate, []
    dhx, dhy = GD.datum_high(p, frame, sb)
    datum = ("+X" if dhx else "-X", "+Y" if dhy else "-Y")
    zl = max(sb.ZMin, sb.ZMax - cover)
    lips, sides = [], []
    V = App.Vector
    for side in ("-X", "+X", "-Y", "+Y"):
        if side == "-X":
            slab = Part.makeBox(0.3, sb.YLength, sb.ZLength, V(sb.XMin, sb.YMin, sb.ZMin))
        elif side == "+X":
            slab = Part.makeBox(0.3, sb.YLength, sb.ZLength, V(sb.XMax - 0.3, sb.YMin, sb.ZMin))
        elif side == "-Y":
            slab = Part.makeBox(sb.XLength, 0.3, sb.ZLength, V(sb.XMin, sb.YMin, sb.ZMin))
        else:
            slab = Part.makeBox(sb.XLength, 0.3, sb.ZLength, V(sb.XMin, sb.YMax - 0.3, sb.ZMin))
        try:
            if waste.common(slab).Volume > 0.01 or M.common(slab).Volume < 0.95 * slab.Volume:
                continue                           # the cut works on this side: never locate on it
        except Exception:
            continue
        g = 0.0 if side in datum else 2 * clr
        if side == "-X":
            lips.append(Part.makeBox(wall, sb.YLength, ztop - zl, V(sb.XMin - g - wall, sb.YMin, zl)))
        elif side == "+X":
            lips.append(Part.makeBox(wall, sb.YLength, ztop - zl, V(sb.XMax + g, sb.YMin, zl)))
        elif side == "-Y":
            lips.append(Part.makeBox(sb.XLength + 2 * wall, wall, ztop - zl, V(sb.XMin - wall, sb.YMin - g - wall, zl)))
        else:
            lips.append(Part.makeBox(sb.XLength + 2 * wall, wall, ztop - zl, V(sb.XMin - wall, sb.YMax + g, zl)))
        sides.append(side)
    if not lips:
        return plate, []
    # a lip only helps if it hangs from the plate: a strip of plate over each lip ties them on
    ties = []
    for lp in lips:
        b = _tbb(lp)
        ties.append(Part.makeBox(b.XLength, b.YLength, max(ztop - sb.ZMax, 0.5), V(b.XMin, b.YMin, sb.ZMax)))
    try:
        out = plate.fuse(lips + ties).cut(S)
        out = out.removeSplitter()
        if out.isValid() and out.Solids:
            big = max(out.Solids, key=lambda x: x.Volume)
            return big, sides
    except Exception:
        pass
    return plate, []


def profile_template(stock_shape, model_shape, direction, p, offset, insert=0.0, filing=False):
    """Plate the shape of the part's outline grown by `offset`, sitting on the part.
    Dremel: offset = (bushing OD - bit) / 2, the bushing runs round its edge.
    File:   offset = 0, filing=True: the printed edge IS the line (inside cut-outs get openings too). `insert` > 0
            would add slots for steel strips along straight edges - nothing uses that now (all-plastic jigs).
    Returns (shape, warnings, notes)."""
    warnings, notes = [], []
    r = regions(stock_shape, model_shape, direction)
    M, frame = r["M"], r["frame"]
    if not r["keeper"]:
        return Part.Shape(), ["Could not find the part's outline from this side."], notes
    T = p.get("TemplateThickness", 6.0)
    ztop = _tbb(M).ZMax
    faces = offset_faces(r["keeper"], offset, 0)
    plate = prism(faces, ztop, ztop + T)
    wins = []
    if (insert > 0 or filing) and r["windows"]:
        # filing: inside cut-outs (slots, windows) get an opening too
        wins = offset_faces(r["windows"], -offset, 0) if offset else list(r["windows"])
        cut_w = prism(wins, ztop - 1, ztop + T + 1)
        if cut_w is not None:
            plate = plate.cut(G.tools_of(cut_w))
    if insert > 0:
        slots = []
        edges = [(f, e, False) for f in faces for e in f.OuterWire.Edges] + \
            [(f, e, True) for f in wins for e in f.OuterWire.Edges]
        for f, e, inside_cut in edges:
            if not isinstance(e.Curve, Part.Line) or e.Length < 2 * insert + 6.0:
                continue
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            t = G.unit(b - a)
            n = Z.cross(t)
            mid = (a + b) * 0.5
            into = f.isInside(mid + n * 0.3, 1e-6, True)
            if into == inside_cut:            # the strip goes into the plastic
                n = -n
            m = insert + 1.0                  # stop short of the corners so the plate stays in one piece
            pts = [a + t * m, b - t * m, b - t * m + n * insert, a + t * m + n * insert]
            pts = [App.Vector(q.x, q.y, ztop - 1) for q in pts]
            slots.append(G.extrude(Part.Face(Part.makePolygon(pts + [pts[0]])), App.Vector(0, 0, T + 2)))
        if slots:
            plate = plate.cut(slots)
            if plate.Solids and len(plate.Solids) > 1:      # drop any crumbs
                big = max(x.Volume for x in plate.Solids)
                keep = [x for x in plate.Solids if x.Volume > 0.02 * big]
                plate = keep[0] if len(keep) == 1 else Part.makeCompound(keep)
            notes.append("glue or clamp a %.1f mm steel strip (at least %.0f mm tall) into each of the %d slots, "
                         "flush with the edge - file until the file rides on the steel" % (insert, T, len(slots)))
            n_soft = sum(1 for f, e, _ in edges if not isinstance(e.Curve, Part.Line) or e.Length < 2 * insert + 6.0)
            if n_soft:
                notes.append("%d curved or short edge(s) have no steel: file those lightly down to the plastic edge "
                             "with a half-round / needle file (plastic wears - stop as soon as it's flush)" % n_soft)
        else:
            warnings.append("No straight edges long enough for steel strips - the plastic edge is the guide.")
    elif filing:
        notes.append("all printed: file down to the template's edge all round - stop as soon as the file starts to "
                     "touch the plastic (go gently at the end: plastic wears)")
    plate = _template_pegs(plate, p.get("Pegs", []), frame, p, warnings, notes)
    if not p.get("Pegs"):
        plate, sides = _side_lips(plate, r, p, frame, ztop + T)
        if len(sides) >= 2 and any(x[1] == "X" for x in sides) and any(x[1] == "Y" for x in sides):
            notes.append("locates with lips on the part's sides the cut never touches (%s) - push it into that "
                         "corner before you clamp" % ", ".join(sides))
        else:
            warnings.append("No locating pegs: drill the holes first (so pegs can use them), or fix the template "
                            "with double-sided tape lined up with the scribed outline.")
    if r["windows"] and (insert > 0 or filing):
        notes.append("inside cut-outs: chain-drill them first, break out the webs, then file to the template's "
                     "edge round each opening")
    elif r["windows"]:
        notes.append("inside cut-outs are handled by a Pocket template")
    tiles = GD.split_for_bed(plate, [(frame.multVec(pg["entry"]), pg["radius"]) for pg in p.get("Pegs", [])],
                            p, warnings)
    if len(tiles) > 1:
        notes += [w[6:] for w in warnings if w.startswith("INFO: ")]
        warnings[:] = [w for w in warnings if not w.startswith("INFO: ")]
        plate = Part.makeCompound(tiles)       # shown where they go; each tile is its own STL
    return _finish(plate, frame, p, warnings), warnings, notes


def _step_down(local_stock):
    """How far below the stock's top (+Z here) its lowest upward-facing flat face is - a step sawn before this
    operation - or 0 for flat-topped stock."""
    try:
        top = _tbb(local_stock).ZMax
        low = top
        for f in local_stock.Faces:
            if type(f.Surface).__name__ != "Plane" or f.Area < 20.0:
                continue
            u0, u1, v0, v1 = f.ParameterRange
            if f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1)).z > 0.999:
                low = min(low, f.CenterOfMass.z)
        return max(0.0, top - low)
    except Exception:
        return 0.0


def _valid_pads(shape, frame):
    """A pad over a curved bit of waste (a scallop) can come out of the booleans as an invalid solid in some OCC
    builds - a broken STL. A pad with no lips is a flat prism (along the tool axis, +Z in the template's frame):
    rebuild it from its section halfway up."""
    try:
        if all(x.isValid() for x in shape.Solids):
            return shape
        return G.xform(_valid_local(G.xform(shape, frame)), frame.inverse())
    except Exception:
        return shape


def _valid_local(shape):
    sols = list(shape.Solids)
    out = []
    for x in sols:
        if x.isValid():
            out.append(x)
            continue
        fixed = None
        try:
            y = x.copy()
            y.fix(1e-4, 1e-4, 1e-3)
            if y.isValid():
                fixed = y
        except Exception:
            pass
        if fixed is None:
            try:
                b = _tbb(x)
                faces = G.section_faces(x, 0.5 * (b.ZMin + b.ZMax))
                if faces:
                    f = faces[0] if len(faces) == 1 else G.fuse2d(faces)
                    f.translate(App.Vector(0, 0, b.ZMin - 0.5 * (b.ZMin + b.ZMax)))
                    y = G.extrude(f, App.Vector(0, 0, b.ZMax - b.ZMin))
                    if y.isValid() and abs(y.Volume - abs(x.Volume)) <= 0.03 * abs(x.Volume) + 1.0:
                        fixed = y.Solids[0] if len(y.Solids) == 1 else y
            except Exception:
                pass
        out.append(fixed if fixed is not None else x)
    return Part.makeCompound(out) if len(out) > 1 else out[0]


def straightedge_template(stock_shape, model_shape, direction, p, offset):
    """Thin cap on the stock with the part's outline (shrunk by the tool's offset) cut out.
    Push a steel straightedge against an inside edge, clamp it, lift the template off and
    cut with the guard / shoe riding the straightedge."""
    r = regions(stock_shape, model_shape, direction)
    frame = r["frame"]
    cover = p.get("CoverDepth") or 4.0
    # a step already cut (a tenon sawn down before this) is lower than the stock's top: the cap comes down to
    # it too, or its pads float over the step and the straightedge has nothing to slide against there
    cover += _step_down(G.xform(stock_shape, frame))
    q = dict(p, GuideStyle="Bosses", MinStickout=0.0, TopThickness=p.get("TemplateThickness", 5.0),
             CoverDepth=cover, JigStyle="Cap", Pegs=[])
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    notes = []
    keep = offset_faces(r["keeper"], -offset, 2)    # (a missing tool offset is flagged by the operation)
    curved = sum(1 for f in r["keeper"] for e in f.OuterWire.Edges if not isinstance(e.Curve, Part.Line))
    if curved:
        notes.append("%d curved edge(s): a straightedge only does the straight ones - rough the curves by eye "
                     "outside the line, then finish them with a filing guide or Dremel template" % curved)
    if keep:
        bb = _tbb(r["S"])
        shape = shape.cut(G.xform(prism(keep, bb.ZMin - 50, bb.ZMax + 200), frame.inverse()))
        shape, tie_notes = _tie_pads(shape, r["S"], frame, dict(q, DatumEdgesOnly=p.get("DatumEdgesOnly"),
                                                                DatumPoint=p.get("DatumPoint")), p)
        notes += tie_notes
        # keep only pieces that sit over waste: a side lip along a face the part already has (a factory edge,
        # nothing to cut) would come off as a loose strip that marks nothing
        try:
            tall = Part.makeBox(bb.XLength, bb.YLength, bb.ZLength + 250, App.Vector(bb.XMin, bb.YMin, bb.ZMin - 50))
            waste = G.xform(tall.cut(prism(r["keeper"], bb.ZMin - 60, bb.ZMax + 210)), frame.inverse())
            sols = [x for x in shape.Solids if x.common(waste).Volume > 1.0]
            if sols and len(sols) < len(shape.Solids):
                shape = Part.makeCompound(sols) if len(sols) > 1 else sols[0]
        except Exception:
            pass
    shape = _valid_pads(shape, frame)
    tied = "__tied__" in notes
    notes = [n for n in notes if n != "__tied__"]
    notes.append("for each straight edge: slide the steel straightedge %sagainst the template's inside edge, clamp "
                 "it to the part, lift the template off, cut with the guard / shoe on the straightedge" % (
                     ("(up to %.0f mm thick - it passes under the template's ring) " % q["TopThickness"]) if tied
                     else ""))
    return shape, warnings, notes


def _tie_pads(shape, S, frame, q, p):
    """The outline cut leaves a pad over each corner of waste, and they'd print as loose pieces with nothing to
    locate them (the cap's lips - on the datum edges - come away with the outline). Give each pad lips down the
    stock's sides it reaches (only the datum sides when the far edges were cut by hand), and tie the pads together
    with a ring outside the stock on top of the plate - high enough for a steel straightedge lying on the part to
    pass under it - so the pads that reach no datum edge are located by the ones that do.
    Returns (shape, notes). If the tied template won't print as one piece (too big for the bed, or OCC can't make
    it clean), the pads stay separate - each with its own lips - and the ones that can't locate are named."""
    from ..output import printing as PRN
    notes = []
    try:
        sb = _tbb(S)
        loc = G.xform(shape, frame)
        lb = _tbb(loc)
        clr, wall = q["Clearance"], q["WallThickness"]
        dhx, dhy = GD.datum_high(q, frame, sb)
        only = bool(q.get("DatumEdgesOnly"))
        cover = max(q.get("CoverDepth") or 4.0, 3.0)
        datum = (("+X" if dhx else "-X"), ("+Y" if dhy else "-Y"))

        def lips(b):
            out, sides = [], []
            zl, zh = max(sb.ZMin, b.ZMin - cover), lb.ZMax
            for side in ("-X", "+X", "-Y", "+Y"):
                if only and side not in datum:
                    continue
                # the datum sides touch (you push the part into that corner); the far sides get 2 x clearance
                g = 0.0 if side in datum else 2 * clr
                if side == "-X" and b.XMin < sb.XMin + 0.5:
                    out.append(Part.makeBox(wall, b.YLength, zh - zl, App.Vector(sb.XMin - g - wall, b.YMin, zl)))
                elif side == "+X" and b.XMax > sb.XMax - 0.5:
                    out.append(Part.makeBox(wall, b.YLength, zh - zl, App.Vector(sb.XMax + g, b.YMin, zl)))
                elif side == "-Y" and b.YMin < sb.YMin + 0.5:
                    out.append(Part.makeBox(b.XLength, wall, zh - zl, App.Vector(b.XMin, sb.YMin - g - wall, zl)))
                elif side == "+Y" and b.YMax > sb.YMax - 0.5:
                    out.append(Part.makeBox(b.XLength, wall, zh - zl, App.Vector(b.XMin, sb.YMax + g, zl)))
                else:
                    continue
                sides.append(side)
            return out, sides

        def clean(sh):
            try:
                cut = sh.cut(S)               # never into the stock (a lip beside a step)
                # ... but the datum lips sit flush on the stock's faces, and that cut can quietly lose whole
                # pieces in real FreeCAD (a lip and half a pad gone): take it only if it removed just the overlap
                want = sh.Volume - sh.common(S).Volume
                if cut.isValid() and abs(cut.Volume - want) <= max(1.0, 0.002 * want):
                    sh = cut
            except Exception:
                pass
            try:
                sh = sh.removeSplitter()
            except Exception:
                pass
            return sh

        def ok(sh, bed):
            if sh is None or sh.isNull() or not sh.isValid() or len(sh.Solids) != 1:
                return False
            b = _tbb(sh)
            if not ((b.XLength <= bed[0] and b.YLength <= bed[1]) or (b.YLength <= bed[0] and b.XLength <= bed[1])):
                return False
            # and it must print as it is - a ring that has to bridge a long way, or prints on its side, is worse
            # than separate pads
            try:
                res = PRN.check(PRN.orient(sh, bed), bed, "", walls=False)
            except Exception:
                return False
            return not any(lv == "error" or (lv == "warn" and ("support" in m or "sag" in m)) for lv, m in res)

        bed = PRN.bed_size()
        pads = [so for so in loc.Solids if _tbb(so).ZMax >= lb.ZMax - 1e-3]
        # one piece: the pads, their lips, a ring round the outside and a strap from each pad out to it
        z0, z1 = lb.ZMax, lb.ZMax + 3.0
        a0 = Part.makeBox(sb.XLength + 2 * (2 * clr + wall), sb.YLength + 2 * (2 * clr + wall), z1 - z0,
                          App.Vector(sb.XMin - 2 * clr - wall, sb.YMin - 2 * clr - wall, z0))
        a1 = Part.makeBox(sb.XLength + 4 * clr, sb.YLength + 4 * clr, z1 - z0 + 2,
                          App.Vector(sb.XMin - 2 * clr, sb.YMin - 2 * clr, z0 - 1))
        extra = [a0.cut(a1)]
        located = 0
        for b_ in (_tbb(so) for so in pads):
            ls, sides = lips(b_)
            extra += ls
            located += bool(sides)
            cx, cy = 0.5 * (b_.XMin + b_.XMax), 0.5 * (b_.YMin + b_.YMax)
            x_side = sb.XMin - 2 * clr - wall if cx < 0.5 * (sb.XMin + sb.XMax) else sb.XMax + 2 * clr
            y_side = sb.YMin - 2 * clr - wall if cy < 0.5 * (sb.YMin + sb.YMax) else sb.YMax + 2 * clr
            xa, xb = (x_side, b_.XMax) if x_side < b_.XMin else (b_.XMin, x_side + wall)
            ya, yb = (y_side, b_.YMax) if y_side < b_.YMin else (b_.YMin, y_side + wall)
            w = min(wall + 2.0, b_.YLength)
            yy = b_.YMin if y_side < b_.YMin else b_.YMax - w
            extra.append(Part.makeBox(xb - xa, w, z1 - z0, App.Vector(xa, yy, z0)))
            w = min(wall + 2.0, b_.XLength)
            xx = b_.XMin if x_side < b_.XMin else b_.XMax - w
            extra.append(Part.makeBox(w, yb - ya, z1 - z0, App.Vector(xx, ya, z0)))
        one = None
        if located:
            try:
                one = G.checked_fuse(loc, extra)
                one = clean(one) if one is not None else None
                if one is None or len(one.Solids) != 1:
                    one = None                  # it didn't join up: separate pads below (the biggest piece alone
                    # was taken before - on real FreeCAD that was one corner pad, the lips and the rest gone)
                else:
                    one = one.Solids[0]
                    # the tie only adds plastic: every pad must still be in it whole (OCC can lose a piece)
                    for so in loc.Solids:
                        if one.common(so).Volume < 0.97 * so.Volume:
                            one = None
                            break
            except Exception:
                one = None
        if ok(one, bed):
            return G.xform(one, frame.inverse()), notes + ["__tied__"]
        # separate pads, each with its own lips
        out, lost = [], 0
        for so in loc.Solids:
            ls, sides = lips(_tbb(so))
            piece = so
            if ls:
                try:
                    t = G.checked_fuse(so, ls)
                    t = clean(t) if t is not None else None
                    if t is not None and t.isValid() and len(t.Solids) == 1:
                        piece = t.Solids[0]
                    else:
                        sides = []                  # the lips didn't go on: this piece doesn't locate
                except Exception:
                    pass
            if not sides:
                lost += 1
            out.append(piece)
        if lost:
            notes.append("%d of the template's %d pieces reach no %s edge to locate on - line %s up with your "
                         "scribed outline before you clamp the straightedge" % (
                             lost, len(out), "datum (factory)" if only else "stock", "it" if lost == 1 else "them"))
        sh = Part.makeCompound(out) if len(out) > 1 else out[0]
        return G.xform(sh, frame.inverse()), notes
    except Exception:
        return shape, notes
