"""The whole job as a numbered shop checklist, from bar to finished part."""
from ..doc import jig as JIG
from ..doc import operations as OPS
from ..doc import stock as STK
from ..doc import tree
from ..geom import holes as H
from ..shop import materials
from ..shop.units import IN, localize
from . import leftover
from ..doc.props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402

JIG_STEP = {
    "blank": "%(j)s: hook it over a square factory corner of your sheet, clamp it, then mark or set the "
             "straightedge along its two far edges and cut the blank out. Deburr it and mark that corner - it is "
             "the datum corner for the other jigs.",
    "saw": "%(j)s: %(sawhow)s",
    "cutoff": "%(j)s: %(cut)s. Check each end with the square - every later jig stops on these finished ends.",
    "drill": "%(j)s: %(fit)s, clamp, spot each hole, then drill %(what)s.",
    "punch": "%(j)s: centre-punch through the template holes, take the template off, then drill each hole on the "
             "drill press - part clamped in the vise with that face up, sizes and depths in the table below. "
             "(About 0.3 mm accurate: use a drill guide where it matters.)",
    "tap": "%(j)s: tap %(what)s with the tap guide (tap drill first if the sheet says so).",
    "ream": "%(j)s: ream %(what)s through the reamer guide.",
    "countersink": "%(j)s: countersink %(what)s - stop at the depth on the sheet.",
    "counterbore": "%(j)s: counterbore %(what)s - stop at the depth on the sheet.",
    "mill": "%(j)s: with its steel bushing(s) pressed in, %(fit)s. The jig and part move together on the drill "
            "press table from hole to hole, so keep the part pushed into the jig (pegs seated, or a small clamp "
            "holding the two together). %(mill)s",
    "dremel-pocket": "%(j)s: clamp the template on and route the pocket(s) with the bushing against the opening, "
                     "in shallow passes%(start)s.",
    "dremel-profile": "%(j)s: route round the outline with the bushing (or the bit's bearing) against the template, "
                      "in light passes. Where the part can come free on the last pass, clamp the part itself (not "
                      "only the waste), or leave a thin skin and file it off afterwards.",
    "straightedge": "%(j)s: set the straightedge against each template edge and cut with the grinder / jigsaw.",
    "file": "%(j)s: file down to the printed guide - stop as soon as the file touches the plastic (go gently at the end).",
    "sander": "%(j)s: swing the part on the pivot against the sander to round the corners.",
}
BLANK_ON_BAR = ("%(j)s: hook it over the end and a factory edge of the long bar, clamp it and scribe along its far "
                "edge, then saw the blank off just outside the line. It only has to be a little long - the length "
                "jig sets the real length.")
LEAVES_ALLOWANCE = ("saw", "straightedge")
MILL_SET_DEPTH = ("motor off: slip the shaft collar loosely onto the end mill's shank, put the end mill in the "
                  "chuck and lower it through the bushing until it touches the part; lock the quill. Lay the "
                  "printed depth spacer for that hole round the shank on the bushing, slide the collar down onto it "
                  "and tighten it; take the spacer away and unlock the quill")
MILL_HOW = ("One hole at a time: %s" + MILL_SET_DEPTH + ". Motor on: plunge until the collar lands on the bushing - "
            "a little at a time, lifting out to clear the chips, with cutting fluid. Only ever straight down. Then "
            "unclamp the jig (not the part) and move on to the next hole.")
MILL_ALIGN_DRILL = ("slide the jig until the tool drops through that hole's bushing and clamp it to the table "
                    "there - for a hole that's drilled out first, that's the drill through the printed sleeve: drill "
                    "it to the drill's depth stop and lift the sleeve out (the jig stays clamped); then ")
MILL_ALIGN_MILL = ("slide the jig until the end mill drops through that hole's bushing and clamp it to the table "
                   "there; ")
STAGES = ("Buy", "Print", "Get ready", "Cut to length", "Cut to size", "Shape", "Drill and tap", "Mill", "Finish and check")


def _cut_how(jig):
    """The length jig's saw / file plan for each end, as its slots really are."""
    for o in jig.Operations:
        px = getattr(o, "Proxy", None)
        if isinstance(px, OPS.Cutoff):
            try:
                return px.how_to(px.view(o))
            except Exception:
                break
    return "saw with the blade pressed on the slot's outer wall, then file each end down to its line"


def _saw_how(jig):
    """A saw jig's own notes (one line per block, in order), or the fences' line."""
    if getattr(jig, "BenchFrames", None) and any(str(n).startswith("cut") for n in (jig.PieceNames or [])):
        return " ".join(n.rstrip(".") + "." for n in jig.Notes)
    return "make the saw cuts with the printed fences, in the order on the sheet."


def stage_of(jig):
    """Which stage of the job a jig belongs to."""
    fam = jig.Family or "drill"
    if fam == "cutoff":
        return "Cut to length"
    if fam == "blank":
        try:
            st = tree.find_job(jig).Stock
            if STK.is_cut_from_bar(st) and getattr(st, "Profile", "") != "Plate / sheet":
                return "Cut to length"          # on a bar it only marks where to saw the blank off
        except Exception:
            pass
    if fam == "blank" or any("to size" in o.Label for o in jig.Operations):
        return "Cut to size"
    if fam == "mill":
        return "Mill"
    if OPS.is_guide_family(fam):
        return "Drill and tap"
    return "Shape"


def stock_text(job):
    """The cut list in the job's units (a catalog size is a product name and stays as sold)."""
    st = job.Stock
    cl = getattr(st, "CutList", "") or ""
    units = getattr(job, "SheetUnits", "mm")
    if units != "inch" or st is None:
        return cl
    if st.StockType in ("Bounding box", "Cylinder"):
        try:
            b = _tbb(st.Shape)
            return ("Round bar " if st.StockType == "Cylinder" else "Block ") + \
                " x ".join('%.3f"' % (v / IN) for v in (b.XLength, b.YLength, b.ZLength))
        except Exception:
            return cl
    if ", cut to " in cl:
        name, rest = cl.split(", cut to ", 1)
        return name + ", cut to " + localize(rest, units)
    return localize(cl, units)


def _fit(jig, blank):
    jt = jig.JigType or jig.JigStyle
    if jt == "Sleeve":
        fit = ("slide the jig onto the %s from the end (notch on your marked corner), push the %s against the end "
               "stop and the notched side so the clearance can't let it shift" % (blank, blank))
    elif jt == "Clamshell":
        fit = "close the two halves round the %s and %s" % (
            blank, "bolt them together, tightening evenly" if jig.ClampBolts != "None" else "clamp them together")
    elif JIG.locate_on_datum_edges(jig):
        fit = ("set the jig on the %s and push the %s hard into its corner - it locates on the two factory edges "
               "only (notch on your marked corner)" % (blank, blank))
    else:
        fit = ("press the jig down over the %s (notch on your marked corner) and push the %s into that corner so "
               "the clearance can't let it shift" % (blank, blank))
    pins = [p for p in jig.PegInfo if p.startswith(("printed peg", "loose pin"))]
    loose = sorted({p.split("push a ")[1].split(" drill")[0] for p in pins if "push a " in p})
    if loose:
        fit += (", push %s drill shanks / dowels through it into the holes drilled earlier - they set the position"
                % " / ".join(loose))
    elif pins:
        fit += ", seat its printed pegs in the existing holes"
    keys = [p for p in jig.PegInfo if p.startswith("key pin")]
    if keys:
        fit += "; " + keys[0][len("key pin: "):]
    return fit


SIDE_TEXT = {"+X": "right side", "-X": "left side", "+Y": "back", "-Y": "front", "+Z": "top end", "-Z": "bottom end"}
OPPOSITE = {"+X": "-X", "-X": "+X", "+Y": "-Y", "-Y": "+Y", "+Z": "-Z", "-Z": "+Z"}


def _datum_sides(job):
    """Sides where the bar's own (factory) face is already the part's face - finished, never cut."""
    out = set()
    try:
        sb, mb = _tbb(job.Stock.Shape), _tbb(part_shape(job.Model))
        for ax in "XYZ":
            if abs(getattr(sb, ax + "Min") - getattr(mb, ax + "Min")) < 0.05:
                out.add("-" + ax)
            if abs(getattr(sb, ax + "Max") - getattr(mb, ax + "Max")) < 0.05:
                out.add("+" + ax)
    except Exception:
        pass
    return out


def _to_size_note(op, n, finished, datum, units):
    """What the bar sits on in a cut-to-size jig - and so what the size is measured from."""
    side = op.Direction.split(" ")[0]
    opp = OPPOSITE.get(side, "")
    rem = op.Shape
    try:
        ax = "XYZ".index(side[1])
        bb = _tbb(rem)
        mm = (bb.XLength, bb.YLength, bb.ZLength)[ax]
        amount = ('%.3f"' % (mm / IN)) if units == "inch" else "%.2f mm" % mm
    except Exception:
        amount = ""
    head = "This takes %s off the %s." % (amount, SIDE_TEXT.get(side, side)) if amount else ""
    if opp in finished:
        ref = ("The bar sits on the %s you finished with J%d, so this sets that size exactly - seat it firmly."
               % (SIDE_TEXT.get(opp, opp), finished[opp]))
    elif opp in datum:
        ref = ("The bar sits against its factory %s (a finished face), so this sets that size exactly."
               % SIDE_TEXT.get(opp, opp))
    else:
        ref = ("The bar sits on its rough %s here, so this cut just squares the %s; the jig for the %s sets the "
               "size from it." % (SIDE_TEXT.get(opp, opp), SIDE_TEXT.get(side, side), SIDE_TEXT.get(opp, opp)))
    finished[side] = n
    return "%s %s Do the cut-to-size jigs in order - each one fits the bar as the one before leaves it." % (head, ref)


def steps(job):
    """The whole job as one checklist (every stage's lines, in order)."""
    return [line for _, lines in stages(job) for line in lines]


def stages(job):
    """[(stage title, [lines])] in shop order: buy, print, cut to length, cut to size, shape, drill and tap,
    mill, finish and check. A stage comes back if the program goes back to it (the program's order rules)."""
    from . import shopping as SH
    out = []

    def add(title, line):
        if out and out[-1][0] == title:
            out[-1][1].append(line)
        else:
            out.append((title, [line]))

    st = job.Stock
    units = getattr(job, "SheetUnits", "mm")
    jigs = tree.jigs(job)
    has_blank = any(j.Family == "blank" for j in jigs)
    has_length = any(j.Family == "cutoff" for j in jigs)
    rework = STK.is_rework(st)
    blank = "part" if rework else "blank"
    cl = stock_text(job) or ""
    if materials.get(job.Material).hardenable and "round bar" in cl:
        cl = cl.replace("round bar", "O1 drill rod (round bar)")
    try:
        buy = SH.shopping(job, cl if (not rework and STK.is_cut_from_bar(st)) else "")
        for line in SH.lines(buy, units):
            add("Buy", line)
    except Exception:
        buy = None
    if jigs:
        add("Print", "Print the fit-test coupon first and check your drills slide through its holes - it sets the "
                     "guide hole size for your printer. Then print the jigs (%s)."
            % ", ".join("J%d" % (i + 1) for i in range(len(jigs))))
        if buy is not None and buy.bushings:
            add("Print", "Press the steel drill bushings into their jigs: square in the vise, a scrap of wood on top, "
                         "flush with the top of the guide. They sit on a printed ledge, so drilling can't push them "
                         "through. Too loose to stay put - a drop of CA glue; too tight - lower BushingPressFit.")
        if buy is not None and buy.end_mills:
            add("Print", "Sand each printed depth spacer to the thickness on the sheet, checking with calipers - "
                         "it sets the depth of the milled holes.")
    if rework:
        # their own heading: a part you have often has no cutting to length at all
        add("Get ready", "Clean and deburr the part you're modifying - burrs stop the jig from seating.")
        if jigs:
            add("Get ready", "Before you cut anything, try each jig on your part: it should go on without forcing "
                                 "and sit flat, with no rocking. If one doesn't, your part isn't quite like the model "
                                 "- measure it, fix the model and generate the jigs again.")
    elif not has_blank and STK.is_cut_from_bar(st):
        if has_length:
            add("Cut to length", "Saw a blank off the bar: %s (a tape measure is fine - the length jig sets the "
                                 "real length)." % (cl or "the stock size on this sheet"))
        else:
            add("Cut to length", "Cut the blank: %s. Square and deburr the ends." % (cl or "the stock size on this "
                                                                                     "sheet"))
    marked = False
    finished = {}                      # side ('+X'...) -> jig number that filed / sawed it to size
    datum = _datum_sides(job)
    for i, j in enumerate(jigs):
        fam = j.Family or "drill"
        stage = stage_of(j)
        if OPS.is_guide_family(fam) and not has_blank and not marked:
            marked = True
            if not rework and str(st.Alignment).startswith("Flush") and st.StockType.startswith("Standard"):
                add(stage, "Mark the datum corner on the blank: the bar's square factory corner the part sits in (%s, "
                           "as you see the part in FreeCAD's front view). Those two factory edges are finished faces "
                           "- don't file them. It matches the notched corner of each drill jig%s."
                    % (STK.datum_corner(st).lower(), " - and the end stop sits on the filed end" if has_length
                       else ""))
            else:
                add(stage, "Mark the datum corner on the %s (it matches the notched corner of each drill jig)."
                    % blank)
        lines = [l.split() for l in j.Program if l.startswith("N")]
        taps = [x[2] for x in lines if len(x) > 2 and x[1] == "TAP"]
        drilled = [x for x in lines if len(x) > 2 and x[1] not in ("TAP", "MILL")]
        n = len(drilled) or len(lines)
        sizes = [d for d in j.DrillNames if d not in taps]
        what = ("%d hole%s (%s)" % (n, "" if n == 1 else "s", ", ".join(sizes))) if n else "the holes"
        if taps:
            what += ("; for the threaded hole%s: drop the printed drill sleeve into the guide hole, drill the tap "
                     "drill through it, swap it for the tap sleeve and tap %s through it by hand - keep "
                     "everything clamped, so the thread is square and centred on the hole"
                     % ("s" if len(taps) > 1 else "", " / ".join(dict.fromkeys(taps))))
        start = ("; drill a start hole in the middle of each through window first"
                 if any("right through" in l for o in j.Operations for l in o.Program) else "")
        pre = any(len(x) > 2 and x[1] == "DRILL" for x in lines)
        mill = MILL_HOW % (MILL_ALIGN_DRILL if pre else MILL_ALIGN_MILL)
        tpl = JIG_STEP.get(fam, "%(j)s: see its section below.")
        if fam == "blank" and STK.is_cut_from_bar(st) and getattr(st, "Profile", "") != "Plate / sheet":
            tpl = BLANK_ON_BAR
        line = tpl % dict(
            j="J%d %s" % (i + 1, OPS.FAMILY_NAMES.get(fam, fam).lower()), what=what, start=start, mill=mill,
            cut=_cut_how(j), sawhow=_saw_how(j),
            fit=_fit(j, blank) if OPS.is_guide_family(fam) else "")
        to_size = [o for o in j.Operations if "to size" in o.Label]
        if to_size:
            line += " " + _to_size_note(to_size[0], i + 1, finished, datum, units)
        blocks = fam == "saw" and getattr(j, "BenchFrames", None)     # saw blocks file to the line on their spacers
        if fam in LEAVES_ALLOWANCE and not to_size and not blocks:
            later = jigs[i + 1:]
            if later and later[0].Family in ("file", "dremel-profile", "sander"):
                line += " Leave the edges a little outside the line - the next jig takes them to size."
            else:
                line += (" File the cut faces down to the line before the next jig - it sits on them." if later
                         else " File the cut faces down to the line.")
        if fam == "cutoff" and "finished end down" in line:     # a part you have, extra at one end only
            line = line.replace("Check each end with the square - every later jig stops on these finished ends.",
                                "Check the new end with the square - later jigs may stop on it.")
        add(stage, line)
    sides, inner = leftover.summary(job)
    L = (lambda v: '%.3f"' % (v / IN)) if units == "inch" else (lambda v: "%.2f mm" % v)
    fin = "Finish and check"
    if sides:
        line = ("Bring it to size: file / sand %s (the bar is bigger than the part there)."
                % ", ".join("%s off the %s" % (L(d), w) for w, d in sides))
        words = [w for w, _ in sides]
        both = any(a in words and b in words for a, b in (("top", "bottom"), ("back (+Y)", "front (-Y)")))
        if both and str(getattr(st, "Alignment", "")).startswith("Cent"):
            line += (" Tip: set the stock's Alignment to Flush and the part sits in one corner of the bar - then "
                     "there's only one face to file each way.")
        add(fin, line)
    if inner > 1.0:
        adv = leftover.advice(job, inner, skip_hand=True)
        if adv:
            add(fin, adv)
    if job.Model is not None:
        mb = _tbb(part_shape(job.Model))
        try:
            has_holes = bool(H.find_holes(part_shape(job.Model)))
        except Exception:
            has_holes = True
        add(fin, "Deburr every edge and check it: %s x %s x %s overall, then %s." % (
            L(mb.XLength), L(mb.YLength), L(mb.ZLength),
            "the hole positions against the tables below" if has_holes else
            "each size against the drawing (calipers / micrometer)"))
    for x in materials.heat_treat_steps(job.Material):
        add(fin, x)
    return [(t, [localize(x, units) for x in ls]) for t, ls in out]
