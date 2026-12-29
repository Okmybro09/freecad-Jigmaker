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
            thin = sorted((b.XLength, b.YLength, b.ZLength))[1] < 6.0
            pieces.append((x.Volume, "corner" if outer >= 2 and thin else "inner"))
    except Exception:
        pass
    return sides, pieces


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
