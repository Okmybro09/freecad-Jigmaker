"""Errors: remembered for the problem report, written to a log file, shown in FreeCAD's Report view."""
import datetime
import os
import traceback

LOG_NAME = "last_errors.txt"
_errors = []          # this session's errors, newest last


def version():
    try:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        txt = open(os.path.join(here, "package.xml"), encoding="utf-8").read()
        return txt.split("<version>")[1].split("</version>")[0]
    except Exception:
        return "?"


def log_dir():
    try:
        import FreeCAD as App
        d = os.path.join(App.getUserAppDataDir(), "JigMaker")
    except Exception:
        d = os.path.expanduser("~/.jigmaker")
    if not os.path.isdir(d):
        try:
            os.makedirs(d)
        except OSError:
            pass
    return d


def record(where, exc=None):
    """Remember an error (with its traceback) and write it to the log. Returns the text."""
    from . import errors
    tb = traceback.format_exc() if exc is not None else ""
    code = errors.crash_code(exc) if exc is not None else "JM-E900"
    text = "[%s] %s %s: %s\n%s" % (datetime.datetime.now().strftime("%H:%M:%S"), code, where, exc, tb)
    _errors.append(text)
    del _errors[:-20]
    try:
        with open(os.path.join(log_dir(), LOG_NAME), "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    try:
        import FreeCAD as App
        App.Console.PrintError("Jig Maker %s - %s: %s\n%s" % (code, where, exc, tb))
    except Exception:
        pass
    return text


def recent():
    if _errors:
        return list(_errors)
    try:
        with open(os.path.join(log_dir(), LOG_NAME), encoding="utf-8") as f:
            return [f.read()[-4000:]]
    except OSError:
        return []


def warn(text):
    try:
        import FreeCAD as App
        App.Console.PrintWarning("Jig Maker: %s\n" % text)
    except Exception:
        pass
