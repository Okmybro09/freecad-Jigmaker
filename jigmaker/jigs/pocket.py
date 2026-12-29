"""Dremel pocket templates: an opening over every pocket / step / window to clear down to its floor."""
import FreeCAD as App
import Part

from ..geom import base as G
from .outline import flat_faces, offset_faces, prism, regions
from ..geom import holes as H
from . import guide as GD
from ..geom.faces import face_frame, face_points, side_name, face_by_name
from ..geom.bbox import tight as _tbb  # noqa: E402


def pocket_regions(stock_shape, model_shape, direction, names):
    """Pockets / steps chosen by their floor faces. For each floor (a flat face of the part looking
    towards the tool side) the waste above it that touches it is cleared - nothing else.
    Returns dict(removal=global shape, openings=[local flat faces], depths=[mm], warnings=[...])."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(H.fill_holes(model_shape), frame)
    top = _tbb(S).ZMax
    waste = S.cut(M)
    chunks, openings, depths, warnings = [], [], [], []
    for nm in names:
        fg = face_by_name(model_shape, nm)
        if fg is None or not isinstance(fg.Surface, Part.Plane):
            warnings.append("%s is not a flat face of the part - pick the floor of the pocket or step." % nm)
            continue
        f = G.xform(fg, frame)
        c, n = face_frame(f)
        if abs(n.z) < 1e-6:
            # a wall: the opening it looks into (a through window has no floor to pick)
            probes = [q + n * 0.3 for q in face_points(f)]
            got = [x for x in waste.Solids if any(x.isInside(q, 1e-6, True) for q in probes)]
            sb = _tbb(S)
            got = [x for x in got if _tbb(x).XMin > sb.XMin + 1e-3 and _tbb(x).XMax < sb.XMax - 1e-3
                   and _tbb(x).YMin > sb.YMin + 1e-3 and _tbb(x).YMax < sb.YMax - 1e-3]
            if not got:
                # an outside face of the part with stock beyond it (filing / cutting the bar to size): it faces
                # sideways from this operation's side - say which side to set instead
                side = G.side_name(frame.inverse().Rotation.multVec(n)) if hasattr(G, "side_name") else None
                if side:
                    warnings.append("%s faces %s, not the side this works from - to bring it to size set the "
                                    "operation's side (Direction) to %s, one operation per face." % (nm, side, side))
                else:
                    warnings.append("%s is a wall of an opening that runs out to the edge of the stock - pick the "
                                    "opening's floor instead." % nm)
                continue
            for x in got:
                if any(abs(x.Volume - y.Volume) < 1e-6 for y in chunks):
                    continue
                chunks.append(x)
                depths.append(top - _tbb(x).ZMin)
                openings += [flat_faces(Part.Face(sf.OuterWire), 0.0) for sf in G.section_faces(x, top - 1e-3)]
            continue
        if n.z < 1 - 1e-6:
            warnings.append("%s doesn't face the Direction side - pick a floor you can see from %s, or change "
                            "Direction." % (nm, side_name(G.unit(direction))))
            continue
        zf = c.z
        # only straight above the floor: an oversize border round the part is connected waste
        # too, but it isn't this pocket
        col = prism([flat_faces(Part.Face(f.OuterWire), 0.0)], zf, top + 1)
        above = waste.common(col) if col else Part.Shape()
        probes = [q + App.Vector(0, 0, 0.05) for q in face_points(f)]
        got = [x for x in above.Solids if any(x.isInside(q, 1e-6, True) for q in probes)]
        if not got:
            warnings.append("%s has no stock above it - nothing to clear there." % nm)
            continue
        for x in got:
            if any(abs(x.Volume - y.Volume) < 1e-6 and (x.CenterOfMass - y.CenterOfMass).Length < 1e-6
                   for y in chunks):
                continue
            chunks.append(x)
            depths.append(top - zf)
            sec = G.section_faces(x, top - 1e-3)
            openings += [flat_faces(Part.Face(sf.OuterWire), 0.0) for sf in sec]
    removal = Part.Shape()
    if chunks:
        loc = chunks[0] if len(chunks) == 1 else Part.makeCompound(chunks)
        removal = G.xform(loc, frame.inverse())
    return dict(removal=removal, openings=openings, depths=depths, warnings=warnings)


def pocket_template(stock_shape, model_shape, direction, p, offset, faces=None):
    """Cap over the stock with openings for every pocket / window, grown by `offset`.
    faces = floors chosen on the part: only those pockets / steps get openings.
    Returns (shape, warnings, notes)."""
    r = regions(stock_shape, model_shape, direction)
    frame = r["frame"]
    pre = []
    if faces:
        pr = pocket_regions(stock_shape, model_shape, direction, faces)
        pre = pr["warnings"]
        openings = offset_faces(pr["openings"], offset, 0)
    else:
        openings = offset_faces(r["opened"] or (r["pockets"] + r["windows"]), offset, 0)
    q = dict(p, GuideStyle="Bosses", MinStickout=0.0, TopThickness=p.get("TemplateThickness", 6.0),
             CoverDepth=p.get("CoverDepth") or 4.0, JigStyle="Cap")
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    notes = [w[6:] for w in warnings if w.startswith("INFO: ")]
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    warnings = pre + warnings
    if not openings:
        return shape, warnings + ["Nothing to clear from this side (no pockets, windows or steps)."], notes
    bb = _tbb(r["S"])
    cut = prism(openings, bb.ZMin - 50, bb.ZMax + 200)
    shape = shape.cut(G.xform(cut, frame.inverse()))
    notes.append("%d opening(s) (pockets, windows, steps): run the bushing round the inside of each, clearing the "
                 "middle as you go; open sides run off the edge of the stock" % len(openings))
    return shape, warnings, notes
