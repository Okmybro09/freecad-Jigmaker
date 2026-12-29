"""Where a job stands: the six steps from part to printed jigs, each with its state, a one-line detail and the
command that does it. The job dashboard shows these; nothing here changes the job."""
from ..doc import tree
from . import jigsets
from ..geom.bbox import tight as _tbb  # noqa: E402

DONE, WARN, TODO, PROBLEM, OPTIONAL = "done", "warn", "todo", "problem", "optional"
# WARN: done, with warnings worth reading - it doesn't stop you going on. PROBLEM: an error to fix first.


class Step(object):
    def __init__(self, key, title, state, detail, command=None, button="", problems=()):
        self.key, self.title, self.state, self.detail = key, title, state, detail
        self.command, self.button, self.problems = command, button, list(problems)

    def __repr__(self):
        return "<Step %s %s: %s>" % (self.key, self.state, self.detail)


def _problems(objs):
    out = []
    for o in objs:
        for w in getattr(o, "Warnings", []) or []:
            if not w.startswith("INFO:"):
                out.append("%s: %s" % (o.Label, w))
    return out


def jigs_up_to_date(job):
    """True when the jigs match the program (same jig per family and side, same operations in each)."""
    try:
        grp, _ = jigsets.groups(job)
    except Exception:
        return False
    have = {j.GroupKey: [o.Name for o in j.Operations] for j in tree.jigs(job)}
    want = {k: [o.Name for o in v] for k, v in grp.items()}
    return have == want


def steps(job, checked=None):
    """The job's steps in order. checked: the last Check job result ([(level, text)]) if one was run."""
    out = []
    m = job.Model
    if m is None or not hasattr(m, "Shape") or m.Shape.isNull():
        out.append(Step("part", "Part", PROBLEM, "The job has no part - make a new job from your Body."))
        return out
    bb = _tbb(m.Shape)
    out.append(Step("part", "Part", DONE, "%s, %.1f x %.1f x %.1f mm" % (m.Label, bb.XLength, bb.YLength,
                                                                         bb.ZLength)))
    st = job.Stock
    if st is None or st.Shape.isNull():
        out.append(Step("stock", "Stock", PROBLEM, "No stock shape - choose what you start from.", "JM_EditStock",
                        "Choose stock..."))
    else:
        desc = st.CutList or st.StockType
        if st.FitWarning:
            out.append(Step("stock", "Stock", PROBLEM, desc, "JM_EditStock", "Change stock...",
                            ["Stock: " + st.FitWarning]))
        else:
            out.append(Step("stock", "Stock", DONE, desc, "JM_EditStock", "Change stock..."))
    ops = tree.active_operations(job)
    if not ops:
        out.append(Step("ops", "Operations", TODO, "None yet - let Jig Maker suggest them, or add your own from the "
                        "operation toolbars.", "JM_AddSuggested", "Add suggested..."))
    else:
        prob = _problems(ops)
        out.append(Step("ops", "Operations", WARN if prob else DONE,
                        "%d operation%s: %s" % (len(ops), "" if len(ops) == 1 else "s",
                                                ", ".join(o.Label for o in ops[:4]) + (" ..." if len(ops) > 4 else "")),
                        "JM_AddSuggested", "Add suggested...", prob))
    jigs = tree.jigs(job)
    if not ops:
        out.append(Step("jigs", "Jigs", TODO, "Made from the operations.", "JM_GenerateJigs", "Generate jigs"))
    elif not jigs:
        out.append(Step("jigs", "Jigs", TODO, "Not made yet.", "JM_GenerateJigs", "Generate jigs"))
    elif not jigs_up_to_date(job):
        out.append(Step("jigs", "Jigs", TODO, "Out of date - the operations changed since they were made.",
                        "JM_GenerateJigs", "Regenerate jigs"))
    else:
        prob = _problems(jigs)
        grams = 0.0
        for j in jigs:
            try:
                grams += float(str(j.Summary).split("~")[1].split(" g")[0])
            except (IndexError, ValueError):
                pass
        out.append(Step("jigs", "Jigs", WARN if prob else DONE,
                        "%d jig%s%s" % (len(jigs), "" if len(jigs) == 1 else "s",
                                        (", about %.0f g of filament" % grams) if grams else ""),
                        "JM_GenerateJigs", "Regenerate jigs", prob))
    if checked is None:
        out.append(Step("check", "Check", TODO, "Look everything over before printing.", "JM_CheckJob", "Check job"))
    else:
        errs = [m_ for lv, m_ in checked if lv == "error"]
        warns = [m_ for lv, m_ in checked if lv == "warn"]
        state = PROBLEM if errs else (WARN if warns else DONE)
        detail = ("%d error%s, %d warning%s" % (len(errs), "" if len(errs) == 1 else "s", len(warns),
                                                "" if len(warns) == 1 else "s")) if errs or warns else "No problems."
        out.append(Step("check", "Check", state, detail, "JM_CheckJob", "Check again", errs))
    out.append(Step("post", "Print & shop sheet", OPTIONAL, "STL files for your slicer and a setup sheet with every "
                    "step.", "JM_PostProcess", "Make STLs + sheet..."))
    return out


def next_step(steps_):
    """The first step that still needs doing (or None when everything is done)."""
    for s in steps_:
        if s.state in (TODO, PROBLEM):
            return s
    return steps_[-1] if steps_ and steps_[-1].state == OPTIONAL else None
