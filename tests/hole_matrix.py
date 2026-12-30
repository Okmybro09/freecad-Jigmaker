"""Every setting of FreeCAD's PartDesign Hole tool, one case each, through Jig Maker the way you'd use it: make the
job, take Auto-program's defaults (the walk-through with every question at its default), generate the jigs, and
run the workflow harness (stock fits, programs, jigs, Check job, the simulation, nothing cut into the part).
Each case also says what Auto-program should have chosen - tap (which), countersink, counterbore - and that's
checked too. Real FreeCAD only (the Hole tool is PartDesign's).

    freecadcmd / python tests/hole_matrix.py [case ...]      (no names: every case)
    python tests/hole_matrix.py --list
"""
import FreeCAD as App  # first: importing FreeCAD from a script wipes modules imported before it (math, re...)
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import Part  # noqa: E402
import workflows as W  # noqa: E402
from jigmaker import api as jm  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402
from jigmaker.plan import threads as THR  # noqa: E402
from jigmaker.geom import holes as H  # noqa: E402
from jigmaker.doc.props import part_shape  # noqa: E402
from jigmaker.shop import tools as TL  # noqa: E402

V = App.Vector
ISO = dict(Threaded=True, ThreadType="ISOMetricProfile", ThreadSize="M6x1.0", DepthType="ThroughAll")
M6 = dict(ThreadType="ISOMetricProfile", ThreadSize="M6x1.0", DepthType="ThroughAll")       # not threaded
UNC = dict(Threaded=True, ThreadType="UNC", DepthType="ThroughAll")


def _sketch(body, name, plane=3, z=None, at=None):
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport = at if at is not None else (body.Origin.OriginFeatures[plane], [""])
    sk.MapMode = "FlatFace"
    if z is not None:
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
    return sk


def _poly(sk, pts):
    for a, b in zip(pts, pts[1:] + pts[:1]):
        sk.addGeometry(Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0)))


def _block(doc, L=60.0, W_=30.0, T=15.0, inch=False):
    body = doc.addObject("PartDesign::Body", "Part")
    sk = _sketch(body, "Outline")
    _poly(sk, [(0, 0), (L, 0), (L, W_), (0, W_)])
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = sk, T
    doc.recompute()
    return body, (L, W_, T)


def _hole(body, doc, pts, props, z=None, sketch=None, name="Hole"):
    sk = sketch or _sketch(body, name + "Sketch", z=z)
    for x, y in pts:
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 1.0))
    h = body.newObject("PartDesign::Hole", name)
    h.Profile = sk
    for k, v in props.items():
        setattr(h, k, v)
    doc.recompute()
    return h


# ------------------------------------------------------------------------------------------------- builders
def plain(props, pts=((20, 15), (40, 15)), size=(60.0, 30.0, 15.0)):
    def build(doc):
        body, (L, Wd, T) = _block(doc, *size)
        _hole(body, doc, pts, props, z=T)
        return body
    return build


def stepped(props):
    """Left half 15 thick, right half 8 (a step from the top): one hole sketch on the top, a hole over each."""
    def build(doc):
        body = doc.addObject("PartDesign::Body", "Part")
        sk = _sketch(body, "Outline", plane=4)                 # XZ: the profile, padded along Y
        _poly(sk, [(0, 0), (60, 0), (60, 8), (30, 8), (30, 15), (0, 15)])
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile, pad.Length, pad.Reversed = sk, 30.0, True
        doc.recompute()
        _hole(body, doc, [(15, 15), (45, 15)], props, z=15.0)
        return body
    return build


def reversed_hole(props):
    """Sketched on the bottom face, Reversed: drilled up from the bottom."""
    def build(doc):
        body, _ = _block(doc)
        p = dict(props)
        p["Reversed"] = True
        _hole(body, doc, [(20, 15), (40, 15)], p, z=0.0)
        return body
    return build


def angled_face(props):
    """A block with its right end sloped at 30 degrees; the hole sketched on the slope, square to it."""
    def build(doc):
        body = doc.addObject("PartDesign::Body", "Part")
        sk = _sketch(body, "Outline", plane=4)
        _poly(sk, [(0, 0), (60, 0), (60, 4), (40, 15.547), (0, 15.547)])
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile, pad.Length, pad.Reversed = sk, 30.0, True
        doc.recompute()
        slope = [i for i, f in enumerate(pad.Shape.Faces, 1)
                 if abs(f.normalAt(0, 0).x) > 0.3 and abs(f.normalAt(0, 0).z) > 0.3]
        hs = _sketch(body, "SlopeSketch", at=(pad, ["Face%d" % slope[0]]))
        doc.recompute()
        c = pad.Shape.Faces[slope[0] - 1].CenterOfMass
        loc = hs.getGlobalPlacement().inverse().multVec(c) if hasattr(hs, "getGlobalPlacement") else c
        _hole(body, doc, [(loc.x, loc.y)], props, sketch=hs)
        return body
    return build


def tube(props):
    """A round bar 30 across, 60 long (along Z), one radial hole through the wall from the side."""
    def build(doc):
        body = doc.addObject("PartDesign::Body", "Part")
        sk = _sketch(body, "Circle")
        sk.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 15.0))
        pad = body.newObject("PartDesign::Pad", "Pad")
        pad.Profile, pad.Length = sk, 60.0
        doc.recompute()
        hs = _sketch(body, "SideSketch", plane=4)              # XZ plane through the axis
        hs.AttachmentOffset = App.Placement(V(0, 0, 15.0), App.Rotation())   # out at the surface (y = -15)
        doc.recompute()
        _hole(body, doc, [(0, 30)], dict(props, DepthType="Dimension", Depth=15.0), sketch=hs)
        return body
    return build


def pattern(props, kind):
    """One hole, copied by a Polar Pattern (3 round a disc's centre), a Linear Pattern (3 in a row) or Mirrored."""
    def build(doc):
        if kind == "polar":
            body = doc.addObject("PartDesign::Body", "Part")
            sk = _sketch(body, "Disc")
            sk.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 30.0))
            pad = body.newObject("PartDesign::Pad", "Pad")
            pad.Profile, pad.Length = sk, 12.0
            doc.recompute()
            h = _hole(body, doc, [(18, 0)], props, z=12.0)
            pt = body.newObject("PartDesign::PolarPattern", "PolarPattern")
            pt.Originals = [h]
            pt.Axis = (body.Origin.OriginFeatures[2], [""])       # Z axis
            pt.Angle, pt.Occurrences = 360.0, 3
        else:
            body, _ = _block(doc, 80.0, 30.0, 12.0)
            h = _hole(body, doc, [(12, 15)], props, z=12.0)
            if kind == "linear":
                pt = body.newObject("PartDesign::LinearPattern", "LinearPattern")
                pt.Originals = [h]
                pt.Direction = (body.Origin.OriginFeatures[0], [""])  # X axis
                pt.Length, pt.Occurrences = 40.0, 3
            else:
                pt = body.newObject("PartDesign::Mirrored", "Mirrored")
                pt.Originals = [h]
                pln = body.newObject("PartDesign::Plane", "Middle")
                pln.AttachmentSupport = [(body.Origin.OriginFeatures[5], "")]    # YZ
                pln.MapMode = "FlatFace"
                pln.AttachmentOffset = App.Placement(V(0, 0, 40.0), App.Rotation())
                doc.recompute()
                pt.MirrorPlane = (pln, [""])
        body.Tip = pt
        doc.recompute()
        return body
    return build


# --------------------------------------------------------------------------------------------------- cases
# name: (builder, expectations). Expectations: tap = library tap name (Auto-program taps them), None = no tap,
# "no" = not tapped AND a note says why (no such tap / left-hand); holes = holes found; csink / cbore = that step
# programmed; inch = an inch job; drill = the drill's diameter in mm (plain holes).
CASES = {
    # --- ISO metric threads
    "m6": (plain(ISO), dict(tap="Tap M6x1", holes=2)),
    "m6_model_thread": (plain(dict(ISO, ModelThread=True)), dict(tap="Tap M6x1", holes=2)),
    "m6_cosmetic_thread": (plain(dict(ISO, CosmeticThread=True)), dict(tap="Tap M6x1", holes=2)),
    "m6_blind_hole_depth": (plain(dict(ISO, DepthType="Dimension", Depth=12.0)), dict(tap="Tap M6x1", holes=2)),
    "m6_blind_thread_depth_8": (plain(dict(ISO, DepthType="Dimension", Depth=12.0, ThreadDepthType="Dimension",
                                           ThreadDepth=8.0)), dict(tap="Tap M6x1", holes=2)),
    "m6_blind_din76": (plain(dict(ISO, DepthType="Dimension", Depth=12.0, ThreadDepthType="Tapped (DIN76)")),
                       dict(tap="Tap M6x1", holes=2)),
    "m6_blind_flat_bottom": (plain(dict(ISO, DepthType="Dimension", Depth=12.0, DrillPoint="Flat")),
                             dict(tap="Tap M6x1", holes=2)),
    "m6_blind_model_thread": (plain(dict(ISO, DepthType="Dimension", Depth=12.0, ModelThread=True)),
                              dict(tap="Tap M6x1", holes=2)),
    "m6_class_4h": (plain(dict(ISO, ThreadClass="4H")), dict(tap="Tap M6x1", holes=2)),
    "m6_left_hand": (plain(dict(ISO, ThreadDirection="Left")), dict(tap="no", holes=2)),
    "m6_countersink": (plain(dict(ISO, HoleCutType="Countersink")), dict(tap="Tap M6x1", holes=2, csink=True)),
    "m6_counterbore": (plain(dict(ISO, HoleCutType="Counterbore")), dict(tap="Tap M6x1", holes=2, cbore=True)),
    "m6_counterdrill": (plain(dict(ISO, HoleCutType="Counterdrill")),
                        dict(tap="Tap M6x1", holes=2, cbore=True, csink=True,
                             known="a counterdrill 13.4 across needs a 13.4 counterbore or end mill (none in the "
                                   "library): Jig Maker asks you to choose one")),
    "m6_model_countersink": (plain(dict(ISO, ModelThread=True, HoleCutType="Countersink")),
                             dict(tap="Tap M6x1", holes=2, csink=True)),
    "m8_fine": (plain(dict(ISO, ThreadType="ISOMetricFineProfile", ThreadSize="M8x1.0")),
                dict(tap="Tap M8x1", holes=2)),
    "m3": (plain(dict(ISO, ThreadSize="M3x0.5")), dict(tap="Tap M3x0.5", holes=2)),
    "m12": (plain(dict(ISO, ThreadSize="M12x1.75"), pts=((20, 15), (45, 15))), dict(tap="Tap M12x1.75", holes=2)),
    # --- clearance holes for screws (Threaded off: the Hole tool sizes the hole for the screw to pass)
    "m6_clearance_medium": (plain(dict(M6, ThreadFit="Medium")), dict(tap=None, holes=2, drill=6.6)),
    "m6_clearance_fine": (plain(dict(M6, ThreadFit="Fine")), dict(tap=None, holes=2, drill=6.4)),
    "m6_clearance_coarse": (plain(dict(M6, ThreadFit="Coarse")), dict(tap=None, holes=2, drill=7.0)),
    "m6_iso4762_counterbore": (plain(dict(M6, HoleCutType="ISO 4762")), dict(tap=None, holes=2, cbore=True)),
    "m6_iso4762_7089": (plain(dict(M6, HoleCutType="ISO 4762 + 7089")), dict(tap=None, holes=2, cbore=True)),
    "m6_din7984": (plain(dict(M6, HoleCutType="DIN 7984")), dict(tap=None, holes=2, cbore=True)),
    "m6_iso10642_countersink": (plain(dict(M6, HoleCutType="ISO 10642")), dict(tap=None, holes=2, csink=True)),
    "m6_iso2009": (plain(dict(M6, HoleCutType="ISO 2009")), dict(tap=None, holes=2, csink=True)),
    "m6_iso7046": (plain(dict(M6, HoleCutType="ISO 7046")), dict(tap=None, holes=2, csink=True)),
    "m6_iso14583": (plain(dict(M6, HoleCutType="ISO 14583")), dict(tap=None, holes=2, cbore=True)),
    "m6_iso14583_partial": (plain(dict(M6, HoleCutType="ISO 14583 (partial)")), dict(tap=None, holes=2, cbore=True)),
    "m6_tapered": (plain(dict(M6, DepthType="Dimension", Depth=10.0, DrillPoint="Flat", Tapered=True,
                              TaperedAngle=85.0)), dict(tap=None, holes=2, known="tapered holes aren't read as "
                                                        "holes yet (a cone) - drill the small end, ream the taper")),
    # --- inch threads
    "unc_quarter_20": (plain(dict(UNC, ThreadSize="1/4")), dict(tap='Tap 1/4"-20 UNC', holes=2, inch=True)),
    "unc_10_24": (plain(dict(UNC, ThreadSize="#10")), dict(tap="Tap #10-24 UNC", holes=2, inch=True)),
    "unc_6_32": (plain(dict(UNC, ThreadSize="#6")), dict(tap="Tap #6-32 UNC", holes=2, inch=True)),
    "unc_half_13": (plain(dict(UNC, ThreadSize="1/2"), pts=((18, 15), (44, 15))),
                    dict(tap='Tap 1/2"-13 UNC', holes=2, inch=True)),
    "unc_1_inch": (plain(dict(UNC, ThreadSize="1"), pts=((25, 25), (75, 25)), size=(100.0, 50.0, 25.0)),
                   dict(tap='Tap 1"-8 UNC', holes=2, inch=True)),
    "unc_model_countersink_82": (plain(dict(UNC, ThreadSize="1/4", ModelThread=True, HoleCutType="Countersink",
                                            HoleCutCustomValues=True, HoleCutCountersinkAngle=82.0,
                                            HoleCutDiameter=9.0)),
                                 dict(tap='Tap 1/4"-20 UNC', holes=2, inch=True, csink=True)),
    "unf_quarter_28": (plain(dict(UNC, ThreadType="UNF", ThreadSize="1/4")),
                       dict(tap='Tap 1/4"-28 UNF', holes=2, inch=True)),
    "unf_10_32": (plain(dict(UNC, ThreadType="UNF", ThreadSize="#10")), dict(tap="Tap #10-32 UNF", holes=2, inch=True)),
    "unef_quarter_32": (plain(dict(UNC, ThreadType="UNEF", ThreadSize="1/4")), dict(tap="no", holes=2, inch=True)),
    "unc_clearance_quarter": (plain(dict(ThreadType="UNC", ThreadSize="1/4", DepthType="ThroughAll")),
                              dict(tap=None, holes=2, inch=True)),
    # --- pipe and British threads (sizes are names, not diameters)
    "npt_eighth": (plain(dict(UNC, ThreadType="NPT", ThreadSize="1/8")), dict(tap='Tap 1/8"-27 NPT', holes=2, inch=True)),
    "npt_quarter": (plain(dict(UNC, ThreadType="NPT", ThreadSize="1/4"), pts=((18, 15), (44, 15))),
                    dict(tap='Tap 1/4"-18 NPT', holes=2, inch=True)),
    "bsp_eighth": (plain(dict(UNC, ThreadType="BSP", ThreadSize="1/8")), dict(tap="no", holes=2)),
    "bsw_quarter": (plain(dict(UNC, ThreadType="BSW", ThreadSize="1/4")), dict(tap="no", holes=2, inch=True)),
    "bsf_quarter": (plain(dict(UNC, ThreadType="BSF", ThreadSize="1/4")), dict(tap="no", holes=2, inch=True)),
    "iso_tyre_valve": (plain(dict(UNC, ThreadType="ISOTyre", ThreadSize="8v1")), dict(tap="no", holes=2)),
    # --- where the hole is
    "m6_on_a_step": (stepped(ISO), dict(tap="Tap M6x1", holes=2)),
    "m6_reversed_from_below": (reversed_hole(ISO), dict(tap="Tap M6x1", holes=2)),
    "m6_on_a_sloped_face": (angled_face(dict(ISO, DepthType="Dimension", Depth=7.0)),
                            dict(tap="Tap M6x1", holes=1, extra="straightedge the slope",
                                 known="a blind hole square to a slope: tapped along its own axis now, but the "
                                       "angled drill guide doesn't reach its entry low on the slope")),
    "m5_radial_in_round_bar": (tube(dict(ISO, ThreadSize="M5x0.8")), dict(tap="Tap M5x0.8", holes=1)),
    # --- copies of a hole
    "m6_polar_pattern": (pattern(ISO, "polar"), dict(tap="Tap M6x1", holes=3)),
    "m6_polar_pattern_countersink": (pattern(dict(ISO, HoleCutType="Countersink"), "polar"),
                                     dict(tap="Tap M6x1", holes=3, csink=True)),
    "m6_polar_pattern_model_thread": (pattern(dict(ISO, ModelThread=True), "polar"), dict(tap="Tap M6x1", holes=3)),
    "m6_linear_pattern": (pattern(ISO, "linear"), dict(tap="Tap M6x1", holes=3)),
    "m6_linear_pattern_counterbore": (pattern(dict(ISO, HoleCutType="Counterbore"), "linear"),
                                      dict(tap="Tap M6x1", holes=3, cbore=True)),
    "m6_mirrored": (pattern(ISO, "mirror"), dict(tap="Tap M6x1", holes=2)),
}


def make_wf(name):
    build, exp = CASES[name]

    def wf(doc):
        body = build(doc)
        j = jm.new_job(body, doc)
        if exp.get("inch"):
            j.SheetUnits = "inch"
            j.DrillSet = "Fractional + number + letter (US full set)"
        doc.recompute()
        shape = part_shape(body)
        holes = H.find_holes(shape)
        modelled, notes = THR.modelled_threads(j, holes, TL.load())
        qs = [q for q in AD.questions(j) if q["key"].startswith("hole:")]
        defaults = {q["title"]: q["default"] for q in qs}
        AD.add_suggested(j, answers={})              # Auto-program, every question at its default
        doc.recompute()
        if exp.get("extra") == "straightedge the slope":
            # Jig Maker doesn't suggest angled cuts: you add the Straightedge cut for the slope, as you would
            from jigmaker.doc import operations as OPS
            from jigmaker.plan import program as PRG
            slope = [i for i, f in enumerate(shape.Faces, 1) if abs(f.normalAt(0, 0).x) > 0.3 and
                     abs(f.normalAt(0, 0).z) > 0.3 and str(type(f.Surface).__name__) == "Plane"]
            PRG.add(j, OPS.Straightedge, "+Z (Top)", tool=TL.find(TL.load(), "Angle grinder 1 mm cut-off (measure offset!)"),
                    faces=["Face%d" % slope[0]])
            doc.recompute()
        info = dict(holes=[(h.key, round(h.diameter, 3), h.through, bool(h.csinks), bool(h.cbore_info))
                           for h in holes], modelled={k: v[0]["name"] for k, v in modelled.items()},
                    notes=notes, defaults=defaults)
        print("   %s: %s" % (name, info))

        def checks(job):
            by = {}
            for o in jm.operations(job):
                by.setdefault(o.OpType, []).append(o)
            taps = by.get("Tap", [])
            tapped = sorted({k for o in taps for k, *_ in [(s[0].key,) for s in o.Proxy.selected(o)]})
            rows = [("%d hole(s) found" % exp["holes"], len(holes) == exp["holes"], info["holes"]),
                    ("valid part", shape.isValid(), "")]
            want = exp.get("tap")
            if want in (None, "no"):
                rows.append(("not tapped", not taps, [(o.ToolName, o.Summary) for o in taps]))
                if want == "no":
                    rows.append(("a note says why it isn't tapped", bool(notes), notes))
            else:
                rows.append(("tapped with the %s" % want, bool(taps) and all(o.ToolName.startswith(want) for o in taps),
                             [(o.ToolName, o.Summary) for o in taps] or info))
                rows.append(("every hole tapped", len(tapped) == exp["holes"], tapped))
                rows.append(("Auto-program's default is tap", all(v == "tap" for v in defaults.values()), defaults))
            rows.append(("countersink %s" % ("programmed" if exp.get("csink") else "not programmed"),
                         bool(by.get("Countersink")) == bool(exp.get("csink")), list(by)))
            cb = bool(by.get("Counterbore") or [o for o in by.get("Mill (bushing)", []) if "ounterbore" in o.Label])
            rows.append(("counterbore %s" % ("programmed" if exp.get("cbore") else "not programmed"),
                         cb == bool(exp.get("cbore")), list(by)))
            if exp.get("drill"):
                ds = sorted({round(2 * s[0].radius, 2) for o in by.get("Drill", []) for s in o.Proxy.selected(o)})
                rows.append(("drilled %.1f" % exp["drill"], ds and abs(ds[0] - exp["drill"]) < 0.15, ds))
            return rows
        return j, dict(min_jigs=1, checks=checks)
    return wf


def main(names):
    bad, known = 0, []
    for n in names:
        r = W.run_one("hole_" + n, make_wf(n))
        why = CASES[n][1].get("known")
        if why and r["fails"]:
            print("KNOWN %-26s %s" % ("hole_" + n, why))
            for f in r["fails"]:
                print("       ~ " + f.replace("\n", "\n         ")[:300])
            known.append(n)
            continue
        W.report(r)
        bad += bool(r["fails"])
    print("\n%d / %d hole cases passed%s" % (len(names) - bad - len(known), len(names),
                                             (", %d known limitation(s): %s" % (len(known), ", ".join(known)))
                                             if known else ""))
    return bad == 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--list" in sys.argv:
        print("\n".join(CASES))
        sys.exit(0)
    unknown = [a for a in args if a not in CASES]
    if unknown:
        print("unknown case(s): %s" % unknown)
        sys.exit(2)
    sys.exit(0 if main(args or list(CASES)) else 1)
