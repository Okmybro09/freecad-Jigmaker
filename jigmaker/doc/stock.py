"""The Stock object: the material you start from (like a CAM stock)."""
import Part

from ..geom import holes as H
from ..geom import stock as GS
from ..shop import catalog as C
from . import props as P
from .props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402

PICKED = "Part - picked changes"
TYPES = ["Part (holes filled)", "Part - some holes already made", "Standard stock (catalog)",
         "Custom shape (dimensions)", "Existing solid", "Bounding box", "Cylinder", PICKED]
REWORK = ("Part - some holes already made", "Existing solid", PICKED)       # you're modifying a part you have
MODIFY_TYPES = (PICKED, "Existing solid", "Part - some holes already made")     # what a Modify job can start from
MANUFACTURE_TYPES = tuple(t for t in TYPES if t not in (PICKED, "Part - some holes already made"))
CUT_FROM = ("Standard stock (catalog)", "Custom shape (dimensions)", "Bounding box", "Cylinder")
TIP = ("Standard stock: bar / plate / tube from a catalog of stock sizes.\n"
       "Custom shape: block / round / tube / angle (L) / channel (U) typed in by dimensions.\n"
       "Bounding box / Cylinder: a block or round bar round the part, with extra material where you want it.\n"
       "Part (holes filled): a blank already cut to the part's shape.\n"
       "Part - some holes already made: a part you already have; tick the holes it has (ExistingHoles).\n"
       "Existing solid: your own stock shape, or a part you are modifying (holes it has aren't drilled again).\n"
       "Part - picked changes: a part you are modifying - you pick what you changed on the finished part; the part "
       "as it is now is worked out from that.")


MISFIT = ("The finished part has metal the part you have hasn't (%.0f mm3 outside %s): the two must sit in the "
          "same place - copy the part, change the copy, don't move it - and the finished part can only have metal "
          "taken away (no bosses or added length).")


def misfit(stock):
    """A part you're modifying whose finished version doesn't fit inside it (moved copy, added metal)."""
    return "the finished part has metal the part you have hasn't" in str(getattr(stock, "FitWarning", "")).lower()


_OUT_CACHE = {}


def _sig(sh):
    # (the quick BoundBox wobbles with the display mesh: volume, area, face count - and the centre of mass, or the
    # same part somewhere else - moved, tilted, a second copy in the file - got the first one's part as it is now,
    # and its jig was built round a part that wasn't there)
    try:
        c = sh.CenterOfMass
        cc = (round(c.x, 3), round(c.y, 3), round(c.z, 3))
    except Exception:
        b = sh.BoundBox
        cc = (round(b.XMin + b.XMax, 2), round(b.YMin + b.YMax, 2), round(b.ZMin + b.ZMax, 2))
    return (round(sh.Volume, 2), round(sh.Area, 2), len(sh.Faces)) + cc


def _sticks_out(part, stock, rework=False):
    """GS.sticks_out, remembered for the same two shapes. rework: the finished part inside the part you have
    shares most of its faces - a boolean through hundreds of identical faces took a minute on a STEP part - so
    only the faces the change made are probed; the boolean (for the mm3) only when one really is outside."""
    try:
        key = (_sig(part), _sig(stock), rework)
    except Exception:
        return GS.sticks_out(part, stock)
    if key not in _OUT_CACHE:
        if len(_OUT_CACHE) > 64:
            _OUT_CACHE.clear()
        if rework and _inside_by_faces(part, stock):
            _OUT_CACHE[key] = 0.0
        else:
            _OUT_CACHE[key] = GS.sticks_out(part, stock)
    return _OUT_CACHE[key]


def _inside_by_faces(part, stock, tol=0.02):
    """Every face of the part is one of the stock's own (same area and centre) or lies in / on it."""
    try:
        pb, sb = part.BoundBox, stock.BoundBox
        if pb.XMin < sb.XMin - 0.5 or pb.YMin < sb.YMin - 0.5 or pb.ZMin < sb.ZMin - 0.5 or \
                pb.XMax > sb.XMax + 0.5 or pb.YMax > sb.YMax + 0.5 or pb.ZMax > sb.ZMax + 0.5:
            return False
        old = set()
        for g in stock.Faces:
            c = g.CenterOfMass
            old.add((round(g.Area, 2), round(c.x, 2), round(c.y, 2), round(c.z, 2)))
        for f in part.Faces:
            c = f.CenterOfMass
            if (round(f.Area, 2), round(c.x, 2), round(c.y, 2), round(c.z, 2)) in old:
                continue
            u0, u1, v0, v1 = f.ParameterRange
            for a in (0.15, 0.5, 0.85):
                for b in (0.15, 0.5, 0.85):
                    q = f.valueAt(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b)
                    if f.isInside(q, 1e-4, True) and not stock.isInside(q, tol, True):
                        return False
        return True
    except Exception:
        return False


def source_candidate(o, model=None):
    """Can o be an Existing solid's Source: a whole solid - a Body, a Part feature, an import - not a feature
    inside a Body (a Pad's shape is the part before its later features: picked by mistake it's a part with no
    holes yet), not the job's own part, not a sketch."""
    try:
        if o is model or not hasattr(o, "Shape") or not o.Shape.Solids:
            return False
        tid = getattr(o, "TypeId", "")
        if tid.startswith(("Sketcher::", "App::Origin", "PartDesign::Additive", "PartDesign::Subtractive")):
            return False
        par = o.getParentGeoFeatureGroup() if hasattr(o, "getParentGeoFeatureGroup") else None
        if par is not None and getattr(par, "TypeId", "") == "PartDesign::Body":
            return False
        if model is not None and P.part_root(model) is o:
            return False
        return True
    except Exception:
        return False


def guess_source(candidates, model):
    """The candidate the finished part fits inside (nothing sticking out) with the least metal to take off - the
    part as it is now, most likely. None if none fits."""
    if model is None:
        return None
    part = part_shape(model)
    best, waste = None, None
    for o in candidates:
        try:
            sh = o.Shape
            if sh.isNull() or _sticks_out(part, sh, rework=True):
                continue
            w = sh.Volume - part.Volume
            if w < 0.05:
                continue                    # the same part: nothing to cut
            if waste is None or w < waste:
                best, waste = o, w
        except Exception:
            continue
    return best


class Stock(P.Proxy):
    def setup(self, obj):
        P.add_part_link(obj, "Model", "Stock", "Finished part")
        P.add(obj, "App::PropertyEnumeration", "StockType", "Stock", TIP, enum=TYPES)
        P.add_part_link(obj, "Source", "Stock", "Solid to use when StockType = Existing solid")
        P.add_all(obj, [
            ("App::PropertyEnumeration", "Catalog", "Standard stock", "Inch or metric sizes", C.CATALOGS),
            ("App::PropertyEnumeration", "Profile", "Standard stock", "Stock shape", C.PROFILES),
            ("App::PropertyBool", "AutoSize", "Standard stock", "Pick the smallest size the part fits in", True),
            ("App::PropertyEnumeration", "BarAxis", "Placement",
             "Length direction of the bar (plate: thickness direction). Auto = longest (plate: thinnest) side",
             ["Auto", "X", "Y", "Z"]),
            ("App::PropertyEnumeration", "Alignment", "Placement",
             "Flush: the part sits in the bar's corner, so two factory edges are already finished faces and "
             "there's only one side to cut / file each way. Centered: part in the middle of the bar",
             ["Flush to corner", "Centered"]),
            ("App::PropertyEnumeration", "FlushCorner", "Placement",
             "Which corner of the bar the part sits in (Flush). It is the datum: the drill jigs' notch goes on it",
             C.FLUSH_CORNERS),
            ("App::PropertyEnumeration", "Turn", "Placement", "Which way the bar's cross-section is turned",
             C.TURNS),
            ("App::PropertyEnumeration", "AngleCorner", "Placement", "Angle stock: where the legs meet", C.CORNERS),
            ("App::PropertyLength", "LengthAllowance", "Placement",
             "Extra length at each end (saw cut, squaring the ends)", 1.5),
            ("App::PropertyStringList", "ExistingHoles", "Existing part",
             "Holes the part you are modifying already has (ids from the hole list)", []),
            ("App::PropertyStringList", "ChangedFaces", "Existing part",
             "What you changed on the finished part (Part - picked changes): its faces, found again by shape when "
             "the model changes", []),
            ("App::PropertyStringList", "LongerNow", "Existing part",
             "Part - picked changes: where the part you have is longer than the finished part ('side|mm', e.g. "
             "'+X (Right)|20') - an end to saw off", []),
            ("App::PropertyEnumeration", "CustomProfile", "Custom shape", "Shape of your stock", list(C.CUSTOM)),
            ("App::PropertyLength", "CustomWidth", "Custom shape", "Outside width (first side)", 0.0),
            ("App::PropertyLength", "CustomHeight", "Custom shape", "Outside height (second side)", 0.0),
            ("App::PropertyLength", "CustomThickness", "Custom shape", "Wall / leg thickness", 0.0),
            ("App::PropertyLength", "CustomDiameter", "Custom shape", "Outside diameter (round bar / tube)", 0.0),
            ("App::PropertyLength", "CustomLength", "Custom shape",
             "Length along the bar (0 = part length + allowance)", 0.0),
            ("App::PropertyEnumeration", "CustomCorner", "Custom shape",
             "Angle: corner where the legs meet. Channel: which side the base is on", C.CORNERS),
            ("App::PropertyEnumeration", "CylinderAxis", "Cylinder", "Axis of the round bar",
             ["Auto", "X", "Y", "Z"]),
            ("App::PropertyLength", "ExtRadius", "Cylinder", "Extra radius", 0.0),
            ("App::PropertyLength", "ExtLength", "Cylinder", "Extra length at each end", 0.0),
        ])
        P.add(obj, "App::PropertyEnumeration", "Size", "Standard stock", "Stock size",
              enum=C.size_names(obj.Catalog, obj.Profile))
        for n in ("ExtXneg", "ExtXpos", "ExtYneg", "ExtYpos", "ExtZneg", "ExtZpos"):
            P.add(obj, "App::PropertyLength", n, "Bounding box", "Extra material on this side", 0.0)
        P.add(obj, "App::PropertyString", "CutList", "Result", "What to buy / cut", "", readonly=True)
        P.add(obj, "App::PropertyString", "FitWarning", "Result", "Problems fitting the part", "", readonly=True)
        P.add(obj, "App::PropertyString", "JigsMadeFor", "Result",
              "The stock's shape when the jigs were last generated (a part you're modifying: Check job warns if it "
              "changes)", "", readonly=True)

    def onChanged(self, obj, prop):
        if prop in ("Catalog", "Profile") and hasattr(obj, "Size") and hasattr(obj, "Profile"):
            names = C.size_names(obj.Catalog, obj.Profile)
            cur = obj.Size
            obj.Size = names
            if cur in names:
                obj.Size = cur

    def run(self, obj):
        obj.CutList, obj.FitWarning = "", ""
        sh = shape_for(obj)
        if sh is None or sh.isNull():
            obj.Shape = Part.Shape()
            return
        if obj.Model is not None and obj.StockType not in ("Part (holes filled)", "Part - some holes already made",
                                                           PICKED):
            out = _sticks_out(part_shape(obj.Model), sh, rework=obj.StockType == "Existing solid")
            if out and obj.StockType == "Existing solid" and obj.Source is not None:
                obj.FitWarning = (obj.FitWarning + " " + MISFIT % (out, obj.Source.Label)).strip()
            elif out:
                obj.FitWarning = (obj.FitWarning + " The part sticks out of the stock (%.0f mm3) - check the stock "
                                  "size, BarAxis, Turn and Alignment." % out).strip()
        P.set_shape(obj, sh)


def shape_for(obj):
    t = obj.StockType
    if t == PICKED:
        return _picked_before(obj)
    if t == "Existing solid":
        if obj.Source is not None:
            obj.CutList = "Existing part / stock: " + obj.Source.Label
            return obj.Source.Shape.copy()
        obj.FitWarning = "Pick the solid to use in Source."
        return H.fill_holes(part_shape(obj.Model)) if obj.Model is not None else None
    if obj.Model is None:
        return None
    part = part_shape(obj.Model)
    if t == "Part (holes filled)":
        obj.CutList = "Blank already cut to the part's outline"
        return H.fill_holes(part)
    if t == "Part - some holes already made":
        holes = H.find_holes(part)
        have = set(obj.ExistingHoles)
        new = [h for h in holes if h.key not in have]
        obj.CutList = "Your existing part (%d hole(s) already made, %d to drill)" % (len(holes) - len(new), len(new))
        if not have:
            obj.FitWarning = "Tick the holes your part already has (ExistingHoles) - none are ticked yet."
        return H.fill_holes(part, new)
    corner = C.corner_signs(obj.FlushCorner)
    if t == "Custom shape (dimensions)":
        prof, dims = C.custom_dims(obj.CustomProfile, P.num(obj.CustomWidth), P.num(obj.CustomHeight),
                                   P.num(obj.CustomThickness), P.num(obj.CustomDiameter))
        sh, _, warn = GS.build(part, "Metric", prof, obj.CustomProfile, obj.BarAxis, obj.Alignment, obj.Turn,
                               C.CORNERS.index(obj.CustomCorner), P.num(obj.LengthAllowance), dims=dims,
                               length=P.num(obj.CustomLength), flush_corner=corner)
        from ..shop import settings
        obj.CutList = "Custom: " + C.custom_label(obj.CustomProfile, dims,
                                                  "Inch" if settings.get("Units") == "inch" else "Metric")
        if warn:
            obj.FitWarning = warn
        return None if warn.startswith("Enter all") else sh
    if t == "Standard stock (catalog)":
        if obj.AutoSize:
            best = GS.auto_size(part, obj.Catalog, obj.Profile, obj.BarAxis, obj.Turn)
            if best is None:
                obj.FitWarning = "No %s %s is big enough for this part." % (obj.Catalog.lower(), obj.Profile.lower())
                if obj.Profile == "Round tube":
                    # big enough round it, but every one's hollow is wider than the part's bore: say so
                    try:
                        bb = _tbb(part)
                        ext = [bb.XLength, bb.YLength, bb.ZLength]
                        ax, _, _ = C.choose_axes(obj.Profile, ext, obj.BarAxis)
                        cc = [bb.Center.x, bb.Center.y, bb.Center.z]
                        bore = GS.part_bore(part, ax, cc)
                        r = GS.part_radius(part, ax, cc)
                        if bore is not None and C.smallest_fit(obj.Catalog, obj.Profile, ext, r, obj.BarAxis,
                                                               obj.Turn) is not None:
                            obj.FitWarning = ("No %s round tube is big enough for this part with a hollow that clears "
                                              "its Ø%.1f bore: it needs a wall of %.1f mm. Use round bar and drill "
                                              "the bore, or a Custom shape tube." % (
                                                  obj.Catalog.lower(), 2 * bore, r - bore))
                    except Exception:
                        pass
            elif best[0] != obj.Size:
                obj.Size = best[0]
        sh, cl, warn = GS.build(part, obj.Catalog, obj.Profile, obj.Size, obj.BarAxis, obj.Alignment, obj.Turn,
                                C.CORNERS.index(obj.AngleCorner), P.num(obj.LengthAllowance), flush_corner=corner)
        obj.CutList = cl
        if warn:
            obj.FitWarning = (obj.FitWarning + " " + warn).strip()
        return sh
    if t == "Cylinder":
        sh, obj.CutList = GS.cylinder(part, obj.CylinderAxis, P.num(obj.ExtRadius), P.num(obj.ExtLength))
        return sh
    sh, obj.CutList = GS.block(part, [P.num(getattr(obj, n)) for n in
                                      ("ExtXneg", "ExtXpos", "ExtYneg", "ExtYpos", "ExtZneg", "ExtZpos")])
    return sh


_BEFORE = {}


def picked_names(obj):
    """(face names of the changes picked, how many picks are gone from the part)."""
    from ..geom import changes as CH
    if obj.Model is None:
        return [], 0
    return CH.resolve(part_shape(obj.Model), list(getattr(obj, "ChangedFaces", []) or []))


def _picked_before(obj):
    """Part - picked changes: the finished part with the picked features taken away."""
    from ..geom import changes as CH
    if obj.Model is None:
        return None
    part = part_shape(obj.Model)
    names, missing = picked_names(obj)
    extras = [e for e in (CH.parse_extra(x) for x in getattr(obj, "LongerNow", []) or []) if e]
    if missing:
        obj.FitWarning = ("%d of the changes you picked are gone from the part (the model changed) - double-click "
                          "Stock and pick them again." % missing)
    if not names and not extras:
        if not missing:
            obj.FitWarning = ("No changes picked yet: double-click Stock and click what you changed on the part (a "
                              "face of the new hole, notch, pocket...).")
        obj.CutList = "Your part as it is now"
        return part.copy()
    key = (_sig(part), tuple(sorted(names)), tuple((e[0], round(e[2], 4)) for e in extras))
    if key not in _BEFORE:
        if len(_BEFORE) > 16:
            _BEFORE.clear()
        try:
            sh = CH.before(part, names) if names else part.copy()
            for side, d, L in extras:           # an end sawn off: the part you have carries on past it
                sh = CH.extended(sh, d, L)
            _BEFORE[key] = (sh, "")
        except CH.BeforeError as ex:
            _BEFORE[key] = (None, "Couldn't work out the part as it is now from the changes picked (%s) - pick all "
                                  "of each change's faces, or use Existing solid with a copy of the part as it is."
                            % ex)
    sh, why = _BEFORE[key]
    if why:
        obj.FitWarning = (obj.FitWarning + " " + why).strip()
    obj.CutList = "Your part as it is now - changes picked: %s" % ", ".join(
        ([CH.describe(part, names)] if names else []) + [CH.extra_words("%s|%g" % (e[0], e[2])) for e in extras])
    return sh.copy() if sh is not None else part.copy()


def is_rework(stock):
    return str(getattr(stock, "StockType", "")) in REWORK


def is_cut_from_bar(stock):
    return str(getattr(stock, "StockType", "")) in CUT_FROM


def datum_corner(stock):
    """The stock's datum corner in words ('Left, front, bottom')."""
    return str(getattr(stock, "FlushCorner", "") or C.FLUSH_CORNERS[0])


def datum_point(stock):
    """World point of the stock's datum corner (the corner the part sits in): drill jigs put their notch on
    the jig corner nearest to it."""
    import FreeCAD as App
    try:
        if stock is None or stock.Shape.isNull():
            return None
        sg = C.corner_signs(getattr(stock, "FlushCorner", ""))
        bb = _tbb(stock.Shape)
        return App.Vector(bb.XMax if sg[0] > 0 else bb.XMin, bb.YMax if sg[1] > 0 else bb.YMin,
                          bb.ZMax if sg[2] > 0 else bb.ZMin)
    except Exception:
        return None


def shape_tag(sh):
    """A short fingerprint of a shape (volume, area, faces, centre)."""
    try:
        c = sh.CenterOfMass
        return "%.2f|%.2f|%d|%.2f|%.2f|%.2f" % (sh.Volume, sh.Area, len(sh.Faces), c.x, c.y, c.z)
    except Exception:
        return ""
