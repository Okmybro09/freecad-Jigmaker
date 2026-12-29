"""Robustness sweep: every workflow part through advise / generate / restore / check / shop steps / post,
in mm and in inch, looking for crashes, check errors, leftover template text and mm in inch steps.

Run:  PYTHONPATH=tests/occ_shim:. python3 tests/robustness_sweep.py      (ONLY=name1,name2 to pick)
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import os
import re
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
sys.argv = sys.argv[:1]
import workflows as wf  # noqa: E402
from workflows import App, jm  # noqa: E402
from jigmaker import errors as ERR  # noqa: E402

issues = []
only = os.environ.get("ONLY")
JUNK = re.compile(r"\bNone\b|%\(|%s|%d|\{\w*\}|\bnan\b")
MM = re.compile(r"\b\d+(?:\.\d+)? ?mm\b(?! \()(?!\))")


def note(nm, what, detail=""):
    issues.append((nm, what, str(detail)[:300]))
    print("  !!", nm, what, str(detail)[:300], flush=True)


for nm, fn in wf.WORKFLOWS:
    if only and nm not in only.split(","):
        continue
    t0 = time.time()
    try:
        doc = App.newDocument(nm)
        job, _ = fn(doc)
        doc.recompute()
    except Exception:
        note(nm, "build", traceback.format_exc())
        continue
    try:
        jm.advise(job)
        jm.suggestion_groups(job)
    except Exception:
        note(nm, "advisor crash", traceback.format_exc())
    try:
        jm.generate(job)
        doc.recompute()
    except Exception:
        note(nm, "generate crash", traceback.format_exc())
        continue
    for o in list(doc.Objects):                   # what reopening a saved file does
        pr = getattr(o, "Proxy", None)
        if pr is not None and hasattr(pr, "onDocumentRestored"):
            try:
                pr.onDocumentRestored(o)
            except Exception:
                note(nm, "restore crash %s" % o.Label, traceback.format_exc())
    for units in ("mm", "inch"):
        try:
            job.SheetUnits = units
            msgs = jm.check(job)
            steps = jm.shop_steps(job)
            lines = [m for _, m in msgs] + list(steps) + [l for o in jm.operations(job) for l in o.Program]
            bad = [t for t in lines if JUNK.search(t)]
            if bad:
                note(nm, "template junk in text (%s)" % units, bad[:2])
            if units == "inch":
                hits = MM.findall(" ".join(steps))
                if hits:
                    note(nm, "mm in inch shop steps", hits[:6])
            for lvl, m in msgs:            # every problem has a code, and a specific one
                if lvl in ("error", "warn"):
                    c = ERR.CODE_RE.match(m)
                    if c is None:
                        note(nm, "problem without a code", m)
                    elif c.group(0) in ("JM-E900", "JM-W900"):
                        note(nm, "only a fallback code", m)
            errs = [m for lvl, m in msgs if lvl == "error"]
            if errs:
                note(nm, "check errors (%s)" % units, errs[:2])
            path, files = jm.post(job, tempfile.mkdtemp())
            if "Traceback" in open(path, encoding="utf-8").read():
                note(nm, "traceback in sheet")
        except Exception:
            note(nm, "units %s crash" % units, traceback.format_exc())
    job.SheetUnits = "mm"
    print("%-32s %.1fs" % (nm, time.time() - t0), flush=True)

print("\n==== %d issues" % len(issues))
for i in issues:
    print(i[0], "|", i[1], "|", i[2][:200].replace("\n", " "))
sys.exit(1 if issues else 0)
