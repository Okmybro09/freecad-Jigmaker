# -*- coding: utf-8 -*-
# Sample parts for trying the workbench.

import FreeCAD as App
import Part
from ..geom.bbox import tight as _tbb  # noqa: E402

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
                          if abs(_tbb(e).ZLength - 8) < 1e-6])   # vertical corner edges
    wbox = Part.makeBox(30, 14, 12, V(25, 8, -2))
    window = wbox.makeFillet(3, [e for e in wbox.Edges if abs(_tbb(e).ZLength - 12) < 1e-6])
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


def every_operation(doc=None):
    """200 x 60 x 12 mm arm from 12 x 60 mm flat bar that needs every kind of operation: a round end (Dremel
    profile, then the disc sander on a reamed pivot hole), chamfered corners (grinder on a straightedge, then a
    filing guide), a step (saw), a through window (chain drill, filed), a shallow pocket (Dremel), plain,
    tapped, reamed, countersunk, counterbored and flat-bottom holes, and two holes in the edge marked with a
    centre-punch template."""
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSample")
    L, W, T = 200.0, 60.0, 12.0
    s = Part.makeBox(L - 30, W, T, V(30, 0, 0)).fuse(Part.makeCylinder(30, T, V(30, 30, 0)))    # R30 round end
    for y0, sg in ((0.0, 1), (W, -1)):                                                         # 45 deg x 12 chamfers
        prism = Part.makePolygon([V(L - 13, y0 - sg, -1), V(L + 1, y0 - sg, -1), V(L + 1, y0 + sg * 13, -1),
                                  V(L - 13, y0 - sg, -1)])
        s = s.cut(Part.Face(prism).extrude(V(0, 0, T + 2)))
    s = s.cut(Part.makeBox(41, W + 2, 5, V(L - 40, -1, T - 4)))                    # step: 4 deep, 40 long
    win = Part.makeBox(18, 12, T + 2, V(116, 24, -1)).fuse(
        [Part.makeCylinder(6, T + 2, V(116, 30, -1)), Part.makeCylinder(6, T + 2, V(134, 30, -1))])
    s = s.cut(win)                                                                 # 30 x 12 window
    pk = Part.makeBox(24, 14, 4, V(58, 23, T - 3))
    pk = pk.makeFillet(3, [e for e in pk.Edges if abs(_tbb(e).ZLength - 4) < 1e-6])
    s = s.cut(pk)                                                                  # 3 mm deep pocket
    cut = [Part.makeCylinder(3.0, T + 2, V(30, 30, -1)),                           # Ø6 H7 pivot (ream)
           Part.makeCylinder(3.0, T + 2, V(178, 30, -1))]                          # Ø6 H7 dowel in the step
    for y in (12, 48):
        cut.append(Part.makeCylinder(3.3, T + 2, V(48, y, -1)))                    # Ø6.6 clearance (drill)
        cut.append(Part.makeCylinder(2.75, T + 2, V(70, y - 2 if y < 30 else y + 2, -1)))   # M5 countersunk
        cut.append(Part.makeCone(0, 5.5, 5.5, V(70, y - 2 if y < 30 else y + 2, T - 5.5)))      # Ø11 x 90 deg
        cut.append(Part.makeCylinder(2.75, T + 2, V(96, y - 2 if y < 30 else y + 2, -1)))   # M5 counterbored
        cut.append(Part.makeCylinder(5.0, 6, V(96, y - 2 if y < 30 else y + 2, T - 5.5)))
        cut.append(Part.makeCylinder(2.5, T + 2, V(150, y - 2 if y < 30 else y + 2, -1)))  # M6 tap drill
    cut.append(Part.makeCylinder(5.0, 6, V(96, 30, T - 5)))                         # Ø10 x 5 flat bottom (mill)
    for x in (60, 140):                                                            # Ø4 x 9 in the edge (punch)
        cut.append(Part.makeCylinder(2.0, 10, V(x, -1, 6), V(0, 1, 0)))
        cut.append(Part.makeCone(2.0, 0.0, 2.0 / 1.664, V(x, 9, 6), V(0, 1, 0)))     # drill point
    return _feature(doc, "EveryOperation", s.cut(cut))
