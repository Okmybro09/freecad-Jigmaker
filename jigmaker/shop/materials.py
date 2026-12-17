"""Materials: drill speeds, shop advice and heat treatment."""
from .units import IN


class Material(object):
    def __init__(self, name, sfm, advice, steel=False, hardenable=False):
        self.name, self.sfm, self.advice, self.steel, self.hardenable = name, sfm, advice, steel, hardenable


MATERIALS = [
    Material("Aluminum", 250, "Light oil or WD-40. Clear chips often; aluminum loves to gum up the flutes."),
    Material("Mild steel", 80, "Cutting oil. Peck every 1x drill diameter. Slow down if the drill squeals.",
             steel=True),
    Material("Alloy steel (4140 / 4130)", 45,
             "Cobalt (M35) drills if you have them, cutting oil, slow speed and a firm steady feed - never let "
             "the drill rub, it dulls fast. Pre-hard 4140 (28-32 HRC) needs cobalt. Hacksaw: bi-metal blade, "
             "18 TPI for thick sections, 24 for thin; long slow strokes with oil. Files: new, sharp, and chalked.",
             steel=True),
    Material("Tool steel (annealed O1 / A2)", 40,
             "Cobalt drills, cutting oil, slow steady feed. Do all the machining before heat treating.",
             steel=True, hardenable=True),
    Material("Stainless steel", 40, "Cutting oil, steady firm feed - don't let the drill rub or it work-hardens.",
             steel=True),
    Material("Brass / bronze", 150, "Dry. Dull the cutting lip slightly (or use a brass drill) so it doesn't grab."),
    Material("Cast iron", 60, "Dry. Vacuum the dust.", steel=True),
    Material("Copper", 100, "Light oil. Grabby like brass - clamp hard."),
    Material("Plastic (acrylic, delrin)", 120, "Dry or water. Back off before it melts."),
    Material("Wood", 300, "Dry. Brad-point drills give cleaner holes."),
]
NAMES = [m.name for m in MATERIALS]


def get(name):
    for m in MATERIALS:
        if m.name == name:
            return m
    return MATERIALS[1]


def rpm(material, drill_mm, press_speeds=None):
    """Spindle speed for an HSS drill; with the press's belt speeds, the fastest one not above it."""
    r = 3.82 * get(material).sfm / (max(drill_mm, 0.5) / IN)
    if press_speeds:
        ok = [s for s in sorted(press_speeds) if s <= r * 1.1]
        return ok[-1] if ok else min(press_speeds)
    return int(round(r, -1))


def parse_speeds(text):
    out = []
    for t in (text or "").replace(";", ",").split(","):
        try:
            v = int(float(t))
        except ValueError:
            continue
        if v > 0:
            out.append(v)
    return sorted(out)


def heat_treat_steps(material):
    """Hardening and tempering for tool steel (O1 drill rod), as shop steps."""
    if not get(material).hardenable:
        return []
    return ["Harden (O1): heat it evenly with a propane / MAPP torch (a firebrick 'oven' helps) until it's cherry "
            "red and a magnet no longer sticks, hold it there a moment, then quench straight down into warm "
            "canola oil and swirl. Small, thin parts heat fast - keep the flame moving off thin tips.",
            "Temper straight away, in the kitchen oven for an hour: 205 C (400 F) for cutting tools; 260-300 C "
            "(500-575 F) for parts that take knocks - pins, punches, springs. Clean it bright first: the colour "
            "(straw -> brown -> purple) tells you it got there.",
            "Clean off the scale (fine paper / a buff), check the sizes again - and the fit in its mating parts - "
            "before you use it."]
