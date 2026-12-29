"""Shared plumbing for Jig Maker's document objects: declaring properties, links to the part, proxies."""
import FreeCAD as App
import Part

from .. import errors as ERR
from .. import log

PART_LINK = "App::PropertyLinkGlobal"


def add(obj, typ, name, group, tip, value=None, enum=None, readonly=False, hidden=False):
    """Add a property if it isn't there yet. For an enumeration already there, new choices are merged in
    (only when the new list contains the old one - a list that depends on other settings is left alone)."""
    if not hasattr(obj, name):
        obj.addProperty(typ, name, group, tip)
        if enum is not None:
            setattr(obj, name, list(enum))
        if value is not None:
            setattr(obj, name, value)
    elif enum is not None:
        try:
            have = list(obj.getEnumerationsOfProperty(name) or [])
        except Exception:
            have = None
        if have is not None and have != list(enum) and set(have) <= set(enum):
            cur = getattr(obj, name)
            try:
                setattr(obj, name, list(enum))
                if cur in enum:
                    setattr(obj, name, cur)
            except Exception:
                pass
    if readonly or hidden:
        try:
            obj.setEditorMode(name, 2 if hidden else 1)
        except Exception:
            pass


def add_all(obj, specs):
    """specs: [(type, name, group, tooltip, default)] - default may be a list for an enumeration."""
    for typ, name, group, tip, default in specs:
        if typ == "App::PropertyEnumeration":
            add(obj, typ, name, group, tip, enum=default)
        else:
            add(obj, typ, name, group, tip, default)


def num(v):
    """A Length / Angle / Quantity property (or a plain number) as a float."""
    return float(getattr(v, "Value", v))


def part_root(obj):
    """The object to link to for a part: a PartDesign feature (Pad, Pocket...) is replaced by its Body, whose
    shape is the finished part (linking a feature from outside its Body is out of scope for FreeCAD)."""
    cur = obj
    for _ in range(10):
        if cur is None:
            return None
        body = None
        try:
            g = cur.getParentGeoFeatureGroup()
            if g is not None and getattr(g, "TypeId", "") == "PartDesign::Body":
                body = g
        except Exception:
            pass
        if body is None:
            for q in getattr(cur, "InList", []) or []:
                if getattr(q, "TypeId", "") == "PartDesign::Body" and cur in (getattr(q, "Group", []) or []):
                    body = q
                    break
        if body is None or body is cur:
            return cur
        cur = body
    return cur


def placed(shape):
    """A shape whose position is in its geometry, not in its own Placement. FreeCAD throws away the shape's
    Placement when a shape is set during a recompute (the object's Placement wins), so a jig built in a turned
    working frame and moved back by its Placement would be shown turned and beside the bar. Wrapping it in a
    compound keeps the move inside, where FreeCAD leaves it alone."""
    try:
        if shape is None or shape.isNull():
            return shape
        pl = shape.Placement
        if pl.Base.Length < 1e-9 and abs(pl.Rotation.Angle) < 1e-12:
            return shape
        return Part.makeCompound([shape])
    except Exception:
        return shape


def set_shape(obj, shape):
    """obj.Shape = shape, exactly where the shape is (see placed) - the only way Jig Maker sets a shape."""
    obj.Shape = placed(shape)


def global_placement(obj):
    """Where the object sits in the 3D view, containers included. FreeCAD 26.3 deprecates
    obj.getGlobalPlacement() (gone in 27.2) for GeoFeature.getGlobalPlacementOf(obj, root, "path.to.obj.");
    older FreeCADs only have the first."""
    fn = getattr(getattr(App, "GeoFeature", None), "getGlobalPlacementOf", None)
    if fn is not None:
        chain, root = [], obj
        for _ in range(64):
            par = root.getParentGeoFeatureGroup() if hasattr(root, "getParentGeoFeatureGroup") else None
            if par is None:
                break
            chain.insert(0, root.Name)
            root = par
        try:
            return fn(obj, root, ".".join(chain) + "." if chain else "")
        except Exception:
            pass
    return obj.getGlobalPlacement()


def part_shape(model):
    """The part's shape where you see it in the 3D view. obj.Shape is in the object's own container's
    coordinates; a part inside an App::Part / a Link / a moved group is shown moved by the container too, and
    the jigs (outside it) must line up with what you see."""
    s = model.Shape
    try:
        gpl = global_placement(model)
        extra = gpl.multiply(model.Placement.inverse())         # what the containers add
        if extra.Base.Length > 1e-9 or abs(extra.Rotation.Angle) > 1e-12:
            s = s.copy()
            s.Placement = extra.multiply(s.Placement)
    except Exception:
        pass
    return s


def add_part_link(obj, name, group, tip):
    if not hasattr(obj, name):
        obj.addProperty(PART_LINK, name, group, tip)
        return
    val = getattr(obj, name)
    root = part_root(val) if val is not None else None
    if root is not val:
        try:
            setattr(obj, name, root)
        except Exception:
            pass


def match_face(shape, face):
    """Name ('FaceN') of the face of shape that is face (by topology, else by geometry - picks that land
    on a feature inside a Body)."""
    for i, f in enumerate(shape.Faces):
        try:
            if f.isSame(face):
                return "Face%d" % (i + 1)
        except Exception:
            break
    try:
        c0, a0 = face.CenterOfMass, face.Area
    except Exception:
        return None
    best = None
    for i, f in enumerate(shape.Faces):
        try:
            if abs(f.Area - a0) < 1e-6 * max(1.0, a0) + 1e-6 and (f.CenterOfMass - c0).Length < 1e-4:
                if best is not None:
                    return None          # ambiguous
                best = "Face%d" % (i + 1)
        except Exception:
            continue
    return best


def lock_placement(obj):
    """Jig Maker's shapes (stock, operation previews, jigs, simulation) are worked out from the part, in place:
    moving one by hand can't line it up (the next recompute puts it back where the part says), so the Placement
    setting is hidden from the property editor."""
    if hasattr(obj, "Placement"):
        try:
            obj.setEditorMode("Placement", 2)
        except Exception:
            pass


class Proxy(object):
    """Base of every Jig Maker FeaturePython proxy: nothing pickled (everything lives in properties),
    properties (re)declared by setup() on creation and on reopening, and recompute errors logged."""

    def __init__(self, obj):
        obj.Proxy = self
        self.setup(obj)
        lock_placement(obj)

    def setup(self, obj):
        pass

    def onDocumentRestored(self, obj):
        self.setup(obj)
        lock_placement(obj)

    def dumps(self):
        return None

    def loads(self, state):
        return None

    __getstate__ = dumps

    def __setstate__(self, state):
        return None

    def execute(self, obj):
        try:
            self.run(obj)
        except Exception as ex:
            log.record("recompute of %s" % getattr(obj, "Label", "?"), ex)
            if hasattr(obj, "Warnings"):
                try:
                    obj.Warnings = list(obj.Warnings) + ["Recompute failed (%s): %s" % (ERR.crash_code(ex), ex)]
                except Exception:
                    pass
            raise

    def run(self, obj):
        pass


def view_provider(obj, cls_name):
    if App.GuiUp:
        from ..gui import viewproviders as V
        getattr(V, cls_name)(obj.ViewObject)
