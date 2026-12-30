"""Your shop, saved in FreeCAD's preferences: drill set, printer, fit, material, units."""
from . import drills

PATH = "User parameter:BaseApp/Preferences/Mod/JigMaker"
DEFAULTS = {
    "DrillSet": drills.EVERYTHING,
    "DrillMatch": "Nearest",
    "MyDrills": "3, 4.2, 5, 6, 6.8, 8, 8.5, 10",
    "Material": "Aluminum",
    "Units": "mm",
    "PressSpeeds": "",
    "PrintDensity": "1.24",
    "PrintInfill": "25",
    "PrintWalls": "1.6",
    "BedX": "220",
    "BedY": "220",
    "Clearance": "0.25",
    "HoleCompensation": "0.1",
    "Engrave": "1",
    "Bushings": "Printed guide holes",
}


SLICER = ("Slicer: 4 walls / perimeters (1.6 mm with a 0.4 nozzle), 5 top and 4 bottom layers, %s %% infill "
          "(gyroid or grid), 0.2 mm layers, PLA or PETG (PETG for jigs you'll use a lot). The guide holes and block "
          "faces are inside the walls, so they're solid; no supports.")


def print_grams(shape):
    """Filament for a printed piece as the slicer prints it: walls solid, the inside at the infill."""
    rho = number("PrintDensity", 1.24)
    infill = max(0.0, min(100.0, number("PrintInfill", 25.0))) / 100.0
    walls = max(0.4, number("PrintWalls", 1.6))
    try:
        vol, area = shape.Volume, shape.Area
    except Exception:
        return 0.0
    shell = min(vol, area * walls * 0.85)       # 0.85: corners and edges count twice in area x thickness
    return (shell + infill * (vol - shell)) / 1000.0 * rho


def slicer_note():
    return SLICER % ("%.0f" % number("PrintInfill", 25.0))


def _param():
    import FreeCAD
    return FreeCAD.ParamGet(PATH)


def freecad_units():
    """'inch' when FreeCAD itself shows lengths in inches or feet (Preferences > General > Units), else 'mm'."""
    try:
        import FreeCAD
        shown = FreeCAD.Units.Quantity("25.4 mm").UserString
        return "inch" if ('"' in shown or "in" in shown or "ft" in shown or "'" in shown) else "mm"
    except Exception:
        return "mm"


def get_all():
    """Every setting as a string (an empty field means the default). Units you haven't chosen follow FreeCAD's
    own unit setting."""
    try:
        par = _param()
        out = {k: (par.GetString(k, v) or v) for k, v in DEFAULTS.items()}
        if not par.GetString("Units", ""):
            out["Units"] = freecad_units()
        return out
    except Exception:
        return dict(DEFAULTS)


def get(key):
    return get_all().get(key, DEFAULTS.get(key, ""))


def raw(key, default=""):
    """A setting outside the defaults (e.g. the last tool used per operation kind)."""
    try:
        return _param().GetString(key, default)
    except Exception:
        return default


def number(key, fallback=0.0):
    try:
        return float(get(key))
    except ValueError:
        return float(DEFAULTS.get(key, fallback) or fallback)


def bed():
    """(X, Y) of the printer bed in mm."""
    return number("BedX", 220.0), number("BedY", 220.0)


def save(values):
    par = _param()
    for k, v in values.items():
        par.SetString(k, str(v))
