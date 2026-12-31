"""Make the shape zoo (tests/data/zoo/*.brep + zoo.json) - run in the real FreeCAD (it has spheres, lofts, sweeps and
splines; the cloud stand-in doesn't):

    freecad-python tests/zoo_make.py

Every shape is a part someone might bring to a drill press: plain stock, shapes with fillets and chamfers, beams,
tubes, revolved and lofted 'organic' parts, sweeps, freeform blobs, undercuts, parts at odd angles, tiny and large.
zoo.json gives each one a drilled hole: [point, direction, diameter] (a straight hole along direction through point,
cut right through), so the test can make the part as it will be.
"""
import FreeCAD as App  # first  # noqa: F401
import json
import math
import os
import sys

import Part

V = App.Vector
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "zoo")


def rot(sh, axis, deg, centre=V(0, 0, 0)):
    s = sh.copy()
    s.rotate(centre, axis, deg)
    return s


def bsp(points, closed=True):
    c = Part.BSplineCurve()
    c.interpolate(points, PeriodicFlag=closed)
    return c.toShape()


def ring(r1, r2, z, n=24, wob=None, centre=V(0, 0, 0), normal_x=False):
    """A closed spline loop: an ellipse r1 x r2 at height z, optionally wobbled (wob(angle) -> radius factor)."""
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n
        f = wob(a) if wob else 1.0
        x, y = r1 * f * math.cos(a), r2 * f * math.sin(a)
        pts.append(V(z, x, y) + centre if normal_x else V(x, y, z) + centre)
    return Part.Wire(bsp(pts))


def loft(wires, solid=True):
    return Part.makeLoft(wires, solid, False)


def revolve_profile(pts, axis=V(0, 0, 1)):
    """Revolve a closed profile (x, z points in the XZ plane, x >= 0) about Z."""
    w = Part.makePolygon(pts + [pts[0]])
    return Part.Face(w).revolve(V(0, 0, 0), axis, 360)


def revolve_spline(profile, z0, z1):
    """Revolve a spline radius profile r(z) about Z into a solid."""
    pts = [V(profile(z), 0, z) for z in [z0 + (z1 - z0) * i / 20.0 for i in range(21)]]
    c = Part.BSplineCurve()
    c.interpolate(pts)
    e = c.toShape()
    w = Part.Wire([Part.makeLine(V(0, 0, z0), pts[0]), e, Part.makeLine(pts[-1], V(0, 0, z1)),
                   Part.makeLine(V(0, 0, z1), V(0, 0, z0))])
    return Part.Face(w).revolve(V(0, 0, 0), V(0, 0, 1), 360)


def sweep_circle(path_pts, r):
    path = Part.Wire(bsp_open(path_pts))
    t = path.Edges[0].tangentAt(path.Edges[0].FirstParameter)
    prof = Part.Wire(Part.makeCircle(r, path_pts[0], t))
    return path.makePipeShell([prof], True, True)


def bsp_open(pts):
    c = Part.BSplineCurve()
    c.interpolate(pts)
    return c.toShape()


def solid(sh):
    if sh.ShapeType != "Solid":
        sols = sh.Solids
        if len(sols) == 1:
            return sols[0]
        if sh.Shells:
            return Part.Solid(sh.Shells[0])
    return sh


def shapes():
    Z, X, Y = V(0, 0, 1), V(1, 0, 0), V(0, 1, 0)
    S = {}

    def add(name, sh, holes, note):
        S[name] = (solid(sh).removeSplitter() if hasattr(sh, "removeSplitter") else sh, holes, note)

    # ---------------------------------------------------------------- geometric stock
    add("box", Part.makeBox(60, 40, 20), [[[30, 20, 20], [0, 0, -1], 5]], "plain block")
    add("round_bar", Part.makeCylinder(10, 80, V(0, 0, 0), X), [[[40, 0, 10], [0, 0, -1], 5]], "round bar, cross hole")
    t = Part.makeCylinder(12.5, 80, V(0, 0, 0), X).cut(Part.makeCylinder(9.5, 80, V(0, 0, 0), X))
    add("tube", t, [[[40, 0, 12.5], [0, 0, -1], 5]], "round tube, through both walls")
    hx = Part.Face(Part.makePolygon([V(0, 12 * math.cos(math.radians(60 * k + 30)), 12 * math.sin(math.radians(60 * k + 30)))
                                     for k in range(7)])).extrude(V(70, 0, 0))
    add("hex_bar", hx, [[[35, 0, 10.392], [0, 0, -1], 6]], "hex bar, through two flats")
    tri = Part.Face(Part.makePolygon([V(0, -15, 0), V(0, 15, 0), V(0, 0, 26), V(0, -15, 0)])).extrude(V(60, 0, 0))
    add("triangle_bar", tri, [[[30, 0, 0], [0, 0, 1], 4]], "triangular bar, from the flat bottom up")
    add("cone_standing", Part.makeCone(20, 8, 40), [[[0, 0, 40], [0, 0, -1], 5]], "frustum on its base, down the axis")
    add("cone_lying", Part.makeCone(15, 6, 60, V(0, 0, 0), X), [[[30, 0, 10.5], [0, 0, -1], 4]], "frustum on its side")
    add("sphere", Part.makeSphere(20), [[[0, 0, 20], [0, 0, -1], 5]], "ball, through the middle")
    add("ball_off_centre", Part.makeSphere(20), [[[8, 5, 18.0], [0, 0, -1], 4]], "ball, off-centre hole")
    add("torus", Part.makeTorus(25, 8), [[[25, 0, 8], [0, 0, -1], 4]], "ring, through the rim")
    wedge = Part.makeWedge(0, 0, 0, 0, 0, 50, 30, 40, 40, 10)
    add("wedge", wedge, [[[25, 15, 30], [0, 0, -1], 5]], "wedge")
    pyr = Part.makeLoft([Part.makePolygon([V(-25, -25, 0), V(25, -25, 0), V(25, 25, 0), V(-25, 25, 0), V(-25, -25, 0)]),
                         Part.makePolygon([V(-6, -6, 30), V(6, -6, 30), V(6, 6, 30), V(-6, 6, 30), V(-6, -6, 30)])], True)
    add("pyramid", pyr, [[[0, 0, 30], [0, 0, -1], 5]], "truncated pyramid")
    ang = Part.makeBox(80, 30, 4).fuse(Part.makeBox(80, 4, 30))
    add("angle", ang, [[[40, 2, 18], [0, -1, 0], 5]], "angle iron, through the upright leg")
    ch = Part.makeBox(80, 30, 25).cut(Part.makeBox(80, 22, 21, V(0, 4, 4)))
    add("channel", ch, [[[40, 0, 14], [0, 1, 0], 5]], "U-channel, through both walls")
    tee = Part.makeBox(80, 40, 5).fuse(Part.makeBox(80, 5, 35, V(0, 17.5, 5)))
    add("tee", tee, [[[40, 20, 30], [0, -1, 0], 4]], "T-bar, through the stem")
    ib = Part.makeBox(90, 40, 4).fuse([Part.makeBox(90, 40, 4, V(0, 0, 36)), Part.makeBox(90, 5, 32, V(0, 17.5, 4))])
    add("i_beam", ib, [[[45, 10, 40], [0, 0, -1], 5]], "I-beam, through both flanges")
    fb = Part.makeBox(60, 40, 25)
    add("rounded_box", fb.makeFillet(6, fb.Edges), [[[30, 20, 25], [0, 0, -1], 5]], "box, every edge R6")
    cb = Part.makeBox(60, 40, 25)
    add("chamfered_box", cb.makeChamfer(3, cb.Edges), [[[30, 20, 25], [0, 0, -1], 5]], "box, every edge 3 mm chamfer")
    st = Part.makeCylinder(12, 30, V(0, 0, 0), X).fuse([Part.makeCylinder(8, 30, V(30, 0, 0), X),
                                                         Part.makeCylinder(5, 25, V(60, 0, 0), X)])
    add("stepped_shaft", st, [[[45, 0, 8], [0, 0, -1], 3]], "stepped shaft, cross hole in the middle step")
    tb = rot(rot(Part.makeBox(60, 40, 20), X, 20), Y, 15)
    c = V(30, 20, 20)
    c = rot(rot(Part.Vertex(c), X, 20), Y, 15).Point
    add("tilted_box", tb, [[[c.x, c.y, c.z + 10], [0, 0, -1], 5]], "block modelled at 20 x 15 degrees")
    add("tiny", Part.makeBox(6, 4, 3), [[[3, 2, 3], [0, 0, -1], 1]], "6 x 4 x 3 mm, a 1 mm hole")
    add("long_bar", Part.makeBox(200, 25, 12), [[[20, 12.5, 12], [0, 0, -1], 5], [[180, 12.5, 12], [0, 0, -1], 5]],
        "200 mm flat bar, a hole near each end")
    win = Part.makeBox(90, 60, 6).cut(Part.makeBox(40, 25, 6, V(25, 17.5, 0)))
    add("plate_window", win, [[[12, 30, 6], [0, 0, -1], 5]], "plate with a window")
    hg = revolve_profile([V(0, 0, 0), V(14, 0, 0), V(7, 0, 25), V(14, 0, 50), V(0, 0, 50)])
    add("hourglass", rot(hg, Y, 90), [[[25, 0, 7], [0, 0, -1], 3]], "hourglass lying down, at the waist")
    bone = Part.makeSphere(12, V(0, 0, 0)).fuse([Part.makeSphere(12, V(70, 0, 0)), Part.makeCylinder(6, 70, V(0, 0, 0), X)])
    add("dumbbell", bone, [[[35, 0, 6], [0, 0, -1], 3]], "two balls on a rod, through the rod")
    star = Part.Face(Part.makePolygon([V((18 if k % 2 == 0 else 8) * math.cos(math.pi * k / 5),
                                         (18 if k % 2 == 0 else 8) * math.sin(math.pi * k / 5), 0) for k in range(11)]))
    add("star", star.extrude(V(0, 0, 12)), [[[0, 0, 12], [0, 0, -1], 4]], "five-point star plate")

    # ---------------------------------------------------------------- organic
    ell = Part.makeSphere(10)
    m = App.Matrix()
    m.scale(3.0, 1.8, 1.2)
    add("ellipsoid", ell.transformGeometry(m), [[[0, 0, 12], [0, 0, -1], 4]], "ellipsoid 60 x 36 x 24")
    egg = revolve_spline(lambda z: 0.01 + 16 * math.sin(math.pi * z / 44.0) ** 0.8 * (1 - 0.18 * z / 44.0), 0.0, 44.0)
    add("egg", rot(egg, Y, 90), [[[22, 0, 14.5], [0, 0, -1], 4]], "egg lying down")
    vase = revolve_spline(lambda z: 12 + 6 * math.sin(z / 9.0) + 0.1 * z, 0.0, 60.0)
    add("vase", vase, [[[0, 0, 60], [0, 0, -1], 5]], "vase-shaped knob, down the axis")
    knob = revolve_spline(lambda z: 18 - 0.0025 * (z - 5) ** 3 if z > 5 else 18, 0.0, 22.0)
    add("knob", knob, [[[0, 0, 22], [0, 0, -1], 5]], "rounded knob")
    blob = loft([ring(20, 14, 0), ring(26, 18, 10, wob=lambda a: 1 + 0.12 * math.sin(3 * a)),
                 ring(18, 22, 22, wob=lambda a: 1 + 0.1 * math.cos(2 * a)), ring(8, 9, 32)])
    add("blob", blob, [[[0, 0, 32], [0, 0, -1], 4]], "lofted blob")
    grip = loft([ring(11, 11, z, normal_x=True, wob=lambda a: 1.0) for z in (0,)]
                + [ring(r, r * 0.8, z, normal_x=True) for z, r in ((15, 13), (30, 11), (45, 13.5), (60, 11.5),
                                                                     (75, 13), (95, 10))])
    add("grip", grip, [[[47.5, 0, 9.0], [0, 0, -1], 4]], "handle grip with finger bumps")
    bent = sweep_circle([V(0, 0, 0), V(25, 0, 6), V(50, 10, 10), V(75, 25, 8), V(95, 30, 0)], 7)
    add("bent_rod", bent, [[[50, 10, 17], [0, 0, -1], 3]], "rod swept along a spline")
    banana = loft([ring(3, 3, 0, normal_x=True), ring(9, 8, 20, normal_x=True, centre=V(0, 0, 6)),
                   ring(11, 10, 45, normal_x=True, centre=V(0, 0, 9)), ring(9, 8, 70, normal_x=True, centre=V(0, 0, 6)),
                   ring(3, 3, 90, normal_x=True)])
    add("banana", banana, [[[45, 0, 19], [0, 0, -1], 3]], "curved loft")
    peb = loft([ring(12, 9, 0, wob=lambda a: 1 + 0.08 * math.sin(5 * a)),
                ring(22, 16, 8, wob=lambda a: 1 + 0.1 * math.sin(4 * a + 1)),
                ring(19, 15, 16, wob=lambda a: 1 + 0.12 * math.cos(3 * a)), ring(6, 5, 21)])
    add("pebble", peb, [[[3, 2, 21], [0, 0, -1], 3]], "freeform pebble")
    tw = loft([Part.makePolygon([V(-10, -4, z), V(10, -4, z), V(10, 4, z), V(-10, 4, z), V(-10, -4, z)]).rotated(
        V(0, 0, 0), Z, a) for z, a in ((0, 0), (20, 30), (40, 60), (60, 90))])
    add("twisted_bar", rot(tw, Y, 90), [[[30, 0, 10], [0, 0, -1], 3]], "flat bar twisted 90 degrees")
    mush = Part.makeCylinder(6, 20).fuse(revolve_spline(lambda z: 0.01 + 18 * math.sqrt(max(0.0, 1 - (z / 12.0) ** 2)),
                                                        0.0, 12.0).translated(V(0, 0, 18)))
    add("mushroom", mush, [[[10, 0, 40], [0, 0, -1], 3]], "cap wider than its stem (undercut)")
    hook = sweep_circle([V(0, 0, 0), V(30, 0, 0), V(50, 12, 0), V(52, 32, 0), V(38, 44, 0), V(22, 36, 0)], 5)
    add("hook", hook, [[[10, 0, 5], [0, 0, -1], 3]], "J-hook")
    mouse = Part.makeBox(60, 36, 22)
    mouse = mouse.makeFillet(10, [e for e in mouse.Edges if e.BoundBox.ZMin > 1])
    mouse = mouse.makeFillet(3, [e for e in mouse.Edges if e.BoundBox.ZMax < 1e-6])
    add("mouse", mouse, [[[45, 18, 22], [0, 0, -1], 4]], "soft-topped housing")
    return S


def main():
    os.makedirs(OUT, exist_ok=True)
    meta = {}
    only = sys.argv[1:]
    for name, (sh, holes, note) in shapes().items():
        if only and name not in only:
            continue
        ok = sh.isValid() and sh.Volume > 0 and len(sh.Solids) == 1
        sh.exportBrep(os.path.join(OUT, name + ".brep"))
        meta[name] = {"holes": holes, "note": note}
        bb = sh.BoundBox
        print("%-16s %s  %5.0f x %5.0f x %5.0f  %7.0f mm3  %d faces" % (
            name, "ok " if ok else "BAD", bb.XLength, bb.YLength, bb.ZLength, sh.Volume, len(sh.Faces)))
    path = os.path.join(OUT, "zoo.json")
    old = json.load(open(path)) if (only and os.path.exists(path)) else {}
    old.update(meta)
    json.dump(old, open(path, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
