"""Real helical threads for the tests (built with OCC, like a STEP's modelled thread): a 60-degree V groove swept
round a helix, cut into a block after its tap-drill-size bore."""
import math

import FreeCAD as App
import Part
try:                    # the test kernel (OCP); inside FreeCAD (Run workflow tests) FreeCAD's own Part does it
    from OCP.gp import gp_Pnt2d, gp_Dir2d, gp_Ax3, gp_Pnt, gp_Dir
    from OCP.Geom import Geom_CylindricalSurface
    from OCP.Geom2d import Geom2d_Line
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakePolygon
    from OCP.BRepLib import BRepLib
    from OCP.GeomAbs import GeomAbs_Shape
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    HAVE_OCP = True
except ImportError:
    HAVE_OCP = False


def _xdir(d):
    x = App.Vector(1, 0, 0) if abs(d.x) < 0.9 else App.Vector(0, 1, 0)
    x = x - d * x.dot(d)
    x.normalize()
    return x


def _groove_freecad(origin, d, x, length, r_sp, poly_pts, pitch):
    """The same sweep with FreeCAD's own Part (no OCP): a helix along +Z, the profile at its start, Frenet, then
    placed on the axis."""
    helix = Part.makeHelix(pitch, length, r_sp)
    prof = Part.makePolygon([App.Vector(*p) for p in poly_pts] + [App.Vector(*poly_pts[0])])
    solid = helix.makePipeShell([prof], True, True)          # makeHelix gives a Wire
    z = App.Vector(0, 0, 1)
    rot = App.Rotation(z, d) if abs(d.dot(z)) < 0.999999 else (App.Rotation() if d.z > 0 else
                                                               App.Rotation(App.Vector(1, 0, 0), 180))
    xr = rot.multVec(App.Vector(1, 0, 0))
    spin = App.Rotation(d, math.degrees(math.atan2(xr.cross(x).dot(d), xr.dot(x))))
    solid.Placement = App.Placement(origin, spin.multiply(rot))
    return solid


def groove(origin, axis, length, d_minor, d_major, pitch, external=False, phase=0.0):
    """The helical V ridge a tap (or die) cuts, `length` long from `origin` along `axis`."""
    d = App.Vector(axis.x, axis.y, axis.z)
    d.normalize()
    x = _xdir(d)
    y = d.cross(x)
    x = x * math.cos(0.65 + phase) + y * math.sin(0.65 + phase)     # start off the bore's seam: OCC's booleans trip on it
    r_in = d_minor / 2.0 - (0.0 if external else 0.3)
    r_out = d_major / 2.0 + (0.05 if external else 0.0)
    r_sp = r_out if external else r_in
    o = App.Vector(origin.x, origin.y, origin.z)
    if not HAVE_OCP:
        w_ = 0.86 * pitch
        fl_ = 0.06 * pitch
        if external:
            pts = [(r_out, 0, -w_ / 2), (d_minor / 2.0, 0, -fl_), (d_minor / 2.0, 0, fl_), (r_out, 0, w_ / 2)]
        else:
            pts = [(r_in, 0, -w_ / 2), (r_out, 0, -fl_), (r_out, 0, fl_), (r_in, 0, w_ / 2)]
        return _groove_freecad(o, d, x, length, r_sp, pts, pitch)
    ax3 = gp_Ax3(gp_Pnt(o.x, o.y, o.z), gp_Dir(d.x, d.y, d.z), gp_Dir(x.x, x.y, x.z))
    surf = Geom_CylindricalSurface(ax3, r_sp)
    turns = length / pitch
    l2d = Geom2d_Line(gp_Pnt2d(0, 0), gp_Dir2d(2 * math.pi, pitch))
    e = BRepBuilderAPI_MakeEdge(l2d, surf, 0.0, turns * math.hypot(2 * math.pi, pitch)).Edge()
    BRepLib.BuildCurves3d_s(e, 1e-6, GeomAbs_Shape.GeomAbs_C2, 14, 400)   # an accurate 3D helix
    spine = BRepBuilderAPI_MakeWire(e).Wire()
    w = 0.86 * pitch                         # 60-degree flanks over the depth, a small flat at the root
    flat = 0.06 * pitch

    def P(r, t):
        q = o + x * r + d * t
        return gp_Pnt(q.x, q.y, q.z)
    if external:      # groove from outside in: wide at the outside, the root at the minor diameter
        poly = [P(r_out, -w / 2), P(d_minor / 2.0, -flat), P(d_minor / 2.0, flat), P(r_out, w / 2)]
    else:
        poly = [P(r_in, -w / 2), P(r_out, -flat), P(r_out, flat), P(r_in, w / 2)]
    pw = BRepBuilderAPI_MakePolygon(poly[0], poly[1], poly[2], poly[3], True).Wire()
    ps = BRepOffsetAPI_MakePipeShell(spine)
    ps.SetMode(True)                         # Frenet: a helix keeps its frame (the binormal mode trips on fine pitches)
    ps.Add(pw)
    ps.Build()
    ps.MakeSolid()
    return Part.Shape(ps.Shape())


def threaded_hole(shape, top, axis, length, d_major, pitch, bore=None, through_len=None):
    """Cut a modelled internal thread into `shape`: the bore (minor diameter unless given) `through_len` deep from
    `top` going down `axis` (into the metal), the thread `length` of it."""
    d = App.Vector(axis.x, axis.y, axis.z)
    d.normalize()
    h = 0.5413 * pitch                       # ISO: major - minor = 2 x 5/8 H
    d_minor = d_major - 2 * h if bore is None else bore
    L = through_len if through_len is not None else length
    top = App.Vector(top.x, top.y, top.z)
    cyl = Part.makeCylinder(d_minor / 2.0, L + 1.0, top - d * 1.0, d)
    out = shape.cut(cyl)
    # the thread runs from just above the top surface down `length` - cut two turns at a time: OCC's booleans
    # trip on a long helical sweep
    return cut_helix(out, top, d, -0.5 * pitch, length + (pitch if length >= L else 0.0), d_minor, d_major, pitch)


def cut_helix(shape, origin, d, z0, z1, d_minor, d_major, pitch, external=False):
    z = z0
    while z < z1 - 1e-9:
        seg = min(2.0 * pitch, z1 - z)
        shape = shape.cut(groove(origin + d * z, d, seg, d_minor, d_major, pitch, external=external,
                                 phase=2 * math.pi * z / pitch))
        z += seg
    return shape


def threaded_stud(r_body, length, d_major, pitch, base=None):
    """An external thread on a round stud standing on +Z: a die's job, which Jig Maker leaves alone."""
    base = base or App.Vector(0, 0, 0)
    h = 0.5413 * pitch
    stud = Part.makeCylinder(d_major / 2.0, length, base)
    return cut_helix(stud, base, App.Vector(0, 0, 1), 1.0, length - 1.0, d_major - 2 * h, d_major, pitch, external=True)
