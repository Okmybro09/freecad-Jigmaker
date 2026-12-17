"""Small GUI helpers shared by the commands and panels."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:          # FreeCAD's PySide shim: widgets live in QtGui
    QtWidgets = QtGui

from .. import errors, log
from ..doc import props as P
from ..doc import tree

__all__ = ["App", "Gui", "QtCore", "QtGui", "QtWidgets", "msg", "run", "selected_job", "picked_faces", "guarded"]
PARAMS = "User parameter:BaseApp/Preferences/Mod/JigMaker"


def status(text, ms=30000):
    """A quiet hint in FreeCAD's status bar (e.g. what to do next) - never a pop-up."""
    try:
        Gui.getMainWindow().statusBar().showMessage("Jig Maker - " + text, ms)
    except Exception:
        pass


def msg(text, title="Jig Maker", code=None):
    """A message box. With a code (JM-U501...) it shows the code and a Copy code button."""
    if not code:
        QtWidgets.QMessageBox.information(Gui.getMainWindow(), title, text)
        return
    box = QtWidgets.QMessageBox(Gui.getMainWindow())
    box.setIcon(QtWidgets.QMessageBox.Information)
    box.setWindowTitle(title)
    box.setText("%s\n\nCode: %s" % (text, code))
    box.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    copy = box.addButton("Copy code", QtWidgets.QMessageBox.ActionRole)
    box.addButton(QtWidgets.QMessageBox.Ok)
    run(box)
    if box.clickedButton() == copy:
        QtWidgets.QApplication.clipboard().setText("%s %s" % (code, text))


def run(dlg):
    """Show a dialog modally (exec in Qt 6, exec_ in Qt 5)."""
    return (getattr(dlg, "exec", None) or getattr(dlg, "exec_"))()


def selected_job():
    """The job of what's selected (a job, anything in it, or the part / a face of it); else the only job."""
    doc = App.ActiveDocument
    jobs = tree.jobs(doc)
    sel = Gui.Selection.getSelection()
    for o in sel:
        j = tree.find_job(o)
        if j is not None:
            return j
    for o in sel:
        root = P.part_root(o)
        mine = [j for j in jobs if j.Model is not None and (j.Model is o or j.Model is root)]
        if mine:
            return mine[0]
    return jobs[0] if len(jobs) == 1 else None


def picked_faces(model):
    """[(face name on model.Shape, face)] picked in the 3D view - on the Body, its Tip, or a feature inside it."""
    out, seen = [], set()
    if model is None:
        return out
    for sel in Gui.Selection.getSelectionEx():
        o = sel.Object
        if o != model and P.part_root(o) != model:
            continue
        direct = o == model or getattr(model, "Tip", None) == o
        names = list(getattr(sel, "SubElementNames", []) or [])
        subs = list(getattr(sel, "SubObjects", []) or []) + [None] * len(names)
        for name, sub in zip(names, subs):
            nm = name.split(".")[-1]
            if not nm.startswith("Face"):
                continue
            if not direct:
                nm = ""
                if sub is not None:             # the pick may come in the part's own or the 3D view's coordinates
                    nm = P.match_face(model.Shape, sub) or P.match_face(P.part_shape(model), sub) or ""
            elif sub is None:
                try:
                    sub = model.Shape.Faces[int(nm[4:]) - 1]
                except (ValueError, IndexError, AttributeError):
                    sub = None
            if nm and nm not in seen:
                seen.add(nm)
                out.append((nm, sub))
    return out


def guarded(where, fn):
    """A command's Activated(): an error becomes a readable dialog + a log entry, and no transaction is left
    half-open."""
    def wrapped(*a, **k):
        try:
            return fn(*a, **k)
        except Exception as ex:
            text = log.record(where, ex)
            code = errors.crash_code(ex)
            try:
                if App.ActiveDocument is not None:
                    App.ActiveDocument.abortTransaction()
            except Exception:
                pass
            show_error(where, ex, text, code)
    return wrapped


def show_error(where, ex, text, code=None):
    code = code or errors.crash_code(ex)
    try:
        box = QtWidgets.QMessageBox(Gui.getMainWindow())
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setWindowTitle("Jig Maker - something went wrong (%s)" % code)
        box.setText("<b>%s</b> failed:<br>%s<br><br>Error code: <b><tt>%s</tt></b><br><br>"
                    "<b>Copy code</b> copies just the code and message; <b>Copy report</b> copies everything needed "
                    "to fix it - paste either to whoever is helping you."
                    % (where, str(ex).replace("<", "&lt;"), code))
        box.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        box.setDetailedText(text)
        copy_code = box.addButton("Copy code", QtWidgets.QMessageBox.ActionRole)
        copy = box.addButton("Copy report", QtWidgets.QMessageBox.ActionRole)
        box.addButton(QtWidgets.QMessageBox.Close)
        run(box)
        if box.clickedButton() == copy_code:
            QtWidgets.QApplication.clipboard().setText("%s %s failed: %s" % (code, where, ex))
        elif box.clickedButton() == copy:
            from ..plan import check
            QtWidgets.QApplication.clipboard().setText(check.problem_report())
    except Exception:
        pass


def param():
    return App.ParamGet(PARAMS)
