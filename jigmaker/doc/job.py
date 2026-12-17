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
    return job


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
