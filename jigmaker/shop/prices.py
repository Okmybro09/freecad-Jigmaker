"""Rough US retail prices (2026, single items from an industrial supplier such as McMaster-Carr) - ONLY for the
export README's "what to buy" list, so a job's cost can be guessed before ordering. They are estimates: the
README says so, and to check the retailer. Nothing else in the workbench uses them."""
import math

FILAMENT_PER_KG = 22.0

# material name prefix -> (density g/cm3, $ per kg for a small cut piece, smallest order $)
METAL = [
    ("Aluminum", 2.70, 16.0, 9.0),
    ("Mild steel", 7.85, 9.0, 8.0),
    ("Alloy steel", 7.85, 14.0, 12.0),
    ("Tool steel", 7.85, 30.0, 18.0),
    ("Stainless", 8.00, 22.0, 12.0),
    ("Brass", 8.50, 35.0, 12.0),
    ("Cast iron", 7.20, 12.0, 15.0),
    ("Copper", 8.96, 40.0, 14.0),
    ("Plastic", 1.40, 25.0, 8.0),
    ("Wood", 0.70, 10.0, 5.0),
]

# lengths bars come in (mm): 6", 1 ft, 2 ft, 3 ft, 6 ft
BAR_LENGTHS = [152.4, 304.8, 609.6, 914.4, 1828.8]

HAND = {   # what -> (estimated $, what to search for)
    "hacksaw": (20.0, "hacksaw frame, 12\" blade"),
    "hacksaw blades": (9.0, "bi-metal hacksaw blades, 18 + 24 tpi"),
    "flat file": (16.0, "8\" flat file, bastard cut, one safe edge"),
    "second-cut file": (16.0, "8\" flat file, second cut"),
    "needle files": (14.0, "needle file set"),
    "scriber": (8.0, "carbide scriber"),
    "square": (12.0, "4\" engineer's square"),
    "calipers": (25.0, "6\" dial or digital calipers"),
    "tap wrench": (16.0, "T-handle tap wrench"),
    "cutting oil": (9.0, "cutting oil"),
    "centre punch": (9.0, "automatic centre punch"),
    "deburring tool": (10.0, "hand deburring tool"),
    "clamps": (15.0, "two small bar clamps / C-clamps"),
}


def metal(name):
    for pre, rho, per_kg, mn in METAL:
        if str(name).lower().startswith(pre.lower()):
            return rho, per_kg, mn
    return 7.85, 12.0, 10.0


def bar_length(need_mm):
    """The standard length to buy for a cut of need_mm."""
    for L in BAR_LENGTHS:
        if L >= need_mm + 5.0:
            return L
    return math.ceil((need_mm + 5.0) / 304.8) * 304.8


def bar_price(material, section_mm2, length_mm):
    rho, per_kg, mn = metal(material)
    kg = section_mm2 * length_mm * 1e-3 * rho / 1000.0
    return max(mn, kg * per_kg)


def drill(d_mm):
    """An HSS jobber drill, one."""
    if d_mm < 3.0:
        return 3.0
    if d_mm < 6.5:
        return 4.5
    if d_mm < 10.5:
        return 7.0
    if d_mm <= 13.0:
        return 11.0
    return 28.0         # reduced-shank (Silver & Deming)


def tap(name):
    import re
    m = re.search(r"M(\d+(?:\.\d+)?)", name)
    d = float(m.group(1)) if m else 6.0
    if not m:
        m2 = re.search(r"(\d+)/(\d+)", name)
        if m2:
            d = 25.4 * float(m2.group(1)) / float(m2.group(2))
    return 11.0 if d <= 6.5 else 16.0 if d <= 12.5 else 28.0


REAMER = 32.0
CUTTER = 22.0           # countersink / counterbore
END_MILL = 22.0
COLLAR = 5.0
BUSHING = 7.0


def money(x):
    return "$%.0f" % x if x >= 10 else "$%.2f" % x


def template_tool(name):
    """A small tool / bit a template names, or None (a power tool you're assumed to own)."""
    n = name.lower()
    for words, p in ((("centre punch", "center punch"), 9.0), (("straightedge", "steel rule"), 12.0),
                     (("router bit", "pattern bit", "dremel"), 15.0), (("cut-off", "cutoff wheel"), 6.0),
                     (("metal blade",), 8.0)):
        if any(w in n for w in words):
            return p
    return None
