"""Simulation: the stock with everything the program removes taken off, and what is still missing."""
from ..geom import holes as H
from ..jigs import steps as STEP
from . import props as P
from . import tree
from .props import part_shape


class Simulation(P.Proxy):
    ROLE = "simulation"

    def setup(self, obj):
        P.add_part_link(obj, "Model", "Simulation", "Finished part")
        P.add(obj, "App::PropertyLink", "Stock", "Simulation", "Stock")
        P.add(obj, "App::PropertyStringList", "MissingHoles", "Result", "Model holes nothing drills", readonly=True)
        P.add(obj, "App::PropertyInteger", "DrilledHoles", "Result", "Number of guided steps", readonly=True)
        P.add(obj, "App::PropertyInteger", "UpTo", "Simulation",
              "Show the stock after this many operations (0 = all of them). Step through with Simulate step.", 0)
        P.add(obj, "App::PropertyString", "Showing", "Result", "Which operation the picture is after", readonly=True)

    def run(self, obj):
        if obj.Model is None or obj.Stock is None:
            return
        job = tree.find_job(obj)
        res = simulate(job, obj.UpTo)
        obj.DrilledHoles = res["steps"]
        obj.MissingHoles = res["missing"]
        obj.Showing = res["showing"]
        P.set_shape(obj, res["shape"])


def simulate(job, upto=0):
    """dict(shape = stock after the program (or its first `upto` operations), steps = guided steps,
    missing = [text] (only for the whole program), done = {hole keys}, showing = 'after 02 Drill (2 of 4)')."""
    model, stock = part_shape(job.Model), job.Stock.Shape
    holes = H.find_holes(model)
    done, cuts, n = set(), [], 0
    ops = list(tree.active_operations(job))
    total = len(ops)
    if 0 < upto < total:
        ops = ops[:upto]
    for o in ops:
        for fam in o.Proxy.FAMILIES:
            for st in o.Proxy.steps(o, fam):
                if st.kind in STEP.GUIDE_KINDS:
                    done.add(st.hole.key)
                n += 1
        try:
            if not o.Shape.isNull() and o.Shape.Volume > 1e-6:
                cuts.append(o.Shape)
        except Exception:
            pass
    for h in holes:
        try:
            if not H.still_to_drill(h, stock):
                done.add(h.key)
        except Exception:
            pass
    res = stock.cut(cuts) if cuts else stock.copy()
    for h in holes:     # opened up by other cuts (a slot end chain-drilled and filed, a window routed out)
        if h.key not in done:
            try:
                if not H.still_to_drill(h, res):
                    done.add(h.key)
            except Exception:
                pass
    whole = len(ops) == total
    u = getattr(job, "SheetUnits", "mm")
    missing = ["%s  %s" % (h.key, h.label(u)) for h in holes if h.key not in done] if whole else []
    if not ops:
        showing = "the stock before any operation"
    else:
        showing = "after %s (%d of %d)" % (ops[-1].Label, len(ops), total) if not whole else \
            "after all %d operation%s" % (total, "" if total == 1 else "s")
    return dict(shape=res, steps=n, missing=missing, done=done, showing=showing)


def make(job):
    sim = tree.simulation(job)
    if sim is None:
        sim = job.Document.addObject("Part::FeaturePython", "Simulation")
        Simulation(sim)
        sim.Model, sim.Stock = job.Model, job.Stock
        P.view_provider(sim, "VPSimulation")
        job.Group = list(job.Group) + [sim]
    return sim
