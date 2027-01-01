"""Drill-guide jigs (cap, sleeve, clamshell): guide steps, passes, the jig body, tiles for the bed."""
import math

import FreeCAD as App
import Part

from ..geom.base import (Z, analytic, cut_each, flatten, outer_faces, extrude, fuse2d, grow, has_flat_base, is_boxlike, offset2d, safe_fuse, setup_frame, silhouette_sweep, tools_of, unit, xform)
from ..geom.text import (engrave, find_font, font_ok, short_drill, tile_label)
from ..geom.holes import first_segment, ray_segments
from ..shop import bushings as BU
from ..geom.bbox import tight as _tbb  # noqa: E402
from ..geom.base import tidy


SMALL_FREEFORM = 80.0   # x the clearance: a free-form part narrower than this gets a Clamshell from Auto, not a Cap


def resolve_style(stock_shape, direction, p, ops=None):
    """'Auto' jig style: a Sleeve for bar-like stock drilled from the side, a Clamshell for stock with nothing flat
    to stand on (or a small curved part), otherwise a Cap. With the holes (ops) known, a bar that's only the same all along near one end - a
    hex bit, a stepped shaft drilled at its big end - gets a Sleeve too when it slides in from that end (sleeve_end)."""
    style = p.get("JigStyle", "Cap")
    if style != "Auto":
        return style
    try:
        fr = setup_frame(direction, stock_shape)
        S = xform(stock_shape, fr)
        bb = _tbb(S)
        # a sleeve suits a bar (long, chunky cross-section); a plate or sheet gets a cap - a sleeve
        # round a wide thin plate is mostly wasted plastic and the plate has to slide in edge-first
        barlike = bb.XLength >= 1.5 * max(bb.YLength, 1e-6) and bb.XLength >= bb.ZLength and \
            bb.YLength <= 4.0 * max(bb.ZLength, 1e-6)
        if barlike and _prismatic_x(S):
            return "Sleeve"
        if barlike and ops and sleeve_end(S, [fr.multVec(o.entry) for o in ops], p) is not None:
            return "Sleeve"
        if not has_flat_base(S):
            # round bar with a flat (or any bar with nothing flat underneath): a cap would leave it rocking on
            # the table - two printed halves round it sit flat, and their cavity holds the flat, so no turning
            return "Clamshell"
        if min(bb.XLength, bb.YLength) < SMALL_FREEFORM * p.get("Clearance", 0.25) and \
                not is_boxlike(S) and _has_freeform_faces(S):
            # a small curved part on a flat base: a cap's datum walls touch it at a point each, with two
            # clearances of room beyond - it pivots (a 19 x 13 mm pebble turned 10 deg+); halves hold it all round
            return "Clamshell"
    except Exception:
        pass
    return "Cap"


def _section(S, x):
    """The stock's cross-section at x (along local X) as one face per piece, moved to x = 0 - or []."""
    out = []
    try:
        wires = S.slice(App.Vector(1, 0, 0), x)
        if wires:
            for f in Part.makeFace(wires, "Part::FaceMakerBullseye").Faces:
                g = Part.Face(f.OuterWire)
                g.translate(App.Vector(-x, 0, 0))
                out.append(g)
    except Exception:
        pass
    return out


SLEEVE_FULL = 0.5       # at least this much of a part-way sleeve's length must hold the bar's full section


def sleeve_end(S, entries, p, tol=0.02):
    """For a bar that isn't the same all along: (end, x0, x1) if a sleeve can still take it - it slides in from
    the end nearer the holes ('lo' / 'hi', the end stop there), the stretch it covers (that end to the far hole
    plus SleeveMargin) never gets bigger than that end's section (so it slides in; grooves and a narrower tip
    are fine), at least SLEEVE_FULL of that stretch is the full section (so it can't rock or turn), and every
    hole starts on the full section's outside (a hole in a step or pocket wants a Cap that follows the top).
    None otherwise. S is in the jig's frame (drill along -Z, bar along X)."""
    if not entries:
        return None
    bb = _tbb(S)
    xs = [e.x for e in entries]
    end = "lo" if (min(xs) - bb.XMin) <= (bb.XMax - max(xs)) else "hi"
    margin = max(p.get("SleeveMargin", 15.0), p.get("WallThickness", 3.0))
    if end == "lo":
        x0, x1 = bb.XMin, min(bb.XMax, max(xs) + margin)
    else:
        x0, x1 = max(bb.XMin, min(xs) - margin), bb.XMax
    if x1 - x0 < 1.0:
        return None
    # the full section near that end - a few mm in, past any chamfer on the end itself
    ref = None
    reach = min(5.0, 0.25 * (x1 - x0))
    for k in range(6):
        t = 0.3 + (reach - 0.3) * k / 5.0
        sec = _section(S, (x0 + t) if end == "lo" else (x1 - t))
        if len(sec) == 1 and (ref is None or sec[0].Area > ref.Area + 1e-6):
            ref = sec[0]
    if ref is None:
        return None
    # a round stretch doesn't stop the bar turning: what sets its angle (a flat, a hex further along) is outside the
    # sleeve, so the hole wouldn't come out square to it - the clamshell / cap that holds that feature is right
    try:
        cm = ref.CenterOfMass
        ds = [(q - cm).Length for e in ref.OuterWire.Edges for q in e.discretize(12)]
        if ds and max(ds) - min(ds) < 0.01 * max(ds):
            return None
    except Exception:
        return None
    # the cheap tests first: every hole starts on that section's outside
    w = ref.OuterWire
    for e in entries:
        q = App.Vector(0, e.y, e.z)
        try:
            if w.distToShape(Part.Vertex(q))[0] > 0.1:
                return None
        except Exception:
            return None
    a_ref = ref.Area
    n = max(8, min(24, int((x1 - x0) / 1.5)))
    secs_at = []
    full = 0
    for i in range(n + 1):
        x = x0 + 0.3 + (x1 - x0 - 0.6) * i / float(n)
        secs = _section(S, x)
        if not secs:
            continue
        a = sum(f.Area for f in secs)
        if a > (1 + tol) * a_ref:
            return None                   # bigger than the end it slides in by: it won't go in
        if a >= (1 - tol) * a_ref:
            full += 1
        secs_at.append(secs)
    if full < SLEEVE_FULL * (n + 1):
        return None
    # ... and no section, even a smaller one, spills past it (flattened: spline sections cut by the dozen are slow)
    rf = flatten(ref)[0]
    for secs in secs_at:
        try:
            spill = sum(flatten(f)[0].cut(rf).Area for f in secs)
        except Exception:
            return None
        if spill > tol * a_ref + 0.05 * w.Length:
            return None
    return end, x0, x1


def _prismatic_x(S, tol=0.02):
    """Same cross-section all along local X? (a sleeve slides along the bar, so it can't
    follow a step or a notch - those need a Cap)."""
    bb = _tbb(S)
    big = 2 * bb.DiagonalLength + 10
    areas = []
    for f in (0.08, 0.3, 0.5, 0.7, 0.92):
        x = bb.XMin + f * bb.XLength
        slab = Part.makeBox(0.5, big, big, App.Vector(x - 0.25, bb.YMin - big / 2 + bb.YLength / 2,
                                                      bb.ZMin - big / 2 + bb.ZLength / 2))
        areas.append(S.common(slab).Volume / 0.5)
    hi = max(areas)
    if not (hi > 0 and min(areas) > (1 - tol) * hi):
        return False
    # the same area isn't the same shape: a twisted bar's sections all weigh the same but turn - it can't slide
    # through a sleeve. Each section must lie on the first one.
    secs = [_section(S, bb.XMin + f * bb.XLength) for f in (0.08, 0.5, 0.92)]
    if not all(secs):
        return True
    try:
        ref = [flatten(x)[0] for x in secs[0]]
        a_ref = sum(x.Area for x in ref)
        for other in secs[1:]:
            common = sum(flatten(y)[0].common(x).Area for y in other for x in ref)
            if common < (1 - tol) * a_ref:
                return False
    except Exception:
        pass
    return True


PASSES = "ABCDEFGH"


STEEL_KINDS = ("DRILL", "TAP", "REAM", "MILL")       # steps a steel bushing can guide
ROOF_SAG = 0.3              # extra room under a sleeve's roof wider than ROOF_BRIDGE: it's printed as a bridge and sags
ROOF_BRIDGE = 20.0
LEDGE = 3.0                 # printed seat under a steel bushing (a 45-deg cone): drilling cannot push it through


def wants_steel(op, p):
    """Steel bushings: when the jig asks for them, and always for an end mill (it would eat a plastic guide)."""
    if op.kind not in STEEL_KINDS or p.get("BushingOD", 0) > 0:
        return False
    return p.get("Bushings") == BU.STYLES[1] or getattr(op, "family", "") == "mill"


def assign_bushings(ops, p):
    """Give each step the steel bushing it runs in (op.steel), or None for a printed guide hole. The guide is
    sized for the biggest tool that goes through the hole (the tap or end mill, when a drop-in sleeve guides
    the smaller drill first); coaxial steps share one bushing."""
    for op in ops:
        op.steel = None
        if not wants_steel(op, p):
            continue
        size = op.bush_od if getattr(op, "bush_od", 0) > 0 else op.drill_d
        name = getattr(op, "guide_name", "") or op.drill_name
        op.steel = BU.choose(size, name, p.get("BushingLength", "Medium"))
    for op in ops:                              # drill + tap / drill + mill in one hole: the bigger one's bushing
        if op.steel is None:
            continue
        for o in ops:
            if o is not op and coaxial(o, op) and getattr(o, "steel", None) is not None and \
                    o.steel.bore > op.steel.bore:
                op.steel = o.steel


def _bore_r(op, p):
    """Radius of the hole printed in the jig for this step."""
    st = getattr(op, "steel", None)
    if st is not None:                          # pressed-in steel bushing
        return 0.5 * st.od + p.get("HoleCompensation", 0.1) - p.get("BushingPressFit", 0.05)
    if getattr(op, "bush_od", 0) > 0:          # drilled through a drop-in bushing, then tapped in the same hole
        return 0.5 * op.bush_od + p.get("HoleCompensation", 0.1)
    if p.get("BushingOD", 0) > 0:
        return 0.5 * p["BushingOD"] - p.get("BushingPressFit", 0.05)
    return 0.5 * op.drill_d + p.get("HoleCompensation", 0.1)


def bore_radius(op, p):
    return _bore_r(op, p)


def coaxial(a, b, tol=1e-3):
    """Two steps on the same hole, same side (drill then tap): they share one guide hole."""
    da, db = unit(a.direction), unit(b.direction)
    if da.dot(db) < 0.999:
        return False
    v = b.entry - a.entry
    return (v - da * v.dot(da)).Length < tol


def assign_passes(ops, p):
    """Share crowded guide holes out over jigs A, B, C... so every jig keeps at least
    MinGuideWall of plastic between its guide holes (greedy colouring, program order).
    Chain-drill points keep the A/B they were given."""
    if not p.get("AutoSplit", True):
        return
    wall = p.get("MinGuideWall", 1.2)

    def clash(a, b):
        da, db = unit(a.direction), unit(b.direction)
        if abs(da.dot(db)) < 0.98 or coaxial(a, b):
            return False
        v = b.entry - a.entry
        v = v - da * v.dot(da)
        return v.Length - _bore_r(a, p) - _bore_r(b, p) < wall

    done = []
    # chain-drill points keep the A/B they were given unless that crowds them (round a tight
    # bend two "A" points can still end up too close) - then they move to the next free jig
    for o in [o for o in ops if o.kind in ("CHAIN", "CLEAR")]:
        used = {x.pass_ for x in done if clash(o, x)}
        if o.pass_ in used:
            o.pass_ = next((c for c in PASSES if c not in used), PASSES[-1])
        done.append(o)
    for o in ops:
        if o.kind in ("CHAIN", "CLEAR"):
            continue
        same = next((x for x in done if coaxial(o, x)), None)
        if same is not None:                    # drill then tap the same hole: same jig, same guide hole
            o.pass_ = same.pass_
            done.append(o)
            continue
        used = {x.pass_ for x in done if clash(o, x)}
        o.pass_ = next((c for c in PASSES if c not in used), PASSES[-1])
        done.append(o)


def build_jig(stock_shape, ops, direction, p):
    """Build the jig set for one family + side: one jig per pass (A, B, C...) and, if a jig
    is bigger than the printer bed, several tiles that peg together.
    Returns (shape, solids, warnings); p["_names"] gets a name for each solid."""
    assign_passes(ops, p)
    passes = sorted({o.pass_ for o in ops}) or ["A"]
    if len(passes) == 1:
        q = dict(p)
        res = build_one(stock_shape, ops, direction, q)
        p["_names"] = q.get("_names", [])
        return res
    tag = p.get("SetupTag", "")
    shift = App.Vector(_tbb(stock_shape).XLength + 2 * p["WallThickness"] + 20.0, 0, 0)
    out, warns, names = [], [], []
    for k, letter in enumerate(passes):
        q = dict(p, SetupTag=(tag + letter) if tag else "")
        sh, pcs, w = build_one(stock_shape, [o for o in ops if o.pass_ == letter], direction, q)
        for x, nm in zip(pcs, q.get("_names", [""] * len(pcs))):
            x = x.copy()
            x.translate(shift * k)
            out.append(x)
            names.append("jig" + letter + (("_" + nm) if nm else ""))
        warns += [x for x in w if x not in warns]
    p["_names"] = names
    return Part.makeCompound(out), out, warns


WALL_GAP = 2.0       # mm a tile joint keeps from a flat wall across it (no thin slivers)


def split_for_bed(j, bores, p, warnings):
    """Cut a jig (local frame, flat side down) that won't fit the printer bed into tiles.
    Cuts go between guide holes; neighbouring tiles join with printed pegs + sockets.
    bores: [(centre Vector, radius)]. Returns list of tiles."""
    bx, by = p.get("BedX", 0.0), p.get("BedY", 0.0)
    if bx <= 0 or by <= 0:
        return [j]
    big_side, small_side = max(bx, by) - 4.0, min(bx, by) - 4.0

    def fits(t):
        b = _tbb(t)
        return (b.XLength <= big_side and b.YLength <= small_side) or (b.YLength <= big_side and b.XLength <= small_side)

    if fits(j):
        return [j]
    pr, pl, pc = 2.5, 7.0, p.get("PegClearance", 0.15)
    tiles = [j]
    for axis in (0, 1):
        new = []
        for t in tiles:
            tb = _tbb(t)
            lo = tb.XMin if axis == 0 else tb.YMin
            L = tb.XLength if axis == 0 else tb.YLength
            other = tb.YLength if axis == 0 else tb.XLength
            limit = big_side if other <= small_side else small_side
            if L <= limit:
                new.append(t)
                continue
            n = int(math.ceil(L / limit))
            # flat walls across the cut direction (a pocket's end, a window's side): a joint a hair past one
            # leaves a sliver of plastic a few tenths thick on the next tile
            walls = []
            for f in t.Faces:
                try:
                    if isinstance(f.Surface, Part.Plane):
                        nv = f.normalAt(0.5, 0.5) if not hasattr(f.Surface, "Axis") else f.Surface.Axis
                        if abs(nv.x if axis == 0 else nv.y) > 0.99:
                            w_ = f.CenterOfMass.x if axis == 0 else f.CenterOfMass.y
                            if lo + 0.5 < w_ < lo + L - 0.5:
                                walls.append(w_)
                except Exception:
                    pass

            def clear(c, walls_too):
                if not all(abs((cc.x if axis == 0 else cc.y) - c) > r + 1.5 for cc, r in bores):
                    return False
                return not walls_too or all(abs(c - w_) > WALL_GAP for w_ in walls)
            cuts = []
            for k in range(1, n):
                ideal = lo + L * k / n
                best = None
                for walls_too in (True, False):
                    for step in range(0, 400):
                        for sgn in (1, -1):
                            c = ideal + sgn * step * 0.25
                            if clear(c, walls_too):
                                best = c
                                break
                        if best is not None or step * 0.25 > L / (2.0 * n):
                            break
                    if best is not None:
                        break
                if best is None:
                    best = ideal
                    warnings.append("Could not find a cut between guide holes - a tile joint crosses a hole.")
                cuts.append(best)
            BIG = 10 * (tb.DiagonalLength + 100)
            edges = [lo - 1] + cuts + [lo + L + 1]
            pieces = []
            for a0, a1 in zip(edges, edges[1:]):
                if axis == 0:
                    box = Part.makeBox(a1 - a0, BIG, BIG, App.Vector(a0, tb.YMin - BIG / 2, tb.ZMin - BIG / 2))
                else:
                    box = Part.makeBox(BIG, a1 - a0, BIG, App.Vector(tb.XMin - BIG / 2, a0, tb.ZMin - BIG / 2))
                pieces.append(t.common(box))
            # joint pegs on each cut: peg on the lower tile, socket in the upper tile
            d = App.Vector(1, 0, 0) if axis == 0 else App.Vector(0, 1, 0)
            for k, c in enumerate(cuts):
                ob = _tbb(pieces[k])
                o0, o1 = (ob.YMin, ob.YMax) if axis == 0 else (ob.XMin, ob.XMax)
                placed = []
                for f in (0.25, 0.75, 0.5, 0.35, 0.65, 0.15, 0.85, 0.42, 0.58, 0.3, 0.7):
                    if len(placed) >= 2:
                        break
                    w = o0 + (o1 - o0) * f
                    if any(abs(w - w_) < 4 * pr for w_ in placed):
                        continue
                    cands_ = [(tb.ZMax - pr - 1.5, pr), (tb.ZMin + pr + 1.5, pr)]
                    try:   # the middle of the plastic straight below the joint line, with a peg that fits it
                        segs = ray_segments(t, (App.Vector(c - d.x * 2, w, tb.ZMax + 1) if axis == 0 else
                                                App.Vector(w, c - d.y * 2, tb.ZMax + 1)), Z * -1)
                        if segs:
                            lo_, hi_ = segs[0]
                            r_fit = min(pr, 0.5 * (hi_ - lo_) - pc - 0.6)
                            if r_fit >= 1.0:
                                cands_.insert(0, (tb.ZMax + 1 - 0.5 * (lo_ + hi_), r_fit))
                    except Exception:
                        pass
                    for z, r_ in cands_:
                        q = App.Vector(c, w, z) if axis == 0 else App.Vector(w, c, z)
                        # the whole peg must sit inside the plastic - on a thin template a peg centred
                        # too low pokes out of the underside into the part
                        ring = [q + v * (r_ + pc + 0.4) for v in (Z, Z * -1, App.Vector(-d.y, d.x, 0),
                                                                  App.Vector(d.y, -d.x, 0))]
                        if t.isInside(q - d * (pl + 0.5), 1e-4, False) and t.isInside(q + d * (pl + 0.5), 1e-4, False) \
                                and t.isInside(q, 1e-4, False) and all(t.isInside(x_, 1e-4, False) for x_ in ring) \
                                and all(t.isInside(x_ + d * (pl + 0.5), 1e-4, False) for x_ in ring):
                            pieces[k] = pieces[k].fuse(make_peg(r_, q - d * 0.5, d, pl + 0.5))
                            pieces[k + 1] = pieces[k + 1].cut(Part.makeCylinder(r_ + pc, pl + 0.6, q - d * 0.1, d))
                            placed.append(w)
                            break
            new.extend(pieces)
        tiles = new
    if len(tiles) > 1:
        warnings.append("INFO: bigger than the printer bed - printed as %d tiles that peg together "
                        "(glue the joints with CA or bolt them to a flat board)" % len(tiles))
    return tiles


def datum_high(p, frame, bb):
    """(datum on the high-X side of this jig, on the high-Y side) in the jig's own frame."""
    dp = p.get("DatumPoint")
    if dp is None:
        return False, False
    try:
        q = frame.multVec(dp)
    except Exception:
        return False, False
    return q.x > 0.5 * (bb.XMin + bb.XMax) + 1e-6, q.y > 0.5 * (bb.YMin + bb.YMax) + 1e-6


def sleeve_stop_high(bb, local_ops):
    """Is a sleeve's end stop on the high-X end (the holes are nearer that end)? Low-X otherwise."""
    if not local_ops:
        return False
    xs = [e.x for _, e, _ in local_ops]
    return (bb.XMax - max(xs)) < (min(xs) - bb.XMin) - 1e-6


def datum_shift(p, frame, bb, style, clr, boxlike):
    """How far to move a guide's cavity so the stock, pushed home as the setup sheet says, sits where the
    model has it: all the clearance then ends up on the far sides.
    Sleeve: against the end stop (or the datum end); a rectangular bar also against the notched side and
    down on the floor. Cap on a rectangular stock: into the notched corner (its plate still rests on the
    stock's top through the clearance gap the bores start from, so no move up or down).
    Round / angle / channel stock has no corner to push into - only a sleeve's end stop moves. Clamshell
    halves centre the stock, and locating pins set it themselves: no shift."""
    zero = App.Vector(0, 0, 0)
    if clr <= 1e-9 or style not in ("Sleeve", "Cap") or p.get("Pegs"):
        return zero
    dhx, dhy = datum_high(p, frame, bb)
    if style == "Sleeve":
        stop = p.get("EndStop", True)
        hi = p.get("_stop_hi", False)
        # pushed against the end stop (whichever end it's on), else against the datum end
        sx = (-clr if hi else clr) if stop else (-clr if dhx else clr)
        if not boxlike:
            return App.Vector(sx, 0, 0)
        return App.Vector(sx, -clr if dhy else clr, clr)
    if not boxlike:
        return zero
    return App.Vector(-clr if dhx else clr, -clr if dhy else clr, 0)


def datum_fill(p, frame, bb, style, clr, boxlike):
    """The pushes a plain cavity shift can't give: [(axis, side)] with axis 0/1/2 (the jig's own X/Y/Z) and side
    -1 / +1 (the datum wall is on the low / high side).
    An angle, a channel, a tube, a round bar or a plate that's already been sawn has no box to shift round, so the
    datum walls are filled in to touch the stock's own outermost face or side (a round bar's side is a line) and
    the cavity runs on by the clearance on the far side. Pins in holes the part already has set the position
    across themselves; along their own axis the part still slides, so that axis is pushed home too."""
    if clr <= 1e-9 or style not in ("Sleeve", "Cap"):
        return []
    dhx, dhy = datum_high(p, frame, bb)
    want = []
    if style == "Sleeve":
        want = [(1, 1 if dhy else -1), (2, -1)]
    else:
        want = [(0, 1 if dhx else -1), (1, 1 if dhy else -1)]
    pegs = p.get("Pegs") or []
    if pegs:
        dirs = [unit(frame.Rotation.multVec(pg["dir"])) for pg in pegs]
        axes = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))
        free = [k for k in range(3) if all(abs(d.dot(axes[k])) > 0.999 for d in dirs)]
        if style == "Sleeve" and 0 in free:
            want = [(0, 1 if p.get("_stop_hi", False) else -1)] + want
        return [w for w in want if w[0] in free]
    return [] if boxlike else want


def round_axis(stock, bb):
    """The jig-frame axis (0/1/2) a round stock (bar, tube, disc) turns about, and that axis' point - or None.
    Round = an outer cylinder whose diameter spans the stock's box across that axis."""
    ext = (bb.XLength, bb.YLength, bb.ZLength)
    for f in stock.Faces:
        sf = f.Surface
        if not isinstance(sf, Part.Cylinder):
            continue
        a = unit(sf.Axis)
        for k, e in enumerate((App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))):
            if abs(a.dot(e)) < 0.9999:
                continue
            others = [ext[j] for j in range(3) if j != k]
            if all(abs(o - 2 * sf.Radius) < 0.05 for o in others):
                return k, App.Vector(sf.Center.x, sf.Center.y, sf.Center.z)
    return None


def key_pin(ops, local_ops, stock, bb, style, p):
    """A round part can turn in its jig (round in a round pocket, or rolling along a sleeve's walls): with two or
    more holes off its axis, the angle between them is only held if something keys it. The first of those holes is
    drilled, then a drill shank the same size stays in it (through the jig's guide) while the rest are drilled.
    Returns the note, or None."""
    if style not in ("Sleeve", "Cap") or p.get("Pegs"):
        return None
    ra = round_axis(stock, bb)
    if ra is None:
        return None
    k, c = ra
    ax = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))[k]
    off = []
    for op, e, d in local_ops:
        if op.kind not in ("DRILL", "REAM", "TAP", "CBORE", "MILL"):
            continue
        r = (e - c) - ax * (e - c).dot(ax)
        if r.Length > 0.5 or abs(d.dot(ax)) < 0.999:       # off the axis, or square to it (a cross hole)
            off.append(op)
    if len({(round(o.entry.x, 2), round(o.entry.y, 2), round(o.entry.z, 2)) for o in off}) < 2:
        return None
    def later(o):          # a tap / ream / counterbore in the same hole after it: the pin would be in the way
        return any(x is not o and x.kind != o.kind and (x.entry - o.entry).Length < 0.05 for x in ops)
    cands = sorted((o for o in off if o.kind == "DRILL"), key=lambda o: (later(o), o.number))
    if not cands:
        return None
    first = cands[0]
    return ("key pin: the part is round and can turn in the jig - drill N%02d first, then leave a %s drill shank in "
            "it (through the jig) while you drill the rest: it holds the angle%s" % (
                first.number, first.drill_name, " (pull it out to finish that hole last)" if later(first) else ""))


def apply_fill(cav, fill, bb, clr, shifted=False):
    """Run the cavity on by the clearance on the far side of each push, then fill it in beyond the stock's own
    outermost point on the datum side - that wall touches the stock where the model has it. shifted: the cavity
    was already run on (smeared slice by slice in silhouette_sweep) - only the filling in is left."""
    if not fill or cav is None:
        return cav
    axes = (App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1))
    out = cav
    for k, side in ([] if shifted else fill):
        c2 = out.copy()
        c2.translate(axes[k] * (-side * clr))
        try:
            fu = out.fuse(c2)
            fu = tidy(fu)
            if fu.Solids:
                out = fu
        except Exception:
            pass
    cb = _tbb(out)
    lo = [bb.XMin, bb.YMin, bb.ZMin]
    hi = [bb.XMax, bb.YMax, bb.ZMax]
    for k, side in fill:
        # the filler: everything of the cavity beyond the stock's extreme on that side, within the stock's own
        # span on the other two axes (openings beyond the stock - the sleeve's ends, a cap's skirt - are kept)
        a = [cb.XMin - 1, cb.YMin - 1, cb.ZMin - 1]
        b = [cb.XMax + 1, cb.YMax + 1, cb.ZMax + 1]
        for j in range(3):
            if j == k:
                continue
            if j == 0 and k != 0:
                continue              # a sleeve's wall runs its whole length
            a[j], b[j] = lo[j] - clr - 0.01, hi[j] + clr + 0.01
        if side < 0:
            b[k] = lo[k]
        else:
            a[k] = hi[k]
        if b[k] - a[k] < 1e-6:
            continue
        box = Part.makeBox(b[0] - a[0], b[1] - a[1], b[2] - a[2], App.Vector(a[0], a[1], a[2]))
        try:
            cut = out.cut(box)
            if cut.Solids:
                out = cut
        except Exception:
            pass
    return out


def _has_freeform_faces(sh):
    """Any face a spline, offset or other free-form surface (not a plane, cylinder, cone, sphere or torus)."""
    names = ("Plane", "Cylinder", "Cone", "Sphere", "Toroid")
    try:
        return any(f.Surface.__class__.__name__.lstrip("_") not in names and not _flat(f) for f in sh.Faces)
    except Exception:
        return False


def _flat(f):
    """A face that is flat whatever its surface says (a loft's straight sides come back as splines): its 3D
    offset is exact planes - a truncated pyramid's Cap needs it (made from slices it rocked 2.8 deg)."""
    # its edges all in one plane, and its middle (centre of mass) on it too - a dome on a flat rim has its middle off
    try:
        pts = []
        for e in f.Edges:
            pts += e.discretize(12)
        if len(pts) < 3:
            return False
        a = pts[0]
        n = None
        for q in pts[1:]:
            for r in pts[2:]:
                c = (q - a).cross(r - a)
                if c.Length > 1e-6 * max(1.0, (q - a).Length * (r - a).Length):
                    n = c * (1.0 / c.Length)
                    break
            if n is not None:
                break
        if n is None:
            return False
        tol = 1e-5 * max(1.0, f.BoundBox.DiagonalLength)
        return all(abs((q - a).dot(n)) < tol for q in pts + [f.CenterOfMass])
    except Exception:
        return False


def parting_height(stock, bb, n=24):
    """Where a clamshell's halves meet: the height of the stock's widest section, like a mould's parting line -
    the top half lifts off everything above it and the bottom half drops off everything under it, so each reaches
    its whole side (split half way up a pyramid, the slopes under the split had no plastic on them). Sections the
    same size all the way (a box, a bar on its side): the middle. None if the sections can't be read."""
    lo, hi = bb.ZMin, bb.ZMax
    H = hi - lo
    if H < 1e-6:
        return None
    zs, areas = [], []
    for i in range(n + 1):
        z = lo + H * (0.01 + 0.98 * i / float(n))
        try:
            a = sum(f.Area for f in outer_faces(stock, z))
        except Exception:
            return None
        zs.append(z)
        areas.append(a)
    top = max(areas)
    if top <= 0:
        return None
    mid = 0.5 * (lo + hi)
    near = [z for z, a in zip(zs, areas) if a >= 0.98 * top]
    z = min(near, key=lambda q: abs(q - mid))
    edge = min(2.0, 0.1 * H)                 # a half keeps some side wall (and a level to print on)
    return max(lo + edge, min(hi - edge, z))


def build_one(stock_shape, ops, direction, p):
    warnings = []
    frame = setup_frame(direction, stock_shape)
    back = frame.inverse()
    stock = xform(stock_shape, frame)
    bb = _tbb(stock)
    H = bb.ZLength
    clr, wall, top = p["Clearance"], p["WallThickness"], p["TopThickness"]
    style = resolve_style(stock_shape, direction, p, ops)
    half_align = p.get("HalfAlignment", "Printed pegs")
    if style == "Clamshell" and p.get("PinDiameter", 0) > 0 and not half_align.startswith("None"):
        wall = max(wall, p["PinDiameter"] + 3.0)      # room for the alignment pegs / dowels
    if style == "Cap" and not has_flat_base(stock):
        warnings.append("The stock has no flat underside here, so it will rock on the drill press table. "
                        "Use the Sleeve or Clamshell jig style (they have a flat base).")
    thick_grown = False
    if p.get("GuideStyle", "Bosses").startswith("Thick"):
        t0 = top
        top = max([top, p["GuideLength"]] + [o.steel.length + LEDGE for o in ops if getattr(o, "steel", None)])
        thick_grown = top >= t0 + 4.0
    boxlike = is_boxlike(stock)
    smeared = False
    local_ops = [(op, frame.multVec(op.entry), unit(frame.Rotation.multVec(op.direction))) for op in ops]

    x0, y0 = bb.XMin - clr - wall, bb.YMin - clr - wall
    lx, ly = bb.XLength + 2 * (clr + wall), bb.YLength + 2 * (clr + wall)
    BIG = 10 * (lx + ly + H) + 100

    # ---- clamshell: where the halves split, how they're bolted, the gap that lets them grip
    zs = 0.5 * (bb.ZMin + bb.ZMax) + p.get("SplitOffset", 0.0)
    bolt = BOLTS.get(p.get("ClampBolts", "None"))
    split_gap = 0.0
    if style == "Clamshell":
        if abs(p.get("SplitOffset", 0.0)) < 1e-9 and p.get("AutoSplitHeight", True):
            zw = parting_height(stock, bb)
            if zw is not None and abs(zw - zs) > 0.05:
                warnings.append("INFO: the halves split at the part's widest (%.1f mm %s the middle), like a mould's "
                                "parting line - each half reaches all of its side" % (abs(zw - zs),
                                                                                    "above" if zw > zs else "below"))
                zs = zw
            bands = [(e.z - (0.5 * op.drill_d + p["HoleCompensation"] + 1.5),
                      e.z + (0.5 * op.drill_d + p["HoleCompensation"] + 1.5))
                     for op, e, d in local_ops if abs(d.z) < 0.5]
            if any(a < zs < b for a, b in bands):
                lo_, hi_ = bb.ZMin + 2.0, bb.ZMax - 2.0
                cands = sorted({lo_, hi_} | {a for a, _ in bands} | {b for _, b in bands}, key=lambda z: abs(z - zs))
                ok = [z for z in cands if lo_ - 1e-6 <= z <= hi_ + 1e-6 and not any(a < z < b for a, b in bands)]
                if ok:
                    warnings.append("INFO: split moved %.1f mm off centre so it doesn't run through the side guides"
                                    % (ok[0] - zs))
                    zs = ok[0]
                else:
                    warnings.append("INFO: the split runs through a side guide - bolt the halves tight so the "
                                    "two half-bores line up")
        split_gap = p.get("ClampGap", 0.0)
        if split_gap <= 1e-6 and bolt:
            split_gap = 2 * clr + 0.3        # the halves close on the stock before they close on each other

    def region(zlo, zhi):
        return Part.makeBox(BIG, BIG, zhi - zlo, App.Vector(x0 - BIG / 2, y0 - BIG / 2, zlo))

    # a free-form part (lofted, swept, splines): its 3D offset is thrown away below anyway (not analytic) - and
    # making it took a bent rod's build 24 s in the real FreeCAD. Not then.
    freeform = not is_boxlike(stock) and not analytic(stock) and _has_freeform_faces(stock)
    cav3d, w = (None, "") if freeform else grow(stock, clr)
    if w and style != "Sleeve":           # a sleeve's cavity is made from sections instead
        warnings.append(w)
    # a grown bar with a flat has spline blends along the flat's edges: cutting with that fails in OCC (the bar is
    # left solid inside the jig). Then the cavity is the slices grown in 2D, each raised by the clearance too.
    lift = 0.0
    if not is_boxlike(stock) and not analytic(cav3d):
        cav3d, lift = None, clr

    # ---- body + cavity per piece: list of (body, cavity, region)
    pieces = []
    if style == "Cap":
        if p["CoverDepth"] > 0:
            z0 = bb.ZMax - p["CoverDepth"]
        else:
            z0 = bb.ZMax - 0.6 * H
            if local_ops:
                z0 = min(z0, min(e.z for _, e, _ in local_ops) - 0.6 * H)
        z0 = max(z0, bb.ZMin)
        z1 = bb.ZMax + clr + top
        if boxlike:
            body = Part.makeBox(lx, ly, z1 - z0, App.Vector(x0, y0, z0))
            cavity = cav3d
        else:
            # the datum pushes (datum_fill) smeared into each slice in 2D: fusing the whole cavity with a shifted
            # copy of itself (apply_fill) took most of a big organic part's build. Pegs change the pushes: not then.
            smear = []
            if cav3d is None and not p.get("Pegs"):
                axes_ = (App.Vector(1, 0, 0), App.Vector(0, 1, 0))
                smear = [axes_[k] * (-side * clr) for k, side in datum_fill(p, frame, bb, style, clr, boxlike)
                         if k < 2]
            sw = silhouette_sweep(stock, z0, bb.ZMax, +1, clr, lift, smear=smear)
            if smear:
                smeared = True
            cavity = safe_fuse([cav3d, sw]) if cav3d is not None else sw
            outer, w2 = (None, "free-form") if freeform else grow(stock, clr + top)
            if w2 or not analytic(outer):        # a 2D offset per slice: same outside, no spline blends to slice
                outer = silhouette_sweep(stock, z0, bb.ZMax, +1, clr + top, clr + top, coarse=True)
            else:
                sw2 = silhouette_sweep(outer, z0, _tbb(outer).ZMax, +1, 0.0, reach_next=False)
                outer = safe_fuse([outer, sw2])
            # the plate above the stock is solid right across: growing a pocketed stock leaves a
            # dent in the top where the pocket didn't quite close up (thin fins round the guides)
            try:
                ztop = _tbb(outer).ZMax
                lids = []
                for w_ in outer.slice(Z, bb.ZMax + 1e-3):
                    # only closed wires and good faces: extruding a face made from an open or broken slice wire
                    # crashed OCC itself (a segfault - nothing to catch)
                    try:
                        if not w_.isClosed():
                            continue
                        f_ = Part.Face(w_)
                        if f_.isValid() and f_.Area > 1e-6:
                            lids.append(f_)
                    except Exception:
                        pass
                lids = sorted(lids, key=lambda f_: -f_.Area)[:1]
                if lids and ztop > bb.ZMax + 1e-3:
                    outer = safe_fuse([outer] + [f_.extrude(App.Vector(0, 0, ztop - bb.ZMax - 1e-3)) for f_ in lids])
            except Exception:
                pass
            body = outer.common(region(z0, bb.ZMax + BIG))
        # trim a long cap back to the area with holes: it still sits on the datum end and both
        # sides, but a sheet part with holes at one end no longer needs a full-length (tiled) jig
        if p.get("TrimToHoles", True) and local_ops:
            m = max(0.5 * op.drill_d for op, _, _ in local_ops) + p.get("BossWall", 3.0) + wall + 8.0
            pts = [e for _, e, _ in local_ops]
            for pg in p.get("Pegs", []) or []:          # keep the locating pegs' holes under the jig
                try:
                    pts.append(frame.multVec(pg["entry"]))
                except Exception:
                    pass
            xe = max(q_.x for q_ in pts) + m
            ye = max(q_.y for q_ in pts) + m
            hx, hy = x0 + lx, y0 + ly

            def _clear_end(c_, axis):
                # a trim line just past the end of the stock's cavity would leave a skin of an end
                # wall (a stock stepped by an earlier saw cut): move it out to a full wall
                try:
                    if axis == 0:
                        probe = Part.makeBox(c_ - x0 + 1, BIG, BIG, App.Vector(x0 - 1, y0 - BIG / 2, z0 - BIG / 2))
                        e_ = _tbb(cavity.common(probe)).XMax
                    else:
                        probe = Part.makeBox(BIG, c_ - y0 + 1, BIG, App.Vector(x0 - BIG / 2, y0 - 1, z0 - BIG / 2))
                        e_ = _tbb(cavity.common(probe)).YMax
                except Exception:
                    return c_
                if e_ < c_ - 1e-6 and c_ - e_ < wall:
                    return e_ + wall
                return c_
            xe = _clear_end(xe, 0)
            ye = _clear_end(ye, 1)
            dhx, dhy = datum_high(p, frame, bb)       # never trim away the datum end
            xc = xe if hx - xe >= 20.0 and not dhx else None
            yc = ye if hy - ye >= 20.0 and (ye - y0) >= 0.6 * (hy - y0) and not dhy else None
            if xc is not None or yc is not None:
                keep = Part.makeBox((xc if xc is not None else hx + 1) - (x0 - 1),
                                    (yc if yc is not None else hy + 1) - (y0 - 1), BIG,
                                    App.Vector(x0 - 1, y0 - 1, z0 - BIG / 2))
                v0 = body.Volume
                body = body.common(keep)
                warnings.append("INFO: trimmed to the holes - %.0f%% less plastic; it locates on the datum end "
                                "and the sides (TrimToHoles off for a full-length jig)" % (100 * (1 - body.Volume / v0)))
        if p.get("DatumEdgesOnly"):
            # the blank's two far edges were cut by hand: locate only on the two factory (datum) edges -
            # take away the walls on the other two sides (the top plate still covers the holes)
            dhx, dhy = datum_high(p, frame, bb)
            cut_x = Part.makeBox(BIG, BIG, BIG, App.Vector(bb.XMin + clr - BIG, y0 - BIG / 2, z0 - BIG / 2)) if dhx \
                else Part.makeBox(BIG, BIG, BIG, App.Vector(bb.XMax - clr, y0 - BIG / 2, z0 - BIG / 2))
            cut_y = Part.makeBox(BIG, BIG, BIG, App.Vector(x0 - BIG / 2, bb.YMin + clr - BIG, z0 - BIG / 2)) if dhy \
                else Part.makeBox(BIG, BIG, BIG, App.Vector(x0 - BIG / 2, bb.YMax - clr, z0 - BIG / 2))
            wall_cut = cut_x.fuse(cut_y).common(region(z0 - BIG, bb.ZMax))      # below the top plate only
            try:
                body = body.cut(wall_cut)
                sols = [x_ for x_ in body.Solids if x_.Volume > 1.0]
                body = max(sols, key=lambda x_: x_.Volume) if len(sols) > 1 else body
                warnings.append("INFO: locates on the two datum (factory) edges only - push the blank into the "
                                "corner of the jig, then clamp")
            except Exception:
                pass
        pieces.append([body, cavity, region(z0 - BIG, z1 + BIG)])
    elif style == "Sleeve":
        # a tunnel the bar slides through (along X), flat on the bottom, optional end stop - at the end nearer
        # the holes (a hex bit goes in shank first, its tip stays out)
        xs0, xs1 = bb.XMin, bb.XMax
        margin = max(p.get("SleeveMargin", 15.0), wall)
        if local_ops:
            jx0 = max(xs0 - clr, min(e.x for _, e, _ in local_ops) - margin)
            jx1 = min(xs1 + clr, max(e.x for _, e, _ in local_ops) + margin)
        else:
            jx0, jx1 = xs0 - clr, xs1 + clr
        stop = p.get("EndStop", True)
        stop_hi = sleeve_stop_high(bb, local_ops)
        if stop and stop_hi:
            jx1 = xs1 + clr + wall
        elif stop:
            jx0 = xs0 - clr - wall
        za, zb = bb.ZMin - clr - wall, bb.ZMax + clr + top
        body = Part.makeBox(jx1 - jx0, ly, zb - za, App.Vector(jx0, y0, za))
        prof = []
        # the tunnel's shape: the bar's sections over the stretch the sleeve covers (not past it - a bigger
        # part further along would only make it loose)
        cx0, cx1 = max(xs0, jx0), min(xs1, jx1)
        for i in range(13):
            prof += _section(stock, cx0 + (cx1 - cx0) * (0.02 + 0.96 * i / 12.0))
        if prof:
            sec = fuse2d(prof)
            try:
                sec = offset2d(sec, clr, 2)
            except Exception:
                pass
            if stop and stop_hi:
                xa, xb = jx0 - 1.0, xs1 + clr
            elif stop:
                xa, xb = xs0 - clr, jx1 + 1.0
            else:
                xa, xb = jx0 - 1.0, jx1 + 1.0
            sec = sec.copy()
            sec.translate(App.Vector(xa, 0, 0))
            cavity = extrude(sec, App.Vector(xb - xa, 0, 0))
        else:
            warnings.append("Could not read the stock's cross-section - sleeve made from the stock shape.")
            cavity = cav3d if cav3d is not None else grow(stock, clr)[0]
        pieces.append([body, cavity, region(za - BIG, zb + BIG)])
    else:
        za, zb = bb.ZMin - clr - top, bb.ZMax + clr + top
        body = Part.makeBox(lx, ly, zb - za, App.Vector(x0, y0, za))
        r_up, r_dn = region(zs + split_gap / 2, zb + BIG), region(za - BIG, zs - split_gap / 2)
        if boxlike:
            cav_up = cav_dn = cav3d
        else:
            s_up = silhouette_sweep(stock, zs, bb.ZMax, +1, clr, lift)
            s_dn = silhouette_sweep(stock, bb.ZMin, zs, -1, clr, lift)
            cav_up = safe_fuse([cav3d, s_up]) if cav3d is not None else s_up
            cav_dn = safe_fuse([cav3d, s_dn]) if cav3d is not None else s_dn
        pieces.append([body.common(r_up), cav_up, r_up])
        pieces.append([body.common(r_dn), cav_dn, r_dn])

    # The sheet says to push the stock into the end stop / notched corner before clamping. A cavity
    # grown evenly round the stock would then leave every guide bore off by the clearance (it is
    # only right for a stock floating dead centre), so move the cavity: the datum walls touch the
    # stock where the model has it and all the clearance ends up on the far sides.
    # only the pegs that will really be under this jig count (a peg candidate off the jig doesn't locate it)
    used = []
    for pg in p.get("Pegs", []) or []:
        try:
            e_, d_ = frame.multVec(pg["entry"]), unit(frame.Rotation.multVec(pg["dir"]))
            if any(first_segment(b_, e_, d_, clr + 2.0) is not None for b_, _, _ in pieces):
                used.append(pg)
        except Exception:
            used.append(pg)
    p_loc = dict(p, Pegs=used, _stop_hi=(style == "Sleeve" and p.get("EndStop", True)
                                         and sleeve_stop_high(bb, local_ops)))
    shift = datum_shift(p_loc, frame, bb, style, clr, boxlike)
    if shift.Length > 1e-9:
        for pc_ in pieces:
            c_ = pc_[1].copy()
            c_.translate(shift)
            pc_[1] = c_
    fill = datum_fill(p_loc, frame, bb, style, clr, boxlike)
    if fill:
        for pc_ in pieces:
            pc_[1] = apply_fill(pc_[1], fill, bb, clr, shifted=smeared)
    if style == "Sleeve" and bb.YLength + 2 * clr > ROOF_BRIDGE:
        # printed standing (its guide holes upright), the roof over the bar is a bridge: give it room to sag
        for pc_ in pieces:
            c2 = pc_[1].copy()
            c2.translate(App.Vector(0, 0, ROOF_SAG))
            try:
                fu = pc_[1].fuse(c2)
                if fu.Solids:
                    pc_[1] = tidy(fu)
            except Exception:
                pass

    shell = cut_each(pieces[0][0], pieces[0][1])
    for b_, c_, _ in pieces[1:]:
        shell = shell.fuse(cut_each(b_, c_))
    if style == "Cap" and not boxlike and len(pieces) == 1 and \
            len([x_ for x_ in shell.Solids if x_.Volume > 1.0]) > 1:
        # the cap that follows the stock's shape came apart (its walls cut off the plate round a step or a boss):
        # a plain box round the same area instead - more plastic, but one piece
        b0 = _tbb(pieces[0][0])
        boxb = Part.makeBox(b0.XLength, b0.YLength, b0.ZLength, App.Vector(b0.XMin, b0.YMin, b0.ZMin))
        if p.get("DatumEdgesOnly"):
            dhx, dhy = datum_high(p, frame, bb)
            cut_x = Part.makeBox(BIG, BIG, BIG, App.Vector(bb.XMin + clr - BIG, b0.YMin - BIG / 2, b0.ZMin - BIG / 2)) \
                if dhx else Part.makeBox(BIG, BIG, BIG, App.Vector(bb.XMax - clr, b0.YMin - BIG / 2, b0.ZMin - BIG / 2))
            cut_y = Part.makeBox(BIG, BIG, BIG, App.Vector(b0.XMin - BIG / 2, bb.YMin + clr - BIG, b0.ZMin - BIG / 2)) \
                if dhy else Part.makeBox(BIG, BIG, BIG, App.Vector(b0.XMin - BIG / 2, bb.YMax - clr, b0.ZMin - BIG / 2))
            try:
                boxb = boxb.cut(cut_x.fuse(cut_y).common(region(b0.ZMin - BIG, bb.ZMax)))
            except Exception:
                pass
        try:
            sh2 = cut_each(boxb, pieces[0][1])
            if len([x_ for x_ in sh2.Solids if x_.Volume > 1.0]) == 1:
                pieces[0][0], shell = boxb, sh2
        except Exception:
            pass

    bosses, bores, bore_info = [], [], []
    for op, e, d in local_ops:
        seg = first_segment(shell, e, d, clr + 2.0)
        if seg is None:
            warnings.append("N%02d (Ø%.2f) is outside the jig body - not guided. "
                            "Increase CoverDepth or use another setup." % (op.number, op.drill_d))
            continue
        lo, hi = seg
        stick = max(p["MinStickout"], p["GuideLength"] - (hi - lo))
        steel = getattr(op, "steel", None)
        if steel is not None:                   # the whole bushing sits in plastic, its top flush with the boss
            stick = max(stick, steel.length + LEDGE - (hi - lo))
        r_bore = _bore_r(op, p)
        r_boss = r_bore + p["BossWall"]
        # a tilted guide: measured along its axis, but the jig's top (flat, square to the setup) is higher on the
        # uphill side by radius x tan(tilt) - the boss came out buried there and the bore stopped short, leaving a
        # crescent of plastic across the drill's path (2.8 mm3 at 45 deg). Both run on that much further, each end.
        tilt = math.sqrt(max(0.0, 1.0 - d.z * d.z)) / max(abs(d.z), 0.3)
        up_b, up_s = r_bore * tilt, r_boss * tilt
        if stick > 1e-3:
            bosses.append(Part.makeCylinder(r_boss, hi + up_s + stick - lo, e + d * lo, d))
        # a guide right at the edge of the jig (a hole near the end of the stock) still gets a full
        # wall round it: a pad through the plate's thickness, never down into the stock
        if hi - lo > 1e-3:
            bosses.append(Part.makeCylinder(r_bore + max(p.get("MinGuideWall", 1.2), 1.6), hi - lo, e + d * lo, d))
        if steel is not None:
            # the bushing presses in from the top, flush, and sits on a printed ledge so drilling can't push it
            # through; below it the hole only has to clear the tool
            top = hi + up_s + stick
            seat = top - steel.length
            r_seat = 0.5 * steel.bore + p["HoleCompensation"] + 0.3
            bores.append(Part.makeCylinder(r_seat, seat + 2.01 + up_b, e - d * (2.0 + up_b), d))
            bores.append(Part.makeCylinder(r_bore, steel.length + 3.0, e + d * seat, d))
            # the ledge is a cone, not a flat ring: the jig prints top-down, so a flat ledge would hang in mid-air
            # over the bushing hole; a cone steeper than 45 deg prints without support and still stops the bushing
            h = 1.15 * (r_bore - r_seat)
            if h > 0.05:
                bores.append(Part.makeCone(r_seat, r_bore, h + 0.01, e + d * (seat - h), d))
        else:
            bores.append(Part.makeCylinder(r_bore, hi + up_s + stick + 3.0 + up_b, e - d * (2.0 + up_b), d))
        bore_info.append((op, e, d, r_bore))

    # guide walls between neighbouring holes
    for i in range(len(bore_info)):
        for j in range(i + 1, len(bore_info)):
            oi, ei, di, ri = bore_info[i]
            oj, ej, dj, rj = bore_info[j]
            if abs(di.dot(dj)) < 0.98 or (dj - di).Length < 1e-6 and \
                    ((ej - ei) - di * (ej - ei).dot(di)).Length < 1e-3:
                continue
            v = ej - ei
            v = v - di * v.dot(di)
            gap = v.Length - ri - rj
            if gap < p.get("MinGuideWall", 1.2):
                warnings.append("N%02d and N%02d: only %.2f mm of plastic between the guide holes "
                                "(use BushingOD, bigger ChainWeb, or split the holes over two setups)."
                                % (oi.number, oj.number, max(gap, 0.0)))

    # clamp tabs: slotted flanges to bolt / clamp the jig to the drill press table.
    # Cap / Clamshell: on the X ends at the top.  Sleeve: along the Y sides at table level
    # (the bar slides through the X ends).
    extras = []
    bbj = _tbb(pieces[0][0])
    if p.get("ClampTabs"):
        tt = max(4.0, min(top, 8.0))
        tl, sw = 28.0, p.get("ClampSlot", 7.0)

        def tab_x(sgn, zlo, tw):
            yc = 0.5 * (bbj.YMin + bbj.YMax)
            xa = bbj.XMin - tl if sgn < 0 else bbj.XMax
            tab = Part.makeBox(tl + 2.0, tw, tt, App.Vector(xa - (0 if sgn < 0 else 2.0), yc - tw / 2, zlo))
            sx = xa + 0.5 * tl
            slot = Part.makeBox(tl * 0.45, sw, tt + 2, App.Vector(sx - tl * 0.225, yc - sw / 2, zlo - 1))
            slot = slot.fuse([Part.makeCylinder(sw / 2, tt + 2, App.Vector(sx + q, yc, zlo - 1))
                              for q in (-tl * 0.225, tl * 0.225)])
            return tab, slot

        def tab_y(sgn, zlo, tw):
            xc = 0.5 * (bbj.XMin + bbj.XMax)
            ya = bbj.YMin - tl if sgn < 0 else bbj.YMax
            tab = Part.makeBox(tw, tl + 2.0, tt, App.Vector(xc - tw / 2, ya - (0 if sgn < 0 else 2.0), zlo))
            sy = ya + 0.5 * tl
            slot = Part.makeBox(sw, tl * 0.45, tt + 2, App.Vector(xc - sw / 2, sy - tl * 0.225, zlo - 1))
            slot = slot.fuse([Part.makeCylinder(sw / 2, tt + 2, App.Vector(xc, sy + q, zlo - 1))
                              for q in (-tl * 0.225, tl * 0.225)])
            return tab, slot

        for sgn in (-1, 1):
            if style == "Sleeve":
                extras.append(tab_y(sgn, bbj.ZMin, min(30.0, bbj.XLength)))
            else:
                extras.append(tab_x(sgn, bbj.ZMax - tt, min(25.0, bbj.YLength)))

    # datum notch on the corner that matches X0 Y0 on the setup sheet
    notch = None
    if p.get("DatumNotch", True):
        sz = 1.2 * wall
        dhx, dhy = datum_high(p, frame, bb)
        nx = bbj.XMax if dhx else bbj.XMin
        ny = bbj.YMax if dhy else bbj.YMin
        ex = 1.0 if dhx else -1.0          # outward from the jig at that corner
        ey = 1.0 if dhy else -1.0
        tri = Part.makePolygon([App.Vector(nx + ex, ny + ey, 0), App.Vector(nx - ex * sz, ny + ey, 0),
                                App.Vector(nx + ex, ny - ey * sz, 0), App.Vector(nx + ex, ny + ey, 0)])
        zlo = min(_tbb(b_).ZMin for b_, _, _ in pieces) - 1
        zhi = max(_tbb(b_).ZMax for b_, _, _ in pieces) + 1
        f = Part.Face(tri)
        f.translate(App.Vector(0, 0, zlo))
        notch = extrude(f, App.Vector(0, 0, zhi - zlo))

    # ---- clamshell halves: printed pegs + sockets, or through holes for dowels / bolts
    pins, half_pegs, sockets = [], [], []
    if style == "Clamshell" and p.get("PinDiameter", 0) > 0 and not half_align.startswith("None"):
        pd = p["PinDiameter"]
        pl = p.get("PegLength", 6.0)
        pc = p.get("PegClearance", 0.15)
        for k, (px, py) in enumerate([(px, py) for px in (x0 + 0.5 * wall, x0 + lx - 0.5 * wall)
                                      for py in (y0 + 0.5 * wall, y0 + ly - 0.5 * wall)]):
            if k == 0 and p.get("KeyedHalves", True):
                px += max(3.0, pd)       # one peg off-pattern: the halves only go together one way
            c = App.Vector(px, py, zs)
            if half_align.startswith("Printed"):
                half_pegs.append(make_peg(0.5 * pd, c - Z * (1.0 + split_gap / 2), Z, pl + 1.0 + split_gap / 2))
                sockets.append(Part.makeCylinder(0.5 * pd + pc, pl + 0.6, c - Z * 0.1, Z))
            else:
                pins.append(Part.makeCylinder(0.5 * pd, BIG, App.Vector(px, py, bb.ZMin - BIG / 2)))

    # ---- clamshell bolts: lugs on the long sides, clearance hole, hex nut trap underneath
    lugs, lug_holes, nut_traps, shell_cuts = [], [], [], []
    if style == "Clamshell" and bolt:
        d_cl, s_nut, h_nut = bolt
        zlo_, zhi_ = bb.ZMin - clr - top, bb.ZMax + clr + top
        lw, lo = s_nut + 8.0, s_nut + 6.0
        n = int(p.get("BoltCount", 0)) or (2 if lx <= 140 else 3)
        side_x = [(e.x, 0.5 * op.drill_d + p["BossWall"] + 1.0) for op, e, d in local_ops if abs(d.y) > 0.5]
        for k in range(n):
            xc = x0 + lx * (k + 0.5) / n
            for shift in (0.0, lw, -lw, 2 * lw, -2 * lw):     # keep lugs clear of guides from the long sides
                if not any(abs(xc + shift - ex) < lw / 2 + r for ex, r in side_x):
                    xc += shift
                    break
            for yc, ya in ((y0 - lo / 2, y0 - lo), (y0 + ly + lo / 2, y0 + ly - 1.0)):
                lugs.append(Part.makeBox(lw, lo + 1.0, zhi_ - zlo_, App.Vector(xc - lw / 2, ya, zlo_)))
                lug_holes.append(Part.makeCylinder(d_cl / 2, zhi_ - zlo_ + 2, App.Vector(xc, yc, zlo_ - 1)))
                R = (s_nut + 0.3) / math.sqrt(3.0)
                hexw = Part.makePolygon([App.Vector(xc + R * math.cos(math.radians(30 + 60 * i)),
                                                    yc + R * math.sin(math.radians(30 + 60 * i)), zlo_ - 1)
                                         for i in range(7)])
                nut_traps.append(extrude(Part.Face(hexw), App.Vector(0, 0, h_nut + 1.0)))
        total = (zhi_ - zlo_) - split_gap
        need = total - h_nut + 0.8 * d_cl * 1.0 + 1.0
        length = next((L for L in BOLT_LENGTHS if L >= need), None)
        warnings.append("INFO: hardware: %d x %s bolts %s + nuts (nut goes in the hex pocket under the bottom half)"
                        % (2 * n, p.get("ClampBolts"), ("%d mm long" % length) if length else
                           "%.0f mm long or more (use threaded rod)" % need))
    if style == "Clamshell" and p.get("PrySlots", True):
        dep = min(2.5, 0.5 * wall)
        for xa in (x0 - 1.0, x0 + lx - dep):
            shell_cuts.append(Part.makeBox(dep + 1.0, 10.0, 3.0 + split_gap,
                                           App.Vector(xa, y0 + ly / 2 - 5.0, zs - 1.5 - split_gap / 2)))

    # ---- drill exit holes: a through drill breaks out into whatever plastic is under the stock
    reliefs = []
    if p.get("ExitHoles", True):
        for op, e, d in local_ops:
            if getattr(op, "through", False) and op.kind in ("DRILL", "CHAIN"):
                exit_ = e - d * op.depth
                r = 0.5 * op.drill_d + p["HoleCompensation"] + 1.0
                reliefs.append(Part.makeCylinder(r, BIG, exit_ + d * 0.3, d * -1))
    # ---- the drill's whole path inside the part (e.g. across the inside of a channel to its far
    # flange) must be clear too - jig plastic that fills a hollow would be in the way
    # (and on past the hole's depth by the drill's point, 0.6 x its radius for 118 deg, + 0.5 mm: a channel's cross
    # hole drilled half way from each side left the drill's tip in the plug that fills the channel)
    for op, e, d in local_ops:
        if op.kind in ("DRILL", "CHAIN", "TAP", "REAM") and op.depth > 0.5:
            r = 0.5 * op.drill_d + p["HoleCompensation"] + 0.5
            tip = 0.3 * op.drill_d + 0.5
            reliefs.append(Part.makeCylinder(r, op.depth + tip + 0.1, e - d * (op.depth + tip), d))

    # ---- locating pegs into holes the part already has (or got in an earlier setup)
    loc_pegs, loc_bores, peg_notes = [], [], []
    for k, pg in enumerate(p.get("Pegs", [])):
        e = frame.multVec(pg["entry"])
        d = unit(frame.Rotation.multVec(pg["dir"]))
        seg = first_segment(shell, e, d, clr + 2.0)
        if seg is None:
            if pg.get("auto") and not pg.get("optional"):
                warnings.append("INFO: peg %d (%s) isn't under this jig, so it isn't used" % (k + 1, pg["label"]))
            elif not pg.get("optional"):
                warnings.append("Peg %d (%s) is not under the jig - skipped." % (k + 1, pg["label"]))
            continue
        lo, hi = seg
        printed = p.get("PegStyle", "Loose").startswith("Printed")
        if style == "Sleeve":
            printed = False      # a fixed peg would stop the bar sliding in
        elif style == "Clamshell":
            printed = printed and abs(d.z) > 0.9995
        else:
            printed = printed and d.z > 0.9995
        if printed:
            skip = pg.get("skip", 0.0)          # down through a counterbore first, then L into the hole itself
            L = max(1.5, min(p.get("PegLength", 6.0), pg["depth"] - skip - 0.5))
            r = pg["radius"] - p.get("PegClearance", 0.15)
            loc_pegs.append((make_peg(r, e + d * (lo + 0.5), -d, lo + 0.5 + skip + L), d))
            peg_notes.append("printed peg into %s" % pg["label"])
        else:
            r = pg["radius"] + p.get("HoleCompensation", 0.1)
            loc_bores.append(Part.makeCylinder(r, hi + 4.0, e - d * 2.0, d))
            peg_notes.append("loose pin into %s - push a %s drill shank or dowel through the jig"
                             % (pg["label"], pg.get("pin_name", "%.2f mm" % (2 * pg["radius"]))))

    # ---- engraved labels: drill size beside each guide, setup tag by the datum corner
    texts = []
    if p.get("Engrave", True):
        font = find_font()
        if font is None:
            warnings.append("No font found for engraving - labels skipped.")
        else:
            hgt = p.get("LabelHeight", 3.5)
            circles = [(e, r) for _, e, d, r in bore_info] + [(frame.multVec(pg["entry"]), pg["radius"])
                                                               for pg in p.get("Pegs", [])]
            boss = p["BossWall"] if p.get("GuideStyle", "").startswith("Bosses") else 0.0
            circles = [(c, r + boss) for c, r in circles]
            for op, e, d, r in bore_info:
                if op.kind in ("CHAIN", "CLEAR") or d.z < 0.999:
                    continue
                t = short_drill(op.drill_name)
                texts.append((t, e, r + boss + 0.8, hgt, circles))
            tag = p.get("SetupTag", "")
            if tag:
                texts.append((tag, App.Vector(bbj.XMin + 1.2 * wall + 2.0, bbj.YMin + 1.2 * wall + 2.0, 0),
                              0.0, hgt * 1.3, circles))

    out, names = [], []
    for i, (b_, c_, reg) in enumerate(pieces):
        j = b_
        if lugs:
            j = j.fuse([lg.common(reg) for lg in lugs])
        mine = [bs.common(reg) for bs in bosses] if len(pieces) > 1 else bosses
        mine = [m for m in mine if m.Volume > 1e-6]
        if mine:
            j = j.fuse(mine)
        if i == 0 and extras:
            # tabs only on the top/only piece, and only if they touch it
            for tab, slot in extras:
                if tab.common(j).Volume > 1e-3:
                    j = j.fuse(tab).cut(slot)
                else:
                    warnings.append("Clamp tab skipped - nothing to attach it to on this side.")
        j = cut_each(j, c_)
        if i == 0 and len(pieces) == 1 and style == "Cap" and thick_grown and boxlike and p.get("Hollow", True):
            j = _hollow(j, bb, clr, top, bore_info, loc_bores, p, warnings,
                        pegs=[pg for pg, d_ in loc_pegs if d_.z > 0])
        # locating pegs: on the piece whose side they come from
        for peg, d in loc_pegs:
            if len(pieces) == 1 or (i == 0) == (d.z > 0):
                n0 = len(j.Solids)
                jf = j.fuse(peg)
                if len(jf.Solids) > n0:
                    # nothing for it to hang from: a loose printed pin locates nothing - leave it off and say so
                    warnings.append("A printed locating peg had no plastic to hang from, so it was left off - "
                                    "use a loose pin (Peg style) or a thicker jig there.")
                else:
                    j = jf
        if half_pegs and i == 1:
            j = j.fuse(half_pegs)
        if sockets and i == 0:
            j = j.cut(sockets)
        if notch is not None:
            j = j.cut(notch)
        if bores:
            j = j.cut(bores)
        if loc_bores:
            j = j.cut(loc_bores)
        if pins:
            j = j.cut(pins)
        if lug_holes:
            j = j.cut(lug_holes)
        if nut_traps and i == len(pieces) - 1:
            j = j.cut(nut_traps)
        if shell_cuts:
            j = j.cut(shell_cuts)
        if reliefs:
            # only where the drill comes OUT - never through the guide it goes in by
            j = j.cut(reliefs)
        if texts and i == 0:
            j = engrave(j, texts, font, p.get("EngraveDepth", 0.6), warnings)
        j = repaired(tidy(j))
        bores_xy = [(e, r) for _, e, _, r in bore_info] + [(frame.multVec(pg["entry"]), pg["radius"])
                                                          for pg in p.get("Pegs", [])]
        tiles = split_for_bed(j, bores_xy, p, warnings)
        base = ("top" if i == 0 else "bottom") if len(pieces) > 1 else ""
        for ti, t in enumerate(tiles):
            if len(pieces) > 1:
                ex = p["ExplodeDistance"]
                t.translate(App.Vector(0, 0, ex if i == 0 else -ex))
            if len(tiles) > 1:
                # tiles stay where they go on the part (shifting them apart to show the joints put a lip
                # inside the stock on screen); the seams and the 1/3, 2/3 labels show the joints
                if p.get("Engrave", True) and font_ok():
                    t = tile_label(t, "%d/%d" % (ti + 1, len(tiles)), p, warnings)
            out.append(xform(t, back))
            names.append("_".join(x for x in (base, ("tile%d" % (ti + 1)) if len(tiles) > 1 else "") if x))
    p["_names"] = names
    shape = Part.makeCompound(out) if len(out) > 1 else out[0]
    kp = key_pin(ops, local_ops, stock, bb, style, p)
    if kp:
        peg_notes.append(kp)
    for n in peg_notes:
        warnings.append("INFO: " + n)
    return shape, out, warnings


def repaired(sh):
    """A broken solid fixed, if the fix keeps its volume: a lying cone's contoured halves came out "unorientable"
    (faces wound the wrong way) in the real FreeCAD - a valid shape again after Shape.fix, same surface."""
    try:
        if sh.isValid():
            return sh
        out = []
        for so in sh.Solids or [sh]:
            if so.isValid():
                out.append(so)
                continue
            f = so.copy()
            f.fix(1e-4, 1e-4, 1e-3)
            # (area, not volume: a solid with faces the wrong way round has no sensible volume)
            ok = f.isValid() and f.Volume > 0 and abs(f.Area - so.Area) <= 1e-3 * max(so.Area, 1e-6)
            out.append(f if ok else so)
        r = out[0] if len(out) == 1 else Part.makeCompound(out)
        return r if r.isValid() else sh
    except Exception:
        return sh


SKIN = 3.0          # a hollowed thick plate keeps this much solid on top (the face that prints on the bed)
RIB = 2.4           # ribs between the hollows (6 lines of a 0.4 mm nozzle)
RIB_PITCH = 30.0


def _hollow(j, bb, clr, top, bore_info, loc_bores, p, warnings, pegs=()):
    """A thick plate only needs to be thick round its guides: hollow it from the stock side, leaving a solid skin
    on top (the face it prints on - so it still prints flat with no supports), a rim where it sits on the stock's
    edges, a pad round every guide and pin, and ribs to keep it stiff. Saves most of the plastic."""
    zl = bb.ZMax + clr - 0.01
    zh = bb.ZMax + clr + top - SKIN
    rim = 3.0
    x0, x1, y0, y1 = bb.XMin + rim, bb.XMax - rim, bb.YMin + rim, bb.YMax - rim
    if zh - zl < 3.0 or x1 - x0 < 12.0 or y1 - y0 < 12.0:
        return j
    try:
        hol = Part.makeBox(x1 - x0, y1 - y0, zh - zl, App.Vector(x0, y0, zl))
        keep = []
        for op, e, d, r in bore_info:
            keep.append(Part.makeCylinder(r + p.get("BossWall", 3.0) + 1.0, top + 20.0,
                                          App.Vector(e.x, e.y, zl - 10.0)))
        for b in loc_bores:
            c = _tbb(b).Center
            keep.append(Part.makeCylinder(0.5 * _tbb(b).XLength + 3.0, top + 20.0, App.Vector(c.x, c.y, zl - 10.0)))
        for pg in pegs:                 # a printed peg hangs from the skin: keep a solid pad above it
            c = _tbb(pg).Center
            keep.append(Part.makeCylinder(0.5 * _tbb(pg).XLength + 3.0, top + 20.0,
                                          App.Vector(c.x, c.y, zl - 10.0)))
        n = max(1, int((x1 - x0) / RIB_PITCH))
        for k in range(1, n + 1):
            xr = x0 + (x1 - x0) * k / (n + 1)
            keep.append(Part.makeBox(RIB, y1 - y0 + 2, top + 20.0, App.Vector(xr - RIB / 2, y0 - 1, zl - 10.0)))
        if y1 - y0 > 40.0:
            keep.append(Part.makeBox(x1 - x0 + 2, RIB, top + 20.0, App.Vector(x0 - 1, 0.5 * (y0 + y1) - RIB / 2,
                                                                              zl - 10.0)))
        hol = hol.cut(keep)
        if hol.Volume < 50.0:
            return j
        v0 = j.Volume
        out = j.cut(hol)
        if out.isValid() and out.Solids and len(out.Solids) == len(j.Solids):
            warnings.append("INFO: hollowed underneath (ribs and pads round the guides) - %.0f%% less plastic; it "
                            "still prints flat on its top face with no supports" % (100 * (1 - out.Volume / v0)))
            return out
    except Exception:
        pass
    return j


BOLTS = {"M3": (3.4, 5.5, 2.8), "M4": (4.5, 7.0, 3.6), "M5": (5.5, 8.0, 4.3), "M6": (6.6, 10.0, 5.4),
         "#8": (4.6, 8.73, 3.6), "#10": (5.3, 9.53, 3.7), '1/4"': (6.8, 11.11, 6.0)}


BOLT_LENGTHS = (10, 12, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 90, 100, 110, 120, 130, 140, 150)


def make_peg(r, start, d, length):
    """Cylinder peg from start along d, with a 45 degree lead-in chamfer at the far end."""
    ch = min(0.6, 0.3 * r)
    body = Part.makeCylinder(r, max(length - ch, 0.1), start, d)
    tip = Part.makeCone(r, r - ch, ch, start + d * max(length - ch, 0.1), d)
    return body.fuse(tip)


