"""The Job: the part, its stock, the program and the jigs - like a CAM job."""
import FreeCAD as App

from ..shop import drills, materials, settings
from ..shop import units as U
from . import props as P
from . import stock as STK
from . import tree


class Job(P.Proxy):
    ROLE = "job"

    def setup(self, obj):
        fresh = not hasattr(obj, "Material")
        P.add_part_link(obj, "Model", "Job", "Finished part to make")
        P.add(obj, "App::PropertyLink", "Stock", "Job", "Stock object")
        P.add(obj, "App::PropertyString", "Notes", "Job", "Notes printed on the setup sheet", "")
        P.add(obj, "App::PropertyEnumeration", "Material", "Shop", "Stock material (sets drill speeds and tips)",
              enum=materials.NAMES)
        P.add(obj, "App::PropertyEnumeration", "DrillSet", "Shop", "The drills you own - holes snap to these",
              enum=drills.SET_NAMES)
        P.add(obj, "App::PropertyEnumeration", "DrillMatch", "Shop",
              "Nearest drill, or always the next larger (clearance holes) / next smaller (to ream or tap)",
              enum=drills.MATCH_MODES)
        P.add(obj, "App::PropertyEnumeration", "SheetUnits", "Shop", "Units on the setup sheet", enum=["mm", "inch"])
        P.add(obj, "App::PropertyBool", "DepthStops", "Extras",
              "Post process also makes a depth-stop collar + setting gauge for every blind hole", True)
        P.add(obj, "App::PropertyBool", "FitCoupon", "Extras",
              "Post process also makes a small fit-test piece with one guide hole per drill", True)
        if fresh:
            s = settings.get_all()
            for k, v in (("Material", s["Material"]), ("DrillSet", s["DrillSet"]), ("DrillMatch", s["DrillMatch"]),
                         ("SheetUnits", s["Units"])):
                try:
                    setattr(obj, k, v)
                except Exception:
                    pass

    def onChanged(self, obj, prop):
        if prop in ("DrillSet", "DrillMatch") and hasattr(obj, "Group"):
            for o in tree.operations(obj) + tree.jigs(obj):
                o.touch()
        elif prop == "Group" and hasattr(obj, "Group"):
            # an operation added, deleted from the tree or dragged to a new place: the others read each other
            try:
                if "Restore" in (getattr(obj, "State", None) or []) or getattr(obj.Document, "Restoring", False):
                    return
                ops = tree.operations(obj)
                key = [(o.Name, type(getattr(o, "Proxy", None))) for o in ops]
                seen = getattr(self, "_ops_seen", None)
                if key != seen:
                    self._ops_seen = key
                    from . import operations as OPS
                    old = seen or []
                    kept = [k for k in key if k in old]
                    if seen is None or kept != [k for k in old if k in key]:
                        todo = ops                  # first look, or reordered: everything
                    else:                           # added / deleted: what reads those kinds
                        changed = [c for _, c in (set(key) ^ set(old)) if c is not None]
                        todo = {o.Name: o for c in changed for o in OPS.readers(obj, c)}.values()
                    for o in todo:
                        o.touch()
            except Exception:
                pass

    def onDocumentRestored(self, obj):
        self.setup(obj)
        try:
            heal(obj)
        except Exception:
            pass

    def execute(self, obj):
        pass


def make(model, doc=None):
    """A new job: the part and its stock only. Nothing is programmed and no jigs are made until you add
    operations (or press Add suggested operations) and Generate jigs."""
    doc = doc or App.ActiveDocument
    job = doc.addObject("App::DocumentObjectGroupPython", "JigJob")
    Job(job)
    P.view_provider(job, "VPJob")
    model = P.part_root(model)
    job.Label = "Jigs for " + U.readable_name(model.Label)
    job.Model = model
    job.Stock = _new_stock(job)
    job.Group = [job.Stock]
    default_stock(job)
    return job


BAR_PROFILES = ("Flat bar", "Square bar", "Round bar")


def default_stock(job):
    """Start from real stock: the standard bar the part fits in with the least metal to cut away (metric and inch
    catalogs both tried - a 10 x 40 mm part should come from 10 x 40 mm flat, not 1/2" x 2"), or plate if no bar
    is big enough - so the program has cut-to-size steps. Stays 'Part (holes filled)' only if nothing in the
    catalog fits. You can change it any time (double-click Stock)."""
    from ..geom import stock as GS
    from ..shop import catalog as C, settings
    st = job.Stock
    try:
        shape = P.part_shape(job.Model)
        mine = "Inch" if settings.get("Units") == "inch" else "Metric"
        cats = [mine] + [c for c in C.CATALOGS if c != mine]
        best = None
        for prof in BAR_PROFILES + ("Plate / sheet",):
            if prof == "Plate / sheet" and best is not None:
                break
            for k, cat in enumerate(cats):
                fit = GS.auto_size(shape, cat, prof)
                if fit is None:
                    continue
                w, h = C.cross_section(prof, fit[1])
                area = 3.1416 * w * w / 4 if prof == "Round bar" else w * h
                key = (round(area, 1), k)             # least waste; a tie goes to your own units
                if best is None or key < best[0]:
                    best = (key, prof, cat)
        if best is None:
            return
        st.StockType = "Standard stock (catalog)"
        st.Catalog = best[2]
        st.Profile = best[1]
        st.AutoSize = True
    except Exception:
        pass


def _new_stock(job):
    st = job.Document.addObject("Part::FeaturePython", "Stock")
    STK.Stock(st)
    st.Model = job.Model
    P.view_provider(st, "VPStock")
    return st


def heal(job):
    """Put back what FreeCAD may have dropped: the part link (a feature inside a Body -> the Body), the
    job's Stock (relinked, or a new one if it was deleted), and every object's part / stock links.
    Returns what was fixed."""
    fixed = []
    if job.Model is not None and P.part_root(job.Model) is not job.Model:
        job.Model = P.part_root(job.Model)
        fixed.append("part relinked to its Body")
    if job.Stock is None:
        st = next((o for o in job.Group if tree.role(o) == "stock"), None)
        if st is not None:
            job.Stock = st
            fixed.append("job's stock link")
        elif job.Model is not None:
            st = _new_stock(job)
            job.Stock = st
            job.Group = [st] + [o for o in job.Group if o is not st]
            try:
                st.recompute()
            except Exception:
                pass
            fixed.append("job had no Stock - added a new one; double-click it to choose the size")
    if job.Stock is not None and job.Model is not None and getattr(job.Stock, "Model", None) is not job.Model:
        job.Stock.Model = job.Model
        fixed.append("stock's part link")
    for o in job.Group:
        if o is job.Stock:
            continue
        for k, want in (("Model", job.Model), ("Stock", job.Stock)):
            if hasattr(o, k) and want is not None and getattr(o, k) is not want:
                try:
                    setattr(o, k, want)
                    fixed.append("%s.%s" % (o.Label, k))
                except Exception:
                    pass
    if fixed:
        for o in job.Group:
            try:
                o.touch()
            except Exception:
                pass
    return fixed


STK.Stock.ROLE = "stock"
