"""Post process: one STL per printed piece (already lying the right way up for the slicer), the printed extras
(depth-stop collars + gauges, a fit-test coupon) and the HTML setup sheet."""
import os

import FreeCAD as App
import Part

from ..doc import jig as JIG
from ..doc import operations as OPS
from ..doc import tree
from ..geom import base as G
from ..geom import holes as H
from ..jigs import steps as STEP
from . import picture, printing
from . import steps as ST
from ..doc.props import part_shape
from ..geom.bbox import tight as _tbb  # noqa: E402
from ..geom.base import tidy


def orient_for_print(shape):
    """Turn a piece onto the face that needs the least support (and fits the bed), at the origin -
    ready for the slicer, no flipping needed."""
    return printing.orient(shape)


def export_stl(shape, path, deflection=0.05, orient=True, prefer=None):
    if orient:
        shape = printing.orient(shape, prefer=prefer) if prefer is not None else orient_for_print(shape)
    try:
        import MeshPart
        m = MeshPart.meshFromShape(Shape=shape, LinearDeflection=deflection,
                                   AngularDeflection=0.2, Relative=False)
        m.write(path)
    except Exception:
        shape.exportStl(path)


def _safe(s):
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in s).strip("_")


def piece_names(setup, ops, n_solids):
    names = list(getattr(setup, "PieceNames", []) or [])
    if len(names) == n_solids and n_solids > 1:
        return names
    if n_solids == 1:
        return [""]
    has_b = any(o.pass_ == "B" for o in ops)
    if getattr(setup, "JigType", setup.JigStyle) == "Clamshell" and not has_b and n_solids == 2:
        return ["top", "bottom"]
    if has_b and n_solids == 2:
        return ["jigA", "jigB"]
    return ["part%d" % (i + 1) for i in range(n_solids)]


def _picture(jig):
    """The jig on the stock it fits (the sheet shows it); '' if it can't be drawn."""
    try:
        from ..doc import jig as JIG
        from . import picture
        return picture.jig_picture(jig, JIG.jig_stock(jig))
    except Exception:
        return ""


def post_process(job, folder, make_zip=True):
    """Writes one organized folder plus a zip of it into `folder`:
        <job>/<job>_setup_sheet.html   the steps, with pictures
        <job>/README.txt               what's in it, and what to buy (with rough prices)
        <job>/STL/...                  one STL per printed piece, standing the way it prints
        <job>.zip                      all of the above
    Returns (sheet path, files) - files relative to `folder`."""
    job.Document.recompute()
    base = _safe(job.Label) or "job"
    root = os.path.join(folder, base)
    stl_dir = os.path.join(root, "STL")
    if not os.path.isdir(stl_dir):
        os.makedirs(stl_dir)
    for old in os.listdir(stl_dir):       # a re-export replaces the last one's pieces
        if old.lower().endswith(".stl"):
            try:
                os.remove(os.path.join(stl_dir, old))
            except Exception:
                pass
    files, rows = [], []
    try:
        all_steps = ST.steps(job)
    except Exception:
        all_steps = []
    for s in tree.jigs(job):
        if not s.Active:
            continue
        ops = JIG.guide_steps(s) if OPS.is_guide_family(s.Family) else []
        solids = s.Shape.Solids or [s.Shape]
        names = []
        frames = printing.bench_frames(s, len(solids))
        for suffix, sh, fr in zip(piece_names(s, ops, len(solids)), solids, frames):
            fn = "%s_%s%s.stl" % (base, _safe(s.Label), ("_" + suffix) if suffix else "")
            export_stl(sh, os.path.join(stl_dir, fn), prefer=fr)
            files.append(base + "/STL/" + fn)
            names.append("STL/" + fn)
        mine = [st for st in all_steps if st.jig is s]
        pics = []
        for st in mine:
            try:
                pics.append(picture.step_picture(st))
            except Exception:
                pass
        rows.append(dict(setup=s, ops=ops, files=names, stock_bb=_local_stock_bb(s),
                         picture="".join(p for p in pics if p) or _picture(s), steps=[st.number for st in mine]))
    extras = make_extras(job, rows, stl_dir, base)
    files += [base + "/STL/" + x for x in extras["files"]]
    if extras.get("coupon") and extras["coupon"].get("file"):
        extras["coupon"]["file"] = "STL/" + extras["coupon"]["file"]
    from ..doc import simulation as SIM
    from . import sheet
    try:
        missing = SIM.simulate(job)["missing"]
    except Exception:
        missing = []
    path = os.path.join(root, base + "_setup_sheet.html")
    info = sheet.job_info(job)
    from .. import errors
    from ..doc import tree as TREE
    info["problems"] = [errors.tag("%s: %s" % (o.Label, w), "warn")
                        for o in list(TREE.active_operations(job)) + list(TREE.jigs(job))
                        for w in (getattr(o, "Warnings", None) or []) if not str(w).startswith("INFO:")]
    info["problems"] += [errors.tag(w, "warn") for w in (extras or {}).get("problems", [])]
    try:
        from . import picture
        info["picture"] = picture.svg([(part_shape(job.Model), picture.PART)], 360, 260, title=job.Model.Label)
    except Exception:
        info["picture"] = ""
    strip = []
    for st in all_steps:          # every step at a glance, small, in order
        try:
            strip.append((st.number, st.title, picture.step_picture(st, 210, 160)))
        except Exception:
            pass
    info["strip"] = strip
    with open(path, "w", encoding="utf-8") as f:
        f.write(sheet.html_sheet(info, rows, missing, extras))
    files.append(base + "/" + os.path.basename(path))
    from . import readme
    try:
        txt = readme.readme(job, rows, ["STL/" + x.split("/STL/", 1)[1] for x in files if "/STL/" in x], base, base)
    except Exception as ex:
        txt = "README could not be written: %s\n" % ex
    with open(os.path.join(root, "README.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    files.append(base + "/README.txt")
    if make_zip:
        import zipfile
        zp = os.path.join(folder, base + ".zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in files:
                z.write(os.path.join(folder, rel), rel)
        files.append(base + ".zip")
    return path, files


# ------------------------------------------------------------------ printed extras

def guide_length(setup, op):
    try:
        return _guide_length_raw(setup, op)
    except Exception:
        return None


def _guide_length_raw(setup, op):
    """Distance from the stock surface to the top of the jig along the drill (where a depth
    collar comes to rest)."""
    if (setup.JigType or setup.JigStyle) == "Clamshell":
        return None
    solids = setup.Shape.Solids
    if not solids:
        return None
    # jigs B, C... are shown shifted along X, and bed tiles 6 mm apart: look for the hole in each
    k_max = 8
    stock = JIG.jig_stock(setup)
    shift = App.Vector(_tbb(stock).XLength + 2 * setup.WallThickness.Value + 20.0, 0, 0)
    fr = G.setup_frame(JIG.direction(setup), stock)
    tdir = fr.inverse().Rotation.multVec(App.Vector(6.0, 0, 0))
    k = "ABCDEFGH".index(op.pass_) if op.pass_ in "ABCDEFGH" else 0
    # look just outside the guide hole, in the wall round it, all four ways round: the top of that wall is where a
    # collar comes to rest (a steel bushing is flush with it)
    try:
        from ..jigs import guide as GDJ
        rb = GDJ.bore_radius(op, JIG.params(setup))
    except Exception:
        rb = 0.5 * op.drill_d
    d = G.unit(op.direction)
    u = d.cross(App.Vector(1, 0, 0)) if abs(d.x) < 0.9 else d.cross(App.Vector(0, 1, 0))
    u = G.unit(u)
    w = d.cross(u)
    for ti in range(k_max):
        e = op.entry + shift * k + tdir * ti
        tops = []
        for off in (u, -u, w, -w):
            for sh in solids:
                seg = H.first_segment(sh, e + off * (rb + 0.8), op.direction, setup.Clearance.Value + 2.0)
                if seg:
                    tops.append(seg[1])
                    break
        if len(tops) >= 2:
            return max(tops)
    return None


def depth_stop_shapes(drill_d, set_length):
    """Collar (clamps on the drill with an M3 screw) + setting gauge (tube of the set length)."""
    V = App.Vector
    od = max(drill_d + 12.0, 14.0)
    collar = Part.makeCylinder(od / 2, 10.0).cut(Part.makeCylinder(drill_d / 2 + 0.08, 12, V(0, 0, -1)))
    collar = collar.cut(Part.makeCylinder(1.25, od, V(0, 0, 5.0), V(1, 0, 0)))      # tap M3 / self-tap
    gauge = Part.makeCylinder(drill_d / 2 + 4.0, set_length).cut(
        Part.makeCylinder(drill_d / 2 + 0.25, set_length + 2, V(0, 0, -1)))
    gauge.translate(V(od / 2 + drill_d / 2 + 8.0, 0, 0))
    return Part.makeCompound([collar, gauge])


COUPON_STEP = 0.1


COUPON_THICK = 6.0       # thick enough to feel a drill bind or rattle; the guides' full length isn't needed
COUPON_SIZES = 4         # one hole oversize is set for every size: a few sizes across the range test it
COUPON_BIGGEST = 13.0    # bigger guide holes (a countersink's body) fit the same way - not worth the plastic


def coupon_sizes(drills):
    """The guide sizes to put on the fit coupon: at most COUPON_SIZES, spread from the smallest to the biggest
    (up to COUPON_BIGGEST mm), sizes within 0.3 mm of each other counted once."""
    pick = []
    for n, d in drills:
        if not pick or d - pick[-1][1] > 0.3:
            pick.append((n, d))
    small = [x for x in pick if x[1] <= COUPON_BIGGEST] or pick[:1]
    if len(small) <= COUPON_SIZES:
        return small
    idx = sorted({round(i * (len(small) - 1) / (COUPON_SIZES - 1)) for i in range(COUPON_SIZES)})
    return [small[i] for i in idx]


def fit_coupon(drills, comp, thickness, clr):
    """Test piece with three rows of guide holes - one per drill - at HoleCompensation minus 0.1,
    as set, and plus 0.1 (1, 2 and 3 dots on the left), plus a 20 mm square pocket at the jig's
    Clearance. Print it first: the row your drills fit best gives the HoleCompensation to use."""
    V = App.Vector
    cells = [max(d + 8.0, 10.0) for _, d in drills]
    row_h = max(max(d for _, d in drills) + 8.0, 12.0)
    L = sum(cells) + 12.0
    W = 3 * row_h + 2.0
    plate = Part.makeBox(L + 30.0, W, thickness)
    cuts = []
    for row, dc in enumerate((-COUPON_STEP, 0.0, COUPON_STEP)):
        y = W - 1.0 - row_h * (row + 0.5)
        x = 10.0
        for (name, d), c in zip(drills, cells):
            cuts.append(Part.makeCylinder(max(d / 2 + comp + dc, 0.3), thickness + 2, V(x + c / 2, y, -1)))
            x += c
        for k in range(row + 1):          # row marker: 1, 2 or 3 dimples
            cuts.append(Part.makeCylinder(0.9, 1.0, V(3.0 + 2.6 * k, y, thickness - 0.6)))
    cuts.append(Part.makeBox(20 + 2 * clr, 20 + 2 * clr, thickness + 2, V(L + 5.0 - clr, (W - 20) / 2 - clr, -1)))
    plate = plate.cut(cuts)
    return tidy(plate)


FLANGE = 2.5             # lift-out flange on top of a printed drop-in sleeve


def bushing_shape(od, idia, length, flange=FLANGE):
    """A drop-in drill bushing: a tube that slides into a tap-sized guide hole, bored for the tap drill, with a
    flange on top to lift it out. Printed flange-down (no supports)."""
    tube = Part.makeCylinder(od / 2.0, length + flange)
    fl = Part.makeCylinder(od / 2.0 + 3.0, flange)
    body = tube.fuse(fl)
    bore = Part.makeCylinder(idia / 2.0, length + flange + 2.0, App.Vector(0, 0, -1.0))
    return body.cut(bore)


SPACER_EXTRA = 0.2        # printed this much thick: sand it down to the depth


def depth_spacer(shank, thickness):
    """A horseshoe that slips round the end mill's shank between the bushing and the shaft collar: its thickness
    is the depth of the hole (printed a little thick - sand it to size with calipers)."""
    V = App.Vector
    r_in = shank / 2.0 + 0.3
    ring = Part.makeCylinder(r_in + 7.0, thickness).cut(Part.makeCylinder(r_in, thickness + 2, V(0, 0, -1)))
    gap = Part.makeBox(r_in + 8.0, 2 * r_in, thickness + 2, V(0, -r_in, -1))
    return ring.cut(gap)


def press_coupon(ods, comp, fit, thickness=8.0):
    """Test plate for the steel bushings: for each bushing OD, a hole at BushingPressFit - 0.05, as set and
    + 0.05 (1, 2, 3 dots). Press a bushing into each: the one it goes into with a firm squeeze in the vise is
    the press fit to use."""
    V = App.Vector
    cell = max(ods) + 8.0
    L, W = 3 * cell + 10.0, len(ods) * cell + 2.0
    plate = Part.makeBox(L, W, thickness)
    cuts = []
    for i, od in enumerate(ods):
        y = W - 1.0 - cell * (i + 0.5)
        for k, df in enumerate((-0.05, 0.0, 0.05)):
            x = 8.0 + cell * (k + 0.5)
            cuts.append(Part.makeCylinder(od / 2.0 + comp - (fit + df), thickness + 2, V(x, y, -1)))
            for m in range(k + 1):
                cuts.append(Part.makeCylinder(0.8, 1.0, V(x - cell / 2 + 2.0 + 2.2 * m, y + cell / 2 - 2.5,
                                                          thickness - 0.6)))
    return tidy(plate.cut(cuts))


def make_extras(job, rows, folder, base):
    """Depth-stop collars + gauges for blind holes and a fit-test coupon."""
    out = dict(files=[], stops=[], coupon=None)
    if getattr(job, "DepthStops", True):
        done = {}
        for r in rows:
            s = r["setup"]
            for op in r["ops"]:
                if op.through or op.kind in ("TAP", "PUNCH", "MILL") or op.depth <= 0:
                    continue
                g = guide_length(s, op)
                if g is None:
                    continue
                tip = getattr(op, "tip_extra", 0.3 * op.drill_d)
                # includes the drill point; through a drop-in sleeve the collar stops on the sleeve's flange
                set_len = round(g + op.depth + tip + (FLANGE if getattr(op, "bush_od", 0) > 0 else 0.0), 1)
                key = (op.drill_name, set_len)
                if key not in done:
                    fn = "%s_depthstop_%s_%.1fmm.stl" % (base, _safe(op.drill_name), set_len)
                    try:
                        export_stl(depth_stop_shapes(op.drill_d, set_len), os.path.join(folder, fn))
                        out["files"].append(fn)
                    except Exception:
                        fn = "(could not make)"
                    done[key] = fn
                out["stops"].append(dict(setup=s.Label, number=op.number, drill=op.drill_name,
                                         set_len=set_len, depth=op.depth, file=done[key]))
    out["bushings"] = []
    out.setdefault("problems", [])
    made = {}
    for r in rows:      # drop-in sleeves: a drill (and a tap) through the same guide hole without unclamping
        s = r["setup"]
        for op in r["ops"]:
            if op.kind not in ("DRILL", "TAP", "REAM") or getattr(op, "bush_od", 0) <= 0:
                continue
            comp = s.HoleCompensation.Value
            g = guide_length(s, op) or max(12.0, s.GuideLength.Value)
            steel = getattr(op, "steel", None)
            # in a steel bushing the sleeve slides into the bushing's ground bore; otherwise into the printed hole
            od = steel.bore - 0.15 if steel is not None else op.bush_od + 2 * comp - 0.25
            idia = op.drill_d + 2 * comp + {"TAP": 0.1, "REAM": 0.05}.get(op.kind, 0.0)
            if od - idia < 0.3:
                continue                # the tool fills the guide itself (an end mill's shank): no sleeve
            what = {"TAP": "tap", "REAM": "reamer"}.get(op.kind, "drill")
            key = (round(od, 2), round(idia, 2), round(g, 1))
            if key not in made:
                fn = "%s_sleeve_%s_%s_for_%s.stl" % (base, what, _safe("%.2f" % op.bush_od), _safe(op.drill_name))
                wall = 0.5 * (od - idia)
                if wall < STEP.SLEEVE_WALL - 0.45:
                    out["problems"].append("The %s sleeve for %s would have a %.2f mm wall - too thin to print "
                                           "solid. Use a bigger guide (steel bushing / BushingOD) or a smaller tool."
                                           % (what, op.drill_name, wall))
                try:
                    export_stl(bushing_shape(od, idia, g - 0.3), os.path.join(folder, fn))
                    out["files"].append(fn)
                except Exception:
                    fn = "(could not make)"
                made[key] = fn
            out["bushings"].append(dict(setup=s.Label, number=op.number, drill=op.drill_name, file=made[key],
                                        guide=getattr(op, "guide_name", "") or "", steel=steel is not None,
                                        mill=getattr(op, "family", "") == "mill", what=what))
    out["spacers"] = []
    made = {}
    for r in rows:                      # depth spacers for the end mill's shaft collar
        s = r["setup"]
        for op in r["ops"]:
            if op.kind != "MILL":
                continue
            shank = getattr(op, "bush_od", 0) or op.drill_d
            key = (round(shank, 2), round(op.depth, 2))
            if key not in made:
                fn = "%s_depth_spacer_%s_%.2fmm.stl" % (base, _safe(op.drill_name), op.depth)
                try:
                    export_stl(depth_spacer(shank, op.depth + SPACER_EXTRA), os.path.join(folder, fn))
                    out["files"].append(fn)
                except Exception:
                    fn = "(could not make)"
                made[key] = fn
            out["spacers"].append(dict(setup=s.Label, number=op.number, tool=op.drill_name, depth=op.depth,
                                       file=made[key]))
    steels = {}
    for r in rows:
        for op in r["ops"]:
            st = getattr(op, "steel", None)
            if st is not None:
                steels[round(st.od, 3)] = st
    out["press_coupon"] = None
    if steels:
        s0 = next(r["setup"] for r in rows if any(getattr(o, "steel", None) for o in r["ops"]))
        fit = s0.BushingPressFit.Value
        fn = "%s_bushing_press_fit_coupon.stl" % base
        try:
            export_stl(press_coupon(sorted(steels), s0.HoleCompensation.Value, fit), os.path.join(folder, fn))
            out["files"].append(fn)
            out["press_coupon"] = dict(file=fn, ods=sorted(steels), fit=fit)
        except Exception:
            pass
    if getattr(job, "FitCoupon", True) and rows:
        # a tool that runs in a steel bushing doesn't touch the plastic - only printed guide holes are tested
        drills = coupon_sizes(sorted({(op.drill_name, op.drill_d) for r in rows for op in r["ops"]
                                      if getattr(op, "steel", None) is None and op.kind != "MILL"},
                                     key=lambda x: x[1]))
        if drills:
            s0 = rows[0]["setup"]
            fn = "%s_fit_test_coupon.stl" % base
            try:
                export_stl(fit_coupon(drills, s0.HoleCompensation.Value, COUPON_THICK, s0.Clearance.Value),
                           os.path.join(folder, fn))
                out["files"].append(fn)
                out["coupon"] = dict(file=fn, drills=[n for n, _ in drills], comp=s0.HoleCompensation.Value)
            except Exception:
                pass
    return out


def _local_stock_bb(setup):
    stock = JIG.jig_stock(setup)
    return _tbb(G.xform(stock, G.setup_frame(JIG.direction(setup), stock)))
