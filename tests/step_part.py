"""A clamp block as another CAD program (SolidWorks, Fusion, Onshape) would hand it over in a STEP file - built
here, written to STEP, read back. What makes it unlike a part modelled in FreeCAD:

- **Y-up and away from the origin:** its top faces +Y and it sits at (250, -80, 40), baked into the geometry
  (the object's Placement stays at zero), like a part exported from an assembly.
- **Split faces:** every face crossing the middle plane through the hole axes comes in two halves (SolidWorks splits
  its cylinders in two; a part sliced for a drawing view does the same).
- **Threads, modelled:** a through M8x1.25 and a blind M6x1 (12 deep in a 16 deep tap-drill hole with a 118 degree
  drill point and a 90 degree entry chamfer) - helical swept faces, no "threaded hole" feature.
- **Threads, not modelled:** two M5 holes drawn at the 4.2 tap drill, and one drawn at the full 6.0 (other CAD
  programs often draw a tapped hole at its nominal size).
- Counterbores for M5 cap screws, a 90 degree countersink, R4 corners, 0.5 mm chamfers round the top and bottom.

The block is 100 x 40 x 20 (aluminium) in its own frame, top up; `build()` gives that and `as_step()` the exported
version. tests/data/step_clamp.step is the file (written by `python3 tests/step_part.py <path>`)."""
import math
import os
import sys

import FreeCAD as App  # noqa: F401 - FreeCAD before Part (Part first segfaults in FreeCAD)
import Part

V = App.Vector
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

L, W, T = 100.0, 40.0, 20.0
PLACE = V(250, -80, 40)
STEP = os.path.join(HERE, "data", "step_clamp.step")


def _cyl(x, y, r, z0=-1.0, h=None):
    return Part.makeCylinder(r, (T + 2.0) if h is None else h, V(x, y, z0))


def _point(x, y, r, z_bottom):
    """A 118 degree drill point under a hole of radius r ending at z_bottom (the cone's tip lower)."""
    h = r / math.tan(math.radians(59))
    return Part.makeCone(0.0, r, h, V(x, y, z_bottom - h))


def build():
    import threadmodel as TM
    s = Part.makeBox(L, W, T)
    # R4 corners (vertical edges), then 0.5 chamfers round the top and bottom outlines
    s = s.makeFillet(4.0, [e for e in s.Edges if abs(e.BoundBox.ZLength - T) < 1e-6])
    flat = [e for e in s.Edges if e.BoundBox.ZLength < 1e-6 and (abs(e.BoundBox.ZMin) < 1e-6 or
                                                                abs(e.BoundBox.ZMin - T) < 1e-6)]
    s = s.makeChamfer(0.5, flat)
    # counterbores (M5 cap screws) and the countersink
    for y in (9.0, 31.0):
        s = s.cut(_cyl(62, y, 2.75)).cut(Part.makeCylinder(4.75, 6.5, V(62, y, T - 5.5)))
    s = s.cut(_cyl(88, 20, 2.75)).cut(Part.makeCone(0.0, 5.2, 5.2, V(88, 20, T - 5.2)))
    # plain holes standing for tapped ones: M5 at the tap drill, one at the full 6.0
    for y in (9.0, 31.0):
        s = s.cut(_cyl(44, y, 2.1))
    s = s.cut(_cyl(30, 9, 3.0))
    # blind M6x1: tap drill 16 deep with its point, a 90 degree chamfer to 7.0, the thread 12 deep
    s = s.cut(Part.makeCylinder(2.5, 17.0, V(72, 20, T - 16.0))).cut(_point(72, 20, 2.5, T - 16.0))
    s = s.cut(Part.makeCone(0.0, 3.5 + 0.5, 4.0, V(72, 20, T - 4.0 + 0.5)))
    s = TM.threaded_hole(s, V(72, 20, T), V(0, 0, -1), 12.0, 6.0, 1.0, through_len=16.0)
    # through M8x1.25
    s = TM.threaded_hole(s, V(16, 20, T), V(0, 0, -1), T, 8.0, 1.25)
    return s


def split_faces(s, y=20.0):
    """Faces crossing the plane y=20 come in two halves (cut the solid there, glue it back without merging)."""
    big = Part.makeBox(L + 20, W, T + 20, V(-10, y, -10))
    a, b = s.cut(big), s.common(big)
    return a.fuse(b)


def y_up(s):
    """Top to +Y, then out to PLACE - baked into the shape, as a STEP from an assembly would be."""
    s = s.copy()
    s.rotate(V(0, 0, 0), V(1, 0, 0), -90)
    s.translate(PLACE)
    return s


def as_step(path=STEP):
    s = y_up(split_faces(build()))
    s.exportStep(path)
    return path


def read(path=STEP):
    """The solid as FreeCAD reads the STEP file (one solid)."""
    sh = Part.read(path)
    sols = sh.Solids
    return sols[0] if len(sols) == 1 else sh


if __name__ == "__main__":
    p = as_step(sys.argv[1] if len(sys.argv) > 1 else STEP)
    r = read(p)
    from collections import Counter
    print(p, "volume %.1f" % r.Volume, "faces", len(r.Faces), Counter(type(f.Surface).__name__ for f in r.Faces))
    print("box", r.BoundBox)
