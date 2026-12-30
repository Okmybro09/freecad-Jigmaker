"""The setup sheet: a printable HTML page with the shop steps, the program, every jig with its hole chart and
table, the drills and speeds, depth stops and the fit coupon."""
import datetime
import html

from ..doc import operations as OPS
from ..doc import tree
from ..jigs import steps as STEP
from ..plan import shopsteps
from ..shop import drills as DR, materials, settings
from ..shop.units import localize, number
from .post import COUPON_STEP, guide_length
from ..doc import props as P
from ..geom.bbox import tight as _tbb  # noqa: E402


def _saw_expect(jig):
    """What a saw block's face comes out as, by its operations' Finish."""
    fins = {str(getattr(o, "Finish", "") or "Saw then file flush") for o in (getattr(jig, "Operations", None) or [])
            if isinstance(getattr(o, "Proxy", None), OPS.SawCut)}
    if fins == {"Saw only"}:
        return "the face as sawn, within about 0.3 mm (Saw only - not filed)"
    if fins == {"File only"}:
        return "the face within about 0.1 mm: filed flush with the block's top"
    return "the face within about 0.1 mm: sawn 0.6 mm proud, then filed flush with the top on the spacer"


def program_overview(job):
    """[(operation label, tool, [jig labels])] in program order."""
    jigs = tree.jigs(job)
    out = []
    for o in tree.active_operations(job):
        used = [j.Label for j in jigs if o in list(getattr(j, "Operations", []) or [])]
        out.append((o.Label, o.ToolName or "matched from your drill set", used))
    return out


def job_info(job):
    bb = _tbb(job.Stock.Shape)
    info = dict(label=job.Label, part=job.Model.Label if job.Model else "?",
                stock_type=job.Stock.StockType, stock=(bb.XLength, bb.YLength, bb.ZLength),
                notes="\n".join(x for x in (job.Notes, DR.get_set(job.DrillSet).note) if x),
                material=job.Material, units=job.SheetUnits,
                cut_list=shopsteps.stock_text(job), program=program_overview(job),
                stages=shopsteps.stages(job), shopping=_shopping(job),
                speeds=materials.parse_speeds(settings.get("PressSpeeds")))
    info["shop_steps"] = [x for _, ls in info["stages"] for x in ls]
    return info


def _shopping(job):
    from ..plan import shopping as SH
    try:
        return SH.shopping(job, shopsteps.stock_text(job))
    except Exception:
        return None





CSS = """
body{font:14px/1.45 system-ui,Segoe UI,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#222}
h1{margin-bottom:4px} h2{border-bottom:3px solid #f7931e;padding-bottom:4px;margin-top:36px}
.figure{display:inline-block;margin:6px 0 10px;border:1px solid #ddd;border-radius:6px;padding:4px;background:#fafafa}
.figure .cap{font-size:12px;color:#666;text-align:center}
@media print{.figure{break-inside:avoid}}
.strip{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0 12px}
.mini{border:1px solid #ddd;border-radius:6px;padding:3px;background:#fafafa}
.mini .cap{font-size:12px;color:#333;text-align:center;font-weight:600}
.stepno{display:inline-block;background:#1f2933;color:#fff;border-radius:12px;padding:1px 10px;font-size:0.8em;
vertical-align:middle}
table{border-collapse:collapse;width:100%;margin:8px 0 16px}
td,th{border:1px solid #bbb;padding:4px 8px;text-align:right;vertical-align:top}
th{background:#f2f2f2} td.l,th.l{text-align:left} td.c{text-align:center}
.box{display:inline-block;width:14px;height:14px;border:1.5px solid #333;border-radius:2px}
.warn{background:#fff3cd;border:1px solid #e0c060;padding:8px 10px;margin:8px 0;border-radius:4px}
.tip{background:#eef6ff;border:1px solid #9cc3ef;padding:8px 10px;margin:8px 0;border-radius:4px}
.meta span{margin-right:18px} svg{max-width:100%;height:auto;border:1px solid #ddd;background:#fff}
.steps li{margin:3px 0} h3{margin:18px 0 4px}
.stage{background:#263238;color:#fff;padding:6px 12px;margin:34px 0 0;border-radius:4px;font-weight:600;
 letter-spacing:.3px}
.locate{border-left:4px solid #f7931e;padding:2px 10px;margin:6px 0}
@media print{h2{page-break-before:always} h2:first-of-type{page-break-before:auto}.warn,.tip{border:1px solid #000}}
"""


LOAD = {
    "Template": "set the template on the part, seat the pegs (or line it up with your scribed lines and use "
                "double-sided tape), clamp everything to the bench.",
    "saw": "one block per cut, in order: slide the part into the socket until it bottoms out, push it toward the "
           "notched corner and clamp the block in the vise by its sides, jaws below the top face. Saw with the blade "
           "lying flat on the top face.",
    "sander": "clamp the pivot plate to the sander table as described below.",
    "file-floor": "push the two pins through the cradle, lay the bar in it with its end against the end stop "
                  "(turn it so the flat comes out on top), and clamp the cradle in the vise. Hold the bar down with a "
                  "small clamp across its far end (tape on the jaw).",
    "blank": "lay your sheet on the bench and hook the template's two lips over a square factory corner, then "
             "clamp it down.",
    "straightedge": "press the frame down over the blank - it hooks over the edges, notched corner on your marked "
                    "corner - and clamp it to the bench.",
    "file": "clamp the part in the vise with the guide on top{pegs}. Clamp guide and part together close to "
            "where you're filing, and move the clamps as you go round.",
    "dremel-profile": "set the template on the part{pegs}, clamp it to a scrap board so the bit can run off the "
                      "edge.",
    "dremel-pocket": "set the template on the part{pegs} and clamp both to the bench.",
    "cutoff": "clamp the length block in the vise by its sides, jaws below the top face. Socket 1 (one dot) for "
              "the first end, socket 2 (two dots) for the second.",
    "Cap": "set the stock (or the finished part you are modifying) on the table and press the jig down over it, "
           "notched corner on your marked corner. Clamp the jig and stock to the table.",
    "Sleeve": "slide the bar into the sleeve {stop}, marked side up. Sit the sleeve flat on the table and clamp it "
              "(through the side flanges if it has them).",
    "Clamshell": "close the halves round the stock as the note below says, then clamp the whole jig to the "
                 "table or in a vise (the bottom half is flat, so it sits steady).",
}


def _chain_value(jig, name, default):
    """A chain-drill setting of the jig's Chain drill operation (the web / finish allowance it leaves)."""
    for o in jig.Operations:
        if hasattr(o, name) and isinstance(o.Proxy, OPS.ChainDrill):
            return float(getattr(getattr(o, name), "Value", getattr(o, name)))
    return default


def _u(mm, units):
    return number(mm, units)


def chart_svg(bb, ops, units, width=640):
    """Top view of the stock (looking along the drill) with numbered holes."""
    W, Hh = max(bb.XLength, 1e-3), max(bb.YLength, 1e-3)
    pad = 34.0
    sc = (width - 2 * pad) / max(W, Hh * 1.4)
    w, h = W * sc + 2 * pad, Hh * sc + 2 * pad
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %.0f %.0f" width="%.0f">' % (w, h, w)]
    out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#eceff1" stroke="#455a64" stroke-width="1.5"/>'
               % (pad, pad, W * sc, Hh * sc))
    # datum corner (X0 Y0 = lower-left in this view)
    x0, y0 = pad, pad + Hh * sc
    out.append('<path d="M%.1f %.1f l14 0 l-14 -14 z" fill="#f7931e"/>' % (x0, y0))
    out.append('<text x="%.1f" y="%.1f" font-size="11" fill="#555">X0 Y0 (notched corner)</text>' % (x0, y0 + 16))
    out.append('<text x="%.1f" y="%.1f" font-size="11" fill="#555">X &#8594;</text>' % (pad + W * sc - 24, y0 + 16))
    out.append('<text x="%.1f" y="%.1f" font-size="11" fill="#555" transform="rotate(-90 %.1f %.1f)">Y &#8594;</text>'
               % (pad - 8, pad + 30, pad - 8, pad + 30))
    colors = {"DRILL": "#1565c0", "CHAIN": "#c62828", "CLEAR": "#6a1b9a"}
    for op in ops:
        cx, cy = pad + op.local.x * sc, pad + (Hh - op.local.y) * sc
        r = max(0.5 * op.drill_d * sc, 2.5)
        col = colors.get(op.kind, "#333")
        dash = ' stroke-dasharray="3 2"' if op.pass_ == "B" else ""
        out.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="1.5"%s/>'
                   % (cx, cy, r, col, dash))
        if op.kind == "DRILL" or len(ops) <= 60:
            out.append('<text x="%.1f" y="%.1f" font-size="%d" fill="%s" font-weight="600">%d</text>'
                       % (cx + r + 1.5, cy - r - 1, 11 if op.kind == "DRILL" else 8, col, op.number))
    out.append("</svg>")
    return "".join(out)


def _locates(s, has_length):
    """What a jig locates on (so you know which faces have to be right before you use it), how to hold it, which
    way to push the part before clamping (so the clearance can't let it shift), and the accuracy to expect."""
    fam = getattr(s, "Family", "") or "drill"
    jt = getattr(s, "JigType", "") or s.JigStyle
    pins = [x for x in (getattr(s, "PegInfo", None) or []) if x.startswith(("loose pin", "printed peg"))]
    clr = P.num(getattr(s, "Clearance", 0.25))
    pin_txt = (", plus %d pin%s in holes drilled earlier (the pins set the position)"
               % (len(pins), "" if len(pins) == 1 else "s")) if pins else ""
    if fam == "cutoff" and "block" in (getattr(s, "PieceNames", None) or []):
        return ("the bottom of the socket: the rough end for the first end, the filed first end for the second - "
                "the top face sets the length, so you never measure",
                "the block in the vise by its sides (it squeezes onto the bar), jaws below the top face",
                "the bar down to the bottom and toward the notched corner",
                "length within about 0.1 mm (filed flush with the top on the spacer); check the ends with a square")
    if fam == "cutoff":
        return ("the bar's sides, all round; the raw end only touches the end stop - the slots set the length, so "
                "the end stop doesn't need to be accurate",
                "sleeve and bar clamped together, the sleeve in the vise",
                "nothing to push: sideways play moves both scribe lines together, so the length can't change",
                "length within about 0.2 mm (filed to the scribed lines); check the ends with a square")
    if fam == "blank":
        return ("a square factory corner of the bar or sheet", "clamped to the bench",
                "both lips hard against the two factory edges", "about 1 mm - it only marks the rough blank")
    if OPS.is_guide_family(fam):
        if jt == "Sleeve":
            where = "the bar's sides all round and the %s against the end stop" % (
                "finished (filed) end" if has_length else "end")
            push = ("the bar against the end stop and against the side wall by the notch, then clamp - the %.2f mm "
                    "clearance is then all on the far side" % clr)
        elif jt == "Clamshell":
            where = "the bar all round (the two halves close on it)"
            push = "tighten the halves evenly so they centre the bar"
        else:
            where = "the top and the sides it laps over, notch on the datum corner"
            push = ("the part into the notched corner - against the datum side and the datum end - then clamp; the "
                    "%.2f mm clearance is then all on the far sides" % clr)
        if pins:
            push = "the pins in first (they set the position), then " + push
        keys = [x for x in (getattr(s, "PegInfo", None) or []) if x.startswith("key pin")]
        if keys:
            push += "; " + keys[0][len("key pin: "):]
        acc = ("hole positions within about 0.08 mm with the steel bushings" if fam == "mill" or
               getattr(s, "Bushings", "").startswith("Steel") else
               "hole positions within about 0.15 mm (printed guides - check the fit coupon first)")
        hold = ("clamped to the drill press table - it must not move while the end mill plunges; line it up by "
                "dropping the end mill through the bushing before you tighten the clamps" if fam == "mill" else
                "jig and part clamped together, then clamped to the drill press table - never held by hand")
        if fam == "punch":
            acc = "about 0.3 mm - a centre punch and a freehand drill; use a drill guide where it matters"
        return (where + pin_txt, hold, push, acc)
    acc = {"saw": "the cut lands 0.5 mm outside the line; file to the line for about 0.1 mm",
           "file": "within about 0.1-0.2 mm: stop as soon as the file touches the plastic - it wears, so go gently at the end",
           "dremel-profile": "within about 0.2 mm of the line - the bushing / bearing must stay on the template",
           "dremel-pocket": "within about 0.2 mm; floor depth set by the bit's depth stop",
           "straightedge": "a rough cut 0.5 mm outside the line - finish with the filing guide",
           "sander": "the radius within about 0.1 mm, centred on the pivot hole"}.get(fam)
    if fam in ("dremel-profile", "file", "dremel-pocket") and pins:
        return ("the pins in holes drilled earlier%s - never an edge it cuts, so it can't shift as the cut goes "
                "round" % ("" if len(pins) > 1 else " (only one - it can turn!)"),
                "template and part clamped together, clamps kept clear of the edge you're working on",
                "the pins all the way through the template into the part before you clamp", acc)
    if fam == "saw" and any(str(n).startswith("cut") for n in (getattr(s, "PieceNames", None) or [])) and \
            getattr(s, "BenchFrames", None):
        return ("the part's end (or factory face) on the bottom of the socket and its sides - only metal below the "
                "cut, never anything the cut removes",
                "the block in the vise by its sides, jaws below the top face",
                "the part down to the bottom and toward the notched corner",
                _saw_expect(s))
    if fam == "saw":
        return ("finished faces on the side of the cut that stays (each fence stops at its cut line)",
                "the part in the vise, the fence clamped on with a small clamp at each end",
                "the fence hard against the faces it covers", acc)
    if fam == "straightedge":
        return ("the corner it marks - it comes off before you cut, the clamped steel straightedge guides the "
                "tool", "the straightedge clamped to the part on the side that stays",
                "the template into the corner, then the straightedge against its edge", acc)
    if fam == "sander":
        return ("the pivot pin in the part's hole", "the pivot plate clamped to the sander table",
                "the part against the pin as you swing it", acc)
    return (None, None, None, acc)


def _jig_kind(s):
    names = getattr(s, "PieceNames", None) or []
    if s.Family == "cutoff":
        return ("Length block (two sockets - every end cut flush with the top)" if "block" in names
                else "Length jig (sleeve with scribe / saw slots)")
    if s.Family == "saw" and getattr(s, "BenchFrames", None):
        n = len([x for x in names if not str(x).endswith("spacer")])
        return "Saw block%s (one per cut - saw flush with the top)" % ("" if n == 1 else "s")
    return getattr(s, "JigType", "") or s.JigStyle


def _row_stage(r):
    return shopsteps.stage_of(r["setup"])


def html_sheet(info, rows, missing, extras=None):
    extras = extras or dict(files=[], stops=[], coupon=None)
    e = html.escape
    units = info["units"]
    ul = "in" if units == "inch" else "mm"
    mat = info["material"]
    sx, sy, sz = info["stock"]
    out = ["<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s - setup sheet</title><style>%s</style></head><body>"
           % (e(info["label"]), CSS)]
    out.append("<h1>%s</h1>" % e(info["label"]))
    if info.get("problems"):
        out.append("<div class='warn'><b>Read before you print:</b><br>%s<br><span style='color:#666'>Look up a code "
                   "in Jig Maker &rarr; Error codes.</span></div>"
                   % "<br>".join("&#9888; " + e(localize(m, units)) for m in info["problems"]))
    if info.get("picture"):
        out.append("<div class='figure'>%s<div class='cap'>The finished part</div></div>" % info["picture"])
    if info.get("strip"):
        out.append("<h2>The steps at a glance</h2><div class='strip'>%s</div>" % "".join(
            "<div class='mini'>%s<div class='cap'>%d. %s</div></div>" % (svg_, n, e(t)) for n, t, svg_ in info["strip"]))
    out.append("<p class='meta'><span>Part: <b>%s</b></span><span>Stock: <b>%s %s &times; %s &times; %s %s</b></span>"
               "<span>Material: <b>%s</b></span><span>%s</span></p>"
               % (e(info["part"]), e(info["stock_type"]), _u(sx, units), _u(sy, units), _u(sz, units), ul,
                  e(mat), datetime.datetime.now().strftime("%Y-%m-%d %H:%M")))
    if info.get("cut_list"):
        out.append("<p><b>Stock / cut list:</b> %s</p>" % e(info["cut_list"]))
    if info.get("notes"):
        out.append("<p>%s</p>" % e(info["notes"]))
    if missing:
        out.append("<div class='warn'><b>Holes no setup drills:</b><br>%s</div>" % "<br>".join(e(m) for m in missing))

    # ---- the whole job, stage by stage: bar to finished part
    stages = info.get("stages") or ([("Steps", info["shop_steps"])] if info.get("shop_steps") else [])
    if stages:
        out.append("<h2>Shop steps - how this job goes</h2>")
        out.append("<p style='color:#555'>Every job goes the same way: <b>buy</b> what's listed, <b>print</b> the "
                   "jigs, <b>cut to length</b> and <b>to size</b>, <b>drill and tap</b>, <b>mill</b>, then "
                   "<b>check</b>. Each jig sits on faces an earlier step finished - do them in order.</p>")
        k = 0
        for title, lines in stages:
            out.append("<h3>%d. %s</h3><ol class='steps' start='%d'>" % (stages.index((title, lines)) + 1,
                                                                        e(title), k + 1))
            for st in lines:
                out.append("<li>&#9744; %s</li>" % e(st))
            k += len(lines)
            out.append("</ol>")

    # ---- the program (operations in order, like a CAM job)
    if info.get("program"):
        out.append("<h2>Program</h2><table><tr><th class='l'>Operation</th><th class='l'>Tool</th>"
                   "<th class='l'>Jig(s)</th></tr>")
        for lbl, tool, jigs in info["program"]:
            out.append("<tr><td class='l'>%s</td><td class='l'>%s</td><td class='l'>%s</td></tr>"
                       % (e(lbl), e(tool), e(", ".join(jigs) or "-")))
        out.append("</table>")

    # ================================================================ BUY
    out.append("<div class='stage'>Buy</div>")
    tools, taps = {}, {}
    for r in rows:
        for op in r["ops"]:
            if op.kind == "MILL":
                continue
            t = (taps if op.kind == "TAP" else tools).setdefault(op.drill_name, [op.drill_d, 0])
            t[1] += 1
    out.append("<h2>Drills needed</h2><table><tr><th class='l'>Drill / cutter</th><th>Size (%s)</th><th>Holes</th>"
               "<th>Spindle speed</th><th class='c'>Ready</th></tr>" % ul)
    for name, (dmm, n) in sorted(tools.items(), key=lambda kv: kv[1][0]):
        out.append("<tr><td class='l'>%s</td><td>%s</td><td>%d</td><td>%d rpm</td><td class='c'><span class='box'></span></td></tr>"
                   % (e(name), _u(dmm, units), n, materials.rpm(mat, dmm, info["speeds"])))
    out.append("</table>")
    if taps:
        out.append("<h2>Taps needed</h2><table><tr><th class='l'>Tap</th><th>Holes</th><th class='l'>How</th>"
                   "<th class='c'>Ready</th></tr>")
        for name, (dmm, n) in sorted(taps.items(), key=lambda kv: kv[1][0]):
            out.append("<tr><td class='l'>%s</td><td>%d</td><td class='l'>by hand, power off - cutting oil, back off "
                       "every half turn</td><td class='c'><span class='box'></span></td></tr>" % (e(name), n))
        out.append("</table>")
    sh = info.get("shopping")
    if sh is not None and sh.bushings:
        out.append("<h2>Steel drill bushings</h2><p>Hardened, ground press-fit drill bushings (headless). Each "
                   "McMaster-Carr link lists the bushings with that bore - pick the OD and length in the table "
                   "(MSC, Misumi or Fibro sell the same ones: search for the text under the link). Check the OD "
                   "with calipers when they arrive - the press-fit coupon is printed for these sizes.</p>"
                   "<table><tr><th class='l'>Bushing</th><th>Bore (%s)</th><th>OD (%s)</th><th>Length (%s)</th>"
                   "<th>How many</th><th class='l'>Where to buy</th><th class='c'>Got</th></tr>" % (ul, ul, ul))
        for b, n in sh.bushings:
            out.append("<tr><td class='l'>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%d</td><td class='l'>"
                       "<a href='%s'>%s</a><br><small>%s</small></td>"
                       "<td class='c'><span class='box'></span></td></tr>"
                       % (e(b.standard), _u(b.bore, units), _u(b.od, units), _u(b.length, units), n,
                          e(b.mcmaster_url()), e(b.mcmaster_pick()), e(b.search())))
        out.append("</table>")
    if sh is not None and sh.end_mills:
        out.append("<h2>End mills</h2><table><tr><th class='l'>End mill</th><th>Shank (%s)</th><th>Holes</th>"
                   "<th>Spindle speed</th><th class='l'>Also get</th><th class='c'>Got</th></tr>" % ul)
        for name, (dmm, shank, n) in sorted(sh.end_mills.items(), key=lambda kv: kv[1][0]):
            out.append("<tr><td class='l'>%s (centre-cutting)</td><td>%s</td><td>%d</td><td>%d rpm</td>"
                       "<td class='l'>a set-screw shaft collar for a %s %s shaft</td>"
                       "<td class='c'><span class='box'></span></td></tr>"
                       % (e(name), _u(shank, units), n, materials.rpm(mat, dmm, info["speeds"]) // 2,
                          _u(shank, units), ul))
        out.append("</table><div class='tip'>End mills in a drill press <b>only plunge</b>: straight down, a little "
                   "at a time, at about half drill speed, with cutting fluid. Never push sideways - a drill chuck "
                   "isn't made for side loads, the taper can let go.</div>")
    if sh is not None and (sh.hand or sh.hardware or sh.cutters or sh.reamers or sh.tools or sh.strips):
        bits = []
        if sh.tools:
            bits.append("<b>Tools for the templates:</b> %s" % e(", ".join(sh.tools)))
        if sh.strips:
            bits.append("<b>Hardened strips for the filing guide</b> (ground O1 flat stock, hardened - or pieces of "
                        "an old file; mild steel would just get filed away): %s" % e("; ".join(sh.strips)))
        if sh.cutters:
            bits.append("<b>Cutters:</b> %s" % e(", ".join(sorted(sh.cutters))))
        if sh.reamers:
            bits.append("<b>Reamers:</b> %s" % e(", ".join(sorted(sh.reamers))))
        if sh.hardware:
            bits.append("<b>Hardware:</b> %s" % e("; ".join(sh.hardware)))
        if sh.hand:
            bits.append("<b>Hand tools:</b> %s" % e(", ".join(sh.hand)))
        out.append("<p>%s</p>" % "<br>".join(bits))
    out.append("<div class='tip'><b>%s:</b> %s Speeds are for HSS drills%s.</div>"
               % (e(mat), e(materials.get(mat).advice),
                  " rounded down to your drill press speeds" if info["speeds"] else
                  " (set your drill press pulley speeds in Jig Maker Settings to get exact belt positions)"))

    # ================================================================ PRINT
    out.append("<div class='stage'>Print</div>")
    if extras.get("coupon"):
        c = extras["coupon"]
        comp = c.get("comp", 0.1)
        out.append("<div class='tip'><b>Print <code>%s</code> first.</b> Holes left to right: %s. The three rows "
                   "(1, 2, 3 dots) are hole compensation %.2f / %.2f / %.2f mm. Push each drill (shank end) into the holes "
                   "and find the row where it slides through without play; try a 20 mm bar (or your stock) in the "
                   "square pocket. Then click <b>Jig Maker &rarr; Fit coupon result</b>, pick the row and the "
                   "pocket fit, and it sets the guide hole size and clearance for your printer (and can update "
                   "this job's jigs - regenerate and print them after).</div>"
                   % (e(c["file"]), e(", ".join(c["drills"])), comp - COUPON_STEP, comp, comp + COUPON_STEP))
    if extras.get("press_coupon"):
        c = extras["press_coupon"]
        out.append("<div class='tip'><b>Steel bushings: print <code>%s</code> too.</b> One row per bushing OD (%s %s, "
                   "top to bottom); left to right the holes are BushingPressFit %.2f / %.2f / %.2f mm (1, 2, 3 dots). "
                   "Press a bushing into each with the vise: use the tightest one it goes into fully without "
                   "cracking the plastic, and set the jigs' <i>Bushing press fit</i> to it.</div>"
                   % (e(c["file"]), " / ".join(_u(x, units) for x in c["ods"]), ul, c["fit"] - 0.05, c["fit"],
                      c["fit"] + 0.05))
    if rows:
        total = sum(getattr(r["setup"], "PrintMass", 0.0) for r in rows)
        npieces = sum(len(r["files"]) for r in rows)
        out.append("<h2>Jig set: %d jig%s, %d printed piece%s, ~%.0f g filament</h2>"
                   % (len(rows), "s" if len(rows) != 1 else "", npieces, "s" if npieces != 1 else "", total))
        out.append("<table><tr><th class='l'>#</th><th class='l'>Jig</th><th class='l'>For</th>"
                   "<th class='l'>Print</th><th>Filament</th><th class='c'>Printed</th></tr>")
        for i, r in enumerate(rows):
            s_ = r["setup"]
            ops_for = ", ".join(o.Label for o in (getattr(s_, "Operations", None) or [])) or "-"
            out.append("<tr><td class='l'>J%d</td><td class='l'>%s</td><td class='l'>%s</td><td class='l'>%s</td>"
                       "<td>~%.0f g</td><td class='c'><span class='box'></span></td></tr>"
                       % (i + 1, e(s_.Label), e(ops_for), "<br>".join("<code>%s</code>" % e(f) for f in r["files"]),
                          getattr(s_, "PrintMass", 0.0)))
        has_blocks = any(r_["setup"].Family in ("saw", "cutoff") and getattr(r_["setup"], "BenchFrames", None)
                         for r_ in rows)
        out.append("</table><p>Each jig is engraved with its number (J1, J2A, J2B...)%s; tiles of a big jig are "
                   "numbered 1/3, 2/3... and peg together.</p>" % (
                       " - except the saw and length blocks, which are told apart by their shape (and the length "
                       "block's two sockets by their dots); keep each spacer with its block"
                       if has_blocks else ""))
    out.append("<h2>Before you start</h2><ol class='steps'>"
               "<li>Print every jig listed above. The STL files are already lying the right way up (big flat face "
               "on the bed) - no supports. " + e(settings.slicer_note()) + "</li>"
               "<li>Test-fit: the jig should slide onto the stock without force and without rocking. "
               "Too tight &rarr; raise <i>Clearance</i>. Drill rattles in the guide &rarr; lower <i>HoleCompensation</i>.</li>"
               "%s"
               "<li>Mark the <b>datum corner</b> on the stock to match the notched corner of the jig, so the jig always goes on the same way round.</li>"
               "<li>Clamp jig + stock together, then clamp to the drill press table. Never hold the stock by hand.</li>"
               "<li>Spot each hole with a centre drill or a short stiff drill through the guide, then drill to depth. "
               "Peck to clear chips. Tick each hole off as you go.</li></ol>"
               % ("<li>Press the <b>steel drill bushings</b> in (vise, flush with the top of the guide - they sit on "
                  "a printed ledge).</li>" if sh is not None and sh.bushings else ""))

    # ================================================================ the jigs, stage by stage
    has_length = any(getattr(r["setup"], "Family", "") == "cutoff" for r in rows)
    cur = None
    for r in rows:
        s, ops = r["setup"], r["ops"]
        stage = _row_stage(r)
        if stage != cur:
            out.append("<div class='stage'>%s</div>" % e(stage))
            cur = stage
        dirn = s.Direction if s.Direction != "Custom" else "Custom (%.3f, %.3f, %.3f)" % tuple(s.CustomDirection)
        nums = r.get("steps") or []
        tag = ("Step %d" % nums[0]) if len(nums) == 1 else ("Steps %d-%d" % (nums[0], nums[-1])) if nums else ""
        out.append("<h2>%s%s</h2>" % (("<span class='stepno'>%s</span> " % tag) if tag else "", e(s.Label)))
        from_lbl = "Drill from" if OPS.is_guide_family(s.Family or "drill") else "Works from"
        if getattr(s, "Family", "") == "saw":
            dirn = "see each cut"
        out.append("<p class='meta'><span>%s: <b>%s</b></span><span>Jig: <b>%s</b></span>"
                   "<span>Filament: <b>~%.0f g</b></span></p>"
                   % (from_lbl, e(dirn), e(_jig_kind(s)), s.PrintMass))
        if r.get("picture"):
            out.append("<div class='figure'>%s<div class='cap'>%s</div></div>" % (
                r["picture"], "Standing the way you clamp it: the jig (orange, see-through), the part as it is at "
                "this step (grey), what comes off (red)%s." % (", the saw blade lying on the top face (blue), the "
                "spacer (yellow)" if r.get("steps") and s.Family in ("saw", "cutoff") else "")))
        out.append("<p>Print: %s</p>" % ", ".join("<code>%s</code>" % e(n) for n in r["files"]))
        where, hold, push, acc = (localize(x, units) if x else x for x in _locates(s, has_length))
        if where:
            out.append("<div class='locate'><b>Locates on:</b> %s.<br><b>Push:</b> %s.<br><b>Hold it:</b> %s.%s</div>"
                       % (e(where), e(push), e(hold), ("<br><b>Expect:</b> %s (typical, with care)." % e(acc))
                          if acc else ""))
        load = None if s.Family == "cutoff" else LOAD.get(getattr(s, "JigType", "") or s.JigStyle, LOAD["Template"])
        if load is None:
            pass
        elif "{pegs}" in load:
            pins_ = [x for x in (getattr(s, "PegInfo", None) or []) if x.startswith(("loose pin", "printed peg"))]
            load = load.replace("{pegs}", ", pushing its pegs into the holes you drilled" if pins_
                                else " lined up with your scribed outline (double-sided tape helps)")
        if load:
            out.append("<p><b>Load:</b> %s</p>" % load
                       .replace("{stop}", "until it hits the end stop" if getattr(s, "EndStop", False) else
                                "and line it up with the marks"))
        if any(o.pass_ == "B" for o in ops):
            out.append("<div class='tip'>Two jigs for this setup: drill all holes marked <b>A</b> with jig A, "
                       "then swap to jig B for the <b>B</b> holes (dashed circles below).</div>")
        steel = [o for o in ops if getattr(o, "steel", None) is not None]
        if steel:
            seen, lst = set(), []
            for o in steel:
                if o.steel.key not in seen:
                    seen.add(o.steel.key)
                    lst.append(o.steel)
            out.append("<div class='tip'><b>Steel bushings in this jig:</b> %s. Press them in flush with the top before "
                       "you use it.</div>" % e("; ".join(b.describe() for b in lst)))
        elif s.BushingOD.Value > 0:
            out.append("<div class='tip'>Press steel drill bushings (OD %s %s) into the guide holes before use.</div>"
                       % (_u(s.BushingOD.Value, units), ul))
        if s.ClampTabs:
            out.append("<p>Bolt or clamp through the slotted tabs on the ends.</p>")
        pins_ = [x for x in (getattr(s, "PegInfo", None) or []) if not x.startswith("key pin")]
        keys_ = [x for x in (getattr(s, "PegInfo", None) or []) if x.startswith("key pin")]
        if pins_:
            out.append("<p><b>Locating pegs:</b> %s. Make sure they are fully seated before you start.</p>"
                       % e("; ".join(pins_)))
        for k_ in keys_:
            out.append("<div class='tip'><b>Key pin:</b> %s.</div>" % e(k_[len("key pin: "):]))
        for n in getattr(s, "Notes", []) or []:
            out.append("<div class='tip'>%s</div>" % e(localize(n[0].upper() + n[1:], units)))
        if not ops:
            for line in getattr(s, "Program", []) or []:
                out.append("<p><b>%s</b></p>" % e(localize(line, units)))
            if s.Warnings:
                out.append("<div class='warn'>%s</div>" % "<br>".join(e(localize(w, units)) for w in s.Warnings))
            continue
        out.append(chart_svg(r["stock_bb"], ops, units))
        out.append("<p style='color:#666;font-size:12px'>Looking along the drill. X/Y from the notched (datum) corner. "
                   "Blue = holes, red = chain drilling, purple = pocket clearing.</p>")
        out.append("<table><tr><th class='c'>&#10003;</th><th>N</th><th class='l'>Type</th><th>Jig</th>"
                   "<th class='l'>Tool</th><th>rpm</th><th>X (%s)</th><th>Y (%s)</th><th>Depth (%s)</th><th class='l'>Notes</th></tr>"
                   % (ul, ul, ul))
        for op in ops:
            notes = STEP.notes_of(op)
            if op.kind in ("DRILL", "CHAIN", "CLEAR", "REAM"):
                g = guide_length(s, op)
                need = (g or 0.0) + (op.depth if not op.through else op.depth + 1.0) + getattr(op, "tip_extra", 0.0)
                if g is not None and need > 0.95 * DR.flute(op.drill_d):
                    notes.append("needs %s %s of drill below the guide - longer than a normal %s drill: use a "
                                 "long-series drill" % (_u(need, units), ul, op.drill_name))
            if op.kind == "MILL":
                g = guide_length(s, op)
                if g is not None:
                    notes.append("the end mill must reach %s %s below the top of the bushing" % (
                        _u(g + op.depth, units), ul))
            if abs(op.local.z) > 0.01:
                notes.append("starts %s %s below stock top" % (_u(-op.local.z, units), ul))
            rpm = "by hand" if op.kind == "TAP" else materials.rpm(mat, op.drill_d, info["speeds"]) // \
                (2 if op.kind == "MILL" else 1)
            out.append("<tr><td class='c'><span class='box'></span></td><td>N%02d</td><td class='l'>%s</td><td>%s</td>"
                       "<td class='l'>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='l'>%s</td></tr>"
                       % (op.number, op.kind, op.pass_, e(op.drill_name), rpm,
                          _u(op.local.x, units), _u(op.local.y, units),
                          "THRU" if op.through else _u(op.depth, units), e("; ".join(notes))))
        out.append("</table>")
        if any(o.kind in ("CHAIN", "CLEAR") for o in ops):
            out.append("<div class='tip'><b>Finishing the outline:</b> after the chain holes, cut the %s %s webs with a "
                       "jeweller's saw, hacksaw or sharp chisel, then file to the line (%s %s was left for filing; "
                       "scribe the outline from a 1:1 print of the part). Clearing holes rough out pockets - flatten the "
                       "floor with a Forstner bit or end mill in the drill press, or with a chisel and file.</div>"
                       % (_u(_chain_value(s, "ChainWeb", 0.6), units), ul,
                          _u(_chain_value(s, "FinishAllowance", 0.5), units), ul))
        stops = [x for x in extras.get("stops", []) if x["setup"] == s.Label]
        if stops:
            out.append("<p><b>Depth stops</b> for the blind holes: stand the gauge on the table, drop the drill in "
                       "point-first, slide the collar down onto the gauge and tighten the screw. Drill until the collar "
                       "touches the jig.</p><table><tr><th>N</th><th class='l'>Drill</th><th>Depth (%s)</th>"
                       "<th>Gauge length (%s)</th><th class='l'>Print</th></tr>" % (ul, ul))
            for x in stops:
                out.append("<tr><td>N%02d</td><td class='l'>%s</td><td>%s</td><td>%s</td><td class='l'><code>%s</code></td></tr>"
                           % (x["number"], e(x["drill"]), _u(x["depth"], units), _u(x["set_len"], units), e(x["file"])))
            out.append("</table>")
        bush = [x for x in extras.get("bushings", []) if x["setup"] == s.Label]
        if bush:
            if any(not x.get("mill") for x in bush):
                out.append("<p><b>Drill and tap without unclamping</b> (threads come out square and centred on the "
                           "hole): drop the printed <b>drill sleeve</b> into the guide hole%s, drill the tap drill "
                           "through it, lift it out, drop in the <b>tap sleeve</b> and turn the tap through it by "
                           "hand. Keep the jig and the stock clamped the whole time.</p>"
                           % (" (they sit inside the steel bushing)" if any(x.get("steel") for x in bush) else ""))
            if any(x.get("mill") for x in bush):
                out.append("<p><b>Drill out, then mill, without unclamping:</b> drop the printed sleeve into the steel "
                           "bushing, drill through it (the drill stops just short of the floor), lift the sleeve out, "
                           "then plunge the end mill through the bushing to the depth collar.</p>")
            out.append("<table><tr><th>N</th><th class='l'>Sleeve</th><th class='l'>Tool</th><th class='l'>For</th>"
                       "<th class='l'>Print</th></tr>")
            for x in bush:
                out.append("<tr><td>N%02d</td><td class='l'>%s</td><td class='l'>%s</td><td class='l'>%s</td>"
                           "<td class='l'><code>%s</code></td></tr>" % (x["number"], e(x.get("what", "drill")),
                                                                    e(x["drill"]), e(x.get("guide", "")),
                                                                    e(x["file"])))
            out.append("</table>")
        spacers = [x for x in extras.get("spacers", []) if x["setup"] == s.Label]
        if spacers:
            out.append("<p><b>Depth spacers</b> - printed a little thick: sand each one on a flat sheet of sandpaper "
                       "to the thickness below, checking with calipers. Setting the depth: %s; then plunge until the "
                       "collar lands on the bushing. (No room for a collar? Set the drill press's depth-stop nut on "
                       "the spacer the same way.)</p><table><tr><th>N</th><th class='l'>End mill</th>"
                       "<th>Sand to (%s)</th><th class='l'>Print</th></tr>" % (e(shopsteps.MILL_SET_DEPTH), ul))
            for x in spacers:
                out.append("<tr><td>N%02d</td><td class='l'>%s</td><td><b>%s</b></td><td class='l'><code>%s</code>"
                           "</td></tr>" % (x["number"], e(x["tool"]), _u(x["depth"], units), e(x["file"])))
            out.append("</table>")
        if s.Warnings:
            out.append("<div class='warn'>%s</div>" % "<br>".join(e(w) for w in s.Warnings))
    out.append("</body></html>")
    return "\n".join(out)
