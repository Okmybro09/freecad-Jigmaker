"""Jig Maker from a script or macro (and the tests):

    import jigmaker.api as jm
    job = jm.new_job(part)                       # part + stock only
    jm.set_stock(job, StockType="Standard stock (catalog)", Catalog="Inch", Profile="Flat bar")
    jm.add_suggested(job)                        # or jm.add(job, "Drill"), jm.add(job, "Saw cut", faces=[...])
    jm.generate(job)                             # the jigs
    for level, text in jm.check(job): print(level, text)
    jm.post(job, "/some/folder")                 # STLs + setup sheet
"""
from .doc import job as _job
from .doc import operations as _ops
from .doc import simulation as _sim
from .doc import svgplate as _svg
from .doc import tree as _tree
from .plan import advisor as _advisor
from .plan import check as _check
from .plan import jigsets as _jigsets
from .plan import leftover as _leftover
from .plan import program as _program
from .plan import shopsteps as _shopsteps

KINDS = [k.KIND for k in _ops.KINDS]
find_job = _tree.find_job
operations = _tree.operations
jigs = _tree.jigs
add = _program.add
remove = _program.remove
move = _program.move
set_tool = _program.set_tool
auto_program = _program.auto_program
generate = _jigsets.generate
check = _check.check_job
shop_steps = _shopsteps.steps
advise = _advisor.advise
suggestion_groups = _advisor.groups
add_suggested = _advisor.add_suggested
leftover = _leftover.summary
simulate = _sim.simulate
svg_plate = _svg.make


def new_job(part, doc=None, mode="Manufacture", changes=()):
    """A job for the part. mode="Modify" + changes (face names on the finished part, one per change is enough):
    changing a part you already have."""
    return _job.make(part, doc, mode=mode, changes=changes)


def modify_job(part, changes, doc=None, longer=()):
    """A Modify job: changes = face names on the finished part (one per change is enough); longer = [(side, mm)]
    where the part you have is longer now (an end to saw off)."""
    j = _job.make(part, doc, mode="Modify", changes=changes)
    for side, mm in longer:
        _job.set_longer(j, side, mm)
    return j


def set_stock(job, **props):
    for k, v in props.items():
        setattr(job.Stock, k, v)
    job.Document.recompute()
    return job.Stock


def post(job, folder):
    """STL per printed piece + extras + setup sheet. Returns (sheet path, file names)."""
    from .output import post as _post
    return _post.post_process(job, folder)
