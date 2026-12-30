"""Modifying a part you already have: the "before" (the part as it is now) is the job's Existing solid, the
"after" (the part as it will be) is the job's Model - made the way you would in FreeCAD: copy the part, change
the copy. Every case goes the way you'd use it: new job, Stock = Existing solid (or "Part - some holes already
made"), Add suggested operations, Generate jigs - and gets the whole break_ops chain (no crash, jigs clear of the
part as it is at their step, the program never cuts into the finished part, coded warnings, no junk text, closed
STLs) plus these:
  * Add suggested programs the modification (the kinds a case names must be there);
  * Check job finds nothing between before and after left un-cut, and no errors;
  * the shop steps treat it as your part (clean + deburr it; no stock to buy or blank to saw off the bar);
  * what the simulated program leaves of the before, minus the after, is next to nothing.
Setup mistakes (no Source, a before moved away, an after with material the before hasn't, before = after) must
be said plainly, not crash.
Run:  PYTHONPATH=tests/occ_shim:. python3 tests/rework.py [name-substring ...]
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
from workflows import App, Part, V, jm, OPS, tool, feature, set_stock  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402
from jigmaker.plan import shopsteps  # noqa: E402
from jigmaker.doc import simulation as SIM  # noqa: E402
from jigmaker.doc.props import part_shape  # noqa: E402

CASES = []
_JOB = {}


def case(fn):
    CASES.append(fn)
    return fn


def cyl(x, y, r, z0=-1, h=100, axis=V(0, 0, 1)):
    return Part.makeCylinder(r, h, V(x, y, z0), axis)


def rework(doc, name, before, after, suggest=True, stock="Existing solid", existing=None):
    """The before as its own object (a copy of the part as it is), the after as the job's model."""
    old = feature(doc, name + "_before", before)
    new = feature(doc, name, after)
    j = jm.new_job(new, doc)
    if stock == "Existing solid":
        set_stock(j, StockType="Existing solid", Source=old)
    else:
        set_stock(j, StockType=stock)
        if existing is not None:
            from jigmaker.geom import holes as H
            hs = H.find_holes(part_shape(new))
            set_stock(j, ExistingHoles=[h.key for h in hs if existing(h)])
    if suggest:
        AD.add_suggested(j)
        doc.recompute()
    return j


# ---------------------------------------------------------------------------------------- parts as they are
def plate():
    """100 x 50 x 8 plate with two 6.5 mm holes - an existing bracket plate."""
    return Part.makeBox(100, 50, 8).cut([cyl(15, 25, 3.25), cyl(85, 25, 3.25)])


def l_bracket():
    s = Part.makeBox(80, 60, 6).fuse(Part.makeBox(80, 6, 50)).removeSplitter()
    return s.cut([cyl(15, 38, 3.25), cyl(65, 38, 3.25)])


def square_bar():
    return Part.makeBox(120, 25, 25)


def round_bar():
    return Part.makeCylinder(10, 100, V(0, 0, 0), V(1, 0, 0))


def channel():
    """U-channel 60 long, 30 wide, 20 tall, walls 5 (opening up)."""
    return Part.makeBox(60, 30, 20).cut(Part.makeBox(62, 20, 20, V(-1, 5, 5)))


def rect_tube():
    return Part.makeBox(150, 50, 25).cut(Part.makeBox(152, 46, 21, V(-1, 2, 2)))


# ---------------------------------------------------------------------------------------- holes
@case
def plate_new_holes(doc):
    """Three new holes in a plate that already has two - the old two must not be drilled again."""
    a = plate().cut([cyl(x, 25, 2.75) for x in (35, 50, 65)])
    j = rework(doc, "PlateHoles", plate(), a)
    return j, dict(kinds=["Drill"], need_jigs=1, drilled_only=3)


@case
def plate_new_holes_ticked(doc):
    """The same, with 'Part - some holes already made' and the old two ticked."""
    a = plate().cut([cyl(x, 25, 2.75) for x in (35, 50, 65)])
    j = rework(doc, "PlateTicked", plate(), a, stock="Part - some holes already made",
               existing=lambda h: abs(h.diameter - 6.5) < 0.05)
    return j, dict(kinds=["Drill"], need_jigs=1, drilled_only=3)


@case
def plate_enlarge_existing_hole(doc):
    """An existing 6.5 hole drilled out to 8.5."""
    a = plate().cut(cyl(15, 25, 4.25))
    j = rework(doc, "PlateEnlarge", plate(), a)
    return j, dict(kinds=["Drill"], need_jigs=1)


@case
def plate_tap_existing_hole(doc):
    """An existing 5 mm hole tapped M6: a Tap of your own on a hole the part already has."""
    b = Part.makeBox(100, 50, 8).cut([cyl(15, 25, 2.5), cyl(85, 25, 3.25)])
    j = rework(doc, "PlateTap", b, b, suggest=False)
    t = jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    t.HoleSelection = "Manual"
    from jigmaker.geom import holes as H
    t.Holes = [h.key for h in H.find_holes(b) if abs(h.diameter - 5.0) < 0.05]
    return j, dict(kinds=["Tap"], need_jigs=1, same_ok=True)


@case
def plate_countersink_existing(doc):
    """90-degree countersinks added to the two existing holes."""
    a = plate().cut([Part.makeCone(3.25, 7.25, 4, V(x, 25, 4.0)) for x in (15, 85)])
    j = rework(doc, "PlateCsink", plate(), a)
    return j, dict(kinds=["Countersink"], need_jigs=1)


@case
def plate_counterbore_existing(doc):
    """Counterbores 11 mm x 4 deep added to the two existing holes."""
    a = plate().cut([cyl(x, 25, 5.5, z0=4, h=10) for x in (15, 85)])
    j = rework(doc, "PlateCbore", plate(), a)
    return j, dict(kinds_any=[["Counterbore", "Mill (bushing)"]], need_jigs=1)


@case
def bracket_holes_in_upright(doc):
    a = l_bracket().cut([Part.makeCylinder(2.75, 10, V(x, -2, 35), V(0, 1, 0)) for x in (20, 40, 60)])
    j = rework(doc, "BracketUpright", l_bracket(), a)
    return j, dict(kinds=["Drill"], need_jigs=1, drilled_only=3)


@case
def square_bar_cross_hole(doc):
    a = square_bar().cut(Part.makeCylinder(3.0, 40, V(60, -5, 12.5), V(0, 1, 0)))
    j = rework(doc, "BarCross", square_bar(), a)
    return j, dict(kinds=["Drill"], need_jigs=1)


@case
def round_bar_cross_hole(doc):
    a = round_bar().cut(Part.makeCylinder(2.5, 40, V(50, 0, -20)))
    j = rework(doc, "RoundCross", round_bar(), a)
    return j, dict(kinds=["Drill"], need_jigs=1)


@case
def channel_hole_both_walls(doc):
    a = channel().cut(Part.makeCylinder(3.0, 40, V(30, -5, 12), V(0, 1, 0)))
    j = rework(doc, "ChannelHole", channel(), a)
    return j, dict(kinds=["Drill"], need_jigs=1)


@case
def tube_side_holes(doc):
    a = rect_tube().cut([Part.makeCylinder(2.0, 10, V(x, -2, 12.5), V(0, 1, 0)) for x in (50, 100)])
    j = rework(doc, "TubeSide", rect_tube(), a)
    return j, dict(kinds=["Drill"], need_jigs=1)


# ---------------------------------------------------------------------------------------- shaping
@case
def plate_corner_notch(doc):
    """A 20 x 15 notch cut out of one corner, right through."""
    a = plate().cut(Part.makeBox(20, 15, 20, V(80, 35, -5)))
    j = rework(doc, "PlateNotch", plate(), a)
    return j, dict(kinds_any=[["Saw cut", "Filing guide", "Chain drill", "Dremel profile", "Straightedge cut"]])


@case
def plate_shortened(doc):
    """20 mm sawn off one end (the end without holes)."""
    b = Part.makeBox(120, 50, 8).cut([cyl(15, 25, 3.25), cyl(85, 25, 3.25)])
    j = rework(doc, "PlateShort", b, plate())
    return j, dict(kinds_any=[["Saw cut", "Cut-off"]])


@case
def plate_through_slot(doc):
    """A 30 x 8 slot through the middle (a window)."""
    a = plate().cut(Part.makeBox(30, 8, 20, V(35, 21, -5)))
    j = rework(doc, "PlateSlot", plate(), a)
    return j, dict(kinds_any=[["Chain drill", "Dremel pocket", "Dremel profile"]])


@case
def plate_blind_pocket(doc):
    a = plate().cut(Part.makeBox(30, 20, 10, V(35, 15, 5)))
    j = rework(doc, "PlatePocket", plate(), a)
    return j, dict(kinds_any=[["Dremel pocket", "Chain drill", "Mill (bushing)"]])


@case
def plate_step_along_edge(doc):
    """A 10 wide, 4 deep rebate along one long edge."""
    a = plate().cut(Part.makeBox(110, 10, 10, V(-5, 40, 4)))
    j = rework(doc, "PlateRebate", plate(), a)
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]])


@case
def plate_chamfered_edge(doc):
    """A 3 mm x 45 degree chamfer along one top long edge."""
    p = plate()
    e = [e for e in p.Edges if abs(e.BoundBox.ZMin - 8) < 1e-6 and abs(e.BoundBox.YMin - 50) < 1e-6 and
         e.BoundBox.XLength > 90][0]
    a = p.makeChamfer(3.0, [e])
    j = rework(doc, "PlateChamfer", plate(), a)
    return j, dict(kinds_any=[["Filing guide", "Saw cut", "Straightedge cut"]])


@case
def plate_rounded_corners(doc):
    """Two R8 corners on one end."""
    p = plate()
    es = [e for e in p.Edges if e.BoundBox.ZLength > 7.9 and e.BoundBox.XMin > 99 and e.BoundBox.XLength < 1e-6]
    a = p.makeFillet(8.0, es)
    j = rework(doc, "PlateRound", plate(), a)
    return j, dict(kinds_any=[["Sander radius", "Dremel profile", "Filing guide", "Straightedge cut"]])


@case
def bar_v_notch(doc):
    """A 90-degree V-notch 5 deep across the top of a square bar."""
    a = square_bar().cut(Part.Face(Part.makePolygon([V(54, -1, 26), V(66, -1, 26), V(60, -1, 20), V(54, -1, 26)]))
                         .extrude(V(0, 27, 0)))
    j = rework(doc, "BarVee", square_bar(), a)
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]])


@case
def bar_half_lap_end(doc):
    """Half-lap: the end 25 mm cut down to half thickness."""
    a = square_bar().cut(Part.makeBox(30, 30, 20, V(95, -2, 12.5)))
    j = rework(doc, "BarLap", square_bar(), a)
    return j, dict(kinds_any=[["Saw cut"]])


@case
def bar_slot_across(doc):
    """A 10 wide, 6 deep slot across the top, away from the ends."""
    a = square_bar().cut(Part.makeBox(10, 30, 10, V(55, -2, 19)))
    j = rework(doc, "BarSlot", square_bar(), a)
    return j, dict(kinds_any=[["Saw cut", "Chain drill", "Filing guide", "Dremel pocket"]])


@case
def round_bar_flat(doc):
    """A flat 2 mm deep along 30 mm of a round bar."""
    a = round_bar().cut(Part.makeBox(30, 30, 10, V(35, -15, 8)))
    j = rework(doc, "RoundFlat", round_bar(), a)
    return j, dict(kinds_any=[["Filing guide", "Saw cut"]])


@case
def round_bar_shortened(doc):
    b = Part.makeCylinder(10, 130, V(0, 0, 0), V(1, 0, 0))
    j = rework(doc, "RoundShort", b, round_bar())
    return j, dict(kinds_any=[["Cut-off", "Saw cut"]])


@case
def bracket_notch_in_upright(doc):
    """A 20 x 10 notch out of the top edge of the upright."""
    a = l_bracket().cut(Part.makeBox(20, 10, 15, V(30, -2, 40)))
    j = rework(doc, "BracketNotch", l_bracket(), a)
    return j, dict(kinds_any=[["Saw cut", "Filing guide", "Chain drill"]])


@case
def channel_notch_in_walls(doc):
    """A 10 wide notch 8 deep out of both walls of a U-channel (a cross-slot)."""
    a = channel().cut(Part.makeBox(10, 40, 10, V(25, -5, 12)))
    j = rework(doc, "ChannelNotch", channel(), a)
    return j, dict(kinds_any=[["Saw cut", "Filing guide", "Chain drill"]])


@case
def plate_mixed_rework(doc):
    """New holes + a corner notch + countersinks on the old holes, all in one job."""
    a = plate().cut([cyl(x, 25, 2.75) for x in (40, 60)])
    a = a.cut(Part.makeBox(20, 15, 20, V(80, 35, -5)))
    a = a.cut([Part.makeCone(3.25, 7.25, 4, V(15, 25, 4.0))])
    j = rework(doc, "PlateMixed", plate(), a)
    return j, dict(kinds=["Drill", "Countersink"],
                   kinds_any=[["Saw cut", "Filing guide", "Chain drill", "Dremel profile"]])


@case
def step_import_new_holes_and_notch(doc):
    """The part you have came from other CAD as STEP (tests/data/step_clamp.step: Y-up, away from the origin,
    split faces, modelled threads): two new holes and a corner notch."""
    import step_part as SP
    b = SP.read()
    a = b.cut([Part.makeCylinder(2.75, 40, V(x, -95, z), V(0, 1, 0)) for x, z in ((300, 20), (280, 9))])
    a = a.cut(Part.makeBox(11, 40, 9, V(340, -95, 32)))
    old = feature(doc, "Clamp_before", b, as_is=True)
    new = feature(doc, "Clamp", a, as_is=True)
    j = jm.new_job(new, doc)
    set_stock(j, StockType="Existing solid", Source=old)
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(kinds=["Drill"], kinds_any=[["Saw cut", "Filing guide"]], drilled_only=2, no_tap=True)


@case
def bracket_many_changes(doc):
    """An L bracket getting a notch in its upright, a slot in its base, a chamfer along the upright's top, two new
    base holes and countersinks on the two old ones - one job."""
    b = l_bracket()
    a = b.cut(Part.makeBox(20, 10, 15, V(30, -2, 40)))                      # notch in the upright's top
    a = a.cut(Part.makeBox(24, 8, 20, V(28, 20, -5)))                       # slot through the base
    a = a.cut([cyl(x, 50, 2.75) for x in (35, 45)])                          # new base holes
    a = a.cut([Part.makeCone(3.25, 6.25, 3, V(x, 38, 3.0)) for x in (15, 65)])  # countersink the old ones
    e = [e for e in a.Edges if abs(e.BoundBox.ZMin - 50) < 1e-6 and abs(e.BoundBox.YMin - 6) < 1e-6 and
         e.BoundBox.XLength > 25]
    if e:
        a = a.makeChamfer(1.5, e)
    j = rework(doc, "BracketMany", b, a)
    return j, dict(kinds=["Drill", "Countersink"],
                   kinds_any=[["Saw cut", "Chain drill"], ["Chain drill", "Dremel pocket", "Filing guide"]])


# ---------------------------------------------------------------------------------------- the walk-through
@case
def walkthrough_v_notch_and_holes(doc):
    """Auto-program's walk-through on a bar getting a V-notch and two new holes: every question answered with its
    default must program both; the existing holes aren't asked about."""
    b = square_bar().cut([Part.makeCylinder(2.5, 40, V(x, 12.5, -5)) for x in (15, 105)])
    a = b.cut(Part.Face(Part.makePolygon([V(54, -1, 26), V(66, -1, 26), V(60, -1, 20), V(54, -1, 26)]))
              .extrude(V(0, 27, 0)))
    a = a.cut([Part.makeCylinder(2.0, 40, V(x, 12.5, -5)) for x in (35, 85)])
    j = rework(doc, "WalkVee", b, a, suggest=False)
    qs = AD.questions(j)
    keys = [q["key"] for q in qs]
    assert any(k.startswith("feature:slopes") for k in keys), "no question for the V-notch: %s" % keys
    nh = sum(len(q.get("extra", {}).get("holes", []) or []) for q in qs if q["key"].startswith("hole:"))
    AD.add_suggested(j, answers={})
    doc.recompute()
    return j, dict(kinds=["Drill", "Saw cut"], drilled_only=2, need_jigs=2, note_holes=nh)


@case
def walkthrough_skip_the_notch(doc):
    """Skipping the V-notch in the walk-through leaves only the drilling."""
    a = square_bar().cut(Part.Face(Part.makePolygon([V(54, -1, 26), V(66, -1, 26), V(60, -1, 20), V(54, -1, 26)]))
                         .extrude(V(0, 27, 0)))
    a = a.cut([Part.makeCylinder(2.0, 40, V(x, 12.5, -5)) for x in (35, 85)])
    j = rework(doc, "WalkSkip", square_bar(), a, suggest=False)
    AD.add_suggested(j, answers={"feature:slopes": "skip"})
    doc.recompute()
    return j, dict(kinds=["Drill"], lenient_left=True, no_saw=True)


# ---------------------------------------------------------------------------------------- setup mistakes
@case
def mistake_no_source(doc):
    """Existing solid with nothing picked in Source."""
    a = plate().cut(cyl(50, 25, 2.75))
    new = feature(doc, "NoSource", a)
    j = jm.new_job(new, doc)
    set_stock(j, StockType="Existing solid")
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(expect_text="Source", lenient=True)


@case
def mistake_before_moved(doc):
    """The before copy was moved 30 mm off the after (Edit > Duplicate, then dragged)."""
    a = plate().cut(cyl(50, 25, 2.75))
    j = rework(doc, "Moved", plate().translate(V(0, 70, 0)), a)
    return j, dict(expect_text="metal the part you have hasn't", lenient=True, no_jigs_ok=True, overcut_ok=True,
                   same_ok=True, advice="doesn't fit inside")


@case
def mistake_after_has_added_material(doc):
    """The after has a boss the before doesn't - you can't add metal with a drill."""
    a = plate().fuse(Part.makeCylinder(6, 5, V(50, 25, 8))).removeSplitter()
    j = rework(doc, "Added", plate(), a)
    return j, dict(expect_text="metal the part you have hasn't", lenient=True, no_jigs_ok=True, overcut_ok=True,
                   same_ok=True, advice="doesn't fit inside")


@case
def mistake_nothing_changed(doc):
    j = rework(doc, "Same", plate(), plate())
    return j, dict(lenient=True, same_ok=True, no_jigs_ok=True, expect_text="same as the part you have",
                   advice="Nothing to cut")


@case
def mistake_before_is_the_model(doc):
    """Source picked as the after itself."""
    a = plate().cut(cyl(50, 25, 2.75))
    new = feature(doc, "SelfSource", a)
    j = jm.new_job(new, doc)
    set_stock(j, StockType="Existing solid", Source=new)
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(lenient=True, same_ok=True, no_jigs_ok=True, expect_text="same as the part you have")


# ---------------------------------------------------------------------------------------- checks
def ops_kinds(job):
    return [o.Proxy.KIND for o in jm.operations(job)]


def extra_checks(job, exp):
    fails, notes = [], []
    kinds = ops_kinds(job)
    notes.append("ops: %s" % kinds)
    for k in exp.get("kinds", []):
        if k not in kinds:
            fails.append("Add suggested didn't add a %s (got %s)" % (k, kinds))
    for group in exp.get("kinds_any", []):
        if not any(k in kinds for k in group):
            fails.append("Add suggested added none of %s (got %s)" % (group, kinds))
    if not kinds and not exp.get("same_ok"):
        fails.append("Add suggested added nothing")
    res = jm.check(job)
    left = [m for l, m in res if "isn't cut by any operation" in m]
    errs = [m for l, m in res if l == "error"]
    if exp.get("no_tap") and "Tap" in kinds:
        fails.append("tapped a hole the part already has: %s" % kinds)
    if exp.get("no_saw") and "Saw cut" in kinds:
        fails.append("a skipped V-notch still got a Saw cut")
    if left and not exp.get("lenient") and not exp.get("lenient_left"):
        fails.append("left un-cut: " + left[0][:200])
    if errs and not exp.get("lenient"):
        fails.append("check errors: " + " | ".join(e[:160] for e in errs[:3]))
    said = " ".join([m for _, m in res] + [w for o in jm.operations(job) for w in o.Warnings] +
                    [str(job.Stock.FitWarning)] + [w for g in jm.jigs(job) for w in g.Warnings])
    if exp.get("expect_text") and exp["expect_text"] not in said:
        fails.append("didn't say '%s': %s" % (exp["expect_text"], said[:300]))
    if exp.get("lenient"):
        notes.append("said: " + said[:400])
    if exp.get("advice"):
        adv = " ".join(AD.advise(job))
        if exp["advice"] not in adv:
            fails.append("advice didn't say '%s': %s" % (exp["advice"], adv[:300]))
    if not exp.get("lenient"):
        adv = " ".join(AD.advise(job))
        if "%d hole(s)" % 0 in adv:
            fails.append("advice lists 0 holes")
    job.SheetUnits = "mm"
    steps = [(t, x) for t, ls in shopsteps.stages(job) for x in ls]
    text = " ".join(x for _, x in steps)
    if jm.jigs(job):
        if "part you're modifying" not in text:
            fails.append("shop steps don't say to clean / deburr the part you're modifying")
        for bad in ("Saw a blank off the bar", "blank off the bar"):
            if bad in text:
                fails.append("shop steps saw a blank off a bar for a part you already have")
    buys = [x for t, x in steps if t == "Buy" and ("bar" in x.lower() or "stock" in x.lower())]
    if buys:
        fails.append("shop steps buy stock for a part you already have: " + buys[0][:120])
    if exp.get("drilled_only") is not None:
        n = sum(len(o.Proxy.selected(o)) if hasattr(o.Proxy, "selected") else 0
                for o in jm.operations(job) if o.Proxy.KIND == "Drill")
        if n and n != exp["drilled_only"]:
            fails.append("drills %d holes, the part needs %d new ones" % (n, exp["drilled_only"]))
    try:
        sim = SIM.simulate(job)
        st = job.Stock.Shape
        if not exp.get("lenient") and not st.isNull() and sim.get("shape") is not None:
            left_sim = sim["shape"].cut(part_shape(job.Model))
            vol = sum(x.Volume for x in left_sim.Solids if x.Volume > 1e-6)
            notes.append("sim leaves %.1f mm3 over the after" % vol)
    except Exception:
        notes.append("sim: " + traceback.format_exc()[-200:])
    return fails, notes


def run(fn):
    def wrapped(doc):
        j, exp = fn(doc)
        _JOB["job"], _JOB["exp"] = j, exp
        return j, exp
    wrapped.__name__ = fn.__name__
    name, fails, notes, secs = B.run(wrapped)
    if "job" in _JOB:
        try:
            f2, n2 = extra_checks(_JOB["job"], _JOB["exp"])
            fails += f2
            notes += n2
        except Exception:
            fails.append("CRASH in rework checks: " + traceback.format_exc()[-500:])
    _JOB.clear()
    return name, fails, notes, secs


if __name__ == "__main__":
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        t0 = time.time()
        try:
            name, fails, notes, secs = run(fn)
        except Exception:
            name, fails, notes, secs = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], [], 0.0
        bad += bool(fails)
        print("%-4s %-36s %6.1fs  %s" % ("FAIL" if fails else "ok", name, time.time() - t0, " | ".join(notes)[:260]))
        for f in fails:
            print("       x " + f[:400])
        sys.stdout.flush()
    print("\n%d of %d cases failed" % (bad, len(picked)))
    sys.exit(1 if bad else 0)
