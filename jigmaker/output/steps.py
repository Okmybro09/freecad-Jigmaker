"""The job as numbered steps 1, 2, 3 ... - one step per jig, and one per saw block (each block is one cut).

Each step is shown the way it's used on the bench: the jig standing as you'd clamp it, the part (as it is at that
point) sitting in it, what comes off in red and - for a saw block - the blade lying flat on the top face. The same
scenes draw the setup sheet's pictures and the FreeCAD steps view, laid out left to right in order."""
import FreeCAD as App
import Part

from ..doc import jig as JIG
from ..doc import operations as OPS
from ..doc import tree
from ..geom import base as G
from ..geom.bbox import tight as _tbb  # noqa: E402

JIG_RGB = (1.0, 0.55, 0.10)
SPACER_RGB = (0.95, 0.80, 0.25)
STOCK_RGB = (0.76, 0.77, 0.80)
WASTE_RGB = (0.90, 0.20, 0.15)
BLADE_RGB = (0.25, 0.55, 0.95)
GAP = 25.0


class Step(object):
    def __init__(self, number, jig, pieces, title, frame, block=None):
        self.number, self.jig, self.pieces, self.title, self.frame = number, jig, pieces, title, frame
        self.block = block          # saw / length block: index of its block piece (else None)

    def __repr__(self):
        return "<Step %d %s>" % (self.number, self.title)


def _frames(jig):
    """Per piece of the jig: its bench frame."""
    sols = list(jig.Shape.Solids) if not jig.Shape.isNull() else []
    fr = list(getattr(jig, "BenchFrames", None) or [])
    if fr and len(fr) == len(sols):
        try:
            return sols, [JIG.frame_of(t) for t in fr]
        except Exception:
            pass
    try:
        f = G.setup_frame(JIG.direction(jig), JIG.jig_stock(jig))
    except Exception:
        f = App.Placement()
    return sols, [f] * len(sols)


def jig_title(jig):
    return OPS.FAMILY_NAMES.get(jig.Family, jig.Family or "Jig")


def steps(job):
    """[Step] in shop order."""
    out = []
    jigs = [j for j in tree.jigs(job) if getattr(j, "Active", True) and not j.Shape.isNull()]
    for i, j in enumerate(jigs):
        sols, frames = _frames(j)
        names = list(getattr(j, "PieceNames", None) or [])
        blocks = [k for k, n in enumerate(names) if j.Family == "saw" and n.startswith("cut")
                  and not n.endswith("spacer")] if len(names) == len(sols) and getattr(j, "BenchFrames", None) else []
        if blocks:
            for b, k in enumerate(blocks):
                spacer = [m for m, n in enumerate(names) if n == names[k] + " spacer"]
                out.append(Step(len(out) + 1, j, [k] + spacer, "J%d saw block %d" % (i + 1, b + 1), frames[k], k))
        else:
            blk = 0 if (j.Family == "cutoff" and names[:1] == ["block"]) else None
            out.append(Step(len(out) + 1, j, list(range(len(sols))), "J%d %s" % (i + 1, jig_title(j).lower()),
                            frames[0] if frames else App.Placement(), blk))
    return out


class Box(object):
    """Bounding box of several shapes (FreeCAD's BoundBox.united isn't everywhere)."""

    def __init__(self, shapes):
        bbs = [_tbb(sh) for sh in shapes]
        self.XMin, self.YMin, self.ZMin = (min(b.XMin for b in bbs), min(b.YMin for b in bbs),
                                           min(b.ZMin for b in bbs))
        self.XMax, self.YMax, self.ZMax = (max(b.XMax for b in bbs), max(b.YMax for b in bbs),
                                           max(b.ZMax for b in bbs))
        self.XLength, self.YLength = self.XMax - self.XMin, self.YMax - self.YMin


def _top_z(block):
    """The block's top face: the highest face looking straight up that isn't a stop post's top."""
    from ..jigs.flushblock import POST_L, WALL
    best = None
    for f in block.Faces:
        try:
            u0, u1, v0, v1 = f.ParameterRange
            n = f.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
        except Exception:
            continue
        if n.z > 0.999 and f.Area > 1.5 * POST_L * WALL and (best is None or _tbb(f).ZMax > best):
            best = _tbb(f).ZMax
    return best if best is not None else _tbb(block).ZMax


def _removed(jig):
    shapes = []
    for o in jig.Operations or []:
        try:
            if o.Shape and not o.Shape.isNull() and o.Shape.Volume > 1e-3:
                shapes.append(o.Shape)
        except Exception:
            pass
    if not shapes:
        return None
    return shapes[0] if len(shapes) == 1 else Part.makeCompound(shapes)


def scene(step):
    """[(shape, rgb, alpha, role)] in bench coordinates, standing on z = 0, starting at x = 0."""
    j, F = step.jig, step.frame
    sols = list(j.Shape.Solids)
    try:
        stock = G.xform(JIG.jig_stock(j), F)
    except Exception:
        stock = None
    items = []
    for k in step.pieces:
        if k >= len(sols):
            continue
        piece = G.xform(sols[k], F)
        spacer = k != step.pieces[0] and step.block is not None
        items.append((piece, SPACER_RGB if spacer else JIG_RGB, 1.0 if spacer else 0.55, "spacer" if spacer else "jig"))
    waste = None
    if step.block is not None and stock is not None and step.block < len(sols):
        blk = G.xform(sols[step.block], F)
        top = _top_z(blk)
        sb = _tbb(stock)
        if j.Family == "cutoff":
            # what comes off at the first end: the stock above the top face
            above = Part.makeBox(sb.XLength + 2, sb.YLength + 2, max(sb.ZMax - top, 0.0) + 1,
                                 App.Vector(sb.XMin - 1, sb.YMin - 1, top))
            try:
                waste = stock.common(above) if sb.ZMax > top + 0.05 else None
            except Exception:
                waste = None
        else:
            rem = _removed(j)
            waste = G.xform(rem, F) if rem is not None else None
        # the blade, lying flat on the top face, coming in from +X (not when the end is only filed)
        from ..jigs.flushblock import SAW_MIN
        if waste is not None and (j.Family != "cutoff" or sb.ZMax - top >= SAW_MIN):
            bl = Part.makeBox(40.0, sb.YLength + 16.0, 0.6, App.Vector(sb.XMax - 3.0, sb.YMin - 8.0, top + 0.02))
            items.append((bl, BLADE_RGB, 0.45, "blade"))
    else:
        rem = _removed(j)
        waste = G.xform(rem, F) if rem is not None else None
    if stock is not None:
        try:
            show = stock.cut(waste) if waste is not None else stock
        except Exception:
            show = stock
        items.insert(0, (show, STOCK_RGB, 1.0, "part"))
    if waste is not None and not waste.isNull():
        items.append((waste, WASTE_RGB, 0.8, "waste"))
    # stand it on z = 0, start at x = 0
    bb = Box([it[0] for it in items]) if items else None
    if bb is not None:
        mv = App.Vector(-bb.XMin, -bb.YMin, -bb.ZMin)
        out = []
        for sh, rgb, a, role in items:
            s2 = sh.copy()
            s2.translate(mv)
            out.append((s2, rgb, a, role))
        items = out
    return items


def layout(job):
    """[(step, items, label point)]: every step's scene in a row, left to right, in order."""
    out, x = [], 0.0
    for st in steps(job):
        items = scene(st)
        if not items:
            continue
        bb = Box([it[0] for it in items])
        moved = []
        for sh, rgb, a, role in items:
            s2 = sh.copy()
            s2.translate(App.Vector(x, 0, 0))
            moved.append((s2, rgb, a, role))
        out.append((st, moved, App.Vector(x + bb.XLength / 2.0, bb.YLength / 2.0, bb.ZMax + 12.0)))
        x += bb.XLength + GAP
    return out


def instructions(job, step):
    """What to do at this step, in order: (heading, [lines]) - what it locates on, then the jig's own steps."""
    from ..plan import shopsteps as SS
    from . import sheet as SHEET
    j = step.jig
    lines = []
    try:
        has_length = any(x.Family == "cutoff" for x in tree.jigs(job))
        where, hold, push, acc = SHEET._locates(j, has_length)
        if where:
            lines.append("Locates on: %s." % where)
            lines.append("Push: %s." % push)
            lines.append("Hold it: %s." % hold)
    except Exception:
        pass
    notes = list(j.Notes or [])
    if step.block is not None and j.Family == "saw" and notes:
        blocks = [n for n in notes if n.startswith("block ")]
        k = sum(1 for s in steps(job) if s.jig is j and s.number < step.number)
        if k < len(blocks):
            lines.append(blocks[k][0].upper() + blocks[k][1:].rstrip(".") + ".")
        if k == len(blocks) - 1 and notes[-1] not in blocks:
            lines.append(notes[-1].rstrip(".") + ".")
    else:
        tag = step.title.split(" ")[0] + " "
        try:
            own = [x for x in SS.steps(job) if x.startswith(tag)]
        except Exception:
            own = []
        lines += own or [n + "." for n in notes]
    try:
        acc = SHEET._locates(j, False)[3]
        if acc:
            lines.append("Expect: %s." % acc)
    except Exception:
        pass
    return "%d. %s" % (step.number, step.title[0].upper() + step.title[1:]), lines


VIEW_GROUP = "JigMakerSteps"


def build_view(job, doc=None):
    """The steps laid out left to right in a 'Jig steps' group (display only - nothing links to it, recomputing
    doesn't touch it). Returns [(step, [objects])]. An earlier steps view of the document is replaced."""
    doc = doc or job.Document
    clear_view(doc)
    grp = doc.addObject("App::DocumentObjectGroup", VIEW_GROUP)
    grp.Label = "Jig steps (view only - delete any time)"
    out = []
    for st, items, label_at in layout(job):
        objs = []
        for k, (sh, rgb, alpha, role) in enumerate(items):
            o = doc.addObject("Part::Feature", "Step%d_%s" % (st.number, role))
            o.Label = "%d %s" % (st.number, role)
            o.Shape = sh
            grp.addObject(o)
            vo = getattr(o, "ViewObject", None)
            if vo is not None:
                try:
                    vo.ShapeColor = rgb
                    vo.Transparency = int(round((1.0 - alpha) * 100))
                    vo.LineColor = (0.2, 0.2, 0.2) if role in ("jig", "spacer") else rgb
                    vo.Selectable = False
                except Exception:
                    pass
            objs.append(o)
        try:
            a = doc.addObject("App::Annotation", "Step%d_label" % st.number)
            a.LabelText = ["%d" % st.number, st.title]
            a.Position = label_at
            grp.addObject(a)
            vo = getattr(a, "ViewObject", None)
            if vo is not None:
                try:
                    vo.FontSize = 18
                    vo.TextColor = (0.1, 0.1, 0.1)
                except Exception:
                    pass
            objs.append(a)
        except Exception:
            pass
        out.append((st, objs))
    return out


def clear_view(doc):
    g = doc.getObject(VIEW_GROUP)
    if g is None:
        return
    for o in list(getattr(g, "Group", []) or []):
        try:
            doc.removeObject(o.Name)
        except Exception:
            pass
    try:
        doc.removeObject(g.Name)
    except Exception:
        pass
