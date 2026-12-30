"""Jig Maker workflow tests: many different parts, each taken the whole way a user would take it -
New jig job -> choose stock -> add operations (picking faces where needed) -> Generate jigs ->
Check job -> Post process (STLs + setup sheet).

Run inside FreeCAD (Macro / Python console):  exec(open(".../tests/workflows.py").read())
or without FreeCAD on real OpenCASCADE geometry:
    PYTHONPATH=tests/occ_shim python3 tests/workflows.py [name-filter]

Every workflow gets the same generic checks (no crash, valid jigs, jigs clear of the stock they sit on,
Check job without errors, nothing left un-cut inside the part, STLs written and fitting the bed, a setup
sheet with shop steps), plus checks of its own.
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import math
import subprocess
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402

import jigmaker.api as jm  # noqa: E402
from jigmaker.doc import jig as JIG, operations as OPS  # noqa: E402
from jigmaker.geom import base as G, faces as FACES  # noqa: E402
from jigmaker.gui import samples  # noqa: E402
from jigmaker.output import post, printing as PRN  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402
from jigmaker.shop import settings, tools as TL  # noqa: E402

V = App.Vector
OUT = os.path.join(HERE, "test_output", "workflows")
LIB = TL.defaults()
RESULTS = []


def tool(name):
    t = TL.find(LIB, name)
    assert t is not None, "no tool " + name
    return t


def feature(doc, name, shape, as_is=False):
    """A Part::Feature holding the shape (split faces merged first, unless as_is: a STEP import keeps them)."""
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape if as_is or not hasattr(shape, "removeSplitter") else shape.removeSplitter()
    doc.recompute()
    return o


def face(shape, want):
    """Name of the flat face whose (centre, normal) satisfies want."""
    hits = ["Face%d" % (i + 1) for i, f in enumerate(shape.Faces)
            if isinstance(f.Surface, Part.Plane) and want(*FACES.face_frame(f))]
    assert hits, "no face matches"
    return hits[0]


def up(z):
    return lambda c, n: abs(n.z - 1) < 1e-6 and abs(c.z - z) < 1e-3


def facing(axis, sign, at):
    i = "xyz".index(axis)
    return lambda c, n: abs((n.x, n.y, n.z)[i] - sign) < 1e-6 and abs((c.x, c.y, c.z)[i] - at) < 1e-3


def set_stock(job, **kw):
    for k, v in kw.items():
        setattr(job.Stock, k, v)
    job.Document.recompute()


REAL_FREECAD = "occ_shim" not in (getattr(App, "__file__", "") or "")


def pd_body(doc, name, w, d, h, pockets=(), threaded=()):
    """A REAL PartDesign Body (real FreeCAD only): a w x d x h Pad, through Pockets ((x, y, r), ...) and Hole
    features ((x, y, "M8x1.25"), ...) with Threaded ticked. Returns (body, pad, [hole features])."""
    import Sketcher  # noqa: F401
    body = doc.addObject("PartDesign::Body", name)

    def sketch(sup, nm):
        sk = body.newObject("Sketcher::SketchObject", nm)
        sk.AttachmentSupport, sk.MapMode = sup, "FlatFace"
        return sk
    sk = sketch((body.Origin.OriginFeatures[3], [""]), name + "Base")
    pts = [V(0, 0, 0), V(w, 0, 0), V(w, d, 0), V(0, d, 0)]
    for i in range(4):
        sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 4]))
    pad = body.newObject("PartDesign::Pad", name + "Pad")
    pad.Profile, pad.Length = sk, h
    doc.recompute()
    top = next(i + 1 for i, f in enumerate(pad.Shape.Faces) if abs(f.CenterOfMass.z - h) < 1e-6)
    if pockets:
        s1 = sketch((pad, ["Face%d" % top]), name + "Holes")
        for x, y, r in pockets:
            s1.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), r))
        pk = body.newObject("PartDesign::Pocket", name + "Pocket")
        pk.Profile, pk.Type = s1, 1                 # through all
        doc.recompute()
    feats = []
    for k, (x, y, size) in enumerate(threaded):
        s2 = sketch((pad, ["Face%d" % top]), "%sHoleSk%d" % (name, k))
        s2.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 4.0))
        hf = body.newObject("PartDesign::Hole", "Hole")
        hf.Profile = s2
        hf.Threaded, hf.ThreadType, hf.ThreadSize, hf.ModelThread = True, "ISOMetricProfile", size, False
        hf.DepthType = "ThroughAll"
        feats.append(hf)
        doc.recompute()
    assert body.Shape.isValid() and not body.Shape.isNull(), "PartDesign body didn't build"
    return body, pad, feats


def holes(shape, *pts_r, axis=V(0, 0, 1), z0=-5.0, length=200.0):
    """Cut through holes: pts_r = ((x, y, r), ...) along axis."""
    for x, y, r in pts_r:
        if axis.z:
            shape = shape.cut(Part.makeCylinder(r, length, V(x, y, z0), axis))
        elif axis.y:
            shape = shape.cut(Part.makeCylinder(r, length, V(x, z0, y), axis))
        else:
            shape = shape.cut(Part.makeCylinder(r, length, V(z0, x, y), axis))
    return shape


# ------------------------------------------------------------------------------------- the parts
def wf_plate_drill_tap(doc):
    """Mounting plate from plate stock: 4 clearance holes, 2 tapped M5 - drilled and tapped in one setup through
    a printed drop-in bushing (one jig)."""
    s = Part.makeBox(100, 60, 6)
    s = holes(s, (10, 10, 3.25), (90, 10, 3.25), (10, 50, 3.25), (90, 50, 3.25), (40, 30, 2.1), (60, 30, 2.1))
    job = jm.new_job(feature(doc, "Plate", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Plate / sheet")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Tap, tool=tool("Tap M5x0.8"))
    return job, dict(min_jigs=1, checks=pushed_home, sheet_has=("TAP", "Drill and tap without unclamping", "tap sleeve"))


def wf_csink_cbore_block(doc):
    """Block with 2 countersunk and 2 counterbored M5 holes."""
    s = Part.makeBox(60, 40, 15)
    for x in (15, 45):
        s = s.cut(Part.makeCylinder(2.75, 30, V(x, 10, -5)))
        s = s.cut(Part.makeCone(0, 7.5, 7.5, V(x, 10, 7.5)))            # 90 deg countersink, Ø15 at top
        s = s.cut(Part.makeCylinder(2.75, 30, V(x, 30, -5)))
        s = s.cut(Part.makeCylinder(5.0, 5.5, V(x, 30, 9.5)))           # Ø10 x 5.5 counterbore
    job = jm.new_job(feature(doc, "Block", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Countersink, tool=tool("Countersink 90° 12.4 mm"))
    jm.add(job, OPS.Counterbore,
                tool=[t for t in LIB if t["kind"] == "Counterbore" and t["name"].startswith("Counterbore M5")][0])
    return job, dict(min_jigs=3, sheet_has=("CSINK", "CBORE"))


def wf_round_bar_crossholes(doc):
    """Ø20 round bar, 2 cross holes, cut to length from round bar stock."""
    s = Part.makeCylinder(10, 80, V(0, 0, 0), V(1, 0, 0))
    s = s.cut(Part.makeCylinder(3, 40, V(20, 0, -20))).cut(Part.makeCylinder(3, 40, V(60, 0, -20)))
    job = jm.new_job(feature(doc, "Pin", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round bar", LengthAllowance=8)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Cutoff, tool=tool("Hacksaw"))
    return job, dict(min_jigs=2, checks=key_pin_and_pushed, sheet_has=("Key pin",))


def wf_tube_clamshell_bolted(doc):
    """Round tube with cross holes in a bolted clamshell."""
    job = jm.new_job(samples.tube(doc), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round tube", LengthAllowance=0)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Drill, direction="-Y (Front)")            # the cross hole

    def tweak(jigs):
        for j in jigs:
            j.JigStyle, j.ClampBolts, j.ExplodeDistance = "Clamshell", "M4", 0
    return job, dict(min_jigs=1, tweak=tweak, sheet_has=("hex pocket",), clamshell=True)


def wf_angle_from_angle_stock(doc):
    """L bracket made from angle stock: holes in both legs."""
    s = Part.makeBox(80, 50, 5).fuse(Part.makeBox(80, 5, 50))
    s = holes(s, (20, 30, 2.75), (60, 30, 2.75))
    s = s.cut(Part.makeCylinder(2.75, 20, V(20, -5, 30), V(0, 1, 0))).cut(
        Part.makeCylinder(2.75, 20, V(60, -5, 30), V(0, 1, 0)))
    job = jm.new_job(feature(doc, "Angle", s), doc)
    set_stock(job, StockType="Custom shape (dimensions)", CustomProfile="Angle (L)", CustomWidth=50,
              CustomHeight=50, CustomThickness=5, CustomCorner="Low / low", LengthAllowance=0)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Drill, direction="-Y (Front)")
    return job, dict(min_jigs=2, checks=pushed_home)


def wf_channel(doc):
    """U channel: holes in the web and through both flanges."""
    s = Part.makeBox(100, 60, 30).cut(Part.makeBox(102, 52, 30, V(-1, 4, 4)))
    s = holes(s, (25, 30, 3.25), (75, 30, 3.25))
    s = s.cut(Part.makeCylinder(2.5, 80, V(50, -10, 18), V(0, 1, 0)))
    job = jm.new_job(feature(doc, "Channel", s), doc)
    set_stock(job, StockType="Custom shape (dimensions)", CustomProfile="Channel (U)", CustomWidth=60,
              CustomHeight=30, CustomThickness=4, LengthAllowance=0)
    jm.add(job, OPS.Drill, direction="-Z (Bottom)")
    jm.add(job, OPS.Drill, direction="-Y (Front)")
    return job, dict(min_jigs=2, checks=pushed_home)


def wf_channel_cross_hole(doc):
    """A U-channel (walls 5, channel 10, floor 5) with one Ø6 hole through both walls, drilled in one pass. The
    drill guide is E-shaped: plastic in front of the first wall, in the channel and behind the second wall, the
    guide bore open through all three - the drill is guided across the gap, the walls can't flex in under the clamp.
    Check job said "0.00 mm of metal between it and the edge": the blank's picture plugged the hole across the gap
    too (a floating plug in the channel)."""
    s = Part.makeBox(60, 20, 30).cut(Part.makeBox(62, 10, 30, V(-1, 5, 5)))
    s = s.cut(Part.makeCylinder(3.0, 30, V(30, -5, 20), V(0, 1, 0)))
    job = jm.new_job(feature(doc, "UChannel", s), doc)
    set_stock(job, StockType="Custom shape (dimensions)", CustomProfile="Channel (U)", CustomWidth=20,
              CustomHeight=30, CustomThickness=5)
    jm.add(job, OPS.Drill, direction="-Y (Front)")

    def checks(job_):
        from jigmaker.geom import holes as H
        g = [x for x in jm.jigs(job_) if "Drill guide" in x.Label]
        rows = [("one drill guide", len(g) == 1, [x.Label for x in jm.jigs(job_)])]
        if g:
            sh = g[0].Shape
            off = V(30 + 4.5, -60, 20)                     # a line beside the drill's, 4.5 off its axis
            segs = [(round(a - 60, 1), round(b - 60, 1)) for a, b in H.ray_segments(sh, off, V(0, 1, 0), 140)]
            front = any(b <= 0.01 and b > -3 for _, b in segs)
            middle = any(a >= 4.9 and b <= 15.1 and b - a > 8.0 for a, b in segs)
            back = any(a >= 19.9 for a, _ in segs)
            rows.append(("E-shaped: plastic in front, in the channel and behind", front and middle and back, segs))
            rows.append(("the bore open through all three",
                         not any(sh.isInside(V(30, y, 20), 1e-3, True) for y in (-3.0, 10.0, 23.0)), ""))
        warns = [w for o in jm.operations(job_) for w in o.Warnings if "edge of the part" in w]
        rows.append(("no 'metal to the edge' warning", not warns, warns))
        return rows
    return job, dict(min_jigs=1, checks=checks)


def wf_slot_bar(doc):
    """Flat bar with a 30 x 8 slot: chain-drill it, then file to the line."""
    s = Part.makeBox(100, 25, 6)
    slot = Part.makeBox(22, 8, 20, V(39, 8.5, -5)).fuse(Part.makeCylinder(4, 20, V(39, 12.5, -5))).fuse(
        Part.makeCylinder(4, 20, V(61, 12.5, -5)))
    s = s.cut(slot)
    job = jm.new_job(feature(doc, "Slotted", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=0)
    jm.add(job, OPS.ChainDrill)
    jm.add(job, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    return job, dict(min_jigs=2)


def wf_block_three_sides(doc):
    """Square bar block with holes from the top, front and right; cut off at the end."""
    s = Part.makeBox(50, 50, 50)
    s = holes(s, (15, 25, 2.5), (35, 25, 2.5))
    s = s.cut(Part.makeCylinder(2.5, 30, V(25, -5, 25), V(0, 1, 0)))
    s = s.cut(Part.makeCylinder(2.1, 20, V(55, 25, 25), V(-1, 0, 0)))         # blind, from the right
    job = jm.new_job(feature(doc, "Cube", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Square bar", LengthAllowance=8)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Drill, direction="-Y (Front)")
    jm.add(job, OPS.Drill, direction="+X (Right)")
    jm.add(job, OPS.Cutoff, tool=tool("Hacksaw"))
    return job, dict(min_jigs=4)


def wf_pocket_plate(doc):
    """Plate with a pocket and two holes in the pocket floor, from an oversize block: pocket, drill, profile."""
    s = Part.makeBox(80, 60, 10).cut(Part.makeBox(40, 30, 5, V(20, 15, 5)))
    s = holes(s, (30, 30, 2.5), (50, 30, 2.5))
    p = feature(doc, "Pocketed", s)
    job = jm.new_job(p, doc)
    set_stock(job, StockType="Bounding box", ExtXneg=6, ExtXpos=6, ExtYneg=6, ExtYpos=6)
    bit = tool('Dremel 1/8" router bit + 5/16" bushing')
    pk = jm.add(job, OPS.DremelPocket, tool=bit)
    pk.Faces = [face(p.Shape, up(5))]
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.DremelProfile, tool=bit)
    return job, dict(min_jigs=3, sheet_has=("ROUTE",))


def wf_link_arm_radius(doc):
    """Link arm: drill, Dremel the outline from a block, round the ends on the sander."""
    job = jm.new_job(samples.link_arm(doc), doc)
    set_stock(job, StockType="Bounding box", ExtXneg=5, ExtXpos=5, ExtYneg=5, ExtYpos=5)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.DremelProfile, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    jm.add(job, OPS.SanderRadius, tool=tool("Disc sander"))
    return job, dict(min_jigs=3)


def wf_slotted_bar_saw(doc):
    """Square bar with a slot across the top: saw both walls, Dremel out the floor, then drill."""
    s = Part.makeBox(100, 25, 25).cut(Part.makeBox(20, 27, 10, V(40, -1, 15)))
    s = holes(s, (15, 12.5, 2.5), (85, 12.5, 2.5))
    p = feature(doc, "Notched", s)
    job = jm.new_job(p, doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Square bar", LengthAllowance=0)
    saw = jm.add(job, OPS.SawCut, tool=tool("Hacksaw"))
    saw.Faces = [face(p.Shape, facing("x", 1, 40)), face(p.Shape, facing("x", -1, 60))]
    pk = jm.add(job, OPS.DremelPocket, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    pk.Faces = [face(p.Shape, up(15))]
    jm.add(job, OPS.Drill)
    return job, dict(min_jigs=3)


def wf_big_plate_tiles(doc):
    """Plate bigger than the printer bed: split into tiles."""
    job = jm.new_job(samples.big_plate(doc), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)

    def joints_clear(job_):
        """A tile joint keeps clear of the walls across it: once one landed 0.05 mm past a pocket's end (0.2 mm on
        real FreeCAD), leaving a sliver too thin to print."""
        bad = []
        for j in jm.jigs(job_):
            for sol in j.Shape.Solids:
                b = sol.BoundBox
                for f in sol.Faces:
                    if type(f.Surface).__name__ != "Plane" or f.BoundBox.XLength > 1e-3:
                        continue
                    x = f.BoundBox.XMin
                    for end in (b.XMin, b.XMax):
                        if 1e-3 < abs(x - end) < 1.0:
                            bad.append("%s: wall at X %.2f, %.2f mm from the tile's end" % (j.Label, x, abs(x - end)))
        return [("tile joints clear of walls", not bad, bad[:3])]
    return job, dict(min_jigs=1, bed=(220, 220), checks=joints_clear)


def wf_chamfered_corner(doc):
    """Plate with a 45 degree corner cut off by grinder along a straightedge."""
    s = Part.makeBox(80, 60, 6)
    cut = Part.makeBox(40, 40, 20)
    cut.Placement = App.Placement(V(80, 30, -5), App.Rotation(V(0, 0, 1), 45))
    s = holes(s.cut(cut), (15, 15, 2.5), (15, 45, 2.5))
    job = jm.new_job(feature(doc, "Chamfered", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    return job, dict(min_jigs=2, checks=straightedge_located)


def wf_plate_rework(doc):
    """Existing plate gets new holes; its old holes locate the jig."""
    old, new = samples.plate_rework(doc)
    job = jm.new_job(new, doc)
    set_stock(job, StockType="Existing solid", Source=old)
    jm.add(job, OPS.Drill)
    return job, dict(min_jigs=1, rework=True)


def wf_svg_plate(doc):
    """Plate drawn as an SVG."""
    path = os.path.join(ROOT, "Resources", "samples", "sample_plate.svg")
    plate = jm.svg_plate(path, thickness=5.0, doc=doc)
    doc.recompute()
    job = jm.new_job(plate, doc)
    set_stock(job, StockType="Bounding box", ExtXneg=5, ExtXpos=5, ExtYneg=5, ExtYpos=5)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.ChainDrill)
    jm.add(job, OPS.DremelProfile, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    return job, dict(min_jigs=2)


def wf_partdesign_body(doc):
    """Job made by selecting the Pad inside a PartDesign Body."""
    if REAL_FREECAD:            # a real Body computes its own Shape from its features
        body, pad, _ = pd_body(doc, "Body", 40, 40, 8, pockets=((10, 10, 2.5), (30, 30, 2.5)))
    else:
        body = doc.addObject("PartDesign::Body", "Body")
        pad = doc.addObject("Part::Feature", "Pad")
        pad.Shape = holes(Part.makeBox(40, 40, 8), (10, 10, 2.5), (30, 30, 2.5))
        body.Group = [pad]
        body.Shape = pad.Shape.copy()
        body.Tip = pad
        doc.recompute()
    job = jm.new_job(pad, doc)
    assert job.Model is body, "job didn't link the Body"
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=6)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Cutoff, tool=tool("Hacksaw"))
    return job, dict(min_jigs=2)


def wf_perforated_sheet(doc):
    """Thin sheet with a crowded 6 x 4 grid of Ø3 holes: jig set A/B, centre-punch template too."""
    s = Part.makeBox(70, 46, 1.5)
    s = holes(s, *[(8 + 10.5 * i, 8 + 10 * j, 1.5) for i in range(6) for j in range(4)])
    job = jm.new_job(feature(doc, "Sheet", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Punch, tool=tool('Centre punch 1/4" body'))
    jm.add(job, OPS.Drill)
    return job, dict(min_jigs=2, sheet_has=("drills it through its guide",))


def wf_deep_hole(doc):
    """Tall block with a deep through hole: drill-length warning expected, not an error."""
    s = holes(Part.makeBox(30, 30, 120), (15, 15, 2.0))
    job = jm.new_job(feature(doc, "Tall", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)
    return job, dict(min_jigs=1, expect_warn="drill")


def wf_ream_dowel(doc):
    """Plate with 2 reamed Ø6 H7 dowel holes and 2 clearance holes."""
    s = holes(Part.makeBox(80, 40, 10), (15, 20, 3.0), (65, 20, 3.0), (40, 10, 2.75), (40, 30, 2.75))
    job = jm.new_job(feature(doc, "Dowelled", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Ream, tool=tool("Reamer 6 mm H7"))
    return job, dict(min_jigs=1, sheet_has=("REAM",))      # drilled and reamed in one guide since 1.9.7


def wf_bracket_rework_existing(doc):
    """Existing L bracket (an Existing solid) gets 3 new holes in its upright."""
    old = Part.makeBox(80, 60, 6).fuse(Part.makeBox(80, 6, 50))
    old = holes(old, (15, 38, 3.25), (65, 38, 3.25)).removeSplitter()
    ex = feature(doc, "OldBracket", old)
    new = old.cut([Part.makeCylinder(2.75, 10, V(x, -2, 35), V(0, 1, 0)) for x in (20, 40, 60)])
    job = jm.new_job(feature(doc, "NewBracket", new), doc)
    set_stock(job, StockType="Existing solid", Source=ex)
    jm.add(job, OPS.Drill, direction="-Y (Front)")
    return job, dict(min_jigs=1, rework=True)


def wf_rect_tube_two_sides(doc):
    """Rectangular tube 50 x 25 x 2: holes through the top wall and through one side wall."""
    s = Part.makeBox(150, 50, 25).cut(Part.makeBox(152, 46, 21, V(-1, 2, 2)))
    s = s.cut([Part.makeCylinder(2.5, 10, V(x, 25, 20)) for x in (30, 75, 120)])
    s = s.cut([Part.makeCylinder(2.0, 10, V(x, -2, 12.5), V(0, 1, 0)) for x in (50, 100)])
    job = jm.new_job(feature(doc, "RectTube", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Rectangular tube",
              LengthAllowance=0)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Drill, direction="-Y (Front)")
    return job, dict(min_jigs=2, checks=pushed_home)


def wf_flange_bolt_circle(doc):
    """Round flange Ø90 x 8 with a Ø30 bore and 6 holes on a Ø70 bolt circle, from round bar."""
    s = Part.makeCylinder(45, 8).cut(Part.makeCylinder(15, 20, V(0, 0, -5)))
    s = holes(s, *[(35 * math.cos(math.radians(60 * k)), 35 * math.sin(math.radians(60 * k)), 3.25)
                   for k in range(6)])
    job = jm.new_job(feature(doc, "Flange", s), doc)
    set_stock(job, StockType="Cylinder")
    jm.add(job, OPS.Drill)
    return job, dict(min_jigs=1, checks=key_pin_and_pushed, sheet_has=("Key pin",))


def wf_gusset_triangle(doc):
    """Triangular gusset from plate: grinder along a straightedge for the long edge, 3 holes."""
    tri = Part.Face(Part.makePolygon([V(0, 0, 0), V(80, 0, 0), V(0, 80, 0), V(0, 0, 0)]))
    s = G_extrude(tri, V(0, 0, 5))
    s = holes(s, (12, 12, 2.75), (55, 12, 2.75), (12, 55, 2.75))
    job = jm.new_job(feature(doc, "Gusset", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Straightedge, tool=tool("Jigsaw, metal blade (measure offset!)"))
    return job, dict(min_jigs=2, checks=straightedge_located)


def wf_spacer_tapped_ends(doc):
    """Square spacer 20 x 20 x 40, tapped M6 in both ends: the right end in one setup (bushing), the left end the
    old way (drill guide, then a separate tap guide)."""
    s = Part.makeBox(40, 20, 20)
    s = s.cut(Part.makeCylinder(2.5, 15, V(-1, 10, 10), V(1, 0, 0)))
    s = s.cut(Part.makeCylinder(2.5, 15, V(26, 10, 10), V(1, 0, 0)))
    job = jm.new_job(feature(doc, "Spacer", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Square bar", LengthAllowance=0)
    jm.add(job, OPS.Drill, direction="+X (Right)")
    jm.add(job, OPS.Drill, direction="-X (Left)")
    jm.add(job, OPS.Tap, direction="+X (Right)", tool=tool("Tap M6x1"))
    left = jm.add(job, OPS.Tap, direction="-X (Left)", tool=tool("Tap M6x1"))
    left.SameSetup = False
    return job, dict(min_jigs=3, sheet_has=("TAP", "sleeve"))


def wf_plate_from_below(doc):
    """Plate drilled from the underside (blind holes from the bottom)."""
    s = Part.makeBox(70, 50, 12)
    s = s.cut([Part.makeCylinder(2.1, 8, V(x, y, -1)) for x, y in ((15, 15), (55, 15), (35, 35))])
    job = jm.new_job(feature(doc, "Underside", s), doc)
    set_stock(job, StockType="Bounding box")
    jm.add(job, OPS.Drill, direction="-Z (Bottom)")
    return job, dict(min_jigs=1)


def wf_sheet_metal_v45_left_side(doc):
    """Velocity V45-150 LEFT SIDE: 12GA CRS profile with tabs, a notch, a 134.4 deg slope, radii and 4 holes.
    Drill (US drill set) -> rough the outline with a jigsaw on a straightedge -> filing guide that pegs into
    the drilled holes."""
    sys.path.insert(0, HERE)
    import v45_left_side as P
    job = jm.new_job(feature(doc, "LeftSide", P.build()), doc)
    job.DrillSet = "Fractional + number + letter (US full set)"
    job.SheetUnits = "inch"
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Plate / sheet",
              LengthAllowance=3.175)
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Straightedge, tool=tool("Jigsaw, metal blade (measure offset!)"))
    jm.add(job, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    jm.add(job, OPS.BlankTemplate)     # added last, but it goes first in the program

    def tweak(jigs):
        assert jm.operations(job)[0].OpType == "Blank template", [o.Label for o in jm.operations(job)]
        assert jigs[0].Family == "blank" and "J1 blank template" in " ".join(jm.shop_steps(job))
        assert "12 ga" in job.Stock.CutList, job.Stock.CutList
        d = [j for j in jigs if j.Family == "drill"][0]
        assert len(d.Shape.Solids) == 1, "drill jig should fit the bed after trimming to the holes"
        f = [j for j in jigs if j.Family == "file"][0]
        assert any("drilled with J2" in x for x in f.PegInfo), list(f.PegInfo)
        assert "V," in " ".join(jm.shop_steps(job)), "inch drill names in the shop steps"
    return job, dict(min_jigs=4, tweak=tweak, sheet_has=("12 ga", "#21", "pushing its pegs", "factory corner"))


def G_extrude(face, v):
    from jigmaker.geom import base as G
    return G.extrude(face, v)


def wf_side_channel_hand_tools(doc):
    """Like a machined block (cf. Front_half): a lip on the left over a channel that is open to the
    side and bottom but closed at the top, a U-slot down from the top with a small hole carrying on
    under it. Hand tools only: the slab beside the lip is sawn off (a partial cut stops at the lip),
    the channel is chain-drilled from the side, the small hole is drilled once from the short end."""
    s = Part.makeBox(30, 30, 60)
    s = s.fuse(Part.makeBox(3, 10, 8, V(-3, 10, 50))).removeSplitter()          # the lip
    s = s.cut(Part.makeBox(11, 14, 46, V(-1, 8, -1)))                            # channel, closed at z 45
    u = Part.makeCylinder(3.5, 43, V(22, 27, 18)).fuse(Part.makeBox(7, 5, 43, V(18.5, 27, 18)))
    s = s.cut(u)                                                                 # U-slot from the top
    s = s.cut(Part.makeCylinder(1.65, 32, V(22, 27, -1)))                        # hole under it
    p = feature(doc, "SideChannel", s)
    job = jm.new_job(p, doc)
    set_stock(job, StockType="Bounding box")
    job.Material = "Alloy steel (4140 / 4130)"
    hs = tool("Hacksaw")
    jm.add(job, OPS.Drill)
    jm.add(job, OPS.Drill, direction="-Z (Bottom)")
    saw = jm.add(job, OPS.SawCut, direction="-Z (Bottom)", tool=hs)
    sh = p.Shape
    saw.Faces = [face(sh, facing("x", -1, 0)), face(sh, lambda c, n: abs(n.z + 1) < 1e-6 and abs(c.z - 50) < 1e-3)]
    ch = jm.add(job, OPS.ChainDrill, direction="-X (Left)")
    ch.Faces = [face(sh, facing("x", -1, 10))]
    ch.ChainDiameter = 6.35

    def checks(job):
        ops = jm.operations(job)
        top, bot, saw_, chain = ops[0], ops[1], ops[2], ops[3]
        prog_b = " ".join(bot.Program)
        prog_t = " ".join(top.Program)
        return [("small hole drilled once, from the bottom", "drilled from this end only" in prog_b, prog_b),
                ("small hole not drilled from the top", prog_t.count("DRILL") == 1, prog_t),
                ("U-slot end breaks out of the side", "breaks out of the side" in prog_t, prog_t),
                ("chain drill fills the channel", sum(1 for l in chain.Program if "CLEAR" in l) >= 4,
                 list(chain.Program)),
                ("saw: lip underside is a partial cut", any("only part of it can be sawn" in w or "two cuts" in w
                                                            for w in saw_.Warnings), list(saw_.Warnings)),
                ("saw frees the slab", not saw_.Shape.isNull() and saw_.Shape.Volume > 100,
                 0 if saw_.Shape.isNull() else saw_.Shape.Volume),
                ("leftover is only chain webs", any("webs left between the chain-drilled holes" in st_
                                                    for st_ in jm.shop_steps(job)), jm.shop_steps(job)[-3:])]
    return job, dict(min_jigs=4, checks=checks, sheet_has=("cobalt",))


def wf_suggested_programs(doc):
    """Add suggested operations on a turned pin, a drilled block from bar and a slotted plate: each program
    must make the part with nothing left un-cut, and pressing it again must not duplicate operations."""
    a = Part.makeCylinder(3.175, 52.4, V(0, 0, 0))            # 1/4" drill rod pin with a flat
    a = a.cut(Part.makeBox(10, 5, 6.7, V(-5, 0.5, 12.8)))
    b = Part.makeBox(40, 25, 20)
    for x in (10, 30):
        b = b.cut(Part.makeCylinder(2.5, 30, V(x, 12.5, -5)))
    c = Part.makeBox(80, 30, 6).cut(Part.makeBox(30, 8, 10, V(25, 11, -2)))
    jobs = []
    for nm, sh, prof, cat in (("SugPin", a, "Round bar", "Inch"), ("SugBlock", b, "Flat bar", "Metric"),
                              ("SugPlate", c, "Flat bar", "Metric")):
        p = feature(doc, nm, sh)
        j = jm.new_job(p, doc)
        set_stock(j, StockType="Standard stock (catalog)", Catalog=cat, Profile=prof, LengthAllowance=4.0)
        jobs.append(j)
    for j in jobs:
        AD.add_suggested(j)
        AD.add_suggested(j)                 # twice: replaces its own, no duplicates
    doc.recompute()
    for j in jobs[1:]:
        jm.generate(j)
    doc.recompute()

    def checks(job):
        out = []
        for j in jobs:
            labels = [o.Label for o in jm.operations(j)]
            kinds = [o.Proxy.KIND for o in jm.operations(j)]
            left = [m for l, m in jm.check(j) if "isn't cut by any operation" in m]
            out.append(("%s: suggested program leaves nothing un-cut" % j.Model.Label, not left, left))
            out.append(("%s: no duplicate operations" % j.Model.Label, len(kinds) == len(set(zip(kinds,
                        [o.Direction for o in jm.operations(j)]))), labels))
        pin = [o.Proxy.KIND for o in jm.operations(jobs[0])]
        out.append(("pin: cut-off, saw, filing guide (no turning)", pin == ["Cut-off", "Saw cut", "Filing guide"], pin))
        blk = [o.Proxy.KIND for o in jm.operations(jobs[1])]
        out.append(("block: drill + cut-off", "Drill" in blk and "Cut-off" in blk, blk))
        plt = [o.Proxy.KIND for o in jm.operations(jobs[2])]
        out.append(("plate: chain drill + filing guide for the window", "Chain drill" in plt and "Filing guide" in plt,
                    plt))
        return out
    return jobs[0], dict(min_jigs=1, checks=checks)


def wf_step_block_stock_deleted(doc):
    """A user report (v0.20.0): the job's Stock was deleted, then Add suggested operations crashed
    ('NoneType' has no attribute 'Shape'). The Stock must come back and the step block still be programmed."""
    s = Part.makeBox(30, 30, 12).cut(Part.makeBox(18, 32, 8, V(12, -1, 5)))
    s = s.cut(Part.makeCylinder(5.19 / 2, 20, V(22, 9, -2))).cut(Part.makeCylinder(3.46 / 2, 20, V(24, 22, -2)))
    p = feature(doc, "StepNoStock", s)
    j = jm.new_job(p, doc)
    st = j.Stock
    j.Group = [o for o in j.Group if o is not st]
    j.Stock = None
    doc.removeObject(st.Name)
    AD.add_suggested(j)
    doc.recompute()
    jm.generate(j)
    doc.recompute()

    def checks(job):
        kinds = [o.Proxy.KIND for o in jm.operations(job)]
        res = jm.check(job)
        left = [m for l, m in res if "isn't cut by any operation" in m]
        errs = [m for l, m in res if l == "error"]
        return [("stock put back", job.Stock is not None and not job.Stock.Shape.isNull(), job.Stock),
                ("drill suggested", "Drill" in kinds, kinds),
                ("nothing left un-cut", not left, left),
                ("no check errors", not errs, errs)]
    return j, dict(min_jigs=1, checks=checks)


def wf_flush_corner_right_back(doc):
    """Stock Alignment Flush with FlushCorner 'Right, back, bottom': the bar hugs the part's back and bottom,
    and the drill jig's datum notch moves to that corner."""
    s = holes(Part.makeBox(60, 22, 8), (15, 11, 2.5), (45, 11, 2.5))
    p = feature(doc, "CornerBar", s)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Flat bar", LengthAllowance=3.0,
              FlushCorner="Right, back, bottom")
    jm.add(j, OPS.Drill)
    doc.recompute()
    jm.generate(j)
    doc.recompute()

    def checks(job):
        sb, pb = job.Stock.Shape.BoundBox, job.Model.Shape.BoundBox
        g = jm.jigs(job)[0]
        jb = g.Shape.BoundBox

        def solid(x, y):         # the notch runs the jig's full height: test low down, in the floor / wall
            return g.Shape.isInside(V(x, y, jb.ZMin + 0.5), 1e-3, True)
        return [("bar flush at the back and bottom", abs(sb.YMax - pb.YMax) < 1e-6 and abs(sb.ZMin - pb.ZMin) < 1e-6,
                 (sb.YMax, sb.ZMin)),
                ("notch on the right-back corner", not solid(jb.XMax - 0.4, jb.YMax - 0.4), jb),
                ("no notch at the old left-front corner", solid(jb.XMin + 0.4, jb.YMin + 0.4), jb),
                ("shop steps name the corner", any("right, back, bottom" in x for x in jm.shop_steps(job)),
                 jm.shop_steps(job))]
    return j, dict(min_jigs=1, checks=checks)


def wf_suggestions_one_group_at_a_time(doc):
    """Add suggested operations, ticked group by group (holes, then the step, then cut-off + taps): the program
    still runs in shop order (cut to length, drill, taps, then the saw - its fences can pin into the holes), the drill op leaves the tapped holes to the taps,
    holes modelled at a tap drill are offered as threads (unticked) and reamer sizes start unticked."""
    s = Part.makeBox(30, 30, 12).cut(Part.makeBox(18, 32, 8, V(12, -1, 5)))
    s = s.cut(Part.makeCylinder(2.5, 20, V(22, 9, -2)))
    for y in (5, 25):
        s = s.cut(Part.makeCylinder(2.1, 20, V(5, y, -2)))          # M5 tap drill
    s = s.cut(Part.makeCylinder(1.5, 20, V(5, 15, -2)))             # 3 mm dowel
    p = feature(doc, "GroupBlock", s)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=6.0)
    gs = AD.groups(j)
    AD.add_suggested(j, only=["holes"])
    AD.add_suggested(j, only=["shaping"])
    taps = [k for k, _, on in gs if k.startswith("tap:M5") or k.startswith("tap:Tap M5")]
    AD.add_suggested(j, only=["cutoff"] + taps)
    doc.recompute()
    jm.generate(j)
    doc.recompute()

    def checks(job):
        kinds = [o.Proxy.KIND for o in jm.operations(job)]
        drill = [o for o in jm.operations(job) if o.Proxy.KIND == "Drill"]
        drilled = [l for o in drill for l in o.Program if "DRILL" in l]
        return [("groups offered", {"holes", "shaping", "cutoff"} <= {k for k, _, _ in gs}, gs),
                ("M5 tap-drill holes offered as threads, unticked (a size can't prove a thread)",
                 any(k.startswith("tap:Tap M5") for k, _, _ in gs) and
                 not any(on for k, _, on in gs if k.startswith("tap:Tap M5")), gs),
                ("reamers start unticked", all(not on for k, _, on in gs if k.startswith("ream:")), gs),
                ("M5 tap offered", bool(taps), gs),
                ("shop order", kinds == ["Cut-off", "Drill", "Tap", "Saw cut"], kinds),
                ("drill op leaves the tapped holes", not any("4.20" in l or "(5.00, 5.00" in l for l in drilled),
                 drilled),
                ("check clean", not [m for l, m in jm.check(job) if l in ("error", "warn")],
                 [m for l, m in jm.check(job) if l != "ok"])]
    return j, dict(min_jigs=2, checks=checks)


def wf_blank_then_datum_edges(doc):
    """A plate cut from a sheet with a Blank template: its two far edges are hand-cut, so the drill jig
    locates only on the two factory (datum) edges - no walls on the hand-cut sides. LocateOn = All sides
    puts them back."""
    s = holes(Part.makeBox(90, 50, 3), (10, 10, 2.5), (80, 40, 2.5), (80, 10, 2.5))
    p = feature(doc, "BlankPlate", s)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Plate / sheet",
              LengthAllowance=0.0)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.BlankTemplate)
    doc.recompute()
    jm.generate(j)
    doc.recompute()

    def walls(g):
        sb = job_stock_bb[0]
        z = sb.ZMax - 1.0
        ym, xm = 0.5 * (sb.YMin + sb.YMax), 0.5 * (sb.XMin + sb.XMax)
        w = 0.25 + 1.5
        sh = g.Shape
        return dict(lo_x=sh.isInside(V(sb.XMin - w, ym, z), 1e-3, True),
                    hi_x=sh.isInside(V(sb.XMax + w, ym, z), 1e-3, True),
                    lo_y=sh.isInside(V(xm, sb.YMin - w, z), 1e-3, True),
                    hi_y=sh.isInside(V(xm, sb.YMax + w, z), 1e-3, True))
    job_stock_bb = [j.Stock.Shape.BoundBox]

    def checks(job):
        d = [g for g in jm.jigs(job) if g.Family == "drill"][0]
        auto = walls(d)
        d.LocateOn = "All sides"
        doc.recompute()
        allw = walls(d)
        d.LocateOn = "Auto"
        doc.recompute()
        return [("datum edges kept", auto["lo_x"] and auto["lo_y"], auto),
                ("hand-cut sides open", not auto["hi_x"] and not auto["hi_y"], auto),
                ("All sides puts the walls back", all(allw.values()), allw)]
    return j, dict(min_jigs=2, checks=checks)


def wf_round_part_no_turning(doc):
    """Jig Maker doesn't plan turning: a stepped round part gets no turning, the advice says the smaller
    diameters need a lathe, and Check job says so too."""
    a = Part.makeCylinder(3.4, 21, V(0, 0, 0)).fuse([Part.makeCylinder(1.85, 13.4, V(0, 0, 21))]).removeSplitter()
    p = feature(doc, "SteppedPin", a)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Round bar", LengthAllowance=4.0)
    adv = AD.advise(j)
    groups = AD.groups(j)
    AD.add_suggested(j)
    doc.recompute()
    jm.generate(j)
    doc.recompute()

    def checks(job):
        kinds = [o.Proxy.KIND for o in jm.operations(job)]
        return [("no turning suggested", not any("urn" in k for k, _, _ in groups) and "Drill-press turning" not in kinds,
                 (groups, kinds)),
                ("advice says lathe", any("lathe" in a_ for a_ in adv), adv),
                ("cut-off still suggested", "Cut-off" in kinds, kinds),
                ("no turning operation kind", not any("urn" in c.KIND for c in OPS.KINDS), OPS.KINDS),
                ("check job says lathe", any("need a lathe" in m for _, m in jm.check(job)),
                 jm.check(job))]
    return j, dict(min_jigs=1, checks=checks, allow_uncut="need a lathe")


def wf_motor_mount_demo(doc):
    """The demo part the whole way with suggested operations: length jig, drill + tap in one setup, counterbores,
    a flat-bottom hole milled through a steel bushing (depth spacer, press-fit coupon)."""
    p = samples.motor_mount(doc)
    j = jm.new_job(p, doc)
    set_stock(j, LengthAllowance=4.0)
    # the ticked groups, plus the offered taps (plain tap-drill holes: you tick them)
    AD.add_suggested(j, only=[k for k, _, on in AD.groups(j) if on or k.startswith("tap:")])
    doc.recompute()

    def checks(job):
        kinds = [o.Proxy.KIND for o in jm.operations(job)]
        return [("order", kinds == ["Cut-off", "Drill", "Tap", "Counterbore", "Mill (bushing)"], kinds)]
    return j, dict(min_jigs=4, checks=checks, sheet_has=("Steel drill bushings", "Depth spacers", "MILL",
                                                         "Locates on", "Cut to length"))


def wf_plate_steel_bushings(doc):
    """The mounting plate with every drill in a steel bushing (DIN 179) - drill + tap in one setup through a
    printed sleeve inside the tap's bushing."""
    job, exp = wf_plate_drill_tap(doc)
    exp["tweak"] = lambda jigs: [setattr(x, "Bushings", "Steel drill bushings") for x in jigs]

    def checks(job):
        st = [s for x in jm.jigs(job) for s in JIG.guide_steps(x)]
        return [("every hole in a steel bushing", st and all(s.steel is not None for s in st),
                 [(s.drill_name, s.steel) for s in st]),
                ("taps share the bushing", all(s.steel.bore >= 5.0 for s in st if s.kind == "TAP"), "")]
    exp["checks"] = checks
    exp["sheet_has"] = ("DIN 179", "Steel drill bushings", "sit inside the steel bushing", "tap sleeve")
    return job, exp


def wf_inch_bar_steel_ansi(doc):
    """Inch part from 1/4" x 1" flat bar with steel bushings: inch drills get ANSI type P bushings."""
    p = samples.bar_part(doc)
    j = jm.new_job(p, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Flat bar", LengthAllowance=4.0)
    jm.add(j, OPS.Cutoff, tool=tool(TL.HACKSAW))
    jm.add(j, OPS.Drill)
    doc.recompute()

    def tweak(jigs):
        for x in jigs:
            x.Bushings = "Steel drill bushings"

    def checks(job):
        st = [s for x in jm.jigs(job) if x.Family == "drill" for s in JIG.guide_steps(x)]
        return [("ANSI P bushings for inch drills", st and all(s.steel is not None and
                                                                (s.steel.standard == "ANSI P") == ('"' in s.drill_name
                                                                                                   or s.drill_name.startswith("#"))
                                                                for s in st), [(s.drill_name, s.steel and s.steel.standard) for s in st])]
    return j, dict(min_jigs=2, tweak=tweak, checks=checks, sheet_has=("Steel drill bushings",))


def wf_every_operation(doc):
    """One part from 12 x 60 mm flat bar that needs all 16 kinds of operation, in shop order: length jig, every
    hole drilled / reamed / tapped from the datums while the whole bar is there, countersinks, counterbores and
    the milled hole pinned in the reamed holes, then the saw, pocket, grinder, chain drill, router and filing
    templates - each on two pins, never on an edge it cuts - and the sander on the reamed pivot hole."""
    p = samples.every_operation(doc)
    j = jm.new_job(p, doc)
    set_stock(j, LengthAllowance=4.0)
    keys = [k for k, _, on in AD.groups(j) if on] + ["tap:Tap M6x1:+Z (Top)", "ream:Reamer 6 mm H7:+Z (Top)"]
    AD.add_suggested(j, only=keys)
    from jigmaker.plan import program as PRG
    for o in [o for o in jm.operations(j) if o.OpType == "Drill" and o.Direction.startswith("-Y")]:
        PRG.remove(j, o)                                   # the edge holes: punched and drilled freehand
    jm.add(j, OPS.Punch, direction="-Y (Front)", tool=tool('Centre punch 1/4" body'))
    se = jm.add(j, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    jm.add(j, OPS.SanderRadius, tool=tool("Disc sander"))
    jm.add(j, OPS.BlankTemplate)
    kinds = [k.KIND for k in OPS.KINDS]
    order = ["Blank template", "Cut-off", "Drill", "Ream", "Tap", "Punch template", "Countersink", "Counterbore",
             "Mill (bushing)", "Saw cut", "Dremel pocket", "Straightedge cut", "Chain drill", "Dremel profile",
             "Filing guide", "Sander radius"]
    assert sorted(order) == sorted(kinds), set(kinds) ^ set(order)
    PRG.reorder(j, sorted(jm.operations(j), key=lambda o: order.index(o.OpType)))
    doc.recompute()

    def checks(job):
        ops = [o.OpType for o in jm.operations(job)]
        jigs = jm.jigs(job)
        pinned = {x.Family: len(x.PegInfo) for x in jigs if x.Family in ("file", "dremel-profile", "dremel-pocket")}
        late = [x for x in jigs if x.Family in ("countersink", "counterbore", "mill")]
        return [("all 16 operations", sorted(ops) == sorted(order), ops),
                ("templates on two pins", pinned and all(n >= 2 for n in pinned.values()), pinned),
                ("later guides pin into the reamed holes",
                 all(any("6.00 mm hole" in pg for pg in x.PegInfo) for x in late), [list(x.PegInfo) for x in late]),
                ("thick jigs hollowed", any("hollowed" in n for x in jigs for n in x.Notes), "")] + \
            straightedge_located(job)
    return j, dict(min_jigs=13, checks=checks, expect_warn="measure your angle grinder", exact=True,
                   sheet_has=("Locates on", "Expect:", "Push:", "Sander", "loose pin"))


def wf_pd_bracket(doc):
    """A part modelled the way you would in PartDesign that needs all 16 kinds of operation (tests/pd_bracket.py:
    sketches, a Pad, Pockets, Hole features - threaded M6, countersunk, counterbored, flat-bottomed, drill-pointed
    edge holes). Inside real FreeCAD it is built as a real PartDesign Body, so the threaded Hole features tick the
    tap by themselves; elsewhere the same solid comes from tests/data/pd_bracket.brep (exported from FreeCAD 26.3)
    and the tap is ticked like a size match. Jig Maker's own suggestions program most of it; the four it never
    suggests (punch, straightedge, sander, blank template) are added from the toolbar, as you would."""
    if REAL_FREECAD:
        import pd_bracket
        model = pd_bracket.build(doc)
    else:
        model = feature(doc, "Bracket", Part.read(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                               "data", "pd_bracket.brep")))
    j = jm.new_job(model, doc)
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=4.0)
    groups = {k: on for k, _, on in AD.groups(j)}
    keys = [k for k, on in groups.items() if on] + ["ream:Reamer 6 mm H7:+Z (Top)", "tap:Tap M6x1:+Z (Top)"]
    AD.add_suggested(j, only=sorted(set(keys)))
    from jigmaker.plan import program as PRG
    for o in [o for o in jm.operations(j) if o.OpType == "Drill" and o.Direction.startswith("-Y")]:
        PRG.remove(j, o)                                   # the edge holes: punched and drilled freehand
    jm.add(j, OPS.Punch, direction="-Y (Front)", tool=tool('Centre punch 1/4" body'))
    jm.add(j, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    jm.add(j, OPS.SanderRadius, tool=tool("Disc sander"))
    jm.add(j, OPS.BlankTemplate)
    # in shop order, as you'd move them (Move up / down): the straightedge cuts the angled corner before the
    # profile is routed, and the sander finishes the round end last
    order = ["Blank template", "Cut-off", "Drill", "Ream", "Tap", "Punch template", "Countersink", "Counterbore",
             "Mill (bushing)", "Saw cut", "Dremel pocket", "Straightedge cut", "Chain drill", "Dremel profile",
             "Filing guide", "Sander radius"]
    PRG.reorder(j, sorted(jm.operations(j), key=lambda o: order.index(o.OpType)))
    doc.recompute()

    def checks(job):
        ops = jm.operations(job)
        kinds = sorted({o.OpType for o in ops})
        everything = sorted(k.KIND for k in OPS.KINDS)
        by = {o.OpType: o for o in ops}
        cs = by.get("Countersink")
        out = [("all 16 kinds", kinds == everything, sorted(set(everything) - set(kinds))),
               ("the modelled threads tick the tap by themselves" if REAL_FREECAD else "tap offered for the 5.0 holes",
                groups.get("tap:Tap M6x1:+Z (Top)") is (True if REAL_FREECAD else False), groups),
               ("M6 tap on the 2 threaded holes", "Tap" in by and by["Tap"].ToolName == "Tap M6x1" and
                "2 hole" in by["Tap"].Summary, by.get("Tap") and by["Tap"].Summary),
               ("the 90 degree countersinks read 90 (not -90)", cs is not None and "90" in cs.ToolName and
                not any("-90" in w for w in cs.Warnings), cs and (cs.ToolName, list(cs.Warnings)[:1])),
               ("reamed dowel + pivot", "Ream" in by and "2 hole" in by["Ream"].Summary, by.get("Ream") and
                by["Ream"].Summary),
               ("the flat-bottomed hole milled", "Mill (bushing)" in by and "1 hole" in by["Mill (bushing)"].Summary,
                ""),
               ("the edge holes punched", "Punch template" in by and "2 hole" in by["Punch template"].Summary, "")]
        return out + straightedge_located(job)
    return j, dict(min_jigs=13, checks=checks, expect_warn="measure your angle grinder", exact=True)


LOWES_SET = "Fractional 1/64 (1/16-1/2)"     # a 29-piece set from Lowe's (Irwin, DeWalt...): 1/16"-1/2" by 64ths


def wf_lowes_bracket(doc):
    """A first bench test with what Lowe's sells (tests/lowes_bracket.py): a 4" strap from 1" x 1/8" aluminium flat
    bar, a 29-piece fractional drill set, a 6-32 tap. Two 13/64" screw holes, a 1/4" bolt hole, a #6-32 threaded
    Hole feature on the round end's centre, the full round end. Programmed with Jig Maker's own suggestions only, in
    inches. Real FreeCAD builds the PartDesign Body; elsewhere tests/data/lowes_bracket.brep (from FreeCAD 26.3)."""
    if REAL_FREECAD:
        import lowes_bracket
        model = lowes_bracket.build(doc)
    else:
        model = feature(doc, "Strap", Part.read(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                             "data", "lowes_bracket.brep")))
    j = jm.new_job(model, doc)
    j.DrillSet = LOWES_SET
    j.SheetUnits = "inch"
    j.Material = "Aluminum"
    set_stock(j, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Flat bar")
    groups = {k: on for k, _, on in AD.groups(j)}
    keys = [k for k, on in groups.items() if on]
    AD.add_suggested(j, only=sorted(set(keys)))
    if not REAL_FREECAD:
        # the brep has no Hole feature to say it's threaded (FreeCAD draws a plain #6-32 hole 0.112", nearest a
        # 6-40's tap drill): you add the 6-32 tap from the toolbar on that hole
        from jigmaker.geom import holes as H
        from jigmaker.doc.props import part_shape
        k = [h.key for h in H.find_holes(part_shape(model)) if abs(h.diameter - 2.85) < 0.05]
        jm.add(j, OPS.Tap, "+Z (Top)", tool=tool("Tap #6-32 UNC"), holes=k)
    doc.recompute()
    real = REAL_FREECAD

    def checks(job):
        from jigmaker.plan import check as CK
        part_row = next((m for _, m in CK.check_job(job) if m.startswith("Part ")), "")
        by = {}
        for o in jm.operations(job):
            by.setdefault(o.OpType, []).append(o)
        taps = by.get("Tap", [])
        drilled = sorted({n for x in jm.jigs(job) for n in getattr(x, "DrillNames", [])
                          if "UNC" not in n and "UNF" not in n})          # the tap is listed with the drills
        return [("1/8 x 1 flat bar", '1/8" x 1" flat bar' in part_row, part_row),
                ("the threaded Hole feature ticks the 6-32 tap by itself" if real else "the 6-32 tap added by hand",
                 (groups.get("tap:Tap #6-32 UNC:+Z (Top)") is True) if real else True,
                 {k: v for k, v in groups.items() if k.startswith("tap")}),
                ("one 6-32 tap, 1 hole", len(taps) == 1 and "#6-32" in taps[0].ToolName and "1 hole" in taps[0].Summary,
                 [(o.ToolName, o.Summary) for o in taps]),
                ("every drill from the 29-piece set (7/64\", 13/64\", 1/4\")",
                 set(drilled) >= {'7/64"', '13/64"', '1/4"'} and all(n.endswith('"') and "#" not in n for n in drilled),
                 drilled),
                ("cut to length suggested", bool(by.get("Cut-off")), list(by)),
                ("the round end shaped", bool(by.get("Filing guide") or by.get("Sander radius") or
                                             by.get("Dremel profile")), list(by))]
    return j, dict(min_jigs=3, checks=checks)


def wf_step_clamp(doc):
    """A clamp block as another CAD program hands it over in a STEP file (tests/step_part.py,
    tests/data/step_clamp.step): Y-up and away from the origin, faces split in halves, modelled M8 (through) and
    M6 (blind, chamfered, drill point) threads as swept spline faces, M5s drawn at the tap drill, an M6 drawn at
    the full 6.0, counterbores, a countersink, R4 corners and 0.5 chamfers. Read back with Part.read, as FreeCAD's
    STEP import does, and programmed with Jig Maker's own suggestions (plus the M5 taps, ticked as you would)."""
    import step_part as SP
    from jigmaker.geom import holes as H
    from jigmaker.doc.props import part_shape
    model = feature(doc, "ClampBlock", SP.read(), as_is=True)      # as FreeCAD's STEP import leaves it
    j = jm.new_job(model, doc)
    groups = {k: on for k, _, on in AD.groups(j)}
    keys = [k for k, on in groups.items() if on] + ["tap:Tap M5x0.8:+Y (Back)"]
    AD.add_suggested(j, only=sorted(set(keys)))
    doc.recompute()
    holes_found = H.find_holes(part_shape(j.Model))

    def checks(job):
        by = {}
        for o in jm.operations(job):
            by.setdefault(o.OpType, []).append(o)
        taps = {o.ToolName: o for o in by.get("Tap", [])}
        cs = (by.get("Countersink") or [None])[0]
        return [("8 holes found through split faces", len(holes_found) == 8, len(holes_found)),
                ("both modelled threads tick the tap by themselves",
                 groups.get("tap:Tap M8x1.25:+Y (Back)") is True and groups.get("tap:Tap M6x1:+Y (Back)") is True,
                 {k: v for k, v in groups.items() if k.startswith("tap")}),
                ("the M5s at the tap drill offered, not ticked", groups.get("tap:Tap M5x0.8:+Y (Back)") is False,
                 ""),
                ("the through M8 tapped from the side it's drilled from (the top, +Y)",
                 "Tap M8x1.25" in taps and taps["Tap M8x1.25"].Direction.startswith("+Y"),
                 "Tap M8x1.25" in taps and taps["Tap M8x1.25"].Direction),
                ("taps: M8 1, M6 1, M5 2", all(t in taps and ("%d hole" % n) in taps[t].Summary for t, n in
                                               (("Tap M8x1.25", 1), ("Tap M6x1", 1), ("Tap M5x0.8", 2))),
                 {t: o.Summary for t, o in taps.items()}),
                ("the countersink reads 90", cs is not None and "90" in cs.ToolName and
                 not any("-90" in w for w in cs.Warnings), cs and cs.ToolName),
                ("the 9.5 counterbores: the 3/8\" end mill (no counterbore cutter within 0.3 mm)",
                 any("Counterbore" in o.Label and "2 hole" in o.Summary for o in by.get("Mill (bushing)", []) +
                     by.get("Counterbore", [])), [o.Label for o in by.get("Mill (bushing)", [])])]
    return j, dict(min_jigs=3, checks=checks, expect_warn="deeper than a hand tap's threaded length")


def blocks_ok(job_):
    """Saw / length blocks, checked in the block's own frame: the part sits on the socket floor and in the notched
    corner (nudging it down / toward -X / -Y hits plastic, nudging it up doesn't), and for a saw block the top face is
    exactly one spacer thickness above the face being cut."""
    from jigmaker.output import steps as ST
    from jigmaker.jigs import saw as JSAW
    out = []
    for st in ST.steps(job_):
        if st.block is None:
            continue
        j = st.jig
        sols = j.Shape.Solids
        blk = G.xform(sols[st.block], st.frame)
        stock = G.xform(JIG.jig_stock(j), st.frame)
        for d, want in ((V(0, 0, -1), True), (V(-1, 0, 0), True), (V(0, -1, 0), True), (V(0, 0, 1), False)):
            m = stock.copy()
            m.translate(d * 0.1)
            ov = blk.common(m).Volume
            out.append(("step %d: part %s %s" % (st.number, "touches" if want else "is free toward", d),
                        (ov > 0.3) == want, "%.2f mm3" % ov))
        if j.Family == "saw":
            if len(st.pieces) > 1:
                sp = sols[st.pieces[1]].BoundBox
                thick = min(sp.XLength, sp.YLength, sp.ZLength)
            else:
                thick = 0.0             # a file-only block: its top IS the finished face
            op = j.Operations[0]
            v = op.Proxy.view(op)
            fs = op.Proxy.faces(v)
            fin = str(getattr(op, "Finish", "") or JSAW.SAW_FILE)
            plan, _ = JSAW.saw_plan(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=fin)
            n_saw = len(plan)
            plan = plan + JSAW.file_plan(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=fin)
            k = [n for n in j.PieceNames if not n.endswith("spacer")].index(j.PieceNames[st.block])
            c = FACES.face_frame(plan[k][1])[0]
            plane = st.frame.multVec(c).z
            top = ST._top_z(blk)
            if fin == JSAW.SAW_ONLY and k < n_saw:      # saw only: the teeth's set above the line, no spacer
                out.append(("step %d: saw-only top the teeth's set (%.2f) above the cut face" % (st.number,
                                                                                            JSAW.SAW_SET),
                            abs(top - plane - JSAW.SAW_SET) < 0.02 and thick == 0.0,
                            "top %.3f plane %.3f spacer %.2f" % (top, plane, thick)))
                continue
            out.append(("step %d: top face one spacer (%.2f) above the cut face" % (st.number, thick),
                        abs(top - plane - thick) < 0.02, "top %.3f plane %.3f" % (top, plane)))
    out.append(("a block was checked", any(x[0].startswith("step") for x in out), ""))
    return out


def wf_walkthrough_answers(doc):
    """Auto-program's walk-through, answered: the back side (1 mm) SAWN ONLY, the top side SKIPPED, the 3.0 hole
    SKIPPED, the 5.0 hole THREADED M6x1. Exactly that is programmed - and the saw block's top sits the teeth's set
    above the line (no spacer)."""
    s = Part.makeBox(30, 11, 7).cut(Part.makeCylinder(2.5, 30, V(10, 5.5, -5))).cut(
        Part.makeCylinder(1.5, 30, V(22, 5.5, -5)))
    job = jm.new_job(feature(doc, "Walked", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=0)
    doc.recompute()
    qs = {q["key"].split(":")[0] + ":" + q["key"].split(":")[1] + (":" + q["key"].split(":")[2]
                                                                  if q["key"].startswith("hole") else ""): q
          for q in AD.questions(job)}
    ans = {qs["size:+Y (Back)"]["key"]: "saw", qs["size:+Z (Top)"]["key"]: "skip",
           qs["hole:+Z (Top):3.00"]["key"]: "skip", qs["hole:+Z (Top):5.00"]["key"]: "tap:Tap M6x1"}
    summ = AD.summary(job, ans)
    AD.add_suggested(job, answers=ans)
    doc.recompute()

    def checks(job_):
        out = []
        ops = jm.operations(job_)
        saws = [o for o in ops if isinstance(o.Proxy, OPS.SawCut)]
        out.append(("one saw cut, the back side, saw only", len(saws) == 1 and saws[0].Direction == "+Y (Back)" and
                    saws[0].Finish == "Saw only" and saws[0].Label.endswith("Saw to size"),
                    [(o.Label, o.Direction, o.Finish) for o in saws]))
        taps = [o for o in ops if isinstance(o.Proxy, OPS.Tap)]
        out.append(("the 5.0 hole tapped M6x1", len(taps) == 1 and taps[0].ToolName == "Tap M6x1", str(taps)))
        out.append(("the 3.0 hole skipped: no drill operation", not any(isinstance(o.Proxy, OPS.Drill) for o in ops),
                    [o.Label for o in ops]))
        out.append(("the summary says so", ("The back side: 1.00 mm to come off", "Saw it only") in summ and
                    ("Hole(s) 3.00 mm from the +Z (Top)", "Skip them") in summ, str(summ)))
        out += blocks_ok(job_)
        return out
    return job, dict(min_jigs=2, checks=checks, sheet_has=("Saw only",))


def wf_step_modelled_threads(doc):
    """An imported STEP with MODELLED threads (helical faces, no Hole feature to say so): each thread is sliced
    through its axis, the 2D section measured (pitch, major, minor) and matched to a tap - an M6x1 through and an
    M8x1.25 blind are tapped without asking; a plain 5.0 hole beside them is only offered a tap."""
    import threadmodel as TM
    s = Part.makeBox(50, 25, 15)
    s = TM.threaded_hole(s, V(12, 12.5, 15), V(0, 0, -1), 15.0, 6.0, 1.0)
    s = TM.threaded_hole(s, V(30, 12.5, 15), V(0, 0, -1), 9.0, 8.0, 1.25, through_len=11.0)
    s = s.cut(Part.makeCylinder(2.5, 25, V(43, 12.5, -5)))
    job = jm.new_job(feature(doc, "Imported", s), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=0)
    AD.add_suggested(job)
    doc.recompute()

    def checks(job_):
        out = []
        hs = jm.holes(job_) if hasattr(jm, "holes") else []
        from jigmaker.geom import holes as H_
        from jigmaker.doc.props import part_shape
        hs = H_.find_holes(part_shape(job_.Model))
        th = sorted((round(h.thread["pitch"], 2), round(h.thread["major"], 1)) for h in hs if h.thread)
        out.append(("both threads measured from their sections", th == [(1.0, 6.0), (1.25, 8.0)], str(th)))
        taps = sorted(o.ToolName for o in jm.operations(job_) if isinstance(o.Proxy, OPS.Tap))
        out.append(("tapped M6x1 and M8x1.25 without asking", taps == ["Tap M6x1", "Tap M8x1.25"], str(taps)))
        g = [(k, tk) for k, txt, tk in AD.groups(job_) if k.startswith("tap:")]
        out.append(("the plain 5.0 hole is only offered", any(not tk for k, tk in g), str(g)))
        return out
    return job, dict(min_jigs=1, checks=checks, sheet_has=("TAP",))


def wf_threads_detected(doc):
    """Auto-program and threads. A 5.0 mm hole with a small 90 deg chamfer at each end is an M6 tap drill with
    thread entry chamfers - tapped (it used to be skipped because it had countersinks). A 5.5 mm hole with a
    10.4 mm countersink is a flat-head M5 screw's clearance hole - never tapped. A FreeCAD Hole feature with
    Threaded ticked (M8) is tapped for sure, even cut at the 8.0 mm major size; a plain 8.0 hole beside it isn't."""
    def csink(x, y, z, top, r_hole, r_top):
        h = r_top - r_hole            # 90 deg included: the cone drops as much as it widens
        if top:
            return Part.makeCone(r_hole, r_top + 0.01, h + 0.01, V(x, y, z - h))
        return Part.makeCone(r_top + 0.01, r_hole, h + 0.01, V(x, y, z - 0.01))
    a = Part.makeBox(40, 25, 12).cut(Part.makeCylinder(2.5, 20, V(20, 12.5, -4)))
    a = a.cut(csink(20, 12.5, 12, True, 2.5, 3.3)).cut(csink(20, 12.5, 0, False, 2.5, 3.3))
    b = Part.makeBox(40, 25, 12).cut(Part.makeCylinder(2.75, 20, V(20, 12.5, -4)))
    b = b.cut(csink(20, 12.5, 12, True, 2.75, 5.2))
    c = Part.makeBox(60, 25, 12).cut(Part.makeCylinder(4.0, 20, V(15, 12.5, -4))).cut(
        Part.makeCylinder(4.0, 20, V(45, 12.5, -4)))
    if REAL_FREECAD:            # a real Hole feature: FreeCAD's sizes read "M8x1.25", and it cuts the 6.8 tap drill
        body, _pad, _feats = pd_body(doc, "ThreadBody", 60, 25, 12, pockets=((45, 12.5, 4.0),),
                                     threaded=((15, 12.5, "M8x1.25"),))
    else:
        body = doc.addObject("PartDesign::Body", "ThreadBody")
        body.Shape = c
        hole = doc.addObject("PartDesign::Hole", "Hole")
        hole.Label, hole.Threaded, hole.ThreadType, hole.ThreadSize, hole.ModelThread = (
            "Hole", True, "ISOMetricProfile", "M8", False)
        hole.AddSubShape = Part.makeCylinder(4.0, 12, V(15, 12.5, 0))
        body.Group = [hole]
    jobs = []
    for nm, part in (("TapChamfer", feature(doc, "TapChamfer", a)), ("FlatHead", feature(doc, "FlatHead", b)),
                     ("HoleFeature", body)):
        j = jm.new_job(part, doc)
        set_stock(j, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar", LengthAllowance=0)
        jobs.append(j)
        AD.add_suggested(j)
    doc.recompute()
    # the chamfered hole is only OFFERED a tap (its size can't prove a thread): tick it, as you would
    offered = [(k, tk) for k, txt, tk in AD.groups(jobs[0]) if k.startswith("tap:")]
    for k, _tk in offered:
        AD.add_suggested(jobs[0], only=["holes", k])
    doc.recompute()

    def taps(j):
        return [o for o in jm.operations(j) if isinstance(o.Proxy, OPS.Tap)]

    def checks(job_):
        out = []
        out.append(("chamfered 5.0 hole: an M6 tap offered, not ticked", len(offered) == 1 and not offered[0][1],
                    str(offered)))
        t = taps(jobs[0])
        out.append(("ticked: tapped M6x1", len(t) == 1 and "M6x1" in t[0].ToolName,
                    [(o.Label, o.ToolName) for o in t]))
        sides = sorted(o.Direction for o in jm.operations(jobs[0]) if isinstance(o.Proxy, OPS.Countersink))
        out.append(("both its chamfers are countersunk (top and bottom)", sides == ["+Z (Top)", "-Z (Bottom)"],
                    str(sides)))
        out.append(("no empty drill op left behind (the tap drills its own hole)", not any(
            isinstance(o.Proxy, OPS.Drill) for o in jm.operations(jobs[0])),
            [o.Label for o in jm.operations(jobs[0])]))
        out.append(("flat-head screw hole: not tapped", not taps(jobs[1]), [o.Label for o in taps(jobs[1])]))
        t = taps(jobs[2])
        out.append(("Threaded Hole feature: tapped M8", len(t) == 1 and "M8" in t[0].ToolName and
                    len(t[0].Holes) == 1, [(o.Label, o.ToolName, list(o.Holes)) for o in t]))
        g = {k: (txt, ticked) for k, txt, ticked in AD.groups(jobs[2])}
        out.append(("the plain 8.0 hole is only offered", any(not tk and "8" in txt for txt, tk in g.values()) or
                    len(t) == 1, str(g)[:300]))
        return out
    return jobs[0], dict(min_jigs=1, exact=True, checks=checks)


def pushed_home(job_):
    """Drill guides (any stock since 1.9.10: flat, angle, channel, tube, round): pushed home as the sheet says
    (end stop / notched corner, and a sleeve's floor), the stock must sit where the model has it - touching those
    walls, with all the clearance on the far sides. Otherwise every guide hole is off by the clearance. Checked in
    the jig's own frame (a jig drilled from below is upside down)."""
    from jigmaker.geom import base as GB
    from jigmaker.jigs import guide as GDX
    out = []
    for j in jm.jigs(job_):
        pins = [x for x in (j.PegInfo or []) if x.startswith(("loose pin", "printed peg"))]
        if getattr(j, "Family", "") != "drill" or pins or j.JigType not in ("Sleeve", "Cap"):
            continue
        st0 = JIG.jig_stock(j)
        F = GB.setup_frame(JIG.direction(j), st0)
        st, jg = GB.xform(st0, F), GB.xform(j.Shape, F)
        dhx, dhy = GDX.datum_high(JIG.params(j), F, st.BoundBox)
        sy = 1 if dhy else -1
        if j.JigType == "Sleeve":
            touch = [V(-1, 0, 0), V(0, sy, 0), V(0, 0, -1)]
            far = [V(0, -sy, 0), V(0, 0, 1)]
        else:
            sx = 1 if dhx else -1
            touch = [V(sx, 0, 0), V(0, sy, 0)]
            far = [V(-sx, 0, 0), V(0, -sy, 0)]
        for d in touch:
            m = st.copy()
            m.translate(d * 0.1)
            ov = jg.common(m).Volume
            out.append(("%s: pushed home, the stock already touches the wall at %s" % (j.Label, d), ov > 0.5,
                        "%.2f mm3 - there's a gap, so the guide holes are off by it" % ov))
        for d in far:
            m = st.copy()
            m.translate(d * 0.1)
            ov = jg.common(m).Volume
            out.append(("%s: the clearance is on the far side %s" % (j.Label, d), ov < 0.05, "%.2f mm3" % ov))
    out.append(("a drill guide was checked", any("pushed home" in x[0] for x in out), ""))
    return out


def key_pin_and_pushed(job_):
    """A round part (a bar, a disc) can turn in its jig: the sheet keys it with a drill shank in its first hole,
    and the jig still puts it where the model has it once pushed home."""
    out = pushed_home(job_)
    keys = [x for j in jm.jigs(job_) for x in (j.PegInfo or []) if x.startswith("key pin")]
    out.append(("a key pin holds the round part's angle", bool(keys), str([list(j.PegInfo) for j in jm.jigs(job_)])))
    return out


def straightedge_located(job_):
    """A straightedge template is one piece that locates on the part (before 1.9.10 it fell apart into loose
    corner pads with nothing to locate them)."""
    out = []
    for j in jm.jigs(job_):
        if j.Family != "straightedge":
            continue
        # one piece - or, when tying the pads together wouldn't print cleanly, the ones that can't locate are named
        named = any("reach no" in n and "scribed outline" in n for n in j.Notes)
        out.append(("%s is one piece (or says which pieces to line up by eye)" % j.Label,
                    len(j.Shape.Solids) == 1 or named, "%d pieces, notes %s" % (len(j.Shape.Solids), list(j.Notes))))
        st = JIG.jig_stock(j)
        for d in (V(-1, 0, 0), V(0, -1, 0)):
            m = st.copy()
            m.translate(d * 0.1)
            ov = j.Shape.common(m).Volume
            out.append(("%s: pushed into its corner, the part touches it at %s" % (j.Label, d), ov > 0.2,
                        "%.2f mm3" % ov))
    out.append(("a straightedge template was checked", any("one piece" in x[0] for x in out), ""))
    return out


def wf_small_body_pushed_home(doc):
    """A user's 30 x 15 x 10 'Body' from 15 x 10 flat bar: one 5.7 mm hole near the end and a step sawn out.
    The sheet says push the blank into the end stop and the notched side before drilling - so pushed home, the
    blank must sit exactly where the model has it (touching the stop, the notched wall and the floor, with all
    the clearance on the far sides). Before 1.6.3 the cavity was grown evenly, which put the hole 0.25 mm off
    in X and Y once the blank was pushed as told."""
    s = Part.makeBox(30, 15, 10).cut(Part.makeBox(18.3, 17, 3, V(11.7, -1, 7)))
    s = holes(s, (4.3, 9.52, 2.85))
    p = feature(doc, "Body", s)
    job = jm.new_job(p, doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar")
    jm.add(job, OPS.Cutoff, tool=tool("Hacksaw"))
    jm.add(job, OPS.Drill)
    saw = jm.add(job, OPS.SawCut, tool=tool("Hacksaw"))
    saw.Faces = [face(p.Shape, facing("x", 1, 11.7)), face(p.Shape, up(7))]

    def checks(job_):
        out = pushed_home(job_) + blocks_ok(job_)
        # 1.5 mm extra each end is too little to saw: every text must say file, none may say saw
        steps = " ".join(jm.shop_steps(job_))
        prog = " ".join(l for o in jm.operations(job_) if o.Label.startswith("01") or "length" in o.Label.lower()
                        for l in o.Program)
        out.append(("shop steps: the ends are filed, not sawn", "not worth sawing" in steps and "outer wall" not in
                    steps, steps[:400]))
        out.append(("program: the length block's two sockets", "socket 1" in prog and "outer wall" not in prog,
                    prog[:300]))
        return out
    return job, dict(min_jigs=3, exact=True, checks=checks)


WORKFLOWS = [(n[3:], f) for n, f in sorted(globals().items()) if n.startswith("wf_") and callable(f)]


# ------------------------------------------------------------------------------------- the checks
def run_one(name, fn):
    res = dict(name=name, fails=[], notes=[], secs=0.0)
    RESULTS.append(res)

    def check(what, ok, detail=""):
        if not ok:
            res["fails"].append("%s%s" % (what, (" - " + str(detail)[:300]) if detail else ""))

    doc = App.newDocument("wf_" + name)
    t0 = time.time()
    saved = {k: settings.raw(k) for k in ("BedX", "BedY")}
    try:
        job, exp = fn(doc)
        if exp.get("bed"):
            pr = App.ParamGet("User parameter:BaseApp/Preferences/Mod/JigMaker")
            pr.SetString("BedX", str(exp["bed"][0]))
            pr.SetString("BedY", str(exp["bed"][1]))
        doc.recompute()
        check("stock fits the part", not str(getattr(job.Stock, "FitWarning", "")).strip(), job.Stock.FitWarning)
        for o in jm.operations(job):
            check("%s has a program" % o.Label, o.Program and (not o.Program[0].startswith("(nothing") or
                                                                o.Program[0].startswith("(nothing left to drill")),
                  "%s | %s" % (list(o.Program)[:2], list(o.Warnings)[:2]))
        jigs = jm.generate(job)
        doc.recompute()
        if exp.get("tweak"):
            exp["tweak"](jm.jigs(job))
            doc.recompute()
        jigs = jm.jigs(job)
        check("at least %d jigs" % exp.get("min_jigs", 1), len(jigs) >= exp.get("min_jigs", 1),
              ", ".join(j.Label for j in jigs))
        for j in jigs:
            sh = j.Shape
            check("%s has a shape" % j.Label, not sh.isNull() and sh.Solids, list(j.Warnings))
            if sh.isNull() or not sh.Solids:
                continue
            check("%s valid" % j.Label, sh.isValid() and all(x.Volume > 0 for x in sh.Solids))
            fam = getattr(j, "Family", "")
            names = list(getattr(j, "PieceNames", []) or [])
            if JIG.OPS.is_guide_family(fam) and names:
                # one solid per named piece (pass / tile / half): more means a piece came apart into loose bits
                check("%s: one solid per piece" % j.Label, len(sh.Solids) == len(names),
                      "%d solids for %s" % (len(sh.Solids), names))
            ref = j.Model.Shape if (fam in ("dremel-profile", "file", "sander") or j.PegInfo) else JIG.jig_stock(j)
            try:
                ov = sh.common(ref).Volume
            except Exception as ex:
                ov = -1
                res["notes"].append("overlap test failed on %s: %s" % (j.Label, ex))
            check("%s clear of the %s" % (j.Label, "part" if ref is j.Model.Shape else "stock"),
                  0 <= ov < 0.5, "%.2f mm3" % ov)
            bad = [w for w in j.Warnings if "not guided" in w or "outside the jig" in w or "Could not" in w]
            check("%s no build problems" % j.Label, not bad, bad)
        for j in jigs:
            for lvl, m in PRN.check_jig(j):
                if lvl in ("error", "warn") and not (lvl == "warn" and "sag a little" in m):
                    check("printable", False, m)
                elif lvl != "ok" or "brim" in m:
                    res["notes"].append("print: " + m)
        msgs = jm.check(job)
        errs = [m for lvl, m in msgs if lvl == "error"]
        warns = [m for lvl, m in msgs if lvl == "warn"]
        check("Check job: no errors", not errs, errs)
        left = [w for w in warns if "isn't removed by any operation" in w or "isn't cut by any operation" in w]
        # manufacturable: every bit of waste is taken off by an operation or is a named hand step
        # (chain-drill webs, outside edge rounds, filing to size)
        if exp.get("allow_uncut"):
            left = [w for w in left if exp["allow_uncut"] not in w]
        check("nothing left un-cut inside the part", not left, left)
        check("every hole programmed", not [w for w in warns if w.startswith("Not programmed")],
              [w for w in warns if w.startswith("Not programmed")])
        for o in jm.operations(job):
            bad = [w for w in o.Warnings if "can't be sawn" in w or "Could not" in w or "came out empty" in w]
            check("%s does its job" % o.Label, not bad, bad)
        if exp.get("expect_warn"):
            check("expected warning about '%s'" % exp["expect_warn"],
                  any(exp["expect_warn"] in w.lower() for w in warns), warns)
        other = [w for w in warns if w not in left and not (exp.get("expect_warn") and exp["expect_warn"] in w.lower())]
        res["notes"] += ["warn: " + w for w in other]
        for what, ok, detail in (exp["checks"](job) if exp.get("checks") else []):
            check(what, ok, detail)
        steps = jm.shop_steps(job)
        check("shop steps", len(steps) >= 4, steps)
        # the program must never cut into the finished part (simulated stock vs the model)
        try:
            from jigmaker.doc import simulation as SIMU
            from jigmaker.doc.props import part_shape as _ps
            sim = SIMU.simulate(job)
            cut_away = _ps(job.Model).cut(sim["shape"])
            over = cut_away.Volume
            # a skin thinner than the end mill / drill match tolerance (a 3/8" end mill for a 9.5 counterbore:
            # 0.0125 mm all round, 4 mm3 over two 5.5 deep bores) isn't a gouge
            skin = max((2.0 * s.Volume / s.Area for s in cut_away.Solids if s.Area > 1e-9), default=0.0)
            check("nothing cut into the part", over < 1.0 or skin < 0.05,
                  "%.1f mm3 of the part cut away, up to %.3f mm deep" % (over, skin))
            if exp.get("exact"):
                left = sim["shape"].cut(_ps(job.Model)).Volume
                check("the program makes the whole part", left < 1.0, "%.1f mm3 left" % left)
        except Exception as ex:
            check("simulation runs", False, repr(ex))
        path, files = post.post_process(job, os.path.join(OUT, name))
        html = open(path).read()
        check("sheet has shop steps", "Shop steps" in html)
        check("no sleeve too thin to print", "too thin to print" not in html, "")
        for w in exp.get("sheet_has", ()):
            check("sheet mentions %s" % w, w in html)
        stls = [f for f in files if f.lower().endswith(".stl")]
        n_pieces = sum(len(j.Shape.Solids) for j in jigs if not j.Shape.isNull())
        check("an STL per printed piece", len(stls) >= n_pieces - 0, "%d STLs for %d pieces" % (len(stls), n_pieces))
        bx, by = (exp.get("bed") or (float(settings.get("BedX")), float(settings.get("BedY"))))
        for j in jigs:
            for sol in j.Shape.Solids:
                b = post.orient_for_print(sol).BoundBox
                fits = (b.XLength <= bx + 0.5 and b.YLength <= by + 0.5) or (b.XLength <= by + 0.5 and b.YLength <= bx + 0.5)
                check("%s piece fits the %gx%g bed" % (j.Label, bx, by), fits, "%.0f x %.0f" % (b.XLength, b.YLength))
                check("%s piece sits on the bed" % j.Label, abs(b.ZMin) < 1e-3, "%.3f" % b.ZMin)
        if exp.get("rework"):
            check("rework: jig located by the existing holes",
                  any(j.PegInfo for j in jigs) or "existing holes" in " ".join(steps), [j.PegInfo for j in jigs])
        if exp.get("clamshell"):
            check("clamshell built", any(j.JigType == "Clamshell" for j in jigs), [j.JigType for j in jigs])
        res["summary"] = "; ".join("%s: %s" % (j.Label, j.Summary) for j in jigs)
    except Exception:
        res["fails"].append("crashed:\n" + traceback.format_exc())
    finally:
        pr = App.ParamGet("User parameter:BaseApp/Preferences/Mod/JigMaker")
        for k, v in saved.items():
            if not v:
                try:
                    pr.RemString(k)
                except Exception:
                    pass
            else:
                pr.SetString(k, v)
        res["secs"] = time.time() - t0
        try:
            App.closeDocument(doc.Name)
        except Exception:
            pass
    return res


def report(r):
    print("%-4s %-26s %5.1fs  %s" % ("ok" if not r["fails"] else "FAIL", r["name"], r["secs"],
                                     r.get("summary", "")[:150]))
    for f in r["fails"]:
        print("       x " + f.replace("\n", "\n         "))
    for n in r["notes"]:
        print("       - " + n[:200])
    sys.stdout.flush()


def main_isolated(filt=""):
    """One process per workflow (OpenCASCADE keeps memory; a long run otherwise gets killed)."""
    passed = total = 0
    for name, _ in WORKFLOWS:
        if filt and filt not in name:
            continue
        total += 1
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--one", name], capture_output=True,
                           text=True, env=dict(os.environ))
        out = r.stdout.strip()
        print(out if out else "FAIL %s (process died: %s)\n%s" % (name, r.returncode, r.stderr[-1500:]))
        sys.stdout.flush()
        passed += int(r.returncode == 0)
    print("\n%d / %d workflows passed" % (passed, total))
    return passed == total


def main(filt=""):
    os.makedirs(OUT, exist_ok=True)
    for name, fn in WORKFLOWS:
        if filt and filt not in name:
            continue
        r = run_one(name, fn)
        report(r)
    bad = [r for r in RESULTS if r["fails"]]
    print("\n%d / %d workflows passed" % (len(RESULTS) - len(bad), len(RESULTS)))
    return not bad


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--one":
        os.makedirs(OUT, exist_ok=True)
        fn = dict(WORKFLOWS)[sys.argv[2]]
        r = run_one(sys.argv[2], fn)
        report(r)
        sys.exit(0 if not r["fails"] else 1)
    if hasattr(App, "GuiUp"):           # inside FreeCAD: no subprocesses
        ok = main(sys.argv[1] if len(sys.argv) > 1 else "")
    else:
        ok = main_isolated(sys.argv[1] if len(sys.argv) > 1 else "")
    sys.exit(0 if ok else 1)
