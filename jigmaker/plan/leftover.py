"""What's left for the hand after the whole program: stock proud of the part's sides (file / sand to size) and
waste inside the part's outline that no operation removes (named, with advice)."""
import FreeCAD as App
import Part

from ..doc import operations as OPS
from ..doc import tree
from ..geom import base as G
from ..geom import holes as H
from ..doc.props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402

SIDE_WORDS = (("top", 2, 1), ("bottom", 2, -1), ("right end (+X)", 0, 1), ("left end (-X)", 0, -1),
              ("back (+Y)", 1, 1), ("front (-Y)", 1, -1))
UNCUT = "isn't cut by any operation"


def parts(job):
    """(sides [(word, mm)], pieces [(volume, kind)]) - kind 'corner' for waste outside a rounded / chamfered
    edge (filed round by hand), 'hand:<what>' for waste an operation leaves for the hand, 'inner' for the rest."""
    st, m = job.Stock, job.Model
    if st is None or m is None or st.Shape.isNull():
        return [], []
    final = st.Shape
    cutters = []
    for o in tree.active_operations(job):
        # drills count here (a slot end drilled from the side, chain holes) though later operations don't see them
        if OPS.removes_material(o) or "drill" in o.Proxy.FAMILIES:
            try:
                if not o.Shape.isNull() and o.Shape.Volume > 1e-3:
                    cutters += G.tools_of(o.Shape)
            except Exception:
                pass
    if cutters:
        try:
            final = final.cut(cutters)
        except Exception:
            pass
    M = H.fill_holes(part_shape(m))
    fb, mb = _tbb(final), _tbb(M)
    sides = []
    for word, ax, sg in SIDE_WORDS:
        f_ = (fb.XMax, fb.YMax, fb.ZMax)[ax] if sg > 0 else (fb.XMin, fb.YMin, fb.ZMin)[ax]
        m_ = (mb.XMax, mb.YMax, mb.ZMax)[ax] if sg > 0 else (mb.XMin, mb.YMin, mb.ZMin)[ax]
        if (f_ - m_) * sg > 0.05:
            sides.append((word, (f_ - m_) * sg))
    hand = []
    for o in tree.active_operations(job):
        try:
            hand += o.Proxy.hand_regions(o)
        except Exception:
            pass
    pieces = []
    try:
        box = Part.makeBox(mb.XLength, mb.YLength, mb.ZLength, App.Vector(mb.XMin, mb.YMin, mb.ZMin))
        for x in final.cut(M).common(box).Solids:
            if x.Volume < 0.05:
                continue
            what = next((w for reg, w in hand if x.common(reg).Volume > 0.5 * x.Volume), None)
            if what:
                pieces.append((x.Volume, "hand:" + what))
                continue
            b = _tbb(x)
            # on two outer faces of the part's box at once and small across: an edge round / chamfer
            outer = sum(1 for lo, hi, mlo, mhi in ((b.XMin, b.XMax, mb.XMin, mb.XMax), (b.YMin, b.YMax, mb.YMin, mb.YMax),
                                                   (b.ZMin, b.ZMax, mb.ZMin, mb.ZMax))
                        if abs(lo - mlo) < 0.05 or abs(hi - mhi) < 0.05)
            thin = sorted((b.XLength, b.YLength, b.ZLength))[1] < EDGE_SKIN
            corner = outer >= 2 and (thin or _on_edges(x, mb))
            pieces.append((x.Volume, "corner" if corner else "inner"))
    except Exception:
        pass
    return sides, pieces


EDGE_SKIN = 6.0     # mm: waste this close to two of the part's outside faces at once is an edge round / chamfer


def _on_edges(x, mb):
    """Waste lying along the part box's edges only - every bit of it within EDGE_SKIN of two outside faces at once
    (a 0.5 mm chamfer round the top joins the four rounded corners into one ring as big as the part: still edge
    work for the file, not a step or pocket). A step or pocket reaches in from one face only."""
    s = EDGE_SKIN
    lo = (mb.XMin, mb.YMin, mb.ZMin)
    ln = (mb.XLength, mb.YLength, mb.ZLength)
    cores = []
    for keep in range(3):           # far from the faces across the other two axes (any distance along `keep`)
        o, d = list(lo), list(ln)
        ok = True
        for k in range(3):
            if k == keep:
                o[k] -= 1.0
                d[k] += 2.0
            elif ln[k] > 2 * s + 1e-6:
                o[k] += s
                d[k] -= 2 * s
            else:
                ok = False          # too thin across this axis: everything is near both its faces
        if ok:
            cores.append(Part.makeBox(d[0], d[1], d[2], App.Vector(*o)))
    if not cores:
        return False                # under 2 x EDGE_SKIN across two ways (a thin round bar): can't tell
    try:
        inside = sum(x.common(c).Volume for c in cores)
    except Exception:
        return False
    return inside <= 0.02 * x.Volume + 0.05


def summary(job):
    """(sides, inner volume)."""
    sides, pieces = parts(job)
    return sides, sum(v for v, _ in pieces)


def chain_webs(job):
    """(volume roughed out by chain-drill operations, [their labels])."""
    vol, labels = 0.0, []
    for o in tree.active_operations(job):
        if not isinstance(o.Proxy, OPS.ChainDrill):
            continue
        v = o.Proxy.roughed_out(o) if o.Faces else o.Proxy.web_volume(o)
        if v > 0:
            vol += v
            labels.append(o.Label)
    return vol, labels


def advice(job, inner, skip_hand=False):
    """What to say about waste inside the outline no operation takes away. skip_hand: leave out hand work an
    operation already lists in its own shop step."""
    try:
        _, pieces = parts(job)
    except Exception:
        pieces = []
    corner = sum(v for v, k in pieces if k == "corner")
    handv = sum(v for v, k in pieces if k.startswith("hand:"))
    rest = inner - corner - handv if pieces else inner
    if skip_hand:
        pieces = [x for x in pieces if not x[1].startswith("hand:")]
        if rest <= 1.0 and corner <= 1.0:
            return ""
    msgs = []
    if rest > 1.0:
        msgs.append(_inner(job, rest))
    hands = sorted({k[5:] for v, k in pieces if k.startswith("hand:")})
    if hands:
        msgs.append(("Then f" if msgs else "F") + "ile " + " and ".join(hands) + " by hand (about %.0f mm3)." % handv)
    if corner > 1.0:
        msgs.append(("Then f" if msgs else "F") + "ile the rounded / chamfered outside edges to the line (about "
                    "%.0f mm3 on the corners): mark the radius on the end, file a flat chamfer, then roll the file "
                    "round it." % corner)
    return " ".join(msgs) if msgs else _inner(job, inner)


def _inner(job, inner):
    vol, labels = chain_webs(job)
    if labels and inner <= 1.05 * vol:
        return ("Still to remove: the webs left between the chain-drilled holes (%s, about %.0f mm3) - knock them "
                "out with a small chisel or nip them with pliers, then file the walls and floor to the line (a "
                "safe-edge file keeps the next wall clean)." % (", ".join(labels), inner))
    extra = (" Part of it is the webs between the chain-drilled holes (%s): break them out and file to the line."
             % ", ".join(labels)) if labels else ""
    try:
        from . import advisor
        rd = advisor.plan(part_shape(job.Model))["round"]
        diam = sorted({round(2 * r, 2) for r, _, _ in rd["cyl"]}) if rd else []
    except Exception:
        diam = []
    if len(diam) > 1:
        return ("Still to remove: about %.0f mm3 inside the part's outline %s - the smaller diameter(s) (Ø%s) need "
                "a lathe; Jig Maker doesn't plan turning. Have them turned, or make the part one diameter.%s"
                % (inner, UNCUT, ", Ø".join("%g" % d for d in diam[:-1]), extra))
    return ("Still to remove: about %.0f mm3 inside the part's outline %s (a step, pocket or window?) - add a Saw "
            "cut, Chain drill or Dremel pocket for it (pick its floor, or one wall of a through window).%s"
            % (inner, UNCUT, extra))
