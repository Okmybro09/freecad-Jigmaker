"""Standard stock as sold (inch sizes like McMaster-Carr / Online Metals, common metric sizes) and how a part
fits in it. Pure Python: building the stock shape is in geom.stock."""
import math

from .units import IN

PROFILES = ["Flat bar", "Square bar", "Round bar", "Plate / sheet", "Square tube", "Rectangular tube",
            "Round tube", "Angle"]
CATALOGS = ["Inch", "Metric"]
AXES = "XYZ"
TURNS = ["Auto", "Normal", "Turned 90"]
CORNERS = ["Low / low", "High / low", "High / high", "Low / high"]           # angle / channel legs
# the corner of the bar the part sits in (Flush): left/right = X, front/back = Y, bottom/top = Z
FLUSH_CORNERS = ["Left, front, bottom", "Right, front, bottom", "Left, back, bottom", "Right, back, bottom",
                 "Left, front, top", "Right, front, top", "Left, back, top", "Right, back, top"]
# custom stock typed in by its dimensions -> (profile, dimension names)
CUSTOM = {
    "Block": ("Flat bar", ("Width", "Height")),
    "Round bar": ("Round bar", ("Diameter",)),
    "Round tube": ("Round tube", ("Diameter", "Thickness")),
    "Rectangular tube": ("Rectangular tube", ("Width", "Height", "Thickness")),
    "Angle (L)": ("Angle", ("Width", "Height", "Thickness")),
    "Channel (U)": ("Channel", ("Width", "Height", "Thickness")),
}


def corner_signs(name):
    """'Right, back, bottom' -> (1, 1, -1): -1 = the low side of that axis, +1 = the high side."""
    w = str(name or "").lower()
    return (1 if "right" in w else -1, 1 if "back" in w else -1, 1 if "top" in w else -1)


def _in(s):
    """'1-1/4' -> 1.25"""
    whole = 0.0
    if "-" in s:
        w, s = s.split("-")
        whole = float(w)
    if "/" in s:
        a, b = s.split("/")
        return whole + float(a) / float(b)
    return whole + float(s)


def _inch():
    q = '%s"'.__mod__
    c = {}
    thk = ["1/8", "3/16", "1/4", "3/8", "1/2", "3/4", "1", "1-1/4", "1-1/2", "2"]
    wid = ["1/2", "3/4", "1", "1-1/4", "1-1/2", "2", "2-1/2", "3", "4", "5", "6"]
    c["Flat bar"] = [("%s x %s" % (q(t), q(w)), (_in(t) * IN, _in(w) * IN)) for t in thk for w in wid
                     if _in(w) > _in(t)]
    c["Square bar"] = [(q(s), (_in(s) * IN,)) for s in
                       ["1/4", "3/8", "1/2", "5/8", "3/4", "1", "1-1/4", "1-1/2", "2", "2-1/2", "3"]]
    c["Round bar"] = [(q(s), (_in(s) * IN,)) for s in
                      ["1/8", "5/32", "3/16", "7/32", "1/4", "9/32", "5/16", "11/32", "3/8", "7/16", "1/2", "9/16",
                       "5/8", "3/4", "7/8", "1", "1-1/4", "1-1/2", "1-3/4", "2", "2-1/2", "3", "4"]]
    gauges = [("24 ga", .0239), ("22 ga", .0299), ("20 ga", .0359), ("18 ga", .0478), ("16 ga", .0598),
              ("14 ga", .0747), ("12 ga", .1046), ("11 ga", .1196), ("10 ga", .1345), ("7 ga", .1793)]
    sheet = [('%s steel sheet (%.4f")' % (g, t), (t * IN,)) for g, t in gauges] + \
        [('%.3f"' % t, (t * IN,)) for t in (0.040, 0.063, 0.090, 0.125, 0.190, 0.250, 0.375, 0.500, 0.750, 1.000)]
    c["Plate / sheet"] = sorted(sheet, key=lambda nd: nd[1][0])
    c["Square tube"] = [('%s x %.3f" wall' % (q(s), w), (_in(s) * IN, w * IN)) for s, w in
                        (("1/2", .065), ("3/4", .065), ("1", .065), ("1", .125), ("1-1/2", .125), ("2", .125),
                         ("2", .25), ("3", .25))]
    c["Rectangular tube"] = [('%s x %s x %.3f" wall' % (q(a), q(b), w), (_in(a) * IN, _in(b) * IN, w * IN))
                             for a, b, w in (("1", "2", .125), ("1", "3", .125), ("2", "3", .125), ("2", "4", .25))]
    c["Round tube"] = [('%s OD x %.3f" wall' % (q(s), w), (_in(s) * IN, w * IN)) for s, w in
                       (("1/2", .035), ("5/8", .049), ("3/4", .065), ("1", .065), ("1-1/4", .083), ("1-1/2", .120),
                        ("2", .120))]
    c["Angle"] = [('%s x %s x %s' % (q(a), q(a), q(t)), (_in(a) * IN, _in(a) * IN, _in(t) * IN)) for a, t in
                  (("1", "1/8"), ("1-1/2", "1/8"), ("2", "1/4"), ("3", "1/4"))]
    return c


def _metric():
    c = {}
    thk = [2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50]
    wid = [10, 12, 15, 20, 25, 30, 40, 50, 60, 80, 100, 120, 150]
    c["Flat bar"] = [("%g x %g mm" % (t, w), (float(t), float(w))) for t in thk for w in wid if w > t]
    c["Square bar"] = [("%g mm" % s, (float(s),)) for s in (6, 8, 10, 12, 15, 16, 20, 25, 30, 35, 40, 50, 60, 80)]
    c["Round bar"] = [("%g mm" % s, (float(s),)) for s in
                      (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 25, 30, 32, 35, 40, 45, 50, 60,
                       70, 80, 100)]
    c["Plate / sheet"] = [("%g mm" % t, (float(t),)) for t in (1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25)]
    c["Square tube"] = [("%g x %g mm wall" % (s, w), (float(s), float(w))) for s, w in
                        ((20, 2), (25, 2), (30, 2), (40, 2), (40, 3), (50, 3), (60, 3))]
    c["Rectangular tube"] = [("%g x %g x %g mm wall" % (a, b, w), (float(a), float(b), float(w))) for a, b, w in
                             ((40, 20, 2), (50, 25, 2), (60, 30, 3), (80, 40, 3))]
    c["Round tube"] = [("%g OD x %g mm wall" % (s, w), (float(s), float(w))) for s, w in
                       ((12, 1), (16, 1.5), (20, 2), (25, 2), (30, 2), (40, 3), (50, 3))]
    c["Angle"] = [("%g x %g x %g mm" % (a, a, t), (float(a), float(a), float(t))) for a, t in
                  ((20, 3), (25, 3), (30, 3), (40, 4), (50, 5))]
    return c


CATALOG = {"Inch": _inch(), "Metric": _metric()}


def sizes(catalog, profile):
    return CATALOG.get(catalog, {}).get(profile, [])


def size_names(catalog, profile):
    return [n for n, _ in sizes(catalog, profile)] or ["-"]


def lookup(catalog, profile, name):
    return next((d for n, d in sizes(catalog, profile) if n == name), None)


def cross_section(profile, dims):
    """(W, H) outer size of a bar's cross-section."""
    if profile in ("Square bar", "Square tube", "Round bar", "Round tube"):
        return dims[0], dims[0]
    return dims[0], dims[1]


def area(profile, dims):
    if profile == "Plate / sheet":
        return dims[0]
    w, h = cross_section(profile, dims)
    return w * h


def choose_axes(profile, ext, bar_axis="Auto"):
    """(axis, u, v) indices: the bar's length axis (plate: its thickness axis) and the other two."""
    if bar_axis in AXES:
        a = AXES.index(bar_axis)
    elif profile == "Plate / sheet":
        a = min(range(3), key=lambda i: ext[i])
    else:
        a = max(range(3), key=lambda i: ext[i])
    u, v = [i for i in range(3) if i != a]
    return a, u, v


def fits(profile, dims, ext, radius=None, bar_axis="Auto", turn="Auto", tol=0.01, bore=None, hollow=None):
    """(fits?, swapped?) - swapped: the bar's first side runs along v instead of u. bore (round tube): how far the
    part keeps from the axis - the tube's hollow must be no bigger."""
    a, u, v = choose_axes(profile, ext, bar_axis)
    if profile == "Plate / sheet":
        return dims[0] >= ext[a] - tol, False
    W, H = cross_section(profile, dims)
    pu, pv = ext[u], ext[v]
    if profile in ("Round bar", "Round tube"):
        r = radius if radius is not None else 0.5 * math.hypot(pu, pv)
        hollow_ok = profile != "Round tube" or bore is None or 0.5 * W - dims[1] <= bore + tol
        return W >= 2 * r - tol and hollow_ok, False
    ok1 = W >= pu - tol and H >= pv - tol
    ok2 = H >= pu - tol and W >= pv - tol
    if profile in ("Square tube", "Rectangular tube") and hollow is not None:
        # the tube's hollow must be clear of the part too: hollow = the empty rectangle (along u, along v) the part
        # keeps round the bar's axis - (0, 0) for a solid part, so it never gets tube
        t = dims[-1]
        hu, hv = hollow
        ok1 = ok1 and W - 2 * t <= hu + tol and H - 2 * t <= hv + tol
        ok2 = ok2 and H - 2 * t <= hu + tol and W - 2 * t <= hv + tol
    if turn == "Normal":
        return ok1, False
    if turn == "Turned 90":
        return ok2, True
    if ok1 and ok2:                       # the bigger stock side along the bigger part side
        return True, abs(W - H) > tol and abs(pu - pv) > tol and (W > H) != (pu > pv)
    return ok1 or ok2, not ok1 and ok2


def smallest_fit(catalog, profile, ext, radius=None, bar_axis="Auto", turn="Auto", bore=None, hollow=None):
    for name, dims in sorted(sizes(catalog, profile), key=lambda nd: (area(profile, nd[1]), nd[1])):
        if fits(profile, dims, ext, radius, bar_axis, turn, bore=bore, hollow=hollow)[0]:
            return name, dims
    return None


def cut_list(profile, name, length_mm, catalog, plate_xy=None):
    if profile == "Plate / sheet":
        a, b = plate_xy
        if catalog == "Inch":
            return '%s plate, cut to %.2f" x %.2f"' % (name, a / IN, b / IN)
        return "%s plate, cut to %.1f x %.1f mm" % (name, a, b)
    L = ('%.2f" (%.1f mm)' % (length_mm / IN, length_mm)) if catalog == "Inch" else "%.1f mm" % length_mm
    return "%s %s, cut to %s" % (name, profile.lower(), L)


def custom_dims(kind, width, height, thickness, diameter):
    vals = {"Width": width, "Height": height, "Thickness": thickness, "Diameter": diameter}
    prof, need = CUSTOM[kind]
    return prof, tuple(float(vals[n]) for n in need)


def custom_label(kind, dims, catalog="Metric"):
    txt = (" x ".join('%.3f"' % (d / IN) for d in dims) if catalog == "Inch" else
           " x ".join("%g" % round(d, 2) for d in dims) + " mm")
    return "%s %s" % (txt, kind.lower())
