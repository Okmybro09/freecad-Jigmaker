"""How a setting looks in a panel: a plain-English label, its unit, and 'Auto' / 'None' instead of a bare 0.

The property's own tooltip is used as the field's tooltip; a tooltip that says '(0 = auto ...)' or
'(0 = none)' makes the number box show that word at 0.
"""
import re

LABELS = {
    # operations
    "Direction": "Work from", "ChainDiameter": "Chain drill", "ChainWeb": "Web between holes",
    "FinishAllowance": "Leave outside the line", "Finish": "Finish each face", "ClearPockets": "Rough out blind pockets too",
    "RailDiameter": "Guide rail / pin", "DrillFirst": "Drill the holes first", "Counterbores": "Mill counterbores too",
    "CsinkDiameter": "Diameter at the surface", "CsinkAngle": "Countersink angle",
    "CboreDiameter": "Counterbore diameter", "CboreDepth": "Counterbore depth",
    "MaxAngle": "Steepest wall", "EndAllowance": "Leave at the ends",
    "SameSetup": "Drill and tap in one setup (bushing)",
    # jig: fit
    "JigStyle": "Jig style", "Clearance": "Clearance on the stock", "HoleCompensation": "Guide hole oversize",
    "LocateOn": "Locate on", "TrimToHoles": "Trim to the holes", "CoverDepth": "Lips come down",
    "WallThickness": "Wall thickness", "TopThickness": "Top thickness", "ClampTabs": "Clamp tabs",
    "DatumNotch": "Datum corner notch",
    # jig: guides
    "GuideStyle": "Guide style", "GuideLength": "Guide length", "BossWall": "Boss wall",
    "MinStickout": "Min. drill stick-out", "BushingOD": "One bushing OD for all",
    "Bushings": "Guide the drills with", "Hollow": "Hollow thick plates underneath", "BushingLength": "Steel bushing length", "ExitHoles": "Chip exit holes",
    "AutoSplit": "Split close holes over jigs A / B", "BushingPressFit": "Bushing press fit",
    "MinGuideWall": "Warn below this wall", "ClampSlot": "Clamp tab slot", "ExplodeDistance": "Show halves apart by",
    # jig: pegs
    "PegMode": "Pegs", "PegStyle": "Peg type", "PegCount": "How many", "PegLength": "Peg length",
    "PegClearance": "Peg clearance",
    # jig: sleeve / clamshell / template / labels
    "EndStop": "End stop", "SleeveMargin": "Sleeve past the holes", "HalfAlignment": "Line up halves with",
    "PinDiameter": "Pin diameter", "ClampBolts": "Clamp bolts", "BoltCount": "Bolts per side",
    "ClampGap": "Gap between halves", "KeyedHalves": "Keyed halves", "PrySlots": "Pry slots",
    "SplitOffset": "Split height offset", "AutoSplitHeight": "Choose split height",
    "TemplateThickness": "Template thickness", "Engrave": "Engrave labels", "LabelHeight": "Text height",
    "EngraveDepth": "Engrave depth",
    # stock
    "Catalog": "Catalog", "Profile": "Shape", "Size": "Size", "AutoSize": "Pick the smallest that fits",
    "AngleCorner": "Angle corner", "CustomProfile": "Shape", "CustomWidth": "Width", "CustomHeight": "Height",
    "CustomThickness": "Wall / leg thickness", "CustomDiameter": "Diameter", "CustomLength": "Length",
    "CustomCorner": "Corner", "BarAxis": "Bar runs along", "Alignment": "Part sits", "FlushCorner": "In the corner",
    "Turn": "Turn the bar", "LengthAllowance": "Extra length", "ExtXneg": "Extra at left (-X)",
    "ExtXpos": "Extra at right (+X)", "ExtYneg": "Extra at front (-Y)", "ExtYpos": "Extra at back (+Y)",
    "ExtZneg": "Extra below (-Z)", "ExtZpos": "Extra on top (+Z)", "CylinderAxis": "Axis",
    "ExtRadius": "Extra on the radius", "ExtLength": "Extra on the length",
}

UNITS = {"App::PropertyLength": " mm", "App::PropertyDistance": " mm", "App::PropertyAngle": "°"}
_ZERO = re.compile(r"\(0\s*=\s*([A-Za-z][^:,)]*)")
ZERO_TEXT = {"BushingOD": "Catalogue size per drill", "CsinkDiameter": "From the model", "PinDiameter": "None",
             "CoverDepth": "Auto (60%)", "CustomLength": "Part length", "Length": "Part length"}


def label(prop):
    """'HoleCompensation' -> 'Guide hole oversize' (or the words split out of an unknown name)."""
    if prop in LABELS:
        return LABELS[prop]
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", prop).split()
    return " ".join([words[0]] + [w.lower() if not w.isupper() else w for w in words[1:]]) if words else prop


def unit(typ):
    return UNITS.get(typ, "")


def zero_text(tip, prop=None):
    """What 0 means, shown in place of '0.00': 'Auto', 'None'... None when 0 is an ordinary value."""
    if prop in ZERO_TEXT:
        return ZERO_TEXT[prop]
    m = _ZERO.search(tip or "")
    if not m:
        return None
    text = m.group(1).strip()
    if len(text) > 18:
        text = text.split()[0]
    return text[:1].upper() + text[1:]
