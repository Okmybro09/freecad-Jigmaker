"""Drilling at an angle: holes tilted 0-60 degrees, every which way, in plates, blocks, bars, sheet, slopes and
existing parts (Modify), with taps and steel bushings - each run through the whole chain (break_ops.run: nothing
crashes, jigs valid and clear of the part, coded warnings, the program doesn't cut the part, clean sheet and STLs)
and then checked as a drill would find it:

  * bore   - the jig has a guide bore on the hole's own axis: axis within 0.2 deg, centre within 0.05 mm;
  * path   - the drill's whole path (down the bore, through the part, out the far side of a through hole) is
             clear of plastic (< 0.05 mm3);
  * guided - the bore holds the drill for at least 60% of GuideLength along its axis;
  * gap    - the drill leaves the bore at most clearance + 1.5 mm (along its axis) before it meets the part;
  * check  - Check job finds no errors.
A case can say a hole is not to be guided (steeper than MaxAngle) - then it must say why, and make no guide for it.

Run:  PYTHONPATH=tests/occ_shim:. python3 tests/angles.py [name-substring ...]
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import break_ops as BO  # noqa: E402
from workflows import App, Part, V, jm, OPS, JIG, tool  # noqa: E402
from jigmaker.geom import base as G, holes as H_  # noqa: E402
from jigmaker.jigs.steps import GUIDE_KINDS  # noqa: E402
from jigmaker.plan import check as CK, advisor as AD  # noqa: E402

CASES = []
FOUND = {}          # case name -> [per-hole result dicts], filled in after the jigs are made


def case(fn):
    CASES.append(fn)
    return fn


def tilted(angle, az=0.0, up=V(0, 0, 1)):
    """Unit axis tilted `angle` degrees from `up` (Z, or any axis) toward azimuth `az` (0 = +X, 90 = +Y)."""
    a, b = math.radians(angle), math.radians(az)
    v = V(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a))
    if (up - V(0, 0, 1)).Length < 1e-9:
        return v
    r = App.Rotation(V(0, 0, 1), up)
    return r.multVec(v)


def hole(point, axis, d, length=200.0):
    """A cylinder of diameter d on `axis` through `point` (both ways)."""
    a = G.unit(axis)
    return Part.makeCylinder(d / 2.0, length, point - a * (length / 2.0), a)


def blind(point, axis, d, depth):
    """A blind hole: in at `point` (on the surface) going along -axis for depth (axis points out of the part)."""
    a = G.unit(axis)
    return Part.makeCylinder(d / 2.0, depth + 5.0, point - a * depth, a)


def angle_checks(job, name):
    out = []
    for g in jm.jigs(job):
        if not OPS.is_guide_family(g.Family) or g.Shape.isNull() or not g.Shape.Solids:
            continue
        sols = CK._closed_up(g, list(g.Shape.Solids))
        J = sols[0] if len(sols) == 1 else Part.makeCompound(sols)
        clr = float(g.Clearance)
        gl = float(g.GuideLength)
        for st in JIG.guide_steps(g):
            if st.kind not in GUIDE_KINDS:
                continue
            u = G.unit(st.direction)
            e = st.entry
            ang = min(math.degrees(math.acos(min(1.0, abs(u.dot(a))))) for a in (V(1, 0, 0), V(0, 1, 0), V(0, 0, 1)))
            r = {"jig": g.Label, "n": st.number, "kind": st.kind, "d": st.drill_d, "angle": ang, "fails": []}
            # the drill's path: down from well above the jig, through the part (and out of it, if through)
            rd = 0.5 * st.drill_d - 0.05
            top = 80.0
            ln = top + st.depth + (3.0 if st.through else 0.3)
            if st.kind == "CSINK":
                ln = top            # a cone: full width only down to the mouth (below it narrows to nothing)
            try:
                ov = J.common(Part.makeCylinder(rd, ln, e + u * top, u * -1)).Volume
            except Exception:
                ov = -1.0
            r["path"] = ov
            if ov > 0.05 or ov < 0:
                r["fails"].append("plastic in the drill's path: %.2f mm3" % ov)
            # the guide bore: cylinder faces of the jig on the hole's axis
            best = None
            for f in J.Faces:
                s = f.Surface
                if type(s).__name__ != "Cylinder":
                    continue
                ax = G.unit(s.Axis)
                err = math.degrees(math.acos(min(1.0, abs(ax.dot(u)))))
                if err > 0.2:
                    continue
                q = e - s.Center
                off = (q - ax * q.dot(ax)).Length
                if off > 0.05:
                    continue
                pr = []
                for ed in f.Edges:
                    try:
                        pr += [(p - e).dot(u) for p in ed.discretize(36)]
                    except Exception:
                        pass
                if not pr:
                    continue
                # a counterbore / bushing seat higher up counts too: the bore is all of them stacked
                lo, hi = min(pr), max(pr)
                best = (err, off, lo, hi, s.Radius) if best is None else (
                    max(best[0], err), max(best[1], off), min(best[2], lo), max(best[3], hi), min(best[4], s.Radius))
            if best is None:
                r["fails"].append("no guide bore on the hole's axis")
            else:
                err, off, lo, hi, rad = best
                r.update(err=err, off=off, guided=hi - max(lo, 0.0), gap=lo, bore=2 * rad)
                if hi - max(lo, 0.0) < 0.6 * gl - 1e-6:
                    r["fails"].append("bore holds the drill for only %.1f mm (GuideLength %.1f)" % (hi - max(lo, 0), gl))
                if lo > clr + 1.5:
                    r["fails"].append("the drill runs %.1f mm unguided before the part" % lo)
            out.append(r)
    FOUND[name] = out
    return out


def plate_job(doc, name, holes_, L=80, Wd=50, T=10, max_angle=70.0, op=None, tool_name=None, **opkw):
    s = Part.makeBox(L, Wd, T).cut(holes_) if holes_ else Part.makeBox(L, Wd, T)
    return shape_job(doc, name, s, max_angle, op, tool_name, **opkw)


def shape_job(doc, name, s, max_angle=70.0, op=None, tool_name=None, **opkw):
    j = BO.job_for(doc, name, s)
    o = jm.add(j, op or OPS.Drill, **({"tool": tool(tool_name)} if tool_name else {}), **opkw)
    if max_angle is not None and hasattr(o, "MaxAngle"):
        o.MaxAngle = max_angle
    return j


def with_checks(name, exp=None, guided=None, tweak=None):
    """exp for break_ops.run: after the jigs are made, the angle checks run (guided = how many guide steps)."""
    exp = dict(exp or {})

    def tw(jigs):
        if tweak:
            tweak(jigs)
            for x in jigs:
                x.Document.recompute()
                break
        angle_checks(_JOB[name], name)
    exp["tweak"] = tw
    _WANT[name] = guided
    return exp


_JOB, _WANT = {}, {}


def register(name, j):
    _JOB[name] = j
    return j


# ------------------------------------------------------------------------------------------------ the cases
ANG_D = float(os.environ.get("ANG_D", "5"))      # the plate grid's drill (mm) ...
ANG_T = float(os.environ.get("ANG_T", "10"))     # ... and plate thickness
for ang in (10, 20, 30, 45, 60):
    for az in (0, 45, 90):
        def mk(ang=ang, az=az):
            def f(doc):
                n = "plate_%02d_az%02d" % (ang, az)
                j = register(n, plate_job(doc, n, [hole(V(40, 25, ANG_T), tilted(ang, az), ANG_D)], T=ANG_T))
                return j, with_checks(n, guided=1)
            f.__name__ = "plate_%02d_az%02d" % (ang, az)
            f.__doc__ = "Ø%g through a %g mm plate, tilted %d deg toward azimuth %d" % (ANG_D, ANG_T, ang, az)
            return f
        case(mk())


@case
def plate_45_with_default_max_angle(doc):
    """A 45 deg hole with Drill's MaxAngle left at 30: not drilled - and it must say so."""
    n = "plate_45_with_default_max_angle"
    j = register(n, plate_job(doc, n, [hole(V(40, 25, 10), tilted(45, 0), 5.0)], max_angle=None))
    return j, with_checks(n, guided=0)        # (no jigs: break_ops.run wants a warning saying why)


@case
def plate_mixed_straight_and_angled(doc):
    """Square, 15 and 35 degree holes in one plate (MaxAngle 40): one jig guides all three."""
    n = "plate_mixed_straight_and_angled"
    j = register(n, plate_job(doc, n, [hole(V(15, 25, 10), V(0, 0, 1), 4.0), hole(V(40, 25, 10), tilted(15, 0), 4.0),
                                         hole(V(65, 25, 10), tilted(35, 180), 4.0)], L=80, max_angle=40))
    return j, with_checks(n, guided=3)


@case
def block_blind_20(doc):
    n = "block_blind_20"
    a = tilted(20, 30)
    j = register(n, shape_job(doc, n, Part.makeBox(60, 40, 30).cut(blind(V(30, 20, 30), a, 6.0, 15.0))))
    return j, with_checks(n, guided=1)


@case
def block_blind_40(doc):
    n = "block_blind_40"
    a = tilted(40, 200)
    j = register(n, shape_job(doc, n, Part.makeBox(60, 40, 30).cut(blind(V(30, 20, 30), a, 6.0, 12.0))))
    return j, with_checks(n, guided=1)


@case
def compound_angle_25_25(doc):
    """Tilted 25 deg about X and 25 deg about Y (a compound angle): 34.5 deg off square."""
    n = "compound_angle_25_25"
    a = G.unit(V(math.tan(math.radians(25)), math.tan(math.radians(25)), 1))
    j = register(n, plate_job(doc, n, [hole(V(40, 25, 12), a, 5.0)], T=12))
    return j, with_checks(n, guided=1)


@case
def converging_pair_20(doc):
    """Two holes leaning toward each other at 20 deg, their tops 20 mm apart (they nearly meet under the plate)."""
    n = "converging_pair_20"
    j = register(n, plate_job(doc, n, [hole(V(30, 25, 10), tilted(20, 0), 4.0), hole(V(50, 25, 10), tilted(20, 180), 4.0)]))
    return j, with_checks(n, guided=2)


@case
def leaning_out_of_the_side_30(doc):
    """5 mm from the edge, leaning toward it at 30 deg: it breaks out through the side face."""
    n = "leaning_out_of_the_side_30"
    j = register(n, plate_job(doc, n, [hole(V(74, 25, 10), tilted(30, 180), 4.0)]))
    return j, with_checks(n, guided=1)


@case
def thin_sheet_2mm_45(doc):
    n = "thin_sheet_2mm_45"
    j = register(n, plate_job(doc, n, [hole(V(40, 25, 2), tilted(45, 90), 4.0)], T=2.0))
    return j, with_checks(n, guided=1)


@case
def from_the_bottom_25(doc):
    """A blind angled hole that only opens on the bottom face: drilled from -Z."""
    n = "from_the_bottom_25"
    a = tilted(25, 0) * -1
    s = Part.makeBox(60, 40, 20).cut(blind(V(30, 20, 0), a, 5.0, 10.0))
    j = BO.job_for(doc, n, s)
    o = jm.add(j, OPS.Drill, direction="-Z (Bottom)")
    o.MaxAngle = 70
    register(n, j)
    return j, with_checks(n, guided=1)


@case
def round_bar_radial_off_vertical_30(doc):
    """Ø30 bar along X, a radial hole at the 30 deg clock position (through the axis, leaning sideways)."""
    n = "round_bar_radial_off_vertical_30"
    bar = Part.makeCylinder(15, 100, V(0, 0, 0), V(1, 0, 0))
    j = register(n, shape_job(doc, n, bar.cut(hole(V(50, 0, 0), tilted(30, 90), 5.0))))
    return j, with_checks(n, guided=1)


@case
def round_bar_leaning_along_20(doc):
    """Ø30 bar along X, a hole through the axis leaning 20 deg along the bar."""
    n = "round_bar_leaning_along_20"
    bar = Part.makeCylinder(15, 100, V(0, 0, 0), V(1, 0, 0))
    j = register(n, shape_job(doc, n, bar.cut(hole(V(50, 0, 0), tilted(20, 0), 5.0))))
    return j, with_checks(n, guided=1)


@case
def square_to_a_30_deg_slope(doc):
    """A wedge's 30 deg top face, a hole square to the slope (30 deg off vertical)."""
    n = "square_to_a_30_deg_slope"
    t = math.tan(math.radians(30))
    wedge = Part.Face(Part.makePolygon([V(0, 0, 0), V(60, 0, 0), V(60, 0, 8), V(0, 0, 8 + 60 * t), V(0, 0, 0)])
                      ).extrude(V(0, 40, 0))
    nrm = G.unit(V(t, 0, 1))
    j = register(n, shape_job(doc, n, wedge.cut(hole(V(30, 20, 8 + 30 * t), nrm, 5.0))))
    return j, with_checks(n, guided=1)


@case
def vertical_into_a_30_deg_slope(doc):
    """The same slope, the hole straight down (30 deg to the face it goes in by)."""
    n = "vertical_into_a_30_deg_slope"
    t = math.tan(math.radians(30))
    wedge = Part.Face(Part.makePolygon([V(0, 0, 0), V(60, 0, 0), V(60, 0, 8), V(0, 0, 8 + 60 * t), V(0, 0, 0)])
                      ).extrude(V(0, 40, 0))
    j = register(n, shape_job(doc, n, wedge.cut(hole(V(30, 20, 10), V(0, 0, 1), 5.0))))
    return j, with_checks(n, guided=1)


@case
def tapped_m5_at_20(doc):
    """An M5 tap-drill hole (Ø4.2) at 20 deg, drilled and tapped through the same jig."""
    n = "tapped_m5_at_20"
    j = register(n, plate_job(doc, n, [hole(V(40, 25, 10), tilted(20, 45), 4.2)], op=OPS.Tap, tool_name="Tap M5x0.8"))
    return j, with_checks(n)


@case
def steel_bushing_at_30(doc):
    """Steel drill bushings in a 30 deg guide."""
    n = "steel_bushing_at_30"
    j = register(n, plate_job(doc, n, [hole(V(40, 25, 10), tilted(30, 0), 5.0)]))
    return j, with_checks(n, guided=1, tweak=lambda js: [setattr(x, "Bushings", "Steel drill bushings") for x in js])


@case
def tube_wall_off_normal_20(doc):
    """Ø40 x 3 tube along X, a hole through the top wall leaning 20 deg along the tube (blind into the bore)."""
    n = "tube_wall_off_normal_20"
    tube = Part.makeCylinder(20, 120, V(0, 0, 0), V(1, 0, 0)).cut(Part.makeCylinder(17, 120, V(0, 0, 0), V(1, 0, 0)))
    a = tilted(20, 0)
    j = register(n, shape_job(doc, n, tube.cut(blind(V(60, 0, 20), a, 5.0, 6.0))))
    return j, with_checks(n, guided=1)


@case
def bolt_circle_8_leaning_in_15(doc):
    """A Ø120 x 12 flange, 8 holes on a Ø90 circle, each leaning 15 deg in toward the middle (a fan of angled holes)."""
    n = "bolt_circle_8_leaning_in_15"
    fl = Part.makeCylinder(60, 12, V(0, 0, 0), V(0, 0, 1)).cut(Part.makeCylinder(20, 12, V(0, 0, 0), V(0, 0, 1)))
    hs = []
    for k in range(8):
        a_ = 360.0 * k / 8
        p = V(45 * math.cos(math.radians(a_)), 45 * math.sin(math.radians(a_)), 12)
        hs.append(hole(p, tilted(15, a_ + 180), 5.0))
    j = register(n, shape_job(doc, n, fl.cut(hs)))
    return j, with_checks(n, guided=9)          # (+ a Ø6 pilot for the Ø40 bore)


@case
def grid_24_holes_mixed_angles(doc):
    """A 200 x 120 x 10 plate, 24 holes in a 6 x 4 grid: square, 10, 20 and 30 deg, every way round."""
    n = "grid_24_holes_mixed_angles"
    hs = []
    for i in range(6):
        for k in range(4):
            ang = (0, 10, 20, 30)[(i + k) % 4]
            hs.append(hole(V(25 + 30 * i, 20 + 27 * k, 10), tilted(ang, 45 * ((i * 4 + k) % 8)), 4.0))
    j = register(n, plate_job(doc, n, hs, L=200, Wd=120, T=10, max_angle=40))
    return j, with_checks(n, guided=24)


@case
def radial_holes_round_a_tube(doc):
    """A Ø40 x 4 tube, 6 radial holes round it at 60 deg steps (six directions: one setup each, or a few)."""
    n = "radial_holes_round_a_tube"
    tube = Part.makeCylinder(20, 100, V(0, 0, 0), V(1, 0, 0)).cut(Part.makeCylinder(16, 100, V(0, 0, 0), V(1, 0, 0)))
    hs = []
    for k in range(6):
        a_ = math.radians(60 * k)
        hs.append(blind(V(20 + 12 * k, 20 * math.cos(a_), 20 * math.sin(a_)), V(0, math.cos(a_), math.sin(a_)), 5.0, 7.0))
    j = BO.job_for(doc, n, tube.cut(hs))
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})   # as a user would: all six
    doc.recompute()
    register(n, j)
    return j, with_checks(n, guided=6)


@case
def modify_two_angled_holes_in_a_knob(doc):
    """Modify: the zoo's knob, two new holes at 20 deg leaning opposite ways."""
    n = "modify_two_angled_holes_in_a_knob"
    path = os.path.join(HERE, "data", "zoo", "knob.brep")
    base = Part.read(path)
    bb = base.BoundBox
    c = bb.Center
    j = register(n, _modify(doc, n, base, [(V(c.x - 6, c.y, bb.ZMax), tilted(20, 180), 3.0),
                                           (V(c.x + 6, c.y, bb.ZMax), tilted(20, 0), 3.0)]))
    return j, with_checks(n, guided=2)


def _modify(doc, n, base, holes_):
    """A finished part = base with holes_ ([(point, axis, d)] through holes); a Modify job drilling them."""
    import shape_zoo as Z
    after, _ = Z.drilled(base, [[[p.x, p.y, p.z], [a.x, a.y, a.z], d] for p, a, d in holes_])
    from workflows import feature
    new = feature(doc, n, after)
    keys = Z.hole_keys(new.Shape, [[[p.x, p.y, p.z], [a.x, a.y, a.z], d] for p, a, d in holes_])
    j = jm.modify_job(new, keys)
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    for o in jm.operations(j):
        if hasattr(o, "MaxAngle"):
            o.MaxAngle = 70
    return j


@case
def modify_angled_hole_in_a_bracket(doc):
    """Modify: an L bracket you already have, one new hole at 30 deg through its foot."""
    n = "modify_angled_hole_in_a_bracket"
    base = Part.makeBox(60, 40, 6).fuse(Part.makeBox(6, 40, 40))
    j = register(n, _modify(doc, n, base, [(V(35, 20, 6), tilted(30, 0), 5.0)]))
    return j, with_checks(n, guided=1)


@case
def modify_angled_hole_in_a_round_bar(doc):
    """Modify: a Ø25 bar, a new hole leaning 25 deg along it."""
    n = "modify_angled_hole_in_a_round_bar"
    base = Part.makeCylinder(12.5, 80, V(0, 0, 0), V(1, 0, 0))
    j = register(n, _modify(doc, n, base, [(V(40, 0, 0), tilted(25, 0), 4.0)]))
    return j, with_checks(n, guided=1)


@case
def modify_angled_hole_in_a_blob(doc):
    """Modify: a lofted organic part (the shape zoo's pebble) with a new 20 deg hole."""
    n = "modify_angled_hole_in_a_blob"
    path = os.path.join(HERE, "data", "zoo", "pebble.brep")
    if not os.path.exists(path):
        raise RuntimeError("no zoo pebble")
    base = Part.read(path)
    bb = base.BoundBox
    j = register(n, _modify(doc, n, base, [(V(bb.Center.x, bb.Center.y, bb.ZMax), tilted(20, 0), 4.0)]))
    return j, with_checks(n, guided=1)


# ------------------------------------------------------------------------------------------------ running
def run_one(fn):
    name, fails, notes, secs = BO.run(fn)
    res = FOUND.get(name, [])
    want = _WANT.get(name)
    if want is not None and len(res) != want:
        fails.append("guided %d hole(s), expected %d" % (len(res), want))
    for r in res:
        for f in r["fails"]:
            fails.append("N%02d %s %.0f deg: %s" % (r["n"], r["kind"], r["angle"], f))
    for nt in notes:
        if nt.startswith("check error") and not (want == 0 and "JM-E108" in nt):   # (no jigs, and none wanted)
            fails.append(nt)
    return name, fails, res, secs


if __name__ == "__main__":
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        try:
            name, fails, res, secs = run_one(fn)
        except Exception:
            name, fails, res, secs = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], [], 0.0
        bad += bool(fails)
        print("%-4s %-40s %5.1fs" % ("ok" if not fails else "FAIL", name, secs), flush=True)
        for r in res:
            if "err" in r:
                print("       N%02d %-5s Ø%.2f %4.1f deg  bore Ø%.2f  axis %.3f deg %.3f mm  guided %.1f  gap %.2f  path %.3f"
                      % (r["n"], r["kind"], r["d"], r["angle"], r["bore"], r["err"], r["off"], r["guided"], r["gap"],
                         r["path"]), flush=True)
        for f in fails:
            print("       x " + f.replace("\n", "\n         ")[:900], flush=True)
    print("%d / %d angle cases clean" % (len(picked) - bad, len(picked)), flush=True)
