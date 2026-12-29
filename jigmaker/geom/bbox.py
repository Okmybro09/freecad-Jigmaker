"""Bounding boxes that hug the shape.

FreeCAD's Shape.BoundBox is OCC's quick box: exact for flat, cylindrical and conical faces, but it bulges around
spline / helical / swept faces (a modelled M6 thread in a 15 mm block reads -0.93 .. 15.93 tall). The plans size
stock, saw lines and spacers from these boxes, so a bulge turns into a saw cut that isn't there. tight() gives the
exact box whenever the shape has such a face, and the quick one otherwise (fast, and the same numbers as before).

Use it where a box decides a size or a cut (stock, saw lines, spacers, frames) - not in hot loops over faces or as
a coarse filter: checking a shape walks its faces and edges, which is slow on a big chain-drilled shape in real FreeCAD.
"""

_EXACT_SURF = ("Plane", "Cylinder", "Cone")
_EXACT_CURVE = ("Line", "LineSegment", "Circle")


def _kind(geom):
    return type(geom).__name__.lstrip("_")


def _needs_exact(shape):
    """A face or edge the quick box bulges around: spline / swept faces, and the spline edges where two
    cylinders meet (a cross hole in a round bar reads 0.008 mm proud of the bar)."""
    try:
        for f in shape.Faces:
            if _kind(f.Surface) not in _EXACT_SURF:
                return True
        for e in shape.Edges:
            if _kind(e.Curve) not in _EXACT_CURVE:
                return True
    except Exception:
        return True
    return False


def tight(shape):
    """shape.BoundBox, made exact when the shape has faces the quick box bulges around."""
    bb = shape.BoundBox
    if not _needs_exact(shape):
        return bb
    try:
        ob = shape.optimalBoundingBox(False, False)
    except Exception:
        return bb
    if ob is None or ob.XLength < 0 or ob.XLength > bb.XLength + 1e-6:
        return bb
    return ob
