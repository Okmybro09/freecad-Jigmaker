"""Filing a flat / floor to a line: a printed cradle whose two side rails stop exactly at the floor's height - file
across the rails until the file rides on both. All plastic: nothing to buy."""
import FreeCAD as App
import Part

from ..geom import base as G
from .pocket import pocket_regions
from ..shop.units import frac_in
from ..geom.bbox import tight as _tbb  # noqa: E402


RAIL = 6.0      # width of each plastic rail the file rides on


def floor_file_guide(stock_shape, model, direction, p, faces, units="mm"):
    """A printed cradle for the bar with two side rails whose tops are exactly at the floor of the flat /
    step / keyway: file across the rails until the file rides on both - the floor is done.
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
    sb, rb = _tbb(S), _tbb(R_)
    zf = rb.ZMin

    def _open(S, rb):
        # open where the waste reaches the bar's sides at the floor's height (on round bar that's the chord, not
        # the bar's full width: the curve falls away below the flat)
        try:
            cap = S.common(Part.makeBox(_tbb(S).XLength + 2, _tbb(S).YLength + 2,
                                        _tbb(S).ZMax - rb.ZMin + 1,
                                        App.Vector(_tbb(S).XMin - 1, _tbb(S).YMin - 1, rb.ZMin + 0.01)))
            cb = _tbb(cap) if cap.Volume > 1e-6 else _tbb(S)
        except Exception:
            cb = _tbb(S)
        return (rb.YMin <= cb.YMin + 0.05 and rb.YMax >= cb.YMax - 0.05,
                rb.XMin <= cb.XMin + 0.05 and rb.XMax >= cb.XMax - 0.05)
    open_y, open_x = _open(S, rb)
    turn = None
    if not open_y and open_x:
        # stroke along X instead: turn the frame a quarter round so the stroke is along Y
        turn = App.Placement(App.Vector(), App.Rotation(App.Vector(0, 0, 1), 90))
        frame = turn.multiply(frame)
        S = G.xform(stock_shape, frame)
        R_ = G.xform(rem, frame)
        sb, rb = _tbb(S), _tbb(R_)
    elif not open_y:
        return Part.Shape(), warnings + ["That floor is closed in on every side, so a file can't sweep across it - "
                                         "use a Dremel pocket for it (or Chain drill, then file)."], notes
    clr, wall = 0.25, 6.0
    # the end of the bar nearest the flat is the end stop
    near_lo = (rb.XMin - sb.XMin) <= (sb.XMax - rb.XMax)
    span = (rb.XMax - sb.XMin) if near_lo else (sb.XMax - rb.XMin)
    need = span + 12.0 + wall
    L = need
    x0 = sb.XMin - clr - wall if near_lo else sb.XMax + clr + wall - L
    x1 = x0 + L
    y0, y1 = sb.YMin - clr - RAIL, sb.YMax + clr + RAIL     # a rail either side of the bar
    zb = sb.ZMin - wall
    zt = zf                                          # the rails' tops ARE the floor: the file rides on them
    V = App.Vector
    body = Part.makeBox(x1 - x0, y1 - y0, zt - zb, V(x0, y0, zb))
    cav, _ = G.grow(S, clr)
    # down on the floor and against the end stop, where the model has it - a cavity grown evenly let the bar sit
    # a clearance low, and the flat came out that much too deep
    from . import guide as GD
    cav = GD.apply_fill(cav, [(2, -1), (0, -1 if near_lo else 1)], sb, clr)
    body = body.cut([cav])
    sols = [x for x in body.Solids if x.Volume > 1.0]
    body = max(sols, key=lambda x: x.Volume) if sols else body
    back = frame.inverse()
    sh = G.xform(body, back)
    notes.append("All printed - nothing to buy: the cradle's two side rails stop exactly at the flat's height.")
    try:
        rnd = any(isinstance(f.Surface, Part.Cylinder) and f.Surface.Radius >= 0.45 * min(sb.YLength, sb.ZLength)
                  for f in S.Faces)
    except Exception:
        rnd = False
    if rnd:
        notes.append("Round bar can turn in the cradle: before you file, turn it until the saw cut (or the flat "
                     "you've started) is straight up, square to the rails - then hold it down while you file.")
    width = rb.XLength
    if rb.XMin > sb.XMin + 0.05 or rb.XMax < sb.XMax - 0.05:
        notes.append("Then square the end wall(s) of the flat to the line with the file's toothed edge, safe edge "
                     "down on the floor (saw cuts stop a little short of the line on purpose).")
    notes.append("File: one narrower than the flat is long (%s) - a 1/4\" safe-edge pillar or needle file. Keep "
                 "it flat across both rails; stop as soon as it rides on the plastic of both - that's the line "
                 "(go gently at the end: plastic wears)." %
                 (('%.3f"' % (width / 25.4)) if units == "inch" else "%.1f mm" % width))
    if width < 6.0:
        warnings.append("The flat is only %.1f mm long - you need a very narrow file (a needle file)." % width)
    return sh, warnings, notes
