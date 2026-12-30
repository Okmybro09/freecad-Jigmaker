"""How Jig Maker objects look in the tree and 3D view, and which panel a double-click opens."""
import os

import FreeCADGui as Gui

from .. import paths


def has_problems(obj):
    """Warnings worth a badge in the tree (INFO lines don't count)."""
    ws = [w for w in (getattr(obj, "Warnings", None) or []) if not str(w).startswith("INFO:")]
    return bool(ws or getattr(obj, "FitWarning", ""))


def badged(icon_path):
    """The icon with a small warning triangle in the corner (made once, kept with the logs)."""
    try:
        from PySide import QtCore, QtGui
        from .. import log
        out = os.path.join(log.log_dir(), "icons", os.path.splitext(os.path.basename(icon_path))[0] + "_warn.png")
        if os.path.exists(out):
            return out
        os.makedirs(os.path.dirname(out), exist_ok=True)
        pm = QtGui.QIcon(icon_path).pixmap(64, 64)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        tri = QtGui.QPolygonF([QtCore.QPointF(48, 26), QtCore.QPointF(64, 62), QtCore.QPointF(32, 62)])
        p.setPen(QtGui.QPen(QtGui.QColor("#7a4a00"), 2))
        p.setBrush(QtGui.QColor("#f5a623"))
        p.drawPolygon(tri)
        p.setPen(QtGui.QPen(QtGui.QColor("black"), 4))
        p.drawLine(QtCore.QPointF(48, 36), QtCore.QPointF(48, 50))
        p.drawPoint(QtCore.QPointF(48, 56))
        p.end()
        pm.save(out)
        return out
    except Exception:
        return icon_path


class _VP(object):
    ICON = "Workbench.svg"
    PANEL = None            # name of the task panel class in gui.panels (double-click opens it)
    COLOR = None
    TRANSPARENCY = None

    def __init__(self, vobj):
        vobj.Proxy = self
        self.Object = vobj.Object
        try:
            if self.COLOR:
                vobj.ShapeColor = self.COLOR
            if self.TRANSPARENCY is not None:
                vobj.Transparency = self.TRANSPARENCY
        except Exception:
            pass

    def attach(self, vobj):
        self.Object = vobj.Object
        self.ViewObject = vobj

    def icon_name(self):
        return self.ICON

    def getIcon(self):
        path = paths.icon(self.icon_name())
        try:
            if has_problems(self.Object):
                return badged(path)
        except Exception:
            pass
        return path

    def updateData(self, obj, prop):
        if prop in ("Warnings", "FitWarning"):        # badge on / off in the tree
            try:
                self.ViewObject.signalChangeIcon()
            except Exception:
                pass

    def setEdit(self, vobj, mode=0):
        if mode != 0 or self.PANEL is None:
            return None
        from . import panels
        Gui.Control.showDialog(getattr(panels, self.PANEL)(vobj.Object))
        return True

    def unsetEdit(self, vobj, mode=0):
        if mode != 0 or self.PANEL is None:
            return None
        Gui.Control.closeDialog()
        return True

    def doubleClicked(self, vobj):
        if self.PANEL is None:
            return False
        Gui.ActiveDocument.setEdit(vobj.Object, 0)
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None

    __getstate__ = dumps

    def __setstate__(self, state):
        return None


class VPJob(_VP):
    ICON, PANEL = "Job.svg", "JobPanel"


class VPStock(_VP):
    """The stock is a see-through box round the part. Clicks go through it to the part (so you can pick the
    part's faces and holes); open the stock from the tree or the job dashboard."""
    ICON, PANEL, COLOR, TRANSPARENCY = "Stock.svg", "StockPanel", (0.75, 0.75, 0.75), 80

    def __init__(self, vobj):
        _VP.__init__(self, vobj)
        try:
            vobj.DisplayMode = "Flat Lines"
        except Exception:
            pass
        click_through(vobj)

    def attach(self, vobj):
        _VP.attach(self, vobj)
        click_through(vobj)              # also for files saved before this


def click_through(vobj, on=True):
    """Clicks in the 3D view pass through this object to whatever is behind it."""
    try:
        vobj.Selectable = not on
    except Exception:
        pass


class VPPreview(_VP):
    """Modify jobs: what comes off, red on the part. Clicks go through it (you pick faces on the part)."""
    ICON, COLOR, TRANSPARENCY = "Stock.svg", (0.85, 0.15, 0.12), 15

    def __init__(self, vobj):
        _VP.__init__(self, vobj)
        click_through(vobj)

    def attach(self, vobj):
        _VP.attach(self, vobj)
        click_through(vobj)


class VPSimulation(_VP):
    ICON, COLOR = "Simulate.svg", (0.55, 0.65, 0.85)


class VPJig(_VP):
    ICON, PANEL, COLOR = "Setup.svg", "JigPanel", (1.0, 0.55, 0.1)


class VPSvgPlate(_VP):
    ICON, COLOR = "Svg.svg", (0.72, 0.75, 0.78)


class VPOperation(_VP):
    ICON, PANEL, COLOR, TRANSPARENCY = "OpDrill.svg", "OperationPanel", (0.85, 0.15, 0.15), 50

    def icon_name(self):
        try:
            return type(self.Object.Proxy).ICON
        except Exception:
            return self.ICON
