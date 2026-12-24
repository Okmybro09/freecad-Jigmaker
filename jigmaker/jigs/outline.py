"""Outline templates: Dremel profile templates, filing guides (the printed edge on the line) and straightedge
templates for an angle grinder / jigsaw. All in the setup frame (tool direction = +Z)."""
import FreeCAD as App
import Part

from ..geom import base as G
from ..geom.base import Z
from ..geom import holes as H
from ..geom import text as T
from . import guide as GD


def regions(stock_shape, model_shape, direction):
    """Outline and pocket regions of the part seen from the tool side (local frame).
    Returns dict(frame, S, M, keeper=[faces], windows=[faces], pockets=[faces])."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(H.fill_holes(model_shape), frame)
    mb = M.BoundBox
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
        stop = G.fuse2d([flat_faces(Part.Face(f.OuterWire), 0.0) for f in G.section_faces(S, S.BoundBox.ZMax - 1e-3)])
        mtop = G.fuse2d([flat_faces(f, 0.0) for f in G.section_faces(M, mb.ZMax - 1e-3)])
        if stop is not None:
            diff = stop.cut(mtop) if mtop is not None else stop
            opened = [f for f in diff.Faces if f.Area > 1.0]
            if mb.ZMax < S.BoundBox.ZMax - 1e-3:       # part lower than the stock: all of it is opened
                opened = [stop] if not opened else opened
    except Exception:
        opened = []
    return dict(frame=frame, S=S, M=M, keeper=keeper, windows=windows, pockets=pockets, opened=opened)


def flat_faces(face, z):
    f = face.copy()
    f.translate(App.Vector(0, 0, z - f.BoundBox.ZMin))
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
    bb = S.BoundBox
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
        mb = M.BoundBox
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
            bb = j.BoundBox
            pos = tag_pos or App.Vector(bb.XMin + 4, bb.YMin + 4, 0)
            j = T.engrave(j, [(p["SetupTag"], pos, 0.0, p.get("LabelHeight", 3.5) * 1.3, [])], font,
                          p.get("EngraveDepth", 0.6), warnings)
    try:
        j = j.removeSplitter()
    except Exception:
        pass
    return G.xform(j, frame.inverse())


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
    ztop = M.BoundBox.ZMax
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


def straightedge_template(stock_shape, model_shape, direction, p, offset):
    """Thin cap on the stock with the part's outline (shrunk by the tool's offset) cut out.
    Push a steel straightedge against an inside edge, clamp it, lift the template off and
    cut with the guard / shoe riding the straightedge."""
    r = regions(stock_shape, model_shape, direction)
    frame = r["frame"]
    q = dict(p, GuideStyle="Bosses", MinStickout=0.0, TopThickness=p.get("TemplateThickness", 5.0),
             CoverDepth=p.get("CoverDepth") or 4.0, JigStyle="Cap", Pegs=[])
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    notes = []
    keep = offset_faces(r["keeper"], -offset, 2)    # (a missing tool offset is flagged by the operation)
    curved = sum(1 for f in r["keeper"] for e in f.OuterWire.Edges if not isinstance(e.Curve, Part.Line))
    if curved:
        notes.append("%d curved edge(s): a straightedge only does the straight ones - rough the curves by eye "
                     "outside the line, then finish them with a filing guide or Dremel template" % curved)
    if keep:
        bb = r["S"].BoundBox
        shape = shape.cut(G.xform(prism(keep, bb.ZMin - 50, bb.ZMax + 200), frame.inverse()))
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
    notes.append("for each straight edge: slide the steel straightedge against the template's inside edge, "
                 "clamp it to the part, lift the template off, cut with the guard / shoe on the straightedge")
    return shape, warnings, notes
