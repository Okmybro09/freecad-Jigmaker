"""A Jig: the printed piece(s) for one family of operations from one side (drill guide, saw fences, cut-off
sleeve, templates...). Made by Generate jigs from the program - comparable to CAM's post-processed output."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from ..jigs import guide as GD
from ..jigs import steps as STEP
from ..shop import bushings as BU, drills as DR, settings
from . import operations as OPS
from . import props as P
from . import stock as STK
from . import tree
from .props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402

STYLES = ["Auto", "Cap", "Sleeve", "Clamshell"]
GUIDE_STYLES = ["Thick plate (prints flat, no supports)", "Bosses (less plastic)"]
PEG_MODES = ["Auto", "Manual", "Off"]
PEG_STYLES = ["Printed pegs", "Loose pins (drill shank)"]
HALF_ALIGN = ["Printed pegs", "Dowel / bolt holes", "None"]
CLAMP_BOLTS = ["None", "M3", "M4", "M5", "M6", "#8", "#10", '1/4"']
LOCATE_ON = ["Auto", "All sides", "Datum edges only"]

# the jig's settings: (type, name, group, tooltip, default)
FIELDS = [
    ("App::PropertyEnumeration", "JigStyle", "Jig",
     "Auto: Sleeve for bar stock drilled from the side, otherwise Cap.\nCap: slips onto the stock from the drill "
     "side.\nSleeve: a tunnel the bar slides into to the end stop - flat base, round bar can't roll.\nClamshell: "
     "two halves enclose the whole stock (holes on several sides).", STYLES),
    ("App::PropertyEnumeration", "GuideStyle", "Guide",
     "Thick plate: the top is as thick as the guide length, so the jig prints top-down with no supports.\n"
     "Bosses: raised sleeves over each hole - less plastic.", GUIDE_STYLES),
    ("App::PropertyLength", "Clearance", "Fit", "Gap between stock and jig cavity", 0.25),
    ("App::PropertyLength", "HoleCompensation", "Fit", "Added to guide-hole radius (printer shrink / drill slop)", 0.1),
    ("App::PropertyEnumeration", "LocateOn", "Fit",
     "Auto: on the two datum (factory) edges only when the blank is cut with a Blank template (its other edges are "
     "hand-cut); otherwise on all sides", LOCATE_ON),
    ("App::PropertyBool", "TrimToHoles", "Fit",
     "Cap jigs: stop the jig a little past the last hole instead of covering the whole blank (less plastic, fewer "
     "tiles); it still locates on the datum end and the sides", True),
    ("App::PropertyLength", "WallThickness", "Jig", "Side wall / locating lip thickness", 4.0),
    ("App::PropertyLength", "TopThickness", "Jig", "Thickness of the plate over the stock", 4.0),
    ("App::PropertyLength", "CoverDepth", "Jig", "Cap: how far the lips come down the sides (0 = auto 60%)", 0.0),
    ("App::PropertyBool", "ClampTabs", "Jig", "Slotted tabs on the ends to bolt / clamp the jig to the table", False),
    ("App::PropertyLength", "ClampSlot", "Jig", "Width of the bolt slot in the clamp tabs", 7.0),
    ("App::PropertyBool", "DatumNotch", "Jig", "Cut a notch on the datum corner (the sheet measures X / Y from it)",
     True),
    ("App::PropertyBool", "EndStop", "Sleeve", "Close one end of the sleeve so the bar always stops in one place",
     True),
    ("App::PropertyLength", "SleeveMargin", "Sleeve", "How far the sleeve extends past the outermost holes", 15.0),
    ("App::PropertyLength", "GuideLength", "Guide", "Total guide length for the drill (wall + boss)", 12.0),
    ("App::PropertyLength", "MinStickout", "Guide", "Minimum boss height above the jig surface", 0.0),
    ("App::PropertyLength", "BossWall", "Guide", "Wall around each guide hole", 3.0),
    ("App::PropertyEnumeration", "Bushings", "Guide",
     "Printed guide holes: the drill runs in the plastic (free, fine for a few parts).\nSteel drill bushings: a "
     "hardened bushing for each drill is pressed into the jig (DIN 179 for metric drills, ANSI P for inch). They "
     "don't wear, keep the drill square and can be reused - the sheet lists the ones to buy. Mill jigs always use "
     "them.", BU.STYLES),
    ("App::PropertyEnumeration", "BushingLength", "Guide",
     "Steel bushings: which stock length to buy (longer = straighter holes, needs a thicker jig)", BU.LENGTHS),
    ("App::PropertyLength", "BushingOD", "Guide",
     "Advanced: one bushing outside diameter for every hole (0 = pick a catalogue bushing for each drill)", 0.0),
    ("App::PropertyLength", "BushingPressFit", "Guide",
     "How much smaller (per side) the printed hole is than the steel bushing, so it presses in tight. The fit "
     "coupon has a row to check it", 0.05),
    ("App::PropertyBool", "Hollow", "Guide",
     "Thick-plate jigs: hollow the plate from underneath, leaving ribs, a rim and a pad round every guide - much "
     "less plastic, still prints flat on its top with no supports", True),
    ("App::PropertyLength", "MinGuideWall", "Guide", "Warn when there is less plastic than this between guide holes",
     1.2),
    ("App::PropertyBool", "ExitHoles", "Guide",
     "Holes in the jig where through-drills come out, so the drill doesn't bite into the plastic", True),
    ("App::PropertyBool", "AutoSplit", "Guide",
     "Crowded guide holes are shared out over jigs A, B, C... instead of leaving thin plastic", True),
    ("App::PropertyEnumeration", "PegMode", "Pegs",
     "Locating pegs that drop into holes the part already has, or holes an earlier jig drilled, so the jig can't "
     "shift. Auto picks the holes farthest apart.", PEG_MODES),
    ("App::PropertyStringList", "PegHoles", "Pegs", "Manual mode: hole ids to peg into", []),
    ("App::PropertyEnumeration", "PegStyle", "Pegs",
     "Printed pegs (default): part of the jig - nothing to buy; they're made a little undersize (PegClearance) "
     "so they go in, and the jig can move that much. Loose pins: the jig gets a hole and you push the shank of the "
     "drill that made the hole through it into the part - tighter, and it reaches holes on a lower floor (used "
     "anyway where a printed peg can't reach, and on Sleeve jigs).", PEG_STYLES),
    ("App::PropertyInteger", "PegCount", "Pegs", "Auto mode: how many pegs", 2),
    ("App::PropertyLength", "PegLength", "Pegs", "How far pegs reach into their holes", 6.0),
    ("App::PropertyLength", "PegClearance", "Pegs", "Printed pegs are this much smaller (per side) than the hole",
     0.15),
    ("App::PropertyEnumeration", "HalfAlignment", "Clamshell",
     "How the two halves line up: printed pegs + sockets, or through holes for dowels / bolts", HALF_ALIGN),
    ("App::PropertyLength", "PinDiameter", "Clamshell", "Pegs / dowels that line up the two halves (0 = none)", 4.0),
    ("App::PropertyEnumeration", "ClampBolts", "Clamshell",
     "Bolt the halves together round the stock: lugs with a clearance hole and a hex nut pocket", CLAMP_BOLTS),
    ("App::PropertyInteger", "BoltCount", "Clamshell", "Bolts per long side (0 = auto: 2, or 3 if long)", 0),
    ("App::PropertyLength", "ClampGap", "Clamshell",
     "Gap between the halves so tightening the bolts grips the stock (0 = auto)", 0.0),
    ("App::PropertyBool", "KeyedHalves", "Clamshell", "One peg off-pattern: the halves only go together one way", True),
    ("App::PropertyBool", "PrySlots", "Clamshell", "Notches at the split to lever the halves apart", True),
    ("App::PropertyDistance", "SplitOffset", "Clamshell", "Shift the split plane from stock mid-height", 0.0),
    ("App::PropertyBool", "AutoSplitHeight", "Clamshell",
     "With SplitOffset 0: move the split off centre if it would run through a guide from the side", True),
    ("App::PropertyLength", "ExplodeDistance", "Clamshell", "Display gap between the halves", 10.0),
    ("App::PropertyLength", "TemplateThickness", "Template", "Thickness of router / filing / straightedge templates",
     6.0),
    ("App::PropertyBool", "Engrave", "Labels", "Engrave drill sizes and the jig number", True),
    ("App::PropertyLength", "LabelHeight", "Labels", "Height of engraved text", 3.5),
    ("App::PropertyLength", "EngraveDepth", "Labels", "Depth of engraved text", 0.6),
]
# jig settings per family (applied when the jig is made)
FAMILY_DEFAULTS = {
    "tap": dict(GuideLength=16.0), "ream": dict(GuideLength=16.0),
    "punch": dict(GuideLength=8.0, TopThickness=3.0, CoverDepth=3.0),
    "countersink": dict(GuideLength=10.0), "counterbore": dict(GuideLength=10.0),
    "mill": dict(Bushings="Steel drill bushings", GuideLength=12.0),
}
OUTPUTS = ["Program", "Warnings", "Notes", "PegInfo", "PieceNames", "DrillNames"]
NOTE_WORDS = ("printer bed", "hardware:", "hollowed underneath", "split moved", "split runs", "isn't under this jig", "trimmed to",
              "locates on the two datum")


class Jig(P.Proxy):
    ROLE = "jig"

    def setup(self, obj):
        P.add_part_link(obj, "Model", "Base", "Finished part")
        P.add(obj, "App::PropertyLink", "Stock", "Base", "Stock the jig fits")
        P.add(obj, "App::PropertyBool", "Active", "Base", "Include in post processing", True)
        P.add(obj, "App::PropertyEnumeration", "Direction", "Base", "Side the jig sits on", enum=G.DIRECTION_NAMES)
        P.add(obj, "App::PropertyVector", "CustomDirection", "Base", "Direction when Direction = Custom",
              App.Vector(0, 0, 1))
        P.add(obj, "App::PropertyLinkList", "Operations", "Program", "Operations this jig is for")
        P.add(obj, "App::PropertyString", "Family", "Program", "Kind of jig", "", readonly=True)
        P.add(obj, "App::PropertyString", "GroupKey", "Program", "Grouping key", "", hidden=True)
        P.add_all(obj, FIELDS)
        P.add(obj, "App::PropertyString", "JigType", "Output", "Jig style actually used", "", readonly=True)
        P.add(obj, "App::PropertyFloat", "PrintMass", "Output", "Estimated filament (g)", 0.0, readonly=True)
        P.add(obj, "App::PropertyString", "Summary", "Output", "One-line summary", "", readonly=True)
        for n in OUTPUTS:
            P.add(obj, "App::PropertyStringList", n, "Output", n, readonly=True)
        P.add(obj, "App::PropertyStringList", "BenchFrames", "Output",
              "Per piece: how it stands on the bench (for the steps view)", [], hidden=True)

    # ---------------------------------------------------------------- recompute
    def run(self, obj):
        if obj.Model is None or obj.Stock is None or not obj.Operations:
            return
        fam = obj.Family
        if OPS.is_guide_family(fam):
            self.build_guide(obj)
        else:
            self.build_template(obj)

    def build_guide(self, obj):
        steps = guide_steps(obj)
        p = params(obj)
        p["Pegs"] = pegs(obj, steps)
        stock = jig_stock(obj)
        shape, pieces, warnings = GD.build_jig(stock, steps, direction(obj), p)
        shape = G.drop_specks(shape)
        info = [w[6:] for w in warnings if w.startswith("INFO: ")]
        warnings = [w for w in warnings if not w.startswith("INFO: ")]
        obj.PegInfo = [i for i in info if not any(w in i for w in NOTE_WORDS)]
        names = p.get("_names", [])
        obj.PieceNames = names if len(names) == len(pieces) else []
        obj.JigType = GD.resolve_style(stock, direction(obj), p, steps)
        obj.Program = [STEP.program_line(s) for s in steps] or ["(no holes)"]
        obj.DrillNames = list(dict.fromkeys(s.drill_name for s in steps))
        obj.Warnings = warnings
        obj.PrintMass = round(settings.print_grams(shape), 1)
        n_holes = len({(s.hole.key if s.kind not in ("CHAIN", "CLEAR") else id(s)) for s in steps})
        n_taps = len({s.hole.key for s in steps if s.kind == "TAP"})
        obj.Summary = "%s jig: %d hole%s%s, %d drill size(s), %d piece(s), ~%.0f g filament" % (
            obj.JigType, n_holes, "" if n_holes == 1 else "s", (" (%d tapped)" % n_taps) if n_taps else "",
            len({s.drill_name for s in steps if s.kind != "TAP"}), len(pieces), obj.PrintMass)
        notes = [i for i in info if any(w in i for w in NOTE_WORDS)]
        if obj.JigType == "Clamshell":
            notes.append(clamshell_note(obj))
        passes = sorted({s.pass_ for s in steps})
        if len(passes) > 1:
            notes.insert(0, "%d jigs in this set (%s): drill every hole marked A with jig A, then swap to B%s"
                         % (len(passes), ", ".join(passes), ", then C..." if len(passes) > 2 else ""))
        obj.Notes = notes
        _in_job_units(obj)
        P.set_shape(obj, shape)

    def build_template(self, obj):
        op = obj.Operations[0]
        p = params(obj)
        p["TemplateThickness"] = P.num(obj.TemplateThickness)
        p["Pegs"] = pegs(obj, []) if obj.Family in ("dremel-profile", "file", "dremel-pocket") else []
        try:
            res = op.Proxy.template(op, jig_stock(obj), p)
        except Exception as ex:
            from ..jigs import JigResult
            res = JigResult(warnings=["Could not build the template: %s" % ex])
        shape = res.shape
        names = list(res.names)
        if res.ok:
            n0 = len(shape.Solids)
            shape = G.drop_specks(shape)
            if len(shape.Solids) != n0:
                names = []
        obj.PieceNames = names
        obj.BenchFrames = [frame_text(b) for b in res.bench] if len(res.bench) == len(shape.Solids) else []
        obj.PegInfo = [n for n in res.notes if n.startswith(("printed peg", "loose pin"))]
        obj.Notes = [n for n in res.notes if n not in obj.PegInfo]
        warns = list(res.warnings)
        if obj.Family in ("dremel-profile", "file") and len(obj.PegInfo) == 1 and not getattr(op, "Faces", None):
            # a plate on top of the part with one pin turns round that pin while you cut its outline
            warns.append("Only one locating pin under this template - it can turn round that pin while you cut. "
                         "Drill (or ream) a second hole before this step, far from the first, or set the pegs "
                         "to Manual and pick two.")
        obj.Warnings = warns
        _in_job_units(obj)
        obj.JigType = getattr(op.Proxy, "jig_type", lambda o: obj.Family)(op)
        obj.Program = list(op.Program)
        obj.DrillNames = []
        vol = shape.Volume if res.ok else 0.0
        obj.PrintMass = round(settings.print_grams(shape) if vol else 0.0, 1)
        obj.Summary = "%s, %d piece(s), ~%.0f g filament" % (op.Label, len(shape.Solids) if vol else 0, obj.PrintMass)
        P.set_shape(obj, shape)


# ====================================================================== what a jig is built from

def direction(jig):
    return G.direction_vector(jig.Direction, jig.CustomDirection)


def frame_text(pl):
    """A Placement as text (stored per piece in BenchFrames)."""
    b, q = pl.Base, pl.Rotation.Q
    return " ".join("%.9g" % x for x in (b.x, b.y, b.z) + tuple(q))


def frame_of(text):
    v = [float(x) for x in text.split()]
    return App.Placement(App.Vector(*v[:3]), App.Rotation(*v[3:7]))


def jig_stock(jig):
    """The stock as it is when this jig is used: earlier saw / router cuts already taken off. A part you're
    modifying (Existing solid) keeps its plain holes - a jig can peg into them - but its modelled threads are
    filled to the major diameter: a jig never goes into a thread, and building round a STEP part's spline thread
    faces took minutes a jig."""
    sh = None
    for op in jig.Operations or []:
        try:
            sh = OPS.work_stock(op)
        except Exception:
            pass
        break
    if sh is None:
        sh = jig.Stock.Shape
    try:
        if str(getattr(jig.Stock, "StockType", "")) in ("Existing solid", "Part - picked changes"):
            return _threads_filled(sh)
    except Exception:
        pass
    return sh


_FILLED = {}


def _threads_filled(sh):
    from ..geom import holes as H
    try:
        # where it is counts: by volume, area and face count alone the same part moved, tilted or copied got the
        # first one's stock - and its jig was built round a part somewhere else
        key = H.shape_key(sh)
    except Exception:
        return sh
    if key in _FILLED:
        return _FILLED[key]
    out = sh
    try:
        threaded = [h for h in H.find_holes(sh) if getattr(h, "thread", None) is not None or _spline_walls(sh, h)]
        if threaded:
            out = H.fill_holes(sh, threaded)       # only these: the plain holes stay open for pegs
    except Exception:
        out = sh
    if len(_FILLED) > 32:
        _FILLED.clear()
    _FILLED[key] = out
    return out


def _spline_walls(sh, h):
    for nm in h.faces:
        try:
            f = sh.Faces[int(nm[4:]) - 1]
            if f.Surface.__class__.__name__ not in ("Cylinder", "Cone", "Plane"):
                return True
        except Exception:
            pass
    return False



def locate_on_datum_edges(jig):
    """Only on the two datum (factory) edges? Auto does it when the blank is cut out with a Blank template
    (its other two edges are hand-cut, so they're not exact)."""
    mode = str(getattr(jig, "LocateOn", "Auto"))
    if mode.startswith("All"):
        return False
    if mode.startswith("Datum"):
        return True
    return any(isinstance(o.Proxy, OPS.BlankTemplate) and o.Active
               for o in tree.operations(tree.find_job(jig)))


def params(jig):
    """The jig's settings as the builders want them: plain floats / strings, plus the shop's."""
    p = {}
    for typ, name, group, tip, default in FIELDS:
        v = getattr(jig, name)
        if typ in ("App::PropertyLength", "App::PropertyDistance", "App::PropertyAngle", "App::PropertyFloat"):
            p[name] = P.num(v)
        elif typ == "App::PropertyInteger":
            p[name] = int(v)
        elif typ == "App::PropertyBool":
            p[name] = bool(v)
        else:
            p[name] = v if not isinstance(v, list) else list(v)
    p["BedX"], p["BedY"] = settings.bed()
    job = tree.find_job(jig)
    s = settings.get_all()
    p["DrillSet"] = getattr(job, "DrillSet", s["DrillSet"])
    p["DrillMatch"] = getattr(job, "DrillMatch", s["DrillMatch"])
    p["MyDrills"] = s["MyDrills"]
    p["DatumPoint"] = STK.datum_point(jig.Stock)
    p["DatumEdgesOnly"] = locate_on_datum_edges(jig)
    p["SetupTag"] = tree.jig_number(jig)
    return p


def guide_steps(jig):
    """The jig's guide steps: every step of its family from its operations, numbered (nearest neighbour
    inside each operation, operations in program order) and shared out over passes A, B..."""
    steps = []
    for op in jig.Operations:
        if op.Active:
            steps.extend(op.Proxy.steps(op, jig.Family))
    _number(steps, jig)
    p = params(jig)
    GD.assign_bushings(steps, p)
    GD.assign_passes(steps, p)
    return steps


def _number(steps, jig):
    frame = G.setup_frame(direction(jig), jig_stock(jig))
    sbb = _tbb(G.xform(jig_stock(jig), frame))
    cur = App.Vector(sbb.XMin, sbb.YMin, sbb.ZMax)
    groups = []
    for st in steps:
        if not groups or groups[-1][0] != st.op_label:
            groups.append((st.op_label, []))
        groups[-1][1].append(st)
    ordered = []
    for _, g in groups:
        if all(x.kind in ("CHAIN", "CLEAR") for x in g):
            ordered.extend(g)                 # keep the chain order round the outline
            if g:
                cur = frame.multVec(g[-1].entry)
            continue
        rest = list(g)
        while rest:
            nxt = min(rest, key=lambda x: (frame.multVec(x.entry) - cur).Length)
            rest.remove(nxt)
            ordered.append(nxt)
            cur = frame.multVec(nxt.entry)
    for i, st in enumerate(ordered):
        lp = frame.multVec(st.entry)
        st.local = App.Vector(lp.x - sbb.XMin, lp.y - sbb.YMin, lp.z - sbb.ZMax)
        st.number = i + 1
    steps[:] = ordered


# ---------------------------------------------------------------- locating pegs

def peg_candidates(jig, this_keys):
    """Holes a locating peg can use: ones the stock already has, or ones an earlier jig drills.
    [(hole, source)]"""
    job = tree.find_job(jig)
    stock = jig_stock(jig)
    earlier, size, tapped, reamed = {}, {}, set(), set()
    for j in tree.jigs(job):
        if j is jig:
            break
        if j.Active and OPS.is_guide_family(j.Family):
            for st in guide_steps(j):
                if st.kind in ("CHAIN", "CLEAR", "PUNCH"):
                    continue
                k = st.hole.key
                earlier[k] = "%s N%02d" % (tree.jig_number(j), st.number)
                if st.kind == "TAP":
                    tapped.add(k)
                elif st.kind in ("DRILL", "REAM"):
                    # the hole is as big as it has been drilled / reamed SO FAR - a hole that's reamed later is
                    # still its undersize pilot when this jig is used
                    size[k] = max(size.get(k, 0.0), st.drill_d)
                    if st.kind == "REAM":
                        reamed.add(k)
    out = []
    for h in H.find_holes(part_shape(jig.Model)):
        if h.key in this_keys or getattr(h, "open_side", False):
            continue
        try:
            if not H.still_to_drill(h, stock):
                out.append((h, "existing hole"))
                continue
        except Exception:
            pass
        if h.key in earlier and h.key not in tapped:     # threads are a poor locating fit
            h2 = _sized(h, size.get(h.key, h.diameter))
            h2.reamed = h.key in reamed
            out.append((h2, "hole from " + earlier[h.key]))
    return out


class _SizedHole(object):
    """A hole as it is when a jig is used (maybe still its pilot size)."""

    def __init__(self, h, d):
        self.__dict__.update(h.__dict__)
        self._h = h
        self.radius = 0.5 * d

    def __getattr__(self, n):
        return getattr(self._h, n)

    @property
    def diameter(self):
        return 2.0 * self.radius

    @property
    def length(self):
        return self._h.length

    def best_entry(self, pref):
        return self._h.best_entry(pref)

    def label(self, units="mm"):
        return self._h.label(units)


def _in_job_units(obj):
    """An inch job reads its jig's notes, pin notes and warnings with the inch size first - '0.059" (1.5 mm)' - in
    FreeCAD's panels as on the sheet (the jig builders write mm)."""
    try:
        from ..doc import tree
        from ..shop.units import localize
        u = getattr(tree.find_job(obj), "SheetUnits", "mm")
        if u != "inch":
            return
        for prop in ("Notes", "PegInfo", "Warnings"):
            v = list(getattr(obj, prop, []) or [])
            new = [localize(x, u) for x in v]
            if new != v:
                setattr(obj, prop, new)
    except Exception:
        pass


def _sized(h, d):
    return _SizedHole(h, d)


def pegs(jig, steps):
    """Locating pegs for this jig: dicts for jigs.guide.build_jig."""
    if jig.PegMode == "Off":
        return []
    D = direction(jig)
    this = {st.hole.key for st in steps}
    job = tree.find_job(jig)
    s = settings.get_all()
    dset = getattr(job, "DrillSet", s["DrillSet"])
    lim = math.cos(math.radians(30.0))
    cands = []
    for h, src in peg_candidates(jig, this):
        if jig.PegMode == "Manual" and h.key not in jig.PegHoles:
            continue
        ent = h.best_entry(D)
        if ent is None:
            continue
        e_part, d, bottom = ent
        side = jig.PegMode == "Auto" and d.dot(D) < lim
        if side and d.dot(D) < -0.01:
            continue                        # faces away from the jig
        entry = e_part
        if src != "existing hole":          # the stock doesn't have the hole yet: find its surface
            seg = H.first_segment(jig_stock(jig), bottom + d * 1e-3, d, 0.05)
            if seg:
                entry = bottom + d * (1e-3 + seg[1])
        # a counterbore (or a countersink) on the side the peg comes in from is air: the peg has to reach past it
        # to locate in the hole itself
        skip = 0.0
        try:
            te = (entry - h.center).dot(h.axis)
            for dcb, c0, c1 in getattr(h, "cbore_info", []) or []:
                if min(abs(te - c0), abs(te - c1)) < 0.1:
                    skip = max(skip, abs(c1 - c0))
        except Exception:
            skip = 0.0
        cands.append(dict(key=h.key, entry=entry, dir=d, radius=h.radius, depth=h.length, skip=skip,
                          label=peg_label(h, src, job), pin_name=DR.snap(h.diameter, dset, "Next smaller",
                                                                         s["MyDrills"])[0],
                          reamed=bool(getattr(h, "reamed", False)),
                          optional=side, auto=jig.PegMode == "Auto"))
    if jig.PegMode == "Auto":
        facing = [c for c in cands if not c["optional"]]
        pool = facing if facing else cands
        good = [c for c in pool if c.get("reamed")]       # reamed holes locate best (an H7 fit on the pin)
        n = max(0, int(jig.PegCount))
        cands = _spread(good, n) if len(good) >= n else _spread(pool, n)
    return cands


def _spread(cands, n):
    """n candidates as far apart as possible."""
    if len(cands) <= n:
        return cands
    if n <= 0:
        return []
    best = max(((a, b) for i, a in enumerate(cands) for b in cands[i + 1:]),
               key=lambda ab: (ab[0]["entry"] - ab[1]["entry"]).Length)
    chosen = list(best)[:n]
    while len(chosen) < n:
        chosen.append(max((c for c in cands if c not in chosen),
                          key=lambda c: min((c["entry"] - q["entry"]).Length for q in chosen)))
    return chosen


def peg_label(h, src, job):
    """'the Ø0.378" hole (drilled with J1, N01)' - words you can match on the part."""
    inch = getattr(job, "SheetUnits", "mm") == "inch"
    dia = ('Ø%.3f"' % (h.diameter / 25.4)) if inch else ("Ø%.2f mm" % h.diameter)
    if src.startswith("hole from "):
        j, _, n = src[len("hole from "):].rpartition(" ")
        return "the %s hole (drilled with %s, %s)" % (dia, j, n)
    return "the %s hole (%s)" % (dia, src)


def clamshell_note(jig):
    """How to load and close a clamshell, worded for how this one is built."""
    s = "put the stock in the bottom half, close the top half over it"
    if jig.HalfAlignment.startswith("Printed") and P.num(jig.PinDiameter) > 0:
        s += (" (pegs into sockets - one peg is off-pattern, so it only fits one way round)" if jig.KeyedHalves
              else " (pegs into sockets)")
    elif jig.HalfAlignment.startswith("Dowel"):
        s += ", push dowels / drill shanks through the corner holes"
    if jig.ClampBolts != "None":
        s += ("; drop a nut into each hex pocket under the bottom half, put the bolts in from the top and tighten "
              "them evenly, a little at a time, until the stock can't move - the halves stop short of touching")
    else:
        s += "; clamp the two halves together over the guides (or set Clamp bolts to have it bolt together)"
    if jig.PrySlots:
        s += ". Lever it open with a screwdriver in the slots at the ends"
    if jig.ExitHoles:
        s += ". Through-holes come out into the holes in the bottom half - keep the drill out of the plastic"
    return s[0].upper() + s[1:] + "."


def apply_shop_defaults(jig):
    """Your printer's fit (from the test coupon) and label choice, from Settings."""
    for k in ("Clearance", "HoleCompensation"):
        try:
            setattr(jig, k, float(settings.get(k)))
        except (ValueError, TypeError):
            pass
    jig.Engrave = settings.get("Engrave") not in ("0", "False", "false", "")
    if settings.get("Bushings") in BU.STYLES:
        jig.Bushings = settings.get("Bushings")


def make(job, family, direction_name, custom=None):
    doc = job.Document
    j = doc.addObject("Part::FeaturePython", "Jig")
    Jig(j)
    j.Model, j.Stock = job.Model, job.Stock
    apply_shop_defaults(j)
    if custom is not None:
        j.Direction, j.CustomDirection = "Custom", custom
    else:
        j.Direction = direction_name
    j.Family = family
    for k, v in FAMILY_DEFAULTS.get(family, {}).items():
        setattr(j, k, v)
    P.view_provider(j, "VPJig")
    return j


def empty_shape():
    return Part.Shape()
