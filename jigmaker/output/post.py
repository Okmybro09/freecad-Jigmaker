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
from . import printing
from ..doc.props import part_shape


def orient_for_print(shape):
    """Turn a piece onto the face that needs the least support (and fits the bed), at the origin -
    ready for the slicer, no flipping needed."""
    return printing.orient(shape)


def export_stl(shape, path, deflection=0.05, orient=True):
    if orient:
        shape = orient_for_print(shape)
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


def post_process(job, folder):
    """Writes one STL per jig piece and <job>_setup_sheet.html. Returns (sheet path, files)."""
    if not os.path.isdir(folder):
        os.makedirs(folder)
    job.Document.recompute()
    base = _safe(job.Label) or "job"
    files, rows = [], []
    for s in tree.jigs(job):
        if not s.Active:
            continue
        ops = JIG.guide_steps(s) if OPS.is_guide_family(s.Family) else []
        solids = s.Shape.Solids or [s.Shape]
        names = []
        for suffix, sh in zip(piece_names(s, ops, len(solids)), solids):
            fn = "%s_%s%s.stl" % (base, _safe(s.Label), ("_" + suffix) if suffix else "")
            export_stl(sh, os.path.join(folder, fn))
            files.append(fn)
            names.append(fn)
        rows.append(dict(setup=s, ops=ops, files=names, stock_bb=_local_stock_bb(s), picture=_picture(s)))
    extras = make_extras(job, rows, folder, base)
    files += extras["files"]
    from ..doc import simulation as SIM
    from . import sheet
    try:
        missing = SIM.simulate(job)["missing"]
    except Exception:
        missing = []
    path = os.path.join(folder, base + "_setup_sheet.html")
    info = sheet.job_info(job)
    from .. import errors
    from ..doc import tree as TREE
    info["problems"] = [errors.tag("%s: %s" % (o.Label, w), "warn")
                        for o in list(TREE.active_operations(job)) + list(TREE.jigs(job))
                        for w in (getattr(o, "Warnings", None) or []) if not str(w).startswith("INFO:")]
    try:
        from . import picture
        info["picture"] = picture.svg([(part_shape(job.Model), picture.PART)], 360, 260, title=job.Model.Label)
    except Exception:
        info["picture"] = ""
    with open(path, "w", encoding="utf-8") as f:
        f.write(sheet.html_sheet(info, rows, missing, extras))
    files.append(os.path.basename(path))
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
    shift = App.Vector(stock.BoundBox.XLength + 2 * setup.WallThickness.Value + 20.0, 0, 0)
    fr = G.setup_frame(JIG.direction(setup), stock)
    tdir = fr.inverse().Rotation.multVec(App.Vector(6.0, 0, 0))
    k = "ABCDEFGH".index(op.pass_) if op.pass_ in "ABCDEFGH" else 0
    for ti in range(k_max):
        e = op.entry + shift * k + tdir * ti
        for sh in solids:
            seg = H.first_segment(sh, e, op.direction, setup.Clearance.Value + 2.0)
            if seg:
                return seg[1]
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
    return plate.removeSplitter()


def bushing_shape(od, idia, length, flange=2.5):
    """A drop-in drill bushing: a tube that slides into a tap-sized guide hole, bored for the tap drill, with a
    flange on top to lift it out. Printed flange-down (no supports)."""
    tube = Part.makeCylinder(od / 2.0, length + flange)
    fl = Part.makeCylinder(od / 2.0 + 3.0, flange)
    body = tube.fuse(fl)
    bore = Part.makeCylinder(idia / 2.0, length + flange + 2.0, App.Vector(0, 0, -1.0))
    return body.cut(bore)


def make_extras(job, rows, folder, base):
    """Depth-stop collars + gauges for blind holes and a fit-test coupon."""
    out = dict(files=[], stops=[], coupon=None)
    if getattr(job, "DepthStops", True):
        done = {}
        for r in rows:
            s = r["setup"]
            for op in r["ops"]:
                if op.through or op.kind in ("TAP", "PUNCH") or op.depth <= 0:
                    continue
                g = guide_length(s, op)
                if g is None:
                    continue
                tip = getattr(op, "tip_extra", 0.3 * op.drill_d)
                set_len = round(g + op.depth + tip, 1)    # includes the drill point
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
    made = {}
    for r in rows:                      # drop-in bushings: drill the tap drill through it, lift it out, tap
        s = r["setup"]
        for op in r["ops"]:
            if op.kind != "DRILL" or getattr(op, "bush_od", 0) <= 0:
                continue
            comp = s.HoleCompensation.Value
            g = guide_length(s, op) or max(12.0, s.GuideLength.Value)
            key = (round(op.bush_od, 2), round(op.drill_d, 2), round(g, 1))
            if key not in made:
                fn = "%s_bushing_%s_for_%s.stl" % (base, _safe("%.2f" % op.bush_od), _safe(op.drill_name))
                try:
                    export_stl(bushing_shape(op.bush_od + 2 * comp - 0.25, op.drill_d + 2 * comp, g - 0.3),
                               os.path.join(folder, fn))
                    out["files"].append(fn)
                except Exception:
                    fn = "(could not make)"
                made[key] = fn
            out["bushings"].append(dict(setup=s.Label, number=op.number, drill=op.drill_name, file=made[key]))
    if getattr(job, "FitCoupon", True) and rows:
        drills = sorted({(op.drill_name, op.drill_d) for r in rows for op in r["ops"]}, key=lambda x: x[1])
        if drills:
            s0 = rows[0]["setup"]
            fn = "%s_fit_test_coupon.stl" % base
            try:
                export_stl(fit_coupon(drills, s0.HoleCompensation.Value, max(8.0, s0.GuideLength.Value),
                                      s0.Clearance.Value), os.path.join(folder, fn))
                out["files"].append(fn)
                out["coupon"] = dict(file=fn, drills=[n for n, _ in drills], comp=s0.HoleCompensation.Value)
            except Exception:
                pass
    return out


def _local_stock_bb(setup):
    stock = JIG.jig_stock(setup)
    return G.xform(stock, G.setup_frame(JIG.direction(setup), stock)).BoundBox
