"""Slots and windows through round tubing, tried every way we could think of to break it. Each case runs the whole
chain through break_ops.run (nothing crashes, the jigs are valid and clear of the part, every warning is coded, the
simulated program never cuts the part, clean sheet and STLs), then, as the bench would find it:

  * found   - the slots / windows Jig Maker found in the wall (count);
  * chain   - every chain hole's path (down through the sleeve and the wall) clear of plastic, square to the wall
              at the opening, inside the opening by the finish allowance;
  * window  - each window sleeve open over its opening (no plastic over the slot), and hugging its edge (plastic
              within 0.3 mm outside it all round);
  * pins    - each pin in a drilled hole of the opening, clear of the metal.

Run:  PYTHONPATH=tests/occ_shim:. python3 tests/tube_slots.py [name-substring ...]
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: F401
import math
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import break_ops as BO  # noqa: E402
import angles as AN  # noqa: E402
from workflows import App, Part, V, jm, OPS, JIG, feature  # noqa: E402
from jigmaker.geom import base as G, tubeslot as TS  # noqa: E402
from jigmaker.plan import advisor as AD, check as CK  # noqa: E402

CASES, FOUND, WANT = [], {}, {}
IN = 25.4


def case(fn):
    CASES.append(fn)
    return fn


def tube(od, wall, L, axis=V(1, 0, 0), at=V(0, 0, 0)):
    return Part.makeCylinder(od / 2.0, L, at, axis).cut(Part.makeCylinder(od / 2.0 - wall, L, at, axis))


def slot(c, L, w, along=V(1, 0, 0), out=V(0, 0, 1), depth=60.0, ends="round"):
    """A slot L long, w wide, centred on c (on the tube's axis line), its length along `along`, cut straight
    along `out` (both ways: a through-the-wall slot on the side out points to - only what reaches the wall cuts)."""
    along, out = G.unit(along), G.unit(out)
    side = G.unit(out.cross(along))

    def prism(a0, a1):
        pts = [c + along * a0 - side * (w / 2), c + along * a1 - side * (w / 2), c + along * a1 + side * (w / 2),
               c + along * a0 + side * (w / 2)]
        return Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(out * depth)

    def end(t):
        return Part.makeCylinder(w / 2, depth, c + along * t, out)
    if ends == "round":
        sh = prism(-(L - w) / 2, (L - w) / 2).fuse([end(-(L - w) / 2), end((L - w) / 2)])
    elif ends == "half":
        sh = prism(-L / 2, L / 2 - w / 2).fuse([end(L / 2 - w / 2)])
    else:
        sh = prism(-L / 2, L / 2)
    try:
        sh = sh.removeSplitter()
    except Exception:
        pass
    return sh


def tube_job(doc, name, shape, suggested=True):
    j = BO.job_for(doc, name, shape)
    if suggested:
        AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})
        doc.recompute()
    return j


def checks(job, name, part):
    out = []
    opens = TS.openings(part)
    FOUND[name] = dict(openings=len(opens), fails=out)
    jigs = list(jm.jigs(job))
    for g in jigs:
        if g.Shape.isNull() or not g.Shape.Solids:
            continue
        sols = CK._closed_up(g, list(g.Shape.Solids)) if OPS.is_guide_family(g.Family) else list(g.Shape.Solids)
        J = sols[0] if len(sols) == 1 else Part.makeCompound(sols)
        if OPS.is_guide_family(g.Family):
            for st in JIG.guide_steps(g):
                if st.kind != "CHAIN":
                    continue
                u = G.unit(st.direction)
                rd = 0.5 * st.drill_d - 0.05
                try:
                    # the chain alternates between two sleeves (A / B): clear in the one that guides it
                    cyl_ = Part.makeCylinder(rd, 80 + st.depth, st.entry + u * 80, u * -1)
                    ov = min(s_.common(cyl_).Volume for s_ in sols)
                except Exception:
                    ov = -1
                if ov > 0.05 or ov < 0:
                    out.append("%s chain N%02d: plastic in the drill's path %.2f mm3" % (g.Label, st.number, ov))
                try:
                    hole = Part.makeCylinder(0.5 * st.drill_d, st.depth, st.entry - u * st.depth, u)
                    cut = hole.common(part).Volume
                    if cut > 0.05:
                        out.append("%s chain N%02d cuts the finished part (%.2f mm3)" % (g.Label, st.number, cut))
                except Exception:
                    pass
        if g.JigType == "file-window":
            big = max(s_.Volume for s_ in g.Shape.Solids)
            sleeves = [s_ for s_ in g.Shape.Solids if s_.Volume >= 0.2 * big]
            pins = [s_ for s_ in g.Shape.Solids if s_.Volume < 0.2 * big]
            sleeve = sleeves[0] if len(sleeves) == 1 else Part.makeCompound(sleeves)
            D = G.unit(JIG.direction(g))
            for o in opens:
                if D is not None and o["n"].dot(D) < 0.999:
                    continue
                # over the slot: nothing (its outline, straight out through the sleeve)
                fr = G.setup_frame(o["vector"] if o["side"] != "Custom" else o["n"], part)
                f = TS.footprint(o, fr)
                if f is None:
                    out.append("%s: no outline for an opening" % g.Label)
                    continue
                zc = fr.multVec(o["centre"]).z
                try:
                    inner = G.offset2d(f, -0.05, 0)
                    g_ = inner.Faces[0].copy()
                    g_.translate(App.Vector(0, 0, zc - G._tbb(g_).ZMin))
                    over = G.xform(g_.extrude(App.Vector(0, 0, o["r_out"] + 30)), fr.inverse()).common(sleeve).Volume
                    if over > 0.05:
                        out.append("%s: plastic over the slot (%.2f mm3)" % (g.Label, over))
                except Exception as ex:
                    out.append("%s: window check failed (%s)" % (g.Label, ex))
                # hugging its edge: points 0.3 mm outside the outline, at the sleeve's middle radius, in plastic
                try:
                    ring = G.offset2d(f, 0.3, 0).Faces[0].OuterWire
                    rm = o["r_out"] + 0.25 + 1.5
                    miss, n_ = 0, 0
                    back = fr.inverse()
                    for q in ring.discretize(40):
                        gq = back.multVec(App.Vector(q.x, q.y, zc))
                        rel = gq - o["centre"]
                        radial = rel - o["axis"] * rel.dot(o["axis"])
                        if radial.Length < 1e-6:
                            continue
                        ua = rel.dot(o["axis"])
                        ta = TS.tube_axis(part)
                        bx_ = o.get("box")
                        if ta and not (ta[4] + 0.5 <= ua <= ta[5] - 0.5):
                            continue                # past the tube's end (a slot open there): no sleeve needed
                        if bx_ and not (bx_["u0"] + 0.5 <= ua <= bx_["u1"] - 0.5):
                            continue
                        if bx_:
                            # a flat wall: straight out along its normal, to the sleeve wall's middle
                            k_ = [abs(o["n"].x), abs(o["n"].y), abs(o["n"].z)].index(1.0)
                            half_ = 0.5 * (bx_["W"] if k_ == bx_["u"] else bx_["H"])
                            p_ = gq - o["n"] * (gq - o["centre"]).dot(o["n"]) + o["n"] * (half_ + 0.25 + 1.5)
                        else:
                            p_ = o["centre"] + o["axis"] * ua + G.unit(radial) * rm
                        # (project straight out along the side, onto the sleeve's middle)
                        n_ += 1
                        if not sleeve.isInside(p_, 1e-3, True):
                            miss += 1
                    if n_ and miss > 0.1 * n_:
                        out.append("%s: window wider than the slot (%d of %d edge points with no plastic)" %
                                   (g.Label, miss, n_))
                except Exception as ex:
                    out.append("%s: edge check failed (%s)" % (g.Label, ex))
            for pin in pins:
                try:
                    if pin.common(part).Volume > 0.05:
                        out.append("%s: a pin runs into the metal" % g.Label)
                except Exception:
                    pass
    return out


def with_checks(name, part, exp=None, openings=None):
    exp = dict(exp or {})
    exp["tweak"] = lambda jigs: checks(_JOB[name], name, part)
    WANT[name] = openings
    return exp


_JOB = {}


def reg(name, j):
    _JOB[name] = j
    return j


def C(name, part, openings, exp=None, suggested=True):
    def f(doc):
        j = reg(name, tube_job(doc, name, part, suggested))
        return j, with_checks(name, part, exp, openings)
    f.__name__ = name
    return f


# ------------------------------------------------------------------------------------------------ the cases
T40 = lambda: tube(40, 3, 150)
case(C("slot_along_6x30", T40().cut(slot(V(75, 0, 0), 30, 6)), 1))
case(C("slot_across_6x20", T40().cut(slot(V(75, 0, 0), 20, 6, along=V(0, 1, 0))), 1))
case(C("slot_along_and_across", T40().cut([slot(V(40, 0, 0), 30, 6), slot(V(110, 0, 0), 20, 6, along=V(0, 1, 0))]), 2))
case(C("square_window_20x12", T40().cut(slot(V(75, 0, 0), 20, 12, ends="square")), 1))
case(C("slot_open_at_the_end", T40().cut(slot(V(150, 0, 0), 40, 6)), 1))
case(C("slot_at_45_deg_round_the_tube", T40().cut(slot(V(75, 0, 0), 30, 6, out=V(0, 1, 1))), 1))
case(C("slots_top_and_bottom", T40().cut([slot(V(50, 0, 0), 30, 6), slot(V(100, 0, 0), 30, 6, out=V(0, 0, -1))]), 2))
case(C("slot_narrower_than_the_chain_drill", T40().cut(slot(V(75, 0, 0), 20, 3)), 1))
case(C("wide_window_30x20_in_a_60_tube", tube(60, 3, 150).cut(slot(V(75, 0, 0), 30, 20, ends="square")), 1))
case(C("small_tube_12x1_slot_3x10", tube(12, 1, 60).cut(slot(V(30, 0, 0), 10, 3)), 1))
case(C("big_tube_100x5_slot_10x60", tube(100, 5, 200).cut(slot(V(100, 0, 0), 60, 10)), 1))
case(C("thick_wall_30x8_slot_6x20", tube(30, 8, 100).cut(slot(V(50, 0, 0), 20, 6)), 1))
case(C("inch_tube_1in_x_065_slot_quarter_by_1in", tube(IN, 0.065 * IN, 6 * IN).cut(
    slot(V(3 * IN, 0, 0), IN, 0.25 * IN)), 1))
case(C("slot_and_a_cross_hole", T40().cut([slot(V(50, 0, 0), 30, 6), Part.makeCylinder(2.5, 60, V(110, 0, -30))]), 1))
case(C("slot_one_round_end_one_square", T40().cut(slot(V(75, 0, 0), 30, 6, ends="half")), 1))
case(C("three_slots_in_a_row", T40().cut([slot(V(x, 0, 0), 20, 6) for x in (40, 75, 110)]), 3))
case(C("diagonal_slot_45_in_the_wall", T40().cut(slot(V(75, 0, 0), 30, 6, along=V(1, 1, 0))), 1))
case(C("slot_through_both_walls", T40().cut(slot(V(75, 0, 0), 30, 6, depth=60).translated(V(0, 0, -30))), 2))
def _chamfered_t40():
    t = T40()
    for x0, sgn in ((0.0, 1), (150.0, -1)):
        ax = V(sgn, 0, 0)
        ring = Part.makeCylinder(21, 0.8, V(x0, 0, 0), ax).cut(Part.makeCone(19.2, 20.0, 0.8, V(x0, 0, 0), ax))
        t = t.cut(ring)
    return t


case(C("tube_with_chamfered_ends_and_a_slot", _chamfered_t40().cut(slot(V(75, 0, 0), 30, 6)), 1))
case(C("tube_along_z_standing", tube(40, 3, 120, axis=V(0, 0, 1)).cut(slot(V(0, 0, 60), 30, 6, along=V(0, 0, 1),
                                                                             out=V(1, 0, 0))), 1))
case(C("slot_along_the_whole_length", T40().cut(slot(V(75, 0, 0), 152, 6, ends="square")), 1))
case(C("many_short_slots_round_the_tube", T40().cut([slot(V(75, 0, 0), 12, 5, along=V(1, 0, 0),
                                                           out=V(0, math.cos(a), math.sin(a)))
                                                      for a in [math.radians(60 * k) for k in range(6)]]), 6))


# ---- round two
case(C("slot_2mm_from_the_end", T40().cut(slot(V(150 - 2 - 15, 0, 0), 30, 6)), 1))
case(C("short_tube_25_long_slot_6x12", tube(40, 3, 25).cut(slot(V(12.5, 0, 0), 12, 6)), 1))
case(C("very_thin_wall_10x0p5_slot_2x8", tube(10, 0.5, 50).cut(slot(V(25, 0, 0), 8, 2)), 1))
case(C("odd_size_tube_37x2p3_slot", tube(37, 2.3, 120).cut(slot(V(60, 0, 0), 24, 6)), 1))
case(C("window_a_third_of_the_way_round", tube(50, 3, 120).cut(slot(V(60, 0, 0), 30, 40, ends="square")), 1))
case(C("slot_cut_straight_down_off_centre", T40().cut(slot(V(75, 8, 0), 30, 6)), 1))
case(C("tube_along_y", tube(40, 3, 150, axis=V(0, 1, 0)).cut(slot(V(0, 75, 0), 30, 6, along=V(0, 1, 0))), 1))
case(C("two_slots_side_by_side_across", T40().cut([slot(V(70, 0, 0), 20, 6, along=V(0, 1, 0)),
                                                   slot(V(82, 0, 0), 20, 6, along=V(0, 1, 0))]), 2))
case(C("slot_meeting_a_hole_in_its_middle", T40().cut([slot(V(75, 0, 0), 30, 6),
                                                       Part.makeCylinder(4, 30, V(75, 0, 0))]), 1))
case(C("big_slot_in_a_small_tube_16x1p5_8x30", tube(16, 1.5, 80).cut(slot(V(40, 0, 0), 30, 8)), 1))


# ---- wrapped slots (Part Design Groove: a rectangle revolved round the tube's axis) - radial ends, not parallel
def groove(x, w, deg, r=40.0, L=150.0):
    """A groove w wide at x along the tube, deg round the circumference, centred on the top (+Z)."""
    import math as _m
    n = max(4, int(deg / 3))
    pts = [V(x - w / 2, 0, 0)]
    for k in range(n + 1):                     # a fan in the tube's cross-section, just outside it (flat facets)
        t = _m.radians(90 - deg / 2 + deg * k / n)
        pts.append(V(x - w / 2, r * _m.cos(t), r * _m.sin(t)))
    return Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(w, 0, 0))


case(C("groove_45deg_round_6wide", T40().cut(groove(75, 6, 45)), 1))
case(C("groove_90deg_round_6wide", T40().cut(groove(75, 6, 90)), 1))
case(C("groove_150deg_round_8wide", T40().cut(groove(75, 8, 150)), 1))


# ---- square / rectangular tube
def box(w, h, t, L, axis=0):
    """A w x h tube, t wall, L long along X (axis 0) / Y (1) / Z (2), its axis through the origin."""
    size = [L, w, h] if axis == 0 else ([w, L, h] if axis == 1 else [w, h, L])
    o = [0.0, -w / 2, -h / 2] if axis == 0 else ([-w / 2, 0.0, -h / 2] if axis == 1 else [-w / 2, -h / 2, 0.0])
    bo = Part.makeBox(size[0], size[1], size[2], V(*o))
    isz = list(size)
    io = list(o)
    for k in range(3):
        if k != axis:
            isz[k] -= 2 * t
            io[k] += t
    return bo.cut(Part.makeBox(isz[0], isz[1], isz[2], V(*io)))


S40 = lambda: box(40, 40, 3, 150)
case(C("sq_slot_along_6x30", S40().cut(slot(V(75, 0, 0), 30, 6)), 1))
case(C("sq_slot_across_6x20", S40().cut(slot(V(75, 0, 0), 20, 6, along=V(0, 1, 0))), 1))
case(C("sq_slot_in_the_side", S40().cut(slot(V(75, 0, 0), 30, 6, out=V(0, 1, 0))), 1))
case(C("sq_slot_in_the_bottom", S40().cut(slot(V(75, 0, 0), 30, 6, out=V(0, 0, -1))), 1))
case(C("sq_square_window_20x12", S40().cut(slot(V(75, 0, 0), 20, 12, ends="square")), 1))
case(C("sq_window_nearly_the_wall_30x20", S40().cut(slot(V(75, 0, 0), 30, 30, ends="square")), 1))
case(C("sq_slot_open_at_the_end", S40().cut(slot(V(150, 0, 0), 40, 6)), 1))
case(C("sq_slots_on_two_walls", S40().cut([slot(V(50, 0, 0), 30, 6), slot(V(100, 0, 0), 30, 6, out=V(0, 1, 0))]), 2))
case(C("sq_slots_top_and_bottom", S40().cut([slot(V(50, 0, 0), 30, 6), slot(V(100, 0, 0), 30, 6, out=V(0, 0, -1))]),
       2))
case(C("sq_slot_and_a_cross_hole", S40().cut([slot(V(50, 0, 0), 30, 6),
                                              Part.makeCylinder(3, 60, V(110, -30, 0), V(0, 1, 0))]), 1))
case(C("sq_slot_off_centre_in_the_wall", S40().cut(slot(V(75, 10, 0), 30, 6)), 1))
case(C("sq_whole_length_slot", S40().cut(slot(V(75, 0, 0), 170, 6, ends="square")), 1))
case(C("rect_60x30_slot_in_the_wide_wall", box(60, 30, 3, 150).cut(slot(V(75, 0, 0), 30, 6, out=V(0, 0, 1))), 1))
case(C("rect_60x30_slot_in_the_narrow_wall", box(60, 30, 3, 150).cut(slot(V(75, 0, 0), 30, 6, out=V(0, 1, 0))), 1))
case(C("rect_30x60_standing_tall", box(30, 60, 3, 150).cut(slot(V(75, 0, 0), 30, 6)), 1))
case(C("sq_small_20x2_slot_3x10", box(20, 20, 2, 80).cut(slot(V(40, 0, 0), 10, 3)), 1))
case(C("sq_odd_size_36x2p5", box(36, 36, 2.5, 120).cut(slot(V(60, 0, 0), 24, 6)), 1))
case(C("sq_inch_1in_x_065_slot", box(IN, IN, 0.065 * IN, 6 * IN).cut(slot(V(3 * IN, 0, 0), IN, 0.25 * IN)), 1))
case(C("sq_tube_along_y", box(40, 40, 3, 150, axis=1).cut(slot(V(0, 75, 0), 30, 6, along=V(0, 1, 0))), 1))
case(C("sq_tube_standing_along_z", box(40, 40, 3, 120, axis=2).cut(slot(V(0, 0, 60), 30, 6, along=V(0, 0, 1),
                                                                            out=V(1, 0, 0))), 1))
case(C("sq_corner_window_round_two_walls", S40().cut(Part.makeBox(30, 30, 30, V(60, 5, 5))), 1))
case(C("sq_short_25_long", box(40, 40, 3, 25).cut(slot(V(12.5, 0, 0), 12, 6)), 1))


@case
def modify_a_slot_in_a_tube_you_have(doc):
    """Modify: a plain Ø40 x 3 tube you have, a new 6 x 30 slot."""
    name = "modify_a_slot_in_a_tube_you_have"
    import shape_zoo as Z
    after = T40().cut(slot(V(75, 0, 0), 30, 6))
    new = feature(doc, name, after)
    keys = TS.faces_of(after, TS.openings(after)[0])       # what you changed: the slot's walls and ends
    j = jm.modify_job(new, keys)
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    reg(name, j)
    return j, with_checks(name, after, None, 1)


@case
def modify_a_slot_in_a_square_tube_you_have(doc):
    """Modify: a plain 40 x 40 x 3 square tube you have, a new 6 x 30 slot in its top."""
    name = "modify_a_slot_in_a_square_tube_you_have"
    after = S40().cut(slot(V(75, 0, 0), 30, 6))
    new = feature(doc, name, after)
    keys = TS.faces_of(after, TS.openings(after)[0])
    j = jm.modify_job(new, keys)
    doc.recompute()
    AD.add_suggested(j)
    doc.recompute()
    reg(name, j)
    return j, with_checks(name, after, None, 1)


# ------------------------------------------------------------------------------------------------ running
def run_one(fn):
    name, fails, notes, secs = BO.run(fn)
    res = FOUND.get(name)
    want = WANT.get(name)
    if res is None:
        fails.append("no jigs came out to check")
    else:
        if want is not None and res["openings"] != want:
            fails.append("found %d opening(s) in the wall, expected %d" % (res["openings"], want))
        fails += res["fails"]
    for nt in notes:
        if nt.startswith("check error"):
            fails.append(nt)
    return name, fails, notes, secs


if __name__ == "__main__":
    exact = [c for c in CASES if c.__name__ in ARGS]
    picked = exact or [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    bad = 0
    for fn in picked:
        try:
            name, fails, notes, secs = run_one(fn)
        except Exception:
            name, fails, notes, secs = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-700:]], [], 0.0
        bad += bool(fails)
        print("%-4s %-44s %5.1fs" % ("ok" if not fails else "FAIL", name, secs), flush=True)
        for f in fails:
            print("       x " + f.replace("\n", "\n         ")[:700], flush=True)
        if os.environ.get("TS_NOTES"):
            for n_ in notes:
                print("       - " + n_[:300], flush=True)
    print("%d / %d tube-slot cases clean" % (len(picked) - bad, len(picked)), flush=True)
