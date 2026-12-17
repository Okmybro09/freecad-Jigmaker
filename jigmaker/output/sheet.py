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


def program_overview(job):
    """[(operation label, tool, [jig labels])] in program order."""
    jigs = tree.jigs(job)
    out = []
    for o in tree.active_operations(job):
        used = [j.Label for j in jigs if o in list(getattr(j, "Operations", []) or [])]
        out.append((o.Label, o.ToolName or "matched from your drill set", used))
    return out


def job_info(job):
    bb = job.Stock.Shape.BoundBox
    return dict(label=job.Label, part=job.Model.Label if job.Model else "?",
                stock_type=job.Stock.StockType, stock=(bb.XLength, bb.YLength, bb.ZLength),
                notes="\n".join(x for x in (job.Notes, DR.get_set(job.DrillSet).note) if x),
                material=job.Material, units=job.SheetUnits,
                cut_list=shopsteps.stock_text(job), program=program_overview(job),
                shop_steps=shopsteps.steps(job),
                speeds=materials.parse_speeds(settings.get("PressSpeeds")))





CSS = """
body{font:14px/1.45 system-ui,Segoe UI,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#222}
h1{margin-bottom:4px} h2{border-bottom:3px solid #f7931e;padding-bottom:4px;margin-top:36px}
.figure{display:inline-block;margin:6px 0 10px;border:1px solid #ddd;border-radius:6px;padding:4px;background:#fafafa}
.figure .cap{font-size:12px;color:#666;text-align:center}
@media print{.figure{break-inside:avoid}}
table{border-collapse:collapse;width:100%;margin:8px 0 16px}
td,th{border:1px solid #bbb;padding:4px 8px;text-align:right;vertical-align:top}
th{background:#f2f2f2} td.l,th.l{text-align:left} td.c{text-align:center}
.box{display:inline-block;width:14px;height:14px;border:1.5px solid #333;border-radius:2px}
.warn{background:#fff3cd;border:1px solid #e0c060;padding:8px 10px;margin:8px 0;border-radius:4px}
.tip{background:#eef6ff;border:1px solid #9cc3ef;padding:8px 10px;margin:8px 0;border-radius:4px}
.meta span{margin-right:18px} svg{max-width:100%;height:auto;border:1px solid #ddd;background:#fff}
.steps li{margin:3px 0}
@media print{h2{page-break-before:always} h2:first-of-type{page-break-before:auto}.warn,.tip{border:1px solid #000}}
"""


LOAD = {
    "Template": "set the template on the part, seat the pegs (or line it up with your scribed lines and use "
                "double-sided tape), clamp everything to the bench.",
    "saw": "clamp the bar in the vise with the side named in each cut facing you, press that cut's fence onto "
           "the stock and clamp it on (a small clamp at each end). Re-clamp between cuts.",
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
    "cutoff": "slide the bar into the sleeve until it hits the end stop and clamp it in the vise.",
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

    # ---- the whole job as a checklist, bar to finished part
    if info.get("shop_steps"):
        out.append("<h2>Shop steps</h2><ol class='steps'>")
        for st in info["shop_steps"]:
            out.append("<li>&#9744; %s</li>" % e(st))
        out.append("</ol>")

    # ---- the program (operations in order, like a CAM job)
    if info.get("program"):
        out.append("<h2>Program</h2><table><tr><th class='l'>Operation</th><th class='l'>Tool</th>"
                   "<th class='l'>Jig(s)</th></tr>")
        for lbl, tool, jigs in info["program"]:
            out.append("<tr><td class='l'>%s</td><td class='l'>%s</td><td class='l'>%s</td></tr>"
                       % (e(lbl), e(tool), e(", ".join(jigs) or "-")))
        out.append("</table>")

    # ---- the jig set
    if len(rows) > 1 or any(len(r["files"]) > 1 for r in rows):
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
        out.append("</table><p>Each jig is engraved with its number (J1, J2A, J2B...); tiles of a big jig are "
                   "numbered 1/3, 2/3... and peg together.</p>")

    # ---- tool list
    tools, taps = {}, {}
    for r in rows:
        for op in r["ops"]:
            t = (taps if op.kind == "TAP" else tools).setdefault(op.drill_name, [op.drill_d, 0])
            t[1] += 1
    out.append("<h2>Drills needed</h2><table><tr><th class='l'>Drill</th><th>Size (%s)</th><th>Holes</th>"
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
    out.append("<div class='tip'><b>%s:</b> %s Speeds are for HSS drills%s.</div>"
               % (e(mat), e(materials.get(mat).advice),
                  " rounded down to your drill press speeds" if info["speeds"] else
                  " (set your drill press pulley speeds in Jig Maker Settings to get exact belt positions)"))

    # ---- general procedure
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
    out.append("<h2>Before you start</h2><ol class='steps'>"
               "<li>Print every jig listed below. The STL files are already lying the right way up (big flat face "
               "on the bed) - Thick-plate jigs need no supports. Use 4+ walls / perimeters so the guide holes are "
               "solid plastic.</li>"
               "<li>Test-fit: the jig should slide onto the stock without force and without rocking. "
               "Too tight &rarr; raise <i>Clearance</i>. Drill rattles in the guide &rarr; lower <i>HoleCompensation</i>.</li>"
               "<li>Mark the <b>datum corner</b> on the stock to match the notched corner of the jig, so the jig always goes on the same way round.</li>"
               "<li>Clamp jig + stock together, then clamp to the drill press table. Never hold the stock by hand.</li>"
               "<li>Spot each hole with a centre drill or a short stiff drill through the guide, then drill to depth. "
               "Peck to clear chips. Tick each hole off as you go.</li></ol>")

    for r in rows:
        s, ops = r["setup"], r["ops"]
        dirn = s.Direction if s.Direction != "Custom" else "Custom (%.3f, %.3f, %.3f)" % tuple(s.CustomDirection)
        out.append("<h2>%s</h2>" % e(s.Label))
        from_lbl = "Drill from" if OPS.is_guide_family(s.Family or "drill") else "Works from"
        if getattr(s, "Family", "") == "saw":
            dirn = "see each cut"
        out.append("<p class='meta'><span>%s: <b>%s</b></span><span>Jig: <b>%s</b></span>"
                   "<span>Filament: <b>~%.0f g</b></span></p>"
                   % (from_lbl, e(dirn), e(getattr(s, "JigType", "") or s.JigStyle), s.PrintMass))
        if r.get("picture"):
            out.append("<div class='figure'>%s<div class='cap'>%s (orange) %s</div></div>" % (
                r["picture"], e(s.Label), "- the printed pieces" if getattr(s, "Family", "") == "saw"
                else "on the stock (grey) as it is at this step - the jig is drawn see-through"))
        out.append("<p>Print: %s</p>" % ", ".join("<code>%s</code>" % e(n) for n in r["files"]))
        load = LOAD.get(getattr(s, "JigType", "") or s.JigStyle, LOAD["Template"])
        if "{pegs}" in load:
            load = load.replace("{pegs}", ", pushing its pegs into the holes you drilled" if getattr(s, "PegInfo", None)
                                else " lined up with your scribed outline (double-sided tape helps)")
        out.append("<p><b>Load:</b> %s</p>" % load
                   .replace("{stop}", "until it hits the end stop" if getattr(s, "EndStop", False) else
                            "and line it up with the marks"))
        if any(o.pass_ == "B" for o in ops):
            out.append("<div class='tip'>Two jigs for this setup: drill all holes marked <b>A</b> with jig A, "
                       "then swap to jig B for the <b>B</b> holes (dashed circles below).</div>")
        if s.BushingOD.Value > 0:
            out.append("<div class='tip'>Press steel drill bushings (OD %s %s) into the guide holes before use.</div>"
                       % (_u(s.BushingOD.Value, units), ul))
        if s.ClampTabs:
            out.append("<p>Bolt or clamp through the slotted tabs on the ends.</p>")
        if getattr(s, "PegInfo", None):
            out.append("<p><b>Locating pegs:</b> %s. Make sure they are fully seated before you start.</p>"
                       % e("; ".join(s.PegInfo)))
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
                   "<th class='l'>Drill</th><th>rpm</th><th>X (%s)</th><th>Y (%s)</th><th>Depth (%s)</th><th class='l'>Notes</th></tr>"
                   % (ul, ul, ul))
        for op in ops:
            notes = STEP.notes_of(op)
            if op.kind in ("DRILL", "CHAIN", "CLEAR", "REAM"):
                g = guide_length(s, op)
                need = (g or 0.0) + (op.depth if not op.through else op.depth + 1.0) + getattr(op, "tip_extra", 0.0)
                if g is not None and need > 0.95 * DR.flute(op.drill_d):
                    notes.append("needs %s %s of drill below the guide - longer than a normal %s drill: use a "
                                 "long-series drill" % (_u(need, units), ul, op.drill_name))
            if abs(op.local.z) > 0.01:
                notes.append("starts %s %s below stock top" % (_u(-op.local.z, units), ul))
            out.append("<tr><td class='c'><span class='box'></span></td><td>N%02d</td><td class='l'>%s</td><td>%s</td>"
                       "<td class='l'>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='l'>%s</td></tr>"
                       % (op.number, op.kind, op.pass_, e(op.drill_name),
                          "by hand" if op.kind == "TAP" else materials.rpm(mat, op.drill_d, info["speeds"]),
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
            out.append("<p><b>Drill and tap without unclamping</b> (threads come out square and centred on the "
                       "hole): drop the printed bushing into the guide hole, drill the tap drill through it, lift the "
                       "bushing out, then turn the tap through the same guide hole by hand. Keep the jig and the "
                       "stock clamped the whole time.</p><table><tr><th>N</th><th class='l'>Tap drill</th>"
                       "<th class='l'>Print</th></tr>")
            for x in bush:
                out.append("<tr><td>N%02d</td><td class='l'>%s</td><td class='l'><code>%s</code></td></tr>"
                           % (x["number"], e(x["drill"]), e(x["file"])))
            out.append("</table>")
        if s.Warnings:
            out.append("<div class='warn'>%s</div>" % "<br>".join(e(w) for w in s.Warnings))
    out.append("</body></html>")
    return "\n".join(out)
