"""Operations - the program. Each kind is one hand tool doing one job on some features from one side, like an
operation in the CAM workbench. Generate jigs groups them into printed jigs (one per family + side).

Every kind works on a View: a read-only snapshot of its operation (part, the stock as it is at this point of
the program, side, tool, settings), so the kinds below read like shop logic, not FreeCAD plumbing."""
import json
import math

import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from ..geom import faces as FACES
from ..geom import threadsec as TSEC
from ..geom.faces import describe_face, side_name
from ..jigs import JigResult
from ..jigs import blank as JB, chain as JC, cutoff as JCO, filing as JF, outline as JO, pocket as JP
from ..jigs import sander as JS, saw as JSAW
from ..jigs import steps as STEP
from ..shop import bushings as BU, drills as DR, materials, settings, tools as TL
from . import props as P
from . import tree
from . import stock as STK
from .props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402
from ..geom.base import tidy

# what a jig family is called, and in what order the families of one operation are used
FAMILY_NAMES = {
    "cutoff": "Length block", "punch": "Punch template", "drill": "Drill guide", "ream": "Reamer guide",
    "countersink": "Countersink guide", "counterbore": "Counterbore guide", "tap": "Tap guide",
    "saw": "Saw blocks", "dremel-profile": "Dremel profile template", "dremel-pocket": "Dremel pocket template",
    "straightedge": "Straightedge template", "file": "Filing guide", "sander": "Sander pivot jig",
    "blank": "Blank template", "mill": "Mill guide (steel bushings)",
}
FAMILY_RANK = {"blank": -1, "cutoff": 0, "punch": 1, "drill": 2, "ream": 3, "countersink": 4, "counterbore": 4,
               "mill": 4.5, "tap": 5, "saw": 6, "dremel-profile": 6, "dremel-pocket": 6, "straightedge": 6, "file": 7, "sander": 8}
GUIDE_FAMILIES = ("punch", "drill", "ream", "countersink", "counterbore", "tap", "mill")
REMOVES_MATERIAL = ("saw", "dremel-pocket", "dremel-profile", "straightedge", "cutoff", "file")


def is_guide_family(fam):
    return fam in GUIDE_FAMILIES


# ====================================================================== the stock as it is at an operation

_WS_CACHE = {}


def work_stock(obj):
    """The job's stock minus what earlier saw / router / grinder operations cut away (CAM's in-process
    stock): a drill jig made after sawing a step sits on the step."""
    base = obj.Stock.Shape
    cutters = []
    for p in getattr(obj, "PriorOps", []) or []:
        if p is None or p is obj or not getattr(p, "Active", True) or not removes_material(p):
            continue
        sh = p.Shape
        try:
            if sh is not None and not sh.isNull() and sh.Volume > 1e-3:
                cutters += G.tools_of(sh)
        except Exception:
            pass
    if not cutters:
        return base
    try:
        key = (H.shape_key(base),) + tuple(H.shape_key(t) for t in cutters)
    except Exception:
        key = None
    if key is not None and key in _WS_CACHE:
        return _WS_CACHE[key]
    try:
        out = base.cut(cutters)
        out = max(out.Solids, key=lambda x: x.Volume) if out.Solids else base
        try:
            out = tidy(out)
        except Exception:
            pass
    except Exception:
        out = base
    if key is not None:
        if len(_WS_CACHE) > 64:
            _WS_CACHE.clear()
        _WS_CACHE[key] = out
    return out


def removes_material(obj):
    return any(f in REMOVES_MATERIAL for f in getattr(obj.Proxy, "FAMILIES", ()))


# ====================================================================== the view an operation works on

class View(object):
    """Everything an operation needs, read from the document once."""

    def __init__(self, obj):
        self.obj = obj
        self.kind = obj.Proxy
        self.label = obj.Label
        self.job = tree.find_job(obj)
        self.ready = obj.Model is not None and obj.Stock is not None and not obj.Stock.Shape.isNull()
        self._stock = None

    @property
    def model(self):
        return part_shape(self.obj.Model)

    @property
    def stock(self):
        if self._stock is None:
            self._stock = work_stock(self.obj)
        return self._stock

    @property
    def direction(self):
        return self.kind.direction(self.obj)

    @property
    def tool(self):
        try:
            return json.loads(self.obj.ToolData) if self.obj.ToolData else None
        except ValueError:
            return None

    @property
    def faces(self):
        return [f for f in (getattr(self.obj, "Faces", []) or []) if f]

    def num(self, name, default=0.0):
        return P.num(getattr(self.obj, name, default))

    def shop(self):
        """The job's drill set, match mode and material (Settings as the fallback)."""
        j = self.job
        s = settings.get_all()
        return dict(DrillSet=getattr(j, "DrillSet", s["DrillSet"]), DrillMatch=getattr(j, "DrillMatch", s["DrillMatch"]),
                    MyDrills=s["MyDrills"], Material=getattr(j, "Material", s["Material"]),
                    Units=getattr(j, "SheetUnits", s["Units"]), LargeHolePilot=6.0, PilotDiameter=0.0)

    @property
    def units(self):
        return getattr(self.job, "SheetUnits", "mm")


# ====================================================================== the base of every kind

_RUNNING = [0]          # > 0 while an operation recomputes (what it sets then are results, not settings)
_QUIET = {"Label", "Label2", "Shape", "Placement", "Visibility", "ExpressionEngine", "Proxy", "Summary",
          "Program", "Warnings"}


_EVERYONE = {"Active", "Direction", "CustomDirection"}
_MISSING = object()   # changes that move every later op's stock / sides


def readers(job, cls, but=None):
    """The job's operations whose result reads an operation of kind `cls` other than through PriorOps (later ops
    see the material earlier ones remove through that link, so FreeCAD updates them by itself): hole operations
    read each other (which one drills / taps / reams / punches a hole, holes from the other side, tapped holes
    under a countersink) and a chain drill reads them, a saw cut reads later filing guides, a blank template
    whether there's a cut-off. Jigs are regenerated when you OK an operation's panel."""
    out = []
    for o in tree.operations(job):
        p = getattr(o, "Proxy", None)
        if o is but or p is None:
            continue
        if getattr(cls, "HOLES", False) and (getattr(p, "HOLES", False) or isinstance(p, ChainDrill)):
            out.append(o)               # (a chain drill keeps clear of holes drilled before it)
        elif issubclass(cls, FileGuide) and isinstance(p, SawCut):
            out.append(o)
        elif issubclass(cls, Cutoff) and isinstance(p, BlankTemplate):
            out.append(o)
    return out


def touch_siblings(obj, include_self=False, everyone=False, cls=None):
    """Mark for recompute the operations that read this one (see readers). Operations read each other without
    linking to each other, and real FreeCAD only recomputes what's touched - so a new / removed / changed
    operation has to tell them, or they keep yesterday's answer (a Drill that still drills the hole a Mill you
    just added was meant to). Only those: touching every op made each OK on a panel in a big job recompute all of
    it (15 s for one change to the last op of the every-operation sample on a slow PC)."""
    try:
        job = tree.find_job(obj)
        if job is None:
            return
        if everyone:
            todo = [o for o in tree.operations(job) if include_self or o is not obj]
        else:
            todo = readers(job, cls or type(obj.Proxy), but=None if include_self else obj)
        for o in todo:
            o.touch()
    except Exception:
        pass


class Operation(P.Proxy):
    ROLE = "operation"
    KIND = "Operation"
    FAMILIES = ("drill",)
    TOOL_KINDS = ("Drill",)
    TOOL_REQUIRED = False
    HOLES = True                 # works on holes (Auto / Manual selection)
    ALLOW_EXISTING = False       # may work on holes the stock already has (tap / ream an old part)
    ICON = "OpDrill.svg"
    HELP = ""
    FIELDS = []                  # extra (type, name, group, tooltip, default)
    FACES_HELP = None            # takes picked faces: (help with faces, help without)

    def execute(self, obj):
        _RUNNING[0] += 1
        try:
            P.Proxy.execute(self, obj)
        finally:
            _RUNNING[0] -= 1

    def onBeforeChange(self, obj, prop):
        if prop in _EVERYONE:
            try:
                self.__dict__.setdefault("_before", {})[prop] = getattr(obj, prop)
            except Exception:
                pass

    def onChanged(self, obj, prop):
        if _RUNNING[0] or prop in _QUIET:
            return
        try:
            if "Restore" in (getattr(obj, "State", None) or []) or getattr(obj.Document, "Restoring", False):
                return
        except Exception:
            pass
        everyone = prop in _EVERYONE
        if everyone:                     # only if it really changed (setting the same side again is no change)
            before = self.__dict__.get("_before", {}).pop(prop, _MISSING)
            try:
                everyone = before is _MISSING or before != getattr(obj, prop)
            except Exception:
                everyone = True
        touch_siblings(obj, everyone=everyone)

    def setup(self, obj):
        P.add(obj, "App::PropertyBool", "Active", "Operation", "Include in the program", True)
        P.add(obj, "App::PropertyString", "OpType", "Operation", "Kind of operation", self.KIND, readonly=True)
        P.add_part_link(obj, "Model", "Operation", "Finished part")
        P.add(obj, "App::PropertyLink", "Stock", "Operation", "Stock")
        P.add(obj, "App::PropertyBool", "AutoCreated", "Operation",
              "Made by Auto-program / Add suggested operations (replaced when they run again)", False)
        P.add(obj, "App::PropertyLinkList", "PriorOps", "Operation",
              "Earlier operations that remove material (this one works on the stock they leave)", hidden=True)
        P.add(obj, "App::PropertyString", "ToolName", "Tool", "Tool from your library (blank = match automatically)", "")
        P.add(obj, "App::PropertyString", "ToolData", "Tool", "Copy of the tool definition", "", hidden=True)
        P.add(obj, "App::PropertyEnumeration", "Direction", "Operation", "Side the tool works from",
              enum=G.DIRECTION_NAMES)
        P.add(obj, "App::PropertyVector", "CustomDirection", "Operation", "Direction when Direction = Custom",
              App.Vector(0, 0, 1))
        if self.HOLES:
            P.add(obj, "App::PropertyEnumeration", "HoleSelection", "Features",
                  "Auto: every suitable hole on this side", enum=["Auto", "Manual"])
            P.add(obj, "App::PropertyStringList", "Holes", "Features", "Manual: hole ids")
            P.add(obj, "App::PropertyAngle", "MaxAngle", "Features", "Auto: holes within this angle of the side", 30.0)
        if self.FACES_HELP:
            P.add(obj, "App::PropertyStringList", "Faces", "Features", self.FACES_HELP[1], [])
        P.add_all(obj, self.FIELDS)
        P.add(obj, "App::PropertyStringList", "Program", "Output", "Steps", readonly=True)
        P.add(obj, "App::PropertyStringList", "Warnings", "Output", "Problems", readonly=True)
        P.add(obj, "App::PropertyString", "Summary", "Output", "Summary", "", readonly=True)

    # ---------------------------------------------------------------- what every kind can be asked
    def direction(self, obj):
        return G.direction_vector(obj.Direction, obj.CustomDirection)

    def view(self, obj):
        return View(obj)

    def holes(self, v):
        # once per run: an operation asks for its holes from its program, warnings, removal and steps, and on a
        # part with a modelled thread every look is slow
        got = getattr(v, "_holes", None)
        if got is None:
            got = v._holes = H.find_holes(v.model)
        return got

    def auto_match(self, v, h, tool):
        """Auto selection: does this hole suit this operation?"""
        return True

    def selected(self, obj):
        """[(hole, entry, dir, depth, through, exists)] this operation works on."""
        v = self.view(obj)
        if not self.HOLES or not v.ready:
            return []
        return self.select(v)

    def select(self, v):
        got = getattr(v, "_selected", None)
        if got is None:
            got = v._selected = self._select(v)
        return list(got)

    def _select(self, v):
        obj = v.obj
        D = v.direction
        lim = math.cos(math.radians(v.num("MaxAngle")))
        manual = obj.HoleSelection == "Manual"
        chosen = set(obj.Holes)
        tool = v.tool
        # holes a Tap / Ream drills itself (its pilot / undersize hole first) - picked by hand here too: drilling
        # one full size first leaves nothing for the reamer and the guide can't hold both sizes
        claimed = claimed_holes(obj)
        self._dropped = 0
        out = []
        for h in self.holes(v):
            if manual and h.key not in chosen:
                continue
            if manual and h.key in claimed:
                self._dropped += 1
                continue
            res = H.hole_step(h, v.stock, D)
            if res is None:
                continue
            entry, d, depth, through, exists = res
            if exists and not self.ALLOW_EXISTING:
                continue
            if not manual and (d.dot(D) < lim - 1e-9 or h.key in claimed or not self.auto_match(v, h, tool)):
                continue
            out.append((h, entry, d, depth, through, exists))
        return out

    def steps(self, obj, family):
        """Guide steps (jigs.steps.DrillOp) for one jig family."""
        v = self.view(obj)
        return self.make_steps(v, family) if v.ready else []

    def make_steps(self, v, family):
        return []

    def drills_itself(self, obj, h):
        """With DrillFirst: does this operation drill hole h itself (so the Drill operation leaves it)?"""
        return True

    def removal(self, obj):
        """Metal this operation takes away (its preview shape; later operations see the stock without it)."""
        v = self.view(obj)
        return self.removed(v) if v.ready else Part.Shape()

    def removed(self, v):
        bodies = []
        for fam in self.FAMILIES:
            for st in self.make_steps(v, fam):
                if st.kind in ("TAP", "PUNCH"):
                    continue
                try:
                    bodies.append(STEP.step_body(st))
                except Exception:
                    pass
        if len(bodies) > 1:
            # fuse them: two tools in the same hole (a pre-drill and the end mill, a drill and a counterbore)
            # overlap, and cutting with overlapping solids in one compound can silently leave the metal in place
            try:
                fused = bodies[0].fuse(bodies[1:])
                if fused.isValid() and fused.Volume > 1e-6:
                    return fused
            except Exception:
                pass
        return Part.makeCompound(bodies) if bodies else Part.Shape()

    def template(self, obj, stock, p):
        """Template kinds: build the jig (a JigResult) on this stock with the jig's settings p."""
        return JigResult(warnings=["%s doesn't make a template." % self.KIND])

    def describe(self, v):
        return []

    def warnings(self, v):
        return []

    def nothing_reason(self, v):
        """Why a hole operation found nothing to do (shown instead of silently making no jig)."""
        return ("Nothing for this %s to do from %s - no hole there it can make. Check the side (Direction), the "
                "tool, and the holes picked." % (self.KIND, v.obj.Direction))

    def hand_regions(self, obj):
        """[(solid, advice)] waste this operation leaves for the hand on purpose."""
        return []

    # ---------------------------------------------------------------- recompute
    def run(self, obj):
        v = self.view(obj)
        if not v.ready:
            return
        warnings = []
        if self.TOOL_REQUIRED and not v.tool:
            warnings.append("Choose a %s from your tool library." % " / ".join(self.TOOL_KINDS).lower())
        units = v.units
        f = (lambda x: "%.3f" % (x / 25.4)) if units == "inch" else (lambda x: "%.2f" % x)
        ul = "in" if units == "inch" else "mm"
        lines, keys, sized, drilled = [], set(), {}, {}
        for fam in self.FAMILIES:
            for st in self.make_steps(v, fam):
                if st.hole is not None and st.kind in STEP.GUIDE_KINDS and not getattr(st.hole, "open_side", False):
                    drilled.setdefault(st.hole.key, st.hole)
                if isinstance(self, Drill) and st.kind == "DRILL" and \
                        not any(("pilot" in x or "LARGE" in x) for x in st.notes):   # taps / reams drill under on purpose
                    sized.setdefault(round(2 * st.hole.radius, 2), st)
                lines.append("%-5s %-14s at (%s, %s, %s) %s  depth %s%s" % (
                    st.kind, st.drill_name, f(st.entry.x), f(st.entry.y), f(st.entry.z), ul,
                    "THRU" if st.through else f(st.depth), ("  " + "; ".join(st.notes)) if st.notes else ""))
                if st.kind in ("CHAIN", "CLEAR"):        # every chain point counts
                    keys.add((st.hole.key if st.hole is not None else "", round(st.entry.x, 3),
                              round(st.entry.y, 3), round(st.entry.z, 3)))
                elif st.kind in STEP.GUIDE_KINDS:        # drilled then tapped is still one hole
                    keys.add(st.hole.key)
        lines += self.describe(v)
        if getattr(self, "_dropped", 0):
            warnings.append("%d hole(s) picked here are drilled by a Tap / Ream operation (it drills its own pilot / "
                            "undersize hole first) - left out here." % self._dropped)
        if not lines and isinstance(self, Drill) and claimed_holes(obj):
            lines = ["(nothing left to drill here: the Tap / Ream operations drill these holes themselves - you can "
                     "delete this operation)"]
        obj.Program = lines or ["(nothing to do - check the tool and features)"]
        t = v.tool
        mat = materials.get(v.shop()["Material"])
        if t and t.get("kind") == "Rotary bit (Dremel)" and "carbide" not in t["name"].lower() and mat.steel:
            warnings.append("%s won't cut %s - choose a carbide cutter (tungsten carbide, Dremel 9901 style) for "
                            "this operation." % (t["name"], mat.name.split(" (")[0].lower()))
        if removes_material(obj) and str(getattr(obj.Stock, "StockType", "")).startswith("Part") and \
                str(getattr(obj.Stock, "StockType", "")) != STK.PICKED:
            warnings.append("The stock is set to the finished part itself, so there's no metal for this to cut away. "
                            "Choose stock: the bar / plate you start from (or Bounding box).")
        for hd, st in sorted(sized.items()):         # the drills you have vs the hole sizes in the model
            diff = st.drill_d - hd
            if diff < -0.21:
                warnings.append("The Ø%.2f mm hole(s) would be drilled %s - %.2f mm under size, the closest drill in "
                                "your set. Get a %s drill (then add it in Settings > My drills), or open the hole "
                                "up with a round file." % (hd, st.drill_name, -diff, DR.suggest(hd)))
            elif diff > 0.3:
                warnings.append("The Ø%.2f mm hole(s) would be drilled %s - %.2f mm over size, the closest drill in "
                                "your set. If the fit matters, get a %s drill (then add it in Settings > My drills)."
                                % (hd, st.drill_name, diff, DR.suggest(hd)))
        if drilled and isinstance(self, Drill):     # a hole right at the edge bulges or breaks out
            try:
                filled = H.fill_holes(v.model)
            except Exception:
                filled = None
            for h in drilled.values():
                w = H.edge_wall(v.model, h, filled) if filled is not None else None
                if w is None or w >= EDGE_WALL:
                    continue
                c = h.point(h.t1)
                warnings.append(
                    "The Ø%.2f mm hole at (%s, %s, %s) %s has only %.2f mm of metal between it and the edge of the "
                    "part - %s" % (2 * h.radius, f(c.x), f(c.y), f(c.z), ul, max(w, 0.0),
                                   "the drill will very likely break out or tear that edge: move the hole, or drill "
                                   "it before cutting that edge to size and file the edge after."
                                   if w < 0.5 else "spot-drill first, feed gently and don't file that edge after: it "
                                   "can bulge or crack."))
        if not keys and not warnings and all(f in GUIDE_FAMILIES for f in self.FAMILIES) and \
                getattr(obj, "Active", True):
            why = self.nothing_reason(v)
            if why:
                warnings.append(why)
        obj.Warnings = warnings + self.warnings(v)
        n = len(keys)
        obj.Summary = "%s%s%s" % (self.KIND, (" - " + t["name"]) if t else "", (", %d hole(s)" % n) if n else "")
        try:
            P.set_shape(obj, self.removed(v))
        except Exception as ex:
            obj.Warnings = list(obj.Warnings) + ["Preview failed: %s" % ex]


EDGE_WALL = 1.5      # mm of metal between a drilled hole and the part's edge below which it's flagged


def claimed_holes(obj):
    """Holes another active operation drills itself (taps / reams drill their own pilot)."""
    if not isinstance(obj.Proxy, Drill):
        return set()
    keys = set()
    for o in tree.operations(tree.find_job(obj)):
        if o is not obj and o.Active and getattr(o, "DrillFirst", False):
            keys.update(h.key for h, *_ in o.Proxy.selected(o) if o.Proxy.drills_itself(o, h))
    return keys


def tapped_holes(obj):
    """Hole keys an active Tap operation in the job threads."""
    keys = set()
    try:
        for o in tree.operations(tree.find_job(obj)):
            if o is not obj and o.Active and isinstance(o.Proxy, Tap):
                keys.update(h.key for h, *_ in o.Proxy.selected(o))
    except Exception:
        pass
    return keys


def _template_offset(t):
    return max(0.0, (t["bushing_od"] - t["diameter"]) / 2.0) if t else 0.0


# ====================================================================== drill press

class Drill(Operation):
    KIND = "Drill"
    ICON = "OpDrill.svg"
    HELP = "Drill holes. Leave the tool blank to match every hole to a drill in your set."

    def auto_match(self, v, h, tool):
        return tool is None or abs(tool["diameter"] - h.diameter) <= 0.1

    def select(self, v):
        """A through hole a drill operation from the other side can also reach is drilled once, from the end
        with the least metal to go through to its far end, if a drill reaches; otherwise half from each end
        so the two holes meet inside (a long small hole is beyond an ordinary drill's flutes)."""
        out = Operation.select(self, v)
        obj = v.obj
        D = G.unit(v.direction)
        order = tree.operations(v.job)
        others = [o for o in order if o is not obj and o.Active and isinstance(o.Proxy, Drill)
                  and G.unit(o.Proxy.direction(o)).dot(D) < -0.9]
        v.meet, v.short = set(), {}
        if not others:
            return out
        res = []
        for h, entry, d, depth, through, exists in out:
            other = [o for o in others if o.HoleSelection != "Manual" or h.key in o.Holes]
            if not through or exists or not other:
                res.append((h, entry, d, depth, through, exists))
                continue
            o = other[0]
            try:
                r_o = H.hole_step(h, work_stock(o), o.Proxy.direction(o))
            except Exception:
                r_o = None
            if r_o is None:
                res.append((h, entry, d, depth, through, exists))
                continue
            inward = d * -1
            u_o = (r_o[0] - entry).dot(inward)                   # where the other end's drill starts
            u_a, u_b = sorted((h.point(t) - entry).dot(inward) for t in (h.t0, h.t1))
            l_self, l_other = u_b, u_o - u_a                     # drill length to reach the far end
            reach = DR.flute(h.diameter) - 12.0                  # the guide uses ~12 mm of flute
            if min(l_self, l_other) <= reach:
                mine = l_self < l_other - 0.5 or (abs(l_self - l_other) <= 0.5 and
                                                  order.index(obj) < min(order.index(x) for x in other))
                if not mine:
                    continue
                dep = min(depth, l_self + 1.0)
                if dep < depth - 0.5:
                    v.short[h.key] = l_self
                    res.append((h, entry, d, dep, False, exists))
                else:
                    res.append((h, entry, d, depth, through, exists))
                continue
            u_m = min(max(0.5 * u_o, u_a + 1.0), u_b - 1.0)     # meet inside the hole
            v.meet.add(h.key)
            res.append((h, entry, d, u_m + 1.0, False, exists))
        return res

    def make_steps(self, v, family):
        if family != "drill":
            return []
        p, tool = v.shop(), v.tool
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            notes = []
            if h.key in getattr(v, "meet", ()):
                notes.append("half from each end - stops just past the middle")
            if h.key in getattr(v, "short", {}):
                notes.append("drilled from this end only: it breaks through into the hole's far end at %.0f mm"
                             % v.short[h.key])
            if getattr(h, "open_side", False):
                if _solid_round(v.stock, h):
                    notes.append("a slot's round end - the slot is cut out after")
                else:
                    notes.append("breaks out of the side: clamp hard, ease off as it breaks through")
            st = STEP.make(h, entry, d, depth, through, h.diameter, "", "DRILL", family, v.label, notes)
            if tool:
                st.drill_name, st.drill_d = tool["name"].replace("Drill ", ""), tool["diameter"]
            else:
                STEP.pick_drill(st, h.diameter, p)
            st.tip_extra = 0.3 * st.drill_d
            if not through and not getattr(h, "point_bottom", False):
                # a flat floor: the drill's point must stop AT the floor, not go past it into the part
                tip = 0.5 * st.drill_d / math.tan(math.radians(59.0))
                st.depth, st.tip_extra = max(depth - tip, 0.5), tip
                st.notes.append("flat floor: stops with the point on the floor - flatten it with an end mill "
                                "(Mill), a flat-bottom drill or a file if it has to be flat")
            out.append(st)
        return out


class ChainDrill(Operation):
    KIND = "Chain drill"
    HOLES = False
    ICON = "OpChain.svg"
    HELP = ("Rough out the outline and pockets with a row of holes (needs stock bigger than the part). Break the "
            "webs and file / Dremel to the line.")
    FIELDS = [("App::PropertyLength", "ChainDiameter", "Chain", "Drill for the chain (if no tool is chosen)", 4.0),
              ("App::PropertyLength", "ChainWeb", "Chain", "Material left between holes", 0.6),
              ("App::PropertyLength", "FinishAllowance", "Chain", "Material left outside the line", 0.5),
              ("App::PropertyBool", "ClearPockets", "Chain", "Grid of holes inside blind pockets", True)]
    FACES_HELP = ("Roughing out down to: %s (a grid of holes, each as deep as the waste goes).",
                  "None chosen: a chain round the part's outline (and a grid in blind pockets). Pick the floor or a "
                  "wall of a pocket / step / slot to rough out just that.")

    def nothing_reason(self, v):
        d = v.tool["diameter"] if v.tool else v.num("ChainDiameter")
        return ("No room for a single chain hole from %s: the openings are narrower than the chain drill (%.2f mm) "
                "plus the finish allowance each side, or there's no waste. Cut a narrow slot with a jeweller's saw "
                "and file it, or set a smaller ChainDiameter." % (v.obj.Direction, d))

    def make_steps(self, v, family):
        if family != "drill":
            return []
        p = v.shop()
        tool = v.tool
        p.update(ChainDiameter=tool["diameter"] if tool else v.num("ChainDiameter"), ChainWeb=v.num("ChainWeb"),
                 FinishAllowance=v.num("FinishAllowance"), ClearPockets=v.obj.ClearPockets)
        # slots / windows through a round tube's wall: rows right through the wall from a sleeve round the tube
        # (the plate's chain round the outline made no sense on a tube, and its pocket grid stopped half way)
        try:
            tube_ops = JC.tube_chain_ops(v.model, v.stock, v.direction, p, only=v.faces or None)
        except Exception:
            tube_ops = []
        on_tube = bool(tube_ops) or JC.tube_faces_here(v.model, v.direction, v.faces or None)
        region = None
        if on_tube:
            ops = tube_ops          # (none: the drilled ends take the slot out - never the plate's outline chain)
        else:
            if v.faces:
                try:
                    region = JP.pocket_regions(v.stock, v.model, v.direction, v.faces)["removal"]
                except Exception:
                    return []
                if region is None or region.isNull():
                    return []
            try:
                ops = JC.chain_ops(v.model, v.stock, v.direction, p, region=region)
            except Exception:
                return []
        ops = [st for st in ops if not _in_drilled(v, st)]
        if not v.faces and not on_tube:
            ops = _skip_small_waste(v, ops)
        for st in ops:
            st.family, st.op_label = family, v.label
            st.tip_extra = 0.3 * st.drill_d
        return ops

    def _web_cylinders(self, v, extra):
        """The chain holes grown by half a web (+ extra): touching neighbours = the webs broken."""
        out = []
        for st in self.make_steps(v, "drill"):
            d = G.unit(st.direction)
            r = 0.5 * st.drill_d + 0.5 * v.num("ChainWeb") + extra
            out.append(Part.makeCylinder(r, st.depth + 0.4, st.entry - d * (st.depth + 0.2), d))
        return out

    def removed(self, v):
        sh = Operation.removed(self, v)
        if v.faces or sh.isNull():
            return sh
        # a closed ring of chain holes (round a window, or round the whole outline of an oversize plate)
        # frees the slug inside once the webs are broken: count the slug as removed
        try:
            grown = self._web_cylinders(v, 0.05)
            if not grown:
                return sh
            rest = v.stock.cut(grown)
            M = H.fill_holes(v.model)
            sols = [x for x in rest.Solids if x.Volume > 1e-3]
            if len(sols) < 2:
                return sh
            keep = max(sols, key=lambda x: x.common(M).Volume)
            slugs = [x for x in sols if x is not keep and x.common(M).Volume < 0.01 * x.Volume + 1e-3]
            if slugs:
                return Part.makeCompound(list(sh.Solids) + slugs)
        except Exception:
            pass
        return sh

    def web_volume(self, obj):
        """Metal left round the chain holes for the hand (webs + finish allowance; an over-estimate is fine -
        it only explains leftovers)."""
        v = self.view(obj)
        try:
            return sum(c.Volume for c in self._web_cylinders(v, v.num("FinishAllowance") + 0.5)) - \
                sum(c.Volume for c in self._web_cylinders(v, -0.5 * v.num("ChainWeb")))
        except Exception:
            return 0.0

    def roughed_out(self, obj):
        """Volume this operation roughs out of picked pockets (for the leftover advice)."""
        v = self.view(obj)
        try:
            return sum(x.Volume for x in JP.pocket_regions(v.stock, v.model, v.direction, v.faces)["removal"].Solids)
        except Exception:
            return 0.0


def bushing_name(t):
    """Label of the drop-in sleeves for a tap: e.g. 'sleeves for M20x1.5'."""
    return "sleeves for %s" % t["thread"]


TAP_REACH = 3.0        # a hand tap's threaded length, in diameters (DIN 352): past it the shank won't follow


def thread_reach(h, entry, d):
    """How deep from the entry a hole's MODELLED thread goes (None: no modelled thread)."""
    th = getattr(h, "thread", None)
    if not th:
        return None
    te = (entry - h.center).dot(h.axis)          # the entry in the hole's own axis coordinate
    far = th["t0"] if d.dot(h.axis) > 0 else th["t1"]
    return abs(te - far)


def face_point(h, d):
    """Where the hole meets the part's own face at the end it's entered from (above any countersink or
    counterbore there - the hole's own end is at their bottom)."""
    up = G.unit(d).dot(h.axis) > 0
    ends = [h.t1 if up else h.t0]
    ends += [(c[3] if up else c[2]) for c in h.csinks] + [(c[2] if up else c[1]) for c in h.cbore_info]
    return h.point(max(ends) if up else min(ends))


def _entry_cbore(h, entry, d):
    """The depth of a counterbore at the end of h it's entered from (0 if none)."""
    try:
        te = (entry - h.center).dot(h.axis)
        best = 0.0
        for dcb, c0, c1 in getattr(h, "cbore_info", []) or []:
            near = c1 if G.unit(d).dot(h.axis) > 0 else c0
            if abs(te - near) < 0.6 or abs(face_point(h, d).dot(h.axis) - h.point(near).dot(h.axis)) < 0.1:
                best = max(best, abs(c1 - c0))
        return best
    except Exception:
        return 0.0


def face_gap(h, entry, d):
    """How far the stock surface (where the tool enters) stands above the part's own face at the hole's end -
    waste still to come off there (a step floor sawn later): depths of countersinks / counterbores count from the
    part's face, not the stock's."""
    try:
        return max(0.0, (entry - face_point(h, d)).dot(G.unit(d)))
    except Exception:
        return 0.0


class Tap(Operation):
    KIND = "Tap"
    FAMILIES = ("drill", "tap")
    TOOL_KINDS = ("Tap",)
    TOOL_REQUIRED = True
    ALLOW_EXISTING = True
    ICON = "OpTap.svg"
    HELP = ("Tap threaded holes, square and centred on the drilled hole: drill the tap drill through a printed "
            "drop-in drill sleeve, swap it for the tap sleeve and tap through the same guide hole - without "
            "unclamping. "
            "Auto picks the holes modelled as this thread (tap drill, minor or major size); untick Auto to tap any "
            "hole you can drill - it's drilled at the tap drill size and tapped. One Tap operation per thread size, "
            "like one tool per operation in CAM.")
    FIELDS = [("App::PropertyBool", "DrillFirst", "Tap", "Also drill the tap-drill holes (in the drill guide)", True),
              ("App::PropertyBool", "SameSetup", "Tap",
               "Drill and tap in one setup (recommended): one guide hole, two printed drop-in sleeves - one for the "
               "tap drill, one for the tap - so the thread can't end up off-centre or crooked. Off: a separate tap "
               "guide jig.",
               True)]

    def auto_match(self, v, h, tool):
        return tool is not None and TL.match_tap([tool], h.diameter) is not None

    def removed(self, v):
        """The tap drill past the thread; in the tapped length the metal ends up as the part is modelled - a
        modelled thread's grooves are cut (out to the major diameter), and a plain hole you chose to tap stands for
        the threaded hole (the drill skimming a modelled thread's crests, or a plain hole a little under the tap
        drill, is the thread's business, not a cut into the part)."""
        sh = Operation.removed(self, v)
        t = v.tool
        if t is None or v.model is None:
            return sh
        zones, made = [], []
        for st in self.make_steps(v, "drill") + self.make_steps(v, "tap"):
            if st.kind != "TAP":
                continue
            h = st.hole
            d = G.unit(st.direction)
            r = t["diameter"] / 2.0 + 0.02
            # past the stock's faces at both ends of a through thread (a face flush with the stock's makes OCC's
            # booleans with a helical thread fail without a word)
            lo = st.depth + (0.5 if st.through else 0.0)
            try:
                if getattr(h, "thread", None):
                    z = TSEC.zone(h)          # exactly the modelled thread (the tap stops where it does)
                else:
                    z = Part.makeCylinder(r, lo + 0.5, st.entry - d * lo, d)
            except Exception:
                continue
            zones.append(z)
            if getattr(h, "thread", None):
                made.append(z.cut(v.model))                  # the grooves: what isn't part
            else:
                made.append(Part.makeCylinder(min(h.radius, t["diameter"] / 2.0), lo + 0.5, st.entry - d * lo, d))
        if not zones:
            return sh
        try:
            rest = sh if sh.isNull() else sh.cut(zones)
            parts = ([] if rest.isNull() or rest.Volume < 1e-6 else [rest]) + \
                [m for m in made if not m.isNull() and m.Volume > 1e-6]
            if not parts:
                return sh
            return parts[0].fuse(parts[1:]) if len(parts) > 1 else parts[0]
        except Exception:
            return sh

    def warnings(self, v):
        """Any hole you can drill can be tapped - these say when the size makes no sense for the thread."""
        t, out = v.tool, []
        if t is None:
            return out
        for h, _e, _d, _dp, _t, exists in self.select(v):
            if getattr(h, "thread", None):
                continue
            if h.diameter > t["diameter"] - 0.05:
                out.append("%s: the hole (%.2f mm) is as big as the %s thread (major %.2f mm) - nothing left for the "
                           "tap to cut. Pick a bigger tap, or make the hole the tap drill size (%.2f mm)."
                           % (h.key, h.diameter, t["thread"], t["diameter"], t["tap_drill"]))
            elif h.diameter < t["tap_drill"] - 0.3 and not exists:
                out.append("%s: the %s tap drill (%.2f mm) is bigger than the hole as modelled (%.2f mm) - it's "
                           "drilled at the tap drill size, as a %s thread needs." % (h.key, t["thread"],
                                                                                    t["tap_drill"], h.diameter,
                                                                                    t["thread"]))
        for st in self.make_steps(v, "drill"):
            if st.kind != "TAP" or not t.get("pitch"):
                continue
            # what's left in the PART (waste still over its face doesn't hold a screw)
            depth = st.depth - face_gap(st.hole, st.entry, st.direction)
            # the tap threads metal: a counterbore / pocket over the hole made before it is air
            cut = st.depth - (_entry_cbore(st.hole, st.entry, st.direction) if _cbored_before(v, st.hole) else 0.0)
            if cut > TAP_REACH * t["diameter"] + 0.5:
                out.append("%s: %.1f mm of %s thread is deeper than a hand tap's threaded length reaches (about %g x "
                           "its diameter, %.0f mm) - its shank won't follow it in. Get a long or reduced-shank "
                           "(DIN 376) tap, or thread it shallower; go gently, small taps snap."
                           % (st.hole.key, cut, t["thread"], TAP_REACH, TAP_REACH * t["diameter"]))
            turns = depth / t["pitch"]
            if turns < 2.95 or depth < 0.4 * t["diameter"]:
                out.append("%s: only %.1f mm of %s thread (%.0f threads) - weak: a screw can strip it. A thicker "
                           "part, a smaller thread with more turns, or a nut behind it." % (st.hole.key, depth,
                                                                                          t["thread"], turns))
        return out

    def make_steps(self, v, family):
        t = v.tool
        if t is None:
            return []
        p = v.shop()
        same = bool(getattr(v.obj, "SameSetup", True))
        if same and family == "tap":
            return []                       # tapped in the drill guide (see below)
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            if same:                        # one setup: drill through the bushing, lift it out, tap
                out.extend(self._steps(v, p, t, h, entry, d, depth, through, exists, "drill", True))
                continue
            out.extend(self._steps(v, p, t, h, entry, d, depth, through, exists, family, False))
        return out

    def _steps(self, v, p, t, h, entry, d, depth, through, exists, family, same):
        out = []
        for fam in (("drill", "tap") if same else (family,)):
            if fam == "drill":
                if not v.obj.DrillFirst or exists:
                    continue
                st = STEP.make(h, entry, d, depth, through, t["tap_drill"], "", "DRILL", family, v.label,
                               ["tap drill for %s" % t["thread"]])
                if same:
                    st.bush_od, st.guide_name = STEP.shared_guide(t["diameter"]), t["thread"]
                    st.notes.append("through the printed drill sleeve (%s) - then swap it for the tap sleeve, don't "
                                    "unclamp" % bushing_name(t))
                # the drill from your set nearest the chart size that still leaves a 60-83 % thread (a smaller
                # drill breaks taps, a bigger one strips threads)
                name, dd, pct, have = DR.tap_drill(t, p["DrillSet"], p["MyDrills"])
                if not have:
                    st.notes.append("%s is not in your drill set - get one (the %s tap drill)" % (name, t["thread"]))
                elif abs(dd - t["tap_drill"]) > 0.05:
                    st.notes.append("%s instead of the chart's %.2f mm: %.0f %% thread, fine" % (name,
                                                                                         t["tap_drill"], pct))
                st.drill_name, st.drill_d, st.tip_extra = name, dd, 0.3 * dd
                if not through and not getattr(h, "point_bottom", False):
                    tip = 0.5 * dd / math.tan(math.radians(59.0))
                    st.depth, st.tip_extra = max(depth - tip, 0.5), tip
                    st.notes.append("modelled flat-bottomed: the drill point stops at the floor (model the hole "
                                    "deeper if you need more thread)")
                out.append(st)
            else:
                full = depth
                if not through and not getattr(h, "point_bottom", False):
                    full = depth - 0.5 * t["tap_drill"] / math.tan(math.radians(59.0))
                tdepth = depth if through else max(full - 2 * (t["pitch"] or 0.0), 1.0)
                tl = thread_reach(h, entry, d)
                if tl is not None and tl < tdepth - 0.3:
                    # a modelled thread that stops short: tap only as far as it goes (a plain bore below it)
                    tdepth, through = tl, False
                notes = ["thread %s - back off every half turn" % ("through" if through else "%.1f deep" % tdepth)]
                if "NPT" in t["thread"]:
                    notes.append("taper pipe thread: stop when a fitting screws in about 3 turns by hand - not at "
                                 "a depth")
                elif not through:
                    notes.append("blind: start with a taper or plug tap, finish with a bottoming tap for full "
                                 "thread near the bottom")
                st = STEP.make(h, entry, d, tdepth, through, t["diameter"], t["thread"], "TAP",
                               family if not same else "drill", v.label, notes, tip=0.0)
                if same:
                    st.bush_od, st.guide_name = STEP.shared_guide(t["diameter"]), t["thread"]
                    st.notes.append("through the tap sleeve in the same guide hole, still clamped - it keeps the "
                                    "tap square and centred")
                out.append(st)
        return out


REAM_STOCK = (0.1, 0.4)       # what a hand / machine reamer should take off (mm)


def ream_drill(t, p):
    """The undersize drill for a reamer: from your set, leaving 0.1-0.4 mm for the reamer (the most that's still
    in range); else the ideal size to buy. (name, mm, in your set)."""
    ideal = t["diameter"] - (0.2 if t["diameter"] <= 6 else 0.3)
    drills = DR.sizes(p["DrillSet"], p["MyDrills"])
    if not drills:
        return "%.2f mm" % ideal, ideal, True
    lo, hi = REAM_STOCK
    good = [(n, dd) for n, dd in drills if lo - 1e-3 <= t["diameter"] - dd <= hi + 1e-3]
    if good:
        n, dd = min(good, key=lambda x: abs(x[1] - ideal))
        return n, dd, True
    return "%.2f mm" % ideal, ideal, False


class Ream(Operation):
    KIND = "Ream"
    FAMILIES = ("drill", "ream")
    TOOL_KINDS = ("Reamer",)
    TOOL_REQUIRED = True
    ALLOW_EXISTING = True
    ICON = "OpReam.svg"
    HELP = "Accurate holes: drills slightly undersize, then reams through a reamer guide."
    FIELDS = [("App::PropertyBool", "DrillFirst", "Ream", "Also drill the undersize holes (in the drill guide)", True),
              ("App::PropertyBool", "SameSetup", "Ream",
               "Drill and ream in one setup (recommended): one guide hole, two printed drop-in sleeves - one for the "
               "undersize drill, one for the reamer - so the reamed hole is where the drill put it. Off: a separate "
               "reamer guide jig.", True)]

    def auto_match(self, v, h, tool):
        return tool is not None and abs(tool["diameter"] - h.diameter) <= 0.05

    def warnings(self, v):
        t, out = v.tool, []
        if t is None:
            return out
        for h, _e, _d, _dp, _t, _x in self.select(v):
            if abs(h.diameter - t["diameter"]) > 0.05:
                out.append("%s: the hole is %.2f mm but the %s makes %.2f mm - pick the reamer for the hole."
                           % (h.key, h.diameter, t["name"], t["diameter"]))
        return out

    def make_steps(self, v, family):
        t = v.tool
        if t is None:
            return []
        p = v.shop()
        same = bool(getattr(v.obj, "SameSetup", True))
        if same and family == "ream":
            return []                       # reamed in the drill guide (below)
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            for st in self._steps(v, p, t, h, entry, d, depth, through, exists, family, same):
                out.append(st)
        return out

    def _steps(self, v, p, t, h, entry, d, depth, through, exists, family, same):
        out = []
        for family in (("drill", "ream") if same else (family,)):
            if family == "drill":
                if not v.obj.DrillFirst or exists:
                    continue
                name, dd, ok = ream_drill(t, p)
                st = STEP.make(h, entry, d, depth, through, dd, name, "DRILL", family, v.label,
                               ["undersize for %.2f reamer (%.2f mm for it to take)" % (t["diameter"],
                                                                                    t["diameter"] - dd)])
                if not ok:
                    st.notes.append("%s is not in your drill set - get one: a reamer takes only 0.1-0.4 mm"
                                    % name)
                if not through and not getattr(h, "point_bottom", False):
                    tip = 0.5 * dd / math.tan(math.radians(59.0))       # point stops at the modelled floor
                    st.depth, st.tip_extra = max(depth - tip, 0.5), tip
                if same:
                    st.bush_od, st.guide_name = STEP.shared_guide(t["diameter"]), t["name"].replace("Reamer ", "")
                    st.notes.append("through the printed drill sleeve - then swap it for the reamer sleeve, don't "
                                    "unclamp")
                out.append(st)
            elif family == "ream":
                notes = ["slow, plenty of oil, don't reverse"]
                rd = depth
                if not through and not getattr(h, "point_bottom", False):
                    # a reamer's lead chamfer can't reach into the corner of a flat floor
                    rd = max(depth - 1.0, 0.5)
                    notes.append("blind: the last 1 mm stays drill size - model it deeper or use a bottoming "
                                 "reamer if the pin must go right in")
                st = STEP.make(h, entry, d, rd, through, t["diameter"], t["name"].replace("Reamer ", ""),
                               "REAM", "drill" if same else family, v.label, notes, tip=0.5)
                if same:
                    st.bush_od, st.guide_name = STEP.shared_guide(t["diameter"]), t["name"].replace("Reamer ", "")
                    st.notes.append("through the reamer sleeve in the same guide hole, still clamped")
                out.append(st)
        return out


class Countersink(Operation):
    KIND = "Countersink"
    FAMILIES = ("countersink",)
    TOOL_KINDS = ("Countersink",)
    TOOL_REQUIRED = True
    ALLOW_EXISTING = True
    ICON = "OpCsink.svg"
    HELP = "Countersinks for flat-head screws, with a depth stop so they all come out the same size."
    FIELDS = [("App::PropertyLength", "CsinkDiameter", "Countersink", "Diameter at the surface (0 = from the model)",
               0.0)]

    def auto_match(self, v, h, tool):
        return bool(h.csinks)

    def warnings(self, v):
        """The cutter's body must be wider than the countersink it makes - the guide hole is the body's size."""
        t, out = v.tool, []
        if not t:
            return out
        for h, dc, gap in self._late(v):
            out.append("%s: the countersink is on a face %.1f mm under the stock's top, still covered by waste - "
                       "it can't be cut through that. It's done by hand once the face is uncovered (see the program)."
                       % (h.key, gap))
        for h, _e, _d, _dp, _t, _x in self.select(v):
            ang = t["angle"] or 90.0
            for c in h.csinks:
                if abs(c[1] - ang) > 2.0 and not v.num("CsinkDiameter"):
                    out.append("%s: the countersink is %g° in the model but the %s is %g° - a flat-head screw "
                               "won't sit flush. Pick a %g° countersink (90° for metric screws, 82° for inch)."
                               % (h.key, c[1], t["name"], ang, c[1]))
                    break
            dc = v.num("CsinkDiameter") or (max(c[0] for c in h.csinks) if h.csinks else 0.0)
            if dc > t["diameter"] + 0.01:
                out.append("%s: the countersink is Ø%.2f at the surface but the %s is only Ø%.2f - it can't cut "
                           "it, and its guide hole is that small. Pick a countersink Ø%.1f or bigger."
                           % (h.key, dc, t["name"], t["diameter"], dc))
        return out

    def make_steps(self, v, family):
        t = v.tool
        if family != "countersink" or not t:
            return []
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            dc = v.num("CsinkDiameter") or (max(c[0] for c in h.csinks) if h.csinks else 0.0)
            if dc <= h.diameter:
                continue
            ang = t["angle"] or 90.0
            plunge = (dc / 2) / math.tan(math.radians(ang / 2))
            gap = face_gap(h, entry, d)
            notes = ["to Ø%.2f at the surface" % dc]
            if gap > 0.02:
                # the part's face is still under waste: cut the cone deeper so it's right once that comes off -
                # only while the cone at the stock's surface still fits inside the cutter
                if dc + 2 * gap * math.tan(math.radians(ang / 2)) > t["diameter"] - 0.01:
                    continue                    # can't be done from here: warnings() and describe() say so
                notes = ["to Ø%.2f at the part's face, %.2f mm under the stock's surface (that comes off later) - "
                         "set the depth stop from the stock's top" % (dc, gap)]
            if h.key in tapped_holes(v.obj):
                notes.append("it's tapped: countersink lightly, then run the tap back through by hand to clear "
                             "the burr")
            st = STEP.make(h, entry, d, plunge + gap, False, t["diameter"], "%g° csink" % ang, "CSINK", family,
                           v.label, notes, tip=0.0)
            st.angle = ang
            out.append(st)
        return out

    def _late(self, v):
        """Countersinks on a face the stock still covers too deeply to cut through: [(hole, Ø, gap)]."""
        t, out = v.tool, []
        if not t:
            return out
        for h, entry, d, depth, through, exists in self.select(v):
            dc = v.num("CsinkDiameter") or (max(c[0] for c in h.csinks) if h.csinks else 0.0)
            ang = t["angle"] or 90.0
            gap = face_gap(h, entry, d)
            if dc > h.diameter and gap > 0.02 and dc + 2 * gap * math.tan(math.radians(ang / 2)) > t["diameter"] - 0.01:
                out.append((h, dc, gap))
        return out

    def removed(self, v):
        """The countersinks - including the ones done by hand after the waste over them is off (at the part's
        face)."""
        sh = Operation.removed(self, v)
        t = v.tool
        cones = []
        for h, dc, gap in self._late(v):
            ang = t["angle"] or 90.0
            hgt = (dc / 2) / math.tan(math.radians(ang / 2))
            dd = G.unit(self.direction(v.obj))
            dd = h.axis if dd.dot(h.axis) > 0 else h.axis * -1
            e = face_point(h, dd)
            cones.append(Part.makeCone(0.0, dc / 2, hgt, e - dd * hgt, dd))
        if cones:
            try:
                sh = cones[0].fuse(cones[1:]) if sh.isNull() else sh.fuse(cones)
            except Exception:
                pass
        return sh

    def nothing_reason(self, v):
        if self._late(v):
            return ""                   # the warning says why: they're done by hand later
        return Operation.nothing_reason(self, v)

    def describe(self, v):
        return ["CSINK BY HAND after the cut that uncovers its face (it's %.1f mm under the stock's top now - too "
                "deep to countersink through the waste): centre the countersink in the drilled hole in the drill "
                "press, clamp, and go to Ø%.2f - hole %s" % (gap, dc, h.key) for h, dc, gap in self._late(v)]


class Counterbore(Operation):
    KIND = "Counterbore"
    FAMILIES = ("counterbore",)
    TOOL_KINDS = ("Counterbore",)
    TOOL_REQUIRED = True
    ALLOW_EXISTING = True
    ICON = "OpCbore.svg"
    HELP = "Counterbores for socket-head screws, with a depth stop."

    def auto_match(self, v, h, tool):
        return bool(h.cbore_info) and (not tool or any(abs(c[0] - tool["diameter"]) < 0.2 for c in h.cbore_info))

    def make_steps(self, v, family):
        t = v.tool
        if family != "counterbore" or not t:
            return []
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            if not h.cbore_info:
                continue
            dcb, c0, c1 = max(h.cbore_info, key=lambda c: c[0])
            gap = face_gap(h, entry, d)
            notes = ["Ø%.2f x %.2f deep" % (dcb, abs(c1 - c0))]
            if gap > 0.02:
                notes.append("+ %.2f mm of stock still over the part's face (comes off later) - the depth stop "
                             "counts from the stock's top" % gap)
            out.append(STEP.make(h, entry, d, abs(c1 - c0) + gap, False, t["diameter"], t["name"], "CBORE", family,
                                 v.label, notes, tip=0.0))
        return out

    def warnings(self, v):
        """A counterbore's pilot runs in the hole: it has to go in, and not rattle."""
        t, out = v.tool, []
        if not t or not t.get("pilot"):
            return out
        for h, _e, _d, _dp, _t, _x in self.select(v):
            if t["pilot"] > h.diameter + 0.05:
                out.append("%s: the %s pilot (%.2f mm) won't go into the %.2f mm hole - pick the counterbore for "
                           "this screw size, or drill the hole bigger." % (h.key, t["name"], t["pilot"],
                                                                          h.diameter))
            elif t["pilot"] < h.diameter - 0.5:
                out.append("%s: the %s pilot (%.2f mm) is loose in the %.2f mm hole - the counterbore can wander "
                           "off centre; the printed guide has to hold it." % (h.key, t["name"], t["pilot"],
                                                                            h.diameter))
        return out

    def nothing_reason(self, v):
        t = v.tool
        have = sorted({round(c[0], 2) for h in self.holes(v) for c in h.cbore_info})
        if t and have:
            return ("Nothing for this Counterbore to do from %s: its cutter is Ø%.2f, the model's counterbores are "
                    "Ø%s - pick the counterbore that size." % (v.obj.Direction, t["diameter"],
                                                                 ", Ø".join("%.2f" % x for x in have)))
        return Operation.nothing_reason(self, v)


DRILL_OUT_LEAVE = 0.4      # the drill-out's point stops this far above a milled floor
COLLAR_WIDTH = 10.0        # a set-screw shaft collar, roughly, on the shank above the bushing
CHUCK_GRIP = 15.0          # least shank a drill chuck should hold


class MillBushing(Operation):
    KIND = "Mill (bushing)"
    FAMILIES = ("mill",)
    TOOL_KINDS = ("End mill",)
    TOOL_REQUIRED = True
    ALLOW_EXISTING = True
    ICON = "OpCbore.svg"
    HELP = ("Flat-bottom holes and counterbores with an end mill in the drill press. The end mill's shank runs in "
            "a hardened steel bushing pressed into the jig, so it can't wander; it only plunges straight down. A "
            "printed spacer, sanded to the depth, sets a shaft collar (or the press's depth stop) so every hole "
            "comes out the same depth. Flat-bottom holes are drilled out first through a printed sleeve in the same "
            "bushing - without unclamping - so the end mill only cleans up the floor.")
    FIELDS = [("App::PropertyBool", "DrillFirst", "Mill",
               "Flat-bottom holes: drill most of the hole out first, through a printed sleeve in the bushing "
               "(recommended - an end mill plunging into solid steel in a drill press chatters)", True),
              ("App::PropertyBool", "Counterbores", "Mill",
               "Also mill counterbores of this diameter (the hole under them is drilled by the Drill operation)",
               True)]

    def drills_itself(self, obj, h):
        return h.flat_bottom

    def nothing_reason(self, v):
        d = v.tool["diameter"] if v.tool else 0.0
        other = []
        try:                         # the same size from another side: say which, so Direction can be set
            for h in self.holes(v):
                if self.auto_match(v, h, v.tool):
                    for _e, dd, _b in h.entries():
                        nm = G.direction_name(G.unit(dd)) or side_name(G.unit(dd))
                        if nm not in other and nm != v.obj.Direction:
                            other.append(nm)
        except Exception:
            other = []
        more = (" There is one from %s - set this operation's Direction to it." % " / ".join(other[:2])
                if other else " Pick the end mill that matches the hole.")
        return ("Nothing for this %s to do from %s: no flat-bottom hole or counterbore of %.2f mm (the end mill's "
                "size) there.%s" % (self.KIND, v.obj.Direction, d, more))

    def _sizes(self, v):
        t = v.tool
        return (t["diameter"], max(t["diameter"], t.get("shank", 0.0) or t["diameter"])) if t else (0.0, 0.0)

    def auto_match(self, v, h, tool):
        if tool is None:
            return False
        d = tool["diameter"]
        if h.flat_bottom and abs(h.diameter - d) <= 0.05:
            return True
        return bool(getattr(v.obj, "Counterbores", True)) and any(abs(c[0] - d) <= 0.05 for c in h.cbore_info)

    def make_steps(self, v, family):
        t = v.tool
        if family != "mill" or not t:
            return []
        d, shank = self._sizes(v)
        p = v.shop()
        out = []
        for h, entry, dirn, depth, through, exists in self.select(v):
            if h.flat_bottom and abs(h.diameter - d) <= 0.05:
                floor = depth
                # the pre-drill runs in a printed sleeve inside the shank's bushing: leave the sleeve a wall the
                # printer can make (the end mill takes out the rest)
                biggest = min(d - 0.3, shank - 2 * STEP.SLEEVE_WALL - 0.35)
                name, dd = None, 0.0
                if v.obj.DrillFirst and not exists and biggest >= 1.0:
                    name, dd, _ = DR.snap(biggest, p["DrillSet"], "Next smaller", p["MyDrills"])
                tip = 0.5 * dd / math.tan(math.radians(59.0))
                if name and floor - tip - DRILL_OUT_LEAVE >= 0.5:      # a shallow spot face: nothing to drill out
                    # the drill's point stops DRILL_OUT_LEAVE short of the floor: a depth stop a little off can't
                    # put a point mark below the finished floor (the end mill takes the rest)
                    st = STEP.make(h, entry, dirn, floor - tip - DRILL_OUT_LEAVE, False, dd, name, "DRILL",
                                   family, v.label,
                                   ["drill out first, through the printed sleeve in the bushing - then lift the "
                                    "sleeve out, don't unclamp"], tip=tip)
                    st.bush_od, st.guide_name = shank, t["name"]
                    out.append(st)
            else:
                cb = [c for c in h.cbore_info if abs(c[0] - d) <= 0.05]
                if not cb or not getattr(v.obj, "Counterbores", True):
                    continue
                dcb, c0, c1 = cb[0]
                te = (entry - h.center).dot(h.axis)
                floor = abs(te - (c0 if dirn.dot(h.axis) > 0 else c1))
                # no hole under it yet (it's drilled - or tapped - later): drill the counterbore out first, as a
                # flat-bottom hole - an end mill plunging into solid steel in a drill press chatters
                biggest = min(d - 0.3, shank - 2 * STEP.SLEEVE_WALL - 0.35)
                if v.obj.DrillFirst and not exists and biggest >= 1.0 and not _drilled_before(v, h):
                    name, dd, _ = DR.snap(biggest, p["DrillSet"], "Next smaller", p["MyDrills"])
                    tip = 0.5 * dd / math.tan(math.radians(59.0))
                    if floor - tip - DRILL_OUT_LEAVE >= 0.5:
                        st = STEP.make(h, entry, dirn, floor - tip - DRILL_OUT_LEAVE, False, dd, name, "DRILL",
                                       family, v.label, ["drill out first, through the printed sleeve in the bushing "
                                                         "- then lift the sleeve out, don't unclamp"], tip=tip)
                        st.bush_od, st.guide_name = shank, t["name"]
                        out.append(st)
            st = STEP.make(h, entry, dirn, floor, False, d, t["name"], "MILL", family, v.label,
                           ["plunge to the depth collar, a little at a time, plenty of cutting fluid"], tip=0.0)
            st.bush_od, st.guide_name = shank, t["name"]
            out.append(st)
        return out

    def describe(self, v):
        t = v.tool
        if not t:
            return []
        return ["The end mill runs in a steel bushing for its %.2f mm shank - buy it (the sheet lists it) and press "
                "it into the jig before use." % self._sizes(v)[1]]

    def under_waste(self, v):
        """Holes whose face is still under waste in the stock as bought (a pocket in a step floor that a saw cut
        uncovers): they're milled after the shaping, from the finished face. Measured against the raw stock, so
        the answer doesn't change with where the operation sits in the program."""
        out = []
        try:
            raw = v.job.Stock.Shape
        except Exception:
            return out
        d0 = G.unit(self.direction(v.obj))
        for h in self.holes(v):
            if not self.auto_match(v, h, v.tool):
                continue
            dd = h.axis if d0.dot(h.axis) > 0 else h.axis * -1
            q = face_point(h, dd)
            try:
                if raw.isInside(q + dd * 0.5, 1e-6, True):
                    out.append(h)
            except Exception:
                pass
        return out

    def reach(self, v):
        """(needed, overall length, deepest step, flute length, estimated?) for this end mill in its guide: the
        bushing's top stands BushingLength + its ledge above the part, then the hole's depth, the collar on the
        bushing and the chuck's grip on the shank."""
        t = v.tool
        fl, ol, est = TL.end_mill_reach(t)
        d, shank = self._sizes(v)
        blen = "Medium"
        try:                                # the bushing length the jig that does this operation is set to
            for jg in tree.jigs(v.job):
                if v.obj in (getattr(jg, "Operations", []) or []) and getattr(jg, "BushingLength", ""):
                    blen = jg.BushingLength
                    break
        except Exception:
            pass
        b = BU.choose(shank, t["name"], blen)
        above = (b.length if b is not None else 16.0) + 3.0 + 0.5      # the bushing + its printed ledge + clearance
        mills = [st for st in self.make_steps(v, "mill") if st.kind == "MILL"]
        deep = max([st.depth for st in mills] or [0.0])
        return above + deep + COLLAR_WIDTH + CHUCK_GRIP, ol, deep, fl, est, above

    def warnings(self, v):
        mat = materials.get(v.shop()["Material"])
        out = []
        t = v.tool
        if t and mat.steel and t["diameter"] > 12.5:
            out.append("A %.0f mm end mill plunging into %s is a lot for a drill press - drill out first (DrillFirst) "
                       "and take it slowly, or use a smaller end mill." % (t["diameter"], mat.name.split(" (")[0]
                                                                            .lower()))
        if t:
            try:
                need, ol, deep, fl, est, above = self.reach(v)
            except Exception:
                need = 0.0
            if need:
                guess = (" (a standard short end mill's - enter yours in the Tool library)" if est else "")
                if deep > fl - 0.3:
                    out.append("A hole here is %.1f mm deep - deeper than the %s's flutes cut (%.0f mm%s): its plain "
                               "shank would rub the hole's wall. Use a longer-flute end mill or make the hole "
                               "shallower." % (deep, t["name"], fl, guess))
                if need > ol:
                    out.append("The %s is too short to reach: the bushing's top stands %.0f mm above the part, the "
                               "deepest hole is %.1f mm, and the collar and the chuck's grip need about %.0f mm more - "
                               "%.0f mm in all, but it is %.0f mm long%s. Use a long end mill, or set the jig's "
                               "Bushing length to Short." % (t["name"], above, deep, COLLAR_WIDTH + CHUCK_GRIP, need,
                                                             ol, guess))
        return out


class Punch(Operation):
    KIND = "Punch template"
    FAMILIES = ("punch",)
    TOOL_KINDS = ("Center punch",)
    ICON = "OpPunch.svg"
    HELP = ("Quickest jig: a thin template to centre-punch every hole, then drill on the drill press without a "
            "guide. Good for one-offs.")

    def make_steps(self, v, family):
        if family != "punch":
            return []
        dia = v.tool["diameter"] if v.tool else 6.35
        out = []
        for h, entry, d, depth, through, exists in self.select(v):
            later = _guided_after(v, h)
            note = ("the punch mark only starts it - op %s drills it through its guide" % later.Label) if later else \
                ("then drill %.2f %s on the drill press, no guide" % (
                    h.diameter, "through" if through else "x %.1f deep" % depth))
            out.append(STEP.make(h, entry, d, 0.0, True, dia, "punch", "PUNCH", family, v.label, [note], tip=0.0))
        return out

    def removed(self, v):
        """The holes, as drilled freehand from the punch marks (what the sheet tells you to do next) - not the ones a
        later operation drills through a guide."""
        bodies = []
        for h, entry, d, depth, through, exists in self.select(v):
            if _guided_after(v, h):
                continue
            try:
                st = STEP.make(h, entry, d, depth, through, h.diameter, "", "DRILL", "punch", v.label)
                st.tip_extra = 0.3 * h.diameter
                if not through and not getattr(h, "point_bottom", False):
                    st.depth = max(depth - 0.5 * h.diameter / math.tan(math.radians(59.0)), 0.5)
                bodies.append(STEP.step_body(st))
            except Exception:
                pass
        if not bodies:
            return Part.Shape()
        return bodies[0].fuse(bodies[1:]) if len(bodies) > 1 else bodies[0]


# ====================================================================== templates (hand tools)

class TemplateOp(Operation):
    HOLES = False
    REMOVAL = "outline"          # what jigs.outline.removal takes away

    def removed(self, v):
        try:
            return JO.removal(v.stock, v.model, v.direction, self.REMOVAL)
        except Exception:
            return Part.Shape()


class DremelProfile(TemplateOp):
    KIND = "Dremel profile"
    FAMILIES = ("dremel-profile",)
    TOOL_KINDS = ("Rotary bit (Dremel)",)
    TOOL_REQUIRED = True
    ICON = "OpProfile.svg"
    HELP = ("Cut the part's outline to the line with a Dremel / trim router: the guide bushing (or bearing) runs "
            "round a template that sits on the part, pegged into holes drilled earlier.")

    def template(self, obj, stock, p):
        v = self.view(obj)
        if not v.tool:
            return JigResult(warnings=["%s: choose a tool first." % v.label])
        return JigResult.of(JO.profile_template(stock, v.model, v.direction, p, _template_offset(v.tool), 0.0))

    def describe(self, v):
        t = v.tool
        if not t:
            return []
        T = _tbb(v.stock)
        return ["ROUTE outline with %s - set the bit to reach %.1f mm below the template, several shallow passes"
                % (t["name"], min(T.XLength, T.YLength, T.ZLength) + 0.5)]

    def removed(self, v):
        try:
            return JO.removal(v.stock, v.model, v.direction, self.REMOVAL, _bit_r(v.tool))
        except Exception:
            return TemplateOp.removed(self, v)

    def warnings(self, v):
        t = v.tool
        out = []
        if t and t.get("max_depth") and _tbb(v.stock).ZLength > t["max_depth"]:
            out.append("The stock may be thicker than the bit can cut (%.1f mm) - check the depth." % t["max_depth"])
        out += _unreached(self, v, "outline")
        return out


def _bit_r(t):
    return 0.5 * t["diameter"] if t and t.get("diameter") else 0.0


def _unreached(op, v, which):
    """Words when a round bit can't reach part of the waste (gaps narrower than it, sharp inside corners)."""
    r = _bit_r(v.tool)
    if r <= 0:
        return []
    try:
        full = JO.removal(v.stock, v.model, v.direction, which)
        got = JO.removal(v.stock, v.model, v.direction, which, r)
        left = (full.Volume if not full.isNull() else 0.0) - (got.Volume if not got.isNull() else 0.0)
    except Exception:
        return []
    if left > 1.0:
        return ["The Ø%.2f mm bit can't reach %.0f mm3 of the waste - gaps narrower than the bit and sharp inside "
                "corners (they come out R%.2f). File / saw those out by hand, or use a smaller bit."
                % (2 * r, left, r)]
    return []


class DremelPocket(TemplateOp):
    KIND = "Dremel pocket"
    FAMILIES = ("dremel-pocket",)
    TOOL_KINDS = ("Rotary bit (Dremel)",)
    TOOL_REQUIRED = True
    ICON = "OpPocket.svg"
    REMOVAL = "pockets"
    HELP = ("Clear a pocket, window or step with a Dremel / trim router. Pick the FLOOR of each pocket or step (or "
            "one wall of a through window): only those are cleared, and the template gets an opening for each. "
            "The bushing runs round the inside of each opening; open sides run off the edge of the stock. With no "
            "floors chosen it clears everything below the top of the stock that isn't part.")
    FACES_HELP = ("Clearing down to: %s.", "None chosen: everything below the top of the stock that isn't part is "
                  "cleared (including an oversize border). Pick the floor of each pocket / step (or a wall of a "
                  "through window).")

    def _chosen(self, v):
        return JP.pocket_regions(v.stock, v.model, v.direction, v.faces)

    def removed(self, v):
        if v.faces:
            try:
                return self._chosen(v)["removal"] or Part.Shape()
            except Exception:
                return Part.Shape()
        try:
            return JO.removal(v.stock, v.model, v.direction, self.REMOVAL, _bit_r(v.tool))
        except Exception:
            return TemplateOp.removed(self, v)

    def template(self, obj, stock, p):
        v = self.view(obj)
        if not v.tool:
            return JigResult(warnings=["%s: choose a tool first." % v.label])
        return JigResult.of(JP.pocket_template(stock, v.model, v.direction, p, _template_offset(v.tool),
                                               faces=v.faces))

    def describe(self, v):
        t = v.tool
        if not t:
            return []
        lines = []
        if v.faces:
            try:
                for nm, d in zip(v.faces, self._chosen(v)["depths"]):
                    desc = describe_face(v.model, nm)
                    if " wall " in desc:
                        lines.append("ROUTE the opening beside %s (%s): right through, %.1f mm - drill a start hole "
                                     "in the middle first" % (desc, nm, d))
                    else:
                        lines.append("ROUTE down to %s (%s): %.1f mm deep, in shallow passes" % (desc, nm, d))
            except Exception:
                pass
        return lines + ["ROUTE pockets with %s - set depth with the template on, inside corners come out R%.2f"
                        % (t["name"], t["diameter"] / 2)]

    def warnings(self, v):
        if not v.faces:
            return _unreached(self, v, "pockets")
        try:
            ch = self._chosen(v)
        except Exception as ex:
            return ["Could not work out the pockets: %s" % ex]
        out = list(ch["warnings"])
        t = v.tool
        if not t:
            return out
        reach = t.get("max_depth") or 0.0
        for nm, op_, d in zip(v.faces, ch.get("openings", []), ch.get("depths", [])):
            if reach and d > reach + 0.05:
                out.append("%s is %.1f mm deep but %s only cuts %.1f mm: drill the bulk out first (a Chain drill on "
                           "the same floor), Dremel the top %.0f mm and file the rest - or swap in a longer bit and "
                           "set its reach in the tool library." % (nm, d, t["name"], reach, reach))
            try:
                inner = G.offset2d(op_, -(t["bushing_od"] / 2.0 + 0.05), 0)
                too_small = inner.isNull() or inner.Area < 1e-3
            except Exception:
                too_small = False
            if too_small and t.get("bushing_od", 0) > 0:
                out.append("%s: the opening is narrower than the %.1f mm guide bushing, so the template can't steer "
                           "the bit there. Drill it to just under size and file to the line (a needle file for small "
                           "pockets)." % (nm, t["bushing_od"]))
        return out


class FileGuide(TemplateOp):
    KIND = "Filing guide"
    FAMILIES = ("file",)
    REMOVAL = "file"
    TOOL_KINDS = ("File",)
    ICON = "OpFile.svg"
    HELP = ("Finish by hand, all printed: a template whose edge is exactly the finish line of the outline - file "
            "until the file just touches the plastic. Or pick the floor of a flat / step / keyway: a cradle whose two "
            "rails stop at its height - file across them. (For flat faces, Saw cut's blocks are usually easier: saw, "
            "then file flush.)")
    FIELDS = []
    FACES_HELP = ("Filing down to: %s - a cradle with two printed rails at that height.",
                  "None chosen: a guide round the whole outline. Pick the floor of a flat, step or keyway (open at "
                  "both ends) to file just that, between two rails at its height.")

    def _tube(self, v):
        """The slots / windows through a round tube's wall this side files (a window sleeve), else None."""
        try:
            from ..geom import tubeslot as TS
            if TS.tube_of(v.model) is None:
                return None
            opens = [o for o in TS.openings(v.model) if o["n"].dot(G.unit(v.direction)) > 0.999
                     and not o.get("corner")]
            if v.faces:
                opens = [o for o in opens if set(TS.faces_of(v.model, o)) & set(v.faces)]
            return opens or None
        except Exception:
            return None

    def removed(self, v):
        if self._tube(v):
            from ..jigs import tubeslot as JT
            return JT.removal(v.model, v.direction) or Part.Shape()
        if v.faces:
            slab = outer_slab(v)   # filing the bar to size: flat across the whole bar, corners too
            if slab is not None:
                return slab
            try:
                return JP.pocket_regions(v.stock, v.model, v.direction, v.faces)["removal"] or Part.Shape()
            except Exception:
                return Part.Shape()
        return TemplateOp.removed(self, v)

    def template(self, obj, stock, p):
        v = self.view(obj)
        if self._tube(v):
            from ..jigs import tubeslot as JT
            return JigResult.of(JT.window_sleeves(stock, v.model, v.direction, p, only=v.faces or None))
        if v.faces:
            return JigResult.of(JF.floor_file_guide(stock, v.model, v.direction, p, v.faces, units=v.units))
        return JigResult.of(JO.profile_template(stock, v.model, v.direction, p, 0.0, 0.0, filing=True))

    def jig_type(self, obj):
        v = self.view(obj)
        if self._tube(v):
            return "file-window"
        return "file-floor" if v.faces else "file"

    def describe(self, v):
        if self._tube(v):
            return ["FILE the slot(s) through the tube's wall to the window sleeve's edge"]
        if v.faces:
            return ["FILE %s flat down to the cradle's two rails" % ", ".join(v.faces)]
        return ["FILE outline down to the template's edge"]


class Straightedge(TemplateOp):
    KIND = "Straightedge cut"
    FAMILIES = ("straightedge",)
    TOOL_KINDS = ("Straightedge tool",)
    TOOL_REQUIRED = True
    ICON = "OpGrinder.svg"
    HELP = ("Straight cuts with an angle grinder or jigsaw: a template sets a steel straightedge at the tool's "
            "offset from the line; the template comes off before you cut.")
    FIELDS = [("App::PropertyLength", "FinishAllowance", "Cut", "Cut this far outside the line (file / sand after)",
               0.5)]

    def template(self, obj, stock, p):
        v = self.view(obj)
        if not v.tool:
            return JigResult(warnings=["%s: choose a tool first." % v.label])
        # straightedge edge = finish line moved into the part by (offset - allowance): the blade's keeper side
        # runs FinishAllowance outside the line
        return JigResult.of(JO.straightedge_template(stock, v.model, v.direction, p,
                                                     v.tool["offset"] - v.num("FinishAllowance")))

    def describe(self, v):
        return ["CUT straight edges along the clamped straightedge, %.1f mm outside the line - lift the printed "
                "template off first, plastic and a grinder / blade don't mix" % v.num("FinishAllowance")]

    def warnings(self, v):
        return [TL.offset_warning(v.tool)] if v.tool and v.tool["offset"] <= 0 else []


class BlankTemplate(TemplateOp):
    KIND = "Blank template"
    FAMILIES = ("blank",)
    TOOL_KINDS = ("Straightedge tool",)
    ICON = "OpBlank.svg"
    HELP = ("Cut the blank (the job's stock) out of a bigger sheet or plate: a printed corner template hooks over a "
            "square factory corner of the sheet, and its two far edges set the straightedge for the two cuts (or "
            "are the lines to scribe, with no tool chosen). Always the first step.")
    FIELDS = [("App::PropertyLength", "FinishAllowance", "Cut", "Cut this far outside the blank's size", 0.5)]

    def removed(self, v):
        return Part.Shape()

    def template(self, obj, stock, p):
        v = self.view(obj)
        off = v.tool["offset"] if v.tool else 0.0
        # the straightedge sits `offset` inside the cut line; the cut runs FinishAllowance outside the blank
        off = max(0.0, off - v.num("FinishAllowance")) if off > 0 else 0.0
        return JigResult.of(JB.blank_template(stock, v.direction, p, off, units=v.units))

    def describe(self, v):
        cl = getattr(v.obj.Stock, "CutList", "") or "the stock size"
        t = v.tool
        return ["BLANK %s - hook the template on a square factory corner, %s" % (
            cl, "set the straightedge to its far edges and cut" if t and t["offset"] > 0 else
            "scribe along its far edges and cut just outside the lines")]

    def warnings(self, v):
        w = []
        if v.tool and v.tool["offset"] <= 0:
            w.append(TL.offset_warning(v.tool) + " (Or choose no tool here and scribe the blank's lines instead.)")
        if not str(getattr(v.obj.Stock, "StockType", "")).startswith(("Standard", "Bounding", "Custom")) and \
                str(getattr(v.obj.Stock, "StockType", "")) not in ("Existing solid", STK.PICKED):
            w.append("A blank template is for stock you cut from a bigger sheet - set the stock to a sheet / plate "
                     "size or Bounding box first (or, for a plate you have, Modify: Extra metal now at two sides).")
        st = v.obj.Stock
        if str(getattr(st, "StockType", "")).startswith("Standard") and getattr(st, "Profile", "") != \
                "Plate / sheet" and any(isinstance(getattr(o, "Proxy", None), Cutoff) and o.Active
                                        for o in tree.operations(tree.find_job(v.obj))):
            w.append("A blank template on bar stock only marks where to saw the blank off the long bar - the Cut to "
                     "length jig sets the real length (a tape measure does this job too).")
        return w


class Cutoff(TemplateOp):
    KIND = "Cut-off"
    LABEL = "Cut to length"
    FAMILIES = ("cutoff",)
    TOOL_KINDS = ("Saw",)
    ICON = "OpSaw.svg"
    REMOVAL = "ends"
    HELP = ("Cut bar stock to length: a sleeve the bar slides into, with a slot at each end of the part. Scribe along "
            "each slot's inner wall (the finished ends - both from one jig, so the length is right), saw with the "
            "blade against the outer wall, file down to the lines.")
    FIELDS = [("App::PropertyLength", "EndAllowance", "Cut", "Leave this much to file / face the ends", 0.5)]

    @staticmethod
    def bar_axis(obj):
        """The axis the bar runs along: where the stock sticks out past the part most."""
        try:
            sb, mb = _tbb(obj.Stock.Shape), _tbb(part_shape(obj.Model))
        except Exception:
            return None
        extra, ax = max((sb.XLength - mb.XLength, 0), (sb.YLength - mb.YLength, 1), (sb.ZLength - mb.ZLength, 2))
        return App.Vector(*[1.0 if i == ax else 0.0 for i in range(3)]) if extra >= 0.1 else None

    def direction(self, obj):
        """Always across the bar, whatever Direction says (a bar standing on end has no 'top' to saw from)."""
        D = Operation.direction(self, obj)
        ax = self.bar_axis(obj)
        if ax is not None and abs(G.unit(D).dot(ax)) > 0.9:
            return App.Vector(0, 0, 1) if abs(ax.z) < 0.9 else App.Vector(0, 1, 0)
        return D

    def fix_direction(self, obj):
        """Set Direction across the bar if it looks down the bar. Returns True if it changed."""
        ax = self.bar_axis(obj)
        if ax is None or abs(G.unit(Operation.direction(self, obj)).dot(ax)) < 0.9:
            return False
        obj.Direction = "+Z (Top)" if abs(ax.z) < 0.9 else "+Y (Back)"
        return True

    def template(self, obj, stock, p):
        v = self.view(obj)
        kerf = v.tool["kerf"] if v.tool else 1.0
        st = v.obj.Stock
        res = JCO.length_block(stock, v.model, v.direction, p, kerf, v.num("EndAllowance"), one_end=STK.is_rework(st))
        if STK.is_rework(st):        # a part you have: the extra is said in the Stock panel, not a bar allowance
            res = (res[0], [w.replace("or give the stock some Length allowance if you're cutting it from a longer bar.",
                                      "or, if the part you have has extra metal now, say how much in the Stock panel "
                                      "(Extra metal now at the ...).") for w in res[1]]) + tuple(res[2:])
        return JigResult.of(res)

    def ends(self, v):
        """(slots, short ends) along the bar - the old slotted sleeve's plan (used for very long parts)."""
        kerf = v.tool["kerf"] if v.tool else 1.0
        return JCO.ends_of(v.stock, v.model, v.direction, kerf, v.num("EndAllowance"))

    def how_to(self, v):
        """What to do at each end, in words that match the jig."""
        try:
            plan = JCO.block_plan(v.stock, v.model, v.direction, one_end=STK.is_rework(v.obj.Stock))
        except Exception:
            plan = None
        if plan is None:
            return "file the ends square - there's no extra to cut off"
        F, L, extra, plug, stick = plan
        if L + plug + 3.6 > JCO.MAX_BLOCK:
            found, short = self.ends(v)
            return ("slide the bar in to the end stop and clamp sleeve and bar together. Scribe round the bar along "
                    "each slot's inner wall (carry the line under with a square), then "
                    + JCO.how_to(found, short, v.num("EndAllowance")))
        if plug == 0.0:
            return ("clamp the length block in the vise by its sides, jaws below the top face; "
                    + JCO.finished_end_text(stick))
        return ("clamp the length block in the vise by its sides, jaws below the top face. 1st end in socket 1 (one "
                "dot), rough end down to the bottom: %s. 2nd end in socket 2 (two dots), filed end down: %s"
                % (JCO.end_text(stick, "first"), JCO.end_text(stick, "second")))

    def describe(self, v):
        try:
            plan = JCO.block_plan(v.stock, v.model, v.direction, one_end=STK.is_rework(v.obj.Stock))
        except Exception:
            plan = None
        if plan is not None and plan[3] == 0.0:
            return ["LENGTH BLOCK: finished end down in the socket, %.1f mm off the other end - cut flush with the top "
                    "face, file flush on the spacer" % plan[2]]
        return ["LENGTH BLOCK: 1st end in socket 1, 2nd end in socket 2 - cut flush with the top face, file flush "
                "on the spacer"]


def outer_slab(v):
    """For faces on the part's outside (cutting the bar to size): everything of the stock beyond those faces'
    planes, across the whole stock - corners included, the way you file / saw an end square across the bar.
    None when a face isn't on the outside (then it's a step, pocket or slot)."""
    try:
        model, stock = v.model, v.stock
        mb, sb = _tbb(model), _tbb(stock)
        out = None
        for name in v.faces:
            f = FACES.face_by_name(model, name)
            if f is None or "Plane" not in f.Surface.__class__.__name__:
                return None
            u0, u1, w0, w1 = f.ParameterRange
            n = f.normalAt(0.5 * (u0 + u1), 0.5 * (w0 + w1))
            ax = max(range(3), key=lambda i: abs((n.x, n.y, n.z)[i]))
            sg = 1 if (n.x, n.y, n.z)[ax] > 0 else -1
            if abs((n.x, n.y, n.z)[ax]) < 0.999:
                return None
            pos = ((_tbb(f).XMax, _tbb(f).YMax, _tbb(f).ZMax) if sg > 0 else
                   (_tbb(f).XMin, _tbb(f).YMin, _tbb(f).ZMin))[ax]
            edge = ((mb.XMax, mb.YMax, mb.ZMax) if sg > 0 else (mb.XMin, mb.YMin, mb.ZMin))[ax]
            if abs(pos - edge) > 0.01:
                return None                    # not the outside of the part
            lo = [sb.XMin - 1, sb.YMin - 1, sb.ZMin - 1]
            hi = [sb.XMax + 1, sb.YMax + 1, sb.ZMax + 1]
            if sg > 0:
                lo[ax] = pos
            else:
                hi[ax] = pos
            if hi[ax] - lo[ax] < 1e-6:
                continue
            box = Part.makeBox(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2], App.Vector(*lo))
            piece = stock.common(box)
            out = piece if out is None else out.fuse(piece)
        return out if out is not None and out.Volume > 1e-6 else None
    except Exception:
        return None


def _finish(v):
    return str(getattr(v.obj, "Finish", "") or JSAW.SAW_FILE)


class SawCut(TemplateOp):
    KIND = "Saw cut"
    FAMILIES = ("saw",)
    TOOL_KINDS = ("Saw",)
    ICON = "OpSawCut.svg"
    REMOVAL = "pockets"
    HELP = ("Hacksaw away a step, shoulder or rebate with printed saw blocks - one block per cut: the part drops in, "
            "you saw flush along the block's top. Pick the faces of the part to cut along "
            "(for a step: its wall AND its floor) - each cut comes from the side with the shortest cut. With no "
            "faces chosen it makes a fence for every flat face that runs straight down from Direction.")
    FIELDS = [("App::PropertyLength", "FinishAllowance", "Cut", "Leave this much outside the line to file", 0.5),
              ("App::PropertyEnumeration", "Finish", "Cut",
               "How each face is finished. Saw then file flush: sawn, then filed down to the line on the block's "
               "spacer (exact). Saw only: the cut lands on the line and stays as sawn (rough). File only: no saw - "
               "filed flush with the block's top (slow when there's much to take off). Under %.0f mm to take off "
               "is filed either way." % JSAW.FILE_UNDER, JSAW.FINISHES)]
    FACES_HELP = ("Cutting along: %s.\nFor a step, pick both its wall and its floor.",
                  "None chosen: every straight cut from the Direction side. Click the faces to cut along on the part.")

    def faces(self, v):
        """The faces to saw along: the ones picked, or - none picked - every flat face of the part with waste in
        front of it (a step's wall AND floor), so what's said, modelled and printed always agree."""
        if v.faces:
            return list(v.faces)
        try:
            return JSAW.waste_faces(v.stock, v.model)
        except Exception:
            return []

    def plan(self, obj):
        v = self.view(obj)
        fs = self.faces(v) if v.ready else []
        if not fs:
            return [], []
        return JSAW.saw_plan(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=_finish(v))

    def removed(self, v):
        fs = self.faces(v)
        if not fs:
            return Part.Shape()
        slab = outer_slab(v)       # sawing the bar to size: square across the whole bar
        if slab is not None:
            return slab
        try:
            return JSAW.saw_removal(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=_finish(v))
        except Exception:
            return Part.Shape()

    def template(self, obj, stock, p):
        v = self.view(obj)
        kerf = v.tool["kerf"] if v.tool else 1.0
        fs = self.faces(v)
        res = None
        try:
            res = JSAW.saw_blocks(stock, v.model, v.direction, p, v.num("FinishAllowance"), fs,
                                  finish=_finish(v))
        except Exception:
            res = None
        if res is not None:
            return JigResult.of(res)
        return JigResult.of(JSAW.saw_fences(stock, v.model, v.direction, p, kerf, v.num("FinishAllowance"),
                                            faces=fs or None))

    def describe(self, v):
        fs = self.faces(v)
        if fs:
            try:
                plan, _ = JSAW.saw_plan(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=_finish(v))
            except Exception:
                return []
            only = " - left as sawn (Saw only: no filing)" if _finish(v) == JSAW.SAW_ONLY else ""
            return ["SAW in block %d from the %s, flush along its top%s%s - %s (%s)"
                    % (i + 1, side_name(D), (", %.1f mm deep to the posts" % depth)
                       if JSAW.cut_stop(v.stock, D, depth) is not None else ", right through", only,
                       describe_face(v.model, nm), nm)
                    for i, (nm, f, n, D, depth) in enumerate(plan)] + [
                "FILE in block %d flush with its top - %s (%s)" % (len(plan) + i + 1, describe_face(v.model, nm), nm)
                for i, (nm, f, n, D, depth) in enumerate(JSAW.file_plan(v.stock, v.model, fs, prefer=G.unit(
                    v.direction), finish=_finish(v)))] or ["(none of the chosen faces can be sawn)"]
        return ["(nothing to saw - no face of the part has metal to come off in front of it)"]

    def warnings(self, v):
        fs = self.faces(v)
        if not fs:
            return []
        try:
            out = list(JSAW.saw_plan(v.stock, v.model, fs, prefer=G.unit(v.direction), finish=_finish(v))[1])
        except Exception as ex:
            return ["Could not plan the saw cuts: %s" % ex]
        if not v.faces:
            out.append("No faces picked, so it saws along every face with metal to come off in front of it: %s. "
                       "Pick faces (Ctrl+click in 3D, Use faces selected) to choose." % ", ".join(
                           "%s (%s)" % (nm, describe_face(v.model, nm)) for nm in fs))
        # sawing the bar to size takes the whole slab past the face: nothing there stays held on (what's past the
        # next side is that side's to cut - or skipped)
        if not any("too thin to saw" in w for w in out) and outer_slab(v) is None:
            left, missing = JSAW.unfreed(v.stock, v.model, fs, prefer=G.unit(v.direction))
            if left and missing and set(missing) <= _filed_later(v):
                left = []                       # the floor is the filing step's (saw the walls, file the floor)
            if left:
                vol = sum(w.Volume for w in left)
                if missing:
                    out.append("These cuts don't free the waste (%.0f mm3 stays held on): it's still joined to the "
                               "part along %s. Pick %s too - a step needs its wall AND its floor cut."
                               % (vol, ", ".join("%s (%s)" % (nm, describe_face(v.model, nm)) for nm in missing),
                                  "that face" if len(missing) == 1 else "those faces"))
                else:
                    out.append("These cuts don't free the waste (%.0f mm3 stays held on) - no saw cut can reach "
                               "what holds it. File, chain-drill or Dremel the rest." % vol)
        return out


def _ops_before(v):
    try:
        ops = list(tree.operations(v.job))
        return ops[:ops.index(v.obj)] if v.obj in ops else []
    except Exception:
        return []


def _covers(o, h, kinds):
    """Does operation o (one of these kinds, active) work on hole h?"""
    try:
        if not getattr(o, "Active", True) or not isinstance(o.Proxy, kinds):
            return False
        ov = o.Proxy.view(o)
        return any(x[0].key == h.key for x in o.Proxy.select(ov))
    except Exception:
        return False


def _guided_after(v, h):
    """The first later operation that drills / taps / reams this hole through a guide, or None."""
    try:
        ops = list(tree.operations(v.job))
        after = ops[ops.index(v.obj) + 1:] if v.obj in ops else []
    except Exception:
        return None
    return next((o for o in after if _covers(o, h, (Drill, Tap, Ream))), None)


def _drilled_before(v, h):
    """Is the hole under a counterbore drilled (or tapped, reamed) by an earlier operation?"""
    return any(_covers(o, h, (Drill, Tap, Ream)) for o in _ops_before(v))


def _cbored_before(v, h):
    """Is the counterbore / pocket over this hole made by an earlier operation (so a tap only threads below it)?"""
    return any(_covers(o, h, (Counterbore, MillBushing)) for o in _ops_before(v))


def _skip_small_waste(v, steps):
    """Round the whole outline: no chain holes in a piece of waste a file takes off in a minute or two (a chamfered
    or rounded corner, up to FILE_ONLY_MM3 - the same rule the planner uses). They were drilled into a 10 mm
    corner the straightedge / filing cuts anyway, where the guide had no plastic to steer them."""
    if not steps:
        return steps
    try:
        from ..plan.features import FILE_ONLY_MM3
        waste = [x for x in v.stock.cut(H.fill_holes(v.model)).Solids if x.Volume > 1e-3]
        small = [x for x in waste if x.Volume <= 1.02 * FILE_ONLY_MM3]
        if not small:
            return steps
        keep = []
        for st in steps:
            d = G.unit(st.direction)
            c = st.entry - d * (0.5 * st.depth)
            if not any(x.isInside(c, 1e-6, True) for x in small):
                keep.append(st)
        return keep
    except Exception:
        return steps


def _in_drilled(v, st):
    """Is this chain hole (nearly) all inside a hole an earlier operation drilled (a slot's round end)? Drilled
    holes aren't taken off the in-process stock, so the chain would drill it again."""
    try:
        ops = list(tree.operations(v.job))
        before = ops[:ops.index(v.obj)] if v.obj in ops else []
        cut = [o.Shape for o in before
               if getattr(o, "Active", True) and isinstance(o.Proxy, (Drill, Tap, Ream))
               and o.Shape is not None and not o.Shape.isNull()]
        if not cut:
            return False
        d = G.unit(st.direction)
        u = d.cross(App.Vector(1, 0, 0)) if abs(d.x) < 0.9 else d.cross(App.Vector(0, 1, 0))
        u = G.unit(u)
        w = d.cross(u)
        c = st.entry - d * (0.5 * st.depth)
        r = 0.35 * st.drill_d
        pts = [c] + [c + (u * math.cos(a) + w * math.sin(a)) * r for a in [k * math.pi / 4 for k in range(8)]]
        inside = sum(1 for q in pts if any(sh.isInside(q, 1e-6, True) for sh in cut))
        return inside >= 7
    except Exception:
        return False


def _solid_round(stock, h):
    """Is there still metal all round this slot end's circle (the slot not cut yet when it's drilled)?"""
    try:
        r = h.radius
        u = h.axis.cross(App.Vector(1, 0, 0)) if abs(h.axis.x) < 0.9 else h.axis.cross(App.Vector(0, 1, 0))
        u = G.unit(u)
        w = h.axis.cross(u)
        t = 0.5 * (h.t0 + h.t1)
        pts = [h.center + h.axis * t + (u * math.cos(a) + w * math.sin(a)) * (r + 0.5)
               for a in [2 * math.pi * k / 12.0 for k in range(12)]]
        return all(stock.isInside(q, 1e-6, True) for q in pts)
    except Exception:
        return False


def _filed_later(v):
    """The faces a later Filing guide operation in the same job files down: a saw cut's floor left for it is
    planned, not forgotten."""
    try:
        ops = list(tree.operations(v.job))
        me = ops.index(v.obj)
        return {f for o in ops[me + 1:] if isinstance(o.Proxy, FileGuide) for f in (o.Faces or [])}
    except Exception:
        return set()


class SanderRadius(TemplateOp):
    KIND = "Sander radius"
    FAMILIES = ("sander",)
    TOOL_KINDS = ("Sander",)
    ICON = "OpSander.svg"
    HELP = ("Perfect round ends: the part pivots on a pin through its hole against the disc sander. A printed gauge "
            "sets the pivot at the right distance.")

    def removed(self, v):
        return JS.sanded_away(v.stock, v.model, v.direction)

    def template(self, obj, stock, p):
        v = self.view(obj)
        bb = _tbb(stock)
        return JigResult.of(JS.sander_pivots(v.model, v.direction, p, App.Vector(bb.XMax + 20, bb.YMin, bb.ZMin)))

    def describe(self, v):
        u = v.units
        fmt = (lambda q: '(%.3f, %.3f, %.3f) in' % (q.x / 25.4, q.y / 25.4, q.z / 25.4)) if u == "inch" else \
            (lambda q: "(%.2f, %.2f, %.2f) mm" % (q.x, q.y, q.z))
        return ["SAND R%.2f round end%s" % (R, (" - pivots on the hole at %s" % fmt(G.vec(h.center))) if h
                                              else " (no pivot hole!)")
                for R, h in JS.radius_arcs(v.model, v.direction)]


KINDS = [BlankTemplate, Drill, ChainDrill, Tap, Ream, Countersink, Counterbore, MillBushing, Punch, Cutoff, SawCut,
         DremelProfile, DremelPocket, Straightedge, FileGuide, SanderRadius]
BY_KIND = {k.KIND: k for k in KINDS}
