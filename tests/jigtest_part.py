"""The user's jigtest part, rebuilt from the 3MF mesh measurements (same position in space)."""
import FreeCAD as App, Part
V = App.Vector
X0, Y0, Z0, DX, DY, DZ = 4.112, -3.988, 1.524, 35.502, 19.05, 54.61


def make(thread_minor=18.62):
    s = Part.makeBox(DX, DY, DZ, V(X0, Y0, Z0))
    s = s.cut(Part.makeCylinder(thread_minor / 2, DY + 2, V(21.863, Y0 - 1, 30.099), V(0, 1, 0)))
    s = s.cut(Part.makeCylinder(4.7625 / 2, DX + 2, V(X0 - 1, 5.537, 20.574), V(1, 0, 0)))
    s = s.cut(Part.makeCylinder(9.525 / 2, DX + 2, V(X0 - 1, 5.537, 11.049), V(1, 0, 0)))
    return s
