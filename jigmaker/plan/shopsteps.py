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

JIG_STEP = {
    "blank": "%(j)s: hook it over a square factory corner of your sheet, clamp it, then mark or set the "
             "straightedge along its two far edges and cut the blank out. Deburr it and mark that corner - it is "
             "the datum corner for the other jigs.",
    "saw": "%(j)s: make the saw cuts with the printed fences, in the order on the sheet.",
    "cutoff": "%(j)s: slide the bar into the sleeve to the end stop and saw the part to length.",
    "drill": "%(j)s: %(fit)s, clamp, spot each hole, then drill %(what)s.",
    "punch": "%(j)s: centre-punch through the template holes.",
    "tap": "%(j)s: tap %(what)s with the tap guide (tap drill first if the sheet says so).",
    "ream": "%(j)s: ream %(what)s through the reamer guide.",
    "countersink": "%(j)s: countersink %(what)s - stop at the depth on the sheet.",
    "counterbore": "%(j)s: counterbore %(what)s - stop at the depth on the sheet.",
    "dremel-pocket": "%(j)s: clamp the template on and route the pocket(s) with the bushing against the opening, "
                     "in shallow passes%(start)s.",
    "dremel-profile": "%(j)s: route round the outline with the bushing against the template. The part comes free "
                      "on the last pass - clamp the part itself (not only the waste), or leave a thin skin and file "
                      "it off afterwards.",
    "straightedge": "%(j)s: set the straightedge against each template edge and cut with the grinder / jigsaw.",
    "file": "%(j)s: file down to the hardened guide - stop when the file skids on it.",
    "sander": "%(j)s: swing the part on the pivot against the sander to round the corners.",
}
LEAVES_ALLOWANCE = ("saw", "cutoff", "straightedge")


def stock_text(job):
    """The cut list in the job's units (a catalog size is a product name and stays as sold)."""
    st = job.Stock
    cl = getattr(st, "CutList", "") or ""
    units = getattr(job, "SheetUnits", "mm")
    if units != "inch" or st is None:
        return cl
    if st.StockType in ("Bounding box", "Cylinder"):
        try:
            b = st.Shape.BoundBox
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
        fit = "slide the jig onto the %s from the end (notch on your marked corner)" % blank
    elif jt == "Clamshell":
        fit = "close the two halves round the %s and %s" % (
            blank, "bolt them together, tightening evenly" if jig.ClampBolts != "None" else "clamp them together")
    elif JIG.locate_on_datum_edges(jig):
        fit = ("set the jig on the %s and push the %s hard into its corner - it locates on the two factory edges "
               "only (notch on your marked corner)" % (blank, blank))
    else:
        fit = "press the jig down over the %s (notch on your marked corner)" % blank
    pins = [p for p in jig.PegInfo if p.startswith(("printed peg", "loose pin"))]
    loose = sorted({p.split("push a ")[1].split(" drill")[0] for p in pins if "push a " in p})
    if loose:
        fit += ", push %s drill shanks / dowels through it into the existing holes to lock it in place" % \
            " / ".join(loose)
    elif pins:
        fit += ", seat its printed pegs in the existing holes"
    return fit


SIDE_TEXT = {"+X": "right side", "-X": "left side", "+Y": "back", "-Y": "front", "+Z": "top end", "-Z": "bottom end"}
OPPOSITE = {"+X": "-X", "-X": "+X", "+Y": "-Y", "-Y": "+Y", "+Z": "-Z", "-Z": "+Z"}


def _datum_sides(job):
    """Sides where the bar's own (factory) face is already the part's face - finished, never cut."""
    out = set()
    try:
        sb, mb = job.Stock.Shape.BoundBox, part_shape(job.Model).BoundBox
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
        bb = rem.BoundBox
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
    out = []
    st = job.Stock
    units = getattr(job, "SheetUnits", "mm")
    jigs = tree.jigs(job)
    has_blank = any(j.Family == "blank" for j in jigs)
    rework = STK.is_rework(st)
    blank = "part" if rework else "blank"
    if rework:
        out.append("Clean and deburr the part you're modifying - burrs stop the jig from seating.")
    elif not has_blank and STK.is_cut_from_bar(st):
        cl = stock_text(job) or "the stock size on this sheet"
        if materials.get(job.Material).hardenable and "round bar" in cl:
            cl = cl.replace("round bar", "O1 drill rod (round bar)")
        out.append("Cut the blank: %s. Square and deburr the ends." % cl)
    if jigs:
        out.append("Print the jigs (%s) and the fit-test coupon. Check the coupon fits before going on."
                   % ", ".join("J%d" % (i + 1) for i in range(len(jigs))))
        hw = ["J%d: %s" % (i + 1, n.split("hardware: ", 1)[1].split(" (")[0])
              for i, j in enumerate(jigs) for n in j.Notes if "hardware: " in n]
        if hw:
            out.append("Get the hardware: " + "; ".join(hw) + ".")
    if any(OPS.is_guide_family(j.Family) for j in jigs) and not has_blank:
        if not rework and str(st.Alignment).startswith("Flush") and st.StockType.startswith("Standard"):
            out.append("Mark the datum corner on the blank: the bar's square factory corner the part sits in (%s, as "
                       "you see the part in FreeCAD's front view). Those two factory edges are finished faces - "
                       "don't file them. It matches the notched corner of each drill jig." % STK.datum_corner(st).lower())
        else:
            out.append("Mark the datum corner on the %s (it matches the notched corner of each drill jig)." % blank)
    finished = {}                      # side ('+X'...) -> jig number that filed / sawed it to size
    datum = _datum_sides(job)
    for i, j in enumerate(jigs):
        fam = j.Family or "drill"
        lines = [l.split() for l in j.Program if l.startswith("N")]
        taps = [x[2] for x in lines if len(x) > 2 and x[1] == "TAP"]
        drilled = [x for x in lines if len(x) > 2 and x[1] != "TAP"]
        n = len(drilled) or len(lines)
        sizes = [d for d in j.DrillNames if d not in taps]
        what = ("%d hole%s (%s)" % (n, "" if n == 1 else "s", ", ".join(sizes))) if n else "the holes"
        if taps:
            what += ("; for the threaded hole%s: drop the printed bushing into the guide hole, drill the tap drill "
                     "through it, lift the bushing out and tap %s through the same guide hole by hand - keep "
                     "everything clamped, so the thread is square and centred on the hole"
                     % ("s" if len(taps) > 1 else "", " / ".join(dict.fromkeys(taps))))
        start = ("; drill a start hole in the middle of each through window first"
                 if any("right through" in l for o in j.Operations for l in o.Program) else "")
        line = JIG_STEP.get(fam, "%(j)s: see its section below.") % dict(
            j="J%d %s" % (i + 1, OPS.FAMILY_NAMES.get(fam, fam).lower()), what=what, start=start,
            fit=_fit(j, blank) if OPS.is_guide_family(fam) else "")
        to_size = [o for o in j.Operations if "to size" in o.Label]
        if to_size:
            line += " " + _to_size_note(to_size[0], i + 1, finished, datum, units)
        if fam in LEAVES_ALLOWANCE and not to_size:
            later = jigs[i + 1:]
            if later and later[0].Family in ("file", "dremel-profile", "sander"):
                line += " Leave the edges a little outside the line - the next jig takes them to size."
            else:
                line += (" File the cut faces down to the line before the next jig - it sits on them." if later
                         else " File the cut faces down to the line.")
        out.append(line)
    sides, inner = leftover.summary(job)
    L = (lambda v: '%.3f"' % (v / IN)) if units == "inch" else (lambda v: "%.2f mm" % v)
    if sides:
        line = ("Bring it to size: file / sand %s (the bar is bigger than the part there)."
                % ", ".join("%s off the %s" % (L(d), w) for w, d in sides))
        words = [w for w, _ in sides]
        both = any(a in words and b in words for a, b in (("top", "bottom"), ("back (+Y)", "front (-Y)")))
        if both and str(getattr(st, "Alignment", "")).startswith("Cent"):
            line += (" Tip: set the stock's Alignment to Flush and the part sits in one corner of the bar - then "
                     "there's only one face to file each way.")
        out.append(line)
    if inner > 1.0:
        adv = leftover.advice(job, inner, skip_hand=True)
        if adv:
            out.append(adv)
    if job.Model is not None:
        mb = part_shape(job.Model).BoundBox
        try:
            has_holes = bool(H.find_holes(part_shape(job.Model)))
        except Exception:
            has_holes = True
        out.append("Deburr every edge and check it: %s x %s x %s overall, then %s." % (
            L(mb.XLength), L(mb.YLength), L(mb.ZLength),
            "the hole positions against the tables below" if has_holes else
            "each size against the drawing (calipers / micrometer)"))
    out += materials.heat_treat_steps(job.Material)
    return [localize(x, units) for x in out]
