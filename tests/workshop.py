"""A workshop day in Modify mode (REAL FreeCAD only - PartDesign): pre-made parts as PartDesign Bodies, each given
the everyday changes you'd make at the bench, set up the way you would - the change modelled as a feature on the
Body, a New modify job with one face of each change clicked (or a copy as Existing solid), Add suggested, Generate
jigs - through the whole rework.py / break_ops chain, plus a printout of the program, jigs and shop steps for a
bench-sense read.

Parts: a mounting plate (120 x 60 x 10, four corner holes), a shaft (Ø20 round bar), an angle bracket, a block.
Changes: drill holes, drill and tap, grind the top down 1 mm, grind a tab down, re-chamfer an edge (by picking, and
with a copy), saw an end off + file a flat + a tapped cross hole, cut a corner off + drill an upright, counterbores on
old holes, a V-groove.
Run:  freecad-python tests/workshop.py [name-substring ...]    (WORKSHOP_SHOW=1 prints each job's steps)
"""
import FreeCAD  # first  # noqa: F401
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import rework as R  # noqa: E402
import rework_pd as RP  # noqa: E402
from workflows import App, Part, V, jm, set_stock, REAL_FREECAD  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402
from jigmaker.plan import shopsteps  # noqa: E402

CASES = []
SHOW = os.environ.get("WORKSHOP_SHOW")


def case(fn):
    CASES.append(fn)
    return fn


# ------------------------------------------------------------------------------------------- building the parts
def body_of(doc, name):
    return doc.addObject("PartDesign::Body", name)


def pad_rect(doc, body, w, d, h, name):
    import Sketcher  # noqa: F401
    sk = body.newObject("Sketcher::SketchObject", name + "Sk")
    sk.AttachmentSupport, sk.MapMode = (body.Origin.OriginFeatures[3], [""]), "FlatFace"
    pts = [V(0, 0, 0), V(w, 0, 0), V(w, d, 0), V(0, d, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pad = body.newObject("PartDesign::Pad", name)
    pad.Profile, pad.Length = sk, h
    doc.recompute()
    return pad


def sub_cyl(doc, body, name, r, h, at, axis=V(0, 0, 1)):
    """A subtractive cylinder (a hole, a counterbore) placed in the body's coordinates."""
    c = body.newObject("PartDesign::SubtractiveCylinder", name)
    c.Radius, c.Height = r, h
    c.Placement = App.Placement(at, App.Rotation(V(0, 0, 1), axis))
    doc.recompute()
    return c


def sub_box(doc, body, name, l, w, h, at):
    b = body.newObject("PartDesign::SubtractiveBox", name)
    b.Length, b.Width, b.Height = l, w, h
    b.Placement = App.Placement(at, App.Rotation())
    doc.recompute()
    return b


def chamfer(doc, body, name, edge_pick, size):
    """A PartDesign Chamfer on the tip's edge nearest a point."""
    tip = body.Tip
    sh = tip.Shape
    p = V(*edge_pick)
    i = min(range(len(sh.Edges)), key=lambda k: sh.Edges[k].distToShape(Part.Vertex(p))[0])
    ch = body.newObject("PartDesign::Chamfer", name)
    ch.Base = (tip, ["Edge%d" % (i + 1)])
    ch.Size = size
    doc.recompute()
    return ch


def tapped_down(doc, body, name, x, y, z_top, size):
    """A threaded PartDesign Hole drilled straight down from z_top (a sketch on a plane at that height)."""
    import Sketcher  # noqa: F401
    sk = body.newObject("Sketcher::SketchObject", name + "Sk")
    sk.AttachmentSupport, sk.MapMode = (body.Origin.OriginFeatures[3], [""]), "FlatFace"
    sk.AttachmentOffset = App.Placement(V(0, 0, z_top), App.Rotation())
    sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 3.0))
    hf = body.newObject("PartDesign::Hole", name)
    hf.Profile = sk
    hf.Threaded, hf.ThreadType, hf.ThreadSize, hf.ModelThread = True, "ISOMetricProfile", size, False
    hf.DepthType = "ThroughAll"
    doc.recompute()
    return hf


def plate(doc, name, h=10.0):
    """The mounting plate as it was made: 120 x 60 x h, Ø6.6 holes 10 in from each corner."""
    b = body_of(doc, name)
    pad_rect(doc, b, 120, 60, h, name + "Pad")
    for k, (x, y) in enumerate(((10, 10), (110, 10), (10, 50), (110, 50))):
        sub_cyl(doc, b, "%sCorner%d" % (name, k), 3.3, h + 2, V(x, y, -1))
    return b


def shaft(doc, name, length):
    b = body_of(doc, name)
    c = b.newObject("PartDesign::AdditiveCylinder", name + "Bar")
    c.Radius, c.Height = 10.0, length
    c.Placement = App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), V(1, 0, 0)))
    doc.recompute()
    return b


def angle_bracket(doc, name):
    """80 long, a 50 base and a 40 upright, 6 thick, two Ø6.6 holes in the base."""
    import Sketcher  # noqa: F401
    b = body_of(doc, name)
    sk = b.newObject("Sketcher::SketchObject", name + "Sk")
    sk.AttachmentSupport, sk.MapMode = (b.Origin.OriginFeatures[4], [""]), "FlatFace"     # XZ plane
    pts = [V(0, 0, 0), V(50, 0, 0), V(50, 6, 0), V(6, 6, 0), V(6, 40, 0), V(0, 40, 0)]
    for i in range(len(pts)):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % len(pts)]))
    pad = b.newObject("PartDesign::Pad", name + "Pad")
    pad.Profile, pad.Length, pad.Reversed = sk, 80, True
    doc.recompute()
    bb = b.Shape.BoundBox
    for k, y in enumerate((bb.YMin + 15, bb.YMin + 65)):
        sub_cyl(doc, b, "%sBase%d" % (name, k), 3.3, 10, V(30, y, -2))
    return b


def block(doc, name):
    b = body_of(doc, name)
    pad_rect(doc, b, 60, 40, 25, name + "Pad")
    for k, x in enumerate((15, 45)):
        sub_cyl(doc, b, "%sHole%d" % (name, k), 2.75, 30, V(x, 20, -2))
    return b


def near(shape, p):
    return R.face_where(shape, p)


def modify(doc, body, picks, longer=()):
    sh = body.Shape
    names = [n for p in picks for n in (p(sh) if callable(p) else [near(sh, p)])]
    j = jm.modify_job(body, names, longer=list(longer))
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    return j


def holes_d(sh, d):
    return R._holes_d(sh, d)


# ------------------------------------------------------------------------------------------- the jobs
@case
def plate_drill_two_holes(doc):
    """Two Ø5 holes added to the mounting plate - one click on each."""
    b = plate(doc, "Plate1")
    for k, x in enumerate((45, 75)):
        sub_cyl(doc, b, "New%d" % k, 2.5, 12, V(x, 30, -1))
    j = modify(doc, b, [(45, 30, 5), (75, 30, 5)])
    return j, dict(kinds=["Drill"], drilled_only=2, modify=True)


@case
def plate_drill_and_tap_m6(doc):
    """An M6 tapped hole in the middle (a Threaded Hole feature) - drilled and tapped in one setup."""
    b = plate(doc, "Plate2")
    tapped_down(doc, b, "Tapped", 60, 30, 10, "M6x1.0")
    j = modify(doc, b, [(60, 30, 5)])
    return j, dict(kinds=["Tap"], modify=True)


@case
def plate_grind_top_down_1mm(doc):
    """The whole top ground down 1 mm (the finished plate is 9 thick): Longer now at the top by 1."""
    b = plate(doc, "Plate3", h=9.0)
    j = modify(doc, b, [], longer=[("+Z (Top)", 1.0)])
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]], modify=True)


@case
def plate_grind_tab_down(doc):
    """One end (the last 30 mm) ground 2 mm lower - a step: click its floor."""
    b = plate(doc, "Plate4")
    sub_box(doc, b, "Ground", 31, 62, 3, V(90, -1, 8))
    j = modify(doc, b, [(105, 30, 8)])
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]], modify=True)


@case
def plate_rechamfer_by_picking(doc):
    """A 1 mm chamfer along one top edge made 3 mm - clicked: Jig Maker takes the edge as sharp now (it can't
    know the old 1 mm), so it plans the whole 3 mm."""
    b = plate(doc, "Plate5")
    ch = chamfer(doc, b, "Chamfer", (60, 60, 10), 1.0)
    ch.Size = 3.0
    doc.recompute()
    j = modify(doc, b, [(60, 58.5, 8.5)])
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]], modify=True, note_removed=True)


@case
def plate_rechamfer_with_a_copy(doc):
    """The same re-chamfer with a copy of the plate as it is (1 mm chamfer) as Existing solid: only the 1 -> 3 mm
    band is planned."""
    b = plate(doc, "Plate6")
    chamfer(doc, b, "Chamfer", (60, 60, 10), 1.0)
    cp = doc.copyObject(b, True)
    doc.recompute()
    ch = [o for o in cp.Group if o.TypeId == "PartDesign::Chamfer"][0]
    ch.Size = 3.0
    doc.recompute()
    j = jm.new_job(cp, doc, mode="Modify")
    set_stock(j, StockType="Existing solid", Source=b)
    AD.add_suggested(j)
    doc.recompute()
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]], note_removed=True)


@case
def shaft_shorten_flat_and_tap(doc):
    """A Ø20 shaft 15 mm too long: the end sawn off (Longer now), a 2 mm flat filed 30 long, and an M6 tapped hole
    down through the flat."""
    b = shaft(doc, "Shaft", 105)
    sub_box(doc, b, "Flat", 30, 30, 5, V(40, -15, 8))
    tapped_down(doc, b, "Cross", 55, 0, 8, "M6x1.0")
    j = modify(doc, b, [(55, 0, 8), (55, 0, 0)], longer=[("+X (Right)", 15.0)])
    return j, dict(kinds=["Tap"], kinds_any=[["Saw cut", "Cut-off"], ["Filing guide", "Saw cut"]], modify=True)


@case
def bracket_corner_off_and_upright_hole(doc):
    """The angle bracket: the upright's top corner cut off 10 x 10 at one end, and a Ø6.6 hole through the
    upright."""
    b = angle_bracket(doc, "Angle")
    bb = b.Shape.BoundBox
    sub_box(doc, b, "Corner", 10, 12, 10, V(-3, bb.YMax - 10, 30))
    sub_cyl(doc, b, "UpHole", 3.3, 12, V(-3, bb.YMin + 40, 25), axis=V(1, 0, 0))
    j = modify(doc, b, [(3, bb.YMax - 10, 35), (3, bb.YMin + 40, 25)])
    return j, dict(kinds=["Drill"], kinds_any=[["Saw cut", "Filing guide", "Straightedge cut"]], modify=True)


@case
def block_counterbores_on_old_holes(doc):
    """Counterbores Ø10 x 5.5 deep on the block's two Ø5.5 holes (for M5 cap screws) - click each counterbore."""
    b = block(doc, "Block1")
    for k, x in enumerate((15, 45)):
        sub_cyl(doc, b, "Cbore%d" % k, 5.0, 6, V(x, 20, 19.5))
    walls = lambda sh: ["Face%d" % (i + 1) for i, f in enumerate(sh.Faces)
                        if f.Surface.__class__.__name__ == "Cylinder" and abs(f.Surface.Radius - 5.0) < 0.01]
    j = modify(doc, b, [walls])
    return j, dict(kinds_any=[["Counterbore", "Mill (bushing)"]], no_drill=True, modify=True)


@case
def block_v_groove(doc):
    """A 90-degree V-groove 4 deep across the block's top."""
    import Sketcher  # noqa: F401
    b = block(doc, "Block2")
    sk = b.newObject("Sketcher::SketchObject", "VeeSk")
    sk.AttachmentSupport, sk.MapMode = (b.Origin.OriginFeatures[4], [""]), "FlatFace"     # XZ plane
    pts = [V(26, 25.01, 0), V(34, 25.01, 0), V(30, 21, 0)]
    for i in range(3):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 3]))
    pk = b.newObject("PartDesign::Pocket", "Vee")
    pk.Profile, pk.Type, pk.Midplane = sk, 1, True
    doc.recompute()
    bb = b.Shape.BoundBox
    j = modify(doc, b, [(28, (bb.YMin + bb.YMax) / 2, 23)])
    return j, dict(kinds_any=[["Saw cut", "Filing guide"]], modify=True)


# ------------------------------------------------------------------------------------------- run + show
def show(j):
    st = j.Stock
    print("    stock:", st.CutList)
    try:
        gone = st.Shape.cut(R.part_shape(j.Model)).Volume
        print("    comes off: %.0f mm3" % gone)
    except Exception:
        pass
    for o in jm.operations(j):
        print("    op %-20s %s" % (o.Label, " | ".join(o.Program)[:150]))
    for g in jm.jigs(j):
        print("    jig", g.Label, "-", getattr(g, "Summary", ""))
    if SHOW:
        for t, ls in shopsteps.stages(j):
            for x in ls:
                print("      [%s] %s" % (t, x[:200]))


if __name__ == "__main__":
    if not REAL_FREECAD:
        print("workshop.py needs the real FreeCAD (PartDesign)")
        sys.exit(0)
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        t0 = time.time()
        kept = {}
        try:
            def keep(doc, fn=fn):
                j, exp = fn(doc)
                kept["j"], kept["exp"] = j, exp
                return j, exp
            keep.__name__ = fn.__name__
            name, fails, notes, secs = R.run(keep)
        except Exception:
            name, fails, notes = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], []
        bad += bool(fails)
        print("%-4s %-40s %6.1fs  %s" % ("FAIL" if fails else "ok", name, time.time() - t0, " | ".join(notes)[:200]))
        for f in fails:
            print("       x " + f[:400])
        if "j" in kept:
            try:
                show(kept["j"])
            except Exception:
                print("    (show failed: %s)" % traceback.format_exc()[-200:])
        sys.stdout.flush()
    print("\n%d of %d jobs failed" % (bad, len(picked)))
    sys.exit(1 if bad else 0)
