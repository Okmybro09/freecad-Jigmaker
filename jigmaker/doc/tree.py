"""Finding things in a job: every proxy has a ROLE ('job', 'stock', 'operation', 'jig', 'simulation')."""


def role(obj):
    return getattr(getattr(obj, "Proxy", None), "ROLE", None)


def find_job(obj):
    """The job that owns obj (or obj itself)."""
    if obj is None:
        return None
    if role(obj) == "job":
        return obj
    for p in getattr(obj, "InList", []) or []:
        if role(p) == "job":
            return p
    return None


def jobs(doc):
    return [o for o in doc.Objects if role(o) == "job"] if doc is not None else []


def operations(job):
    return [o for o in job.Group if role(o) == "operation"] if job is not None else []


def active_operations(job):
    return [o for o in operations(job) if getattr(o, "Active", True)]


def jigs(job):
    return [o for o in job.Group if role(o) == "jig"] if job is not None else []


def simulation(job):
    return next((o for o in job.Group if role(o) == "simulation"), None) if job is not None else None


def jig_number(jig):
    """'J3': the jig's number in its job's set (engraved, and used on the sheet)."""
    job = find_job(jig)
    js = jigs(job)
    return "J%d" % (js.index(jig) + 1) if jig in js else ""
