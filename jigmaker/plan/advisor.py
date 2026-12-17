"""The advisor: reads a part and says, in plain words, which operations it needs - and adds them only when you
press Add suggested operations (you tick which groups). Nothing is added or generated on its own."""
import FreeCAD as App

from ..doc import job as JOB
from ..doc import operations as OPS
from ..doc import stock as STK
from ..geom import base as G
from ..jigs import saw as JSAW
from ..shop import materials, tools as TL
from . import program
from .features import SIDE, plan
from ..doc.props import part_shape

# which operation kinds each group makes (pressing again replaces only the ticked groups' operations)
GROUP_KINDS = {"holes": (OPS.Drill, OPS.Countersink, OPS.Counterbore),
               "shaping": (OPS.SawCut, OPS.ChainDrill, OPS.DremelPocket),
               "flats": (OPS.SawCut, OPS.FileGuide),
               "outline": (OPS.ChainDrill, OPS.DremelProfile, OPS.Straightedge, OPS.FileGuide),
               "cutoff": (OPS.Cutoff,), "tap": (OPS.Tap,), "ream": (OPS.Ream,),
               "size": (OPS.SawCut,), "size-file": (OPS.FileGuide,)}


def _f(units):
    return (lambda mm: '%.3f"' % (mm / 25.4)) if units == "inch" else (lambda mm: "%.2f mm" % mm)


def _side(n):
    return G.direction_name(n)


# ====================================================================== reading the job

def job_plan(job):
    """(plan, stock shape or None, rework?) - the Stock is put back first if it was deleted."""
    try:
        JOB.heal(job)
    except Exception:
        pass
    st = job.Stock
    rework = STK.is_rework(st)
    try:
        stock = None if rework or st is None or st.Shape.isNull() else st.Shape
    except Exception:
        stock = None
    pl = plan(part_shape(job.Model), stock)
    if rework:
        pl["features"], pl["outline"] = [], None        # reworking a finished part: only its new holes
    return pl, stock, rework


def cutoff_room(job):
    """mm of bar past the part at its longest-overhanging end (0 when it isn't bar stock)."""
    st = job.Stock
    if st.Profile == "Plate / sheet" or not st.StockType.startswith("Standard"):
        return 0.0
    try:
        sb, mb = st.Shape.BoundBox, part_shape(job.Model).BoundBox
        return max(max(mb.XMin - sb.XMin, sb.XMax - mb.XMax), max(mb.YMin - sb.YMin, sb.YMax - mb.YMax),
                   max(mb.ZMin - sb.ZMin, sb.ZMax - mb.ZMax))
    except Exception:
        return 0.0


SAW_MIN = 3.0          # thinner than this, file it off instead of sawing
SIZE_MIN = 0.3         # less than this, leave it (a lick with a file while deburring)
SIDES = (("+X (Right)", 0, +1), ("-X (Left)", 0, -1), ("+Y (Back)", 1, +1), ("-Y (Front)", 1, -1),
         ("+Z (Top)", 2, +1), ("-Z (Bottom)", 2, -1))


def size_sides(job):
    """Where the stock is bigger than the part: [(side, mm extra, part face name)] - the faces to bring the
    stock down to (sawn when there's 3 mm or more, filed when less). Not for round parts or rework."""
    st = job.Stock
    if st is None or STK.is_rework(st) or st.Shape.isNull():
        return []
    shape = part_shape(job.Model)
    sb, mb = st.Shape.BoundBox, shape.BoundBox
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
            pos = (f.BoundBox.XMax, f.BoundBox.YMax, f.BoundBox.ZMax)[ax] if sgn > 0 else \
                (f.BoundBox.XMin, f.BoundBox.YMin, f.BoundBox.ZMin)[ax]
            if abs(pos - (phi[ax] if sgn > 0 else plo[ax])) > 0.01:
                continue
            if f.Area > area:
                best, area = "Face%d" % (i + 1), f.Area
        if best:
            out.append((side, extra, best))
    return out


def hole_side(h):
    ent = h.best_entry(App.Vector(0, 0, 1))
    return _side(ent[1]) if ent else None


def tap_ream(holes, lib=None):
    """Holes that look threaded or reamed: [(key, kind, tool, side, [hole keys], text, ticked)].
    Threads are ticked when the hole is modelled at a common thread's tap drill (or as a modelled thread);
    holes only near a thread's outside size, and reamer sizes, are offered unticked - only you know."""
    lib = lib if lib is not None else TL.load()
    groups = {}
    for h in holes:
        side = hole_side(h)
        if side is None:
            continue
        hit = TL.likely_thread(lib, h.diameter)
        if hit is not None and not hit[1] and not TL.is_common_thread(hit[0]):
            hit = None                                 # don't guess at rarely used threads
        if hit is not None:
            t, sure = hit
            kind = "tap"
        else:
            t, sure, kind = TL.match_diameter(lib, "Reamer", h.diameter, tol=0.02), False, "ream"
        if t is not None:
            g = groups.setdefault((kind, t["name"], side), [t, [], True])
            g[1].append(h)
            g[2] = g[2] and sure
    out = []
    for (kind, name, side), (t, hs, sure) in sorted(groups.items()):
        dia = ", ".join(sorted({"Ø%.2f" % h.diameter for h in hs}))
        if kind == "tap" and sure:
            text = ("Thread %d hole(s) (%s) %s from %s: drill %.2f mm and tap in one setup, square and centred "
                    "- untick if they're plain holes" % (len(hs), dia, t["thread"], side, t["tap_drill"]))
        elif kind == "tap":
            text = ("Thread %d hole(s) (%s) %s from %s? Their size is close to that thread - tick only if they "
                    "are threaded (they'll be drilled %.2f mm first)" % (len(hs), dia, t["thread"], side,
                                                                          t["tap_drill"]))
        else:
            text = ("Ream %d hole(s) (%s) from %s with the %s - tick only for an accurate fit (dowel pins, a "
                    "shaft): it drills undersize, then reams" % (len(hs), dia, side, name.replace("Reamer ", "")))
        out.append(("%s:%s:%s" % (kind, name, side), kind, t, side, [h.key for h in hs], text, sure))
    return out


# ====================================================================== advice in words

def advise(job):
    """Plain-words advice for a part (judged against the job's stock). Nothing is added."""
    pl, stock, rework = job_plan(job)
    f = _f(getattr(job, "SheetUnits", "mm"))
    out = []
    sx, sy, sz = pl["size"]
    rd = pl["round"]
    if rd:
        diam = sorted({round(2 * r, 3) for r, _, _ in rd["cyl"]}, reverse=True)
        out.append("A round part, Ø%s, %s long along %s. Stock: Round bar - drill rod at that diameter for a steel "
                   "part." % (f(diam[0]), f(max(sx, sy, sz)), rd["axis"] or "its axis"))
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
        if differs:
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
    if not out:
        out.append("A plain part: pick the stock size; file / sand it to size.")
    if rd:
        out.append("Pins, punches, firing pins and other small hard parts: O1 drill rod, hardened and tempered after "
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
    if sawn:
        out.append(("size", "Saw the stock to size: %s (then file to the line)" % "; ".join(
            "%s off the %s" % (f(x), word(side)) for side, x, _ in sawn), True))
    if filed:
        out.append(("size-file", "Filing guides to file %s exactly to size (big cradles, a lot of filament) - "
                    "untick to file to a scribed line by hand, as the setup sheet says" % "; ".join(
                        "%s off the %s" % (f(x), word(side)) for side, x, _ in filed), False))
    allh = [h for hs in pl["holes"].values() for h in hs]
    if allh:
        extra = [w for w, has in (("countersink", any(h.csinks for h in allh)),
                                  ("counterbore", any(h.cbore_info for h in allh))) if has]
        out.append(("holes", "Drill the %d hole(s) (%s)%s" % (
            len(allh), ", ".join(sorted({"Ø" + f(h.diameter) for h in allh})),
            (" and " + " + ".join(extra)) if extra else ""), True))
    rd = pl["round"]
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
            out.append(("cutoff", "Saw the part off the bar (cut-off sleeve)", True))
        if pl["flats"]:
            out.append(("flats", "Saw and file the %d flat(s)" % len(pl["flats"]), True))
    ol = pl.get("outline")
    if not rd and pl.get("plate") and ol and (ol[0] or ol[2]):
        out.append(("outline", "Cut the outline%s" % (" and %d window(s)" % ol[0] if ol[0] else ""), True))
    if not rd and not rework and cutoff_room(job) >= 3.0:
        out.append(("cutoff", "Saw the part off the bar last (cut-off sleeve)", True))
    for key, kind, t, side, keys, text, sure in tap_ream(allh):
        out.append((key, text, sure))
    return out


def _size_plan(job, rework):
    """size_sides without the bar end the cut-off saws off (when there's room for one)."""
    if rework:
        return []
    sides = size_sides(job)
    if cutoff_room(job) >= SAW_MIN:
        far = max(sides, key=lambda x: x[1]) if sides else None
        sides = [x for x in sides if x is not far]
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


# ====================================================================== adding them

def add_suggested(job, only=None):
    """Add the ticked groups' operations (None = every group ticked by default). Earlier suggested operations of
    those groups are replaced; your own are kept, and a kind of operation you already added isn't added again.
    No jigs are generated. Returns the operations made."""
    pl, stock, rework = job_plan(job)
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
    if not rd and (want("size") or want("size-file")):
        # square the bar to the part's size first: every jig then fits the finished outline
        for side, extra, face in _size_plan(job, rework):
            if extra >= SAW_MIN and want("size"):
                made.append(program.add(job, OPS.SawCut, side, tool=saw, faces=[face], auto=True))
                made[-1].Label = made[-1].Label.replace("Saw cut", "Saw to size")
            elif extra < SAW_MIN and want("size-file"):
                made.append(program.add(job, OPS.FileGuide, side, faces=[face], auto=True))
                made[-1].Label = made[-1].Label.replace("Filing guide", "File to size")
        for o in made:
            o.AutoCreated = False                # kept by Auto-program below; marked again at the end
    if not rd and pl["features"] and want("shaping"):
        # cut the steps / pockets first, while the bar is long and easy to hold: the drill jig then sits on them
        made += _add_features(job, pl["features"], mine, saw, lib)
        for o in made:
            o.AutoCreated = False
    if pl["holes"] and OPS.Drill not in mine and want("holes"):
        made += program.auto_program(job)
    for o in made + keep_auto:
        o.AutoCreated = True
    if rd:
        if OPS.Cutoff not in mine and _round_extra(job, rd) > 2.5 and want("cutoff"):
            made.append(program.add(job, OPS.Cutoff, tool=saw, auto=True))
        for fl in pl["flats"] if want("flats") else []:
            d = _side(fl["normal"])
            if d is None:
                continue
            if fl["walls"] and OPS.SawCut not in mine:
                made.append(program.add(job, OPS.SawCut, d, tool=saw, faces=fl["walls"], auto=True))
            if OPS.FileGuide not in mine:
                made.append(program.add(job, OPS.FileGuide, d, faces=[fl["face"]], auto=True))
    allh = [h for hs in pl["holes"].values() for h in hs]
    if want("holes"):
        for cls, has in ((OPS.Countersink, any(h.csinks for h in allh)),
                         (OPS.Counterbore, any(h.cbore_info for h in allh))):
            if has and cls not in mine:
                dirs = [o.Direction for o in program.operations(job) if isinstance(o.Proxy, OPS.Drill)]
                made.append(program.add(job, cls, dirs[0] if dirs else "+Z (Top)", auto=True))
    # taps / reamers you ticked: their operation drills the right pilot, so the drill ops leave those holes
    for key, kind, t, side, keys, text, _sure in [x for x in tap_ream(allh, lib) if want(x[0])]:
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
    ol = pl.get("outline")
    if not rd and pl.get("plate") and ol and want("outline"):
        windows, curved, differs = ol
        side = {"X": "+X (Right)", "Y": "+Y (Back)", "Z": "+Z (Top)"}[pl["plate"]]
        if windows and OPS.ChainDrill not in mine:
            made.append(program.add(job, OPS.ChainDrill, side, auto=True))
        if differs:
            cls = OPS.DremelProfile if curved else OPS.Straightedge
            if cls not in mine:
                made.append(program.add(job, cls, side, auto=True))
        if (windows or differs) and OPS.FileGuide not in mine:
            made.append(program.add(job, OPS.FileGuide, side, auto=True))
    if not rd and not rework and OPS.Cutoff not in mine and want("cutoff") and cutoff_room(job) >= 3.0:
        made.append(program.add(job, OPS.Cutoff, tool=saw, auto=True))
    if not rd:
        shop_order(job, plate=bool(pl.get("plate")))
    program.renumber(job)
    program.refresh_chain(job)
    return made


def shop_order(job, plate=False):
    """Suggested operations of a block / bar part run in shop order, also when their groups were added one at a
    time: shape the steps / pockets, then drill / tap / ream (the drill jig sits on the finished faces), then the
    rest, and the cut-off last (every other jig holds the long bar). Only suggested operations move."""
    shaping = (OPS.SawCut, OPS.DremelPocket) + (() if plate else (OPS.ChainDrill,))
    holes = (OPS.Drill, OPS.Tap, OPS.Ream, OPS.Countersink, OPS.Counterbore)

    def rank(o):
        if "to size" in o.Label:
            return 0
        if isinstance(o.Proxy, shaping):
            return 1
        if isinstance(o.Proxy, holes):
            return 2
        return 9 if isinstance(o.Proxy, OPS.Cutoff) else 5
    ops = program.operations(job)
    autos = [o for o in ops if o.AutoCreated]
    want = sorted(autos, key=lambda o: (rank(o), autos.index(o)))
    if want == autos:
        return
    it = iter(want)
    program.reorder(job, [next(it) if o.AutoCreated else o for o in ops])


def _add_features(job, feats, mine, saw, lib):
    """Saw cuts for steps the saw can reach, chain drill for the rest, Dremel pockets for pockets."""
    made = []
    steel = materials.get(job.Material).steel
    bit = TL.find(lib, TL.CARBIDE) if steel else None
    if bit is None:
        bit = next((t for t in lib if t["kind"] == "Rotary bit (Dremel)" and "carbide" not in t["name"].lower()),
                   None) or next((t for t in lib if t["kind"] == "Rotary bit (Dremel)"), None)
    stock, shape = job.Stock.Shape, part_shape(job.Model)
    by_dir = {}
    for ft in feats:
        by_dir.setdefault((ft["kind"], ft["D"]), []).append(ft)
    for (kind, d), fs in sorted(by_dir.items()):
        side = SIDE.get(d, "+Z (Top)")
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
