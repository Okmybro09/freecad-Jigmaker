"""Cut to length. Normally the length block (bottom of this file, see flushblock): two sockets, every end cut
flush with one top face. Parts too long for a socket get the slotted sleeve described here:
a sleeve the bar slides into, with a slot at each end of the part.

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
from . import flushblock as FB
from . import guide as GD
from ..geom.bbox import tight as _tbb  # noqa: E402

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
    sb, mb = _tbb(G.xform(stock_shape, frame)), _tbb(G.xform(model_shape, frame))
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
    sb, mb = _tbb(S), _tbb(M)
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


# ====================================================================== the length block (1.7)

MAX_BLOCK = 240.0       # taller than this (part + plug + floor) - fall back to the slotted sleeve


def block_plan(stock_shape, model_shape, direction, one_end=False):
    """Where the length block's sockets go: (frame, L, extra, plug, stick) or None if the stock isn't longer than
    the part. frame stands the bar on end (bar axis up); the plug is how much deeper socket 1 is than socket 2
    (half the extra, so each end loses the same); stick = how much stands above the top face at each end.
    one_end (a part you have): if one end is already the finished end, all the extra is at the other - plug 0,
    one socket, the finished end down, stick = what stands up at the other end."""
    fr = G.setup_frame(direction, stock_shape)
    inv = fr.inverse()
    axis = G.unit(inv.Rotation.multVec(App.Vector(1, 0, 0)))
    # the bar runs where the stock sticks out past the part most (the frame's long side isn't always it: a 25 mm
    # length of Ø40 tube lies across its own axis)
    try:
        sbw, mbw = _tbb(stock_shape), _tbb(model_shape)
        ext = [(sbw.XLength - mbw.XLength, 0), (sbw.YLength - mbw.YLength, 1), (sbw.ZLength - mbw.ZLength, 2)]
        ex, ix = max(ext)
        if ex >= 0.05:
            axis = App.Vector(*[1.0 if i == ix else 0.0 for i in range(3)])
    except Exception:
        pass
    F = FB.frame_for(axis, G.unit(direction))
    sb, mb = _tbb(G.xform(stock_shape, F)), _tbb(G.xform(model_shape, F))
    L = mb.ZLength
    extra = sb.ZLength - L
    if extra < 0.05:
        return None
    if one_end and min(abs(sb.ZMin - mb.ZMin), abs(sb.ZMax - mb.ZMax)) < 0.05:
        return F, L, extra, 0.0, extra - FB.SPACER
    plug = extra / 2.0
    return F, L, extra, plug, plug - FB.SPACER


def finished_end_text(stick):
    """A part you have with extra at one end only: the finished end stands on the socket's bottom."""
    return ("stand the part in the socket with its finished end down on the bottom (that end isn't touched), then %s"
            % end_text(stick, "other"))


def end_text(stick, which):
    """One end in its socket: saw then file, or just file."""
    SPACER = FB.SPACER
    if stick >= FB.SAW_MIN:
        return ("saw off what sticks up (%.1f mm) with the blade flat on the top face, then lift the part, drop the "
                "spacer in under it and file the %s end flush with the top" % (stick, which))
    return ("drop the spacer in, stand the part on it and file the %s end flush with the top (only %.1f mm to take "
            "off - not worth sawing)" % (which, max(stick, 0.0) + SPACER))


def length_block(stock_shape, model_shape, direction, p, kerf, allowance, one_end=False):
    """Cut to length with one block and two sockets, every cut flush along the same top face (see flushblock).
    Returns (shape, warnings, notes, names, bench) - or the slotted sleeve if the part is too long for a block.
    one_end: a part you have whose extra is all at one end - one socket, the finished end down (block_plan)."""
    plan = block_plan(stock_shape, model_shape, direction, one_end)
    if plan is None:
        return (Part.Shape(), ["The stock is already the part's length - nothing to cut off. Delete this operation, "
                               "or give the stock some Length allowance if you're cutting it from a longer bar."], [])
    F, L, extra, plug, stick = plan
    clr = p.get("Clearance", 0.25)
    S = G.xform(stock_shape, F)
    sb = _tbb(S)
    if L + FB.SPACER + plug + FB.FLOOR > MAX_BLOCK:
        shape, w, notes = cutoff_sleeve(stock_shape, model_shape, direction, p, kerf, allowance)
        return shape, w + ["The part is %.0f mm long - too long for a length block (the socket would be taller than "
                           "a printer can make well), so this is the slotted sleeve instead." % L], notes
    foot = FB.footprint(S, sb.ZMin, sb.ZMax)
    if foot is None:
        return Part.Shape(), ["Could not get the bar's cross-section for the length block."], []
    warnings, notes = [], []
    fb = _tbb(foot)
    single = one_end and plug == 0.0
    two = plug >= FB.SPACER + 0.3
    floor1 = sb.ZMin
    if single:
        top = floor1 + L + FB.SPACER
        sockets = [FB.Socket(foot, floor1)]
    elif two:
        top = floor1 + L + FB.SPACER + plug
        floor2 = top - (L + FB.SPACER)
        shift = App.Vector(0, fb.YLength + 2 * clr + FB.WALL, 0)
        sockets = [FB.Socket(foot, floor1, dots=1), FB.Socket(foot, floor2, shift, dots=2)]
    else:
        top = floor1 + L + FB.SPACER
        sockets = [FB.Socket(foot, floor1)]
        warnings.append("Only %.1f mm of extra bar in all - too little to square the first end in the block. File one "
                        "end square (check it with a square), then stand that end in the socket for the other."
                        % extra)
    block, plate, bnotes = FB.build(sockets, top, clr)
    inv = F.inverse()
    pieces = [G.xform(block, inv)]
    names = ["block"]
    if plate is not None:
        pieces.append(G.xform(plate, inv))
        names.append("spacer")
    shape = Part.makeCompound(pieces)
    if single:
        notes.append("Length block: one socket - your part's finished end goes down, the extra (%.1f mm) is all at "
                     "the other end. Clamp the block in the vise by its sides with the jaws below the top face; "
                     "push the part toward the notched corner, then %s. That's the finished length."
                     % (extra, finished_end_text(stick)))
    elif two:
        notes.append("Length block: two sockets share one top face - socket 1 (one dot) is %.1f mm deeper. Every "
                     "end is cut flush along that top face, so you never measure. Clamp the block in the vise by its "
                     "sides with the jaws below the top face; push the bar toward the notched corner." % plug)
        notes.append("1st end - socket 1 (one dot): rough end down, push it to the bottom, then %s."
                     % end_text(stick, "first"))
        notes.append("2nd end - socket 2 (two dots): turn the part over, filed end down to the bottom, then %s. "
                     "That's the finished length." % end_text(stick, "second"))
    else:
        notes.append("Length block: stand the squared end on the bottom of the socket, then %s."
                     % end_text(extra - FB.SPACER, "other"))
    if "windows" in bnotes:
        notes.append("The long walls have windows to save filament - it still prints standing up, no supports (use a "
                     "brim). Grip it in the vise by the solid band under the top face.")
    return shape, warnings, notes, names, [F] * len(pieces)
