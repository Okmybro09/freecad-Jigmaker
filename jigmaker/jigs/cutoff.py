"""Cut-off sleeve: the bar slides in to an end stop; saw slots at the part's ends."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from . import guide as GD


def cutoff_sleeve(stock_shape, model_shape, direction, p, kerf, allowance):
    """Sleeve the bar slides into (end stop = datum) with a saw slot at each end of the part."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(model_shape, frame)
    sb, mb = S.BoundBox, M.BoundBox
    q = dict(p, JigStyle="Sleeve", GuideStyle="Bosses", MinStickout=0.0,
             TopThickness=p.get("TemplateThickness", 6.0), Pegs=[])
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    notes, slots = [], []
    w = kerf + 0.4
    big = 10 * sb.DiagonalLength
    need = allowance + w + 1.0                 # file allowance + slot + 1 mm of plastic past it
    short = []
    for x, side, extra in ((mb.XMax + allowance + w / 2, "far", sb.XMax - mb.XMax),
                           (mb.XMin - allowance - w / 2, "near", mb.XMin - sb.XMin)):
        if sb.XMin + 1.0 < x - w / 2 and x + w / 2 < sb.XMax - 1.0:
            slots.append(Part.makeBox(w, big, big, App.Vector(x - w / 2, -big / 2, sb.ZMin - 0.6)))
            notes.append("saw slot at %.1f mm from the end stop (%s end of the part, %.1f mm left to file)"
                         % (x - (sb.XMin), side, allowance))
        elif extra > 0.05:
            short.append((side, extra))
    for side, extra in short:
        notes.append("%s end: only %.1f mm extra - too little to saw; file or sand it down to the line"
                     % (side, extra))
    if not slots:
        if short:
            warnings.append("Only %s mm of extra bar past the part - too little for a saw cut (needs about %.0f mm "
                            "each end). File / sand the ends to length, or set the stock's Length allowance to "
                            "%.0f mm or more if you want to saw them."
                            % (" / ".join("%.1f" % e for _, e in short), math.ceil(need), math.ceil(need + 1)))
        else:
            warnings.append("The stock is already the part's length - nothing to cut off. Delete this operation, "
                            "or give the stock some Length allowance if you're cutting it from a longer bar.")
        return shape, warnings, notes
    slot = slots[0].fuse(slots[1:]) if len(slots) > 1 else slots[0]
    return shape.cut(G.xform(slot, frame.inverse())), warnings, notes
