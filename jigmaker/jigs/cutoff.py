"""Length jig (cut to length): a sleeve the bar slides into, with a slot at each end of the part.

How it's used - both ends come from ONE rigid jig, so the length is right however the raw bar ends look:
  1. slide the bar in to the end stop and clamp sleeve + bar together;
  2. scribe round the bar along each slot's INNER wall (the side toward the part) - those lines are the
     finished ends; carry them round the underside with a square;
  3. saw each end with the blade pressed against the slot's OUTER wall - the cut lands just outside the line;
  4. file each end down to its scribed line, checking it with a square.
The saw never has to be steered: the slot's outer wall steers it, the scribed line sets the size."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from . import guide as GD

MIN_SCRIBE = 0.3        # less extra than this: no slot, just file the end flat


def end_slots(part_lo, part_hi, stock_lo, stock_hi, kerf, allowance):
    """Where the slots go along the bar: [(near wall, far wall, end name, extra, sawn?)] and the ends too close
    to the bar's end for a slot [(end name, extra)]. A sawn slot is allowance + kerf wide: its inner wall is the
    finished end (scribe there), the blade rides its outer wall so the cut leaves `allowance` to file."""
    w = allowance + kerf
    slots, short = [], []
    for name, line, out, extra in (("far", part_hi, +1, stock_hi - part_hi), ("near", part_lo, -1, part_lo - stock_lo)):
        if extra >= w + 1.0:
            width, sawn = w, True
        elif extra >= MIN_SCRIBE:
            width, sawn = min(0.8, extra), False
        else:
            if extra > 0.05:
                short.append((name, extra))
            continue
        a, b = sorted((line, line + out * width))
        slots.append((a, b, name, extra, sawn))
    return slots, short


def ends_of(stock_shape, model_shape, direction, kerf, allowance):
    """end_slots() for a part in its stock, along the bar (the cut-to-length jig's own frame)."""
    frame = G.setup_frame(direction, stock_shape)
    sb, mb = G.xform(stock_shape, frame).BoundBox, G.xform(model_shape, frame).BoundBox
    return end_slots(mb.XMin, mb.XMax, sb.XMin, sb.XMax, kerf, allowance)


def how_to(found, short, allowance):
    """What to do at each end, matching the slots the jig really has: saw-then-file where there's enough
    extra to saw, file straight to the scribed line where there isn't. (program line, shop step)"""
    by = {"near": None, "far": None}
    for _a, _b, name, extra, sawn in found:
        by[name] = ("saw" if sawn else "file", extra)
    for name, extra in short:
        by[name] = ("flat", extra)
    kinds = {v[0] for v in by.values() if v}
    if kinds == {"saw"}:
        return ("saw with the blade pressed on the slot's outer wall, then file each end down to its line (%.1f mm)"
                % allowance)
    parts = []
    for name in ("near", "far"):
        if not by[name]:
            continue
        k, extra = by[name]
        if k == "saw":
            parts.append("saw the %s end with the blade pressed on its slot's outer wall and file it to the line" % name)
        elif k == "file":
            parts.append("file the %s end straight down to its line (only %.1f mm extra - not worth sawing)"
                         % (name, extra))
        else:
            parts.append("file the %s end flat and square (only %.2f mm extra)" % (name, extra))
    return "; ".join(parts) if parts else "nothing to cut - the stock is already the part's length"


def cutoff_sleeve(stock_shape, model_shape, direction, p, kerf, allowance):
    """Sleeve the bar slides into (end stop = where the bar goes in) with a scribe / saw slot at each end of the
    part. Returns (shape, warnings, notes)."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    M = G.xform(model_shape, frame)
    sb, mb = S.BoundBox, M.BoundBox
    q = dict(p, JigStyle="Sleeve", GuideStyle="Bosses", MinStickout=0.0,
             TopThickness=p.get("TemplateThickness", 6.0), Pegs=[])
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    big = 10 * sb.DiagonalLength
    found, short = end_slots(mb.XMin, mb.XMax, sb.XMin, sb.XMax, kerf, allowance)
    notes, boxes = [], []
    for a, b, name, extra, sawn in found:
        boxes.append(Part.makeBox(b - a, big, big, App.Vector(a, -big / 2, sb.ZMin - 0.6)))
        inner = a if name == "far" else b
        if sawn:
            notes.append("%s end (%.1f mm extra): scribe along the slot's inner wall, %.1f mm from the bar's end; "
                         "saw with the blade against the outer wall; file down to the line (%.1f mm)"
                         % (name, extra, inner - sb.XMin if name == "near" else sb.XMax - inner, allowance))
        else:
            notes.append("%s end (only %.1f mm extra - not worth sawing): scribe along the slot's inner wall, then "
                         "file down to the line" % (name, extra))
    for name, extra in short:
        notes.append("%s end: only %.2f mm extra - file it flat and square, no scribing needed" % (name, extra))
    if not boxes:
        if short:
            warnings.append("Only %s mm of extra bar past the part - nothing to saw or scribe. File the ends flat, or "
                            "set the stock's Length allowance to %.0f mm or more to cut it from a longer bar."
                            % (" / ".join("%.1f" % e for _, e in short), math.ceil(allowance + kerf + 1.0) * 2))
        else:
            warnings.append("The stock is already the part's length - nothing to cut off. Delete this operation, "
                            "or give the stock some Length allowance if you're cutting it from a longer bar.")
        return shape, warnings, notes
    if found:
        notes.insert(0, "Slide the bar in to the end stop and clamp the sleeve and bar together. Scribe round the bar "
                        "along each slot's inner wall (top and both sides; carry the line under with a square). Then "
                        "%s - both ends come from this one jig, so the length is right"
                        % how_to(found, short, allowance))
    slot = boxes[0].fuse(boxes[1:]) if len(boxes) > 1 else boxes[0]
    return shape.cut(G.xform(slot, frame.inverse())), warnings, notes
