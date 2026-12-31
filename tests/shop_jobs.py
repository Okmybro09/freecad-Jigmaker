"""Common shop jobs: the parts people bring to a drill press and bench, each programmed the way they'd do it (Add
suggested, or the operation they'd pick), then put through break_ops' checks (warnings coded, jigs valid and clear of
the stock, Check job) and the shape zoo's bench checks on every drill guide (no plastic in the part, it can't shift
or twist, the halves come off).

    python tests/shop_jobs.py [names...]          (cloud: PYTHONPATH=tests/occ_shim:. ; or the real FreeCAD)
"""
import FreeCAD  # first  # noqa: F401
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

ARGS = sys.argv[1:]          # (before break_ops, which clears sys.argv)
import break_ops as B  # noqa: E402
import shape_zoo as Z  # noqa: E402
from workflows import App, Part, V, jm, OPS, tool, feature  # noqa: E402
from break_ops import job_for, cyl, plate  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def suggested(j):
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})
    j.Document.recompute()
    return j


def ring(od, idia, h, axis=V(0, 0, 1), at=V(0, 0, 0)):
    return Part.makeCylinder(od / 2.0, h, at, axis).cut(Part.makeCylinder(idia / 2.0, h, at, axis))


# ------------------------------------------------------------------------------------------- round work
@case
def shaft_collar_set_screw(doc):
    """A Ø30 x 12 shaft collar on a Ø15 bore, an M5 set-screw hole tapped through one wall into the bore."""
    s = ring(30, 15, 12).cut(Part.makeCylinder(2.1, 10, V(0, 0, 6), V(1, 0, 0)).translated(V(5, 0, 0)))
    j = job_for(doc, "Collar", s)
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool("Tap M5x0.8"))
    return j, dict(need_jigs=1)


@case
def pulley_hub_two_set_screws(doc):
    """A Ø40 x 20 hub, Ø8 bore, two M4 set screws at 90 degrees (holes on two sides - one jig each, or a clamshell)."""
    s = Part.makeCylinder(20, 20).cut(Part.makeCylinder(4, 20))
    s = s.cut([Part.makeCylinder(1.65, 20, V(0, 0, 10), V(1, 0, 0)), Part.makeCylinder(1.65, 20, V(0, 0, 10), V(0, 1, 0))])
    j = job_for(doc, "Hub", s)
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool("Tap M4x0.7"))
    jm.add(j, OPS.Tap, direction="+Y (Back)", tool=tool("Tap M4x0.7"))
    return j, dict(need_jigs=2)


@case
def bolt_circle_flange(doc):
    """A Ø80 x 8 flange: six Ø6.6 holes on a Ø60 circle and a Ø20 centre bore."""
    s = Part.makeCylinder(40, 8).cut([cyl(30 * math.cos(math.radians(60 * k)), 30 * math.sin(math.radians(60 * k)), 3.3)
                                      for k in range(6)] + [cyl(0, 0, 10)])
    return suggested(job_for(doc, "Flange", s)), dict(need_jigs=1)


@case
def knob_blind_tapped_bottom(doc):
    """A Ø30 x 18 knob with a tapered top and an M6 blind tapped hole 12 deep in its flat bottom."""
    s = Part.makeCylinder(15, 12).fuse(Part.makeCone(15, 10, 6, V(0, 0, 12)))
    s = s.cut(Part.makeCylinder(2.5, 12, V(0, 0, 0)))
    j = job_for(doc, "Knob", s)
    jm.add(j, OPS.Tap, direction="-Z (Bottom)", tool=tool("Tap M6x1"))
    return j, dict(need_jigs=1)


@case
def handle_tapped_both_ends(doc):
    """A Ø12 x 100 round handle, an M6 hole tapped 12 deep into each end (drilled along the bar)."""
    s = Part.makeCylinder(6, 100, V(0, 0, 0), V(1, 0, 0))
    s = s.cut([Part.makeCylinder(2.5, 12, V(0, 0, 0), V(1, 0, 0)), Part.makeCylinder(2.5, 12, V(88, 0, 0), V(1, 0, 0))])
    j = job_for(doc, "Handle", s)
    jm.add(j, OPS.Tap, direction="-X (Left)", tool=tool("Tap M6x1"))
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool("Tap M6x1"))
    return j, dict(need_jigs=2)


@case
def cotter_pin_hole(doc):
    """A Ø8 x 40 pin, a Ø2 cotter hole 4 mm from one end."""
    s = Part.makeCylinder(4, 40, V(0, 0, 0), V(1, 0, 0)).cut(Part.makeCylinder(1, 20, V(36, 0, -10), V(0, 0, 1)))
    return suggested(job_for(doc, "Pin", s)), dict(need_jigs=1)


@case
def tube_clamp_two_ways(doc):
    """A Ø25 x 2 tube 80 long with a Ø5 hole through it at one place and another at 90 degrees further along."""
    s = ring(25, 21, 80, axis=V(1, 0, 0))
    s = s.cut([Part.makeCylinder(2.5, 40, V(20, 0, -20), V(0, 0, 1)), Part.makeCylinder(2.5, 40, V(60, -20, 0), V(0, 1, 0))])
    return suggested(job_for(doc, "TubeClamp", s)), dict(need_jigs=2)


@case
def spacer_cut_to_length(doc):
    """A 20 OD x 2 wall spacer 25 long from a longer piece of the tube: cut to length."""
    s = ring(20, 16, 25, axis=V(1, 0, 0))
    j = job_for(doc, "Spacer", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round tube",
                LengthAllowance=15)
    return suggested(j), dict(need_jigs=1)


@case
def spacer_thick_wall_from_bar(doc):
    """A Ø16 / Ø8.5 spacer 25 long - no tube has that wall: made from Ø16 round bar, cut to length and the bore
    drilled down its axis."""
    s = ring(16, 8.5, 25, axis=V(1, 0, 0))
    j = job_for(doc, "ThickSpacer", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round bar",
                LengthAllowance=15)
    return suggested(j), dict(need_jigs=2)


# ------------------------------------------------------------------------------------------- flat work
@case
def hinge_leaf_countersunk(doc):
    """A 60 x 30 x 3 hinge leaf: three Ø4.5 holes countersunk 90 degrees for wood screws."""
    s = plate(60, 30, 3, [cyl(x, 15, 2.25) for x in (10, 30, 50)])
    s = s.cut([Part.makeCone(2.25, 4.5, 2.25, V(x, 15, 0.75)) for x in (10, 30, 50)])
    return suggested(job_for(doc, "Hinge", s)), dict(need_jigs=1)


@case
def inch_flat_bar_tapped_row(doc):
    """A 1 x 1/4 inch flat bar 6 inches long with four 1/4-20 tapped holes in a row (#7 tap drill)."""
    IN = 25.4
    s = plate(6 * IN, 1 * IN, 0.25 * IN, [cyl(IN * (0.75 + 1.5 * k), 0.5 * IN, 0.201 * IN / 2) for k in range(4)])
    j = job_for(doc, "InchBar", s)
    j.SheetUnits = "inch"
    jm.add(j, OPS.Tap, tool=tool('Tap 1/4"-20 UNC'))
    return j, dict(need_jigs=1)


@case
def plate_rounded_corners_and_holes(doc):
    """A 100 x 60 x 6 plate: R10 on all four corners and four Ø5.5 holes 10 in from them."""
    s = Part.makeBox(100, 60, 6)
    s = s.makeFillet(10, [e for e in s.Edges if abs(e.BoundBox.ZLength - 6) < 1e-6])
    s = s.cut([cyl(x, y, 2.75) for x in (10, 90) for y in (10, 50)])
    return suggested(job_for(doc, "RoundPlate", s)), dict(need_jigs=1)


@case
def bracket_slot_and_holes(doc):
    """An angle bracket (60 x 40 x 40, 5 thick) with a 6 x 20 slot in one leg and two Ø6.6 holes in the other."""
    s = Part.makeBox(60, 40, 5).fuse(Part.makeBox(60, 5, 40))
    s = s.cut([Part.makeBox(14, 6, 10, V(23, 17, -1)), Part.makeCylinder(3, 10, V(23, 20, -1)),
               Part.makeCylinder(3, 10, V(37, 20, -1))])
    s = s.cut([Part.makeCylinder(3.3, 10, V(x, -1, 25), V(0, 1, 0)) for x in (15, 45)])
    return suggested(job_for(doc, "SlotBracket", s)), dict(need_jigs=2)


@case
def clevis_cross_hole(doc):
    """A clevis: a 40 x 20 x 30 block with a 10 wide slot 20 deep, a Ø8 hole through both legs."""
    s = Part.makeBox(40, 20, 30).cut(Part.makeBox(10, 22, 21, V(15, -1, 10)))
    s = s.cut(Part.makeCylinder(4, 50, V(-5, 10, 22), V(1, 0, 0)))
    return suggested(job_for(doc, "Clevis", s)), dict(need_jigs=1)


@case
def pocket_cross_hole_and_floor(doc):
    """The pocket block from the chat: 80 x 40 x 30, a 50 x 20 pocket 20 deep, a Ø6 hole across both long walls and
    a Ø5 hole down through the pocket floor."""
    s = Part.makeBox(80, 40, 30).cut(Part.makeBox(50, 20, 21, V(15, 10, 10)))
    s = s.cut([Part.makeCylinder(3, 50, V(40, -5, 20), V(0, 1, 0)), Part.makeCylinder(2.5, 20, V(40, 20, -5))])
    return suggested(job_for(doc, "PocketBlock", s)), dict(need_jigs=2)


# ------------------------------------------------------------------------------------------- repairs (Modify)
def modify(doc, name, after, picks):
    from rework import face_where
    new = feature(doc, name, after)
    sh = new.Shape
    names = [n for p in picks for n in (p(sh) if callable(p) else [face_where(sh, p)])]
    j = jm.modify_job(new, names)
    doc.recompute()
    return suggested(j)


def _hole(sh, d):
    from jigmaker.geom import holes as H_
    return [h.key for h in H_.find_holes(sh) if abs(h.diameter - d) < 0.01]


@case
def repair_enlarge_hole(doc):
    """A plate whose Ø5 hole is drilled out to Ø6.5 (the part you have has the Ø5)."""
    a = plate(60, 40, 8, [cyl(30, 20, 3.25)])
    j = modify(doc, "Enlarge", a, [lambda sh: _hole(sh, 6.5)])
    return j, dict(need_jigs=1)


@case
def repair_retap_bigger(doc):
    """A stripped M5 re-tapped M6: the Ø4.2 tap drill hole opened to Ø5 and tapped."""
    a = plate(60, 40, 10, [cyl(30, 20, 2.5)])
    j = modify(doc, "Retap", a, [lambda sh: _hole(sh, 5.0)])
    for o in jm.operations(j):
        doc.removeObject(o.Name)
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    doc.recompute()
    return j, dict(need_jigs=1)


@case
def repair_hole_in_round_bar_end(doc):
    """A Ø20 bar 60 long getting an M8 hole tapped 15 deep in one end."""
    a = Part.makeCylinder(10, 60, V(0, 0, 0), V(1, 0, 0)).cut(Part.makeCylinder(3.4, 15, V(45, 0, 0), V(1, 0, 0)))
    j = modify(doc, "BarEnd", a, [lambda sh: _hole(sh, 6.8)])
    for o in jm.operations(j):
        doc.removeObject(o.Name)
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool("Tap M8x1.25"))
    doc.recompute()
    return j, dict(need_jigs=1)


@case
def repair_extra_hole_in_casting_like_part(doc):
    """A rounded housing (box with R8 edges on top) getting a Ø6 hole down through its domed top."""
    b = Part.makeBox(60, 40, 30)
    b = b.makeFillet(8, [e for e in b.Edges if e.BoundBox.ZMin > 1])
    a = b.cut(Part.makeCylinder(3, 40, V(30, 20, -5)))
    j = modify(doc, "Housing", a, [lambda sh: _hole(sh, 6.0)])
    return j, dict(need_jigs=1)


def bench(job):
    """The zoo's bench checks on every drill guide of the job: [(jig, check, detail)] that failed."""
    from jigmaker.doc import jig as JIG
    bad = []
    for g in jm.jigs(job):
        if not OPS.is_guide_family(g.Family) or g.Shape.isNull() or not g.Shape.Solids:
            continue
        try:
            P = JIG.jig_stock(g)
            for c, ok, d in Z.bench_checks(g, P, float(g.Clearance)):
                if not ok and c != "check":
                    bad.append("%s %s: %s" % (g.Label, c, d))
        except Exception:
            bad.append("%s CRASH in bench checks: %s" % (g.Label, traceback.format_exc()[-400:]))
    return bad


def run(fn):
    held = {}

    def wrapped(doc):
        j, exp = fn(doc)
        held["job"] = j
        return j, exp
    wrapped.__name__ = fn.__name__
    name, fails, notes, secs = B.run(wrapped)
    if "job" in held:
        try:
            fails += bench(held["job"])
            notes.append("jigs: " + "; ".join("%s (%s)" % (g.Label, getattr(g, "JigType", g.Family))
                                              for g in jm.jigs(held["job"])))
        except Exception:
            fails.append("CRASH in bench: " + traceback.format_exc()[-400:])
    return name, fails, notes, secs


if __name__ == "__main__":
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    nbad = 0
    for fn in picked:
        t0 = time.time()
        try:
            name, fails, notes, secs = run(fn)
        except Exception:
            name, fails, notes = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], []
        nbad += bool(fails)
        print("%-4s %-40s %6.1fs  %s" % ("FAIL" if fails else "ok", name, time.time() - t0, " | ".join(notes)[:300]))
        for f in fails:
            print("       x " + f[:400])
        sys.stdout.flush()
    print("\n%d of %d jobs failed" % (nbad, len(picked)))
    sys.exit(1 if nbad else 0)
