# A small stand-in for FreeCAD's App module (vectors, placements, documents with
# FeaturePython objects and recompute) so Jig Maker can run end-to-end on the OCC kernel.
import math
import os
import tempfile

GuiUp = False
ActiveDocument = None
_docs = {}
_params = {}


# ------------------------------------------------------------------ math

class Vector(object):
    __slots__ = ("x", "y", "z")

    def __init__(self, x=0.0, y=0.0, z=0.0):
        if isinstance(x, Vector):
            x, y, z = x.x, x.y, x.z
        elif isinstance(x, (tuple, list)):
            x, y, z = x
        self.x, self.y, self.z = float(x), float(y), float(z)

    def __add__(self, o):
        return Vector(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o):
        return Vector(self.x - o.x, self.y - o.y, self.z - o.z)

    def __mul__(self, k):
        if isinstance(k, Vector):
            return self.dot(k)
        return Vector(self.x * k, self.y * k, self.z * k)

    __rmul__ = __mul__

    def __neg__(self):
        return Vector(-self.x, -self.y, -self.z)

    def __getitem__(self, i):
        return (self.x, self.y, self.z)[i]

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __len__(self):
        return 3

    def __eq__(self, o):
        return isinstance(o, Vector) and (self - o).Length < 1e-7

    def __hash__(self):
        return hash((round(self.x, 6), round(self.y, 6), round(self.z, 6)))

    def __repr__(self):
        return "Vector (%g, %g, %g)" % (self.x, self.y, self.z)

    def dot(self, o):
        return self.x * o.x + self.y * o.y + self.z * o.z

    def cross(self, o):
        return Vector(self.y * o.z - self.z * o.y, self.z * o.x - self.x * o.z, self.x * o.y - self.y * o.x)

    @property
    def Length(self):
        return math.sqrt(self.dot(self))

    def normalize(self):
        L = self.Length
        if L < 1e-15:
            raise ValueError("cannot normalize null vector")
        self.x, self.y, self.z = self.x / L, self.y / L, self.z / L
        return self


def _mm(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _mv(m, v):
    return Vector(m[0][0] * v.x + m[0][1] * v.y + m[0][2] * v.z,
                  m[1][0] * v.x + m[1][1] * v.y + m[1][2] * v.z,
                  m[2][0] * v.x + m[2][1] * v.y + m[2][2] * v.z)


def _axis_angle(a, ang):
    a = Vector(a)
    a.normalize()
    c, s, t = math.cos(ang), math.sin(ang), 1 - math.cos(ang)
    x, y, z = a.x, a.y, a.z
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y],
            [t * x * y + s * z, t * y * y + c, t * y * z - s * x],
            [t * x * z - s * y, t * y * z + s * x, t * z * z + c]]


class Rotation(object):
    """Rotation(), Rotation(axis, angle_deg), Rotation(from_vec, to_vec), Rotation(q0, q1, q2, q3) (x, y, z, w)."""

    def __init__(self, a=None, b=None, *rest):
        self.m = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        if a is None:
            return
        if len(rest) == 2 and not isinstance(a, Vector):
            x, y, z, w = float(a), float(b), float(rest[0]), float(rest[1])
            n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
            x, y, z, w = x / n, y / n, z / n, w / n
            self.m = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                      [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                      [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
            return
        if isinstance(a, Vector) and isinstance(b, Vector):
            f, t = Vector(a), Vector(b)
            f.normalize()
            t.normalize()
            c = f.cross(t)
            d = max(-1.0, min(1.0, f.dot(t)))
            if c.Length < 1e-12:
                if d > 0:
                    return
                # opposite: half turn about any perpendicular axis (FreeCAD does the same kind of thing)
                p = Vector(1, 0, 0) if abs(f.x) < 0.9 else Vector(0, 1, 0)
                ax = f.cross(p)
                self.m = _axis_angle(ax, math.pi)
                return
            self.m = _axis_angle(c, math.atan2(c.Length, d))
        elif isinstance(a, Vector):
            self.m = _axis_angle(a, math.radians(float(b)))

    def multVec(self, v):
        return _mv(self.m, v)

    def multiply(self, o):
        r = Rotation()
        r.m = _mm(self.m, o.m)
        return r

    def inverted(self):
        r = Rotation()
        r.m = [[self.m[j][i] for j in range(3)] for i in range(3)]
        return r

    @property
    def Q(self):
        """(x, y, z, w), like FreeCAD."""
        m = self.m
        tr = m[0][0] + m[1][1] + m[2][2]
        if tr > 0:
            s_ = math.sqrt(tr + 1.0) * 2
            w, x, y, z = 0.25 * s_, (m[2][1] - m[1][2]) / s_, (m[0][2] - m[2][0]) / s_, (m[1][0] - m[0][1]) / s_
        elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
            s_ = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
            w, x, y, z = (m[2][1] - m[1][2]) / s_, 0.25 * s_, (m[0][1] + m[1][0]) / s_, (m[0][2] + m[2][0]) / s_
        elif m[1][1] > m[2][2]:
            s_ = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
            w, x, y, z = (m[0][2] - m[2][0]) / s_, (m[0][1] + m[1][0]) / s_, 0.25 * s_, (m[1][2] + m[2][1]) / s_
        else:
            s_ = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
            w, x, y, z = (m[1][0] - m[0][1]) / s_, (m[0][2] + m[2][0]) / s_, (m[1][2] + m[2][1]) / s_, 0.25 * s_
        return (x, y, z, w)

    @property
    def Angle(self):
        tr = self.m[0][0] + self.m[1][1] + self.m[2][2]
        return math.acos(max(-1.0, min(1.0, (tr - 1) / 2)))


class Placement(object):
    def __init__(self, base=None, rot=None):
        self.Base = Vector(base) if base is not None else Vector()
        self.Rotation = rot if rot is not None else Rotation()

    def multVec(self, v):
        return self.Rotation.multVec(v) + self.Base

    def multiply(self, o):
        return Placement(self.Rotation.multVec(o.Base) + self.Base, self.Rotation.multiply(o.Rotation))

    def inverse(self):
        ri = self.Rotation.inverted()
        return Placement(-ri.multVec(self.Base), ri)

    def toTrsf(self):
        from OCP.gp import gp_Trsf
        t = gp_Trsf()
        m = self.Rotation.m
        b = self.Base
        t.SetValues(m[0][0], m[0][1], m[0][2], b.x, m[1][0], m[1][1], m[1][2], b.y, m[2][0], m[2][1], m[2][2], b.z)
        return t

    @staticmethod
    def fromTrsf(t):
        r = Rotation()
        r.m = [[t.Value(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)]
        return Placement(Vector(t.Value(1, 4), t.Value(2, 4), t.Value(3, 4)), r)


class _Console(object):
    def PrintMessage(self, m):
        pass

    def PrintWarning(self, m):
        pass

    def PrintError(self, m):
        print("ERROR " + str(m).strip())

    PrintLog = PrintMessage


Console = _Console()


class _Param(object):
    def __init__(self, path):
        self.d = _params.setdefault(path, {})

    def GetString(self, k, d=""):
        return self.d.get(k, d)

    def SetString(self, k, v):
        self.d[k] = v

    def RemString(self, k):
        self.d.pop(k, None)

    def GetBool(self, k, d=False):
        return self.d.get(k, d)

    def SetBool(self, k, v):
        self.d[k] = v

    def GetFloat(self, k, d=0.0):
        return self.d.get(k, d)

    def SetFloat(self, k, v):
        self.d[k] = v


def ParamGet(path):
    return _Param(path)


_appdata = tempfile.mkdtemp(prefix="jm_appdata_")


def getUserAppDataDir():
    return _appdata + os.sep


def getResourceDir():
    return "/nonexistent/"


def Version():
    return ["1", "0", "0", "occ-shim"]


# ------------------------------------------------------------------ documents

class Quantity(float):
    """Length / Angle property value: a float that also has .Value (like FreeCAD's Quantity)."""
    @property
    def Value(self):
        return float(self)


_QTY = ("App::PropertyLength", "App::PropertyDistance", "App::PropertyAngle")
_LISTS = ("App::PropertyStringList", "App::PropertyLinkList")


class DocumentObject(object):
    def __init__(self, doc, typ, name):
        d = self.__dict__
        d["Document"], d["TypeId"], d["Name"] = doc, typ, name
        d["_types"], d["_docs"], d["_enums"] = {}, {}, {}
        d["Label"] = name
        d["Proxy"] = None
        d["ViewObject"] = None
        d["_touched"] = True
        d["_recomputing"] = False
        if typ.startswith("Part::"):
            import Part
            d["Shape"] = Part.Shape()
            d["Placement"] = Placement()
        if "Group" in typ:
            d["Group"] = []

    def addProperty(self, typ, name, group="", doc="", *a):
        if name in self._types:
            raise NameError("property %s exists" % name)
        self._types[name], self._docs[name] = typ, doc
        default = {"App::PropertyBool": False, "App::PropertyString": "", "App::PropertyFile": "",
                   "App::PropertyFloat": 0.0, "App::PropertyInteger": 0}.get(typ)
        if typ in _QTY:
            default = Quantity(0.0)
        if typ in _LISTS:
            default = []
        if typ == "App::PropertyVector":
            default = Vector()
        self.__dict__[name] = default
        return self

    def __setattr__(self, k, v):
        t = self._types.get(k)
        if t == "App::PropertyEnumeration":
            if isinstance(v, (list, tuple)):
                self._enums[k] = list(v)
                v = self._enums[k][0] if v else None
            elif v not in self._enums.get(k, []):
                raise ValueError("'%s' is not part of the enumeration in %s" % (v, k))
        elif t in _QTY:
            v = Quantity(float(getattr(v, "Value", v)))
        elif t == "App::PropertyFloat":
            v = float(v)
        elif t == "App::PropertyInteger":
            v = int(v)
        elif t == "App::PropertyVector":
            v = Vector(v)
        elif t in _LISTS:
            v = list(v)
        if k == "Shape" and self.TypeId.startswith("Part::") and v is not None and not v.isNull():
            # like FreeCAD's Part::Feature: a shape set during a recompute takes the OBJECT's placement (its
            # own is thrown away); set from outside, the object takes the shape's placement
            if self.__dict__.get("_recomputing"):
                v = v.copy()
                v.Placement = self.__dict__["Placement"]
            else:
                self.__dict__["Placement"] = v.Placement
        self.__dict__[k] = v
        if k not in ("Label", "Proxy", "ViewObject") and not (k == "Shape" and self.__dict__.get("_recomputing")):
            self.__dict__["_touched"] = True        # like FreeCAD: a new Shape set from outside touches the object
        if self.Proxy is not None and hasattr(self.Proxy, "onChanged") and k in self._types:
            self.Proxy.onChanged(self, k)

    def getTypeIdOfProperty(self, k):
        return self._types[k]

    def getParentGeoFeatureGroup(self):
        for o in self.Document.Objects:
            if o.TypeId in ("PartDesign::Body", "App::Part") and self in (o.__dict__.get("Group") or []):
                return o
        return None

    def removeProperty(self, k):
        self._types.pop(k, None)
        self._docs.pop(k, None)
        self._enums.pop(k, None)
        self.__dict__.pop(k, None)
        return True

    def getDocumentationOfProperty(self, k):
        return self._docs[k]

    def getEnumerationsOfProperty(self, k):
        return list(self._enums.get(k, []))

    def setEditorMode(self, k, m):
        pass

    @property
    def PropertiesList(self):
        return list(self._types)

    def touch(self):
        self.__dict__["_touched"] = True

    @property
    def State(self):
        """Like FreeCAD: ['Touched'] for an object waiting to recompute."""
        return ["Touched"] if self.__dict__.get("_touched") else []

    def recompute(self):
        if self.Proxy is not None and hasattr(self.Proxy, "execute"):
            self.__dict__["_recomputing"] = True
            try:
                self.Proxy.execute(self)
            finally:
                self.__dict__["_recomputing"] = False
        self.__dict__["_touched"] = False
        return True

    def _links(self):
        out = []
        for k, t in self._types.items():
            v = self.__dict__.get(k)
            if t in ("App::PropertyLink", "App::PropertyLinkGlobal") and v is not None:
                out.append(v)
            elif t == "App::PropertyLinkList":
                out.extend(x for x in v if x is not None)
        if "Group" in self.TypeId or self.TypeId in ("PartDesign::Body", "App::Part"):
            out.extend(self.__dict__.get("Group", []) or [])
        return out

    @property
    def OutList(self):
        return self._links()

    @property
    def InList(self):
        return [o for o in self.Document.Objects if self in o._links()]

    def addObject(self, o):
        self.Group = list(self.Group) + [o]

    def __repr__(self):
        return "<%s %s>" % (self.TypeId, self.Name)


class Document(object):
    def __init__(self, name):
        self.Name = name
        self.Objects = []
        self.FileName = ""

    def addObject(self, typ, name):
        base, n = name, 1
        names = {o.Name for o in self.Objects}
        while name in names:
            n += 1
            name = "%s%03d" % (base, n - 1)
        o = DocumentObject(self, typ, name)
        self.Objects.append(o)
        return o

    def getObject(self, name):
        for o in self.Objects:
            if o.Name == name:
                return o
        return None

    def removeObject(self, name):
        self.Objects = [o for o in self.Objects if o.Name != name]

    def recompute(self):
        """Like real FreeCAD: execute the TOUCHED objects (a property changed, touch() called, just created) and
        everything that links to one executed in this pass - each after the objects it links to. An object
        nothing changed under keeps its old result (so code that forgets to touch() is caught here too)."""
        done, order = set(), []

        def visit(o, stack):
            if id(o) in done or id(o) in stack:
                return
            stack.add(id(o))
            for d in o._links():
                if d in self.Objects:
                    visit(d, stack)
            stack.discard(id(o))
            done.add(id(o))
            order.append(o)
        for o in list(self.Objects):
            visit(o, set())
        ran = set()
        for o in order:
            if not (o.__dict__.get("_touched") or any(id(d) in ran for d in o._links())):
                continue
            ran.add(id(o))
            if o.Proxy is not None and hasattr(o.Proxy, "execute"):
                o.__dict__["_recomputing"] = True
                try:
                    o.Proxy.execute(o)
                finally:
                    o.__dict__["_recomputing"] = False
            o.__dict__["_touched"] = False
        return len(ran)

    def openTransaction(self, *a):
        pass

    def commitTransaction(self):
        pass

    def abortTransaction(self):
        pass

    def saveAs(self, path):
        self.FileName = path


def newDocument(name="Unnamed"):
    global ActiveDocument
    n, base = name, name
    i = 1
    while n in _docs:
        n = "%s%d" % (base, i)
        i += 1
    d = Document(n)
    _docs[n] = d
    ActiveDocument = d
    return d


def getDocument(name):
    return _docs[name]


def listDocuments():
    return dict(_docs)


def closeDocument(name):
    global ActiveDocument
    d = _docs.pop(name, None)
    if ActiveDocument is d:
        ActiveDocument = None
