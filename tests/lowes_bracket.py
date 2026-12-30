"""A first bench test you can buy at Lowe's: a 4" mounting strap from 1" x 1/8" aluminium flat bar (Hillman
Steelworks, 3 ft), drilled with a 29-piece fractional drill set (1/16"-1/2" by 64ths) and tapped #6-32 (the tap
and die set's 6-32, drilled 7/64" from the set). Modelled the way a user would in PartDesign (real FreeCAD):
a sketch, a Pad, PartDesign Hole features.

    build(doc) -> the Body          (4" x 1" x 1/8")

  the bar is longer than the part                          Cut to length (length block)
  2 x 13/64" through, 1/2" and 1-1/2" from the square end  Drill (for #10 screws)
  1 x 1/4" through, 2-1/2" from the square end             Drill (for a 1/4" bolt)
  1 x #6-32 threaded on the round end's centre             Tap (drilled 7/64" first)
  full round end, R 1/2"                                   Filing guide (or Sander radius)
"""
import FreeCAD as App  # first: importing FreeCAD from a script wipes modules imported before it (math, re...)
import Part
import math

V = App.Vector
IN = 25.4
L, W, T = 4.0 * IN, 1.0 * IN, 0.125 * IN


def _sketch(body, name, z=None):
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.AttachmentSupport = (body.Origin.OriginFeatures[3], [""])
    sk.MapMode = "FlatFace"
    if z is not None:
        sk.AttachmentOffset = App.Placement(V(0, 0, z), App.Rotation())
    return sk


def _hole(body, doc, name, pts, **props):
    sk = _sketch(body, name + "Sketch", z=T)
    for x, y in pts:
        sk.addGeometry(Part.Circle(V(x, y, 0), V(0, 0, 1), 1.0))
    h = body.newObject("PartDesign::Hole", name)
    h.Profile = sk
    for k, v in props.items():
        setattr(h, k, v)
    doc.recompute()
    return h


def build(doc):
    body = doc.addObject("PartDesign::Body", "Strap")
    sk = _sketch(body, "Outline")
    cx = L - W / 2.0                                   # round end: centre 3-1/2" from the square end, R 1/2"
    sk.addGeometry(Part.LineSegment(V(0, 0, 0), V(cx, 0, 0)))
    sk.addGeometry(Part.ArcOfCircle(Part.Circle(V(cx, W / 2.0, 0), V(0, 0, 1), W / 2.0),
                                    math.radians(-90), math.radians(90)))
    sk.addGeometry(Part.LineSegment(V(cx, W, 0), V(0, W, 0)))
    sk.addGeometry(Part.LineSegment(V(0, W, 0), V(0, 0, 0)))
    pad = body.newObject("PartDesign::Pad", "Pad")
    pad.Profile, pad.Length = sk, T
    doc.recompute()
    thru = dict(DepthType="ThroughAll")
    _hole(body, doc, "ScrewHoles", [(0.5 * IN, W / 2.0), (1.5 * IN, W / 2.0)], Diameter=13.0 / 64 * IN, **thru)
    _hole(body, doc, "BoltHole", [(2.5 * IN, W / 2.0)], Diameter=0.25 * IN, **thru)
    _hole(body, doc, "Tapped", [(cx, W / 2.0)], Threaded=True, ThreadType="UNC", ThreadSize="#6",
          ModelThread=False, **thru)
    doc.recompute()
    return body


if __name__ == "__main__":
    d = App.newDocument("Strap")
    b = build(d)
    s = b.Shape
    print("valid", s.isValid(), "solids", len(s.Solids), "volume %.1f" % s.Volume, "bbox", s.BoundBox)
    for o in b.Group:
        if o.TypeId.startswith("PartDesign::") and o.TypeId != "PartDesign::Body":
            st = [x for x in o.State if x != "Touched"]
            print("  %-14s %s %s %s" % (o.Name, o.TypeId.split("::")[1], st or "ok",
                                         getattr(o, "ThreadSize", "") if o.TypeId == "PartDesign::Hole" else ""))
