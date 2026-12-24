"""Guide steps: one hole to drill / tap / ream / countersink... from one side, and the drill picked for it."""
import math

import Part

from ..geom.base import unit
from ..shop import drills as DR

SLEEVE_WALL = 1.6        # thinnest printed drop-in sleeve wall that prints solid (4 lines of a 0.4 mm nozzle)


def shared_guide(tool_d):
    """Guide hole for drill + tap in one setup: big enough that BOTH printed sleeves - one for the tap drill, one
    for the tap - have walls a printer can make."""
    return tool_d + 2 * SLEEVE_WALL


GUIDE_KINDS = ("DRILL", "TAP", "REAM", "CSINK", "CBORE", "PUNCH", "MILL")      # steps that make a model hole


class DrillOp(object):
    """One programmed drilling step (global coordinates)."""

    def __init__(self, hole, entry, direction, depth, through, drill_d):
        self.hole = hole
        self.entry = entry          # point on the STOCK surface where the drill enters
        self.direction = direction  # outward (drill moves along -direction)
        self.depth = depth          # drilling depth from stock surface
        self.through = through
        self.drill_d = drill_d
        self.number = 0
        self.local = None           # entry in setup frame, relative to stock corner
        self.kind = "DRILL"         # DRILL (model hole), CHAIN (profile), CLEAR (pocket)
        self.drill_name = "%.2f mm" % drill_d
        self.notes = []
        self.pass_ = "A"            # jig A / jig B (chain points alternate)
        self.bush_od = 0.0          # > 0: shared guide hole this big; smaller tools go through printed sleeves


class Feature(object):
    """Pseudo hole for chain-drill / pocket-clearing points."""

    def __init__(self, key, d):
        self.key = key
        self.faces = []
        self.radius = 0.5 * d
        self.counterbores = []

    @property
    def diameter(self):
        return 2.0 * self.radius


def pick_drill(op, diameter, p, kind="DRILL"):
    """Choose a real drill from the user's set; handle pilots and large holes."""
    dset, mode, mine = p.get("DrillSet", ""), p.get("DrillMatch", "Nearest"), p.get("MyDrills", "")
    biggest = DR.largest(dset, mine)
    if kind == "DRILL" and 0 < p.get("PilotDiameter", 0) < diameter:
        name, dd, _ = DR.snap(p["PilotDiameter"], dset, "Next smaller", mine)
        op.notes.append("pilot - open up to %.2f mm" % diameter)
    elif kind == "DRILL" and diameter > biggest + 0.05:
        name, dd, _ = DR.snap(p.get("LargeHolePilot", 6.0), dset, "Nearest", mine)
        op.notes.append("LARGE: guide pilot only, then hole saw / step drill / Forstner %.2f mm" % diameter)
    else:
        name, dd, note = DR.snap(diameter, dset, mode, mine)
        if mode == "Nearest" and dd < diameter - 0.1:
            # the nearest drill would leave the hole UNDERSIZE: a screw's clearance hole (3.2 for M3) drilled 3.0
            # won't take the screw - a drill a little over is the safe side
            up, ud, unote = DR.snap(diameter, dset, "Next larger", mine)
            if diameter - 1e-3 <= ud <= diameter + 0.4:
                name, dd, note = up, ud, unote + " (the nearer %s would leave it undersize)" % name
        if note:
            op.notes.append(note)
    op.drill_name, op.drill_d = name, dd


def drill_tool_body(op, tip=True):
    d = unit(op.direction)
    r = 0.5 * op.drill_d
    if op.through:
        return Part.makeCylinder(r, op.depth + 2.0, op.entry - d * (op.depth + 1.0), d)
    bottom = op.entry - d * op.depth
    body = Part.makeCylinder(r, op.depth + 1.0, bottom, d)
    if tip:
        h = r / math.tan(math.radians(59.0))
        body = body.fuse(Part.makeCone(r, 0.0, h, bottom, -d))
    return body


def simulate(stock_shape, all_ops):
    tools = [drill_tool_body(op) for op in all_ops]
    if not tools:
        return stock_shape.copy()
    return stock_shape.cut(tools)


def step_body(st):
    """The metal a step takes away (preview, simulation, leftover)."""
    if st.kind == "CSINK":
        d = unit(st.direction)
        h = st.depth
        r = h * math.tan(math.radians(getattr(st, "angle", 90.0) / 2))
        return Part.makeCone(0.0, r, h, st.entry - d * h, d)
    if st.kind in ("CBORE", "MILL"):
        d = unit(st.direction)
        return Part.makeCylinder(st.drill_d / 2, st.depth + 0.5, st.entry - d * st.depth, d)
    if st.kind == "REAM" and not st.through:
        # a reamer's end is a short 45 deg lead, not a drill point
        d = unit(st.direction)
        r = st.drill_d / 2
        lead = min(0.3, 0.9 * r)
        bottom = st.entry - d * st.depth
        return Part.makeCylinder(r, st.depth + 1.0, bottom, d).fuse(
            Part.makeCone(r, r - lead, lead, bottom, -d))
    return drill_tool_body(st)


def make(h, entry, d, depth, through, guide_d, name, kind, family, label, notes=None, tip=None):
    st = DrillOp(h, entry, d, depth, through, guide_d)
    st.drill_name, st.kind, st.family, st.op_label = name, kind, family, label
    st.notes = list(notes or [])
    st.tip_extra = 0.3 * guide_d if tip is None else tip
    return st


def notes_of(st):
    notes = list(st.notes)
    if getattr(st.hole, "counterbores", None):
        notes.append("then counterbore " + "/".join("%.2f" % c for c in st.hole.counterbores))
    return notes


def program_line(st):
    """'N01  DRILL 13/64"   X22.00 Y9.00  DEPTH THRU (12.00)  jig A  [Face9]' - the jig's program."""
    l = st.local
    depth = "THRU (%.2f)" % st.depth if st.through else "%.2f" % st.depth
    extra = "; ".join(notes_of(st))
    return "N%02d  %-5s %-9s X%.2f Y%.2f  DEPTH %s  jig %s  [%s]%s" % (
        st.number, st.kind, st.drill_name, l.x, l.y, depth, st.pass_, st.hole.key, ("  " + extra) if extra else "")
