"""What to buy before you start: the bar, drills, taps, steel bushings, end mills and collars - read from the
jigs' guide steps, so it is exactly what the job uses."""
from ..doc import jig as JIG
from ..doc import operations as OPS
from ..doc import tree
from ..shop import bushings as BU
from ..shop import materials


class Shopping(object):
    def __init__(self):
        self.bar = ""
        self.drills = {}        # name -> [mm, holes]
        self.taps = {}          # name -> holes
        self.reamers = {}       # name -> holes
        self.cutters = {}       # counterbore / countersink name -> holes
        self.end_mills = {}     # name -> [diameter, shank, holes]
        self.bushings = []      # [(Bushing, how many)]
        self.collars = []       # shaft collars: [shank mm]
        self.hardware = []      # from the jigs' notes
        self.hand = []          # hand tools the job's jigs call for
        self.tools = []         # the tools the template operations name (router bit, grinder, sander...)
        self.strips = []        # hardened strips for filing guides

    def empty(self):
        return not (self.bar or self.drills or self.taps or self.bushings or self.end_mills or self.hardware)


def jig_steps(job):
    """[(jig, [guide steps])] for the active guide jigs, in program order."""
    out = []
    for j in tree.jigs(job):
        if not getattr(j, "Active", True) or not OPS.is_guide_family(j.Family):
            continue
        try:
            out.append((j, JIG.guide_steps(j)))
        except Exception:
            out.append((j, []))
    return out


def shopping(job, stock_text=""):
    s = Shopping()
    s.bar = stock_text
    bush = []
    seen_hole = set()
    for j, steps in jig_steps(job):
        for st in steps:
            if st.kind == "TAP":
                s.taps[st.drill_name] = s.taps.get(st.drill_name, 0) + 1
            elif st.kind == "MILL":
                e = s.end_mills.setdefault(st.drill_name, [st.drill_d, getattr(st, "bush_od", st.drill_d), 0])
                e[2] += 1
            elif st.kind == "REAM":
                s.reamers[st.drill_name] = s.reamers.get(st.drill_name, 0) + 1
            elif st.kind in ("CSINK", "CBORE"):
                s.cutters[st.drill_name] = s.cutters.get(st.drill_name, 0) + 1
            elif st.kind != "PUNCH":
                d = s.drills.setdefault(st.drill_name, [st.drill_d, 0])
                d[1] += 1
            steel = getattr(st, "steel", None)
            key = (j.Name, st.pass_, round(st.entry.x, 3), round(st.entry.y, 3), round(st.entry.z, 3))
            if steel is not None and key not in seen_hole:      # one bushing per guide hole (coaxial steps share)
                seen_hole.add(key)
                bush.append(steel)
    s.bushings = BU.buy_list(bush)
    s.collars = sorted({round(v[1], 3) for v in s.end_mills.values()})
    for i, j in enumerate(tree.jigs(job)):
        for n in getattr(j, "Notes", []) or []:
            k = n.lower().find("hardware: ")
            if k >= 0:
                what = n[k + 10:].split(" - ")[0].split(" (")[0].strip()
                s.hardware.append("J%d: %s" % (i + 1, what))
    for o in tree.active_operations(job):
        if OPS.is_guide_family((o.Proxy.FAMILIES or ("drill",))[0]) and not isinstance(o.Proxy, OPS.Punch):
            continue
        t = getattr(o, "ToolName", "") or ""
        if t and t not in s.tools:
            s.tools.append(t)
        if isinstance(o.Proxy, OPS.Straightedge) and "steel straightedge (a level or rule, clamped)" not in s.tools:
            s.tools.append("steel straightedge (a level or rule, clamped)")
    for i, j in enumerate(tree.jigs(job)):
        for n in getattr(j, "Notes", []) or []:
            if "steel strip" in n and "slot" in n:
                s.strips.append("J%d: %s" % (i + 1, n.split(" - ")[0].replace("glue or clamp a ", "")))
    fams = {j.Family for j in tree.jigs(job) if getattr(j, "Active", True)}
    if fams & {"cutoff", "saw"}:
        s.hand.append("hacksaw (24 tpi blade for steel, 18 for aluminium)")
    if fams & {"cutoff", "file", "saw"}:
        s.hand.append("flat file (bastard + second cut), a scriber and a small engineer's square")
    if s.taps:
        s.hand.append("tap wrench and cutting oil")
    if s.end_mills:
        s.hand.append("calipers (to sand the depth spacers to size)")
    elif s.drills or fams & {"cutoff", "file"}:
        s.hand.append("calipers")
    try:
        mat = materials.get(job.Material)
        if mat.steel and s.drills:
            s.hand.append("cutting oil")
    except Exception:
        pass
    s.hand = list(dict.fromkeys(s.hand))
    return s


def lines(s, units="mm"):
    """The shopping list as short lines (for the shop steps)."""
    f = (lambda mm: '%.3f"' % (mm / 25.4)) if units == "inch" else (lambda mm: "%g mm" % round(mm, 2))
    out = []
    if s.bar:
        out.append("Bar: %s" % s.bar)
    if s.drills:
        out.append("Drills: %s" % ", ".join(n for n, _ in sorted(s.drills.items(), key=lambda kv: kv[1][0])))
    if s.taps:
        out.append("Taps: %s" % ", ".join(sorted(s.taps)))
    if s.reamers:
        out.append("Reamers: %s" % ", ".join(sorted(s.reamers)))
    if s.cutters:
        out.append("Cutters: %s" % ", ".join(sorted(s.cutters)))
    if s.end_mills:
        out.append("End mills (centre-cutting): %s" % ", ".join(sorted(s.end_mills)))
    if s.bushings:
        out.append("Steel drill bushings: %s" % "; ".join("%d x %s" % (n, b.describe()) for b, n in s.bushings))
    if s.collars:
        out.append("Shaft collars (set-screw) to fit the end mill shank%s: %s"
                   % ("s" if len(s.collars) > 1 else "", ", ".join(f(c) for c in s.collars)))
    if s.tools:
        out.append("Tools for the templates: %s" % ", ".join(s.tools))
    if s.strips:
        out.append("Hardened strips for the filing guide (ground O1 flat stock, hardened - or pieces of an old "
                   "file; mild steel would just get filed away): %s" % "; ".join(s.strips))
    if s.hardware:
        out.append("Hardware: %s" % "; ".join(s.hardware))
    if s.hand:
        out.append("Hand tools: %s" % ", ".join(s.hand))
    return out
