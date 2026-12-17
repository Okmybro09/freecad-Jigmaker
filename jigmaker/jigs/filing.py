"""Filing a flat / floor to a line: a cradle with two hardened pins at the floor's height."""
import FreeCAD as App
import Part

from ..geom import base as G
from .pocket import pocket_regions
from ..shop.units import frac_in


PIN_LENGTHS = [25.4, 31.75, 38.1, 50.8, 63.5, 76.2]   # 1", 1-1/4", 1-1/2", 2", 2-1/2", 3" dowel pins


def floor_file_guide(stock_shape, model, direction, p, faces, units="mm"):
    """A cradle for the bar with two hardened pins whose tops are exactly at the floor of the flat /
    step / keyway: file across the pins until the file rides on both - the floor is done.
    The flat must be open at both ends of the file's stroke. Returns (shape, warnings, notes)."""
    warnings, notes = [], []
    reg = pocket_regions(stock_shape, model, direction, faces)
    warnings += reg["warnings"]
    rem = reg["removal"]
    if rem is None or rem.isNull():
        return Part.Shape(), warnings + ["Nothing to file above that face."], notes
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    R_ = G.xform(rem, frame)
    sb, rb = S.BoundBox, R_.BoundBox
    zf = rb.ZMin
    open_y = rb.YMin <= sb.YMin + 0.05 and rb.YMax >= sb.YMax - 0.05
    open_x = rb.XMin <= sb.XMin + 0.05 and rb.XMax >= sb.XMax - 0.05
    turn = None
    if not open_y and open_x:
        # stroke along X instead: turn the frame a quarter round so the stroke is along Y
        turn = App.Placement(App.Vector(), App.Rotation(App.Vector(0, 0, 1), 90))
        frame = turn.multiply(frame)
        S = G.xform(stock_shape, frame)
        R_ = G.xform(rem, frame)
        sb, rb = S.BoundBox, R_.BoundBox
    elif not open_y:
        return Part.Shape(), warnings + ["That floor is closed in on every side, so a file can't sweep across it - "
                                         "use a Dremel pocket for it (or Chain drill, then file)."], notes
    rr = 0.5 * p.get("RailDiameter", 6.35)
    comp = p.get("HoleCompensation", 0.1)
    clr, wall = 0.25, 6.0
    # the end of the bar nearest the flat is the end stop
    near_lo = (rb.XMin - sb.XMin) <= (sb.XMax - rb.XMax)
    span = (rb.XMax - sb.XMin) if near_lo else (sb.XMax - rb.XMin)
    need = span + 12.0 + wall
    L = next((l_ for l_ in PIN_LENGTHS if l_ >= need), need)
    x0 = sb.XMin - clr - wall if near_lo else sb.XMax + clr + wall - L
    x1 = x0 + L
    yr = sb.YMax + 2.0 + rr                          # pin centres, either side of the bar
    y0, y1 = sb.YMin - 2.0 - 2 * rr - wall, sb.YMax + 2.0 + 2 * rr + wall
    zb = sb.ZMin - wall
    zt = zf - 1.0                                    # nothing of the cradle comes up into the file's path
    V = App.Vector
    body = Part.makeBox(x1 - x0, y1 - y0, zt - zb, V(x0, y0, zb))
    cav, _ = G.grow(S, clr)
    yc = 0.5 * (sb.YMin + sb.YMax)
    cuts = [cav]
    for sy in (-1, 1):
        cuts.append(Part.makeCylinder(rr + comp, L + 2, V(x0 - 1, yc + sy * (yr - yc), zf - rr), V(1, 0, 0)))
    body = body.cut(cuts)
    sols = [x for x in body.Solids if x.Volume > 1.0]
    body = max(sols, key=lambda x: x.Volume) if sols else body
    back = frame.inverse()
    sh = G.xform(body, back)
    notes.append("Hardware: two %s hardened dowel pins - push them through the cradle; their tops are the "
                 "flat's height." % ('%s" x %s"' % (frac_in(2 * rr), frac_in(L)) if abs(2 * rr - 6.35) < 0.01
                                     else "%.1f x %.0f mm" % (2 * rr, L)))
    width = rb.XLength
    if rb.XMin > sb.XMin + 0.05 or rb.XMax < sb.XMax - 0.05:
        notes.append("Then square the end wall(s) of the flat to the line with the file's toothed edge, safe edge "
                     "down on the floor (saw cuts stop a little short of the line on purpose).")
    notes.append("File: one narrower than the flat is long (%s) - a 1/4\" safe-edge pillar or needle file. Keep "
                 "it flat across both pins; stop when it skids on them." %
                 (('%.3f"' % (width / 25.4)) if units == "inch" else "%.1f mm" % width))
    if width < 6.0:
        warnings.append("The flat is only %.1f mm long - you need a very narrow file (a needle file)." % width)
    return sh, warnings, notes
