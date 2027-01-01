"""The shape zoo: every shape in tests/data/zoo (made by tests/zoo_make.py - plain stock, beams, tubes, fillets,
revolved / lofted / swept 'organic' parts, freeform blobs, undercuts, odd angles, tiny and long) gets its hole(s)
drilled in a Modify job, and each drill guide is built as a Clamshell and as Auto, then checked the way you'd check
it at the bench:

  valid      every printed piece is a valid solid
  clear      no plastic inside the part (the halves closed up)
  contour    how much of the part's surface has plastic just past the clearance (CONTOUR_MIN for a clamshell)
  held       the part can't shift (by twice the clearance and a bit) or twist (3 degrees) in it - a turn that maps
             the part onto itself (a ball, a bar about its axis) doesn't count
  opens      each half comes off along its own way without catching on the part (undercuts)
  check      Check job has no errors for the jig

    python tests/shape_zoo.py [names...]        (cloud: PYTHONPATH=tests/occ_shim:. ; or the real FreeCAD)
    ZOO_STYLES=Clamshell,Auto,Cap,Sleeve   ZOO_PICS=dir (a section picture of each jig)
"""
import FreeCAD  # first  # noqa: F401
import json
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]

from workflows import App, Part, V, jm, feature, tool  # noqa: E402
from jigmaker.plan import advisor as AD  # noqa: E402
from jigmaker.plan import check as CK  # noqa: E402
from jigmaker.doc import operations as OPS  # noqa: E402
from jigmaker.doc import jig as JIG  # noqa: E402
from jigmaker.geom import base as G  # noqa: E402
from jigmaker.geom import holes as H_  # noqa: E402

ZOO = os.path.join(HERE, "data", "zoo")
STYLES = os.environ.get("ZOO_STYLES", "Auto,Clamshell").split(",")
CONTOUR_MIN = 0.7          # a clamshell has plastic just past the clearance over at least this much of the part
TOUCH = 0.02               # mm3: more overlap than this is plastic in the part
TWIST_MM = 1.0             # a twist that moves a hole's entry this far must be stopped by the jig


def load():
    meta = json.load(open(os.path.join(ZOO, "zoo.json")))
    return meta


SCALE = float(os.environ.get("ZOO_SCALE", "1"))
CLEARANCE = os.environ.get("ZOO_CLEARANCE")            # a jig Clearance to build with (mm), else the default
# ZOO_OP: the shape's holes as something else than a plain drilled hole - csink (Ø3.4 countersunk 90 deg to 6.3),
# cbore (Ø3.4 counterbored 6.5 x 2 deep), tap (M3x0.5: the Ø2.5 tap drill, tapped) or ream (Ø3 reamed H7)
OP = os.environ.get("ZOO_OP")
OP_DIA = {"csink": 3.4, "cbore": 3.4, "tap": 2.5, "ream": 3.0}


def shape_of(name):
    sh = Part.read(os.path.join(ZOO, name + ".brep"))
    if abs(SCALE - 1) > 1e-9:
        sh = sh.copy()
        sh.scale(SCALE)
    return sh


def scaled_holes(holes):
    """The holes moved with the scaled part; their size scaled too, kept between 1 and 13 mm."""
    return [[[x * SCALE for x in p], d, round(min(13.0, max(1.0, dia * SCALE)), 1)] for p, d, dia in holes]


def _entry(sh, p, d):
    """Where the line through p along d first goes into sh."""
    s0 = p - d * 200.0
    segs = H_.ray_segments(sh, s0, d, maxlen=400.0)
    return s0 + d * segs[0][0] if segs else None


def drilled(sh, holes):
    after = sh
    misses = []
    for p, d, dia in holes:
        p, d = V(*p), G.unit(V(*d))
        cyl = Part.makeCylinder(dia / 2.0, 400, p - d * 200, d)
        e = _entry(sh, p, d) if OP in ("csink", "cbore") else None
        if e is not None and OP == "csink":
            rb = 0.5 * 6.3 + 2.0
            cyl = cyl.fuse(Part.makeCone(rb, 0.0, rb, e - d * 2.0, d))
        elif e is not None and OP == "cbore":
            cyl = cyl.fuse(Part.makeCylinder(3.25, 7.0, e - d * 5.0, d))
        new = after.cut(cyl)
        if after.Volume - new.Volume < 1e-3:
            misses.append("hole at %s misses the part" % (tuple(round(x, 1) for x in p),))
        after = new
    return after, misses


def hole_keys(after, holes):
    keys = []
    for h in H_.find_holes(after):
        for p, d, dia in holes:
            if abs(h.diameter - dia) > 0.05:
                continue
            a = G.unit(V(*d))
            if abs(abs(G.unit(h.axis).dot(a)) - 1) > 1e-3:
                continue
            q = V(*p) - h.center
            if (q - a * q.dot(a)).Length < 0.05:
                keys.append(h.key)
    return keys


def overlap(a, b):
    try:
        return a.common(b).Volume
    except Exception:
        return float("inf")


def up_of(jig):
    stock = JIG.jig_stock(jig)
    return G.unit(G.setup_frame(JIG.direction(jig), stock).inverse().Rotation.multVec(App.Vector(0, 0, 1)))


def surface_points(P, k=3):
    """(point, outward normal) spread over the part: more on big faces."""
    out = []
    for f in P.Faces:
        kk = max(2, min(8, int(k * math.sqrt(max(f.Area, 1.0) / 100.0)) + 1))
        u0, u1, v0, v1 = f.ParameterRange
        for a in range(kk + 1):
            for b in range(kk + 1):
                uu = u0 + (u1 - u0) * (0.04 + 0.92 * a / float(kk))
                vv = v0 + (v1 - v0) * (0.04 + 0.92 * b / float(kk))
                try:
                    pt = f.valueAt(uu, vv)
                    if not f.isInside(pt, 1e-4, True):
                        continue
                    n = G.unit(f.normalAt(uu, vv))
                except Exception:
                    continue
                out.append((pt, n))
    return out


class MeshInside(object):
    """Point-in-solid for many points at once: the solid meshed once (0.05 mm), then a ray from each point counted
    across the triangles (numpy) - OCC's isInside one point at a time took minutes on a big organic jig."""

    def __init__(self, shapes):
        import numpy as np
        self.np = np
        tris = []
        for sh in shapes:
            v, t = sh.tessellate(0.05)
            V_ = np.array([[p.x, p.y, p.z] for p in v], dtype=float)
            T = np.array(t, dtype=int)
            if len(T):
                tris.append(V_[T])
        self.T = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        self.d = np.array([0.0137, 0.0211, 1.0])
        self.d /= np.linalg.norm(self.d)

    def inside(self, pts):
        return [(k % 2) == 1 for k in self._count(pts, self.d)]

    def blocked(self, pts, d):
        """Does a ray from each point along d run into the solid?"""
        dd = self.np.array([d.x, d.y, d.z], dtype=float)
        dd = dd / self.np.linalg.norm(dd)
        return [k > 0 for k in self._count(pts, dd)]

    def _count(self, pts, dvec):
        np = self.np
        if not len(pts) or not len(self.T):
            return [0] * len(pts)
        P = np.array([[p.x, p.y, p.z] for p in pts], dtype=float)
        v0, v1, v2 = self.T[:, 0], self.T[:, 1], self.T[:, 2]
        e1, e2 = v1 - v0, v2 - v0
        h = np.cross(dvec, e2)
        a = (e1 * h).sum(1)
        ok = np.abs(a) > 1e-12
        f = np.where(ok, 1.0 / np.where(ok, a, 1.0), 0.0)
        out = []
        step = max(1, min(64, int(3e5 / max(1, len(self.T)))))    # (points x triangles arrays: keep them small)
        for k in range(0, len(P), step):
            Q = P[k:k + step][:, None, :]
            sv = Q - v0[None]
            u = f[None] * (sv * h[None]).sum(2)
            qv = np.cross(sv, e1[None])
            w = f[None] * (qv * dvec).sum(2)
            t = f[None] * (qv * e2[None]).sum(2)
            hit = ok[None] & (u >= 0) & (u <= 1) & (w >= 0) & (u + w <= 1) & (t > 1e-9)
            out += list(hit.sum(1))
        return out


def symmetric_turn(P, axis, centre, deg=3.0):
    s = P.copy()
    s.rotate(centre, axis, deg)
    try:
        return P.cut(s).Volume < 2e-3 * P.Volume
    except Exception:
        return False


def _t(msg, t0=[None]):
    if os.environ.get("ZOO_TIMES"):
        now = time.time()
        print("      [%5.1fs] %s" % (now - (t0[0] or now), msg), file=sys.stderr)
        sys.stderr.flush()
        t0[0] = now


def bench_checks(jig, P, clr, sym=None, contour_min=None):
    """[(check, ok, detail)] for one jig built around part-as-it-is P."""
    res = []
    _t("checks start")
    sols = list(jig.Shape.Solids) if not jig.Shape.isNull() else []
    sols = CK._closed_up(jig, sols)          # the halves as they sit on the part (they're shown apart)
    if not sols:
        return [("valid", False, "no shape: %s" % list(jig.Warnings)[:2])]
    bad = [i for i, s in enumerate(sols) if not s.isValid() or s.Volume <= 0]
    res.append(("valid", not bad, "%d piece(s)%s" % (len(sols), (", bad: %s" % bad) if bad else "")))
    J = sols[0] if len(sols) == 1 else Part.makeCompound(sols)
    ov = sum(overlap(s, P) for s in sols)
    _t('clear"'); res.append(("clear", ov <= TOUCH, "%.3f mm3 of plastic in the part" % ov))
    # contour
    pts = surface_points(P)
    M = MeshInside(sols)
    style = jig.JigType
    # only the surface a half can reach counts: a point is out of reach if the part itself is in the way both up and
    # down the halves' pull (inside a channel, under an I-beam's flange) - no two-piece jig can put plastic there
    up = up_of(jig)
    PM = MeshInside([P])
    lift = [p + n * 0.05 for p, n in pts]
    b_up, b_dn = PM.blocked(lift, up), PM.blocked(lift, up * -1)
    if style == "Clamshell" and len(sols) >= 2:
        # each half reaches only what it can along its own pull: above the parting line from above, below it from
        # below (an up-facing slope under the parting line can't have plastic on it from either half)
        mids = [x.BoundBox.Center.dot(up) for x in sols]
        mid = 0.5 * (max(mids) + min(mids))
        part_h = min(min(v.Point.dot(up) for v in x.Vertexes) for x, m in zip(sols, mids) if m >= mid)
        reach = [pn for pn, a, b in zip(pts, b_up, b_dn)
                 if (pn[0].dot(up) >= part_h - 0.01 and not a) or (pn[0].dot(up) < part_h - 0.01 and not b)]
    else:
        reach = [pn for pn, a, b in zip(pts, b_up, b_dn) if not (a and b)]
    hit = M.inside([p + n * (clr + 0.6) for p, n in reach])
    frac = sum(hit) / float(max(1, len(reach)))
    _t('contour')
    res.append(("contour", frac >= (contour_min if contour_min is not None else CONTOUR_MIN) or style != "Clamshell",
                "%.0f%% of %d points it can reach (%d out of reach)" % (100 * frac, len(reach), len(pts) - len(reach))))
    # held: shift and twist - the part's surface points, moved, end up in plastic somewhere
    def hits(moved):
        return sum(M.inside(moved))

    t = 2 * clr + 0.4
    free = []
    for name, d in (("+X", V(1, 0, 0)), ("-X", V(-1, 0, 0)), ("+Y", V(0, 1, 0)), ("-Y", V(0, -1, 0)),
                    ("+Z", V(0, 0, 1)), ("-Z", V(0, 0, -1))):
        if not hits([p + d * t for p, n in pts if n.dot(d) > 0.2]):
            free.append("slides " + name)
    c = P.CenterOfMass if hasattr(P, "CenterOfMass") else P.BoundBox.Center
    entries = [st.entry for st in JIG.guide_steps(jig)] or [c]
    for name, ax in (("X", V(1, 0, 0)), ("Y", V(0, 1, 0)), ("Z", V(0, 0, 1))):
        sh_ = sym if sym is not None else P
        if symmetric_turn(sh_, ax, sh_.CenterOfMass if hasattr(sh_, "CenterOfMass") else c):
            continue
        # the turn that would move a hole's entry by TWIST_MM: stopped before that, the hole is where it should be
        r = max(((e - c) - ax * (e - c).dot(ax)).Length for e in entries)
        if r < 0.5:
            continue                  # the holes are on that axis: turning about it doesn't move them
        lim = min(10.0, max(1.0, math.degrees(TWIST_MM / max(r, 1e-6))))
        for deg in (lim, -lim):
            r = App.Rotation(ax, deg)
            if not hits([c + r.multVec(p - c) for p, n in pts]):
                free.append("turns about %s (%+.1f deg)" % (name, deg))
                break
    if style == "Cap":
        free = [f for f in free if not f.startswith("slides")]
    res.append(("held", not [f for f in free if style == "Clamshell" or f.startswith("turns")], ", ".join(free) or "-"))
    # opens: each piece pulled off its own way (clamshell halves up / down, a cap up) - seen from the piece, the part
    # moves the other way: none of its surface points may pass into the piece on the way
    if style in ("Clamshell", "Cap"):
        up = up_of(jig)
        mids = [x.BoundBox.Center.dot(up) for x in sols]
        split = 0.5 * (max(mids) + min(mids))
        h = P.BoundBox.DiagonalLength + 2.0
        catch = []
        for i, x in enumerate(sols):
            way = up if (style == "Cap" or len(sols) == 1 or mids[i] >= split) else up * -1
            Mi = MeshInside([x])
            for f in (0.02, 0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0):
                moved = [p - way * (h * f) for p, n in pts]
                cand = [q for q, hit in zip(moved, Mi.inside(moved)) if hit]
                # the mesh's ray count can slip where a ray grazes an edge: the hits are checked exactly
                n_in = sum(1 for q in cand[:40] if x.isInside(q, 1e-4, False)) if len(cand) <= 40 else len(cand)
                if n_in:
                    where = [q + way * (h * f) for q in cand if x.isInside(q, 1e-4, False)][:2]
                    catch.append("piece %d catches the part %.1f mm along (%d points, e.g. %s)" % (
                        i + 1, h * f, n_in, ", ".join("(%.1f, %.1f, %.1f)" % (q.x, q.y, q.z) for q in where)))
                    break
        res.append(("opens", not catch, "; ".join(catch) or "-"))
    errs = [m for lv, m in CK.check_job(_job(jig)) if lv == "error" and jig.Label in m]
    res.append(("check", not errs, " | ".join(e[:160] for e in errs) or "-"))
    return res


def _job(jig):
    from jigmaker.doc import tree
    return tree.find_job(jig)


def picture(jig, P, path):
    try:
        import numpy as np
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return
    op = [s for s in JIG.guide_steps(jig)][0]
    e, d = op.entry, G.unit(op.direction)
    # the section through the first hole, across the part's long way
    bb = P.BoundBox
    long_ax = max(((bb.XLength, V(1, 0, 0)), (bb.YLength, V(0, 1, 0)), (bb.ZLength, V(0, 0, 1))), key=lambda t: t[0])[1]
    n = d.cross(long_ax)
    if n.Length < 1e-6:
        n = d.cross(V(1, 0, 0)) if abs(d.x) < 0.9 else d.cross(V(0, 1, 0))
    n = G.unit(n)
    u = G.unit(n.cross(d))
    fig, ax = plt.subplots(figsize=(5, 4))
    for sh, col, z in ((jig.Shape, "#e8892c", 1), (P, "#9aa3ad", 2)):
        try:
            ws = sh.slice(n, n.dot(e))
        except Exception:
            ws = []
        for w in ws:
            pts = np.array([[(p - e).dot(u), (p - e).dot(d * -1)] for p in w.discretize(300)])
            ax.fill(pts[:, 0], pts[:, 1], color=col, zorder=z)
            ax.plot(pts[:, 0], pts[:, 1], color="k", lw=0.5, zorder=3)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("%s: %s" % (os.path.basename(path)[:-4], jig.JigType), fontsize=9)
    plt.tight_layout()
    plt.savefig(path, dpi=90)
    plt.close(fig)


def run(name, meta):
    t0 = time.time()
    out = {"name": name, "note": meta["note"], "styles": {}, "problems": []}
    try:
        sh = shape_of(name)
        meta = dict(meta, holes=scaled_holes(meta["holes"]))
        if OP:
            meta["holes"] = [[p_, d_, OP_DIA[OP]] for p_, d_, _ in meta["holes"]]
        after, misses = drilled(sh, meta["holes"])
        out["problems"] += misses
        doc = App.newDocument("zoo_" + name)
        new = feature(doc, name, after)
        keys = hole_keys(new.Shape, meta["holes"])
        if len(keys) < len(meta["holes"]):
            out["problems"].append("found %d of %d holes" % (len(keys), len(meta["holes"])))
        j = jm.modify_job(new, keys)
        doc.recompute()
        AD.add_suggested(j)
        doc.recompute()
        if OP in ("tap", "ream"):
            sug = list(jm.operations(j))
            dirs = [o.Direction for o in sug]
            for o in sug:                           # (the suggested drilling: the Tap / Ream drills its own)
                doc.removeObject(o.Name)
            doc.recompute()
            jm.add(j, OPS.Tap if OP == "tap" else OPS.Ream, **({"direction": dirs[0]} if dirs else {}),
                   tool=tool("Tap M3x0.5" if OP == "tap" else "Reamer 3 mm H7"))
            doc.recompute()
        ops = jm.operations(j)
        out["ops"] = ["%s %s" % (o.Label, o.Direction) for o in ops]
        want = {"csink": "Countersink", "cbore": "Counterbore", "tap": "Tap", "ream": "Ream"}.get(OP)
        if want and not any(want in o.Label for o in ops):
            out["problems"].append("no %s operation: %s" % (want, out["ops"]))
        if not ops:
            out["problems"].append("Add suggested added nothing: %s" % AD.advise(j)[:2])
        _t("job made")
        jm.generate(j)
        if len(STYLES) == 1:          # one style asked for: the jigs get it before their first build (not built twice)
            for g in jm.jigs(j):
                if OPS.is_guide_family(g.Family) and g.JigStyle != STYLES[0]:
                    g.JigStyle = STYLES[0]
        doc.recompute()
        _t("generated")
        guides = [g for g in jm.jigs(j) if OPS.is_guide_family(g.Family)]
        if not guides:
            out["problems"].append("no drill guide: %s" % [list(g.Warnings) for g in jm.jigs(j)])
        done = {}
        for style in STYLES:
            # Auto that already came out as this style is the same jig: no rebuild
            if any(done.get(g.Name) == ("Auto", style) for g in guides) and style != "Auto":
                for g in guides:
                    out["styles"]["%s/%s" % (style, g.Label.split(" - ")[0])] = dict(
                        out["styles"]["Auto/%s" % g.Label.split(" - ")[0]])
                continue
            for g in guides:
                if g.JigStyle != style:
                    g.JigStyle = style
                if CLEARANCE is not None and abs(float(g.Clearance) - float(CLEARANCE)) > 1e-9:
                    g.Clearance = float(CLEARANCE)
            doc.recompute()
            for g in guides:
                done[g.Name] = (style, g.JigType)
            _t("rebuilt as " + style)
            for g in guides:
                ts = time.time()
                P = OPS.View(ops[0]).stock
                res = bench_checks(g, P, float(g.Clearance), sym=sh, contour_min=meta.get("contour_min"))
                key = "%s/%s" % (style, g.Label.split(" - ")[0])
                out["styles"][key] = {"type": g.JigType, "res": res, "warn": [w[:140] for w in g.Warnings][:3],
                                      "secs": round(time.time() - ts, 1)}
                if os.environ.get("ZOO_PICS"):
                    picture(g, P, os.path.join(os.environ["ZOO_PICS"], "%s_%s.png" % (name, style)))
        if OP:
            import angles as AN                      # the bore on the hole's axis, the tool's path clear
            for r in AN.angle_checks(j, name):
                out["problems"] += ["%s N%02d %s: %s" % (r["jig"].split(" - ")[0], r["n"], r["kind"], f) for f in r["fails"]]
        App.closeDocument(doc.Name)
    except Exception:
        out["problems"].append("CRASH: " + traceback.format_exc()[-900:])
    out["secs"] = round(time.time() - t0, 1)
    return out


def report(r):
    bad = list(r["problems"])
    lines = []
    for key, s in r["styles"].items():
        fails = [(c, d) for c, ok, d in s["res"] if not ok]
        bad += ["%s %s: %s" % (key, c, d) for c, d in fails]
        lines.append("    %-22s %-9s %s  (%.1fs)" % (key, s["type"], "  ".join(
            "%s%s" % (c, "" if ok else "!") for c, ok, d in s["res"]), s["secs"]))
        con = [d for c, ok, d in s["res"] if c == "contour"]
        if con:
            lines[-1] += "  contour " + con[0]
    print("%-4s %-16s %6.1fs  %s" % ("FAIL" if bad else "ok", r["name"], r["secs"], r["note"]))
    for ln in lines:
        print(ln)
    for b in bad:
        print("       x " + b[:400])
    sys.stdout.flush()
    return not bad


if __name__ == "__main__":
    meta = load()
    names = [a for a in sys.argv[1:] if not a.startswith("-")] or sorted(meta)
    nbad = 0
    for n in names:
        if n not in meta:
            print("?? no such shape", n)
            continue
        nbad += not report(run(n, meta[n]))
    print("\n%d of %d shapes failed" % (nbad, len(names)))
    sys.exit(1 if nbad else 0)
