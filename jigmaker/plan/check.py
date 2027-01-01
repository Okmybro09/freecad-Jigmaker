"""Check job: look over a whole job and say what's wrong, what to watch and what's fine - and the problem report
to paste to whoever is helping."""
import math
import datetime
import platform
import sys

import FreeCAD as App
import Part

from .. import errors as ERR
from .. import log
from ..doc import jig as JIG
from ..doc import job as JOB
from ..doc import operations as OPS
from ..doc import props as P
from ..doc import simulation as SIM
from ..doc import tree
from ..doc import stock as STK
from ..geom import base as G
from ..jigs import guide as GD
from ..output import printing
from ..shop import drills as DR, materials, settings
from ..shop.units import capital, localize
from . import advisor, leftover
from .shopsteps import stock_text
from ..geom.bbox import tight as _tbb  # noqa: E402


def _ring_hit(solids, centre, d, r):
    """Is there jig material all round a guide hole at this point?"""
    a = G.unit(d)
    p = App.Vector(1, 0, 0) if abs(a.x) < 0.9 else App.Vector(0, 1, 0)
    u = G.unit(p - a * p.dot(a))
    v = a.cross(u)
    pts = [centre + (u * c + v * s) * (r + 0.8) for c, s in ((1, 0), (-1, 0), (0, 1), (0, -1))]
    return sum(1 for q in pts if any(sh.isInside(q, 1e-4, True) for sh in solids)) >= 3


def _closed_up(jig, solids):
    """A clamshell's halves as they sit on the part. They're shown apart (Show halves apart by, 10 mm by
    default), the top one up and the bottom one down along the setup's up direction - checked where they are
    shown, every guide hole of a clamshell looked 'missing' unless that gap was 0."""
    if (getattr(jig, "JigType", "") or getattr(jig, "JigStyle", "")) != "Clamshell":
        return solids
    try:
        ex = P.num(jig.ExplodeDistance)
    except Exception:
        ex = 0.0
    if ex <= 1e-9 or len(solids) < 2:
        return solids
    try:
        up = G.unit(G.setup_frame(JIG.direction(jig), JIG.jig_stock(jig)).inverse().Rotation.multVec(
            App.Vector(0, 0, 1)))
    except Exception:
        return solids
    # each piece's middle says which half it is (tiles of one half share its side)
    mids = [s.BoundBox.Center.dot(up) for s in solids]
    split = 0.5 * (max(mids) + min(mids))
    out = []
    for s, m in zip(solids, mids):
        c = s.copy()
        c.translate(up * (-ex if m > split else ex))
        out.append(c)
    return out


def guide_status(jig, st):
    """'ok', 'blocked' (plastic in the guide hole) or 'missing' (no guide around the hole)."""
    solids = jig.Shape.Solids
    if not solids:
        return "missing"
    solids = _closed_up(jig, solids)
    clr = P.num(jig.Clearance)
    try:
        r = GD.bore_radius(st, JIG.params(jig))
    except Exception:
        r = st.drill_d / 2 + P.num(jig.HoleCompensation)
    d = G.unit(st.direction)
    stock = JIG.jig_stock(jig)
    shift = App.Vector(_tbb(stock).XLength + 2 * P.num(jig.WallThickness) + 20.0, 0, 0)
    tdir = G.setup_frame(JIG.direction(jig), stock).inverse().Rotation.multVec(App.Vector(6.0, 0, 0))
    k = "ABCDEFGH".index(st.pass_) if st.pass_ in "ABCDEFGH" else 0
    reach = _tbb(jig.Shape).DiagonalLength
    blocked = False
    # a tilted hole: the ring round it is tried higher up its axis too, up to 1.5 x (ring radius) x tan(tilt) - at
    # the usual height its downhill side is still under the jig (in the part), and a 45 deg guide read as 'missing'
    try:
        up = G.unit(G.setup_frame(JIG.direction(jig), stock).inverse().Rotation.multVec(App.Vector(0, 0, 1)))
        cz = abs(d.dot(up))
        lift = (r + 0.8) * math.sqrt(max(0.0, 1.0 - cz * cz)) / max(cz, 0.3)
    except Exception:
        lift = 0.0
    # ... and a hole into a sloping face (square to the setup, the face tilted): the ring climbs by the face's
    # slope too - a block modelled at 20 x 15 deg, at twice the size, read 'missing'
    try:
        dist, pts, info = stock.distToShape(Part.Vertex(st.entry))
        if dist < 0.5 and info and info[0][0] == "Face":
            f = stock.Faces[info[0][1]]
            uv = f.Surface.parameter(pts[0][0])
            cn = abs(G.unit(f.normalAt(*uv)).dot(d))
            lift = max(lift, (r + 0.8) * math.sqrt(max(0.0, 1.0 - cn * cn)) / max(cn, 0.3))
    except Exception:
        pass
    # bed tiles sit 6 mm apart, so a tiled jig's hole may be up to 7 gaps along - but only a tiled jig: tried on
    # any jig, a step 6 mm along could land in ANOTHER hole's bore and call a blocked hole "ok"
    tiled = any("printer bed" in n for n in (list(getattr(jig, "Notes", [])) + list(getattr(jig, "Warnings", []))))
    for ti in range(8 if tiled else 1):               # passes B, C... sit beside A
        e = st.entry + shift * k + tdir * ti
        hs = [clr + 1.5] + ([clr + 1.5 + lift * f for f in (0.5, 1.0, 1.5)] if lift > 0.2 else [])
        c = next((e + d * h for h in hs if _ring_hit(solids, e + d * h, d, r)), None)
        if c is None:
            continue
        if any(sh.isInside(c, 1e-4, False) for sh in solids):
            blocked = True
            continue
        # the drill's path clear of plastic: one exact distance from the axis line to each piece (it used to
        # walk a point along it 1 mm at a time - hundreds of inside-tests per hole, minutes on a big job in real
        # FreeCAD, and a wall under 1 mm thick could fall between two points)
        seg = Part.makeLine(e + d * (clr + 0.3), e + d * max(reach, clr + 1.0))
        clear = True
        for sh in solids:
            try:
                if sh.distToShape(seg)[0] < 1e-3:
                    clear = False
                    break
            except Exception:
                pass
        if clear:
            return "ok"
        blocked = True
    return "blocked" if blocked else "missing"


def check_job(job):
    """[(level, message)] - level 'error', 'warn' or 'ok'."""
    from ..output.post import guide_length
    out = []
    try:
        fixed = JOB.heal(job)
    except Exception:
        fixed = []
    if fixed:
        out.append(("warn", "Repaired broken links (%s) - recompute (Ctrl+R) before trusting the jigs." % ", ".join(fixed)))
    ops = tree.operations(job)
    if job.Model is not None and not ops:      # nothing programmed yet: suggestions only - nothing is added
        try:
            adv = advisor.advise(job)
            nothing = len(adv) == 1 and (adv[0].startswith("Nothing to cut") or "doesn't fit inside" in adv[0])
            out += [("ok", ("" if nothing or a.startswith("Compared with") else "Suggested: ") + a) for a in adv]
            if not nothing:
                out.append(("ok", "Press Add suggested operations to add these (faces already picked), or add your "
                                  "own."))
        except Exception:
            pass
    st, m = job.Stock, job.Model
    if m is not None and P.part_root(m) is not m:
        out.append(("error", "The job is linked to %s, a feature inside %s. Save and reopen the file (Jig Maker "
                             "relinks it to the Body), or make a new job from the Body." % (m.Label, P.part_root(m).Label)))
    if st is None or st.Shape.isNull():
        why = list(getattr(st, "Warnings", []) or []) if st is not None else []
        out.append(("error", "The stock has no shape - double-click Stock and choose one, then recompute%s." %
                    ((" (" + "; ".join(why) + ")") if why else "")))
    else:
        if st.FitWarning:
            out.append(("error", "Stock: " + st.FitWarning))
        if m is not None:
            bb = _tbb(m.Shape)
            if job.SheetUnits == "inch":
                size = '%.3f" x %.3f" x %.3f"' % (bb.XLength / 25.4, bb.YLength / 25.4, bb.ZLength / 25.4)
            else:
                size = "%.1f x %.1f x %.1f mm" % (bb.XLength, bb.YLength, bb.ZLength)
            out.append(("ok", "Part %s, stock: %s" % (size, stock_text(job) or st.StockType)))
    try:
        unsure = _unsure_threads(job)
    except Exception:
        unsure = 0
    if unsure:
        out.append(("warn", "%d threaded hole(s) the part you have already has a hole for: Source is a plain copy, "
                            "so Jig Maker can't tell whether they're tapped yet - add a Tap operation for them if "
                            "not (or pick the original Body in Source)." % unsure))
    try:
        st_ = job.Stock
        made = str(getattr(st_, "JigsMadeFor", "") or "")
        if made and tree.jigs(job) and STK.is_rework(st_) and STK.shape_tag(st_.Shape) != made:
            out.append(("warn", "The part as it is now changed after the jigs were made (%s) - generate the jigs "
                                "again." % (st_.Source.Label if getattr(st_, "Source", None) is not None
                                            else "the changes picked")))
    except Exception:
        pass
    same = _same_as_before(job)
    if same:
        out.append(("warn", "The finished part is the same as the part you have (%s) - nothing to cut. In Source "
                            "pick the part as it is now, and make the job from the changed copy." % same))
    elif not ops:
        out.append(("warn", "No operations yet - press Add suggested operations or use the operation toolbars."))
    for o in tree.active_operations(job):
        out += [("warn", "%s: %s" % (o.Label, w)) for w in o.Warnings]
    try:
        ra = advisor.rip_advice(job, getattr(job, "SheetUnits", "mm"))
    except Exception:
        ra = None
    if ra:
        out.append(("warn", ra))
    jigs = tree.jigs(job)
    if ops and not jigs:
        out.append(("error", "No jigs - click Generate jigs."))
    bedx, bedy = settings.bed()
    for j in jigs:
        if j.Shape.isNull() or not j.Shape.Solids:
            why = list(j.Warnings)
            if j.Family in OPS.REMOVES_MATERIAL and st is not None and st.StockType.startswith("Part") and \
                    st.StockType != STK.PICKED:
                why.insert(0, "the stock is the finished part itself (Stock type '%s'), so there is no metal to cut "
                              "away - double-click Stock and choose the bar / plate you start from, or Bounding box"
                           % st.StockType)
            out.append(("error", "%s has no shape: %s" % (j.Label, "; ".join(why) if why else
                                                          "recompute it, then see its Warnings")))
            continue
        try:
            if j.Shape.Volume <= 0 or not j.Shape.isValid():
                out.append(("error", "%s: the jig solid is broken (inside-out or invalid) - please send a problem "
                                     "report." % j.Label))
        except Exception:
            pass
        out += [("warn", "%s: %s" % (j.Label, w)) for w in j.Warnings]
        if any("printer bed" in n for n in j.Notes):
            out.append(("warn", "%s is bigger than your %g x %g mm printer bed, so it prints as tiles. Change the bed "
                                "size in Settings if that's wrong." % (j.Label, bedx, bedy)))
        if OPS.is_guide_family(j.Family):
            out += _check_guides(j, guide_length)
        if j.PrintMass > 150 and j.GuideStyle.startswith("Thick") and OPS.is_guide_family(j.Family) and \
                j.JigType == "Cap" and not getattr(j, "Hollow", True):
            out.append(("ok", "Tip: %s is %.0f g. Turn on Hollow (it hollows the plate from underneath, ribs and "
                              "pads round the guides) for a much lighter jig that still prints flat."
                        % (j.Label, j.PrintMass)))
        try:
            w = waste_contact(j)
        except Exception:
            w = None
        if w:
            out.append(("warn", w))
    if ops:
        try:
            out += [("warn", "Not programmed: " + x) for x in SIM.simulate(job)["missing"]]
        except Exception:
            pass
        try:
            sides, inner = leftover.summary(job)
            if inner > 1.0:
                adv = leftover.advice(job, inner)
                out.append(("warn" if leftover.UNCUT in adv else "ok", capital(adv.replace("Still to remove: ", ""))))
            if sides:
                out.append(("ok", "Left to file / sand by hand: " +
                            ", ".join("%.2f mm off the %s" % (d, w) for w, d in sides)))
        except Exception:
            pass
    try:                       # can every piece be printed (no supports, fits the bed, no skins of walls)?
        bad = 0
        for j in jigs:
            if j.Active:
                for lvl, msg in printing.check_jig(j):
                    bad += lvl in ("error", "warn")
                    out.append((lvl, msg))
        if jigs and not bad:
            out.append(("ok", "Every jig piece prints flat with no supports and fits the bed."))
    except Exception as ex:
        out.append(("warn", "Could not check the jigs are printable: %s" % ex))
    mat = materials.get(job.Material)
    drilling = any(any(f in ("drill", "tap", "ream", "countersink", "counterbore") for f in o.Proxy.FAMILIES)
                   for o in tree.active_operations(job))
    if drilling and mat.sfm <= 45 and not DR.get_set(job.DrillSet).cobalt:
        out.append(("ok", "Tip: %s dulls ordinary HSS / titanium drills fast. A cobalt set is worth it - e.g. Harbor "
                          "Freight WARRIOR 135 deg cobalt 29 pc (item 61885, the same sizes as the 29 pc titanium "
                          "set). Pick it as the drill set in Settings." % mat.name))
    out = _merge(out)
    if not any(lvl == "error" for lvl, _ in out):
        out.append(("ok", "No errors found."))
    return ERR.tag_all([(lvl, localize(msg, job.SheetUnits)) for lvl, msg in out])


SITS_ON_CUT = ("saw", "file", "dremel-profile", "dremel-pocket")    # templates that stay on while they cut


def contact_report(jig_shape, stock, waste, clr, n=3):
    """Where a jig touches the stock, and how much of that is on metal its own cut takes away:
    (contact mm2, on-waste mm2). Sampled on the jig's faces that come within the clearance of the stock."""
    tot = waste_a = 0.0
    sbb = _tbb(stock)
    m = clr + 0.5
    for f in jig_shape.Faces:
        if f.Area < 1.0:
            continue
        fb = _tbb(f)
        if fb.XMin > sbb.XMax + m or fb.XMax < sbb.XMin - m or fb.YMin > sbb.YMax + m or fb.YMax < sbb.YMin - m \
                or fb.ZMin > sbb.ZMax + m or fb.ZMax < sbb.ZMin - m:
            continue
        if f.distToShape(stock)[0] > clr + 0.3:
            continue
        u0, u1, v0, v1 = f.ParameterRange
        pts = [f.valueAt(u0 + (u1 - u0) * (a + 0.5) / n, v0 + (v1 - v0) * (b + 0.5) / n)
               for a in range(n) for b in range(n)]
        pts = [q for q in pts if f.isInside(q, 1e-3, True)]
        if not pts:
            continue
        w = f.Area / len(pts)
        for q in pts:
            d, pr, _ = stock.distToShape(Part.Vertex(q))
            if d > clr + 0.3:
                continue
            tot += w
            if waste is not None and waste.isInside(pr[0][0], 0.05, True):
                waste_a += w
    return tot, waste_a


def waste_contact(j):
    """A template that stays on while it cuts must not sit on metal its own cut removes - as the cut goes it
    loses its seat and shifts. Words for Check job, or None."""
    if j.Family not in SITS_ON_CUT or j.Shape.isNull():
        return None
    ws = [o.Shape for o in j.Operations if o.Active and not o.Shape.isNull() and o.Shape.Volume > 1e-6]
    if not ws:
        return None
    waste = ws[0] if len(ws) == 1 else ws[0].fuse(ws[1:])
    tot, wa = contact_report(j.Shape, JIG.jig_stock(j), waste, P.num(j.Clearance))
    if tot > 1.0 and wa > 0.25 * tot and len([x for x in (getattr(j, "PegInfo", []) or []) if not x.startswith("key pin")]) < 2:
        return ("%s sits on metal its own cut removes (%.0f%% of where it touches the part) - it will shift as "
                "the cut goes. Drill / ream two holes before this step so it pins into them, or cut in an order "
                "that leaves its seat until last." % (j.Label, 100.0 * wa / tot))
    return None


def _check_guides(j, guide_length):
    out = []
    try:
        steps = JIG.guide_steps(j)
    except Exception as ex:
        return [("error", "%s: could not list its holes (%s)" % (j.Label, ex))]
    bad, long_ones, peck = [], [], []
    for s in steps:
        if s.kind in ("CHAIN", "CLEAR"):
            continue
        try:
            stt = guide_status(j, s)
        except Exception:
            stt = "ok"
        if stt != "ok":
            bad.append("N%02d %s" % (s.number, stt))
        if s.kind in ("DRILL", "REAM"):
            g = guide_length(j, s)
            if g is None:
                continue
            need = g + s.depth + getattr(s, "tip_extra", 0.0)
            if need > DR.reach(s.drill_d):
                long_ones.append("N%02d (%s needs %.0f mm)" % (s.number, s.drill_name, need))
            elif need > 0.95 * DR.flute(s.drill_d):
                peck.append("N%02d" % s.number)
    if bad:
        out.append(("error", "%s: guide holes not right - %s. 'missing' = the jig doesn't reach that hole (try "
                             "CoverDepth, JigStyle or another side); 'blocked' = plastic in the hole."
                    % (j.Label, ", ".join(bad))))
    elif steps:
        n = len({s.hole.key if s.kind not in ("CHAIN", "CLEAR") else id(s) for s in steps})
        out.append(("ok", "%s: %s open." % (j.Label, "the guide hole is" if n == 1 else "all %d guide holes" % n)))
    if long_ones:
        out.append(("warn", "%s: deeper than an ordinary (jobber) drill reaches below the chuck - %s. Use a "
                            "long-series (aircraft extension) drill, or lower GuideLength." % (j.Label, ", ".join(long_ones))))
    if peck:
        out.append(("ok", "%s: %s %s deeper than the drill's flutes - an ordinary drill still reaches, but pull it all "
                          "the way out every 3-4 mm to clear the chips (they can't get out through the guide)."
                    % (j.Label, ", ".join(peck), "goes" if len(peck) == 1 else "go")))
    return out


def _merge(out):
    """The same advice from several objects ('measure your jigsaw') -> one line naming them all."""
    merged, seen = [], {}
    for lvl, m in out:
        head, sep, body = m.partition(": ")
        key = (lvl, body[:60]) if sep and len(body) > 40 else None
        if key and key in seen:
            i = seen[key]
            ph, _, pb = merged[i][1].partition(": ")
            merged[i] = (merged[i][0], "%s, %s: %s" % (ph, head, pb))
            continue
        if key:
            seen[key] = len(merged)
        merged.append((lvl, m))
    return merged


# ====================================================================== problem report

def _job_summary(job):
    lines = ["JOB %s" % job.Label]
    m = job.Model
    if m is not None:
        bb = _tbb(m.Shape)
        lines.append("  part: %s (%s) %.2f x %.2f x %.2f mm, %d faces, valid=%s" % (
            m.Label, m.TypeId, bb.XLength, bb.YLength, bb.ZLength, len(m.Shape.Faces), m.Shape.isValid()))
    st = job.Stock
    if st is None:
        lines.append("  stock: (job's Stock link is empty)")
    else:
        bb = _tbb(st.Shape) if not st.Shape.isNull() else None
        lines.append("  stock: %s %s %s" % (st.StockType, ("%.2f x %.2f x %.2f" % (bb.XLength, bb.YLength, bb.ZLength))
                                            if bb else "(no shape)", st.FitWarning))
    for k in ("Material", "DrillSet", "DrillMatch", "SheetUnits"):
        lines.append("  %s: %s" % (k, getattr(job, k, "")))
    for o in tree.operations(job):
        lines.append("  OP %s [%s] active=%s dir=%s tool=%s" % (o.Label, o.OpType, o.Active, o.Direction, o.ToolName))
        lines += ["     | " + x for x in list(o.Program)[:12]] + ["     ! " + x for x in o.Warnings]
    for j in tree.jigs(job):
        bb = _tbb(j.Shape) if not j.Shape.isNull() else None
        lines.append("  JIG %s family=%s style=%s/%s pieces=%d size=%s" % (
            j.Label, j.Family, j.JigStyle, j.JigType, len(j.Shape.Solids) if bb else 0,
            ("%.1f x %.1f x %.1f" % (bb.XLength, bb.YLength, bb.ZLength)) if bb else "none"))
        lines += ["     | " + x for x in list(j.Program)[:12]] + ["     ! " + x for x in j.Warnings]
        lines += ["     i " + x for x in list(j.Notes) + list(j.PegInfo)]
    try:
        lines.append("  CHECK:")
        lines += ["     %s %s" % (lvl.upper(), msg) for lvl, msg in check_job(job)]
    except Exception as ex:
        lines.append("  CHECK failed: %s" % ex)
    return lines


LAST = {}        # job Name -> the last Check job result (for the job dashboard)


def problem_report():
    lines = ["Jig Maker %s problem report - %s" % (log.version(), datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
             "FreeCAD %s | Python %s | %s %s" % (".".join(App.Version()[:3]), sys.version.split()[0],
                                                 platform.system(), platform.release()),
             "Settings: %s" % settings.get_all()]
    try:
        jobs = tree.jobs(App.ActiveDocument)
        if not jobs:
            lines.append("(no jig job in the active document)")
        for job in jobs:
            lines += _job_summary(job)
    except Exception as ex:
        lines.append("Could not summarise the job: %s" % ex)
    errs = log.recent()
    lines.append("RECENT ERRORS:" if errs else "No errors recorded.")
    codes = []
    for c in ERR.CODE_RE.findall("\n".join(lines + errs)):
        if c not in codes:
            codes.append(c)
    lines.insert(3, "Error codes: %s" % (", ".join(codes) if codes else "none"))
    return "\n".join(lines + errs)


def _same_as_before(job):
    """The Source's label when a part you're modifying (Existing solid) is the same shape as the finished part."""
    st = getattr(job, "Stock", None)
    try:
        if st is None or st.StockType != "Existing solid" or st.Source is None or job.Model is None:
            return None
        a, b = P.part_shape(job.Model), st.Shape
        if abs(a.Volume - b.Volume) < 0.05 and b.cut(a).Volume < 0.05:
            return st.Source.Label
    except Exception:
        pass
    return None


def _unsure_threads(job):
    """How many holes the finished part threads that the part you have (a plain copy, no features) already has a
    hole for, with no Tap operation for them."""
    st = getattr(job, "Stock", None)
    if st is None or st.StockType != "Existing solid" or st.Source is None or st.Shape.isNull():
        return 0
    from ..geom import holes as H
    from . import threads as THR
    hs = H.find_holes(P.part_shape(job.Model))
    keys = THR.rework_threads(job, hs)[1]
    if not keys:
        return 0
    tapped = set()
    for o in tree.active_operations(job):
        if isinstance(o.Proxy, OPS.Tap):
            tapped.update(h.key for h, *_ in o.Proxy.selected(o))
    return len([h for h in hs if h.key in keys and h.key not in tapped and not H.still_to_drill(h, st.Shape)])
