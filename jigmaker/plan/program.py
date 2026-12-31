"""The program: adding operations in shop order, moving them, the in-process stock chain, tools,
and Auto-program (one drill operation per side)."""
import json
import re

import FreeCAD as App

from ..doc import operations as OPS
from ..doc import props as P
from ..doc import tree
from ..geom import base as G
from ..geom import holes as H
from ..shop import drills as DR, settings, tools as TL
from . import threads as THR
from ..doc.props import part_shape


def operations(job):
    return tree.operations(job)


def add(job, kind, direction="+Z (Top)", custom=None, tool=None, holes=None, faces=None, label=None, auto=False):
    """A new operation of this kind (an operations class or its KIND name) at the end of the program
    (a Blank template goes first: you cut the blank before anything else)."""
    cls = OPS.BY_KIND[kind] if isinstance(kind, str) else kind
    doc = job.Document
    o = doc.addObject("Part::FeaturePython", "Op")
    cls(o)
    o.Model, o.Stock = job.Model, job.Stock
    if custom is not None:
        o.Direction, o.CustomDirection = "Custom", custom
    else:
        o.Direction = direction
    if tool is None and "Tap" in cls.TOOL_KINDS:
        tool = thread_tap(job, o.Direction, custom)     # a modelled thread on this side picks its own tap
    if tool is None and "Countersink" in cls.TOOL_KINDS:
        tool = countersink_for(job, o.Direction, custom)  # wide enough for the countersinks on this side
    guessed = False
    if tool is None and holes and cls.HOLES:
        tool = tool_for_holes(job, cls, holes)            # a tap / reamer / end mill that fits the picked holes
        guessed = tool is not None
    if tool is None and (cls.TOOL_REQUIRED or cls.TOOL_KINDS[0] != "Drill"):
        tool = last_tool(cls)
        guessed = tool is not None
    if tool:
        set_tool(o, tool, remember=not guessed)
        if guessed:
            AUTO_TOOL.add(o.Name)
    if holes and cls.HOLES:
        o.HoleSelection, o.Holes = "Manual", list(holes)
    if faces and cls.FACES_HELP:
        o.Faces = list(faces)
    o.AutoCreated = auto
    o.Label = label or "%02d %s" % (len(operations(job)) + 1, getattr(cls, "LABEL", cls.KIND))
    P.view_provider(o, "VPOperation")
    grp = list(job.Group)
    first_jig = next((i for i, x in enumerate(grp) if tree.role(x) in ("jig", "simulation")), len(grp))
    if cls is OPS.BlankTemplate:
        first_op = next((i for i, x in enumerate(grp) if tree.role(x) == "operation"
                         and not isinstance(x.Proxy, OPS.BlankTemplate)), first_jig)
        grp.insert(first_op, o)
    else:
        grp.insert(first_jig, o)
    job.Group = grp
    if cls is OPS.Cutoff and custom is None:
        o.Proxy.fix_direction(o)
    if cls is OPS.BlankTemplate and label is None:
        renumber(job)
    refresh_chain(job)
    OPS.touch_siblings(o)
    return o


def remove(job, op):
    OPS.touch_siblings(op)
    job.Group = [x for x in job.Group if x is not op]
    job.Document.removeObject(op.Name)


def renumber(job):
    """Keep the '01 Drill' numbering in program order (labels you typed yourself are left alone)."""
    for n, o in enumerate(operations(job)):
        m = re.match(r"^\d\d (.*)$", o.Label)
        if m:
            o.Label = "%02d %s" % (n + 1, m.group(1))


def reorder(job, ops_in_order):
    """Put the operations in this order (other objects keep their places)."""
    it = iter(ops_in_order)
    job.Group = [next(it) if tree.role(o) == "operation" else o for o in job.Group]
    renumber(job)
    refresh_chain(job)


def move(op, delta):
    """Move an operation up (-1) or down (+1). Returns True if it moved."""
    job = tree.find_job(op)
    ops = operations(job)
    if op not in ops:
        return False
    i, k = ops.index(op), ops.index(op) + delta
    if not 0 <= k < len(ops):
        return False
    ops[i], ops[k] = ops[k], ops[i]
    reorder(job, ops)
    for o in operations(job):
        o.touch()
    return True


def refresh_chain(job):
    """Point every operation at the material-removing operations before it (its in-process stock)."""
    prior = []
    for o in operations(job):
        if list(o.PriorOps or []) != prior:
            try:
                o.PriorOps = list(prior)
            except Exception:
                pass
        if OPS.removes_material(o):
            prior.append(o)


AUTO_TOOL = set()    # ops whose tool Jig Maker picked (a guess, or the last one used): it follows the holes you pick


def set_tool(op, tool, remember=True):
    op.ToolData = json.dumps(tool) if tool else ""
    op.ToolName = tool["name"] if tool else ""
    op.touch()
    if tool and remember:    # the next operation of this kind starts with the same tool (one YOU chose)
        try:
            settings.save({"LastTool_" + type(op.Proxy).__name__: tool["name"]})
        except Exception:
            pass


def thread_tap(job, direction, custom=None):
    """The tap for the modelled threads (an imported STEP's helical faces, measured from a 2D section) tapped
    from this side - the one most of them match; None if there's none or no tap fits."""
    try:
        d = G.direction_vector(direction, custom)
        holes = [h for h in H.find_holes(part_shape(job.Model)) if h.thread]
    except Exception:
        return None
    lib = job_tools(job)
    votes = {}
    for h in holes:
        ent = h.best_entry(d)
        if not ent or ent[1].dot(d) < 0.99:
            continue
        best = THR.match_measured(lib, h.thread, 1)
        if best and best[0][3]:
            t = best[0][0]
            votes.setdefault(t["name"], [t, 0])[1] += 1
    if not votes:
        return None
    return max(votes.values(), key=lambda v: v[1])[0]


def countersink_for(job, direction, custom=None):
    """The countersink for this side's countersinks: their angle, the smallest body at least as wide as the widest
    one (the guide hole is the body's size). None if there are none."""
    try:
        d = G.direction_vector(direction, custom)
        want = []
        for h in H.find_holes(part_shape(job.Model)):
            for dmax, ang, t0, t1 in h.csinks:
                top = 0.5 * (t0 + t1) >= 0.5 * (h.t0 + h.t1)     # as advisor.csink_sides
                if (h.axis if top else h.axis * -1).dot(d) > 0.99:
                    want.append((dmax, ang))
    except Exception:
        return None
    if not want:
        return None
    dmax, ang = max(w[0] for w in want), want[0][1]
    c = [t for t in job_tools(job) if t["kind"] == "Countersink" and t["diameter"] >= dmax - 0.01]
    return min(c, key=lambda t: (abs((t["angle"] or 90.0) - ang), t["diameter"])) if c else None


def tool_for_holes(job, cls, keys):
    """The tool that fits these holes for this kind of operation: the tap whose tap drill they are, the reamer or
    end mill of their size (the first hole decides). None when no holes are given or nothing fits."""
    keys = list(keys or [])
    if not keys or job is None or job.Model is None:
        return None
    try:
        hs = [h for h in H.find_holes(part_shape(job.Model)) if h.key in keys]
    except Exception:
        return None
    if not hs:
        return None
    lib, d = job_tools(job), hs[0].diameter
    if "Tap" in cls.TOOL_KINDS:
        u = getattr(job, "SheetUnits", None)
        hit = TL.likely_thread(lib, d, u if u in ("mm", "inch") else ("inch" if settings.get("Units") == "inch"
                                                                       else "mm"))
        return hit[0] if hit else None
    for kind in ("Reamer", "End mill"):
        if kind in cls.TOOL_KINDS:
            return TL.match_diameter(lib, kind, d, tol=0.05)
    return None


def last_tool(cls):
    """The tool last used for this kind of operation (if it's still in the library)."""
    name = settings.raw("LastTool_" + cls.__name__)
    if name:
        t = TL.find(TL.load(), name)
        if t and t["kind"] in cls.TOOL_KINDS:
            return t
    return None


def job_tools(job):
    return TL.everything(getattr(job, "DrillSet", settings.get("DrillSet")), settings.get("MyDrills"))


MAKES_THE_HOLE = ("Drill", "Tap", "Ream", "MillBushing", "Punch")   # each drills its holes itself


def made_by_you(job):
    """Keys of the holes your own operations already make (drill, tap, ream, mill or punch them)."""
    keys = set()
    for o in operations(job):
        if o.AutoCreated or not getattr(o, "Active", True) or type(o.Proxy).__name__ not in MAKES_THE_HOLE:
            continue
        try:
            keys.update(sel[0].key for sel in o.Proxy.selected(o))
        except Exception:
            pass
    return keys


def auto_program(job, skip=()):
    """Drill operations for every hole, one per side (replaces earlier auto-made operations). A through hole too
    long for one jobber drill gets a drill operation from the other end too (the two meet in the middle).
    skip: hole keys left out (your own operations make them)."""
    for o in operations(job):
        if o.AutoCreated:
            remove(job, o)
    holes = [h for h in H.find_holes(part_shape(job.Model)) if h.key not in set(skip)]
    try:
        job.Stock.touch()
        job.Stock.recompute()
        holes = [h for h in holes if H.still_to_drill(h, job.Stock.Shape)]
    except Exception:
        pass
    made = []
    sides = H.plan_setups(holes)
    for d, name, keys in sides:
        made.append(add(job, OPS.Drill, name or "+Z (Top)", None if name else d,
                        holes=None if len(sides) == 1 and not skip else keys, auto=True))
    by_key = {h.key: h for h in holes}
    extra = {}
    for d, name, keys in sides:
        for k in keys:
            h = by_key.get(k)
            if h is None or not h.through or h.length + 12.0 <= DR.reach(h.diameter):
                continue
            opp = G.unit(d) * -1
            extra.setdefault((G.direction_name(opp), (round(opp.x, 6), round(opp.y, 6), round(opp.z, 6))),
                             []).append(k)
    for (nm, v), keys in extra.items():
        if nm and any(name == nm for _, name, _ in sides):
            continue          # that side already has a drill operation: it takes these holes too
        made.append(add(job, OPS.Drill, nm or "+Z (Top)", None if nm else App.Vector(*v), holes=keys, auto=True))
    return made
