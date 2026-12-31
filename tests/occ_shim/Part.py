# A small stand-in for FreeCAD's Part module, built on OpenCASCADE (OCP) - the same kernel
# FreeCAD wraps - so Jig Maker's geometry can be run and checked without FreeCAD.
# Only what Jig Maker uses is implemented, with FreeCAD's semantics.
import math

from OCP.gp import gp_Pnt, gp_Vec, gp_Dir, gp_Ax2, gp_Trsf, gp_Pln, gp_Quaternion
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound, TopoDS_Shape
from OCP.TopAbs import (TopAbs_SOLID, TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX, TopAbs_WIRE, TopAbs_SHELL,
                        TopAbs_COMPOUND, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED, TopAbs_COMPSOLID)
from OCP.TopExp import TopExp, TopExp_Explorer
try:
    from OCP.TopTools import TopTools_IndexedMapOfShape, TopTools_ListOfShape, TopTools_HSequenceOfShape
except ImportError:          # OCP 8 moved the collections
    from OCP.collections import (IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedMapOfShape,
                                 List_TopoDS_Shape as TopTools_ListOfShape,
                                 HSequence_TopoDS_Shape as TopTools_HSequenceOfShape)
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeCone, BRepPrimAPI_MakePrism
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Common, BRepAlgoAPI_Section
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace,
                                BRepBuilderAPI_Copy, BRepBuilderAPI_MakeWire)
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve, BRepAdaptor_CompCurve
from OCP.GeomAbs import (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Line, GeomAbs_Arc,
                         GeomAbs_Intersection, GeomAbs_Tangent)
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepTools import BRepTools
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape, BRepOffsetAPI_MakeOffset
from OCP.BRepOffset import BRepOffset_Skin
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.GCPnts import GCPnts_UniformAbscissa, GCPnts_AbscissaPoint
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.StlAPI import StlAPI_Writer
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
from OCP.BRepClass import BRepClass_FaceClassifier

import FreeCAD as App

V = App.Vector


def _p(v):
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def _d(v):
    return gp_Dir(float(v[0]), float(v[1]), float(v[2]))


def _v(p):
    return V(p.X(), p.Y(), p.Z())


# ------------------------------------------------------------------ surface / curve stand-ins

class Plane(object):
    def __init__(self, pl=None):
        if pl is not None:
            ax = pl.Axis()
            self.Axis = V(ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
            self.Position = _v(pl.Location())


class Cylinder(object):
    def __init__(self, cy=None):
        if cy is not None:
            ax = cy.Axis()
            self.Axis = V(ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
            self.Center = _v(ax.Location())
            self.Radius = cy.Radius()


class Cone(object):
    def __init__(self, co=None):
        if co is not None:
            ax = co.Axis()
            self.Axis = V(ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z())
            self.Center = _v(ax.Location())
            self.Apex = _v(co.Apex())
            self.SemiAngle = co.SemiAngle()
            self.Radius = co.RefRadius()


class Line(object):
    pass


class Circle(object):
    pass


class _OtherSurface(object):
    pass


class _OtherCurve(object):
    pass


class BSplineCurve(_OtherCurve):
    """Named like FreeCAD's, so code that tells free-form section edges from lines and arcs by class name works."""


class BezierCurve(_OtherCurve):
    pass


class OffsetCurve(_OtherCurve):
    pass


def _named(name):
    """A curve class with FreeCAD's name for it - not a Part.Circle (isinstance checks see what they always did),
    just named so code that sorts section edges by class name works as in FreeCAD."""
    return type(name, (_OtherCurve,), {})


_CURVE_NAMES = {}


# ------------------------------------------------------------------ bound box

class BoundBox(object):
    def __init__(self, shape, optimal=False):
        b = Bnd_Box()
        if not shape.IsNull():
            if optimal:
                BRepBndLib.AddOptimal_s(shape, b, False, False)
            else:
                # like real FreeCAD (TopoShape::getBoundBox): the quick box, loose around curved / helical faces
                BRepBndLib.Add_s(shape, b, True)
                b.SetGap(0.0)
        if b.IsVoid():
            self.XMin = self.YMin = self.ZMin = self.XMax = self.YMax = self.ZMax = 0.0
        else:
            a, c = b.CornerMin(), b.CornerMax()
            self.XMin, self.YMin, self.ZMin, self.XMax, self.YMax, self.ZMax = a.X(), a.Y(), a.Z(), c.X(), c.Y(), c.Z()

    XLength = property(lambda s: s.XMax - s.XMin)
    YLength = property(lambda s: s.YMax - s.YMin)
    ZLength = property(lambda s: s.ZMax - s.ZMin)
    Center = property(lambda s: V((s.XMin + s.XMax) / 2, (s.YMin + s.YMax) / 2, (s.ZMin + s.ZMax) / 2))

    def intersect(self, other):
        """FreeCAD's BoundBox.intersect(other): do the two boxes overlap?"""
        return not (self.XMax < other.XMin or other.XMax < self.XMin or self.YMax < other.YMin or
                    other.YMax < self.YMin or self.ZMax < other.ZMin or other.ZMax < self.ZMin)
    DiagonalLength = property(lambda s: math.sqrt(s.XLength ** 2 + s.YLength ** 2 + s.ZLength ** 2))


# ------------------------------------------------------------------ shapes

def _list(shapes):
    lst = TopTools_ListOfShape()
    for s in shapes:
        lst.Append(s.wrapped if isinstance(s, Shape) else s)
    return lst


def _wrap(ts):
    if ts is None or ts.IsNull():
        return Shape()
    t = ts.ShapeType()
    if t == TopAbs_FACE:
        return Face(ts)
    if t == TopAbs_EDGE:
        return Edge(ts)
    if t == TopAbs_WIRE:
        return Wire(ts)
    if t == TopAbs_VERTEX:
        return Vertex(ts)
    if t == TopAbs_SOLID:
        return Solid(ts)
    if t == TopAbs_COMPOUND:
        return Compound(ts)
    return Shape(ts)


def _sub(ts, kind):
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(ts, kind, m)
    return [_wrap(m.FindKey(i)) for i in range(1, m.Extent() + 1)]


class Shape(object):
    def __init__(self, ts=None):
        self.wrapped = ts if ts is not None else TopoDS_Shape()

    # -- structure
    def isNull(self):
        return self.wrapped.IsNull()

    Faces = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_FACE))
    Edges = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_EDGE))
    Wires = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_WIRE))
    Vertexes = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_VERTEX))
    Solids = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_SOLID))
    Shells = property(lambda s: [] if s.isNull() else _sub(s.wrapped, TopAbs_SHELL))

    @property
    def ShapeType(self):
        return {TopAbs_SOLID: "Solid", TopAbs_FACE: "Face", TopAbs_COMPOUND: "Compound"}.get(
            self.wrapped.ShapeType(), "Shape")

    # -- measures
    @property
    def BoundBox(self):
        return BoundBox(self.wrapped)

    def optimalBoundingBox(self, useTriangulation=True, useShapeTolerance=False):
        return BoundBox(self.wrapped, optimal=True)

    @property
    def Volume(self):
        if self.isNull():
            raise ValueError("null shape")
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(self.wrapped, g)
        return g.Mass()            # signed, like FreeCAD: an inside-out solid has negative volume

    @property
    def Area(self):
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(self.wrapped, g)
        return g.Mass()

    @property
    def CenterOfMass(self):
        g = GProp_GProps()
        if self.wrapped.ShapeType() in (TopAbs_FACE, TopAbs_SHELL):
            BRepGProp.SurfaceProperties_s(self.wrapped, g)
        else:
            BRepGProp.VolumeProperties_s(self.wrapped, g)
        return _v(g.CentreOfMass())

    @property
    def Length(self):
        g = GProp_GProps()
        BRepGProp.LinearProperties_s(self.wrapped, g)
        return g.Mass()

    def isValid(self):
        return (not self.isNull()) and BRepCheck_Analyzer(self.wrapped).IsValid()

    def isSame(self, other):
        return self.wrapped.IsSame(other.wrapped)

    # -- placement
    @property
    def Placement(self):
        return App.Placement.fromTrsf(self.wrapped.Location().Transformation())

    @Placement.setter
    def Placement(self, pl):
        self.wrapped = self.wrapped.Located(TopLoc_Location(pl.toTrsf()))

    def copy(self):
        return _wrap(BRepBuilderAPI_Copy(self.wrapped).Shape())

    def reversed(self):
        return _wrap(self.wrapped.Reversed())

    def translate(self, v):
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(v.x, v.y, v.z))
        self.wrapped = self.wrapped.Moved(TopLoc_Location(t))
        return self

    def scale(self, factor, base=None):
        """FreeCAD's Shape.scale(factor, base): scaled in place about base (the origin by default)."""
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Pnt
        t = gp_Trsf()
        b = base if base is not None else type("P", (), {"x": 0.0, "y": 0.0, "z": 0.0})()
        t.SetScale(gp_Pnt(b.x, b.y, b.z), float(factor))
        self.wrapped = BRepBuilderAPI_Transform(self.wrapped, t, True).Shape()
        return self

    def translated(self, v):
        c = _wrap(self.wrapped)
        return c.translate(v)

    def rotate(self, base, axis, degrees):
        """Like FreeCAD: turn the shape in place about the axis through `base` (as a location)."""
        import math
        from OCP.gp import gp_Ax1, gp_Pnt, gp_Dir
        t = gp_Trsf()
        t.SetRotation(gp_Ax1(gp_Pnt(base.x, base.y, base.z), gp_Dir(axis.x, axis.y, axis.z)), math.radians(degrees))
        self.wrapped = self.wrapped.Moved(TopLoc_Location(t))
        return self

    # -- booleans
    def _bop(self, op, others, tol=None):
        if not isinstance(others, (list, tuple)):
            others = [others]
        others = [o for o in others if not o.isNull()]
        if not others:
            return _wrap(self.wrapped)
        b = op()
        b.SetArguments(_list([self]))
        b.SetTools(_list(others))
        b.SetRunParallel(False)
        if tol:
            b.SetFuzzyValue(tol)
        b.Build()
        if not b.IsDone():
            raise RuntimeError("boolean failed")
        return _wrap(b.Shape())

    def cut(self, others, tol=None):
        return self._bop(BRepAlgoAPI_Cut, others, tol)

    def fuse(self, others, tol=None):
        return self._bop(BRepAlgoAPI_Fuse, others, tol)

    def common(self, others, tol=None):
        return self._bop(BRepAlgoAPI_Common, others, tol)

    def defeaturing(self, faces):
        """Like FreeCAD's TopoShape.defeaturing: the shape with these faces (a hole's, a notch's) removed and the
        gap healed from the faces round them. Raises if OCC can't."""
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
        d = BRepAlgoAPI_Defeaturing()
        d.SetShape(self.wrapped)
        for f in faces:
            d.AddFaceToRemove(f.wrapped)
        d.SetRunParallel(False)
        d.SetToFillHistory(False)
        d.Build()
        if not d.IsDone():
            raise RuntimeError("defeaturing failed")
        return _wrap(d.Shape())

    def removeSplitter(self):
        u = ShapeUpgrade_UnifySameDomain(self.wrapped, True, True, False)
        u.Build()
        return _wrap(u.Shape())

    def distToShape(self, other):
        """Like FreeCAD: (distance, [(p1, p2)], info) - only the distance and point pairs."""
        from OCP.BRepExtrema import BRepExtrema_DistShapeShape
        ex = BRepExtrema_DistShapeShape(self.wrapped, other.wrapped)
        ex.Perform()
        if not ex.IsDone():
            raise RuntimeError("distToShape failed")
        pairs = []
        for i in range(1, ex.NbSolution() + 1):
            a, b = ex.PointOnShape1(i), ex.PointOnShape2(i)
            pairs.append((App.Vector(a.X(), a.Y(), a.Z()), App.Vector(b.X(), b.Y(), b.Z())))
        return ex.Value(), pairs, []

    def tessellate(self, tol):
        """Like FreeCAD: ([Vector], [(i, j, k)]) with outward winding."""
        from OCP.TopAbs import TopAbs_REVERSED
        w = self.wrapped
        BRepMesh_IncrementalMesh(w, tol, False, 0.25, True)
        pts, tris = [], []
        ex = TopExp_Explorer(w, TopAbs_FACE)
        while ex.More():
            f = TopoDS.Face_s(ex.Current()) if hasattr(TopoDS, "Face_s") else TopoDS.Face(ex.Current())
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation_s(f, loc)
            if tri is not None:
                tr = loc.Transformation()
                base = len(pts)
                for i in range(1, tri.NbNodes() + 1):
                    q = tri.Node(i).Transformed(tr)
                    pts.append(App.Vector(q.X(), q.Y(), q.Z()))
                rev = f.Orientation() == TopAbs_REVERSED
                for i in range(1, tri.NbTriangles() + 1):
                    a, b, c = tri.Triangle(i).Get()
                    tris.append((base + a - 1, base + c - 1, base + b - 1) if rev else (base + a - 1, base + b - 1, base + c - 1))
            ex.Next()
        return pts, tris

    # -- queries
    def isInside(self, p, tol, checkFace):
        for so in (self.Solids or [self]):
            c = BRepClass3d_SolidClassifier(so.wrapped, _p(p), tol)
            st = c.State()
            if st == TopAbs_IN or (checkFace and st == TopAbs_ON):
                return True
        return False

    def slice(self, d, dist):
        """Wires where the plane (normal d, at distance dist from the origin) cuts the shape."""
        n = App.Vector(d.x, d.y, d.z)
        n.normalize()
        pln = gp_Pln(_p(n * dist), _d(n))
        sec = BRepAlgoAPI_Section(self.wrapped, pln, False)
        sec.Build()
        edges = TopTools_HSequenceOfShape()
        for e in _sub(sec.Shape(), TopAbs_EDGE):
            edges.Append(e.wrapped)
        if edges.Length() == 0:
            return []
        wires = ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(edges, 1e-6, False)
        return [Wire(wires.Value(i)) for i in range(1, wires.Length() + 1)]

    def makeOffsetShape(self, offset, tol, inter=False, self_inter=False, mode=0, join=0, fill=False):
        mk = BRepOffsetAPI_MakeOffsetShape()
        mk.PerformByJoin(self.wrapped, offset, tol, BRepOffset_Skin, inter, self_inter,
                         GeomAbs_Intersection if join == 2 else GeomAbs_Arc)
        if not mk.IsDone():
            raise RuntimeError("offset failed")
        return _wrap(mk.Shape())

    def extrude(self, v):
        return _wrap(BRepPrimAPI_MakePrism(self.wrapped, gp_Vec(v.x, v.y, v.z)).Shape())

    def exportStl(self, path):
        BRepMesh_IncrementalMesh(self.wrapped, 0.05, False, 0.2, True)
        w = StlAPI_Writer()
        w.Write(self.wrapped, path)

    def exportBrep(self, path):
        from OCP.BRepTools import BRepTools
        BRepTools.Write_s(self.wrapped, str(path))

    def exportStep(self, path):
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
        w = STEPControl_Writer()
        w.Transfer(self.wrapped, STEPControl_AsIs)
        w.Write(path)

    def makeFillet(self, r, edges):
        mk = BRepFilletAPI_MakeFillet(self.wrapped)
        for e in edges:
            mk.Add(r, TopoDS.Edge(e.wrapped))
        return _wrap(mk.Shape())

    def makeChamfer(self, d, edges):
        from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
        mk = BRepFilletAPI_MakeChamfer(self.wrapped)
        for e in edges:
            mk.Add(d, TopoDS.Edge(e.wrapped))
        mk.Build()
        if not mk.IsDone():
            raise RuntimeError("chamfer failed")
        return _wrap(mk.Shape())


class Solid(Shape):
    def __init__(self, arg=None):
        if isinstance(arg, Shape) and arg.wrapped.ShapeType() == TopAbs_SHELL:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
            from OCP.BRepLib import BRepLib
            so = BRepBuilderAPI_MakeSolid(TopoDS.Shell(arg.wrapped)).Solid()
            BRepLib.OrientClosedSolid_s(so)
            Shape.__init__(self, so)
        elif isinstance(arg, Shape):
            Shape.__init__(self, arg.wrapped)
        else:
            Shape.__init__(self, arg)

    def reversed(self):
        return Solid(self.wrapped.Reversed())


class Compound(Shape):
    pass


class Vertex(Shape):
    def __init__(self, arg=None):
        if hasattr(arg, "x") and hasattr(arg, "z") and not hasattr(arg, "wrapped"):     # Part.Vertex(Vector)
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
            from OCP.gp import gp_Pnt
            arg = BRepBuilderAPI_MakeVertex(gp_Pnt(arg.x, arg.y, arg.z)).Vertex()
        Shape.__init__(self, arg)

    @property
    def Point(self):
        return _v(BRep_Tool.Pnt_s(TopoDS.Vertex(self.wrapped)))


class Edge(Shape):
    @property
    def Curve(self):
        t = BRepAdaptor_Curve(TopoDS.Edge(self.wrapped)).GetType()
        from OCP.GeomAbs import (GeomAbs_BSplineCurve, GeomAbs_BezierCurve, GeomAbs_OffsetCurve, GeomAbs_OtherCurve,
                                 GeomAbs_Circle, GeomAbs_Ellipse, GeomAbs_Hyperbola, GeomAbs_Parabola)
        if t == GeomAbs_Line:
            return Line()
        # (circles stay unnamed: the stand-in's quick BoundBox is looser round them than FreeCAD's, and bbox.tight
        # takes the quick box for shapes whose edges are all lines and circles - a straightedge template came out empty)
        for g, nm in ((GeomAbs_Ellipse, "Ellipse"), (GeomAbs_Hyperbola, "Hyperbola"), (GeomAbs_Parabola, "Parabola")):
            if t == g:
                if nm not in _CURVE_NAMES:
                    _CURVE_NAMES[nm] = _named(nm)
                return _CURVE_NAMES[nm]()
        if t == GeomAbs_BSplineCurve:
            return BSplineCurve()
        if t == GeomAbs_BezierCurve:
            return BezierCurve()
        if t in (GeomAbs_OffsetCurve, GeomAbs_OtherCurve):
            return OffsetCurve()
        return _OtherCurve()

    @property
    def Vertexes(self):
        e = TopoDS.Edge(self.wrapped)
        a, b = TopExp.FirstVertex_s(e, True), TopExp.LastVertex_s(e, True)
        return [Vertex(a)] if a.IsSame(b) else [Vertex(a), Vertex(b)]

    def _curve(self):
        return BRepAdaptor_Curve(TopoDS.Edge(self.wrapped))

    @property
    def Degenerated(self):
        from OCP.BRep import BRep_Tool
        return bool(BRep_Tool.Degenerated_s(TopoDS.Edge(self.wrapped)))

    @property
    def FirstParameter(self):
        return self._curve().FirstParameter()

    @property
    def LastParameter(self):
        return self._curve().LastParameter()

    def valueAt(self, t):
        return _v(self._curve().Value(t))

    def tangentAt(self, t):
        from OCP.gp import gp_Pnt, gp_Vec
        p, v = gp_Pnt(), gp_Vec()
        self._curve().D1(t, p, v)
        return App.Vector(v.X(), v.Y(), v.Z())

    def discretize(self, *a, **k):
        if self.Degenerated:                  # like real FreeCAD (OCC): a cone tip / sphere pole can't be sampled
            raise RuntimeError("Discretization of edge failed")
        return _discretize(self._curve(), *a, **k)


class Wire(Shape):
    def makePipeShell(self, profiles, makeSolid=False, isFrenet=False):
        """FreeCAD's Wire.makePipeShell: sweep the profile wires along this wire."""
        from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
        from OCP.TopoDS import TopoDS
        ps = BRepOffsetAPI_MakePipeShell(TopoDS.Wire(self.wrapped))
        ps.SetMode(bool(isFrenet))
        for pr in profiles:
            ps.Add(pr.wrapped)
        ps.Build()
        if makeSolid:
            ps.MakeSolid()
        return Shape(ps.Shape())

    def isClosed(self):
        return BRep_Tool.IsClosed_s(self.wrapped)

    def discretize(self, *a, **k):
        return _discretize(BRepAdaptor_CompCurve(TopoDS.Wire(self.wrapped)), *a, **k)


def _discretize(curve, Number=None, Distance=None, Deflection=None):
    if Deflection is not None:            # FreeCAD's Deflection=: points close enough that no chord strays further
        from OCP.GCPnts import GCPnts_QuasiUniformDeflection
        u = GCPnts_QuasiUniformDeflection(curve, float(Deflection))
        if not u.IsDone():
            return []
        return [_v(u.Value(i)) for i in range(1, u.NbPoints() + 1)]
    if Number is None and Distance is None:
        Number = 100
    # keywords: OCP 8 lists the float (spacing) overload first, so a bare 36 meant "every 36 mm" - a small
    # circle came back as 2 points and round-bar spans read as 0
    if Number is not None:
        try:
            u = GCPnts_UniformAbscissa(curve, theNbPoints=int(Number))
        except TypeError:
            u = GCPnts_UniformAbscissa(curve, int(Number))
    else:
        try:
            u = GCPnts_UniformAbscissa(curve, theAbscissa=float(Distance))
        except TypeError:
            u = GCPnts_UniformAbscissa(curve, float(Distance))
    if not u.IsDone():
        return []
    return [_v(curve.Value(u.Parameter(i))) for i in range(1, u.NbPoints() + 1)]


class Face(Shape):
    def __init__(self, arg=None):
        if isinstance(arg, Wire):
            mk = BRepBuilderAPI_MakeFace(TopoDS.Wire(arg.wrapped), True)
            Shape.__init__(self, mk.Face())
        elif isinstance(arg, Shape):
            Shape.__init__(self, arg.wrapped)
        else:
            Shape.__init__(self, arg)

    def _ad(self):
        return BRepAdaptor_Surface(TopoDS.Face(self.wrapped))

    @property
    def Surface(self):
        a = self._ad()
        t = a.GetType()
        if t == GeomAbs_Plane:
            return Plane(a.Plane())
        if t == GeomAbs_Cylinder:
            return Cylinder(a.Cylinder())
        if t == GeomAbs_Cone:
            return Cone(a.Cone())
        return _OtherSurface()

    @property
    def ParameterRange(self):
        return BRepTools.UVBounds_s(TopoDS.Face(self.wrapped))

    def valueAt(self, u, v):
        return _v(self._ad().Value(u, v))

    def normalAt(self, u, v):
        pr = BRepLProp_SLProps(self._ad(), u, v, 1, 1e-6)
        n = pr.Normal()
        out = V(n.X(), n.Y(), n.Z())
        if self.wrapped.Orientation() == TopAbs_REVERSED:
            out = -out
        return out

    @property
    def OuterWire(self):
        return Wire(BRepTools.OuterWire_s(TopoDS.Face(self.wrapped)))

    def isInside(self, p, tol, checkFace):
        ad = self._ad()
        from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
        surf = BRep_Tool.Surface_s(TopoDS.Face(self.wrapped))
        pr = GeomAPI_ProjectPointOnSurf(_p(p), surf)
        if pr.NbPoints() == 0 or pr.LowerDistance() > max(tol, 1e-6) * 10 + 1e-6:
            return False
        u, v = pr.LowerDistanceParameters()
        from OCP.gp import gp_Pnt2d
        c = BRepClass_FaceClassifier(TopoDS.Face(self.wrapped), gp_Pnt2d(u, v), max(tol, 1e-7))
        st = c.State()
        del ad
        return st == TopAbs_IN or (checkFace and st == TopAbs_ON)

    def makeOffset2D(self, offset, join=0, fill=False, openResult=False, intersection=False):
        # like FreeCAD: offset the face without its placement, then put the placement back
        # (BRepOffsetAPI_MakeOffset drops the location of a moved face)
        from OCP.TopLoc import TopLoc_Location
        loc = self.wrapped.Location()
        bare = self.wrapped.Located(TopLoc_Location())
        mk = BRepOffsetAPI_MakeOffset(TopoDS.Face(bare), GeomAbs_Arc if join == 0 else GeomAbs_Intersection,
                                      openResult)
        mk.Perform(offset)
        if not mk.IsDone():
            raise RuntimeError("2D offset failed")
        wires = _sub(mk.Shape().Moved(loc), TopAbs_WIRE)
        res = makeFace(wires, "Part::FaceMakerBullseye")
        fs = res.Faces
        return fs[0] if len(fs) == 1 else res


# ------------------------------------------------------------------ constructors

def _ax2(pnt, d):
    pnt = pnt if pnt is not None else V(0, 0, 0)
    d = d if d is not None else V(0, 0, 1)
    return gp_Ax2(_p(pnt), _d(d))


def makeBox(l, w, h, pnt=None, d=None):
    pnt = pnt if pnt is not None else V(0, 0, 0)
    return Solid(BRepPrimAPI_MakeBox(_p(pnt), float(l), float(w), float(h)).Shape())


def makeCylinder(r, h, pnt=None, d=None):
    return Solid(BRepPrimAPI_MakeCylinder(_ax2(pnt, d), float(r), float(h)).Shape())


def makeCone(r1, r2, h, pnt=None, d=None):
    if abs(r1 - r2) < 1e-9:
        return makeCylinder(r1, h, pnt, d)
    return Solid(BRepPrimAPI_MakeCone(_ax2(pnt, d), float(r1), float(r2), float(h)).Shape())


def makeHelix(pitch, height, radius, angle=0.0, lefthand=False):
    """FreeCAD's Part.makeHelix: a right-handed helix round +Z from (radius, 0, 0), `height` tall."""
    import math as _m
    from OCP.gp import gp_Pnt2d, gp_Dir2d, gp_Ax3, gp_Pnt, gp_Dir
    from OCP.Geom import Geom_CylindricalSurface
    from OCP.Geom2d import Geom2d_Line
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCP.BRepLib import BRepLib
    from OCP.GeomAbs import GeomAbs_Shape
    surf = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1), gp_Dir(1, 0, 0)), radius)
    l2d = Geom2d_Line(gp_Pnt2d(0, 0), gp_Dir2d(-2 * _m.pi if lefthand else 2 * _m.pi, pitch))
    e = BRepBuilderAPI_MakeEdge(l2d, surf, 0.0, height / pitch * _m.hypot(2 * _m.pi, pitch)).Edge()
    BRepLib.BuildCurves3d_s(e, 1e-6, GeomAbs_Shape.GeomAbs_C2, 14, 400)
    return Wire(BRepBuilderAPI_MakeWire(e).Wire())


def makePolygon(pts):
    mk = BRepBuilderAPI_MakePolygon()
    for q in pts:
        mk.Add(_p(q))
    return Wire(mk.Wire())


def makeLine(a, b):
    return Edge(BRepBuilderAPI_MakeEdge(_p(a), _p(b)).Edge())


def makeCompound(shapes):
    c = TopoDS_Compound()
    bld = BRep_Builder()
    bld.MakeCompound(c)
    for s in shapes:
        if not s.isNull():
            bld.Add(c, s.wrapped)
    return Compound(c)


def makeFace(wires, cls="Part::FaceMakerBullseye"):
    """Planar faces from closed wires, nesting holes and islands like FaceMakerBullseye."""
    wires = [w for w in (wires if isinstance(wires, (list, tuple)) else [wires])]
    faces = []
    for w in wires:
        try:
            f = Face(w)
            if not f.isNull() and f.Area > 1e-12:
                faces.append((w, f))
        except Exception:
            continue
    faces.sort(key=lambda x: -x[1].Area)

    def inside(small, big):
        pts = small[0].discretize(Number=8)
        return all(big[1].isInside(q, 1e-6, False) for q in pts[:3])

    depth = []
    parent = []
    for i, x in enumerate(faces):
        par = None
        for j in range(i - 1, -1, -1):
            if inside(x, faces[j]):
                par = j
                break
        parent.append(par)
        depth.append(0 if par is None else depth[par] + 1)
    out = []
    for i, (w, f) in enumerate(faces):
        if depth[i] % 2:
            continue
        holes = [f2 for j, (w2, f2) in enumerate(faces) if parent[j] == i]
        if holes:
            out.extend(f.cut(holes).Faces)
        else:
            out.append(f)
    if not out:
        raise ValueError("no faces")
    return out[0] if len(out) == 1 else makeCompound(out)


def makeWireString(*a, **k):
    raise RuntimeError("text not available in the test kernel")


def show(*a):
    pass


def read(path):
    """Like FreeCAD's Part.read for STEP / IGES / BREP."""
    import os
    ext = os.path.splitext(path)[1].lower()
    if ext in (".step", ".stp"):
        from OCP.STEPControl import STEPControl_Reader
        r = STEPControl_Reader()
        r.ReadFile(path)
        r.TransferRoots()
        return _wrap(r.OneShape())
    if ext in (".iges", ".igs"):
        from OCP.IGESControl import IGESControl_Reader
        r = IGESControl_Reader()
        r.ReadFile(path)
        r.TransferRoots()
        return _wrap(r.OneShape())
    if ext == ".brep":
        from OCP.BRepTools import BRepTools
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Shape
        s = TopoDS_Shape()
        BRepTools.Read_s(s, path, BRep_Builder())
        return _wrap(s)
    raise IOError("Can't read %s" % path)
