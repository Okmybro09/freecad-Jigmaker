"""Modifying a part you already have, the PartDesign way (REAL FreeCAD only - the stand-in has no PartDesign):
  * Edit > Duplicate selection on the Body (doc.copyObject(body, True)), then change the copy: the job is made
    from the copy, the original Body is the Existing solid (Source);
  * Part > Create simple copy of the Body as the before, then keep editing the Body itself;
  * existing Hole features changed in the copy: a plain hole made Threaded, holes given a countersink or a
    counterbore.
Each case runs the rework.py checks (and through them the whole break_ops chain).
Run:  freecad-python tests/rework_pd.py [name-substring ...]
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import rework as R  # noqa: E402
from workflows import App, Part, V, jm, set_stock, pd_body, REAL_FREECAD  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402

CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def top_face(feat, z):
    return next("Face%d" % (i + 1) for i, f in enumerate(feat.Shape.Faces)
                if abs(f.CenterOfMass.z - z) < 1e-6 and abs(f.normalAt(0, 0).z) > 0.99)


def sketch_on(body, feat, face, name):
    import Sketcher  # noqa: F401
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport, sk.MapMode = (feat, [face]), "FlatFace"
    return sk


def hole_feature(doc, body, at, pts, name, **props):
    """A PartDesign Hole at pts [(x, y)] on the tip's top face (z = at)."""
    tip = body.Tip
    sk = sketch_on(body, tip, top_face(tip, at), name + "Sk")
    for x, y in pts:
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 3.0))
    hf = body.newObject("PartDesign::Hole", name)
    hf.Profile = sk
    hf.DepthType = "ThroughAll"
    for k, v in props.items():
        setattr(hf, k, v)
    doc.recompute()
    return hf


def pocket_rect(doc, body, at, x0, y0, x1, y1, name):
    tip = body.Tip
    sk = sketch_on(body, tip, top_face(tip, at), name + "Sk")
    pts = [V(x0, y0, 0), V(x1, y0, 0), V(x1, y1, 0), V(x0, y1, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pk = body.newObject("PartDesign::Pocket", name)
    pk.Profile, pk.Type = sk, 1
    doc.recompute()
    return pk


def job_on(doc, after, before):
    j = jm.new_job(after, doc)
    set_stock(j, StockType="Existing solid", Source=before)
    AD.add_suggested(j)
    doc.recompute()
    return j


@case
def pd_duplicate_body_notch_and_holes(doc):
    """Edit > Duplicate selection on the Body, then in the copy: a corner notch Pocket and three new Holes."""
    body, _, _ = pd_body(doc, "Plate", 100, 50, 8, pockets=((15, 25, 3.25), (85, 25, 3.25)))
    cp = doc.copyObject(body, True)
    doc.recompute()
    hole_feature(doc, cp, 8, [(35, 25), (50, 25), (65, 25)], "NewHoles", Diameter=5.5)
    pocket_rect(doc, cp, 8, 80, 35, 101, 51, "Notch")
    assert cp.Shape.Volume < body.Shape.Volume - 100, "copy didn't change"
    j = job_on(doc, cp, body)
    return j, dict(kinds=["Drill"], kinds_any=[["Saw cut", "Filing guide", "Straightedge cut"]], drilled_only=3)


@case
def pd_simple_copy_then_edit_the_body(doc):
    """Part > Create simple copy of the Body (the part as it is), then holes added to the Body itself."""
    body, _, _ = pd_body(doc, "Bracket", 80, 40, 6, pockets=((10, 20, 3.25), (70, 20, 3.25)))
    snap = doc.addObject("Part::Feature", "Bracket (copy)")
    snap.Shape = Part.getShape(body)
    doc.recompute()
    hole_feature(doc, body, 6, [(30, 20), (50, 20)], "Added", Diameter=4.5)
    j = job_on(doc, body, snap)
    return j, dict(kinds=["Drill"], drilled_only=2, need_jigs=1)


@case
def pd_thread_an_existing_hole(doc):
    """A plain 6.8 hole (the M8 tap drill) in the before; the copy's Hole made Threaded M8x1.25."""
    body, _, _ = pd_body(doc, "Block", 60, 40, 15)
    hole_feature(doc, body, 15, [(30, 20)], "TapDrill", Diameter=6.8)
    cp = doc.copyObject(body, True)
    doc.recompute()
    hf = [o for o in cp.Group if o.TypeId == "PartDesign::Hole"][0]
    hf.Threaded, hf.ThreadType, hf.ThreadSize, hf.ModelThread = True, "ISOMetricProfile", "M8x1.25", False
    hf.DepthType = "ThroughAll"
    doc.recompute()
    j = job_on(doc, cp, body)
    return j, dict(kinds=["Tap"], same_ok=False)


@case
def pd_countersink_existing_holes(doc):
    body, _, _ = pd_body(doc, "Cover", 100, 50, 8)
    hole_feature(doc, body, 8, [(15, 25), (85, 25)], "Clear", Diameter=6.6)
    cp = doc.copyObject(body, True)
    doc.recompute()
    hf = [o for o in cp.Group if o.TypeId == "PartDesign::Hole"][0]
    hf.HoleCutType, hf.HoleCutDiameter, hf.HoleCutCountersinkAngle = "Countersink", 13.0, 90.0
    doc.recompute()
    j = job_on(doc, cp, body)
    return j, dict(kinds=["Countersink"], need_jigs=1)


@case
def pd_counterbore_existing_holes(doc):
    body, _, _ = pd_body(doc, "Base", 100, 50, 10)
    hole_feature(doc, body, 10, [(15, 25), (85, 25)], "Clear", Diameter=6.6)
    cp = doc.copyObject(body, True)
    doc.recompute()
    hf = [o for o in cp.Group if o.TypeId == "PartDesign::Hole"][0]
    hf.HoleCutType, hf.HoleCutDiameter, hf.HoleCutDepth = "Counterbore", 11.0, 6.5
    doc.recompute()
    j = job_on(doc, cp, body)
    return j, dict(kinds_any=[["Counterbore", "Mill (bushing)"]], need_jigs=1)


@case
def pd_existing_threaded_hole_not_tapped_again(doc):
    """The before already has a threaded M6 Hole; the copy only gets a new plain hole - no Tap for the old one."""
    body, _, _ = pd_body(doc, "Tab", 60, 30, 6, threaded=((15, 15, "M6x1.0"),))
    cp = doc.copyObject(body, True)
    doc.recompute()
    hole_feature(doc, cp, 6, [(45, 15)], "NewHole", Diameter=5.5)
    j = job_on(doc, cp, body)
    return j, dict(kinds=["Drill"], drilled_only=1, no_tap=True)


@case
def pd_simple_copy_with_a_threaded_hole(doc):
    """Simple copy as the before of a Body that has a threaded M6 Hole: whether it's tapped can't be told - said
    so (JM-W209), and it isn't tapped on a guess."""
    body, _, _ = pd_body(doc, "Lug", 60, 30, 6, threaded=((15, 15, "M6x1.0"),))
    snap = doc.addObject("Part::Feature", "Lug (copy)")
    snap.Shape = Part.getShape(body)
    doc.recompute()
    hole_feature(doc, body, 6, [(45, 15)], "NewHole", Diameter=5.5)
    j = job_on(doc, body, snap)
    return j, dict(kinds=["Drill"], drilled_only=1, no_tap=True, expect_text="can't tell whether they're tapped",
                   lenient=True)


def _face_near(shape, p):
    return "Face%d" % (1 + min(range(len(shape.Faces)), key=lambda i: (shape.Faces[i].CenterOfMass - p).Length))


@case
def pd_modify_pick_on_the_body(doc):
    """Modify job on one Body: the part as it will be (two old holes + three new Hole features + a corner notch
    Pocket); one face of the notch and one new hole clicked."""
    body, _, _ = pd_body(doc, "Plate", 100, 50, 8, pockets=((15, 25, 3.25), (85, 25, 3.25)))
    hole_feature(doc, body, 8, [(35, 25), (50, 25), (65, 25)], "NewHoles", Diameter=5.5)
    pocket_rect(doc, body, 8, 80, 35, 101, 51, "Notch")
    sh = body.Shape
    picks = [_face_near(sh, V(80, 42.5, 4)), _face_near(sh, V(50, 25, 4))]
    j = jm.modify_job(body, picks)
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(kinds=["Drill", "Saw cut"], drilled_only=1)


@case
def pd_modify_new_threaded_hole(doc):
    """A new Threaded M6 Hole feature picked: drilled and tapped; the old plain holes left alone."""
    body, _, _ = pd_body(doc, "Tab", 60, 30, 8, pockets=((10, 15, 3.25),))
    hf = hole_feature(doc, body, 8, [(40, 15)], "Tapped")
    hf.Threaded, hf.ThreadType, hf.ThreadSize, hf.ModelThread = True, "ISOMetricProfile", "M6x1.0", False
    hf.DepthType = "ThroughAll"
    doc.recompute()
    j = jm.modify_job(body, [_face_near(body.Shape, V(40, 15, 4))])
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(kinds=["Tap"])


@case
def pd_modify_hole_made_bigger_after_picking(doc):
    """Pick a new hole, then change its Hole feature from 5.5 to 6.6: the pick follows it."""
    body, _, _ = pd_body(doc, "Strip", 80, 20, 6)
    hf = hole_feature(doc, body, 6, [(40, 10)], "Mount", Diameter=5.5)
    j = jm.modify_job(body, [_face_near(body.Shape, V(40, 10, 3))])
    doc.recompute()
    hf.Diameter = 6.6
    doc.recompute()
    from jigmaker.doc import stock as STK
    names, missing = STK.picked_names(j.Stock)
    assert missing == 0 and names, (names, missing, list(j.Stock.ChangedFaces))
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(kinds=["Drill"], drilled_only=1)


def extra(job, exp):
    fails = []
    kinds = [o.Proxy.KIND for o in jm.operations(job)]
    if exp.get("no_tap") and "Tap" in kinds:
        fails.append("tapped a hole the part already has threaded: %s" % kinds)
    return fails


if __name__ == "__main__":
    if not REAL_FREECAD:
        print("rework_pd.py needs the real FreeCAD (PartDesign)")
        sys.exit(0)
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        t0 = time.time()
        try:
            def keep(doc, fn=fn):
                j, exp = fn(doc)
                keep.job, keep.exp = j, exp
                return j, exp
            keep.__name__ = fn.__name__
            name, fails, notes, secs = R.run(keep)
            if getattr(keep, "job", None) is not None:
                fails += extra(keep.job, keep.exp)
        except Exception:
            name, fails, notes = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], []
        bad += bool(fails)
        print("%-4s %-44s %6.1fs  %s" % ("FAIL" if fails else "ok", name, time.time() - t0, " | ".join(notes)[:260]))
        for f in fails:
            print("       x " + f[:400])
        sys.stdout.flush()
    print("\n%d of %d cases failed" % (bad, len(picked)))
    sys.exit(1 if bad else 0)
