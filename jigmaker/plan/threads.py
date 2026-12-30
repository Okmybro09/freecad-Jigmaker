"""Threads the model SAYS are there: FreeCAD PartDesign Hole features with "Threaded" ticked, and modelled threads
(an imported STEP's helical faces) measured from a 2D section through their axis (geom/threadsec.py).

A plain hole only hints at a thread by its size (a 5.0 mm hole could be an M6 tap drill or a clearance hole), so
auto-program only offers those, unticked. A Hole feature that's Threaded names its thread (ThreadType + ThreadSize),
so its holes are tapped for sure. Each geometric hole is matched to the feature that made it: its axis runs inside
the feature's cutting tool (AddSubShape) and its diameter is the thread's tap drill, minor or major size (FreeCAD
cuts a threaded hole at one of those, depending on version and settings)."""
import re

from ..doc.props import part_shape
from ..shop import tools as TL

IN = 25.4


def hole_features(model):
    """The PartDesign Hole features of the body the model belongs to (or is)."""
    body = None
    try:
        if getattr(model, "TypeId", "") == "PartDesign::Body":
            body = model
        else:
            for o in getattr(model, "InList", []) or []:
                if getattr(o, "TypeId", "") == "PartDesign::Body":
                    body = o
                    break
    except Exception:
        body = None
    objs = list(getattr(body, "Group", []) or []) if body is not None else [model]
    return [o for o in objs if getattr(o, "TypeId", "") == "PartDesign::Hole"], body


def _pitch_of(size):
    m = re.search(r"x\s*([\d.]+)", str(size))
    return float(m.group(1)) if m else None


def feature_tap(lib, feat):
    """The library tap for a Threaded Hole feature, or None (with why)."""
    size = str(getattr(feat, "ThreadSize", "") or "")
    kind = str(getattr(feat, "ThreadType", "") or "")
    taps = TL.of_kind(lib, "Tap")
    if "metric" in kind.lower() or size.upper().startswith("M"):
        m = re.match(r"\s*M\s*([\d.]+)", size, re.I)
        if not m:
            return None, "can't read the thread size %r" % size
        d = float(m.group(1))
        pitch = _pitch_of(size)
        cands = [t for t in taps if TL.is_metric_thread(t) and abs(t["diameter"] - d) < 0.05]
        if pitch is not None:
            cands = [t for t in cands if abs(t["pitch"] - pitch) < 0.01] or cands
        elif cands:                             # coarse: the biggest pitch of that size
            cands = [max(cands, key=lambda t: t["pitch"])]
    else:
        # UNC / UNF / UNEF: "1/4", "#10", "1/4-20" ...
        s = size.replace('"', "").strip()
        m = re.match(r"#?\s*(\d+)\s*/\s*(\d+)", s)
        if m and not s.startswith("#"):
            d = IN * float(m.group(1)) / float(m.group(2))
        else:
            m2 = re.match(r"#\s*(\d+)", s)
            if not m2:
                return None, "can't read the thread size %r" % size
            d = IN * (0.060 + 0.013 * int(m2.group(1)))       # numbered screw sizes
        fam = "UNF" if "unf" in kind.lower() else "UNEF" if "unef" in kind.lower() else "UNC"
        cands = [t for t in taps if not TL.is_metric_thread(t) and abs(t["diameter"] - d) < 0.1 and
                 fam in t["thread"]]
        tpi = re.search(r"-\s*(\d+)", s)
        if tpi and cands:
            cands = [t for t in cands if ("-%s " % tpi.group(1)) in (t["thread"] + " ")] or cands
    if not cands:
        return None, "no %s tap in your tool library" % size
    return cands[0], ""


def modelled_threads(job, holes, lib=None):
    """{hole key: (tap, feature label)} for holes a Threaded Hole feature made; plus [notes] for features that
    couldn't be used (a modelled helix, an unknown size)."""
    lib = lib if lib is not None else TL.load()
    feats, body = hole_features(job.Model)
    out, notes = {}, []
    try:
        whole = part_shape(job.Model)
    except Exception:
        whole = None
    for ft in feats:
        if not getattr(ft, "Threaded", False):
            continue
        t, why = feature_tap(lib, ft)
        if t is None:
            notes.append("%s is threaded (%s), but %s - add the Tap operation by hand."
                         % (ft.Label, getattr(ft, "ThreadSize", "?"), why))
            continue
        if getattr(ft, "ModelThread", False):
            notes.append("%s has Model thread ticked: Jig Maker reads the thread from the feature, so it's tapped "
                         "anyway - but untick Model thread if the hole isn't found (a helix isn't a drilled hole)."
                         % ft.Label)
        tool_shape = getattr(ft, "AddSubShape", None)
        shapes = []
        if tool_shape is not None and not tool_shape.isNull():
            shapes.append(tool_shape)
            try:
                if body is not None:
                    g = tool_shape.copy()
                    g.Placement = body.Placement.multiply(g.Placement)
                    shapes.append(g)
            except Exception:
                pass
        sizes = (t["tap_drill"], TL.minor_diameter(t), t["diameter"])
        for h in holes:
            if not any(abs(h.diameter - s) <= 0.16 for s in sizes):
                continue
            if shapes:
                p = h.point(0.5 * (h.t0 + h.t1))
                if not any(_inside(sh, p) for sh in shapes):
                    continue
            out.setdefault(h.key, (t, ft.Label))
    try:
        got, n2 = measured_threads(holes, lib, getattr(job, "SheetUnits", "mm"))
    except Exception:
        got, n2 = {}, []
    for k, v in got.items():
        out.setdefault(k, v)
    return out, notes + n2


PITCH_TOL = 0.04          # measured pitch within 4 % (M5x0.8 / #10-32 are 0.8 % apart: the major tells them apart)
MAJOR_TOL = 0.02          # measured major within 2 % (0.15 mm at least): a section measures it to ~0.01 mm


def fit(tap, th):
    """How a tap fits a measured thread: (pitch error (fraction), major error (mm), close enough)."""
    p, d = tap.get("pitch") or 0.0, tap["diameter"]
    ep = abs(p - th["pitch"]) / th["pitch"] if th.get("pitch") else 0.0
    ed = abs(d - th["major"])
    ok = bool(th.get("pitch")) and p > 0 and ep <= PITCH_TOL and ed <= max(0.15, MAJOR_TOL * th["major"])
    return ep, ed, ok


def match_measured(lib, th, n=8):
    """Library taps ranked by how well they fit a thread measured from its section: [(tap, pitch error (fraction),
    major error (mm), close enough)] - best first."""
    out = []
    for t in TL.of_kind(lib, "Tap"):
        if (t.get("pitch") or 0.0) <= 0:
            continue
        ep, ed, ok = fit(t, th)
        score = ed / max(th["major"], 1.0) + (2.0 * ep if th.get("pitch") else 0.0)
        out.append((score, t, ep, ed, ok))
    out.sort(key=lambda x: x[0])
    return [x[1:] for x in out[:n]]


def fit_text(tap, th):
    """One line: does this tap fit the measured thread, and if not, by how much is it off."""
    ep, ed, ok = fit(tap, th)
    if ok:
        return "%s matches it (pitch %.3f mm, major %.2f mm)." % (tap["thread"], tap["pitch"], tap["diameter"])
    bits = []
    if th.get("pitch") and ep > PITCH_TOL:
        bits.append("pitch %.3f mm vs %.3f measured" % (tap["pitch"], th["pitch"]))
    if ed > max(0.15, MAJOR_TOL * th["major"]):
        bits.append("major %.2f mm vs %.2f measured" % (tap["diameter"], th["major"]))
    return "%s does NOT match it: %s." % (tap["thread"], "; ".join(bits) or "can't tell (pitch not measured)")


def describe_measured(th, units="mm"):
    f = (lambda x: "%.2f mm" % x) if units == "mm" else (lambda x: '%.4f"' % (x / IN))
    if not th.get("pitch"):
        return "modelled thread, major %s (too short to measure the pitch)" % f(th["major"])
    tpi = IN / th["pitch"]
    return "modelled thread, measured from a 2D section through it: pitch %.3f mm (%.1f TPI), major %s, minor %s" % (
        th["pitch"], tpi, f(th["major"]), f(th["minor"]))


def measured_threads(holes, lib, units="mm"):
    """{hole key: (tap, text)} for holes with a modelled thread that matches a library tap; [notes] for those that
    don't."""
    out, notes = {}, []
    for h in holes:
        th = getattr(h, "thread", None)
        if not th:
            continue
        best = match_measured(lib, th, 1)
        if best and best[0][3]:
            out[h.key] = (best[0][0], describe_measured(th, units))
        else:
            notes.append("%s: %s - no tap in the library matches; pick one in Auto-program's question for it."
                         % (h.label(units), describe_measured(th, units)))
    return out, notes


def _inside(shape, p):
    try:
        return shape.isInside(p, 0.05, True)
    except Exception:
        return False
