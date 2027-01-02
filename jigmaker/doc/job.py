"""The Job: the part, its stock, the program and the jigs - like a CAM job."""
import FreeCAD as App
import Part

from ..shop import drills, materials, settings
from ..shop import units as U
from . import props as P
from . import stock as STK
from . import tree


MODES = ["Manufacture", "Modify"]


def is_modify(job):
    return str(getattr(job, "Mode", "Manufacture")) == "Modify"


class Job(P.Proxy):
    ROLE = "job"

    def setup(self, obj):
        fresh = not hasattr(obj, "Material")
        P.add_part_link(obj, "Model", "Job", "Finished part to make")
        P.add(obj, "App::PropertyLink", "Stock", "Job", "Stock object")
        P.add(obj, "App::PropertyEnumeration", "Mode", "Job",
              "Manufacture: make the part from stock. Modify: change a part you already have - only what you "
              "changed is cut", enum=MODES)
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


def make(model, doc=None, mode="Manufacture", changes=()):
    """A new job: the part and its stock only. Nothing is programmed and no jigs are made until you add
    operations (or press Add suggested operations) and Generate jigs.
    mode="Modify": changing a part you already have - the stock is the part as it is now, worked out from the
    changes picked on the finished part (face names: each pick grows to its whole feature), and a red preview
    shows what comes off."""
    doc = doc or App.ActiveDocument
    job = doc.addObject("App::DocumentObjectGroupPython", "JigJob")
    Job(job)
    P.view_provider(job, "VPJob")
    model = P.part_root(model)
    job.Label = ("Modify " if mode == "Modify" else "Jigs for ") + U.readable_name(model.Label)
    job.Mode = mode
    job.Model = model
    job.Stock = _new_stock(job)
    job.Group = [job.Stock]
    if mode == "Modify":
        job.Stock.StockType = STK.PICKED
        set_changes(job, changes)
        job.Group = [job.Stock, _new_preview(job)]
    else:
        default_stock(job)
    return job


def set_changes(job, face_names, add=False):
    """Pick these faces (each grown to its whole feature) as the changes; add=True keeps the earlier picks."""
    from ..geom import changes as CH
    part = P.part_shape(job.Model)
    names = list(STK.picked_names(job.Stock)[0]) if add else []
    for n in face_names or ():
        try:
            names += CH.expand_pick(part, n)
        except Exception:
            names.append(n)
    job.Stock.ChangedFaces = CH.sigs_for(part, list(dict.fromkeys(names)))
    job.Stock.touch()
    return names


def unpick(job, face_names):
    """Drop the features these faces belong to from the changes."""
    from ..geom import changes as CH
    part = P.part_shape(job.Model)
    names, _ = STK.picked_names(job.Stock)
    drop = set()
    for n in face_names or ():
        drop.update(CH.expand_pick(part, n))
        drop.add(n)
    job.Stock.ChangedFaces = CH.sigs_for(part, [n for n in names if n not in drop])
    job.Stock.touch()


def set_longer(job, side, mm):
    """The part you have is mm longer at side ('+X (Right)'...) than the finished part - an end to saw off. 0 drops
    it."""
    keep = [e for e in (job.Stock.LongerNow or []) if not e.startswith(side + "|")]
    if mm and mm > 0:
        keep.append("%s|%g" % (side, mm))
    job.Stock.LongerNow = keep
    job.Stock.touch()


class Preview(P.Proxy):
    """Modify jobs: what comes off (the part as it is now minus the finished part), shown red on the part. Shown
    only - clicks go through it."""
    ROLE = "preview"

    def setup(self, obj):
        P.add(obj, "App::PropertyLink", "Stock", "Preview", "The job's stock (the part as it is now)")
        P.add_part_link(obj, "Model", "Preview", "The finished part")

    def run(self, obj):
        st, m = obj.Stock, obj.Model
        if st is None or m is None or st.Shape.isNull():
            obj.Shape = Part.Shape()
            return
        try:
            cut = st.Shape.cut(P.part_shape(m))
            sol = [x for x in cut.Solids if x.Volume > 1e-3]
            obj.Shape = Part.makeCompound(sol) if sol else Part.Shape()
        except Exception:
            obj.Shape = Part.Shape()


def _new_preview(job):
    pv = job.Document.addObject("Part::FeaturePython", "WhatComesOff")
    Preview(pv)
    pv.Label = "What comes off"
    pv.Stock, pv.Model = job.Stock, job.Model
    P.view_provider(pv, "VPPreview")
    return pv


def preview(job):
    return next((o for o in getattr(job, "Group", []) if tree.role(o) == "preview"), None)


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
        # (round tube too: a part with a bore down its axis - a sleeve, a slotted tube - comes from tube, its hollow
        # checked clear of the part; it used to get solid bar and every slot or window in its wall planned wrong)
        for prof in BAR_PROFILES + ("Round tube", "Square tube", "Rectangular tube", "Plate / sheet"):
            if prof == "Plate / sheet" and best is not None:
                break
            for k, cat in enumerate(cats):
                fit = GS.auto_size(shape, cat, prof)
                if fit is None:
                    continue
                w, h = C.cross_section(prof, fit[1])
                if prof == "Round tube":
                    t_ = float(fit[1][1])
                    area = 3.1416 * (w * w - (w - 2 * t_) ** 2) / 4
                elif prof in ("Square tube", "Rectangular tube"):
                    t_ = float(fit[1][-1])
                    area = w * h - (w - 2 * t_) * (h - 2 * t_)
                else:
                    area = 3.1416 * w * w / 4 if prof == "Round bar" else w * h
                key = (round(area, 1), k)             # least waste; a tie goes to your own units
                if best is None or key < best[0]:
                    best = (key, prof, cat)
        # a tube no catalog tube fits (an odd size): a tube of its own size, typed in - solid bar round it would
        # need its bore made, and no jig makes that
        try:
            from ..geom import tubeslot as TS
            ta = TS.tube_axis(shape)
        except Exception:
            ta = None
        try:
            bx = TS.box_tube(shape) if ta is None else None
        except Exception:
            bx = None
        if bx is not None and (best is None or best[1] not in ("Square tube", "Rectangular tube")):
            st.StockType = "Custom shape (dimensions)"
            st.CustomProfile = "Rectangular tube"
            st.CustomWidth, st.CustomHeight = bx["W"], bx["H"]
            st.CustomThickness = bx["t"]
            try:
                st.BarAxis = "XYZ"[bx["i"]]
            except Exception:
                pass
            return
        if ta is not None and (best is None or best[1] != "Round tube"):
            r_out, r_in = ta[2], ta[3]
            st.StockType = "Custom shape (dimensions)"
            st.CustomProfile = "Round tube"
            st.CustomDiameter = 2 * r_out
            st.CustomThickness = r_out - r_in
            return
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
            if is_modify(job):
                st.StockType = STK.PICKED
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
