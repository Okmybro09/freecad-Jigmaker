"""Hardened steel drill bushings: the catalog, and picking one for a drill, a tap or an end mill.

A printed guide hole wears every time a drill goes through it and can be pushed off line by a drill that's
started off centre. A hardened steel bushing pressed into the jig doesn't wear and holds the tool square - the
jig itself only has to hold the bushing. They're cheap (a few dollars each from any industrial supplier) and you
can press them out and reuse them in the next jig.

Metric drills get DIN 179 headless bushings (type A); inch / number / letter drills get ANSI type P headless
press-fit bushings. Both are what McMaster-Carr, MSC, Misumi, Fibro, Ganter... sell as "press-fit drill bushings".
Outside diameters are the catalogue sizes; lengths are the stock lengths for that outside diameter. Always check
the bushing you got with calipers before printing - the fit coupon has a press-fit row for it.
"""
from .units import IN

# DIN 179 (ISO 4247) type A headless: (bore up to, outside diameter) and lengths (short, medium, long) by bore
DIN179 = [(1.0, 3.0), (1.8, 4.0), (2.6, 5.0), (3.3, 6.0), (4.0, 7.0), (5.0, 8.0), (6.0, 10.0), (8.0, 12.0),
          (10.0, 15.0), (12.0, 18.0), (15.0, 22.0), (18.0, 26.0), (22.0, 30.0), (26.0, 35.0)]
DIN179_LENGTHS = [(2.6, (6.0, 9.0, 12.0)), (5.0, (8.0, 12.0, 16.0)), (8.0, (10.0, 16.0, 20.0)),
                  (12.0, (12.0, 20.0, 25.0)), (18.0, (16.0, 28.0, 36.0)), (26.0, (20.0, 36.0, 45.0))]

# ANSI B94.33 type P headless press-fit, inches: (bore up to, outside diameter), stock lengths per outside diameter
ANSI_P = [(.0625, .156), (.0995, .203), (.1250, .250), (.1562, .312), (.2500, .406), (.3160, .500),
          (.4062, .625), (.5000, .750), (.7500, 1.000), (1.0000, 1.375), (1.3750, 1.750)]
ANSI_P_LENGTHS = {.156: (.250, .312, .375), .203: (.250, .312, .375, .500), .250: (.250, .312, .375, .500),
                  .312: (.312, .375, .500, .750), .406: (.312, .375, .500, .750, 1.000),
                  .500: (.375, .500, .750, 1.000), .625: (.500, .750, 1.000), .750: (.500, .750, 1.000, 1.375),
                  1.000: (.750, 1.000, 1.375), 1.375: (1.000, 1.375, 1.750), 1.750: (1.375, 1.750)}

STYLES = ["Printed guide holes", "Steel drill bushings"]
LENGTHS = ["Medium", "Short", "Long"]


class Bushing(object):
    """One steel bushing: bore (what goes through it), outside diameter, length - all mm."""

    def __init__(self, standard, bore, od, length, bore_name, od_name, length_name, for_name=""):
        self.for_name = for_name
        self.standard = standard
        self.bore = bore
        self.od = od
        self.length = length
        self.bore_name = bore_name
        self.od_name = od_name
        self.length_name = length_name

    @property
    def key(self):
        return (self.standard, round(self.bore, 3), round(self.od, 3), round(self.length, 2))

    def describe(self):
        """'DIN 179 A 6 x 10 x 12' / 'ANSI P drill bushing 1/4" (0.2500") ID x 0.406" OD x 0.500" long'"""
        if self.standard == "DIN 179":
            return "DIN 179 A %s x %s x %s mm (bore x OD x length)" % (self.bore_name, self.od_name, self.length_name)
        return "ANSI type P press-fit drill bushing, %s ID x %s OD x %s long%s" % (
            self.bore_name, self.od_name, self.length_name, (" (for %s)" % self.for_name) if self.for_name else "")

    def mcmaster_pick(self):
        """Which McMaster-Carr family to buy from and what to pick in it (headless press-fit, this bore, OD and
        length)."""
        if self.standard == "DIN 179":
            return ("McMaster-Carr Metric Press-Fit Drill Bushings (headless, DIN 179): %s mm ID, %s mm OD, "
                    "%s mm long" % (self.bore_name, self.od_name, self.length_name))
        return ('McMaster-Carr Press-Fit Drill Bushings (headless, type P): %s ID, %s OD, %s long'
                % (self.bore_name, self.od_name, self.length_name))

    def mcmaster_url(self):
        """McMaster-Carr's listing of the bushings with this bore: every OD and length, part numbers and prices.
        (Their own filter links; the part numbers aren't kept here - they change, the bore filter doesn't.)"""
        if self.standard == "DIN 179":
            mm = ("%.2f" % self.bore).rstrip("0").rstrip(".")
            return "https://www.mcmaster.com/products/bearings/id~%s-mm/" % mm.replace(".", "-")
        bi = self.bore / IN
        if bi >= 1.0:
            return MCMASTER_INCH
        return "https://www.mcmaster.com/products/drill-bushings/id~0-%s/" % ("%.4f" % bi)[2:].rstrip("0")

    def mcmaster_catalog(self):
        """The whole family, if the bore link shows nothing."""
        return MCMASTER_METRIC if self.standard == "DIN 179" else MCMASTER_INCH

    def search(self):
        """What to type into a supplier's search box."""
        if self.standard == "DIN 179":
            return "DIN 179 drill bushing %s x %s x %s" % (self.bore_name, self.od_name, self.length_name)
        return "press-fit drill bushing %s ID %s OD %s long" % (self.bore_name, self.od_name, self.length_name)


MCMASTER_INCH = "https://www.mcmaster.com/drill-bushings/"
MCMASTER_METRIC = "https://www.mcmaster.com/products/metric-drill-bushings/"


def is_inch(name):
    """Inch drills (fractional, number, letter) get inch bushings; metric get DIN."""
    n = (name or "").strip()
    if not n:
        return False
    return '"' in n or n.startswith("#") or (len(n) == 1 and n.isalpha()) or n.endswith(" in")


def _g(v):
    return ("%.2f" % v).rstrip("0").rstrip(".")


def _pick_length(lengths, want_mm, pref, to_mm=1.0):
    """The stock length nearest the one wanted (Short / Medium / Long picks among them)."""
    if pref in LENGTHS and len(lengths) >= 3:
        idx = {"Short": 0, "Medium": len(lengths) // 2, "Long": len(lengths) - 1}[pref]
        base = lengths[idx]
        if want_mm <= 0 or base * to_mm >= want_mm:
            return base
    for L in lengths:
        if L * to_mm >= want_mm:
            return L
    return lengths[-1]


def choose(bore_mm, tool_name="", length="Medium", min_length=0.0):
    """The steel bushing for a tool of this diameter. bore_mm = the tool's diameter (the bushing's bore is that
    size, ground to F7 so the tool slides in without play). None if it's bigger than the catalogue goes."""
    if bore_mm <= 0:
        return None
    if is_inch(tool_name):
        bi = bore_mm / IN
        for top, od in ANSI_P:
            if bi <= top + 1e-4:
                L = _pick_length(ANSI_P_LENGTHS[od], min_length, length, IN)
                fn = tool_name.strip()
                for pre in ("End mill ", "Tap ", "Drill ", "Reamer "):
                    if fn.startswith(pre):
                        fn = fn[len(pre):]
                bn = '%.4f"' % bi
                return Bushing("ANSI P", bore_mm, round(od * IN, 3), round(L * IN, 2), bn, '%.3f"' % od,
                               '%.3f"' % L, fn)
        return None
    for top, od in DIN179:
        if bore_mm <= top + 1e-6:
            lens = next(ls for t, ls in DIN179_LENGTHS if bore_mm <= t + 1e-6)
            L = _pick_length(lens, min_length, length)
            return Bushing("DIN 179", bore_mm, od, L, _g(bore_mm), _g(od), _g(L))
    return None


def buy_list(bushings):
    """[(Bushing, how many)] - one line per size, biggest last."""
    count = {}
    for b in bushings:
        if b is None:
            continue
        k = b.key
        if k in count:
            count[k][1] += 1
        else:
            count[k] = [b, 1]
    return sorted(count.values(), key=lambda x: (x[0].bore, x[0].length))
