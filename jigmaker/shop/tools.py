"""The tool library: the hand tools you own (like CAM's ToolBit library), kept as plain dicts in a JSON file."""
import json
import os

from . import drills
from .units import IN

# kind -> (fields that matter, help)
KINDS = {
    "Drill": (["diameter"], "Twist drill. Your drill set (Settings) is always available; add odd sizes here."),
    "Tap": (["thread", "diameter", "tap_drill", "pitch"], "Thread tap. Diameter = major (nominal) diameter."),
    "Reamer": (["diameter"], "Hand / machine reamer for accurate holes."),
    "Countersink": (["diameter", "angle"], "Countersink. Diameter = body diameter, angle = included angle."),
    "Counterbore": (["diameter", "pilot"], "Counterbore / spot-face cutter (piloted or not)."),
    "Center punch": (["diameter"], "Centre punch (or automatic punch). Diameter = body diameter the guide fits."),
    "Rotary bit (Dremel)": (["diameter", "bushing_od", "max_depth"],
                            "Dremel / trim-router bit. The guide bushing (or bearing) follows the template."),
    "Saw": (["kerf"], "Hacksaw, jeweller's saw, coping saw... Kerf = width of the cut."),
    "File": ([], "Hand file (a flat file with one safe - smooth - edge does most jobs). Filing guides are all printed."),
    "Straightedge tool": (["offset", "kerf"],
                          "Angle grinder, jigsaw or circular saw run along a clamped straightedge. Offset = distance "
                          "from the cutting edge of the wheel / blade to the edge of the guard / shoe that rides the "
                          "straightedge (measure yours!)."),
    "Sander": ([], "Disc or belt sander (for radius pivot jigs)."),
    "End mill": (["diameter", "shank", "max_depth", "length"],
                 "Centre-cutting end mill (2 or 4 flute, HSS or carbide). In a drill press it only PLUNGES straight "
                 "down - for flat-bottom holes and counterbores - with its shank running in a steel bushing in the "
                 "jig. Never push it sideways: a drill chuck isn't made for side loads. Max cutting depth = its "
                 "flute length; overall length = tip to end of the shank (0 = a standard short end mill's)."),
}
KIND_NAMES = list(KINDS)
FIELD_INFO = {
    "diameter": ("Diameter", "mm"), "thread": ("Thread", ""), "tap_drill": ("Tap drill", "mm"),
    "pitch": ("Pitch", "mm"), "angle": ("Angle", "deg"), "pilot": ("Pilot diameter", "mm"),
    "bushing_od": ("Guide bushing / bearing OD", "mm"), "max_depth": ("Max cutting depth", "mm"),
    "kerf": ("Kerf", "mm"), "insert": ("Steel insert thickness", "mm"), "offset": ("Straightedge offset", "mm"),
    "shank": ("Shank diameter", "mm"), "length": ("Overall length", "mm"),
}
# Every standard thread you can buy a tap for (McMaster-Carr / any industrial supplier), with the usual tap drill
# (~75 % thread). (name, major mm, tap drill mm, pitch mm)
METRIC_TAPS = [
    ("M1.6x0.35", 1.6, 1.25, 0.35), ("M2x0.4", 2.0, 1.6, 0.4), ("M2.5x0.45", 2.5, 2.05, 0.45),
    ("M3x0.5", 3.0, 2.5, 0.5), ("M3.5x0.6", 3.5, 2.9, 0.6), ("M4x0.7", 4.0, 3.3, 0.7), ("M5x0.8", 5.0, 4.2, 0.8),
    ("M6x1", 6.0, 5.0, 1.0), ("M8x1.25", 8.0, 6.8, 1.25), ("M10x1.5", 10.0, 8.5, 1.5), ("M12x1.75", 12.0, 10.2, 1.75),
    ("M14x2", 14.0, 12.0, 2.0), ("M16x2", 16.0, 14.0, 2.0), ("M18x2.5", 18.0, 15.5, 2.5),
    ("M20x2.5", 20.0, 17.5, 2.5), ("M22x2.5", 22.0, 19.5, 2.5), ("M24x3", 24.0, 21.0, 3.0),
    ("M27x3", 27.0, 24.0, 3.0), ("M30x3.5", 30.0, 26.5, 3.5),
    # fine
    ("M5x0.5", 5.0, 4.5, 0.5), ("M6x0.75", 6.0, 5.25, 0.75), ("M8x1", 8.0, 7.0, 1.0), ("M10x1.25", 10.0, 8.8, 1.25),
    ("M10x1", 10.0, 9.0, 1.0), ("M12x1.5", 12.0, 10.5, 1.5), ("M12x1.25", 12.0, 10.8, 1.25),
    ("M14x1.5", 14.0, 12.5, 1.5), ("M16x1.5", 16.0, 14.5, 1.5), ("M18x1.5", 18.0, 16.5, 1.5),
    ("M20x2", 20.0, 18.0, 2.0), ("M20x1.5", 20.0, 18.5, 1.5), ("M22x1.5", 22.0, 20.5, 1.5),
    ("M24x2", 24.0, 22.0, 2.0), ("M24x1.5", 24.0, 22.5, 1.5)]
# (name, major in, tap drill in, threads per inch)
INCH_TAPS = [
    ("#1-64 UNC", .073, .0595, 64), ("#2-56 UNC", .086, .070, 56), ("#3-48 UNC", .099, .0785, 48),
    ("#4-40 UNC", .112, .089, 40), ("#5-40 UNC", .125, .1015, 40), ("#6-32 UNC", .138, .1065, 32),
    ("#8-32 UNC", .164, .136, 32), ("#10-24 UNC", .190, .1495, 24), ("#12-24 UNC", .216, .177, 24),
    ('1/4"-20 UNC', .250, .201, 20), ('5/16"-18 UNC', .3125, .257, 18), ('3/8"-16 UNC', .375, .3125, 16),
    ('7/16"-14 UNC', .4375, .368, 14), ('1/2"-13 UNC', .500, .421875, 13), ('9/16"-12 UNC', .5625, .484375, 12),
    ('5/8"-11 UNC', .625, .53125, 11), ('3/4"-10 UNC', .750, .65625, 10), ('7/8"-9 UNC', .875, .765625, 9),
    ('1"-8 UNC', 1.0, .875, 8),
    ("#0-80 UNF", .060, .0469, 80), ("#1-72 UNF", .073, .0595, 72), ("#2-64 UNF", .086, .070, 64),
    ("#3-56 UNF", .099, .082, 56), ("#4-48 UNF", .112, .0935, 48), ("#5-44 UNF", .125, .104, 44),
    ("#6-40 UNF", .138, .113, 40), ("#8-36 UNF", .164, .136, 36), ("#10-32 UNF", .190, .159, 32),
    ("#12-28 UNF", .216, .182, 28), ('1/4"-28 UNF', .250, .213, 28), ('5/16"-24 UNF', .3125, .272, 24),
    ('3/8"-24 UNF', .375, .332, 24), ('7/16"-20 UNF', .4375, .390625, 20), ('1/2"-20 UNF', .500, .453125, 20),
    ('9/16"-18 UNF', .5625, .515625, 18), ('5/8"-18 UNF', .625, .578125, 18), ('3/4"-16 UNF', .750, .6875, 16),
    ('7/8"-14 UNF', .875, .8125, 14), ('1"-12 UNF', 1.0, .921875, 12),
    ('1/8"-27 NPT (taper)', .405, .34375, 27), ('1/4"-18 NPT (taper)', .540, .4375, 18),
    ('3/8"-18 NPT (taper)', .675, .578125, 18), ('1/2"-14 NPT (taper)', .840, .71875, 14)]


def minor_diameter(t):
    """The internal thread's basic minor diameter (what a modelled thread's crests are at): D - 1.0825 P."""
    return round(t["diameter"] - 1.0825 * (t["pitch"] or 0.0), 3)


RARE_THREADS = ("#0-", "#1-", "#3-", "#5-", "#12-", "M3.5x", "M5x0.5", "M6x0.75", "M10x1 ", "M20x2 ", "M24x1.5",
                "NPT")


def is_common_thread(t):
    name = t.get("thread", "") + " "
    return not any(r in name for r in RARE_THREADS)


def is_metric_thread(t):
    return str(t.get("thread", "")).upper().startswith("M")


def likely_thread(tools, hole_d, units=None):
    """(tap, sure) for a hole that looks threaded: sure = modelled at a common thread's tap drill (or up to
    0.15 mm over - a modelled thread's crests) in the part's own units (a thread from the other system is
    offered, not assumed); not sure = only near its minor or major size. None otherwise."""
    c = thread_candidates(tools, hole_d)
    good = [t for t, how in c if how == "tap drill" and t["tap_drill"] - 0.05 <= hole_d <= t["tap_drill"] + 0.15
            and is_common_thread(t)]
    if units in ("mm", "inch"):
        mine = [t for t in good if is_metric_thread(t) == (units == "mm")]
        if mine:
            return mine[0], True
        if good:
            return good[0], False
    elif good:
        return good[0], True
    return (c[0][0], False) if c else None


def thread_candidates(tools, hole_d):
    """Taps a hole of this size could be threaded for: [(tool, 'tap drill' | 'minor' | 'major')], best first.
    A hole modelled at the tap drill or the thread's minor diameter (a modelled thread) is threaded; one at the
    major size might be (or might be a close-fit clearance hole)."""
    out = []
    for t in of_kind(tools, "Tap"):
        td, d1 = t["tap_drill"], minor_diameter(t)
        if min(td, d1) - 0.1 <= hole_d <= max(td, d1) + 0.15:
            how = "tap drill" if abs(hole_d - td) <= abs(hole_d - d1) else "minor"
            out.append((abs(hole_d - (td if how == "tap drill" else d1)), t, how))
        elif abs(hole_d - t["diameter"]) <= 0.1:
            out.append((10 + abs(hole_d - t["diameter"]), t, "major"))
    out.sort(key=lambda x: x[0])
    return [(t, how) for _, t, how in out]
HACKSAW = "Hacksaw"
CARBIDE = 'Dremel carbide cutter 1/8" (steel) + 5/16" bushing'
PATTERN = 'Pattern bit 1/2" (top bearing, trim router - aluminium / brass)'


def tool(kind, name, **kw):
    t = dict(kind=kind, name=name, diameter=0.0, thread="", tap_drill=0.0, pitch=0.0, angle=0.0, pilot=0.0,
             bushing_od=0.0, max_depth=0.0, kerf=0.0, insert=0.0, offset=0.0, shank=0.0, length=0.0)
    t.update(kw)
    return t


def defaults():
    L = [tool("Tap", "Tap " + n, thread=n, diameter=d, tap_drill=td, pitch=p) for n, d, td, p in METRIC_TAPS]
    L += [tool("Tap", "Tap " + n, thread=n, diameter=round(d * IN, 3), tap_drill=round(td * IN, 3),
               pitch=round(IN / tpi, 4)) for n, d, td, tpi in INCH_TAPS]
    L += [tool("Reamer", "Reamer %g mm H7" % d, diameter=float(d)) for d in (3, 4, 5, 6, 8, 10)]
    L += [tool("Reamer", "Reamer " + n, diameter=round(d * IN, 3)) for n, d in
          (('1/8"', .125), ('3/16"', .1875), ('1/4"', .25))]
    # the body sizes McMaster-Carr sells: 90 deg (DIN 335, metric flat heads) and 82 deg (inch flat heads)
    L += [tool("Countersink", "Countersink 90° %g mm" % d, diameter=d, angle=90.0)
          for d in (6.3, 8.3, 10.4, 12.4, 16.5, 20.5, 25.0)]
    L += [tool("Countersink", 'Countersink 82° %s"' % n, diameter=round(d * IN, 2), angle=82.0)
          for n, d in (("1/4", .25), ("3/8", .375), ("1/2", .5), ("5/8", .625), ("3/4", .75), ("1", 1.0))]
    L += [tool("Counterbore", "Counterbore %s socket head (%.1f / pilot %.1f)" % (n, d, pl), diameter=d, pilot=pl)
          for n, d, pl in (("M3", 6.5, 3.4), ("M4", 8.0, 4.5), ("M5", 10.0, 5.5), ("M6", 11.0, 6.6),
                           ("M8", 15.0, 9.0), ("#10", 10.32, 5.1), ('1/4"', 11.11, 6.75))]
    L += [tool("Center punch", "Centre punch 1/4\" body", diameter=6.35),
          tool("Rotary bit (Dremel)", 'Dremel 1/8" router bit + 5/16" bushing', diameter=3.175, bushing_od=7.94,
               max_depth=10.0),
          tool("Rotary bit (Dremel)", "Flush-trim bit 1/4\" (bearing)", diameter=6.35, bushing_od=6.35,
               max_depth=12.0),
          tool("Rotary bit (Dremel)", CARBIDE, diameter=3.175, bushing_od=7.94, max_depth=8.0),
          tool("Rotary bit (Dremel)", PATTERN, diameter=12.7, bushing_od=12.7, max_depth=25.0),
          tool("Rotary bit (Dremel)", 'Dremel carbide cutter 1/16" (steel, small corners) + 5/16" bushing',
               diameter=1.6, bushing_od=7.94, max_depth=5.0),
          tool("Saw", HACKSAW, kerf=1.0),
          tool("Saw", "Jeweller's saw", kerf=0.35),
          tool("File", "Flat file, safe edge"),
          tool("Straightedge tool", "Angle grinder 1 mm cut-off (measure offset!)", offset=0.0, kerf=1.0),
          tool("Straightedge tool", "Jigsaw, metal blade (measure offset!)", offset=0.0, kerf=1.5),
          tool("Sander", "Disc sander")]
    # the shank sizes the bushing: small metric end mills have a 6 mm shank, small inch ones 3/8".
    # Metric end mills come in every whole millimetre (McMaster-Carr, 2-20, then 22 / 25): FreeCAD's screw-standard
    # counterbores need them - ISO 4762 + 7089 (cap screw + washer) is 9 / 10 / 13 / 15 / 18 / 24 mm for M3-M10
    L += [tool("End mill", "End mill %g mm" % d, diameter=float(d), shank=float(max(d, 6)),
               max_depth=end_mill_size(d)[0], length=end_mill_size(d)[1]) for d in METRIC_END_MILLS]
    L += [tool("End mill", 'End mill %s' % n, diameter=round(d * IN, 3), shank=round(sh * IN, 3),
               max_depth=end_mill_size(d * IN, True)[0], length=end_mill_size(d * IN, True)[1])
          for n, d, sh in (('1/8"', .125, .375), ('3/16"', .1875, .375), ('1/4"', .25, .375), ('5/16"', .3125, .375),
                           ('3/8"', .375, .375), ('7/16"', .4375, .5), ('1/2"', .5, .5), ('5/8"', .625, .625),
                           ('3/4"', .75, .75))]
    return L


# Standard short HSS end mills - flute length and overall length (mm), by cutter diameter: metric DIN 844 K
# (stub-ish "short"), inch the usual regular-length catalogue sizes. Used when a tool doesn't say its own.
END_MILL_METRIC = [(2, 7, 51), (3, 8, 52), (4, 11, 55), (5, 13, 57), (6, 13, 57), (8, 19, 63), (10, 22, 72),
                   (12, 26, 83), (14, 26, 83), (16, 32, 92), (18, 32, 92), (20, 38, 104)]
END_MILL_INCH = [(.125, .375, 2.3125), (.1875, .5, 2.375), (.25, .625, 2.4375), (.3125, .75, 2.5), (.375, .75, 2.5),
                 (.4375, 1.0, 3.0), (.5, 1.0, 3.0), (.625, 1.625, 3.75), (.75, 1.625, 3.875), (1.0, 2.0, 4.5)]


METRIC_END_MILLS = tuple(range(2, 21)) + (22, 24, 25)


def end_mill_size(d, inch=False):
    """(flute length, overall length) in mm of a standard short end mill of cutter diameter d (mm): the nearest
    catalogue size at or above it."""
    if inch:
        for di, fl, ol in END_MILL_INCH:
            if d / IN <= di + 1e-3:
                return round(fl * IN, 1), round(ol * IN, 1)
        return round(END_MILL_INCH[-1][1] * IN, 1), round(END_MILL_INCH[-1][2] * IN, 1)
    for dm, fl, ol in END_MILL_METRIC:
        if d <= dm + 1e-3:
            return float(fl), float(ol)
    return float(END_MILL_METRIC[-1][1]), float(END_MILL_METRIC[-1][2])


def end_mill_reach(t):
    """(flute length, overall length, estimated?) for an end mill tool - its own numbers, or a standard one's."""
    inch = '"' in t.get("name", "")
    fl, ol = end_mill_size(t.get("diameter", 0.0), inch)
    own_f, own_l = t.get("max_depth", 0.0) or 0.0, t.get("length", 0.0) or 0.0
    return (own_f or fl, own_l or ol, not (own_f and own_l))


def drill_tools(set_name, custom=""):
    return [tool("Drill", "Drill " + n, diameter=d) for n, d in drills.sizes(set_name, custom)]


def of_kind(tools, kind):
    return [t for t in tools if t["kind"] == kind]


def find(tools, name):
    return next((t for t in tools if t["name"] == name), None)


def match_tap(tools, hole_d, tol=0.15, nominal=True):
    """A tap for a hole modelled at its tap-drill size (or, with nominal, at its major size)."""
    best = None
    for t in of_kind(tools, "Tap"):
        for ref in ((t["tap_drill"], t["diameter"]) if nominal else (t["tap_drill"],)):
            err = abs(ref - hole_d)
            if err <= tol and (best is None or err < best[0]):
                best = (err, t)
    return best[1] if best else None


def match_diameter(tools, kind, d, tol=0.05):
    c = [t for t in of_kind(tools, kind) if abs(t["diameter"] - d) <= tol]
    return min(c, key=lambda t: abs(t["diameter"] - d)) if c else None


def describe(t):
    k = t["kind"]
    if k == "Tap":
        return "%s (tap drill %.2f mm)" % (t["thread"], t["tap_drill"])
    if k == "Rotary bit (Dremel)":
        return "bit Ø%.2f, bushing Ø%.2f" % (t["diameter"], t["bushing_od"])
    if k == "Countersink":
        return "Ø%.1f %g°" % (t["diameter"], t["angle"])
    if k == "Saw":
        return "kerf %.2f mm" % t["kerf"]
    if k == "Straightedge tool":
        return "offset %.1f mm, kerf %.1f mm" % (t["offset"], t["kerf"])
    if k == "File":
        return ""
    if k == "Sander":
        return ""
    if k == "End mill" and t.get("shank", 0) > t["diameter"] + 0.01:
        return "Ø%.2f mm, shank Ø%.2f" % (t["diameter"], t["shank"])
    return "Ø%.2f mm" % t["diameter"]


def validate(t):
    """Problems with a tool definition."""
    k = t.get("kind")
    if k not in KINDS:
        return ["Unknown tool kind %r" % k]
    errs = [] if t.get("name") else ["Give the tool a name"]
    for f in KINDS[k][0]:
        if f in ("thread", "max_depth", "pilot", "length"):
            continue
        if f == "offset":
            if t.get(f, 0) <= 0:
                errs.append("Measure and enter the straightedge offset for %s" % t["name"])
        elif t.get(f, 0) <= 0:
            errs.append("%s: %s must be above zero" % (t["name"], FIELD_INFO[f][0]))
    if k == "Rotary bit (Dremel)" and t["bushing_od"] < t["diameter"]:
        errs.append("%s: the bushing / bearing must be at least as big as the bit" % t["name"])
    if k == "Tap" and t["tap_drill"] >= t["diameter"]:
        errs.append("%s: tap drill must be smaller than the tap" % t["name"])
    return errs


def offset_warning(t):
    name = t["name"].split(",")[0].split("(")[0].strip().lower()
    return ("Measure your %s's straightedge offset: the distance from the blade / wheel to the edge of the shoe "
            "or guard that runs on the straightedge. Enter it in Tool library - the templates are placed from it."
            % name)


# ------------------------------------------------------------------ the library file

def library_path():
    try:
        import FreeCAD
        base = FreeCAD.getUserAppDataDir()
    except Exception:
        base = os.path.expanduser("~")
    return os.path.join(base, "JigMaker", "tools.json")


_cache = {}


def load(path=None):
    """Your library. Built-in tools added in a newer version show up; ones you deleted stay deleted."""
    path = path or library_path()
    try:
        st = os.stat(path)
        # size + inode too: some filesystems keep whole-second times, and an edit inside that second (or a
        # save that replaces the file) would otherwise read the old library from the cache
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return defaults()
    if _cache.get(path, (None,))[0] == stamp:
        return [dict(t) for t in _cache[path][1]]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError):
        return defaults()
    out = []
    for d in data.get("tools", []):
        t = tool(d.get("kind", "Drill"), d.get("name", "?"))
        t.update({k: v for k, v in d.items() if k in t})
        out.append(t)
    seen = set(data.get("seen_defaults", []) or [t["name"] for t in out])
    have = {t["name"] for t in out}
    out += [t for t in defaults() if t["name"] not in have and t["name"] not in seen]
    _cache[path] = (stamp, [dict(t) for t in out])
    return out


def save(tools, path=None):
    path = path or library_path()
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "tools": tools, "seen_defaults": [t["name"] for t in defaults()]}, f, indent=1)
    _cache.pop(path, None)
    return path


def everything(set_name, custom=""):
    """Your drill set plus your library."""
    return drill_tools(set_name, custom) + load()
