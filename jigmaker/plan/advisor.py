"""The advisor: reads a part and says, in plain words, which operations it needs - and adds them only when you
press Add suggested operations (you tick which groups). Nothing is added or generated on its own."""
import FreeCAD as App
import Part

from ..doc import job as JOB
from ..doc import operations as OPS
from ..doc import stock as STK
from ..geom import base as G
from ..geom import holes as H
from ..geom import faces as FACES
from ..jigs import saw as JSAW
from ..jigs import cutoff as JCO
from ..shop import catalog as CAT, materials, tools as TL
from . import program
from . import threads as THR
from .features import SIDE, plan
from ..doc.props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402

# which operation kinds each group makes (pressing again replaces only the ticked groups' operations)
GROUP_KINDS = {"holes": (OPS.Drill, OPS.Countersink, OPS.Counterbore),
               "shaping": (OPS.SawCut, OPS.ChainDrill, OPS.DremelPocket),
               "flats": (OPS.SawCut, OPS.FileGuide),
               "outline": (OPS.ChainDrill, OPS.DremelProfile, OPS.Straightedge, OPS.FileGuide),
               "cutoff": (OPS.Cutoff,), "tap": (OPS.Tap,), "ream": (OPS.Ream,),
               "size": (OPS.SawCut,), "size-file": (OPS.FileGuide,), "mill": (OPS.MillBushing,),
               "tubeslots": (OPS.ChainDrill, OPS.FileGuide)}


def _units(job):
    u = getattr(job, "SheetUnits", None)
    if u in ("mm", "inch"):
        return u
    from ..shop import settings
    return "inch" if settings.get("Units") == "inch" else "mm"


CBORE_OVER = 0.3          # mm: an end mill this much bigger still makes a screw head's counterbore


def _end_mill_over(lib, d):
    """The smallest end mill from d - 0.05 to d + CBORE_OVER (11 mm -> 7/16", FreeCAD's ISO 14583 12.6 -> 1/2")."""
    ems = [t for t in TL.of_kind(lib, "End mill") if d - 0.05 <= t["diameter"] <= d + CBORE_OVER]
    return min(ems, key=lambda t: t["diameter"]) if ems else None


def _my_drills():
    try:
        from ..shop import settings
        return settings.get("MyDrills")
    except Exception:
        return ""


def _f(units):
    return (lambda mm: '%.3f"' % (mm / 25.4)) if units == "inch" else (lambda mm: "%.2f mm" % mm)


def _side(n):
    return G.direction_name(n)


# ====================================================================== reading the job

_PLAN_CACHE = {}


def _shape_sig(sh):
    """Volume, area, face count and centre (not the quick BoundBox: it wobbles with the display mesh)."""
    try:
        if sh is None or sh.isNull():
            return None
        c = sh.CenterOfMass if hasattr(sh, "CenterOfMass") else None
        return (round(sh.Volume, 2), round(sh.Area, 2), len(sh.Faces)) + \
            ((round(c.x, 2), round(c.y, 2), round(c.z, 2)) if c is not None else ())
    except Exception:
        return None


def job_plan(job):
    """(plan, stock shape or None, rework?) - the Stock is put back first if it was deleted. Remembered while the
    part, the stock and the stock's settings stay the same: the summary, the groups, Add suggested and the walk-
    through each ask (a part you're modifying from a STEP file took minutes a time)."""
    try:
        JOB.heal(job)
    except Exception:
        pass
    key = None
    try:
        st = job.Stock
        if st is not None and "Touched" in st.State:
            st.recompute()              # (what _job_plan does anyway) - then the cache can answer
        if st is not None and not (st.Shape.isNull() or "Touched" in st.State):
            key = (getattr(job, "Name", ""), str(st.StockType), getattr(getattr(st, "Source", None), "Name", None),
                   tuple(getattr(st, "ExistingHoles", []) or []), tuple(getattr(st, "ChangedFaces", []) or []),
                   tuple(getattr(st, "LongerNow", []) or []),
                   round_stock(job), _shape_sig(st.Shape),
                   _shape_sig(part_shape(job.Model)), _thread_sig(job))
    except Exception:
        key = None
    if key is not None and key in _PLAN_CACHE:
        pl, stock, rework = _PLAN_CACHE[key]
        return dict(pl, holes={ax: list(hs) for ax, hs in pl["holes"].items()}), stock, rework
    out = _job_plan(job)
    if key is not None:
        if len(_PLAN_CACHE) > 32:
            _PLAN_CACHE.clear()
        _PLAN_CACHE[key] = out
        pl, stock, rework = out
        return dict(pl, holes={ax: list(hs) for ax, hs in pl["holes"].items()}), stock, rework
    return out


def _thread_sig(job):
    """The Hole features' thread settings (a hole made Threaded changes the plan, not the shape)."""
    try:
        feats, _b = THR.hole_features(job.Model)
        return tuple((f.Name, bool(getattr(f, "Threaded", False)), str(getattr(f, "ThreadSize", ""))) for f in feats)
    except Exception:
        return ()


def _job_plan(job):
    try:
        JOB.heal(job)
    except Exception:
        pass
    st = job.Stock
    rework = STK.is_rework(st)
    try:
        # a job just made from a script / macro: real FreeCAD hasn't built its stock yet (only touched objects
        # recompute) - without it the cut to length and saw-to-size suggestions quietly went missing
        if st is not None and not rework and (st.Shape.isNull() or "Touched" in st.State):
            st.recompute()
    except Exception:
        pass
    try:
        stock = None if st is None or st.Shape.isNull() else st.Shape
    except Exception:
        stock = None
    if rework and stock is not None:
        # reworking a part you have: the stock IS the part as it is, so only what differs is planned (a notch,
        # a step, a pocket, an end sawn off, a window) - its existing faces and holes are left alone
        pl = plan(part_shape(job.Model), stock, allow_round=round_stock(job), rework=True)
        # holes it already has (as big, with their countersinks / counterbores) aren't suggested again - unless
        # the finished part's Hole feature threads one the before's doesn't (tap an existing hole)
        try:
            tap_now = THR.rework_threads(job, [h for hs in pl["holes"].values() for h in hs])[0]
        except Exception:
            tap_now = set()
        pl["holes"] = {ax: [h for h in hs if h.key in tap_now or _still_to_make(h, stock)]
                       for ax, hs in pl["holes"].items()}
        pl["holes"] = {ax: hs for ax, hs in pl["holes"].items() if hs}
    else:
        pl = plan(part_shape(job.Model), None if rework else stock, allow_round=round_stock(job))
        if rework:
            pl["features"], pl["outline"] = [], None        # no before to compare with: only the holes
    return pl, stock, rework


ROUND_PROFILES = ("Round bar", "Round tube")


def round_stock(job):
    """False when the job's stock is standard stock that isn't round (flat bar, plate, square...): a round part
    from it is shaped like a plate, not turned-and-sliced like one from round bar."""
    st = getattr(job, "Stock", None)
    try:
        if st is not None and str(st.StockType).startswith("Standard"):
            return st.Profile in ROUND_PROFILES
    except Exception:
        pass
    return True


def cutoff_room(job):
    """mm of bar past the part at its longest-overhanging end (0 when it isn't bar stock)."""
    st = job.Stock
    if st.Profile == "Plate / sheet" or not st.StockType.startswith("Standard"):
        return 0.0
    try:
        sb, mb = _tbb(st.Shape), _tbb(part_shape(job.Model))
        return max(max(mb.XMin - sb.XMin, sb.XMax - mb.XMax), max(mb.YMin - sb.YMin, sb.YMax - mb.YMax),
                   max(mb.ZMin - sb.ZMin, sb.ZMax - mb.ZMax))
    except Exception:
        return 0.0


def bar_axis(job):
    """Index (0 X, 1 Y, 2 Z) of the axis a bar stock runs along, or None (plate, block, the part itself)."""
    st = job.Stock
    try:
        if st is None or STK.is_rework(st) or not st.StockType.startswith("Standard") or \
                st.Profile == "Plate / sheet":
            return None
        mb = _tbb(part_shape(job.Model))
        return CAT.choose_axes(st.Profile, (mb.XLength, mb.YLength, mb.ZLength), st.BarAxis)[0]
    except Exception:
        return None


def length_ends(job):
    """(axis index, extra at the low end, extra at the high end) when the part is cut to length from a bar and
    there's something to scribe at either end - the length jig does both ends. None otherwise."""
    a = bar_axis(job)
    if a is None:
        return None
    try:
        sb, mb = _tbb(job.Stock.Shape), _tbb(part_shape(job.Model))
    except Exception:
        return None
    lo = (mb.XMin - sb.XMin, mb.YMin - sb.YMin, mb.ZMin - sb.ZMin)[a]
    hi = (sb.XMax - mb.XMax, sb.YMax - mb.YMax, sb.ZMax - mb.ZMax)[a]
    if max(lo, hi) < JCO.MIN_SCRIBE:
        return None
    return a, lo, hi


def rip_cuts(job):
    """Cuts that run down the whole length of the bar (rip cuts): [(side, mm)]. Slow and hard to keep straight
    with a hacksaw - better avoided by drawing the part to the bar's size."""
    a = bar_axis(job)
    if a is None:
        return []
    return [(side, x) for side, x, _ in size_sides(job) if SIDE_AXIS[side] != a]


def rip_advice(job, units="mm"):
    """Plain words: what the rip cuts are and how to design them away (None when there are none)."""
    rips = rip_cuts(job)
    if not rips:
        return None
    f = _f(units)
    st = job.Stock
    mb = _tbb(part_shape(job.Model))
    sb = _tbb(st.Shape)
    a = bar_axis(job)
    dims = []
    for i in range(3):
        if i == a:
            continue
        pm = (mb.XLength, mb.YLength, mb.ZLength)[i]
        sm = (sb.XLength, sb.YLength, sb.ZLength)[i]
        if sm - pm >= SIZE_MIN:
            dims.append((pm, sm, "XYZ"[i]))
    what = "; ".join("%s off the %s" % (f(x), side.split(" ")[1].strip("()").lower()) for side, x in rips)
    fix = " and ".join("%s along %s (not %s)" % (f(sm), c, f(pm)) for pm, sm, c in dims)
    return ("Cuts down the length of the bar (%s): long cuts with a hacksaw are slow and hard to keep straight. If "
            "the design allows, make the part %s - the bar's own mill-finished faces then are the part's faces: no "
            "long cuts, and they're straighter than any hand cut. Otherwise saw well outside the line and file to it."
            % (what, fix or "the bar's size"))


SAW_MIN = 3.0          # thinner than this, file it off instead of sawing
SIZE_MIN = 0.3         # less than this, leave it (a lick with a file while deburring)
SIDES = (("+X (Right)", 0, +1), ("-X (Left)", 0, -1), ("+Y (Back)", 1, +1), ("-Y (Front)", 1, -1),
         ("+Z (Top)", 2, +1), ("-Z (Bottom)", 2, -1))
SIDE_AXIS = {side: ax for side, ax, _ in SIDES}


def size_sides(job):
    """Where the stock is bigger than the part: [(side, mm extra, part face name)] - the faces to bring the
    stock down to (sawn when there's 3 mm or more, filed when less). Not for round parts or rework."""
    st = job.Stock
    if st is None or st.Shape.isNull() or (STK.is_rework(st) and not _has_before(job)):
        return []
    shape = part_shape(job.Model)
    sb, mb = _tbb(st.Shape), _tbb(shape)
    lo = (sb.XMin, sb.YMin, sb.ZMin)
    hi = (sb.XMax, sb.YMax, sb.ZMax)
    plo = (mb.XMin, mb.YMin, mb.ZMin)
    phi = (mb.XMax, mb.YMax, mb.ZMax)
    out = []
    for side, ax, sgn in SIDES:
        extra = (hi[ax] - phi[ax]) if sgn > 0 else (plo[ax] - lo[ax])
        if extra < SIZE_MIN:
            continue
        best, area = None, 0.0
        for i, f in enumerate(shape.Faces):          # the part's biggest flat face out on that side
            try:
                if f.Surface.__class__.__name__ != "Plane" and "Plane" not in str(type(f.Surface)):
                    continue
                n = f.normalAt(*f.Surface.parameter(f.CenterOfMass)) if hasattr(f.Surface, "parameter") \
                    else f.normalAt(0, 0)
            except Exception:
                continue
            nv = (n.x, n.y, n.z)
            if nv[ax] * sgn < 0.999:
                continue
            pos = (_tbb(f).XMax, _tbb(f).YMax, _tbb(f).ZMax)[ax] if sgn > 0 else \
                (_tbb(f).XMin, _tbb(f).YMin, _tbb(f).ZMin)[ax]
            if abs(pos - (phi[ax] if sgn > 0 else plo[ax])) > 0.01:
                continue
            if f.Area > area:
                best, area = "Face%d" % (i + 1), f.Area
        if best:
            out.append((side, extra, best))
    return out


def _hole(holes, key):
    return next(h for h in holes if h.key == key)


def hole_side(h):
    ent = h.best_entry(App.Vector(0, 0, 1))
    return _side(ent[1]) if ent else None


def tap_side(h):
    """The side a hole is tapped from: a modelled thread is tapped from the end it starts at (an M5 threaded up
    from the bottom of a through hole is tapped from the bottom), anything else like it's drilled."""
    v = H.thread_side_vector(h)
    if v is not None:
        return _side(v)
    return hole_side(h)


def csink_sides(holes):
    """The sides (direction names) the holes' countersinks open to, top / first side first."""
    out = []
    for h in holes:
        for dmax, ang, t0, t1 in h.csinks:
            # it opens to the end of the hole it sits at: the side of the hole wall's middle its own middle is on
            # (comparing its ends with the wall's ends broke down when the countersink is most of the hole: in a
            # 3 mm hinge leaf the 2.25 mm deep seat on top read as on the bottom)
            top = 0.5 * (t0 + t1) >= 0.5 * (h.t0 + h.t1)
            d = h.axis if top else h.axis * -1
            nm = G.direction_name(d)
            if nm and nm not in out:
                out.append(nm)
    return out


def thread_chamfer(h, t):
    """Are all this hole's countersinks just a thread's entry chamfer (barely wider than the thread) - not a
    flat-head screw's seat (about twice the screw)?"""
    return bool(h.csinks) and all(c[0] <= 1.35 * t["diameter"] + 0.5 for c in h.csinks)


def tap_ream(holes, lib=None, units=None, modelled=None, drill_set=None, my_drills="", declined=()):
    """Holes that look threaded or reamed: [(key, kind, tool, side, [hole keys], text, ticked)].
    modelled = {hole key: (tap, feature)} from Threaded Hole features (plan/threads): tapped for sure.
    Otherwise threads are ticked when the hole is modelled at a common thread's tap drill; holes only near a
    thread's size, and reamer sizes, are offered unticked - only you know. A countersink no wider than a thread
    chamfer doesn't stop a hole being a thread."""
    lib = lib if lib is not None else TL.load()
    modelled = modelled or {}
    declined = set(declined or ())
    groups = {}
    for h in holes:
        if h.key in declined:
            continue                  # threaded, but not a thread the library can tap (left-hand, BSW...): a
            #                           size-matched tap would be the wrong one - the note says to tap it by hand
        side = tap_side(h) if h.key in modelled else hole_side(h)
        if side is None or h.open_side or (h.cbore_info and h.key not in modelled):
            continue                  # a screw head's counterbore (unless it's over a modelled thread), a slot's end
        if h.key in modelled:
            t, feat = modelled[h.key]
            # its own group: a hole that's only the same size beside it is still only offered
            groups.setdefault(("tap", t["name"], side, True, "modelled"), [t, [], True, feat])[1].append(h)
            continue
        if h.flat_bottom and TL.match_diameter(lib, "End mill", h.diameter, tol=0.05) is not None:
            continue                                   # a flat-bottom hole an end mill makes
        hit = TL.likely_thread(lib, h.diameter, units)
        if h.csinks and (hit is None or not thread_chamfer(h, hit[0])):
            continue                                   # a countersunk screw's clearance hole
        if hit is not None and not hit[1] and not TL.is_common_thread(hit[0]):
            hit = None                                 # don't guess at rarely used threads
        ream = TL.match_diameter(lib, "Reamer", h.diameter, tol=0.02)
        if hit is not None and not hit[1] and ream is not None:
            hit = None                                 # exactly a reamer size and only near a thread: a dowel hole
        if hit is not None:
            t, sure = hit
            kind = "tap"
        else:
            t, sure, kind = ream, False, "ream"
        if t is not None:
            g = groups.setdefault((kind, t["name"], side, sure, ""), [t, [], sure, None])
            g[1].append(h)
    out = []
    fu0 = _f(units if units in ("mm", "inch") else "mm")

    def tap_dr(t):
        """The drill from your set the tap will get (7/64" from a fractional set for a 6-32, not #36's 0.106")."""
        if drill_set:
            try:
                from ..shop import drills as DR
                from ..shop.units import localize
                name, mm, _pct, in_set = DR.tap_drill(t, drill_set, my_drills)
                return localize(name, units) if in_set else fu0(mm) + " (not in your set)"
            except Exception:
                pass
        return fu0(t["tap_drill"])
    dia_of = (lambda h: 'Ø%.3f"' % (h.diameter / 25.4)) if units == "inch" else (lambda h: "Ø%.2f" % h.diameter)
    for (kind, name, side, _s, _m), (t, hs, sure, feat) in sorted(groups.items(),
                                                             key=lambda kv: kv[0][:3] + (not kv[0][3],)):
        dia = ", ".join(sorted({dia_of(h) for h in hs}))
        chamf = " (their countersinks are the thread's entry chamfer)" if any(h.csinks for h in hs) else ""
        if kind == "tap" and feat and str(feat).startswith("modelled thread"):
            text = ("Thread %d hole(s) (%s) %s from %s - a %s: drill %s and tap in one setup%s"
                    % (len(hs), dia, t["thread"], side, feat, tap_dr(t), chamf))
        elif kind == "tap" and feat:
            text = ("Thread %d hole(s) (%s) %s from %s - modelled threaded (%s): drill %s and tap in one "
                    "setup%s" % (len(hs), dia, t["thread"], side, feat, tap_dr(t), chamf))
        elif kind == "tap" and sure:
            text = ("Thread %d hole(s) (%s) %s from %s? They're the tap drill size%s - tick if they're threaded: "
                    "drilled %s and tapped in one setup. (A plain hole can't say; model it with the Hole tool, "
                    "Threaded ticked, and it's tapped without asking.)" % (len(hs), dia, t["thread"], side, chamf,
                                                                          tap_dr(t)))
        elif kind == "tap":
            text = ("Thread %d hole(s) (%s) %s from %s? Their size is close to that thread - tick only if they "
                    "are threaded (they'll be drilled %s first)" % (len(hs), dia, t["thread"], side,
                                                                        tap_dr(t)))
        else:
            text = ("Ream %d hole(s) (%s) from %s with the %s - tick only for an accurate fit (dowel pins, a "
                    "shaft): it drills undersize, then reams" % (len(hs), dia, side, name.replace("Reamer ", "")))
        key = "%s:%s:%s" % (kind, name, side)
        if any(o[0] == key for o in out):
            key += ":maybe"
        # ticked only when the MODEL says threaded (a Threaded Hole feature): a hole's size alone can't tell a
        # tap drill from a clearance or pin hole, so those are offered for you to tick
        out.append((key, kind, t, side, [h.key for h in hs], text, bool(kind == "tap" and feat)))
    return out


# ====================================================================== advice in words

def _opening_advice(out, pl):
    ops_ = pl.get("openings") or []
    ok = [o for o in ops_ if not o.get("corner")]
    if ok:
        out.append("%d slot(s) / window(s) through the tube's wall: drill any round ends, Chain drill down the "
                   "middle (square through the wall, from a sleeve round the tube), break the webs, then file to the "
                   "line in a window sleeve (Filing guide) that pins into the drilled ends." % len(ok))
    if len(ok) < len(ops_):
        out.append("%d window(s) go round a corner of the tube, into two walls: no sleeve's window can be filed "
                   "square to both - mark them out and cut them by hand (saw the corner, file each wall flat)."
                   % (len(ops_) - len(ok)))


def P_num(x):
    try:
        return float(x.Value) if hasattr(x, "Value") else float(x)
    except Exception:
        return 0.0


def advise(job):
    """Plain-words advice for a part (judged against the job's stock). Nothing is added."""
    pl, stock, rework = job_plan(job)
    f = _f(getattr(job, "SheetUnits", "mm"))
    if rework and STK.misfit(job.Stock):
        return ["The finished part doesn't fit inside the part you have (see Check job): nothing is suggested until "
                "it does - pick the part as it is now in Source, in the same place as the finished part."]
    out = []
    sx, sy, sz = pl["size"]
    rd = pl["round"]
    bx = pl.get("box_tube")
    if bx and not rd:
        kind = "square" if abs(bx["W"] - bx["H"]) < 0.01 else "rectangular"
        st_ = job.Stock
        if str(getattr(st_, "StockType", "")).startswith("Standard") and "tube" in str(getattr(st_, "Profile", "")):
            stk = "%s, %s." % (st_.Profile, st_.Size)
        elif str(getattr(st_, "StockType", "")).startswith("Custom"):
            stk = ("a tube that size (Custom shape) - not a catalog size: buy the nearest you can get and change the "
                   "stock to it.")
        else:
            stk = "%s - check it: a tube's bore can't be made with these jigs." % getattr(st_, "StockType", "")
        out.append("A %s tube, %s x %s x %s wall, %s long along %s. Stock: %s" % (
            kind, f(bx["W"]), f(bx["H"]), f(bx["t"]), f(bx["u1"] - bx["u0"]), "XYZ"[bx["i"]], stk))
        _opening_advice(out, pl)
    if rd:
        diam = sorted({round(2 * r, 3) for r, _, _ in rd["cyl"]}, reverse=True)
        tube = getattr(job.Stock, "Profile", "") == "Round tube" and \
            str(getattr(job.Stock, "StockType", "")).startswith("Standard")
        own = getattr(job.Stock, "CustomProfile", "") == "Round tube" and \
            str(getattr(job.Stock, "StockType", "")).startswith("Custom")
        if own:
            out.append("A round tube, Ø%s x %s wall, %s long along %s - not a catalog size: the stock is set to a "
                       "tube that size (Custom shape). Buy the nearest tube you can get, and change the stock to it."
                       % (f(diam[0]), f(P_num(job.Stock.CustomThickness)), f(max(sx, sy, sz)), rd["axis"] or "its axis"))
        elif tube:
            out.append("A round tube, Ø%s, %s long along %s. Stock: Round tube, %s." % (
                f(diam[0]), f(max(sx, sy, sz)), rd["axis"] or "its axis", getattr(job.Stock, "Size", "")))
        else:
            out.append("A round part, Ø%s, %s long along %s. Stock: Round bar - drill rod at that diameter for a "
                       "steel part." % (f(diam[0]), f(max(sx, sy, sz)), rd["axis"] or "its axis"))

        _opening_advice(out, pl)
        if len(diam) > 1:
            out.append("It has %d diameters (%s): the smaller ones need a lathe - Jig Maker doesn't plan turning. It "
                       "can still do the holes, flats and cut-off." % (len(diam), ", ".join("Ø" + f(d) for d in diam)))
        for fl in pl["flats"]:
            if fl["walls"]:
                out.append("A flat / notch (%s, %s deep, %s long): Saw cut on its end walls %s from the side the flat "
                           "faces (two cuts to the line), then Filing guide on %s - its pins stop the file at the "
                           "flat's height." % (fl["face"], f(fl["depth"]), f(fl["length"]), " + ".join(fl["walls"]),
                                               fl["face"]))
            else:
                out.append("A flat (%s, %s deep): Filing guide on %s (pins at the flat's height)." %
                           (fl["face"], f(fl["depth"]), fl["face"]))
        out.append("Cut-off to saw it to length from the bar, then file the ends to the line.")
    for ax, hs in sorted(pl["holes"].items()):
        if rd and ax == (rd["axis"] or "") and all(h.diameter < 2 * rd["rmax"] - 1 for h in hs):
            what = "on the axis - drill it with the bar held in a sleeve jig"
        else:
            what = "Drill operation(s) from %s" % ax
        out.append("%d hole(s) along %s (%s): %s." % (len(hs), ax, ", ".join(sorted({"Ø" + f(h.diameter) for h in hs})),
                                                    what))
    allh = [h for hs in pl["holes"].values() for h in hs]
    if any(h.csinks for h in allh):
        out.append("Countersunk hole(s): Countersink after drilling (it has a depth stop).")
    if any(h.cbore_info for h in allh):
        out.append("Counterbored hole(s): Counterbore after drilling (pick or add the counterbore in the tool library).")
    ol = pl.get("outline")
    if pl.get("plate") and ol:
        windows, curved, differs = ol
        if windows:
            out.append("%d window(s) through the plate: Chain drill (round the window, from the face), then a Filing "
                       "guide to finish the edges." % windows)
        if differs and pl.get("outline_file"):
            out.append("Rounded / chamfered corners: only a little metal, so straight to a Filing guide (saw the "
                       "corner off close to the line first if you like).")
        elif differs and rework and pl.get("outline_straight") and not curved:
            out.append("New straight edge(s) %s: Saw cut in a printed block, sawn and filed flush with its top." %
                       ", ".join(pl["outline_straight"]))
        elif differs:
            out.append("A shaped outline: %s, then a Filing guide (or Sander radius for round ends round holes)." %
                       ("Dremel profile (it has curves)" if curved else "Straightedge cut (all straight edges)"))
    steps, pockets = {}, {}
    for ft in pl["features"]:
        (steps if ft["kind"] == "step" else pockets).setdefault(ft["D"], []).append(ft)
    for d, fs in sorted(steps.items()):
        out.append("Step(s) open to the side, from %s: floor %s - Saw cut (pick the floor and its wall), or Dremel "
                   "pocket / Chain drill where the saw can't reach." %
                   (SIDE.get(d, d), ", ".join("%s (%s deep)" % (ft["floor"], f(ft["depth"])) for ft in fs)))
    for d, fs in sorted(pockets.items()):
        out.append("Pocket(s) from %s: floor %s - Dremel pocket (carbide cutter in steel); Chain drill first if it's "
                   "deeper than the bit reaches." %
                   (SIDE.get(d, d), ", ".join("%s (%s deep)" % (ft["floor"], f(ft["depth"])) for ft in fs)))
    if not rd and not rework:
        le = length_ends(job)
        if le is not None:
            out.insert(0, "Cut to length first: the length jig scribes both ends from one setting (saw outside the "
                          "lines, file to them). Every later jig stops on a finished end, so the holes are measured "
                          "from the part, not from a rough saw cut.")
        try:
            ra = rip_advice(job, getattr(job, "SheetUnits", "mm"))
        except Exception:
            ra = None
        if ra:
            out.insert(1 if le is not None else 0, ra)
    if any(h.flat_bottom for h in [h for hs in pl["holes"].values() for h in hs]):
        out.append("Flat-bottom hole(s): Mill (bushing) - drill out, then plunge an end mill whose shank runs in a "
                   "steel bushing; a printed spacer sets the depth.")
    if rework and pl.get("slopes"):
        out.append("Sloped face(s) %s (a V-notch, a chamfer): Saw cut - the block holds the part tilted so you saw "
                   "straight down to the line; a thin one is filed flush in its block instead." %
                   ", ".join(pl["slopes"]))
    if rework and not out:
        out.append("Nothing to cut: the finished part is the same as the part you have (Source)." if
                   str(getattr(job.Stock, "StockType", "")) != STK.PICKED else
                   ("Nothing to cut: the changes picked don't put any metal back (see Check job)."
                    if getattr(job.Stock, "ChangedFaces", None) or getattr(job.Stock, "LongerNow", None) else
                    "Nothing to cut yet: no changes picked - double-click Stock and click what you changed."))
    elif rework:
        out.insert(0, "Compared with your part as it is now - only what's different is cut:")
    if not out:
        out.append("A plain part: pick the stock size; file / sand it to size.")
    if rd and not rework and getattr(job.Stock, "Profile", "") != "Round tube" and \
            getattr(job.Stock, "CustomProfile", "") != "Round tube":
        out.append("Pins, punches, drifts and other small hard parts: O1 drill rod, hardened and tempered after "
                   "shaping (set Material to Tool steel - the sheet has the heat-treat steps).")
    return out


# ====================================================================== groups you can tick

def groups(job):
    """[(key, text, ticked by default)] - what Add suggested operations can add. Taps and reamers start unticked."""
    pl, stock, rework = job_plan(job)
    f = _f(getattr(job, "SheetUnits", "mm"))
    out = []
    rd0 = pl["round"]
    sizes = [] if rd0 else _size_plan(job, rework)
    word = lambda side: side.split(" ")[1].strip("()").lower()
    sawn = [x for x in sizes if x[1] >= SAW_MIN]
    filed = [x for x in sizes if x[1] < SAW_MIN]
    le = None if rd0 or rework else length_ends(job)
    if le is not None:
        ax, lo, hi = le
        ends = [("%s off the %s" % (f(x), nm)) for x, nm in ((lo, "-" + "XYZ"[ax] + " end"), (hi, "+" + "XYZ"[ax] +
                                                                                          " end")) if x >= 0.05]
        out.append(("cutoff", "Cut to length first - the length block squares one end in socket 1 and the other in "
                    "socket 2, each sawn / filed flush with its top face, so you never measure: %s" % "; ".join(ends),
                    True))
    rips = {s_ for s_, _ in rip_cuts(job)} if le is not None else set()
    if sawn or filed:
        # one printed block per face: the bar drops in, you saw flush with the top (or, with little to take off,
        # just file flush) - all plastic, nothing to buy
        out.append(("size", "Cut the stock to size in printed blocks - saw flush with each block's top, then file "
                    "flush on its spacer (a thin one is just filed): %s%s" % ("; ".join(
                        "%s off the %s" % (f(x), word(side)) for side, x, _ in sawn + filed),
                        " - cuts down the bar's length: see the advice about avoiding them"
                        if rips & {x[0] for x in sawn + filed} else ""), True))
    allh = [h for hs in pl["holes"].values() for h in hs]
    if allh:
        extra = [w for w, has in (("countersink", any(h.csinks for h in allh)),
                                  ("counterbore", any(h.cbore_info for h in allh))) if has]
        out.append(("holes", "Drill the %d %shole(s) (%s)%s" % (
            len(allh), "new " if rework else "", ", ".join(sorted({"Ø" + f(h.diameter) for h in allh})),
            (" and " + " + ".join(extra)) if extra else ""), True))
    rd = pl["round"]
    if not rd and rework and (pl.get("slopes") or pl.get("outline_straight")) and not pl["features"]:
        out.append(("shaping", "Saw (or file) the new %s in printed blocks" % (
            "sloped faces (a V-notch / chamfer)" if pl.get("slopes") else "straight edges"), True))
    if not rd and pl["features"]:
        n_steps = sum(1 for ft in pl["features"] if ft["kind"] == "step")
        n_pockets = len(pl["features"]) - n_steps
        bits = []
        if n_steps:
            bits.append("%d step(s) - saw cut (chain drill where the saw can't reach)" % n_steps)
        if n_pockets:
            bits.append("%d pocket(s) - Dremel (chain drill when deep)" % n_pockets)
        out.append(("shaping", "Cut " + "; ".join(bits), True))
    if rd:
        if _round_extra(job, rd) > 2.5:
            out.append(("cutoff", "Cut the part to length (length block: each end sawn / filed flush with its top)",
                        True))
        if pl["flats"]:
            out.append(("flats", "Saw and file the %d flat(s)" % len(pl["flats"]), True))
    if pl.get("openings"):
        out.append(("tubeslots", "Chain drill and file the %d slot(s) / window(s) in the tube's wall" %
                    len(pl["openings"]), True))
    ol = pl.get("outline")
    if not rd and pl.get("plate") and ol and (ol[0] or ol[2]):
        out.append(("outline", "Cut the outline%s" % (" and %d window(s)" % ol[0] if ol[0] else ""), True))
    try:
        modelled, notes, declined = THR.thread_features(job, allh)
    except Exception:
        modelled, notes, declined = {}, [], set()
    for key, kind, t, side, keys, text, sure in tap_ream(allh, units=_units(job), modelled=modelled,
                                                         drill_set=getattr(job, "DrillSet", None),
                                                         my_drills=_my_drills(), declined=declined):
        out.append((key, text, sure))
    for key, t, side, keys, text, sure in mill_holes(allh):
        out.append((key, text, sure))
    return out


def mill_holes(holes, lib=None):
    """Flat-bottom blind holes an end mill makes: [(key, tool, side, [hole keys], text, ticked)]. Ticked when you
    have an end mill of that size; otherwise offered so you know what to buy."""
    lib = lib if lib is not None else TL.load()
    groups = {}
    for h in holes:
        if not h.flat_bottom:
            continue
        side = hole_side(h)
        t = TL.match_diameter(lib, "End mill", h.diameter, tol=0.05)
        if side is None or t is None:
            continue
        groups.setdefault((t["name"], side), [t, []])[1].append(h)
    out = []
    for (name, side), (t, hs) in sorted(groups.items()):
        text = ("Flat-bottom hole(s) %s from %s: drill out, then plunge the %s in a steel bushing (the floor comes "
                "out flat; buy the bushing listed on the sheet)" % (", ".join(sorted({"Ø%.2f" % h.diameter
                                                                                       for h in hs})), side, name))
        out.append(("mill:%s:%s" % (name, side), t, side, [h.key for h in hs], text, True))
    return out


def _still_to_make(h, stock):
    """A hole of the after that the part you have hasn't got yet - or has smaller, or without its countersink /
    counterbore."""
    try:
        if H.still_to_drill(h, stock):
            return True
        return bool(_steps_to_make(h, stock))
    except Exception:
        return True


def _steps_to_make(h, stock):
    """Countersinks / counterbores of hole h that the part you have hasn't got: [('csink' | 'cbore', i)]."""
    a = G.unit(h.axis)
    u = G.unit(a.cross(App.Vector(0, 0, 1)) if abs(a.z) < 0.9 else a.cross(App.Vector(1, 0, 0)))
    w = a.cross(u)
    out = []

    def metal(r, t):
        return any(stock.isInside(h.point(t) + d * r, 1e-4, False) for d in (u, u * -1.0, w, w * -1.0))
    for i, (dmax, _ang, t0, t1) in enumerate(h.csinks or []):
        # half way down the cone it's (r + R) / 2 across: a quarter of the way out from the hole is inside it
        # whichever way the cone faces (sampled near its narrow end, the before's own metal round an existing
        # countersink read as a countersink still to cut)
        r = h.radius + 0.25 * (0.5 * dmax - h.radius)
        if metal(r, 0.5 * (t0 + t1)):
            out.append(("csink", i))
    for i, (d, t0, t1) in enumerate(h.cbore_info or []):
        if metal(0.5 * (h.radius + 0.5 * d), 0.5 * (t0 + t1)):
            out.append(("cbore", i))
    return out


def _straightedge_tool(lib):
    """The first straightedge tool in the library (its offset is measured on the bench - the op says so)."""
    ts = TL.of_kind(lib, "Straightedge tool")
    return ts[0] if ts else None


def _slope_side(job, faces):
    """The side the sloped faces look out to most (the saw comes in from there)."""
    shape = part_shape(job.Model)
    tot = App.Vector(0, 0, 0)
    for nm in faces:
        try:
            _, n = FACES.face_frame(shape.Faces[int(nm[4:]) - 1])
            tot = tot + n
        except Exception:
            pass
    best = max(SIDES, key=lambda s_: (tot.x, tot.y, tot.z)[s_[1]] * s_[2])
    return best[0]


def _has_before(job):
    """A part you're modifying with its before picked (Existing solid + Source): it can be sawn shorter /
    narrower like a bar - the "before" is the bar."""
    st = getattr(job, "Stock", None)
    if st is not None and str(getattr(st, "StockType", "")) == STK.PICKED:
        return bool(getattr(st, "ChangedFaces", None)) or bool(getattr(st, "LongerNow", None))
    return st is not None and str(getattr(st, "StockType", "")) == "Existing solid" and \
        getattr(st, "Source", None) is not None


def _size_plan(job, rework):
    """size_sides without the bar end the cut-off saws off (when there's room for one)."""
    if rework and not _has_before(job):
        return []
    sides = size_sides(job)
    le = length_ends(job)
    if le is not None:                 # both bar ends: the length jig
        sides = [x for x in sides if SIDE_AXIS[x[0]] != le[0]]
    return sides


def _round_extra(job, rd):
    from ..geom.faces import span
    try:
        a = rd["a"]
        s0, s1 = span(job.Stock.Shape, a)
        m0, m1 = span(part_shape(job.Model), a)
        return (s1 - s0) - (m1 - m0)
    except Exception:
        return 99.0


# ====================================================================== the walk-through

# answers for a side / step: how its face is finished (the Saw cut's Finish)
FINISH_OF = {"saw_file": JSAW.SAW_FILE, "saw": JSAW.SAW_ONLY, "file": JSAW.FILE_ONLY}


def _q(key, title, text, options, default, faces=(), extra=None):
    """One question of the walk-through. options = [(value, label, help)]."""
    vals = [o[0] for o in options]
    return dict(key=key, title=title, text=text, options=options,
                default=default if default in vals else vals[0], faces=list(faces), extra=extra or {})


def _finish_options(extra, what):
    """The choices for taking `extra` mm off a face (a side of the stock, a step)."""
    ops = []
    if extra >= JSAW.SAW_THINNEST:
        ops.append(("saw_file", "Saw it, then file it flush",
                    "Sawn in a printed block, then filed down to the line on the block's spacer - exact."))
        ops.append(("saw", "Saw it only",
                    "Sawn in a printed block right on the line and left as the saw leaves it - quick, a little rough."))
    ops.append(("file", "File it down",
                "No saw: filed flush with a printed block's top. Fine for a little; slow for a lot%s."
                % (" (%.1f mm here)" % extra if extra > JSAW.FILE_LOTS else "")))
    ops.append(("skip", "Skip it", "Leave %s as it is - nothing is added for it." % what))
    return ops


def _hole_groups(job, pl, lib, units):
    """Holes asked about together: same side, same size, same modelled thread. [(side, [holes], (tap, how) or
    None)], in the order they'd be drilled."""
    allh = [h for hs in pl["holes"].values() for h in hs]
    milled = {k for x in mill_holes(allh, lib) for k in x[3]}
    try:
        modelled, _n = THR.modelled_threads(job, allh, lib)
    except Exception:
        modelled = {}
    groups = {}
    for h in allh:
        m = modelled.get(h.key)
        if h.key in milled and not m:
            continue                  # (a threaded flat-bottom hole is milled flat AND tapped: asked about too)
        side = (tap_side(h) if m else hole_side(h)) or "+Z (Top)"
        k = (side, round(h.diameter, 2), m[0]["name"] if m else "", bool(h.cbore_info))
        groups.setdefault(k, [side, [], m])[1].append(h)
    return [groups[k] for k in sorted(groups)]


def questions(job):
    """Auto-program as a walk-through: one question per thing it would do, in shop order - each side of the stock
    (saw then file / saw / file / skip), each step or pocket, each group of holes (plain / threaded - which tap /
    reamed / skip) and the rest (cut to length, flats, outline, milled holes). Each is
    dict(key, title, text, options [(value, label, help)], default, faces [model face names to show], extra).
    Answer with add_suggested(job, answers={key: value}); a question left out takes its default."""
    pl, stock, rework = job_plan(job)
    units = _units(job)
    f = _f(units)
    lib = TL.load()
    qs = []
    rd = pl["round"]
    le = None if rd or rework else length_ends(job)
    if le is not None:
        ax, lo, hi = le
        ends = [("%s off the %s" % (f(x), nm)) for x, nm in ((lo, "-" + "XYZ"[ax] + " end"),
                                                            (hi, "+" + "XYZ"[ax] + " end")) if x >= 0.05]
        qs.append(_q("cutoff", "Cut to length", "The bar is longer than the part: %s. The printed length block "
                     "squares one end in its first socket and the other in its second - each sawn and filed flush "
                     "with the block's top, so you never measure." % "; ".join(ends),
                     [("yes", "Cut it to length in the length block", "Saw each end, file it flush with the top."),
                      ("skip", "Skip it", "The bar is already cut to length (or you'll do it your own way).")],
                     "yes"))
    if rd and _round_extra(job, rd) > 2.5:
        qs.append(_q("cutoff", "Cut to length", "The round bar is longer than the part.",
                     [("yes", "Cut it to length in the length block", ""), ("skip", "Skip it", "")], "yes"))
    if not rd:
        for side, extra, face in _size_plan(job, rework):
            word = side.split(" ")[1].strip("()").lower()
            qs.append(_q("size:" + side, "The %s side: %s to come off" % (word, f(extra)),
                         "The stock is %s bigger than the part on its %s (%s). How do you want it taken off?"
                         % (f(extra), word, side),
                         _finish_options(extra, "the %s side" % word),
                         "saw_file" if extra >= JSAW.FILE_UNDER else "file", faces=[face],
                         extra=dict(side=side, amount=extra)))
        by_dir = {}
        for ft in pl["features"]:
            by_dir.setdefault((ft["kind"], ft["D"]), []).append(ft)
        for (kind, d), fs in sorted(by_dir.items()):
            side = SIDE.get(d, "+Z (Top)")
            names = [ft["floor"] for ft in fs]
            if kind == "step":
                depth = max(ft.get("depth", 0.0) for ft in fs)
                qs.append(_q("feature:step:" + side, "%d step(s) from the %s" % (len(fs), side),
                             "A step (a wall and a floor) to cut out from the %s, up to %s deep. Where the saw "
                             "can't reach it's chain drilled." % (side, f(depth)),
                             _finish_options(depth, "the step(s)") if depth >= JSAW.SAW_THINNEST else [
                                 ("file", "File it down", "Filed flush with a printed block's top."),
                                 ("skip", "Skip it", "")],
                             "saw_file" if depth >= JSAW.FILE_UNDER else "file", faces=names))
            else:
                qs.append(_q("feature:pocket:" + side, "%d pocket(s) from the %s" % (len(fs), side),
                             "A pocket (closed all round) can't be sawn.",
                             [("dremel", "Dremel it out", "A Dremel with a carbide cutter in a printed guide "
                               "(chain drilled first where it's deeper than the bit reaches)."),
                              ("chain", "Chain drill it, then file", "A row of drilled holes, the webs broken "
                               "out and filed to the line."),
                              ("skip", "Skip it", "")], "dremel", faces=names))
    if not rd and rework and pl.get("slopes"):
        qs.append(_q("feature:slopes", "%d sloped face(s) - a V-notch or chamfer" % len(pl["slopes"]),
                     "Sawn in a printed block that holds the part tilted, so the blade goes straight down to the "
                     "line; a thin one is just filed flush with the block's top.",
                     _finish_options(5.0, "the sloped face(s)"), "saw_file", faces=list(pl["slopes"])))
    for side, hs, m in _hole_groups(job, pl, lib, units):
        d = hs[0].diameter
        keys = [h.key for h in hs]
        th = next((h.thread for h in hs if getattr(h, "thread", None)), None)
        cands = []
        if th and th.get("pitch"):
            cands = [t for t, _ep, _ed, ok in THR.match_measured(lib, th, 6)]
        sized = [t for t, _how in TL.thread_candidates(lib, d)]
        for t in sized:
            if t not in cands:
                cands.append(t)
        # any hole you can drill can be threaded: the closest taps first (by tap drill size)
        for t in sorted((t for t in TL.of_kind(lib, "Tap") if t["diameter"] > d + 0.05),
                        key=lambda t: abs(t["tap_drill"] - d)):
            if t not in cands:
                cands.append(t)
        if hs[0].open_side:
            cands = []
        opts = [("drill", "A plain drilled hole", "Drilled %s through a printed drill guide." % f(d))]
        tap0 = m[0] if m else (cands[0] if cands else None)
        if cands or m:
            opts.append(("tap", "A threaded hole - drill and tap it",
                         "Drilled at the tap drill size and tapped in the same setup, through printed sleeves. "
                         "Pick the thread below (the closest to this hole come first)."))
        slot_end = bool(hs[0].open_side)
        ream = None if (th or m or slot_end) else TL.match_diameter(lib, "Reamer", d, tol=0.1)
        if ream is not None and not hs[0].cbore_info:
            opts.append(("ream", "A reamed hole (an accurate fit)",
                         "Drilled undersize, then reamed with the %s - for dowel pins or a shaft."
                         % ream["name"].replace("Reamer ", "")))
        opts.append(("skip", "Skip them", "Leave these holes out of the program."))
        bits = []
        if any(h.csinks for h in hs):
            bits.append("countersunk")
        if any(h.cbore_info for h in hs):
            bits.append("counterbored")
        kind = "through" if all(h.through for h in hs) else ("blind" if not any(h.through for h in hs) else
                                                             "through / blind")
        text = "%d %s hole(s), %s%s, drilled from the %s." % (len(hs), kind, f(d),
                                                             (" (%s)" % ", ".join(bits)) if bits else "", side)
        if th:
            text += " They have a %s." % THR.describe_measured(th, units)
            if m:
                text += " That's %s." % m[0]["thread"]
            else:
                text += " No tap in the library matches it exactly - pick the closest below."
        elif m:
            text += " The model says they're threaded: %s (%s)." % (m[0]["thread"], m[1])
        elif sized and not slot_end:
            text += (" That's the tap drill size for %s - but a plain hole can't say if it's threaded." %
                     " / ".join(t["thread"] for t in sized[:2]))
        if slot_end:
            text = ("%d round end(s) of a slot, %s, from the %s: drilled to size first, while the slot is still "
                    "solid metal - the middle is cut out after, and the drill makes the round ends for you."
                    % (len(hs), f(d), side))
        title = ("Threaded hole(s) %s from the %s" % (m[0]["thread"], side) if m else
                 ("Slot end(s) %s from the %s" if slot_end else "Hole(s) %s from the %s") % (f(d), side))
        qs.append(_q("hole:%s:%.2f:%s" % (side, d, keys[0]), title, text, opts,
                     "tap" if m else "drill", faces=[fc for h in hs for fc in h.faces[:1]],
                     extra=dict(holes=keys, taps=[t["name"] for t in cands] or ([m[0]["name"]] if m else []),
                                tap=(tap0["name"] if tap0 else ""), thread=th,
                                reamer=ream["name"] if ream is not None else "")))
    allh = [h for hs in pl["holes"].values() for h in hs]
    for key, t, side, keys, text, sure in mill_holes(allh, lib):
        qs.append(_q(key, "Flat-bottom hole(s) from the %s" % side, text,
                     [("yes", "Mill them with the %s" % t["name"], ""), ("skip", "Skip them", "")],
                     "yes", extra=dict(holes=keys)))
    if pl.get("openings"):
        qs.append(_q("tubeslots", "%d slot(s) / window(s) through the tube's wall" % len(pl["openings"]),
                     "Chain drilled square through the wall from a sleeve round the tube, the webs broken, then "
                     "filed to the line in a window sleeve.",
                     [("yes", "Chain drill and file them", ""), ("skip", "Skip them", "")], "yes"))
    if rd and pl["flats"]:
        qs.append(_q("flats", "%d flat(s) on the round bar" % len(pl["flats"]),
                     "Flats are sawn at their walls and filed in a printed cradle.",
                     [("yes", "Saw and file them", ""), ("skip", "Skip them", "")], "yes",
                     faces=[fl["face"] for fl in pl["flats"]]))
    ol = pl.get("outline")
    if not rd and pl.get("plate") and ol and (ol[0] or ol[2]):
        sandable = not ol[0] and sand_only(job, pl)
        qs.append(_q("outline", "The plate's outline%s" % (" and %d window(s)" % ol[0] if ol[0] else ""),
                     ("The corners are only a little metal: filed straight to a printed template's edge (saw "
                      "each corner off close to the line first if you like)." if pl.get("outline_file") and not ol[0]
                      else "Cut round a printed template, then filed to its edge."),
                     [("yes", "File it" if pl.get("outline_file") and not ol[0] else "Cut it", "")] +
                     ([("sand", "Sand the round ends on a pivot (disc sander)",
                        "Saw each corner off close to the line, then swing the part on a pin through its hole "
                        "against the disc: perfectly round and centred on the hole. One printed plate + gauge.")]
                      if sandable else []) +
                     [("skip", "Skip it", "")], "yes"))
    return qs


def answer_value(q, answers):
    """The answer to one question: what was chosen, or its default."""
    a = (answers or {}).get(q["key"])
    vals = [o[0] for o in q["options"]]
    if a is None:
        return q["default"]
    base = str(a).split(":", 1)[0]
    return a if base in vals else q["default"]


def summary(job, answers):
    """[(question title, the choice in words)] - the walk-through's last page."""
    out = []
    for q in questions(job):
        a = answer_value(q, answers)
        base, _, tool = str(a).partition(":")
        label = next((o[1] for o in q["options"] if o[0] == base), a)
        if base == "tap":
            label += " - " + (tool or q["extra"].get("tap") or "?").replace("Tap ", "")
        out.append((q["title"], label))
    return out


# ====================================================================== adding them

def add_suggested(job, only=None, answers=None):
    """Add the ticked groups' operations (None = every group ticked by default). Earlier suggested operations of
    those groups are replaced; your own are kept, and a kind of operation you already added isn't added again.
    answers = the walk-through's {question key: value} (see questions()) - given, it decides instead of `only`:
    each side / step's finish, each hole group's drill / tap (which) / ream / skip, and what's skipped.
    No jigs are generated. Returns the operations made."""
    pl, stock, rework = job_plan(job)
    if rework and STK.misfit(job.Stock):
        return []                   # a moved copy / added metal: planning against it cuts into the part
    qs, ans = None, {}
    if answers is not None:
        qs = questions(job)
        ans = {q["key"]: answer_value(q, answers) for q in qs}
        on = lambda pre: any(k.startswith(pre) and v != "skip" for k, v in ans.items())
        only = [k for k, pre in (("cutoff", "cutoff"), ("size", "size:"), ("shaping", "feature:"),
                                 ("holes", "hole:"), ("flats", "flats"), ("outline", "outline"),
                                 ("tubeslots", "tubeslots")) if on(pre)]
        only += [k for k, v in ans.items() if k.startswith("mill:") and v != "skip"]
        if any(k.startswith("hole:") for k in ans):
            only += ["tap:", "ream:"]           # their earlier auto operations make way for the answers'
    if only is None:
        only = [k for k, _, on in groups(job) if on]
    only = list(only)

    def want(k):
        return k in only

    replace = set()
    for k in only:
        replace.update(GROUP_KINDS.get(k.split(":")[0], ()))
    mine = {type(o.Proxy) for o in program.operations(job) if not o.AutoCreated}
    for o in program.operations(job):
        if o.AutoCreated and type(o.Proxy) in replace:
            program.remove(job, o)
    keep_auto = [o for o in program.operations(job) if o.AutoCreated]
    for o in keep_auto:
        o.AutoCreated = False                    # so Auto-program below doesn't clear them
    lib = TL.load()
    saw = TL.find(lib, TL.HACKSAW)
    rd = pl["round"]
    made = []
    if not rd and not rework and want("cutoff") and OPS.Cutoff not in mine and length_ends(job) is not None:
        # cut to length first: both ends get finished from one jig, and every later jig stops on a finished end
        made.append(program.add(job, OPS.Cutoff, tool=saw, auto=True))
        made[-1].Proxy.fix_direction(made[-1])
        made[-1].AutoCreated = False
    if not rd and (want("size") or want("size-file")):
        # square the bar to the part's size first: every jig then fits the finished outline
        for side, extra, face in _size_plan(job, rework):
            a = ans.get("size:" + side)
            if a == "skip":
                continue
            fin = FINISH_OF.get(a, JSAW.SAW_FILE)
            # a saw block either way: with little to take off it's a file-only block (its top IS the line)
            made.append(program.add(job, OPS.SawCut, side, tool=saw, faces=[face], auto=True))
            try:
                made[-1].Finish = fin
            except Exception:
                pass
            filed = fin == JSAW.FILE_ONLY or extra < (JSAW.SAW_THINNEST if fin == JSAW.SAW_ONLY else JSAW.FILE_UNDER)
            made[-1].Label = made[-1].Label.replace("Saw cut", "File to size" if filed else "Saw to size")
        for o in made:
            o.AutoCreated = False                # kept by Auto-program below; marked again at the end
    if not rd and pl["features"] and want("shaping"):
        # steps / pockets: shop_order puts them after the holes, so their templates can pin into the holes
        made += _add_features(job, pl["features"], mine, saw, lib, ans if answers is not None else None)
        for o in made:
            o.AutoCreated = False
    if pl["holes"] and want("holes"):
        # your own hole operations keep their holes; every other hole still gets drilled (one drill picked by
        # hand used to stop the suggestions drilling any of the rest - "Not programmed" for them all)
        yours = program.made_by_you(job)
        allkeys = {h.key for hs in pl["holes"].values() for h in hs}
        if not yours:
            made += program.auto_program(job)
        elif allkeys - yours:
            made += program.auto_program(job, skip=yours)
    for o in made + keep_auto:
        o.AutoCreated = True
    if rd:
        if OPS.Cutoff not in mine and _round_extra(job, rd) > 2.5 and want("cutoff"):
            made.append(program.add(job, OPS.Cutoff, tool=saw, auto=True))
        for fl in pl["flats"] if want("flats") else []:
            d = _side(fl["normal"])
            if d is None:
                continue
            # the walls in saw blocks; the floor between them filed in the printed cradle (its rails at the floor's
            # height) - a flat between shoulders is out of a saw's reach
            if fl["walls"] and OPS.SawCut not in mine:
                made.append(program.add(job, OPS.SawCut, d, tool=saw, faces=fl["walls"], auto=True))
            if OPS.FileGuide not in mine:
                made.append(program.add(job, OPS.FileGuide, d, faces=[fl["face"]], auto=True))
    allh = [h for hs in pl["holes"].values() for h in hs]
    if want("holes"):
        dirs = [o.Direction for o in program.operations(job) if isinstance(o.Proxy, OPS.Drill)]
        side0 = dirs[0] if dirs else "+Z (Top)"
        if any(h.csinks for h in allh) and OPS.Countersink not in mine:
            # one per side the countersinks open to: a hole chamfered at both ends needs both done
            for side in csink_sides(allh) or [side0]:
                made.append(program.add(job, OPS.Countersink, side, tool=_countersink(lib, allh), auto=True))
        if OPS.Counterbore not in mine:
            # one operation per counterbore size: a piloted counterbore if you have one, else an end mill in a
            # steel bushing (Mill)
            # (a piloted counterbore only if its pilot fits the hole: one for the screw's clearance hole won't go
            # into a tap drill hole - a pocket over a threaded hole is the end mill's)
            sizes = sorted({(round(max(h.cbore_info, key=lambda c: c[0])[0], 2), round(h.diameter, 2))
                            for h in allh if h.cbore_info})
            for dcb, dh in sizes:
                cbs = [t for t in TL.of_kind(lib, "Counterbore") if abs(t["diameter"] - dcb) <= 0.3 and
                       (not t.get("pilot") or dh - 0.5 <= t["pilot"] <= dh + 0.05)]
                cb = min(cbs, key=lambda t: abs(t["diameter"] - dcb)) if cbs else None
                em = TL.match_diameter(lib, "End mill", dcb, tol=0.05) or _end_mill_over(lib, dcb)
                keys = [h.key for h in allh if h.cbore_info and abs(h.diameter - dh) < 0.01 and
                        abs(max(h.cbore_info, key=lambda c: c[0])[0] - dcb) < 0.01]
                if cb is not None or em is None:
                    made.append(program.add(job, OPS.Counterbore, hole_side(_hole(allh, keys[0])) or side0,
                                            tool=cb, holes=keys, auto=True))
                else:
                    o = program.add(job, OPS.MillBushing, hole_side(_hole(allh, keys[0])) or side0, tool=em,
                                    holes=keys, auto=True)
                    o.Label = o.Label.replace("Mill (bushing)", "Counterbore (end mill)")
                    made.append(o)
    if answers is not None:
        # the walk-through said, for each group of holes: plain, threaded (with this tap), reamed or skipped
        drop, skipped = [], []
        for q in qs:
            if not q["key"].startswith("hole:"):
                continue
            base, _, tname = ans[q["key"]].partition(":")
            keys = q["extra"]["holes"]
            if base == "skip":
                drop += keys
                skipped += keys                 # nor countersunk / counterbored: there's no hole
                continue
            if base not in ("tap", "ream"):
                continue
            t = TL.find(lib, tname or (q["extra"]["tap"] if base == "tap" else q["extra"]["reamer"]))
            if t is None:
                continue
            h0 = _hole(allh, keys[0])
            side = tap_side(h0) if base == "tap" else hole_side(h0)
            custom = None
            if side is None:
                # an angled hole (square to a slope): tapped / reamed along its own axis, like it's drilled - it
                # was tapped straight down (+Z) from the top
                ent = h0.best_entry(App.Vector(0, 0, 1))
                custom = ent[1] if ent else None
            made.append(program.add(job, OPS.Tap if base == "tap" else OPS.Ream, side or "+Z (Top)", custom,
                                    tool=t, holes=keys, auto=True))
            drop += keys                         # the tap / ream operation drills its own pilot
        _drop_from_drills(job, drop, made)
        _drop_from(job, skipped, made, (OPS.Countersink, OPS.Counterbore, OPS.MillBushing))
    # taps / reamers you ticked: their operation drills the right pilot, so the drill ops leave those holes
    try:
        modelled, _n, declined = THR.thread_features(job, allh, lib)
    except Exception:
        modelled, declined = {}, set()
    for key, kind, t, side, keys, text, _sure in [x for x in tap_ream(allh, lib, _units(job), modelled,
                                                                     getattr(job, "DrillSet", None), _my_drills(),
                                                                     declined)
                                                  if want(x[0]) and answers is None]:
        made.append(program.add(job, OPS.Tap if kind == "tap" else OPS.Ream, side, tool=t, holes=keys, auto=True))
        for d in [x for x in program.operations(job) if isinstance(x.Proxy, OPS.Drill) and x.HoleSelection == "Manual"]:
            left = [k for k in d.Holes if k not in keys]
            if left != list(d.Holes):
                if left:
                    d.Holes = left
                elif d.AutoCreated:
                    if d in made:
                        made.remove(d)
                    program.remove(job, d)
    if any(isinstance(o.Proxy, (OPS.Tap, OPS.Ream)) for o in made):
        # a drill op whose every hole a tap / ream now drills itself has nothing left: don't leave it behind
        try:
            job.Document.recompute()
            for d in [x for x in program.operations(job) if isinstance(x.Proxy, OPS.Drill) and x in made]:
                if str((d.Program or [""])[0]).startswith("(nothing left to drill here"):
                    made.remove(d)
                    program.remove(job, d)
        except Exception:
            pass
    # (after the holes: a slot's round ends are drilled first - the window sleeve's pins go into them)
    if pl.get("openings"):
        # slots / windows through a tube's wall: per side they face, a chain down their middle and a window sleeve
        sides = []
        for o in [o for o in pl.get("openings") or [] if not o.get("corner")] if want("tubeslots") else []:
            key = o["side"] if o["side"] != "Custom" else tuple(round(x, 4) for x in o["n"])
            if key not in [k for k, _ in sides]:
                sides.append((key, o))
        for key, o in sides:
            custom = o["n"] if o["side"] == "Custom" else None
            if OPS.ChainDrill not in mine:
                ch = program.add(job, OPS.ChainDrill, o["side"], custom=custom, auto=True)
                try:
                    job.Document.recompute()
                    if not ch.Proxy.make_steps(ch.Proxy.view(ch), "drill"):
                        program.remove(job, ch)       # the drilled ends take it all out: just file the webs
                        ch = None
                except Exception:
                    pass
                if ch is not None:
                    made.append(ch)
            if OPS.FileGuide not in mine:
                made.append(program.add(job, OPS.FileGuide, o["side"], custom=custom, auto=True))
    ol = pl.get("outline")
    if not rd and pl.get("plate") and ol and want("outline"):
        windows, curved, differs = ol
        side = {"X": "+X (Right)", "Y": "+Y (Back)", "Z": "+Z (Top)"}[pl["plate"]]
        if windows and OPS.ChainDrill not in mine:
            made.append(program.add(job, OPS.ChainDrill, side, auto=True))
        sand = ans.get("outline") == "sand" and not windows
        if sand and OPS.SanderRadius not in mine:
            made.append(program.add(job, OPS.SanderRadius, side, auto=True))
        if sand and sand_only(job, pl):
            differs = False                         # the disc finishes every round end: nothing to file
        straight_new = pl.get("outline_straight") if rework else None
        if rework and differs and straight_new and not curved and not pl.get("outline_file") and not sand:
            # a part you have: its new straight edges (a notch, a corner off) are sawn flush in a block and filed
            # like any step - no straightedge tool to measure
            if OPS.SawCut not in mine:
                made.append(program.add(job, OPS.SawCut, side, tool=saw, faces=list(straight_new), auto=True))
            differs = bool(pl.get("outline_curved"))
            curved = differs
        if differs and not pl.get("outline_file") and not sand:   # small corners only: the file does them
            cls = OPS.DremelProfile if curved else OPS.Straightedge
            if cls not in mine:
                th = {"X": _tbb(stock).XLength, "Y": _tbb(stock).YLength,
                      "Z": stock.BoundBox.ZLength}[pl["plate"]] if stock is not None else 0.0
                made.append(program.add(job, cls, side, auto=True,
                                        tool=_dremel_bit(job, lib, th) if cls is OPS.DremelProfile else
                                        _straightedge_tool(lib)))
        if (windows or differs) and OPS.FileGuide not in mine:
            made.append(program.add(job, OPS.FileGuide, side, auto=True))
    if rework and pl.get("slopes") and want("shaping") and OPS.SawCut not in mine:
        # sloped new faces (a V-notch's sides, a chamfer): sawn in a block tilted to the slope, a thin one
        # filed in its block instead (the saw plan decides)
        a = ans.get("feature:slopes")
        if a != "skip":
            made.append(program.add(job, OPS.SawCut, _slope_side(job, pl["slopes"]), tool=saw,
                                    faces=list(pl["slopes"]), auto=True))
            try:
                made[-1].Finish = FINISH_OF.get(a, JSAW.SAW_FILE)
            except Exception:
                pass
    for key, t, side, keys, text, _sure in [x for x in mill_holes(allh, lib) if want(x[0])]:
        made.append(program.add(job, OPS.MillBushing, side, tool=t, holes=keys, auto=True))
        for d in [x for x in program.operations(job) if isinstance(x.Proxy, OPS.Drill) and x.HoleSelection == "Manual"]:
            left = [k for k in d.Holes if k not in keys]          # the Mill operation drills these itself
            if left != list(d.Holes):
                if left:
                    d.Holes = left
                elif d.AutoCreated:
                    if d in made:
                        made.remove(d)
                    program.remove(job, d)
    shop_order(job, plate=bool(pl.get("plate")), round_bar=bool(rd))   # round bar too: cut to length first
    program.renumber(job)
    program.refresh_chain(job)
    if not rd and any(isinstance(o.Proxy, OPS.Countersink) for o in made):
        # whether a countersink's face is still under waste shows only once the chain is worked out: if one
        # is, it moves after the shaping that uncovers it
        try:
            job.Document.recompute()
            if any(isinstance(o.Proxy, OPS.Countersink) and _all_late(o) for o in program.operations(job)):
                shop_order(job, plate=bool(pl.get("plate")))
                program.renumber(job)
                program.refresh_chain(job)
        except Exception:
            pass
    return made


def _drop_from(job, keys, made, kinds):
    """Take these holes out of these kinds of operations (Manual hole lists); a suggested one left with nothing
    goes."""
    keys = set(keys)
    if not keys:
        return
    for o in [x for x in program.operations(job) if isinstance(x.Proxy, kinds)]:
        try:
            have = list(o.Holes) if o.HoleSelection == "Manual" else [x[0].key for x in o.Proxy.select(
                o.Proxy.view(o))]
        except Exception:
            continue
        left = [k for k in have if k not in keys]
        if left == have:
            continue
        if left:
            o.HoleSelection, o.Holes = "Manual", left
        elif o.AutoCreated:
            if o in made:
                made.remove(o)
            program.remove(job, o)


def _drop_from_drills(job, keys, made):
    """Take these holes out of the drill operations (a tap / ream drills them itself, or they're skipped); a
    suggested drill operation left with nothing goes."""
    keys = set(keys)
    if not keys:
        return
    for d in [x for x in program.operations(job) if isinstance(x.Proxy, OPS.Drill)]:
        try:
            if d.HoleSelection == "Manual":
                have = list(d.Holes)
            else:
                have = [x[0].key for x in d.Proxy.select(d.Proxy.view(d))]
        except Exception:
            continue
        left = [k for k in have if k not in keys]
        if left == have:
            continue
        if left:
            d.HoleSelection = "Manual"
            d.Holes = left
        elif d.AutoCreated:
            if d in made:
                made.remove(d)
            program.remove(job, d)


def _all_late(o):
    """A Countersink with a countersink on a face still under waste: it goes after the shaping that uncovers it
    (the others on it don't mind waiting) - then it's guided like any other."""
    try:
        return bool(o.Proxy._late(o.Proxy.view(o)))
    except Exception:
        return False


def _mill_over_tap(o, ops):
    """Does this Mill make a pocket / counterbore over a hole a Tap operation threads?"""
    try:
        mine = {x[0].key for x in o.Proxy.select(o.Proxy.view(o))}
        for t in ops:
            if isinstance(t.Proxy, OPS.Tap) and mine & {x[0].key for x in t.Proxy.select(t.Proxy.view(t))}:
                return True
    except Exception:
        pass
    return False


def _mill_late(o):
    try:
        return bool(o.Proxy.under_waste(o.Proxy.view(o)))
    except Exception:
        return False


def sand_only(job, pl):
    """Are the plate's round ends all on a hole to pivot on, and is that all there is to its outline (straight
    edges are the bar's own)? Then a disc sander on a pivot does the whole outline."""
    try:
        from ..jigs import sander as JS
        model = part_shape(job.Model)
        side = {"X": App.Vector(1, 0, 0), "Y": App.Vector(0, 1, 0), "Z": App.Vector(0, 0, 1)}[pl["plate"]]
        arcs = JS.radius_arcs(model, side)
        if not arcs or any(h is None for _, h in arcs):
            return False
        mb = _tbb(model)
        st = job.Stock.Shape.common(Part.makeBox(mb.XLength, mb.YLength, mb.ZLength,
                                                 App.Vector(mb.XMin, mb.YMin, mb.ZMin)))   # cut to length / size
        waste = st.cut(model).Volume
        return waste > 1e-3 and waste - JS.sanded_away(st, model, side).Volume < 0.5
    except Exception:
        return False


def shop_order(job, plate=False, round_bar=False):
    """Suggested operations run in shop order, also when their groups were added one at a time, so that every jig
    locates on something the earlier steps finished and its own cuts don't remove:
      cut to length / to size  - the ends and the factory faces become the datums;
      holes (drill, tap, ream, countersink, counterbore, mill) - drilled from those datums while the whole bar is
          still there to sit the drill jig on;
      shaping (steps, pockets, outline, windows, filing) - every template pins into those holes, so it can't
          shift when a cut takes away an edge it would otherwise have sat against;
      sander radius last - it pivots on a hole round the finished outline.
    On round bar the flats come before the holes: a round bar has no face to stop it turning, so the first flat
    is the datum - every later jig's cradle is the bar with that flat in it, and the holes come out square to it.
    Only suggested operations move."""
    ops = program.operations(job)
    shaping = (OPS.SawCut, OPS.DremelPocket) + (() if plate else (OPS.ChainDrill,))
    holes = (OPS.Drill, OPS.Tap, OPS.Ream, OPS.Countersink, OPS.Counterbore, OPS.Punch)

    def rank(o):
        if isinstance(o.Proxy, OPS.BlankTemplate):
            return -2
        if isinstance(o.Proxy, OPS.Cutoff):
            return -1                   # cut to length: every later jig stops on a finished end
        if "to size" in o.Label:
            return 0
        if isinstance(o.Proxy, OPS.Countersink) and _all_late(o):
            return 3.5                  # countersunk by hand once the saw cut has uncovered its face
        if isinstance(o.Proxy, holes):
            # drill, then ream (the reamed holes are the best pins for every later jig), tap, then the
            # countersinks / counterbores, which pin into the reamed holes
            return 1 + 0.1 * [OPS.Drill, OPS.Ream, OPS.Tap, OPS.Punch, OPS.Countersink,
                              OPS.Counterbore].index(type(o.Proxy))
        if isinstance(o.Proxy, OPS.MillBushing):
            # after the drilled / reamed holes it pins into, before the taps (a pocket over a tapped hole is milled
            # first: then the tap only threads the part below its floor); a pocket on a face still under waste
            # waits for the shaping that uncovers it
            return 3.5 if _mill_late(o) else (1.15 if _mill_over_tap(o, ops) else 2)
        if round_bar and isinstance(o.Proxy, (OPS.ChainDrill, OPS.FileGuide)) and not list(o.Faces or []):
            # a tube's slots / windows: after the holes - their round ends are drilled first, and the window
            # sleeve pins into them (the chain, then the filing)
            return 3 if isinstance(o.Proxy, OPS.ChainDrill) else 3.6
        if isinstance(o.Proxy, shaping + (OPS.FileGuide,)) and round_bar:
            return 0.5 if isinstance(o.Proxy, OPS.SawCut) else 0.6
        if isinstance(o.Proxy, shaping):
            return 3
        if isinstance(o.Proxy, OPS.SanderRadius):
            return 6
        return 4
    ops = program.operations(job)
    autos = [o for o in ops if o.AutoCreated]
    want = sorted(autos, key=lambda o: (rank(o), autos.index(o)))
    if want == autos:
        return
    it = iter(want)
    program.reorder(job, [next(it) if o.AutoCreated else o for o in ops])


def _dremel_bit(job, lib, depth=0.0):
    """A router bit for soft metals, a carbide cutter for steel; for a profile deeper than a Dremel bit reaches
    in a soft metal, a trim router's top-bearing pattern bit."""
    steel = materials.get(job.Material).steel
    bit = TL.find(lib, TL.CARBIDE) if steel else None
    if bit is None and not steel and depth > 0:
        deep = [t for t in TL.of_kind(lib, "Rotary bit (Dremel)") if t.get("max_depth", 0) >= depth and
                "carbide" not in t["name"].lower()]
        if deep and not any(t.get("max_depth", 0) >= depth for t in TL.of_kind(lib, "Rotary bit (Dremel)")
                            if "router bit" in t["name"].lower()):
            # the template sits on top of the part: a top-bearing pattern bit (a flush-trim bit's bearing is at
            # its tip, for a template underneath)
            top = [t for t in deep if "top bearing" in t["name"].lower() or "bushing" in t["name"].lower()]
            bit = min(top or deep, key=lambda t: t["max_depth"])
    if bit is None:
        bit = next((t for t in lib if t["kind"] == "Rotary bit (Dremel)" and "carbide" not in t["name"].lower()),
                   None) or next((t for t in lib if t["kind"] == "Rotary bit (Dremel)"), None)
    return bit


def _countersink(lib, holes):
    """The countersink whose angle matches the model's and whose body is big enough."""
    want = [c for h in holes for c in h.csinks]
    if not want:
        return None
    dmax = max(c[0] for c in want)
    ang = want[0][1]
    c = [t for t in TL.of_kind(lib, "Countersink") if t["diameter"] >= dmax - 0.01]
    return min(c, key=lambda t: (abs(t["angle"] - ang), t["diameter"])) if c else None


def _add_features(job, feats, mine, saw, lib, choice=None):
    """Saw cuts for steps the saw can reach, chain drill for the rest, Dremel pockets for pockets. choice = the
    walk-through's answers ("feature:step:<side>": saw_file / saw / file / skip, "feature:pocket:<side>":
    dremel / chain / skip)."""
    made = []
    bit = _dremel_bit(job, lib)
    stock, shape = job.Stock.Shape, part_shape(job.Model)
    by_dir = {}
    for ft in feats:
        by_dir.setdefault((ft["kind"], ft["D"]), []).append(ft)
    for (kind, d), fs in sorted(by_dir.items()):
        side = SIDE.get(d, "+Z (Top)")
        a = (choice or {}).get("feature:%s:%s" % (kind, side))
        if a == "skip":
            continue
        if kind == "pocket" and a == "chain":
            if OPS.ChainDrill not in mine:
                made.append(program.add(job, OPS.ChainDrill, side, faces=[ft["floor"] for ft in fs], auto=True))
            continue
        if kind == "step":
            names = []
            for ft in fs:
                names += [ft["floor"]] + [w for w in ft["walls"] if w not in names]
            names = list(dict.fromkeys(names))
            try:
                plan_, _ = JSAW.saw_plan(stock, shape, names, prefer=G.unit(fs[0]["normal"]))
            except Exception:
                plan_ = []
            ok = {e[0] for e in plan_}
            blocked = [ft["floor"] for ft in fs if ft["floor"] not in ok]
            if ok and OPS.SawCut not in mine:
                made.append(program.add(job, OPS.SawCut, side, tool=saw, faces=[n for n in names if n in ok],
                                        auto=True))
                if a in FINISH_OF:
                    try:
                        made[-1].Finish = FINISH_OF[a]
                    except Exception:
                        pass
            if blocked and OPS.ChainDrill not in mine:
                made.append(program.add(job, OPS.ChainDrill, side, faces=blocked, auto=True))
        else:
            reach = (bit.get("max_depth") if bit else None) or 8.0
            deep = [ft["floor"] for ft in fs if ft["depth"] > reach + 0.05]
            shallow = [ft["floor"] for ft in fs if ft["floor"] not in deep]
            if deep and OPS.ChainDrill not in mine:     # deeper than a Dremel bit reaches: drill the bulk out
                made.append(program.add(job, OPS.ChainDrill, side, faces=deep, auto=True))
            if shallow and OPS.DremelPocket not in mine:
                made.append(program.add(job, OPS.DremelPocket, side, tool=bit, faces=shallow, auto=True))
    return made
