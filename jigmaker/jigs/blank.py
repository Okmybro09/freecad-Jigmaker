"""Blank template: hooks over a square factory corner of a sheet and sets the two cuts for the blank."""
import FreeCAD as App
import Part

from ..geom import base as G
from . import guide as GD
from ..geom.bbox import tight as _tbb  # noqa: E402


def blank_template(stock_shape, direction, p, offset, rim=22.0, units="mm"):
    """Template for cutting the blank (the job's stock) out of a bigger sheet or plate.
    Two lips hook over a straight factory corner of the sheet (the datum corner); the two far edges
    of the template sit `offset` inside the blank's far edges, so a straightedge pushed against them
    puts the blade (riding on its shoe / guard) on the cut line - or, with offset 0, they are the
    lines to scribe. The middle is left open to save plastic. Returns (shape, warnings, notes)."""
    frame = G.setup_frame(direction, stock_shape)
    S = G.xform(stock_shape, frame)
    bb = _tbb(S)
    T = p.get("TemplateThickness", 5.0)
    q = dict(p, GuideStyle="Bosses", MinStickout=0.0, TopThickness=T, CoverDepth=bb.ZLength,
             JigStyle="Cap", Pegs=[], TrimToHoles=False, ClampTabs=False)
    shape, pieces, warnings = GD.build_one(stock_shape, [], direction, q)
    warnings = [w for w in warnings if not w.startswith("INFO: ")]
    notes = []
    loc = G.xform(shape, frame)
    big = 4 * (bb.DiagonalLength + 100)
    dhx, dhy = GD.datum_high(p, frame, bb)         # the lips go on the job's datum corner
    lo_x, hi_x = (bb.XMin + offset, bb.XMax) if dhx else (bb.XMin, bb.XMax - offset)
    lo_y, hi_y = (bb.YMin + offset, bb.YMax) if dhy else (bb.YMin, bb.YMax - offset)
    cuts = [Part.makeBox(big, big, big, App.Vector(lo_x - big, -big / 2, -big / 2)) if dhx else
            Part.makeBox(big, big, big, App.Vector(hi_x, -big / 2, -big / 2)),          # far end: open
            Part.makeBox(big, big, big, App.Vector(-big / 2, lo_y - big, -big / 2)) if dhy else
            Part.makeBox(big, big, big, App.Vector(-big / 2, hi_y, -big / 2))]          # far side: open
    if hi_x - lo_x > 2 * rim + 10 and hi_y - lo_y > 2 * rim + 10:
        cuts.append(Part.makeBox(hi_x - lo_x - 2 * rim, hi_y - lo_y - 2 * rim, big,
                                 App.Vector(lo_x + rim, lo_y + rim, -big / 2)))  # window: less plastic
    try:
        loc = loc.cut(cuts)
    except Exception as ex:
        warnings.append("Could not open the template: %s" % ex)
    keep = [x for x in loc.Solids if x.Volume > 50.0]
    if not keep:
        return Part.Shape(), warnings + ["The blank is too small for a template - just measure and scribe it."], notes
    loc = keep[0] if len(keep) == 1 else Part.makeCompound(keep)
    shape = G.xform(loc, frame.inverse())
    how = ("push a straightedge against each far edge, clamp it, lift the template off and cut with the shoe / "
           "guard running on the straightedge" if offset > 0 else
           "scribe along each far edge, lift the template off, and cut just outside the scribed line")
    notes.append("hook the two lips over a straight, square factory corner of the sheet (check it with a square "
                 "first), clamp the template down, then %s" % how)
    size = ('%.3f" x %.3f"' % (bb.XLength / 25.4, bb.YLength / 25.4)) if units == "inch" else \
        ("%.1f x %.1f mm" % (bb.XLength, bb.YLength))
    notes.append("the blank is %s - the same corner becomes the datum corner for every other jig" % size)
    return shape, warnings, notes
