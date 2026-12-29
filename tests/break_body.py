"""Break the user's "Body" job (30 x 15 x 10 aluminium from 15 x 10 flat bar: a 5.7 mm hole near one end, a 3 mm
step sawn out of the other) - and every awkward variation of it we could think of.

Every case runs the whole break_ops chain (no crash, coded warnings, jigs valid and not in the stock, the simulated
program never cuts the part, no junk text, closed STLs), the drill guides' push-home check, the blocks' check - and
then a SHOP SIMULATION that doesn't use the workbench's idea of what each operation removes at all. It takes the rough
blank and does what the sheet tells a person to do, using only the printed jigs' own geometry:
  * length block: stand the blank in socket 1, saw off what sticks up (if it's worth sawing) with the blade lying
    on the top face - a hacksaw's set teeth dip 0.15 mm below it - then drop the spacer in and file flush with the
    top; turn it over into socket 2 and do the same;
  * drill / other jigs: their holes as modelled (the push-home check proves the jig puts the part where the model
    has it);
  * saw blocks, in order: saw a 0.65 mm kerf along the top face, in from the saw side up to the posts (if any);
    pieces that come free fall away; then, once all the cuts are made, each block again on its spacer: file flush
    with the top - but a file only takes thin stubs, its safe edge stops at anything standing taller.
The metal left at the end must be the part: nothing cut into it and nothing left on, within filing tolerance.

Run:  PYTHONPATH=tests/occ_shim:. python3 tests/break_body.py [name-substring ...]
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import break_ops as B  # noqa: E402
import workflows as W  # noqa: E402
from workflows import App, Part, V, jm, OPS, JIG, tool, feature, set_stock, face, facing  # noqa: E402
from jigmaker.doc.props import part_shape  # noqa: E402
from jigmaker.geom import base as G  # noqa: E402
from jigmaker.jigs import flushblock as FB, saw as JSAW  # noqa: E402
from jigmaker.output import steps as ST  # noqa: E402

SET = 0.15          # how far a hacksaw's set teeth reach below the blade lying on the top face
KERF = 0.65         # blade + set
STUB = 1.2          # a file takes stubs up to about this tall; anything taller stops its safe edge
OVERCUT_OK = 0.5    # mm3 cut into the part (a nick)
LEFTOVER_OK = 2.0   # mm3 left on (a burr in a corner)

CASES = []
# cases where the honest answer is "the saw can't make all of it" - the workbench must SAY so (expect), and then the
# metal left on is what it said it would leave
LEFT_ON_OK = {}


def case(fn):
    CASES.append(fn)
    return fn


# --------------------------------------------------------------------------------------------- the Body part

def body_shape(L=30.0, Wd=15.0, T=10.0, hole=(4.3, 9.52, 2.85), wall=11.7, depth=3.0, both_ends=False,
               rebate=False):
    s = Part.makeBox(L, Wd, T)
    if rebate:      # the step runs the whole length: a rebate along one long edge
        s = s.cut(Part.makeBox(L + 2, Wd - 9.0 + 1, depth + 1, V(-1, 9.0, T - depth)))
    else:
        s = s.cut(Part.makeBox(L - wall + 1, Wd + 2, depth + 1, V(wall, -1, T - depth)))
        if both_ends:
            s = s.cut(Part.makeBox(L - wall + 1, Wd + 2, depth + 1, V(-1, -1, T - depth)))
    if hole:
        x, y, r = hole
        s = s.cut(Part.makeCylinder(r, T + 10, V(x, y, -5)))
    return s


def body_job(doc, name, shape=None, ext=1.5, faces="wall,floor", rot=None, material=None, units=None, clr=None,
             finish=None, style=None, saw=True, drill=True, wall=11.7, depth=3.0, T=10.0, Wd=15.0, **kw):
    """The Body job as the user ran it: cut to length, drill, saw the step (wall then floor)."""
    s = shape if shape is not None else body_shape(wall=wall, depth=depth, T=T, Wd=Wd, **kw)
    floor_z = T - depth
    names = []
    if saw:
        for f in [x.strip() for x in faces.split(",") if x.strip()]:
            if f == "wall":
                names.append(face(s, facing("x", 1, wall)))
            elif f == "floor":
                names.append(face(s, W.up(floor_z)))
    if rot is not None:         # face names survive a move: pick on the part as drawn, then turn it
        s = G.xform(s, rot)
    p = feature(doc, name, s)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar")
    if ext is not None:
        try:
            j.Stock.LengthAllowance = 2 * ext
        except Exception:
            pass
        doc.recompute()
    if material:
        j.Material = material
    if units:
        j.SheetUnits = units
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    if drill:
        jm.add(j, OPS.Drill)
    if saw:
        o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
        if finish is not None:
            o.FinishAllowance = finish
        o.Faces = names
    tweak = None
    if clr is not None or style is not None:
        def tweak(jigs):
            for g in jigs:
                if clr is not None:
                    g.Clearance = clr
                if style is not None and g.Family == "drill":
                    g.JigStyle = style
    return j, dict(tweak=tweak) if tweak else {}


# --------------------------------------------------------------------------------------------- the variations

@case
def body_as_sent(doc):
    return body_job(doc, "Body")


@case
def body_long_blank_saw_both_ends(doc):
    return body_job(doc, "BodyLong", ext=8.0)


@case
def body_tiny_extra(doc):
    return body_job(doc, "BodyTiny", ext=0.3)


@case
def body_no_extra(doc):
    j, e = body_job(doc, "BodyNoExtra", ext=0.0)
    e["expect"] = "already the part's length"
    return j, e


@case
def body_faces_picked_floor_first(doc):
    return body_job(doc, "BodyRev", faces="floor,wall")


@case
def body_only_the_floor_picked(doc):
    j, e = body_job(doc, "BodyFloor", faces="floor")
    e["expect"] = "still joined to the part along Face8"
    LEFT_ON_OK["body_only_the_floor_picked"] = "the floor cut alone frees nothing - it says to pick the wall"
    return j, e


@case
def body_only_the_wall_picked(doc):
    j, e = body_job(doc, "BodyWall", faces="wall")
    e["expect"] = "still joined to the part along Face7"
    LEFT_ON_OK["body_only_the_wall_picked"] = "the wall cut alone frees nothing - it says to pick the floor"
    return j, e


@case
def body_step_at_both_ends(doc):
    s = Part.makeBox(30, 15, 10).cut(Part.makeBox(9, 17, 4, V(22.0, -1, 7))).cut(Part.makeBox(9, 17, 4, V(-1, -1, 7)))
    s = s.cut(Part.makeCylinder(2.85, 20, V(15.0, 7.5, -5)))
    j, e = body_job(doc, "BodyBoth", shape=s, faces="")
    o = [x for x in jm.operations(j) if isinstance(x.Proxy, OPS.SawCut)][0]
    sh = j.Model.Shape
    floors = ["Face%d" % (i + 1) for i, f in enumerate(sh.Faces) if isinstance(f.Surface, Part.Plane)
              and W.up(7.0)(*W.FACES.face_frame(f))]
    o.Faces = [face(sh, facing("x", 1, 22.0))] + floors + [face(sh, facing("x", -1, 8.0))]
    return j, e


@case
def body_rebate_full_length(doc):
    s = body_shape(rebate=True)
    j, e = body_job(doc, "BodyRebate", shape=s, faces="")
    o = [x for x in jm.operations(j) if isinstance(x.Proxy, OPS.SawCut)][0]
    sh = j.Model.Shape
    o.Faces = [face(sh, facing("y", 1, 9.0)), face(sh, W.up(7.0))]
    return j, e


@case
def body_deep_step_9_of_10(doc):
    return body_job(doc, "BodyDeep", depth=9.0)


@case
def body_shallow_step_half_mm(doc):
    """0.5 mm is filed, not sawn: a file-only block whose top is the floor, its posts on the wall line."""
    return body_job(doc, "BodyShallow", depth=0.5)


@case
def body_step_1_5mm_filed(doc):
    """Just under the file threshold: filed in a block too."""
    return body_job(doc, "BodyStep15", depth=1.5)


@case
def body_step_saw_only(doc):
    """Finish: Saw only - the block's top sits the teeth's set above the line, the cut lands on it, nothing filed."""
    j, x = body_job(doc, "BodySawOnly")
    _set_finish(j, JSAW.SAW_ONLY)
    return j, x


@case
def body_step_file_only(doc):
    """Finish: File only on the 3 mm step - two file-only blocks (the wall, the floor), all filed, no saw. It says
    that's a lot of filing."""
    j, x = body_job(doc, "BodyFileOnly", depth=3.5)
    _set_finish(j, JSAW.FILE_ONLY)
    return j, dict(x, expect="a lot of filing")


@case
def body_step_saw_only_but_too_thin(doc):
    """Saw only on a 0.8 mm step: too thin for a saw to bite - it's filed instead, and it says so."""
    j, x = body_job(doc, "BodySawThin", depth=0.8)
    _set_finish(j, JSAW.SAW_ONLY)
    return j, dict(x, expect="too thin for a saw")


def _set_finish(job, fin):
    for o in jm.operations(job):
        if isinstance(o.Proxy, OPS.SawCut):
            o.Finish = fin
    job.Document.recompute()


@case
def body_hole_through_the_step_floor(doc):
    return body_job(doc, "BodyHoleStep", hole=(20.0, 7.5, 2.85))


@case
def body_hole_touching_the_end(doc):
    return body_job(doc, "BodyHoleEnd", hole=(3.0, 7.5, 2.85))


@case
def body_upside_down(doc):
    return body_job(doc, "BodyFlip", rot=App.Placement(V(0, 15, 10), App.Rotation(V(1, 0, 0), 180)))


@case
def body_bar_along_y(doc):
    return body_job(doc, "BodyY", rot=App.Placement(V(15, 0, 0), App.Rotation(V(0, 0, 1), 90)))


@case
def body_standing_on_end(doc):
    j, e = body_job(doc, "BodyZ", rot=App.Placement(V(10, 0, 0), App.Rotation(V(0, 1, 0), -90)))
    for o in jm.operations(j):
        if isinstance(o.Proxy, OPS.Drill):
            o.Direction = "+X (Right)"      # the hole runs along X now: drill it from the side
    return j, e


@case
def body_inch_steel(doc):
    return body_job(doc, "BodyInch", material="Mild steel", units="inch")


@case
def body_tight_clearance(doc):
    return body_job(doc, "BodyTight", clr=0.1)


@case
def body_loose_clearance(doc):
    return body_job(doc, "BodyLoose", clr=0.6)


@case
def body_no_finish_allowance(doc):
    return body_job(doc, "BodyNoFinish", finish=0.0)


@case
def body_big_finish_allowance(doc):
    return body_job(doc, "BodyBigFinish", finish=1.3)


@case
def body_cap_drill_guide(doc):
    return body_job(doc, "BodyCap", style="Cap")


@case
def body_clamshell_drill_guide(doc):
    return body_job(doc, "BodyClam", style="Clamshell")


def _scaled(k, hole_r):
    L, Wd, T = 30 * k, 15 * k, 10 * k
    s = Part.makeBox(L, Wd, T).cut(Part.makeBox(L, Wd + 2, 3 * k + 1, V(11.7 * k, -1, 7 * k)))
    return s.cut(Part.makeCylinder(hole_r, T + 10, V(4.3 * k, 9.52 * k, -5))), 11.7 * k, 7 * k


@case
def body_scaled_up_4x(doc):
    s, wall, fl = _scaled(4.0, 6.0)
    j, e = body_job(doc, "BodyBig", shape=s, faces="", ext=3.0)
    o = [x for x in jm.operations(j) if isinstance(x.Proxy, OPS.SawCut)][0]
    sh = j.Model.Shape
    o.Faces = [face(sh, facing("x", 1, wall)), face(sh, W.up(fl))]
    return j, e


@case
def body_scaled_down_small(doc):
    """20 x 10 x 5 from 5 x 10 flat bar: a 2 mm hole, a 2 mm step."""
    s = Part.makeBox(20, 10, 5).cut(Part.makeBox(13, 12, 3, V(7.8, -1, 3))).cut(Part.makeCylinder(1.0, 10, V(2.9, 6.3, -2)))
    j, e = body_job(doc, "BodySmall", shape=s, faces="", ext=1.0)
    o = [x for x in jm.operations(j) if isinstance(x.Proxy, OPS.SawCut)][0]
    sh = j.Model.Shape
    o.Faces = [face(sh, facing("x", 1, 7.8)), face(sh, W.up(3.0))]
    return j, e


@case
def body_hole_moved_after_programming(doc):
    """Program and generate, then move the hole (same size: volume, size and face count don't change) - the
    program and the jigs must follow it, not a cached old position."""
    j, e = body_job(doc, "BodyMoved")
    doc.recompute()
    jm.generate(j)
    doc.recompute()
    j.Model.Shape = body_shape(hole=(6.0, 5.0, 2.85))
    doc.recompute()
    return j, e


@case
def body_no_saw_faces_picked(doc):
    return body_job(doc, "BodyNoFaces", faces="")


@case
def body_saw_only_no_drill(doc):
    return body_job(doc, "BodySawOnly", drill=False, hole=None)


@case
def body_long_version_150mm(doc):
    s = Part.makeBox(150, 15, 10).cut(Part.makeBox(30, 17, 4, V(120.0, -1, 7))).cut(
        Part.makeCylinder(2.85, 20, V(4.3, 9.52, -5)))
    j, e = body_job(doc, "BodyLong150", shape=s, faces="", ext=2.0)
    o = [x for x in jm.operations(j) if isinstance(x.Proxy, OPS.SawCut)][0]
    sh = j.Model.Shape
    o.Faces = [face(sh, facing("x", 1, 120.0)), face(sh, W.up(7.0))]
    return j, e


# --------------------------------------------------------------------------------------------- shop simulation

def _solids(sh):
    try:
        return [s for s in sh.Solids if s.Volume > 1e-6]
    except Exception:
        return []


def _fuse(sols):
    if not sols:
        return None
    return sols[0] if len(sols) == 1 else Part.makeCompound(sols)


def _big(z0, z1, x0=-1e4, x1=1e4):
    return Part.makeBox(x1 - x0, 2e4, z1 - z0, V(x0, -1e4, z0))


def _spacer(st):
    sols = st.jig.Shape.Solids
    if len(st.pieces) > 1:
        b = sols[st.pieces[1]].BoundBox
        return min(b.XLength, b.YLength, b.ZLength)
    return 0.0


def _posts(blk, top):
    up = blk.common(_big(top + 0.5, top + 100))
    return up.BoundBox.XMax if up.Volume > 1e-3 else None


def _saw(P, top, x_from):
    """Saw along the top face from +X up to x_from (None: right through). What comes free falls away."""
    kerf = _big(top - SET, top - SET + KERF, x_from if x_from is not None else -1e4, 1e4)
    cut = P.cut(kerf)
    keep = [s for s in _solids(cut) if s.BoundBox.ZMin < top - SET - 1e-3]
    return _fuse(keep) or P


def _file(P, top, sp=0.6, x_from=None, stub_h=None):
    """File flush with the top face: thin stubs (what the saw left on: about a spacer; on a file-only block, up to
    the file threshold) go, anything standing taller stops the safe edge. x_from: a file-only block's posts - the
    file's smooth edge runs along them, so nothing on the far side of them is touched. stub_h: how tall a stub the
    file takes (Finish: File only - you file away all of it, however long it takes)."""
    if stub_h is None:
        stub_h = sp + 0.6 if sp > 0 else 2.3
    above = P.common(_big(top, top + 1e4, x_from if x_from is not None else -1e4, 1e4))
    if above.Volume < 1e-6:
        return P
    tall = P.common(_big(top + stub_h, top + 1e4))
    shadow = []
    for s in _solids(tall):
        b = s.BoundBox
        shadow.append(Part.makeBox(b.XLength + 0.02, b.YLength + 0.02, b.ZMax - top + 1.0,
                                   V(b.XMin - 0.01, b.YMin - 0.01, top - 0.01)))
    stub = above.cut(_fuse(shadow)) if shadow else above
    return P.cut(stub) if stub.Volume > 1e-6 else P


def _socket2_floor(blk, top, P):
    """Socket 2 of a length block: its outline at the top and its floor (from the block's own geometry)."""
    wires = blk.slice(V(0, 0, 1), top - 0.5)
    pb = P.BoundBox
    cx, cy = (pb.XMin + pb.XMax) / 2, (pb.YMin + pb.YMax) / 2
    best = None
    for w in wires:
        b = w.BoundBox
        if b.XMin < cx < b.XMax and b.YMin < cy < b.YMax:
            continue        # socket 1 (or the outside)
        if b.XLength < pb.XLength - 0.01 or b.YLength < pb.YLength - 0.01:
            continue
        if b.XLength > pb.XLength + 3 or b.YLength > pb.YLength + 3:
            continue        # the block's outside
        best = b
    if best is None:
        return None
    x, y = best.XMin + 0.25 * best.XLength, best.YMin + 0.25 * best.YLength
    col = blk.common(Part.makeBox(0.2, 0.2, top + 100 - blk.BoundBox.ZMin, V(x, y, blk.BoundBox.ZMin - 1)))
    floors = [s.BoundBox.ZMax for s in _solids(col) if s.BoundBox.ZMax < top - 1.0]
    return best, (max(floors) if floors else None)


def _length_block(part, st, log):
    F = st.frame
    sols = st.jig.Shape.Solids
    blk = G.xform(sols[st.block], F)
    top = ST._top_z(blk)
    sp = _spacer(st)
    P = G.xform(part, F)
    for k in (1, 2):
        stick = P.BoundBox.ZMax - top
        if stick >= FB.SAW_MIN:
            P = _saw(P, top, None)
        if sp > 0:
            P.translate(V(0, 0, sp))
            P = _file(P, top, sp)
            P.translate(V(0, 0, -sp))
        log.append("length block socket %d: stuck up %.2f, %s; now %.3f long" % (
            k, stick, "sawn + filed" if stick >= FB.SAW_MIN else "filed", P.BoundBox.ZLength))
        if k == 1:
            s2 = _socket2_floor(blk, top, P)
            if s2 is None or s2[1] is None:
                log.append("no second socket found")
                break
            ob, floor2 = s2
            c = P.BoundBox
            cc = V((c.XMin + c.XMax) / 2, (c.YMin + c.YMax) / 2, (c.ZMin + c.ZMax) / 2)
            P = G.xform(P, App.Placement(cc, App.Rotation(V(1, 0, 0), 180)).multiply(App.Placement(cc * -1,
                                                                                                    App.Rotation())))
            c = P.BoundBox
            P.translate(V(ob.XMin - c.XMin, ob.YMin - c.YMin, floor2 - c.ZMin))
    return G.xform(P, F.inverse()), P.BoundBox.ZLength


def _block_finish(jig, st):
    """(the saw operation's Finish, is this block sawn?) - the blocks are its saw plan's cuts first, then the filed
    faces (saw.saw_blocks), named cut1, cut2 ..."""
    op = next((o for o in jig.Operations if isinstance(o.Proxy, OPS.SawCut)), None)
    fin = str(getattr(op, "Finish", "") or JSAW.SAW_FILE) if op is not None else JSAW.SAW_FILE
    try:
        name = str(jig.PieceNames[st.block])
        k = int(name[3:].split()[0])
        n_saw = len(op.Proxy.plan(op)[0])
        return fin, k <= n_saw
    except Exception:
        return fin, _spacer(st) > 0


def shop_sim(job, log):
    """(final metal, length after the length block or None)."""
    model = part_shape(job.Model)
    part = job.Stock.Shape.copy()
    steps = ST.steps(job)
    saws = []
    length = None
    for st in steps:
        j = st.jig
        if j.Family == "cutoff" and st.block is not None:
            part, length = _length_block(part, st, log)
            # the next jigs push it home: put it where the model has it (along each axis, its low side)
            mb, pb = model.BoundBox, part.BoundBox
            sb = job.Stock.Shape.BoundBox
            # along the bar: the datum end where the model has it; across: where the stock is
            tx = [mb.XMin if sb.XLength - pb.XLength > 0.05 else sb.XMin,
                  mb.YMin if sb.YLength - pb.YLength > 0.05 else sb.YMin,
                  mb.ZMin if sb.ZLength - pb.ZLength > 0.05 else sb.ZMin]
            part.translate(V(tx[0] - pb.XMin, tx[1] - pb.YMin, tx[2] - pb.ZMin))
        elif j.Family == "saw" and st.block is not None:
            F = st.frame
            blk = G.xform(j.Shape.Solids[st.block], F)
            top = ST._top_z(blk)
            P = G.xform(part, F)
            px = _posts(blk, top)
            fin, sawn = _block_finish(j, st)
            if sawn:                        # a file-only block isn't sawn
                P = _saw(P, top, px)
            part = G.xform(P, F.inverse())
            saws.append((st, top, px, fin, sawn))
            log.append("block step %d: %s along z=%.2f %s" % (st.number, ("sawn (%s)" % fin) if sawn else "file-only",
                                                                top, "to the posts" if px is not None else "through"))
        else:
            for o in j.Operations:
                try:
                    if o.Shape and not o.Shape.isNull() and o.Shape.Volume > 1e-6 and \
                            not isinstance(o.Proxy, (OPS.Cutoff, OPS.SawCut)):
                        part = part.cut(o.Shape)
                except Exception:
                    pass
    for st, top, px, fin, sawn in saws:     # waste off: each block again on its spacer, file flush
        if sawn and fin == JSAW.SAW_ONLY:
            continue                            # saw only: left as sawn
        F = st.frame
        P = G.xform(part, F)
        sp = _spacer(st)
        P.translate(V(0, 0, sp))
        P = _file(P, top, sp, px if sp == 0 else None, 1e3 if (fin == JSAW.FILE_ONLY and not sawn) else None)
        P.translate(V(0, 0, -sp))
        part = G.xform(P, F.inverse())
    # any operation the jigs above didn't cover (e.g. a saw op that fell back to fences): as modelled
    for o in jm.operations(job):
        if isinstance(o.Proxy, OPS.SawCut) and not any(st.jig.Family == "saw" and st.block is not None for st in steps):
            part = part.cut(o.Shape)
        if isinstance(o.Proxy, OPS.Cutoff) and not any(st.jig.Family == "cutoff" and st.block is not None
                                                       for st in steps):
            part = part.cut(o.Shape)
    return part, length


def shop_check(job):
    fails, log = [], []
    model = part_shape(job.Model)
    try:
        part, length = shop_sim(job, log)
    except Exception:
        return ["CRASH in the shop simulation: " + traceback.format_exc()[-600:]], log
    over = model.cut(part)
    left = part.cut(model)
    ov = sum(s.Volume for s in _solids(over) if 2 * s.Volume / max(s.Area, 1e-9) > 0.02)
    lv = sum(s.Volume for s in _solids(left))
    log.append("cut into the part %.3f mm3, left on %.3f mm3" % (ov, lv))
    if ov > OVERCUT_OK:
        b = over.BoundBox
        fails.append("doing what the sheet says cuts into the part: %.2f mm3 around X %.1f..%.1f Y %.1f..%.1f "
                     "Z %.1f..%.1f" % (ov, b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax))
    if lv > LEFTOVER_OK:
        b = left.BoundBox
        fails.append("doing what the sheet says leaves metal on: %.2f mm3 around X %.1f..%.1f Y %.1f..%.1f "
                     "Z %.1f..%.1f" % (lv, b.XMin, b.XMax, b.YMin, b.YMax, b.ZMin, b.ZMax))
    if length is not None:
        mb = model.BoundBox
        want = [mb.XLength, mb.YLength, mb.ZLength]
        if min(abs(length - w) for w in want) > 0.02:
            fails.append("the length block makes it %.3f long (part: %s)" % (length, ["%.2f" % w for w in want]))
    return fails, log


def pushed_home_any(job_):
    """Drill guides on rectangular stock, whatever way round the part is: nudged 0.1 mm each way, the stock must
    already touch the jig on one side of each axis it's pushed along (3 for a sleeve: end stop, notched side,
    floor; 2 for a cap) and be free on the opposite side."""
    out = []
    for j in jm.jigs(job_):
        if getattr(j, "Family", "") != "drill" or j.PegInfo or j.JigType not in ("Sleeve", "Cap"):
            continue
        try:
            if not G.is_boxlike(JIG.jig_stock(j)):
                continue
        except Exception:
            pass
        st = JIG.jig_stock(j)
        touch = {}
        for d in (V(1, 0, 0), V(-1, 0, 0), V(0, 1, 0), V(0, -1, 0), V(0, 0, 1), V(0, 0, -1)):
            m = st.copy()
            m.translate(d * 0.1)
            touch[(d.x, d.y, d.z)] = j.Shape.common(m).Volume > 0.5
        axes_pushed = sum(1 for a in range(3) if [touch[k] for k in touch if k[a] != 0].count(True) == 1)
        both = [a for a in range(3) if all(touch[k] for k in touch if k[a] != 0)]
        want = 3 if j.JigType == "Sleeve" else 2
        out.append(("%s: pushed home along %d axes (want %d), clearance on the far sides" % (j.Label, axes_pushed,
                    want), axes_pushed >= want and not both, str({k: v for k, v in touch.items()})))
    return out


def run(fn):
    name, fails, notes, secs = B.run(fn)
    doc = App.getDocument(name) if hasattr(App, "getDocument") else None
    job = None
    try:
        doc = doc or [d for d in App.listDocuments().values() if d.Name == name][0]
        job = [o for o in doc.Objects if getattr(o, "Proxy", None).__class__.__name__ == "Job"][0]
    except Exception:
        pass
    if job is None:
        fails.append("harness: couldn't find the job again")
        return name, fails, notes, secs
    t0 = time.time()
    try:
        for t, ok, det in pushed_home_any(job) + W.blocks_ok(job):
            if not ok and t not in ("a drill guide was checked", "a block was checked"):
                fails.append("%s (%s)" % (t, det))
    except Exception:
        fails.append("CRASH in the jig checks: " + traceback.format_exc()[-500:])
    f2, log = shop_check(job)
    if name in LEFT_ON_OK:
        f2 = [x for x in f2 if "leaves metal on" not in x]
        log.append("metal left on is expected: " + LEFT_ON_OK[name])
    fails += f2
    notes += log
    return name, fails, notes, secs + time.time() - t0


if __name__ == "__main__":
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        try:
            name, fails, notes, secs = run(fn)
        except Exception:
            name, fails, notes, secs = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], [], 0.0
        bad += bool(fails)
        print("%-4s %-40s %5.1fs" % ("ok" if not fails else "FAIL", name, secs), flush=True)
        for f in fails:
            print("       x " + f.replace("\n", "\n         "), flush=True)
        if os.environ.get("VERBOSE"):
            for n in notes:
                print("       - " + n)
    print("%d / %d Body cases clean" % (len(picked) - bad, len(picked)))
