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
    "File": (["insert"], "Hand file. Insert = thickness of the steel strip glued into filing guides."),
    "Straightedge tool": (["offset", "kerf"],
                          "Angle grinder, jigsaw or circular saw run along a clamped straightedge. Offset = distance "
                          "from the cutting edge of the wheel / blade to the edge of the guard / shoe that rides the "
                          "straightedge (measure yours!)."),
    "Sander": ([], "Disc or belt sander (for radius pivot jigs)."),
}
KIND_NAMES = list(KINDS)
FIELD_INFO = {
    "diameter": ("Diameter", "mm"), "thread": ("Thread", ""), "tap_drill": ("Tap drill", "mm"),
    "pitch": ("Pitch", "mm"), "angle": ("Angle", "deg"), "pilot": ("Pilot diameter", "mm"),
    "bushing_od": ("Guide bushing / bearing OD", "mm"), "max_depth": ("Max cutting depth", "mm"),
    "kerf": ("Kerf", "mm"), "insert": ("Steel insert thickness", "mm"), "offset": ("Straightedge offset", "mm"),
}
METRIC_TAPS = [("M2x0.4", 2.0, 1.6, 0.4), ("M2.5x0.45", 2.5, 2.05, 0.45), ("M3x0.5", 3.0, 2.5, 0.5),
               ("M4x0.7", 4.0, 3.3, 0.7), ("M5x0.8", 5.0, 4.2, 0.8), ("M6x1", 6.0, 5.0, 1.0),
               ("M8x1.25", 8.0, 6.8, 1.25), ("M10x1.5", 10.0, 8.5, 1.5), ("M12x1.75", 12.0, 10.2, 1.75)]
INCH_TAPS = [("#4-40 UNC", .112, .089, 40), ("#6-32 UNC", .138, .1065, 32), ("#8-32 UNC", .164, .136, 32),
             ("#10-24 UNC", .190, .1495, 24), ("#10-32 UNF", .190, .159, 32), ('1/4"-20 UNC', .250, .201, 20),
             ('1/4"-28 UNF', .250, .213, 28), ('5/16"-18 UNC', .3125, .257, 18), ('3/8"-16 UNC', .375, .3125, 16),
             ('1/2"-13 UNC', .500, .421875, 13)]
HACKSAW = "Hacksaw"
CARBIDE = 'Dremel carbide cutter 1/8" (steel) + 5/16" bushing'


def tool(kind, name, **kw):
    t = dict(kind=kind, name=name, diameter=0.0, thread="", tap_drill=0.0, pitch=0.0, angle=0.0, pilot=0.0,
             bushing_od=0.0, max_depth=0.0, kerf=0.0, insert=0.0, offset=0.0)
    t.update(kw)
    return t


def defaults():
    L = [tool("Tap", "Tap " + n, thread=n, diameter=d, tap_drill=td, pitch=p) for n, d, td, p in METRIC_TAPS]
    L += [tool("Tap", "Tap " + n, thread=n, diameter=round(d * IN, 3), tap_drill=round(td * IN, 3),
               pitch=round(IN / tpi, 4)) for n, d, td, tpi in INCH_TAPS]
    L += [tool("Reamer", "Reamer %g mm H7" % d, diameter=float(d)) for d in (3, 4, 5, 6, 8, 10)]
    L += [tool("Reamer", "Reamer " + n, diameter=round(d * IN, 3)) for n, d in
          (('1/8"', .125), ('3/16"', .1875), ('1/4"', .25))]
    L += [tool("Countersink", "Countersink 90° 12.4 mm", diameter=12.4, angle=90.0),
          tool("Countersink", 'Countersink 82° 1/2"', diameter=12.7, angle=82.0)]
    L += [tool("Counterbore", "Counterbore %s socket head (%.1f / pilot %.1f)" % (n, d, pl), diameter=d, pilot=pl)
          for n, d, pl in (("M3", 6.5, 3.4), ("M4", 8.0, 4.5), ("M5", 10.0, 5.5), ("M6", 11.0, 6.6),
                           ("M8", 15.0, 9.0), ("#10", 10.32, 5.1), ('1/4"', 11.11, 6.75))]
    L += [tool("Center punch", "Centre punch 1/4\" body", diameter=6.35),
          tool("Rotary bit (Dremel)", 'Dremel 1/8" router bit + 5/16" bushing', diameter=3.175, bushing_od=7.94,
               max_depth=10.0),
          tool("Rotary bit (Dremel)", "Flush-trim bit 1/4\" (bearing)", diameter=6.35, bushing_od=6.35,
               max_depth=12.0),
          tool("Rotary bit (Dremel)", CARBIDE, diameter=3.175, bushing_od=7.94, max_depth=8.0),
          tool("Rotary bit (Dremel)", 'Dremel carbide cutter 1/16" (steel, small corners) + 5/16" bushing',
               diameter=1.6, bushing_od=7.94, max_depth=5.0),
          tool("Saw", HACKSAW, kerf=1.0),
          tool("Saw", "Jeweller's saw", kerf=0.35),
          tool("File", "Flat file + 3 mm steel strip", insert=3.0),
          tool("Straightedge tool", "Angle grinder 1 mm cut-off (measure offset!)", offset=0.0, kerf=1.0),
          tool("Straightedge tool", "Jigsaw, metal blade (measure offset!)", offset=0.0, kerf=1.5),
          tool("Sander", "Disc sander")]
    return L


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
        return "steel strip %.1f mm" % t["insert"]
    if k == "Sander":
        return ""
    return "Ø%.2f mm" % t["diameter"]


def validate(t):
    """Problems with a tool definition."""
    k = t.get("kind")
    if k not in KINDS:
        return ["Unknown tool kind %r" % k]
    errs = [] if t.get("name") else ["Give the tool a name"]
    for f in KINDS[k][0]:
        if f in ("thread", "max_depth", "pilot"):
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
        stamp = os.path.getmtime(path)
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
