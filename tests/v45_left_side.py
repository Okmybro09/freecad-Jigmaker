"""Velocity V45-150 LEFT SIDE, 12GA CRS, modelled from the drawing (inches -> mm).
Origin: left edge, bottom of the two tabs (the drawing's datum line)."""
import math
import FreeCAD as App, Part
IN = 25.4
T = 0.1046            # 12 ga steel
V = lambda x, y, z=0.0: App.Vector(x * IN, y * IN, z * IN)

YB = 0.102            # main bottom edge (the two tabs hang .102 below it)
x_slope_top = 8.625 - 1.105
run = (2.490 - 1.065) / math.tan(math.radians(180 - 134.4))
x_slope_bot = x_slope_top - run

OUTLINE = [(0, YB), (1.255, YB), (1.255, 0), (1.625, 0), (1.625, YB),
           (8.625 - 1.360 - 0.370, YB), (8.625 - 1.360 - 0.370, 0), (8.625 - 1.360, 0), (8.625 - 1.360, YB),
           (8.625, YB), (8.625, 1.250), (8.625 - 0.105, 1.250), (8.625 - 0.105, 1.500), (8.625, 1.500),
           (8.625, 2.490), (x_slope_top, 2.490), (x_slope_bot, 1.065)] + \
    [(3.795 + 0.060 - 0.060 * math.sin(math.radians(a)), 1.125 - 0.060 * math.cos(math.radians(a)))
     for a in range(0, 91, 15)] + [(0, 1.125)]   # the .060 step is the R.060 arc
HOLES = [(0.356, 0.500, 0.378), (2.732, 0.369, 0.312), (3.585, 0.618, 0.251), (6.115, 0.609, 0.160)]
FILLETS = [((0, 1.125), 0.125), ((8.625, 2.490), 0.343), ((8.625, YB), 0.343)]


def build():
    w = Part.makePolygon([V(x, y) for x, y in OUTLINE] + [V(*OUTLINE[0])])
    s = Part.Face(w).extrude(V(0, 0, T))
    for (x, y), r in FILLETS:
        es = [e for e in s.Edges if len(e.Vertexes) == 2 and
              all(abs(v.Point.x - x * IN) < 1e-6 and abs(v.Point.y - y * IN) < 1e-6 for v in e.Vertexes)]
        s = s.makeFillet(r * IN, es)
    for x, y, d in HOLES:
        s = s.cut(Part.makeCylinder(d * IN / 2, 3 * T * IN, V(x, y, -T)))
    return s.removeSplitter()


if __name__ == "__main__":
    s = build()
    bb = s.BoundBox
    print("valid", s.isValid(), "faces", len(s.Faces), "size in: %.3f x %.3f x %.4f" % (bb.XLength / IN, bb.YLength / IN, bb.ZLength / IN))
    print("slope from x=%.3f to %.3f (angle %.1f)" % (x_slope_bot, x_slope_top, 180 - math.degrees(math.atan2(2.490 - 1.065, run))))
    s.exportStep("/home/claude/v45/V45-150_LEFT_SIDE.step")
