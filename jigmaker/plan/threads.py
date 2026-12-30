"""Threads the model SAYS are there: FreeCAD PartDesign Hole features with "Threaded" ticked, and modelled threads
(an imported STEP's helical faces) measured from a 2D section through their axis (geom/threadsec.py).

A plain hole only hints at a thread by its size (a 5.0 mm hole could be an M6 tap drill or a clearance hole), so
auto-program only offers those, unticked. A Hole feature that's Threaded names its thread (ThreadType + ThreadSize),
so its holes are tapped for sure. Each geometric hole is matched to the feature that made it: its axis runs inside
the feature's cutting tool (AddSubShape) and its diameter is the thread's tap drill, minor or major size (FreeCAD
cuts a threaded hole at one of those, depending on version and settings)."""
import re

from ..shop import tools as TL

IN = 25.4


TAPPED_KINDS = {"ISOMetricProfile": "metric", "ISOMetricFineProfile": "metric", "UNC": "UNC", "UNF": "UNF",
                "UNEF": "UNEF", "NPT": "NPT"}
HAND_ONLY = {"BSP": "British pipe (BSP)", "BSW": "Whitworth (BSW)", "BSF": "British fine (BSF)",
             "ISOTyre": "tyre valve", "NPS": "straight pipe (NPS)"}
PATTERNS = ("PartDesign::PolarPattern", "PartDesign::LinearPattern", "PartDesign::Mirrored",
            "PartDesign::MultiTransform")


def _body_of(model):
    try:
        if getattr(model, "TypeId", "") == "PartDesign::Body":
            return model
        for o in getattr(model, "InList", []) or []:
            if getattr(o, "TypeId", "") == "PartDesign::Body":
                return o
    except Exception:
        pass
    return None


def hole_features(model):
    """The PartDesign Hole features of the body the model belongs to (or is)."""
    body = _body_of(model)
    objs = list(getattr(body, "Group", []) or []) if body is not None else [model]
    return [o for o in objs if getattr(o, "TypeId", "") == "PartDesign::Hole"], body


def _pitch_of(size):
    m = re.search(r"x\s*([\d.]+)", str(size))
    return float(m.group(1)) if m else None


def _inch_size(s):
    """'1/4' -> 0.25, '1' -> 1.0, '1 1/4' -> 1.25, '#10' -> 0.19 (numbered screw sizes); None if unreadable."""
    s = s.replace('"', "").strip()
    m = re.match(r"^#\s*(\d+)$", s)
    if m:
        return 0.060 + 0.013 * int(m.group(1))
    m = re.match(r"^(\d+)?\s*(?:(\d+)\s*/\s*(\d+))?(?:\s*-\s*\d+)?$", s)
    if not m or (m.group(1) is None and m.group(2) is None):
        return None
    whole = float(m.group(1) or 0)
    frac = float(m.group(2)) / float(m.group(3)) if m.group(2) else 0.0
    return whole + frac


def feature_tap(lib, feat):
    """The library tap for a Threaded Hole feature, or None (with why). Only thread forms the library has taps
    for: ISO metric (coarse and fine), UNC / UNF / UNEF and NPT. British threads, tyre valves and left-hand threads
    get no tap - a UNC tap in a Whitworth hole, or a right-hand tap in a left-hand one, ruins the thread."""
    size = str(getattr(feat, "ThreadSize", "") or "")
    kind = str(getattr(feat, "ThreadType", "") or "")
    if kind in HAND_ONLY:
        return None, "a %s thread - Jig Maker's tool library has no %s taps; tap it by hand" % (
            HAND_ONLY[kind], kind)
    if kind and kind not in TAPPED_KINDS and kind != "None":
        return None, "a %s thread - no such taps in the tool library" % kind
    if str(getattr(feat, "ThreadDirection", "Right")) == "Left":
        return None, ("a LEFT-hand thread - the library's taps are right-hand; tap it by hand with a left-hand "
                      "%s tap" % size)
    taps = TL.of_kind(lib, "Tap")
    fam = TAPPED_KINDS.get(kind, "metric" if size.upper().startswith("M") else "UNC")
    if fam == "metric":
        m = re.match(r"\s*M\s*([\d.]+)", size, re.I)
        if not m:
            return None, "can't read the thread size %r" % size
        d = float(m.group(1))
        pitch = _pitch_of(size)
        cands = [t for t in taps if TL.is_metric_thread(t) and abs(t["diameter"] - d) < 0.05]
        if pitch is not None:
            cands = [t for t in cands if abs(t["pitch"] - pitch) < 0.01]
        elif cands:                             # coarse: the biggest pitch of that size
            cands = [max(cands, key=lambda t: t["pitch"])]
    elif fam == "NPT":
        # pipe sizes are names, not diameters: 1/8 NPT is 0.405" across
        s = size.replace('"', "").strip()
        cands = [t for t in taps if "NPT" in t["thread"] and t["thread"].replace('"', "").startswith(s + "-")]
    else:
        # UNC / UNF / UNEF: "1/4", "#10", "1", "1 1/4" ...
        dia = _inch_size(size)
        if dia is None:
            return None, "can't read the thread size %r" % size
        d = IN * dia
        cands = [t for t in taps if not TL.is_metric_thread(t) and abs(t["diameter"] - d) < 0.1 and
                 re.search(r"\b%s\b" % fam, t["thread"])]
        tpi = re.search(r"-\s*(\d+)", size)
        if tpi and cands:
            cands = [t for t in cands if ("-%s " % tpi.group(1)) in (t["thread"] + " ")] or cands
    if not cands:
        return None, "no %s %s tap in your tool library" % (size, fam if fam != "metric" else "")
    return cands[0], ""


def _tool_shapes(shape, body, feat=None):
    """The feature's tool shape as stored, in the feature's own frame (a body whose first sketch is on the XZ
    plane gives its features that sketch's rotated Placement - the hole over a step, or on a slope, was looked
    for in the wrong place), and both placed with the body (part_shape is global)."""
    out = []
    if shape is None or shape.isNull():
        return out
    places = [None]
    try:
        fp = getattr(feat, "Placement", None)
        if fp is not None and not fp.isIdentity():
            places.append(fp)
    except Exception:
        pass
    for pl in places:
        g = shape.copy()
        if pl is not None:
            g.Placement = pl.multiply(g.Placement)
        out.append(g)
        try:
            if body is not None and not body.Placement.isIdentity():
                b = g.copy()
                b.Placement = body.Placement.multiply(b.Placement)
                out.append(b)
        except Exception:
            pass
    return out


def _pattern_cuts(body, feat):
    """Material the pattern features copying `feat` cut away (the copies of its holes): [shapes]. A Polar /
    Linear Pattern, Mirrored or MultiTransform copies the hole, but its copies aren't in the Hole's own tool
    shape - so before 1.9.16 only the original was tapped, and the copies were drilled plain (countersunk ones
    only countersunk)."""
    out = []
    for o in list(getattr(body, "Group", []) or []) if body is not None else []:
        if getattr(o, "TypeId", "") not in PATTERNS:
            continue
        origs = list(getattr(o, "Originals", []) or [])
        for t in list(getattr(o, "Transformations", []) or []):          # MultiTransform's steps
            origs += list(getattr(t, "Originals", []) or [])
        if feat not in origs:
            continue
        try:
            base = o.BaseFeature.Shape if getattr(o, "BaseFeature", None) is not None else None
            if base is None or base.isNull() or o.Shape.isNull():
                continue
            cut = base.cut(o.Shape)
            if cut.Volume > 1e-6:
                out += _tool_shapes(cut, body)
        except Exception:
            continue
    return out


def thread_features(job, holes, lib=None):
    """({hole key: (tap, feature label)} the model says are threaded and the library can tap,
    [notes] for features that couldn't be used, {hole keys} threaded holes that must NOT be tapped by size -
    left-hand, British, unknown sizes: a size-matched tap would be the wrong one)."""
    lib = lib if lib is not None else TL.load()
    feats, body = hole_features(job.Model)
    out, notes, declined = {}, [], set()
    for ft in feats:
        if not getattr(ft, "Threaded", False):
            continue
        t, why = feature_tap(lib, ft)
        if t is not None and getattr(ft, "ModelThread", False):
            notes.append("%s has Model thread ticked: Jig Maker reads the thread from the feature, so it's tapped "
                         "anyway - but untick Model thread if the hole isn't found (a helix isn't a drilled hole)."
                         % ft.Label)
        shapes = _tool_shapes(getattr(ft, "AddSubShape", None), body, ft) + _pattern_cuts(body, ft)
        npt = t is not None and "NPT" in t["thread"]
        sizes = (t["tap_drill"], TL.minor_diameter(t), t["diameter"]) if t is not None else ()
        hits = []
        for h in holes:
            if t is not None and not npt and not any(abs(h.diameter - s) <= 0.16 for s in sizes):
                continue                       # (NPT holes are tapered: their measured size isn't the drill's)
            if shapes:
                p = h.point(0.5 * (h.t0 + h.t1))
                if not any(_inside(sh, p) for sh in shapes):
                    continue
            elif t is None:
                continue
            hits.append(h)
        if t is None:
            notes.append("%s is threaded (%s), but %s - add the Tap operation by hand."
                         % (ft.Label, getattr(ft, "ThreadSize", "?"), why))
            declined.update(h.key for h in hits)
            continue
        for h in hits:
            out.setdefault(h.key, (t, ft.Label))
    try:
        got, n2 = measured_threads([h for h in holes if h.key not in declined], lib,
                                   getattr(job, "SheetUnits", "mm"))
    except Exception:
        got, n2 = {}, []
    for k, v in got.items():
        out.setdefault(k, v)
    return out, notes + n2, declined


def threaded_in(model, holes):
    """Keys of the holes a Threaded PartDesign Hole of this model's body makes (its pattern copies too), by place -
    any size: for telling which of a part's holes its before already had threaded."""
    feats, body = hole_features(model)
    out = set()
    for ft in feats:
        if not getattr(ft, "Threaded", False):
            continue
        shapes = _tool_shapes(getattr(ft, "AddSubShape", None), body, ft) + _pattern_cuts(body, ft)
        for h in holes:
            if any(_inside(sh, h.point(0.5 * (h.t0 + h.t1))) for sh in shapes):
                out.add(h.key)
    return out


def rework_threads(job, holes, lib=None):
    """A part you're modifying (Existing solid): (keys of holes the finished part's Hole features thread that the
    before's don't - to tap now; keys threaded in the finished part where the before is a plain shape, so whether
    they're tapped already can't be told)."""
    st = getattr(job, "Stock", None)
    src = getattr(st, "Source", None) if st is not None else None
    if src is None:
        return set(), set()
    try:
        now = set(thread_features(job, holes, lib)[0])
    except Exception:
        return set(), set()
    if not now:
        return set(), set()
    feats, _body = hole_features(src)
    if not _body_of(src):
        return set(), now                 # a simple copy: no features to tell by
    return now - threaded_in(src, holes), set()


def modelled_threads(job, holes, lib=None):
    """{hole key: (tap, feature label)} for holes a Threaded Hole feature made (and its pattern copies) or a
    measured helix; plus [notes] for features that couldn't be used."""
    out, notes, _declined = thread_features(job, holes, lib)
    return out, notes


def declined_threads(job, holes, lib=None):
    """Hole keys a Threaded Hole feature made that the library can't tap (left-hand, British, unknown)."""
    return thread_features(job, holes, lib)[2]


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
