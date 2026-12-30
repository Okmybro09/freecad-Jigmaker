"""Generate jigs: group the program into jigs - one per (guide family, side), one per (template operation) -
in the order you use them. Like CAM's post processor, it only runs when you ask."""
import FreeCAD as App

from ..doc import jig as JIG
from ..doc import job as JOB
from ..doc import operations as OPS
from ..doc import tree
from . import program

PALETTE = [(1.0, 0.55, 0.1), (0.15, 0.55, 0.9), (0.3, 0.7, 0.3), (0.75, 0.35, 0.8), (0.95, 0.8, 0.15),
           (0.2, 0.75, 0.75), (0.9, 0.35, 0.35), (0.55, 0.45, 0.3)]


def groups(job):
    """{key: [operations]} and their use order. Guide families share a jig per side; templates are one each."""
    out, order = {}, {}
    for i, o in enumerate(tree.active_operations(job)):
        d = o.Proxy.direction(o)
        dkey = "%.4f,%.4f,%.4f" % (round(d.x, 4), round(d.y, 4), round(d.z, 4))
        for fam in o.Proxy.FAMILIES:
            if OPS.is_guide_family(fam):
                if not o.Proxy.steps(o, fam):
                    continue
                key = "%s|%s" % (fam, dkey)
            else:
                key = "%s|%s|%s" % (fam, dkey, o.Name)
            out.setdefault(key, []).append(o)
            order[key] = min(order.get(key, 1e9), i * 10 + OPS.FAMILY_RANK.get(fam, 9))
    return out, order


def generate(job):
    """Make / update the jig set for the program. Returns the jigs in use order."""
    doc = job.Document
    JOB.heal(job)
    program.refresh_chain(job)
    for o in program.operations(job):
        if isinstance(o.Proxy, OPS.Cutoff):
            o.Proxy.fix_direction(o)
    doc.recompute()
    grp, order = groups(job)
    existing = {j.GroupKey: j for j in tree.jigs(job) if j.GroupKey}
    keep = []
    for n, key in enumerate(sorted(grp, key=lambda k: order[k])):
        fam = key.split("|")[0]
        first = grp[key][0]
        jig = existing.pop(key, None)
        if jig is None:
            jig = JIG.make(job, fam, first.Direction, first.CustomDirection if first.Direction == "Custom" else None)
            jig.GroupKey = key
        jig.Operations = grp[key]
        jig.Label = "Jig %d - %s (%s)" % (n + 1, OPS.FAMILY_NAMES.get(fam, fam),
                                          first.Direction.split(" (")[-1].rstrip(")"))
        keep.append(jig)
    for jig in existing.values():            # the program changed: jigs nothing uses any more go
        job.Group = [x for x in job.Group if x is not jig]
        doc.removeObject(jig.Name)
    rest = [x for x in job.Group if x not in keep and tree.role(x) != "simulation"]
    sims = [x for x in job.Group if tree.role(x) == "simulation"]
    job.Group = rest + keep + sims
    try:        # what the jigs are made for (a part you're modifying: Check job says if it changes later)
        from ..doc import stock as STK
        job.Stock.JigsMadeFor = STK.shape_tag(job.Stock.Shape)
    except Exception:
        pass
    if App.GuiUp:
        for n, jig in enumerate(keep):
            try:
                jig.ViewObject.ShapeColor = PALETTE[n % len(PALETTE)]
            except Exception:
                pass
        show(job, keep[0] if keep else None)
    return keep


def show(job, jig):
    """Show one jig of the set (they all sit on the same stock); None shows them all. Returns the jig."""
    for j in tree.jigs(job):
        try:
            j.ViewObject.Visibility = jig is None or j is jig
        except Exception:
            pass
    return jig


def show_next(job, step=1):
    """Show the next (1) or previous (-1) jig, in the order you use them."""
    js = tree.jigs(job)
    if not js:
        return None
    vis = [i for i, j in enumerate(js) if getattr(getattr(j, "ViewObject", None), "Visibility", False)]
    i = (vis[0] + step) % len(js) if len(vis) == 1 else (0 if step > 0 else len(js) - 1)
    return show(job, js[i])
