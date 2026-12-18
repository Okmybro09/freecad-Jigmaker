# -*- coding: utf-8 -*-
# Sample parts for trying the workbench.

import FreeCAD as App
import Part

V = App.Vector


def _feature(doc, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape.removeSplitter()
    return o


def plate(doc=None):
    """100 x 100 x 6 plate: 4 corner holes, centre hole, 2 blind tapping holes."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeBox(100, 100, 6)
    cut = []
    for x, y in ((10, 10), (90, 10), (10, 90), (90, 90)):
        cut.append(Part.makeCylinder(3.25, 10, V(x, y, -2)))
    cut.append(Part.makeCylinder(5.0, 10, V(50, 50, -2)))
    for x in (30, 70):
        cut.append(Part.makeCylinder(2.1, 4.0, V(x, 75, 2.0)))   # blind 4 deep from top
    return _feature(doc, "SamplePlate", s.cut(cut))


def bracket(doc=None):
    """L bracket: holes in the base (vertical) and in the upright (horizontal)."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    base = Part.makeBox(80, 60, 6)
    up = Part.makeBox(80, 6, 50)
    s = base.fuse(up)
    cut = [Part.makeCylinder(3.25, 10, V(x, 38, -2)) for x in (15, 65)]
    cut += [Part.makeCylinder(2.75, 10, V(x, -2, 35), V(0, 1, 0)) for x in (20, 40, 60)]
    return _feature(doc, "SampleBracket", s.cut(cut))


def tube(doc=None):
    """Ø40 x 3 wall tube: radial holes on top + one cross-drilled hole."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeCylinder(20, 120, V(0, 0, 0), V(1, 0, 0)).cut(
        Part.makeCylinder(17, 124, V(-2, 0, 0), V(1, 0, 0)))
    cut = [Part.makeCylinder(2.5, 30, V(x, 0, 0), V(0, 0, 1)) for x in (20, 60, 100)]
    cut.append(Part.makeCylinder(3.0, 50, V(40, -25, 0), V(0, 1, 0)))
    return _feature(doc, "SampleTube", s.cut(cut))


def milled_plate(doc=None):
    """80 x 60 x 8 plate with R10 corners, a through window, a 3 mm deep pocket and
    4 holes - the kind of part you'd normally mill. Use an oversize Bounding-box
    stock and turn on ChainDrill."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeBox(80, 60, 8)
    s = s.makeFillet(10, [e for e in s.Edges
                          if abs(e.BoundBox.ZLength - 8) < 1e-6])   # vertical corner edges
    wbox = Part.makeBox(30, 14, 12, V(25, 8, -2))
    window = wbox.makeFillet(3, [e for e in wbox.Edges if abs(e.BoundBox.ZLength - 12) < 1e-6])
    pocket = Part.makeBox(26, 18, 4, V(27, 32, 5))
    cut = [window, pocket]
    cut += [Part.makeCylinder(2.75, 12, V(x, y, -2)) for x, y in ((10, 10), (70, 10), (10, 50), (70, 50))]
    return _feature(doc, "SampleMilledPlate", s.cut(cut))


def bar_part(doc=None):
    """Made from 1/4" x 1" flat bar: 4" long, three holes through the face and a
    tapping hole in one end - the classic sleeve-jig part."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    IN = 25.4
    s = Part.makeBox(4 * IN, 1 * IN, 0.25 * IN)
    cut = [Part.makeCylinder(0.1285 * IN / 2, IN, V(x * IN, 0.5 * IN, -0.2 * IN)) for x in (0.5, 2.0, 3.5)]
    # #43 tap drill for a 4-40 screw, 0.4" deep into the end
    cut.append(Part.makeCylinder(0.089 * IN / 2, 0.5 * IN, V(-0.1 * IN, 0.5 * IN, 0.125 * IN), V(1, 0, 0)))
    return _feature(doc, "SampleBarPart", s.cut(cut))


def plate_rework(doc=None):
    """An already-made plate (4 corner holes) and the new version with two extra holes:
    returns (existing part, new design)."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    old = Part.makeBox(100, 100, 6).cut([Part.makeCylinder(3.25, 10, V(x, y, -2))
                                         for x, y in ((10, 10), (90, 10), (10, 90), (90, 90))])
    new = old.cut([Part.makeCylinder(2.5, 10, V(x, 50, -2)) for x in (35, 65)])
    return _feature(doc, "ExistingPlate", old), _feature(doc, "ReworkedPlate", new)


def link_arm(doc=None):
    """80 mm link with R10 round ends and a 6 mm hole at each end - sander radius example."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    body = Part.makeBox(60, 20, 6, V(10, 0, 0))
    body = body.fuse([Part.makeCylinder(10, 6, V(x, 10, 0)) for x in (10, 70)])
    body = body.cut([Part.makeCylinder(3.0, 10, V(x, 10, -2)) for x in (10, 70)])
    return _feature(doc, "SampleLinkArm", body)


def big_plate(doc=None):
    """300 x 160 x 6 mm plate - bigger than most printer beds, with two crowded holes:
    makes a jig SET (tiles that peg together, and jigs A + B)."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeBox(300, 160, 6)
    cut = [Part.makeCylinder(3.25, 10, V(x, y, -2)) for x in (15, 105, 195, 285) for y in (15, 145)]
    cut += [Part.makeCylinder(3.0, 10, V(150 + dx, 80, -2)) for dx in (-3.6, 3.6)]   # 7.2 mm apart
    return _feature(doc, "SampleBigPlate", s.cut(cut))


def stepped_block(doc=None):
    """80 x 60 x 30 block with a 15 mm step (rebate) on one side and two holes on the step -
    make it from a rectangular block: saw fences (top + side) or a Dremel pocket, then drill."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeBox(80, 60, 30).cut(Part.makeBox(41, 62, 20, V(40, -1, 15)))
    s = s.cut([Part.makeCylinder(3.25, 20, V(60, 45, 5)), Part.makeCylinder(5.0, 20, V(60, 18, 5))])
    return _feature(doc, "SampleSteppedBlock", s)


def motor_mount(doc=None):
    """110 x 40 x 10 motor mount plate, made from 10 x 40 mm flat bar - the whole workflow in one part:
    cut to length (length jig), 4 counterbored M5 clearance holes, 2 tapped M6 holes (drilled and tapped in one
    setup), and an 8 mm flat-bottom locating hole 6 deep (end mill in a steel bushing)."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    s = Part.makeBox(110, 40, 10)
    cut = []
    for x in (12, 98):
        for y in (9, 31):
            cut.append(Part.makeCylinder(2.75, 14, V(x, y, -2)))               # M5 clearance
            cut.append(Part.makeCylinder(5.0, 6, V(x, y, 4.5)))                # Ø10 x 5.5 counterbore
    for x in (38, 72):
        cut.append(Part.makeCylinder(2.5, 14, V(x, 20, -2)))                   # M6 tap drill, through
    cut.append(Part.makeCylinder(4.0, 7, V(55, 20, 4)))                        # Ø8 flat bottom, 6 deep
    return _feature(doc, "MotorMount", s.cut(cut))
