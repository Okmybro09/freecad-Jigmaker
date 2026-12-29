"""README.txt for an export: what's in the folder, and everything to buy for the job - metal, drills / taps, hand
tools, filament - with rough prices. Prices live only here (see shop/prices)."""
import datetime
import math
import os

from ..doc import tree
from ..plan import shopping as SH
from ..plan import shopsteps
from ..shop import prices as PR
from ..shop import settings as ST
from ..geom.bbox import tight as _tbb  # noqa: E402

W = 72


def _version():
    try:
        import re
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        m = re.search(r"<version>([^<]+)</version>", open(os.path.join(here, "package.xml")).read())
        return m.group(1) if m else ""
    except Exception:
        return ""


COLLARS_URL = "https://www.mcmaster.com/products/set-collars/"


def _line(box, what, price, note=""):
    p = PR.money(price) if price is not None else "  -"
    s = "  [%s] %s" % (box, what)
    pad = max(2, W - len(s) - len(p) - 2)
    out = s + " " + "." * pad + " " + p
    if note:
        out += "\n        " + note
    return out


def _metal(job, s):
    """(lines, $) for the bar / plate."""
    try:
        sh = job.Stock.Shape
        bb = _tbb(sh)
    except Exception:
        return ["  [ ] " + (s.bar or "the stock")], 0.0
    dims = sorted([bb.XLength, bb.YLength, bb.ZLength])
    mat = str(getattr(job, "Material", "") or "Aluminum")
    prof = str(getattr(job.Stock, "Profile", "") or "")
    inch = str(getattr(job, "SheetUnits", "mm")) == "inch"
    L = dims[2]
    if "plate" in prof.lower() or "sheet" in prof.lower():
        vol = dims[0] * (dims[1] + 10) * (dims[2] + 10)
        price = max(PR.metal(mat)[2], vol * 1e-3 * PR.metal(mat)[0] / 1000.0 * PR.metal(mat)[1])
        what = "%s plate, %s, a piece at least %s" % (mat.split(" (")[0].lower(), s.bar or "",
                                                      _size(dims[2] + 10, dims[1] + 10, inch))
        return [_line(" ", what, price)], price
    try:
        section = sh.Volume / max(L, 1e-6)
    except Exception:
        section = dims[0] * dims[1]
    buy = PR.bar_length(L)
    price = PR.bar_price(mat, section, buy)
    # the first cut squares the bar's rough end; each blank then costs its length plus a kerf and a filed face
    n = max(1, int((buy - 3.0) // (L + 1.5)))
    bar = (s.bar or "bar").split(", cut to")[0]
    grade = {"aluminum": " (6061)", "mild steel": " (1018)", "stainless steel": " (303 / 304)"}.get(
        mat.split(" (")[0].lower(), "")
    what = "%s %s%s, a %s length" % (mat.split(" (")[0].lower(), bar, grade, _len(buy, inch))
    cut_to = (s.bar or "").split(", cut to")[-1].strip() if ", cut to" in (s.bar or "") else ""
    return [_line(" ", what, price, "you saw a %s blank off it - enough for %d part%s" % (
        cut_to or _len(L, inch), n, "" if n == 1 else "s"))], price


def _len(mm, inch):
    ft = mm / 304.8
    if abs(ft - round(ft)) < 0.01:
        return "%d ft" % round(ft)
    return '%g"' % round(mm / 25.4, 1) if inch or mm < 300 else "%.0f mm" % mm


def _size(a, b, inch):
    return ('%.2f" x %.2f"' % (a / 25.4, b / 25.4)) if inch else "%.0f x %.0f mm" % (a, b)


def _wrap(text, width=100):
    import textwrap
    return textwrap.wrap(text, width)


def readme(job, rows, files, base, folder_name):
    s = SH.shopping(job, shopsteps.stock_text(job))
    fams = {r["setup"].Family for r in rows}
    out = []
    title = "%s - made with Jig Maker %s on %s" % (base.replace("_", " "), _version(),
                                                   datetime.date.today().isoformat())
    out += [title, "=" * len(title), ""]
    sheet = "%s_setup_sheet.html" % base
    col = len(sheet) + 3
    out += ["WHAT'S IN THIS FOLDER", "",
            "  %s- open it in a web browser: every step, in order, with pictures" % sheet.ljust(col),
            "  %s- every printed piece, already standing the way it prints" % "STL/".ljust(col),
            "  %s- this file: what to buy" % "README.txt".ljust(col), ""]
    out += ["HOW IT GOES", "",
            "  1. Buy what's below.   2. Print everything in STL/ (the fit-test coupon first).",
            "  3. Follow the setup sheet step by step: 1, 2, 3 ... - each jig is all printed plastic.", ""]
    out += ["WHAT TO BUY", "-" * W,
            "Estimated prices: US dollars, one each, from an industrial supplier such as McMaster-Carr",
            "(mcmaster.com). They're rough guesses - check the retailer; prices change. Search for the",
            "description given. Online Metals, Amazon or a local hardware store work too.", ""]
    total_job, total_tools = 0.0, 0.0
    out.append("Metal")
    ml, mp = _metal(job, s)
    out += ml
    total_job += mp
    cut = []
    if s.drills:
        cut.append("Drills (HSS jobber, one each)")
        for name, (d, n) in sorted(s.drills.items(), key=lambda kv: kv[1][0]):
            p = PR.drill(d)
            total_job += p
            cut.append(_line(" ", "%s drill (%d hole%s)" % (name, n, "" if n == 1 else "s"), p))
    for head, dct, fn in (("Taps (plug taps)", s.taps, PR.tap), ("Reamers", s.reamers, lambda n: PR.REAMER),
                          ("Countersinks / counterbores", s.cutters, lambda n: PR.CUTTER)):
        if dct:
            cut.append(head)
            for name, n in sorted(dct.items()):
                p = fn(name)
                total_job += p
                cut.append(_line(" ", "%s (%d hole%s)" % (name, n, "" if n == 1 else "s"), p))
    if s.end_mills:
        cut.append("End mills (centre-cutting, for the mill guide's steel bushing)")
        for name, (d, shank, n) in sorted(s.end_mills.items()):
            total_job += PR.END_MILL + PR.COLLAR
            nm = name if "end mill" in name.lower() else name + " end mill"
            cut.append(_line(" ", "%s + a set-screw shaft collar for its shank" % nm, PR.END_MILL + PR.COLLAR))
            inch = '"' in name
            sz = ('%.3f"' % (shank / 25.4)).rstrip("0") if inch else ("%g mm" % round(shank, 2))
            cut.append("        collar: McMaster-Carr Set Screw Shaft Collars, steel, for %s shafts -" % sz)
            cut.append("        %s" % COLLARS_URL)
    if s.bushings:
        cut.append("Steel drill bushings (the mill guide's insert) - headless press-fit, from McMaster-Carr")
        for b, n in s.bushings:
            total_job += n * PR.BUSHING
            cut.append(_line(" ", "%d x %s" % (n, b.describe()), n * PR.BUSHING))
            cut.append("        %s" % b.mcmaster_pick())
            cut.append("        %s" % b.mcmaster_url())
        cut.append("      Each link lists McMaster's bushings with that bore. Pick exactly the OD above - the jig's")
        cut.append("      press-fit hole is made for it - and the length. If a link shows nothing:")
        for u in sorted({b.mcmaster_catalog() for b, _ in s.bushings}):
            cut.append("      %s" % u)
    if cut:
        out += [""] + cut
    hand = ["deburring tool"]
    if fams & {"cutoff", "saw"}:
        hand = ["hacksaw", "hacksaw blades"] + hand
    if fams & {"cutoff", "saw", "file", "file-floor"}:
        hand += ["flat file", "scriber", "square"]
    if "file" in fams:
        hand += ["needle files"]
    if s.taps:
        hand += ["tap wrench", "cutting oil"]
    if s.drills or s.taps or "cutoff" in fams:
        hand += ["calipers"]
    if any(r["setup"].Family in ("drill", "tap", "mill") for r in rows):
        hand += ["clamps"]
    try:
        from ..shop import materials
        if materials.get(job.Material).steel and "cutting oil" not in hand:
            hand += ["cutting oil"]
    except Exception:
        pass
    out += ["", "Hand tools (once - you keep them; skip what you have)"]
    for h in dict.fromkeys(hand):
        p, what = PR.HAND[h]
        total_tools += p
        out.append(_line(" ", what, p))
    if fams & {"cutoff", "saw"}:
        out.append(_line(" ", "a bench vise - the blocks clamp in it (you likely have one)", None))
    other = [t for t in s.tools if not any(w in t.lower() for w in ("hacksaw", "file"))]
    if other:
        out += ["", "Tools the templates use (you may own them - priced only where it's a small item)"]
    for t in other:
        p = PR.template_tool(t)
        if p:
            total_tools += p
        out.append(_line(" ", t.split(" (")[0] if "(" in t and not t.startswith("steel") else t, p))
    grams = sum(float(getattr(r["setup"], "PrintMass", 0.0) or 0.0) for r in rows) + 30.0
    fil = grams / 1000.0 * PR.FILAMENT_PER_KG
    total_job += fil
    out += ["", "Printing", _line(" ", "about %.0f g of PLA or PETG (all the jigs + the fit coupon)" % grams, fil)]
    out += ["", "-" * W,
            _line(" ", "This job (metal, cutters, filament)", total_job).replace("  [ ] ", "  "),
            _line(" ", "Hand tools, if you need every one", total_tools).replace("  [ ] ", "  "),
            "-" * W, ""]
    out += ["THE PRINTED PIECES", ""]
    for i, r in enumerate(rows):
        out.append("  J%d %s - ~%.0f g" % (i + 1, r["setup"].Label, float(getattr(r["setup"], "PrintMass", 0.0)
                                                                          or 0.0)))
        for f in r["files"]:
            out.append("      %s" % f)
    extra = [f for f in files if f.startswith("STL/") and not any(f in r["files"] for r in rows)]
    for f in extra:
        out.append("  extra: %s" % f)
    out += ["", "Every jig is printed plastic - no dowel pins, strips or other hardware - except a mill guide's",
            "steel bushing."] + _wrap(ST.slicer_note()) + [""]
    return "\n".join(out) + "\n"
