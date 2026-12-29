"""A 'needs every operation' mounting bracket, modelled the way a user would in PartDesign (real FreeCAD only):
sketches, a Pad, Pockets and Hole features (threaded, countersunk, counterbored, flat-bottomed, drill-pointed).

    build(doc) -> the Body           (200 x 60 x 12 mm, from 12 x 60 flat bar)

Features and the operation each one calls for:
  tenon step at the left end (12 -> 6 thick, 20 long)       Saw cut (+ filing)
  angled corner 10 x 10 at the front-left                   Straightedge cut
  full round right end R30 on the pivot hole                Sander radius (pivot = the reamed hole)
  concave scallop R15 in the back edge                      Dremel profile
  blind pocket 30 x 24 x 4 deep, R3 corners                 Dremel pocket
  through slot 34 x 16 (R8 ends: drilled 16, the middle    Chain drill
    chain-drilled)
  2 x 5.5 through                                           Drill
  2 x M5 countersunk (90 deg, 10.4)                         Countersink
  2 x M5 counterbored (10 x 5.5)                            Counterbore
  2 x M6x1 threaded (PartDesign Hole, Threaded)             Tap
  2 x 6.0 through (dowel / pivot, to ream)                  Ream
  10 flat-bottomed, 5 deep                                  Mill (bushing)
  2 x 4.0 blind from the front edge, drill point            Punch template (centre-punch, drill freehand)
  the bar is longer than the part                           Cut to length
  (Blank template: only marks the blank on bar stock - added to have all 16, Jig Maker says so: JM-W325)
"""
import FreeCAD as App  # first: importing FreeCAD from a script wipes modules imported before it (math, re...)
import Part
import math

V = App.Vector
L, W, T = 200.0, 60.0, 12.0


def _sketch(body, name, z=None, plane=3):
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport = (body.Origin.OriginFeatures[plane], [""])
    sk.MapMode = "FlatFace"
    if z is not None:
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
    return sk


def _arc(c, r, a0, a1):
    return Part.ArcOfCircle(Part.Circle(V(c[0], c[1], 0), V(0, 0, 1), r), math.radians(a0), math.radians(a1))


def _line(a, b):
    return Part.LineSegment(V(a[0], a[1], 0), V(b[0], b[1], 0))


def _slot(sk, x0, x1, y0, y1):
    r = (y1 - y0) / 2.0
    yc = (y0 + y1) / 2.0
    sk.addGeometry(_line((x0 + r, y0), (x1 - r, y0)))
    sk.addGeometry(_arc((x1 - r, yc), r, -90, 90))
    sk.addGeometry(_line((x1 - r, y1), (x0 + r, y1)))
    sk.addGeometry(_arc((x0 + r, yc), r, 90, 270))


def _rounded_rect(sk, x0, x1, y0, y1, r):
    sk.addGeometry(_line((x0 + r, y0), (x1 - r, y0)))
    sk.addGeometry(_arc((x1 - r, y0 + r), r, -90, 0))
    sk.addGeometry(_line((x1, y0 + r), (x1, y1 - r)))
    sk.addGeometry(_arc((x1 - r, y1 - r), r, 0, 90))
    sk.addGeometry(_line((x1 - r, y1), (x0 + r, y1)))
    sk.addGeometry(_arc((x0 + r, y1 - r), r, 90, 180))
    sk.addGeometry(_line((x0, y1 - r), (x0, y0 + r)))
    sk.addGeometry(_arc((x0 + r, y0 + r), r, 180, 270))


def _hole(body, doc, name, pts, plane=3, z=T, **props):
    sk = _sketch(body, name + "Sketch", z=z if plane == 3 else None, plane=plane)
    for x, y in pts:
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 1.0))
    h = body.newObject("PartDesign::Hole", name)
    h.Profile = sk
    for k, v in props.items():
        setattr(h, k, v)
    doc.recompute()
    return h


def build(doc):
    body = doc.addObject("PartDesign::Body", "Bracket")
    # ---- outline: square left end with an angled front corner, round right end, scallop in the back edge
    sk = _sketch(body, "Outline")
    cx, r_end = L - W / 2.0, W / 2.0                   # round end: centre (170, 30), R30
    sc, sr = (77.0, 70.0), 15.0                        # scallop: centre (77, 70), R15 -> dips to y = 55
    half = math.sqrt(sr ** 2 - (sc[1] - W) ** 2)
    a_r = math.degrees(math.atan2(W - sc[1], half))
    sk.addGeometry(_line((10, 0), (cx, 0)))
    sk.addGeometry(_arc((cx, W / 2.0), r_end, -90, 90))
    sk.addGeometry(_line((cx, W), (sc[0] + half, W)))
    sk.addGeometry(_arc(sc, sr, -180 - a_r, a_r))          # dips into the part through (77, 55)
    sk.addGeometry(_line((sc[0] - half, W), (0, W)))
    sk.addGeometry(_line((0, W), (0, 10)))
    sk.addGeometry(_line((0, 10), (10, 0)))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = sk, T
    doc.recompute()
    # ---- tenon: the left 20 mm down to 6 thick
    s = _sketch(body, "TenonSketch", z=T)
    for a, b in (((-1, -1), (20, -1)), ((20, -1), (20, W + 1)), ((20, W + 1), (-1, W + 1)), ((-1, W + 1), (-1, -1))):
        s.addGeometry(_line(a, b))
    p = body.newObject("PartDesign::Pocket", "Tenon")
    p.Profile, p.Length = s, 6.0
    doc.recompute()
    # ---- blind pocket and the through slot
    s = _sketch(body, "PocketSketch", z=T)
    _rounded_rect(s, 62, 92, 18, 42, 3)
    p = body.newObject("PartDesign::Pocket", "Pocket")
    p.Profile, p.Length = s, 4.0
    doc.recompute()
    s = _sketch(body, "SlotSketch", z=T)
    _slot(s, 116, 150, 22, 38)
    p = body.newObject("PartDesign::Pocket", "Slot")
    p.Profile, p.Type = s, 1                           # through all
    doc.recompute()
    # ---- holes, all PartDesign Hole features
    thru = dict(DepthType="ThroughAll")
    _hole(body, doc, "Clearance", [(30, 12), (30, 48)], Diameter=5.5, **thru)
    _hole(body, doc, "Countersunk", [(48, 12), (48, 48)], Diameter=5.5, HoleCutType="Countersink",
          HoleCutCustomValues=True, HoleCutDiameter=10.4, HoleCutCountersinkAngle=90.0, **thru)
    _hole(body, doc, "Counterbored", [(106, 12), (106, 48)], Diameter=5.5, HoleCutType="Counterbore",
          HoleCutCustomValues=True, HoleCutDiameter=10.0, HoleCutDepth=5.5, **thru)
    _hole(body, doc, "Threaded", [(160, 10), (160, 50)], Threaded=True, ThreadType="ISOMetricProfile",
          ThreadSize="M6x1.0", ModelThread=False, **thru)
    _hole(body, doc, "Dowel", [(cx, W / 2.0), (92, 52)], Diameter=6.0, **thru)
    _hole(body, doc, "FlatBottom", [(34, 30)], Diameter=10.0, DepthType="Dimension", Depth=5.0, DrillPoint="Flat")
    # the edge holes: sketched on XZ (normal -Y), so the hole goes in +Y from the front face; z = mid-thickness
    _hole(body, doc, "EdgeHoles", [(77, T / 2.0), (131, T / 2.0)], plane=4, z=None, Diameter=4.0,
          DepthType="Dimension", Depth=12.0, DrillPoint="Angled")
    doc.recompute()
    return body


if __name__ == "__main__":
    d = App.newDocument("Bracket")
    b = build(d)
    s = b.Shape
    print("valid", s.isValid(), "solids", len(s.Solids), "volume %.1f" % s.Volume, "bbox", s.BoundBox)
    for o in b.Group:
        if o.TypeId.startswith("PartDesign::") and o.TypeId != "PartDesign::Body":
            st = [x for x in o.State if x != "Touched"]
            print("  %-14s %s %s" % (o.Name, o.TypeId.split("::")[1], st or "ok"))
