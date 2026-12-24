"""Twist drills: the sets people actually own, picking a drill for a hole, and how far a drill reaches."""
from .units import IN

NUMBER = {  # wire-gauge drills, inches
    1: .2280, 2: .2210, 3: .2130, 4: .2090, 5: .2055, 6: .2040, 7: .2010, 8: .1990, 9: .1960, 10: .1935,
    11: .1910, 12: .1890, 13: .1850, 14: .1820, 15: .1800, 16: .1770, 17: .1730, 18: .1695, 19: .1660,
    20: .1610, 21: .1590, 22: .1570, 23: .1540, 24: .1520, 25: .1495, 26: .1470, 27: .1440, 28: .1405,
    29: .1360, 30: .1285, 31: .1200, 32: .1160, 33: .1130, 34: .1110, 35: .1100, 36: .1065, 37: .1040,
    38: .1015, 39: .0995, 40: .0980, 41: .0960, 42: .0935, 43: .0890, 44: .0860, 45: .0820, 46: .0810,
    47: .0785, 48: .0760, 49: .0730, 50: .0700, 51: .0670, 52: .0635, 53: .0595, 54: .0550, 55: .0520,
    56: .0465, 57: .0430, 58: .0420, 59: .0410, 60: .0400,
}
NUMBER_SMALL = {  # #61-#80, the small wire-gauge drills (sold singly, e.g. by McMaster-Carr)
    61: .0390, 62: .0380, 63: .0370, 64: .0360, 65: .0350, 66: .0330, 67: .0320, 68: .0310, 69: .0292, 70: .0280,
    71: .0260, 72: .0250, 73: .0240, 74: .0225, 75: .0210, 76: .0200, 77: .0180, 78: .0160, 79: .0145, 80: .0135,
}
LETTER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                  (.234, .238, .242, .246, .250, .257, .261, .266, .272, .277, .281, .290, .295,
                   .302, .316, .323, .332, .339, .348, .358, .368, .377, .386, .397, .404, .413)))


def _frac_name(n64):
    num, den = n64, 64
    while num % 2 == 0 and den > 1:
        num //= 2
        den //= 2
    return '%d/%d"' % (num, den) if den > 1 else '%d"' % num


def _metric(lo, hi, step):
    out, v = [], lo
    while v <= hi + 1e-9:
        out.append(("%.1f mm" % v, round(v, 3)))
        v += step
    return out


def _fractional():
    return [(_frac_name(n), round(n / 64.0 * IN, 3)) for n in range(4, 33)]     # 1/16" .. 1/2"


def _wire_letter():
    return [("#%d" % k, round(v * IN, 3)) for k, v in NUMBER.items()] + \
        [(k, round(v * IN, 3)) for k, v in LETTER.items()]


def _everything():
    """Every standard jobber drill you can buy (what McMaster-Carr lists): wire gauge #1-#80, letters A-Z,
    fractional 1/64"-1" by 64ths, metric 0.5-13 mm by 0.1 and 13-25 mm by 0.5."""
    out = [("#%d" % k, round(v * IN, 3)) for k, v in list(NUMBER.items()) + list(NUMBER_SMALL.items())]
    out += [(k, round(v * IN, 3)) for k, v in LETTER.items()]
    out += [(_frac_name(n), round(n / 64.0 * IN, 3)) for n in range(1, 65)]
    out += _metric(0.5, 13.0, 0.1) + _metric(13.5, 25.0, 0.5)
    return out


EVERYTHING = "All standard sizes (McMaster-Carr: #1-#80, A-Z, 1/64-1\", 0.5-25 mm)"


class DrillSet(object):
    def __init__(self, name, sizes, note="", cobalt=False):
        self.name, self._sizes, self.note, self.cobalt = name, sizes, note, cobalt

    def sizes(self, custom=""):
        """Sorted [(name, mm)]."""
        out = self._sizes(custom) if callable(self._sizes) else list(self._sizes)
        return sorted(out, key=lambda d: d[1])


HF29 = ("Drills from a Harbor Freight WARRIOR 29 pc set: 1/16\" to 1/2\" by 64ths, jobber length "
        "(118 deg point up to 7/64\", 135 deg split point from 1/8\").")
SETS = [
    DrillSet("Metric 0.5 mm steps (1-13)", _metric(1.0, 13.0, 0.5)),
    DrillSet("Metric 0.1 mm steps (1-10) + 0.5 to 13", _metric(1.0, 10.0, 0.1) + _metric(10.5, 13.0, 0.5)),
    DrillSet("Fractional 1/64 (1/16-1/2)", _fractional()),
    DrillSet("Fractional + number + letter (US full set)", _fractional() + _wire_letter()),
    DrillSet("My drills (Settings)", lambda custom: [d for d in (parse(t) for t in
                                                              (custom or "").replace(";", ",").split(",")) if d]),
    DrillSet("Harbor Freight Warrior 29 pc titanium / black oxide (1/16-1/2 by 64ths) - items 62281, 61803",
             _fractional(), HF29),
    DrillSet("Harbor Freight Warrior 29 pc cobalt (1/16-1/2 by 64ths) - item 61885", _fractional(),
             HF29.replace("29 pc set", "29 pc cobalt set"), cobalt=True),
    DrillSet("Harbor Freight Warrior 115 pc (29 fractional + A-Z + #1-#60) - item 61543",
             _fractional() + _wire_letter(),
             "Drills from a Harbor Freight WARRIOR 115 pc set: 1/16\" to 1/2\" by 64ths, letters A-Z and "
             "numbers #1-#60, jobber length, 118 deg points."),
    DrillSet("Any size (no snapping)", []),
    DrillSet(EVERYTHING, _everything(),
             "Every standard drill size, as sold singly by McMaster-Carr and other industrial suppliers: the sheet "
             "names the exact drill for each hole and tap. Drills over 1/2\" (13 mm) need a 1/2\" reduced-shank "
             "(Silver & Deming) drill for a 1/2\" chuck."),
]
SET_NAMES = [s.name for s in SETS]
MATCH_MODES = ["Nearest", "Next larger", "Next smaller"]


def get_set(name):
    for s in SETS:
        if s.name == name:
            return s
    return SETS[0]


def parse(token):
    """'4.2', '4.2mm', '1/4', '1/4"', '#29', 'F', '0.25in' -> (name, mm) or None."""
    t = (token or "").strip().replace("”", '"')
    if not t:
        return None
    try:
        if t.startswith("#"):
            n = int(t[1:])
            return "#%d" % n, round((NUMBER.get(n) or NUMBER_SMALL[n]) * IN, 3)
        if len(t) == 1 and t.upper() in LETTER:
            return t.upper(), round(LETTER[t.upper()] * IN, 3)
        low = t.lower().rstrip('"').strip()
        if "/" in low:
            a, b = low.replace("in", "").split("/")
            return '%s"' % low.replace("in", "").strip(), round(float(a) / float(b) * IN, 3)
        if low.endswith("in"):
            return '%.4f"' % float(low[:-2]), round(float(low[:-2]) * IN, 3)
        if t.endswith('"'):
            return '%.4f"' % float(low), round(float(low) * IN, 3)
        v = float(low.replace("mm", ""))
        return "%.2f mm" % v, round(v, 3)
    except (ValueError, KeyError, ZeroDivisionError):
        return None


def sizes(set_name, custom=""):
    return get_set(set_name).sizes(custom)


def snap(diameter, set_name, mode="Nearest", custom=""):
    """The drill for a hole: (name, drill mm, note). With no set (Any size) the hole's own size."""
    drills = sizes(set_name, custom)
    if not drills:
        return "%.2f mm" % diameter, diameter, ""
    if mode == "Next larger":
        c = [d for d in drills if d[1] >= diameter - 1e-3]
        pick = c[0] if c else drills[-1]
    elif mode == "Next smaller":
        c = [d for d in drills if d[1] <= diameter + 1e-3]
        pick = c[-1] if c else drills[0]
    else:
        pick = min(drills, key=lambda d: abs(d[1] - diameter))
    diff = pick[1] - diameter
    return pick[0], pick[1], ("drill is %+.2f mm vs model" % diff) if abs(diff) > 0.1 else ""


def thread_percent(major, drill, pitch):
    """How much thread a tap drill leaves (the shop rule: 76.98 x (major - drill) / pitch, in one unit)."""
    return 76.98 * (major - drill) / pitch if pitch else 0.0


def tap_drill(t, set_name, custom=""):
    """The drill for a tap from your set: the one nearest the chart's tap drill that still gives a 60-83 % thread
    (13/64" for 1/4-20 is as good as a #7). (name, drill mm, % thread, in your set). Taper pipe taps (NPT) take
    the chart size: the taper needs it."""
    want = t["tap_drill"]
    if not t.get("pitch") or "NPT" in str(t.get("thread", "")):
        name, dd, _ = snap(want, set_name, "Nearest", custom)
        ok = abs(dd - want) <= 0.05
        return (name, dd, thread_percent(t["diameter"], dd, t["pitch"]), True) if ok else \
            ("%.2f mm" % want, want, thread_percent(t["diameter"], want, t["pitch"]), False)
    drills = sizes(set_name, custom)
    if not drills:
        return "%.2f mm" % want, want, thread_percent(t["diameter"], want, t["pitch"]), True
    good = [(n, d) for n, d in drills if 60.0 <= thread_percent(t["diameter"], d, t["pitch"]) <= 83.0]
    if good:
        n, d = min(good, key=lambda x: abs(x[1] - want))
        return n, d, thread_percent(t["diameter"], d, t["pitch"]), True
    return "%.2f mm" % want, want, thread_percent(t["diameter"], want, t["pitch"]), False


def largest(set_name, custom=""):
    d = sizes(set_name, custom)
    return d[-1][1] if d else 1e9


# DIN 338 jobber drills: (diameter mm, flute length mm); overall length (ANSI / DIN, the shorter)
JOBBER_FLUTE = [(1.0, 12), (2.0, 24), (3.0, 33), (4.0, 43), (5.0, 52), (6.0, 57), (6.5, 63), (8.0, 75),
                (10.0, 87), (12.0, 101), (13.0, 101), (16.0, 120)]
JOBBER_OAL = [(1.0, 34), (2.0, 49), (3.0, 61), (4.0, 75), (5.0, 86), (6.0, 93), (8.0, 117), (10.0, 127),
              (12.7, 152), (16.0, 178)]
CHUCK_GRIP = 15.0


def _interp(table, d):
    if d <= table[0][0]:
        return table[0][1] * d / table[0][0]
    for (d0, v0), (d1, v1) in zip(table, table[1:]):
        if d <= d1:
            return v0 + (v1 - v0) * (d - d0) / (d1 - d0)
    return table[-1][1]


def reach(d):
    """How far an ordinary jobber drill reaches below the chuck."""
    return _interp(JOBBER_OAL, d) - CHUCK_GRIP


def flute(d):
    """Usable flute length of a jobber drill."""
    return _interp(JOBBER_FLUTE, d)


def suggest(diameter):
    """Drills to buy for a hole: the closest metric and inch sizes at or just over it,
    e.g. '3.5 mm or #28 (3.57 mm)'."""
    best = {}
    for ds in SETS:
        for name, d in ds.sizes():
            if d < diameter - 0.02:
                continue
            kind = "metric" if name.endswith("mm") else "inch"
            if kind not in best or d < best[kind][1]:
                best[kind] = (name, d)
    out = []
    if "metric" in best:
        out.append(best["metric"][0].replace(".0 mm", " mm"))
    if "inch" in best:
        out.append("%s (%.2f mm)" % best["inch"])
    return " or ".join(out)
