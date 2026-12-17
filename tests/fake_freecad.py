"""Minimal FreeCAD / Part stand-ins so the pure-Python parts of Jig Maker
(drill library, speeds, setup planner, setup sheet) can be tested without FreeCAD.
Geometry that needs OpenCASCADE is tested by run_in_freecad.py instead."""
import math
import sys
import types


class Vector(object):
    def __init__(self, x=0.0, y=0.0, z=0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __add__(self, o):
        return Vector(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o):
        return Vector(self.x - o.x, self.y - o.y, self.z - o.z)

    def __mul__(self, k):
        return Vector(self.x * k, self.y * k, self.z * k)

    __rmul__ = __mul__

    def __neg__(self):
        return Vector(-self.x, -self.y, -self.z)

    def dot(self, o):
        return self.x * o.x + self.y * o.y + self.z * o.z

    @property
    def Length(self):
        return math.sqrt(self.dot(self))

    def normalize(self):
        L = self.Length
        self.x, self.y, self.z = self.x / L, self.y / L, self.z / L
        return self

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __repr__(self):
        return "Vector(%g, %g, %g)" % (self.x, self.y, self.z)


class _Param(object):
    store = {}

    def GetString(self, k, d=""):
        return self.store.get(k, d)

    def SetString(self, k, v):
        self.store[k] = v

    def GetBool(self, k, d=False):
        return self.store.get(k, d)

    def SetBool(self, k, v):
        self.store[k] = v


def install():
    fc = types.ModuleType("FreeCAD")
    fc.Vector = Vector
    fc.GuiUp = False
    fc.ActiveDocument = None
    fc.Console = types.SimpleNamespace(PrintMessage=print, PrintWarning=print, PrintError=print)
    fc.ParamGet = lambda path: _Param()
    sys.modules["FreeCAD"] = fc
    part = types.ModuleType("Part")
    part.Cylinder = type("Cylinder", (), {})
    part.Plane = type("Plane", (), {})
    part.Shape = object
    sys.modules["Part"] = part
    return fc


install()


class FakeObj(object):
    """Enough of a FeaturePython for proxies (properties, enums, metadata)."""

    def __init__(self):
        object.__setattr__(self, "_types", {})
        object.__setattr__(self, "_docs", {})
        object.__setattr__(self, "_enums", {})
        object.__setattr__(self, "InList", [])
        object.__setattr__(self, "Label", "Obj")

    def addProperty(self, typ, name, group, doc):
        self._types[name], self._docs[name] = typ, doc
        object.__setattr__(self, name, [] if "List" in typ else None)

    def __setattr__(self, k, v):
        if self._types.get(k) == "App::PropertyEnumeration":
            if isinstance(v, list):
                self._enums[k] = v
                v = v[0]
            assert v in self._enums[k], (k, v)
        object.__setattr__(self, k, v)

    def getTypeIdOfProperty(self, k):
        return self._types[k]

    def removeProperty(self, k):
        self._types.pop(k, None)
        self.__dict__.pop(k, None)
        return True

    def getDocumentationOfProperty(self, k):
        return self._docs[k]

    def getEnumerationsOfProperty(self, k):
        return self._enums[k]

    def setEditorMode(self, k, m):
        pass

    def touch(self):
        pass
