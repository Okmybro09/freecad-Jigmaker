"""Task panels: an operation (tool, side, holes / faces you click on the part), a jig (fit and look), the stock,
and the tool library."""
import FreeCAD as App
import Part

from ..doc import operations as OPS
from ..doc import tree
from ..doc import stock as STK
from ..geom import holes as H
from ..geom.faces import describe_face, side_name
from ..plan import jigsets, program
from ..plan import threads as THR
from ..shop import catalog as C, tools as TL
from ..geom import stock as GS
from .. import errors, paths
from . import fields
from .common import Gui, QtCore, QtGui, QtWidgets, picked_faces, run
from .threadpic import section_pixmap
from ..doc.props import part_shape

NUMERIC = ("App::PropertyLength", "App::PropertyDistance", "App::PropertyAngle", "App::PropertyFloat",
           "App::PropertyInteger")


UNIT_TYPES = ("App::PropertyLength", "App::PropertyDistance", "App::PropertyAngle")


def _units(obj):
    """The job's sheet units ('mm' / 'inch') for an op, a jig, the stock or the job itself."""
    try:
        from jigmaker.doc import tree
        j = obj if hasattr(obj, "SheetUnits") else tree.find_job(obj)
        return getattr(j, "SheetUnits", "mm") or "mm"
    except Exception:
        return "mm"


def quantity_box(obj, prop):
    """FreeCAD's own unit-aware number box (follows your unit preference, takes expressions like =6.35*2);
    None outside FreeCAD. Settings where 0 means 'Auto' keep a plain box so they can show the word."""
    loader = getattr(Gui, "UiLoader", None)
    if loader is None:
        return None
    try:
        w = loader().createWidget("Gui::QuantitySpinBox")
        if w is None:
            return None
        typ = obj.getTypeIdOfProperty(prop)
        v = getattr(obj, prop)
        w.setProperty("unit", "deg" if typ == "App::PropertyAngle" else "mm")
        w.setProperty("minimum", -1000.0 if typ == "App::PropertyDistance" else 0.0)
        w.setProperty("maximum", 1000.0)
        w.setProperty("rawValue", float(getattr(v, "Value", v)))
        return w
    except Exception:
        return None


def length_input(mm=0.0):
    """A length entry: FreeCAD's own unit-aware box (takes 3/4 in, =20+5...), or a plain mm box outside FreeCAD."""
    loader = getattr(Gui, "UiLoader", None)
    if loader is not None:
        try:
            w = loader().createWidget("Gui::QuantitySpinBox")
            if w is not None:
                w.setProperty("unit", "mm")
                w.setProperty("minimum", 0.0)
                w.setProperty("maximum", 5000.0)
                w.setProperty("rawValue", float(mm))
                return w
        except Exception:
            pass
    w = QtWidgets.QDoubleSpinBox()
    w.setDecimals(2)
    w.setRange(0.0, 5000.0)
    w.setSuffix(" mm")
    w.setValue(float(mm))
    return w


def length_value(w):
    """mm from length_input()."""
    if is_quantity_box(w):
        v = w.property("rawValue")
        return float(getattr(v, "Value", v) or 0.0)
    return float(w.value())


def is_quantity_box(w):
    try:
        return w.metaObject().className() == "Gui::QuantitySpinBox"
    except Exception:
        return False


def editor(obj, prop, on_change=None):
    """A widget for one property: tick box, drop-down or number box (with the property's tooltip)."""
    typ = obj.getTypeIdOfProperty(prop)
    if typ == "App::PropertyBool":
        w = QtWidgets.QCheckBox()
        w.setChecked(bool(getattr(obj, prop)))
        sig = w.toggled
    elif typ == "App::PropertyEnumeration":
        w = QtWidgets.QComboBox()
        w.addItems(obj.getEnumerationsOfProperty(prop))
        w.setCurrentIndex(max(0, w.findText(getattr(obj, prop))))
        sig = w.currentIndexChanged
    elif typ == "App::PropertyInteger":
        w = QtWidgets.QSpinBox()
        w.setRange(0, 1000)
        w.setValue(int(getattr(obj, prop)))
        sig = w.valueChanged
    elif typ in UNIT_TYPES and not fields.zero_text(obj.getDocumentationOfProperty(prop), prop) and \
            quantity_box(obj, prop) is not None:
        w = quantity_box(obj, prop)
        sig = w.editingFinished
    else:
        w = QtWidgets.QDoubleSpinBox()
        w.setDecimals(1 if typ == "App::PropertyAngle" else 2)
        w.setRange(-1000.0 if typ == "App::PropertyDistance" else 0.0, 1000.0)
        w.setSingleStep(1.0 if typ == "App::PropertyAngle" else 0.1)
        w.setSuffix(fields.unit(typ))
        v = getattr(obj, prop)
        w.setValue(float(getattr(v, "Value", v)))
        sig = w.valueChanged
    tip = obj.getDocumentationOfProperty(prop)
    if isinstance(w, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
        zero = fields.zero_text(tip, prop)
        if zero and w.minimum() == 0:
            w.setSpecialValueText(zero)
    w.setToolTip(tip)
    if on_change is not None:
        sig.connect(lambda *_: on_change())
    return w


def add_row(form, obj, prop, widget):
    """A labelled row: plain-English label (hover it, or the field, for the full explanation)."""
    lbl = QtWidgets.QLabel(fields.label(prop))
    lbl.setToolTip(widget.toolTip())
    if isinstance(widget, QtWidgets.QCheckBox):
        widget.setText(fields.label(prop))
        form.addRow(widget)
    else:
        form.addRow(lbl, widget)


def flag(x):
    """A Qt flag / enum as a plain int (Qt 5: int(x); Qt 6 / PySide6: x.value)."""
    try:
        return int(x)
    except TypeError:
        return int(x.value)


def task_box(title, icon=None):
    """One of FreeCAD's task boxes: a widget whose window title and icon become the box's title bar (FreeCAD
    draws it and lets you fold it, like every other workbench's panels)."""
    w = QtWidgets.QWidget()
    w.setWindowTitle(title)
    if icon:
        w.setWindowIcon(QtGui.QIcon(paths.icon(icon)))
    return w


class Section(QtWidgets.QWidget):
    """A task box with a form layout (label | field rows)."""

    def __init__(self, title, icon=None):
        QtWidgets.QWidget.__init__(self)
        self.setWindowTitle(title)
        if icon:
            self.setWindowIcon(QtGui.QIcon(paths.icon(icon)))
        self.form = QtWidgets.QFormLayout(self)
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.AllNonFixedFieldsGrow)


def problems_html(warnings):
    """Warnings as coloured lines, each with its error code."""
    out = []
    for w in warnings:
        if w.startswith("INFO:"):
            out.append("<span style='color:#555'>%s</span>" % w[5:].strip())
        else:
            t = errors.tag(w, "warn").replace("<", "&lt;")
            code, _, rest = t.partition(" ")
            out.append("<span style='color:#b36b00'>&#9888; <tt><b>%s</b></tt> %s</span>" % (code, rest))
    return "<br>".join(out)


def _same(old, new):
    old = getattr(old, "Value", old)
    if isinstance(new, float) or isinstance(old, float):
        try:
            return abs(float(old) - float(new)) < 1e-9
        except (TypeError, ValueError):
            return False
    return old == new


def write(obj, widgets):
    """The panel's fields into the object - only those that changed (setting a property marks the object, and
    for some properties the whole job, for recompute: OK on a panel took seconds in a big job)."""
    for p, w in widgets.items():
        try:
            if isinstance(w, QtWidgets.QComboBox):
                v = w.currentText()
            elif isinstance(w, QtWidgets.QCheckBox):
                v = w.isChecked()
            elif is_quantity_box(w):
                v = float(w.property("rawValue"))
            else:
                v = w.value()
            if not _same(getattr(obj, p), v):
                setattr(obj, p, v)
        except Exception:
            pass


class LivePick(object):
    """While a panel is open, a click on the part in the 3D view is handed to the panel's live_pick(). Our own
    highlighting doesn't count (select_quietly)."""
    _observer = None
    _quiet = False
    _pending = False
    _blockers = ()

    def _pass_through(self, on):
        """While picking: jigs, operation previews and the simulation (which can sit in front of the part)
        let clicks through to the part; put back afterwards. The stock always lets clicks through."""
        if on:
            from ..doc import tree
            job = tree.find_job(self.obj)
            objs = [] if job is None else list(tree.jigs(job)) + list(tree.operations(job))
            sim = None if job is None else tree.simulation(job)
            if sim is not None:
                objs.append(sim)
            saved = []
            for o in objs:
                vo = getattr(o, "ViewObject", None)
                if vo is not None and getattr(vo, "Selectable", False):
                    try:
                        vo.Selectable = False
                        saved.append(vo)
                    except Exception:
                        pass
            self._blockers = saved
        else:
            for vo in self._blockers:
                try:
                    vo.Selectable = True
                except Exception:
                    pass
            self._blockers = ()

    def watch_selection(self):
        add = getattr(Gui.Selection, "addObserver", None)
        if add is None or self._observer is not None:
            return
        self._pass_through(True)
        panel = self

        class _Obs(object):
            def addSelection(self, doc, obj, sub, pnt):
                try:
                    panel.on_pick(sub)
                except RuntimeError:          # the panel was closed without OK / Cancel: its widgets are gone
                    panel.unwatch()

        self._observer = _Obs()
        try:
            add(self._observer)
        except Exception:
            self._observer = None

    def unwatch(self):
        self._pass_through(False)
        if self._observer is not None:
            try:
                Gui.Selection.removeObserver(self._observer)
            except Exception:
                pass
            self._observer = None

    def on_pick(self, sub):
        if self._quiet or not self.live_enabled() or "Face" not in str(sub or ""):
            return
        if not hasattr(self, "_clicked") or not self._pending:
            self._clicked = []
        self._clicked.append(str(sub).split(".")[-1])          # the face just clicked (toggles it)
        if not self._pending:              # read the selection once FreeCAD has finished updating it
            self._pending = True
            QtCore.QTimer.singleShot(0, self.take_live_pick)

    def take_live_pick(self):
        self._pending = False
        try:
            self.live_pick()
        except Exception as ex:
            self.info.setText("Could not use that pick: %s" % ex)

    def select_quietly(self, names):
        self._quiet = True
        try:
            Gui.Selection.clearSelection()
            for nm in names:
                Gui.Selection.addSelection(self.obj.Model, nm)
        finally:
            self._quiet = False

    def live_enabled(self):
        return False

    def live_pick(self):
        pass


NEW_OPS = set()       # names of operations just added from the toolbar / menu: Cancel on their first panel removes them


def _drop_new(doc_name, name):
    try:
        d = App.getDocument(doc_name)
        o = d.getObject(name)
        job = tree.find_job(o) if o is not None else None
        if o is not None and job is not None:
            program.remove(job, o)
            d.recompute()
    except Exception:
        pass


class _Panel(object):
    """Edit in a transaction: OK commits, Cancel rolls back (and Cancel on a just-added operation removes it, like
    any FreeCAD feature cancelled straight after you make it)."""
    TITLE = "Edit"

    def _begin(self, obj):
        # (not open(obj): FreeCAD calls a task panel's own open() with no arguments as it shows it)
        self.obj = obj
        self.doc = obj.Document
        self.doc.openTransaction(self.TITLE)
        self._snapshot = {}             # Cancel puts these back even if the undo stack can't
        for k in obj.PropertiesList:
            try:
                v = getattr(obj, k)
                if isinstance(v, (str, int, float, bool)) or \
                        (isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v)):
                    self._snapshot[k] = list(v) if isinstance(v, (list, tuple)) else v
            except Exception:
                pass
        self.form = []          # FreeCAD shows each widget in this list as its own task box
        self.lay = None
        self.widgets = {}

    ICON = "Workbench.svg"

    def box(self, title, icon=None):
        """Start a new task box; later widgets go into it (self.lay)."""
        w = task_box(title, icon)
        self.lay = QtWidgets.QVBoxLayout(w)
        self.form.append(w)
        return w

    def section(self, title, icon=None):
        sec = Section(title, icon)
        self.form.append(sec)
        return sec

    def add_header(self, title, text=""):
        """The first task box: what this is, then what you'll get and any problems (self.info)."""
        self.box(title, self.ICON)
        if text:
            head = QtWidgets.QLabel(text)
            head.setWordWrap(True)
            self.lay.addWidget(head)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.lay.addWidget(self.info)

    def add_info(self):
        if not hasattr(self, "info"):
            self.add_header(self.obj.Label)

    def getStandardButtons(self):
        """FreeCAD's own OK / Apply / Cancel row (Apply updates the 3D view without closing)."""
        B = QtWidgets.QDialogButtonBox
        return flag(B.Ok) | flag(B.Apply) | flag(B.Cancel)

    def clicked(self, button):
        if flag(button) == flag(QtWidgets.QDialogButtonBox.Apply):
            self.apply()

    def close(self, commit):
        if hasattr(self, "unwatch"):
            self.unwatch()
        if commit:
            self.apply()
            self.after_ok()
            self.doc.commitTransaction()
        else:
            self.doc.abortTransaction()
            for k, v in self._snapshot.items():
                try:
                    if getattr(self.obj, k) != v:
                        setattr(self.obj, k, v)
                except Exception:
                    pass
            self.doc.recompute()
        Gui.ActiveDocument.resetEdit()
        name = getattr(self.obj, "Name", None)
        if name in NEW_OPS:
            NEW_OPS.discard(name)
            if not commit:                          # after the panel has gone
                QtCore.QTimer.singleShot(0, lambda d=self.doc.Name, n=name: _drop_new(d, n))
        return True

    def accept(self):
        return self.close(True)

    def reject(self):
        return self.close(False)

    def after_ok(self):
        pass

    def apply(self):
        pass


# ====================================================================== operation

class OperationPanel(_Panel, LivePick):
    """One operation: tool, side, settings, and the holes / faces it works on (click them on the part)."""
    TITLE = "Edit operation"

    def __init__(self, obj):
        self._begin(obj)
        self.cls = type(obj.Proxy)
        self.holes = H.find_holes(part_shape(obj.Model)) if self.cls.HOLES and obj.Model is not None else []
        title = obj.Label if self.cls.KIND.lower() in obj.Label.lower() else "%s (%s)" % (obj.Label, self.cls.KIND)
        self.ICON = self.cls.ICON
        self.add_header(title, self.cls.HELP + " <i>In the 3D view, the see-through red shape is the metal this "
                               "operation takes off - it follows the part and can't be moved by hand.</i>")
        sec = self.section("Tool and settings", "Library.svg")
        tl = QtWidgets.QHBoxLayout()
        self.tool = QtWidgets.QComboBox()
        tl.addWidget(self.tool, 1)
        lib = QtWidgets.QPushButton("Library...")
        lib.setToolTip("Tool library: the hand tools you own")
        lib.clicked.connect(self._library)
        tl.addWidget(lib)
        sec.form.addRow("Tool", tl)
        self.hole_list = self.face_list = None       # before _fill_tools: choosing a tool refreshes these
        self.thread_pic = None
        # a tool picked for you (none yet, a guess, the last one used) follows the holes you pick
        self._auto_tool = not self.obj.ToolName or self.obj.Name in program.AUTO_TOOL
        self._fill_tools()
        self.tool.currentIndexChanged.connect(self._tool_changed)
        for p in ["Direction"] + [f[1] for f in self.cls.FIELDS if f[0] != "App::PropertyStringList"]:
            self.widgets[p] = editor(obj, p, self._fill_holes if p == "Direction" and self.cls.HOLES else None)
            add_row(sec.form, obj, p, self.widgets[p])
        if self.cls.HOLES:
            self._hole_box()
            if "Tap" in self.cls.TOOL_KINDS and any(h.thread for h in self.holes):
                self._thread_box()
        if self.cls.FACES_HELP:
            self._face_box()
        self.add_info()
        self._show_status()
        if self.cls.HOLES:
            self._fill_holes()
        self._show_thread()
        if self.hole_list is not None or self.face_list is not None:
            self.watch_selection()

    # ---------------------------------------------------------------- tools
    def _fill_tools(self):
        job = tree.find_job(self.obj)
        self.tools = [t for t in program.job_tools(job) if t["kind"] in self.cls.TOOL_KINDS]
        self.tool.blockSignals(True)
        self.tool.clear()
        names = [] if self.cls.TOOL_REQUIRED else ["(match automatically)"]
        self.tool.addItems(names + ["%s   %s" % (t["name"], TL.describe(t)) for t in self.tools])
        idx = next((i for i, t in enumerate(self.tools) if t["name"] == self.obj.ToolName), None)
        off = 0 if self.cls.TOOL_REQUIRED else 1
        self.tool.setCurrentIndex(idx + off if idx is not None else 0)
        self.tool.blockSignals(False)
        if self.cls.TOOL_REQUIRED and not self.obj.ToolName and self.tools:
            # a new op with no tool yet: the one that fits its holes, else the first in the list
            self._select_tool(program.tool_for_holes(tree.find_job(self.obj), self.cls,
                                                     list(getattr(self.obj, "Holes", []) or []))
                              or self._current_tool())

    def _select_tool(self, t):
        """Show tool t in the drop-down and give it to the op (quietly: no refresh of the lists)."""
        if t is None:
            return
        idx = next((i for i, x in enumerate(self.tools) if x["name"] == t["name"]), None)
        if idx is None:
            return
        self.tool.blockSignals(True)
        self.tool.setCurrentIndex(idx + (0 if self.cls.TOOL_REQUIRED else 1))
        self.tool.blockSignals(False)
        program.set_tool(self.obj, t, remember=False)     # a guess isn't "the tap you last used"
        program.AUTO_TOOL.add(self.obj.Name)

    def _rematch_tool(self):
        """After you tick / click holes: a tool Jig Maker picked (not you) switches to the one that fits them."""
        if not (self._auto_tool and self.cls.TOOL_REQUIRED):
            return
        t = program.tool_for_holes(tree.find_job(self.obj), self.cls, list(getattr(self.obj, "Holes", []) or []))
        if t is not None and t["name"] != self.obj.ToolName:
            self._select_tool(t)
            self._show_thread()

    def _current_tool(self):
        i = self.tool.currentIndex() - (0 if self.cls.TOOL_REQUIRED else 1)
        return self.tools[i] if 0 <= i < len(self.tools) else None

    def _tool_changed(self, *_):
        self._auto_tool = False                      # you chose it: picks no longer change it
        program.AUTO_TOOL.discard(self.obj.Name)
        program.set_tool(self.obj, self._current_tool())
        if self.hole_list is not None:
            self._fill_holes()
        self._show_thread()

    def _library(self):
        ToolLibraryDialog(Gui.getMainWindow()).run()
        self._fill_tools()

    # ---------------------------------------------------------------- holes
    def _hole_box(self):
        self.box("Holes", "OpDrill.svg")
        hl = self.lay
        self.auto = QtWidgets.QCheckBox("Auto (every hole modelled as this thread on this side)" if "Tap" in
                                        self.cls.TOOL_KINDS else "Auto (every suitable hole on this side)")
        if "Tap" in self.cls.TOOL_KINDS:
            self.auto.setToolTip("Untick it to tap ANY hole you can drill: tick it in the list or click it on the "
                                 "part - it's drilled at the tap drill size and tapped")
        self.auto.setChecked(self.obj.HoleSelection == "Auto")
        self.auto.toggled.connect(lambda *_: self._fill_holes())
        hl.addWidget(self.auto)
        self.hole_list = QtWidgets.QListWidget()
        self.hole_list.setMinimumHeight(110)
        self.hole_list.itemChanged.connect(self._hole_ticked)
        self.hole_list.currentRowChanged.connect(self._highlight_hole)
        hl.addWidget(self.hole_list)
        self.hole_pick = QtWidgets.QCheckBox("Click hole walls on the part to tick them")
        self.hole_pick.setChecked(True)
        hl.addWidget(self.hole_pick)
        b = QtWidgets.QPushButton("Use holes selected in 3D")
        b.clicked.connect(self._holes_from_selection)
        hl.addWidget(b)

    def _write_quiet(self):
        write(self.obj, self.widgets)
        if self.hole_list is not None:
            sel = "Auto" if self.auto.isChecked() else "Manual"
            if self.obj.HoleSelection != sel:
                self.obj.HoleSelection = sel

    def _fill_holes(self):
        self._write_quiet()
        on = ({h.key for h, *_ in self.obj.Proxy.selected(self.obj)} if self.auto.isChecked()
              else set(self.obj.Holes))
        self.hole_list.blockSignals(True)
        self.hole_list.clear()
        for i, h in enumerate(self.holes):
            th = getattr(h, "thread", None)
            it = QtWidgets.QListWidgetItem("H%d  %s%s  [%s]" % (
                i + 1, h.label(_units(self.obj)), ("  - modelled thread, pitch %.2f" % th["pitch"]) if th and th.get("pitch")
                else ("  - modelled thread" if th else ""), h.key))
            it.setData(QtCore.Qt.UserRole, h.key)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if h.key in on else QtCore.Qt.Unchecked)
            self.hole_list.addItem(it)
        self.hole_list.blockSignals(False)
        self.info.setText("%d of %d holes." % (len(on), len(self.holes)))

    def _ticked(self):
        return [self.hole_list.item(i).data(QtCore.Qt.UserRole) for i in range(self.hole_list.count())
                if self.hole_list.item(i).checkState() == QtCore.Qt.Checked]

    def _set_manual(self, keys):
        self.auto.blockSignals(True)
        self.auto.setChecked(False)
        self.auto.blockSignals(False)
        self.obj.HoleSelection = "Manual"
        self.obj.Holes = keys
        self._rematch_tool()

    def _hole_ticked(self, *_):
        self._set_manual(self._ticked())
        self._show_thread()

    def _tick(self, keys, only=False):
        self.hole_list.blockSignals(True)
        for i, h in enumerate(self.holes):
            if i < self.hole_list.count() and (h.key in keys or only):
                self.hole_list.item(i).setCheckState(QtCore.Qt.Checked if h.key in keys else QtCore.Qt.Unchecked)
        self.hole_list.blockSignals(False)
        self._set_manual(self._ticked())

    def _untick(self, keys):
        self.hole_list.blockSignals(True)
        for i, h in enumerate(self.holes):
            if i < self.hole_list.count() and h.key in keys:
                self.hole_list.item(i).setCheckState(QtCore.Qt.Unchecked)
        self.hole_list.blockSignals(False)
        self._set_manual(self._ticked())

    def _holes_from_selection(self):
        names = {nm for nm, _ in picked_faces(self.obj.Model)}
        keys = [h.key for h in self.holes if names.intersection(h.faces)]
        if not keys:
            self.info.setText("Select hole walls on the part in the 3D view first.")
            return
        self._tick(keys, only=True)

    def _highlight_hole(self, row):
        if 0 <= row < len(self.holes) and self.obj.Model is not None:
            self.select_quietly(self.holes[row].faces)
        self._show_thread()

    # ---------------------------------------------------------------- a modelled thread's section
    def _thread_box(self):
        """For a tap: the modelled thread (an imported STEP's helical faces) sliced through its axis, measured,
        with the tap's major diameter drawn over it - so you can see the tap fits before you cut."""
        self.box("Thread", self.ICON)
        self.thread_text = QtWidgets.QLabel("")
        self.thread_text.setWordWrap(True)
        self.lay.addWidget(self.thread_text)
        self.thread_pic = QtWidgets.QLabel()
        self.thread_pic.setAlignment(QtCore.Qt.AlignCenter)
        self.thread_pic.setToolTip("The thread sliced through its axis: grey is the metal, blue the measured major "
                                   "and minor diameters, green one pitch, orange this tap's major diameter")
        self.lay.addWidget(self.thread_pic)
        self.thread_match = QtWidgets.QPushButton("Use the tap that matches this thread")
        self.thread_match.setToolTip("Pick the tap in your library whose pitch and major diameter match the "
                                     "measured thread")
        self.thread_match.clicked.connect(self._match_thread)
        self.lay.addWidget(self.thread_match)

    def _match_thread(self):
        _i, h = self._thread_hole()
        if h is None:
            return
        best = THR.match_measured(self._lib_taps(), h.thread, 1)
        if not (best and best[0][3]):
            self.thread_text.setText(self.thread_text.text() + "<br>No tap in your library matches it - add one "
                                     "with Library...")
            return
        k = next((i for i, t in enumerate(self.tools) if t["name"] == best[0][0]["name"]), None)
        if k is not None:
            self.tool.setCurrentIndex(k + (0 if self.cls.TOOL_REQUIRED else 1))

    def _thread_hole(self):
        """The hole whose thread to show: the one clicked in the list, else the first ticked, else the first."""
        th = [(i, h) for i, h in enumerate(self.holes) if h.thread]
        if not th:
            return None, None
        row = self.hole_list.currentRow() if self.hole_list is not None else -1
        for i, h in th:
            if i == row:
                return i, h
        on = set(self._ticked()) if self.hole_list is not None else set()
        return next(((i, h) for i, h in th if h.key in on), th[0])

    def _show_thread(self):
        if self.thread_pic is None:
            return
        i, h = self._thread_hole()
        if h is None:
            return
        tap = self._current_tool()
        tap = tap if tap is not None and tap.get("kind") == "Tap" else None
        text = "<b>H%d</b>: %s." % (i + 1, THR.describe_measured(h.thread))
        if tap is not None:
            line = THR.fit_text(tap, h.thread)
            ok = THR.fit(tap, h.thread)[2]
            text += "<br><span style='color:%s'>%s %s</span>" % ("#2e7d32" if ok else "#c62828",
                                                                  "&#10004;" if ok else "&#10008;", line)
            if not ok:
                best = THR.match_measured(self._lib_taps(), h.thread, 1)
                if best and best[0][3]:
                    text += " The closest in your library: %s." % best[0][0]["thread"]
        if len([x for x in self.holes if x.thread]) > 1:
            text += "<br><i>Click another threaded hole in the list to see its thread.</i>"
        self.thread_text.setText(text)
        self.thread_pic.setPixmap(section_pixmap(h.thread, tap))
        self.thread_match.setEnabled(tap is None or not THR.fit(tap, h.thread)[2])

    def _lib_taps(self):
        try:
            return program.job_tools(tree.find_job(self.obj))
        except Exception:
            return TL.load()

    # ---------------------------------------------------------------- faces
    def _face_box(self):
        self.box("Floors to clear down to" if self.cls is OPS.DremelPocket else "Faces to work on", "Edit.svg")
        fbl = self.lay
        self.face_lbl = QtWidgets.QLabel()
        self.face_lbl.setWordWrap(True)
        fbl.addWidget(self.face_lbl)
        self.pick = QtWidgets.QCheckBox("Click faces on the part to add them - click one again to remove it")
        self.pick.setChecked(True)
        self.pick.setToolTip("While this panel is open, every flat face you click on the part is added. Curved "
                             "faces are skipped.")
        fbl.addWidget(self.pick)
        self.face_list = QtWidgets.QListWidget()
        self.face_list.setMinimumHeight(50)
        self.face_list.setMaximumHeight(160)
        self.face_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.face_list.itemSelectionChanged.connect(self._show_face_rows)
        fbl.addWidget(self.face_list)
        row = QtWidgets.QHBoxLayout()
        for text, tip, fn in (("Add selected", "Add the faces selected in the 3D view", self.faces_from_selection),
                              ("Remove", "Remove the faces highlighted in the list", self.remove_faces),
                              ("Clear (auto)", "No faces: the operation works out what to do", self.clear_faces),
                              ("Show all", "Highlight every face in the list on the part", self.show_faces)):
            b = QtWidgets.QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        fbl.addLayout(row)
        self.refresh_faces()

    def refresh_faces(self):
        f = list(self.obj.Faces or [])
        self.face_list.setMaximumHeight(160 if f else 60)
        on, off = self.cls.FACES_HELP
        self.face_lbl.setText((on % ", ".join(f)) if f else off)
        status = self._face_status()
        shape = part_shape(self.obj.Model) if self.obj.Model is not None else None
        self.face_list.blockSignals(True)
        self.face_list.clear()
        for nm in f:
            what = describe_face(shape, nm) if shape is not None else nm
            if what.startswith(nm):
                what = what[len(nm):].strip(" ()") or nm
            it = QtWidgets.QListWidgetItem("%s - %s%s" % (nm, what, ("\n      -> " + status[nm]) if nm in status else ""))
            it.setData(QtCore.Qt.UserRole, nm)
            self.face_list.addItem(it)
        self.face_list.blockSignals(False)

    def _face_status(self):
        """{face: what the operation does with it} - shown under each face (saw cuts: fence and depth)."""
        out = {}
        if self.cls is not OPS.SawCut or not self.obj.Faces:
            return out
        try:
            plan, _ = self.obj.Proxy.plan(self.obj)
            for i, (nm, f, n, D, depth) in enumerate(plan):
                out[nm] = "block %d: saw from the %s, %.1f mm deep" % (i + 1, side_name(D), depth)
            for nm in self.obj.Faces:
                out.setdefault(nm, "not sawn (see the note below) - file it, or pick its neighbour")
        except Exception:
            pass
        return out

    def add_faces(self, picked):
        """Add flat faces [(name, face)]; says which were skipped and why. Returns the names added."""
        faces = list(self.obj.Faces or [])
        added, curved = [], []
        for nm, sub in picked:
            if not nm.startswith("Face") or sub is None:
                continue
            if not isinstance(getattr(sub, "Surface", None), Part.Plane):
                curved.append(nm)
            elif nm not in faces:
                faces.append(nm)
                added.append(nm)
        if added:
            self.obj.Faces = faces
            self.apply()
            self.refresh_faces()
        text = []
        if added:
            text.append("Added %s." % ", ".join(added))
        if curved:
            text.append("Skipped %s: curved - pick the flat faces." % ", ".join(curved))
        if text:
            self.info.setText(" ".join(text) + ("<br>" + self.info.text() if added else ""))
        return added

    def faces_from_selection(self):
        picked = picked_faces(self.obj.Model)
        if not picked:
            self.info.setText("Select flat faces of the part in the 3D view first (Ctrl+click for more).")
            return
        if not self.add_faces(picked) and all(n in (self.obj.Faces or []) for n, _ in picked):
            self.info.setText("Those faces are already in the list.")

    def remove_faces(self):
        gone = {it.data(QtCore.Qt.UserRole) for it in self.face_list.selectedItems()}
        if not gone:
            self.info.setText("Click the faces to remove in the list first.")
            return
        self.obj.Faces = [f for f in self.obj.Faces if f not in gone]
        self.apply()
        self.refresh_faces()

    def clear_faces(self):
        self.obj.Faces = []
        self.apply()
        self.refresh_faces()

    def show_faces(self):
        self.select_quietly(list(self.obj.Faces or []))

    def _show_face_rows(self):
        names = [it.data(QtCore.Qt.UserRole) for it in self.face_list.selectedItems()]
        if names and self.obj.Model is not None:
            self.select_quietly(names)

    # ---------------------------------------------------------------- clicking on the part
    def live_enabled(self):
        return (self.face_list is not None and self.pick.isChecked()) or \
            (self.hole_list is not None and self.hole_pick.isChecked())

    def live_pick(self):
        picked = picked_faces(self.obj.Model)
        clicked = list(getattr(self, "_clicked", []) or [])
        self._clicked = []
        if clicked:                      # only the face(s) just clicked, not everything still selected
            picked = [(nm, f) for nm, f in picked if nm in clicked] or picked
        if self.face_list is not None and self.pick.isChecked():
            have = set(self.obj.Faces or [])
            again = [nm for nm, _ in picked if nm in have] if clicked else []
            if again:                    # clicked a face that's already in the list: take it out
                self.obj.Faces = [f for f in self.obj.Faces if f not in again]
                self.apply()
                self.refresh_faces()
                self.info.setText("Removed %s (click it again to add it back).<br>%s"
                                  % (", ".join(again), self.info.text()))
                picked = [(nm, f) for nm, f in picked if nm not in again]
            if picked:
                self.add_faces(picked)
        if self.hole_list is not None and self.hole_pick.isChecked():
            names = {nm for nm, _ in picked}
            keys = [h.key for h in self.holes if names.intersection(h.faces)]
            if keys:
                ticked = set(self._ticked())
                off = [k for k in keys if k in ticked] if clicked else []
                on = [k for k in keys if k not in off]
                if off:
                    self._untick(off)
                if on:
                    self._tick(on)
                self.info.setText(" ".join(t for t in ("Ticked %s." % ", ".join(on) if on else "",
                                                       "Unticked %s." % ", ".join(off) if off else "") if t))

    # ---------------------------------------------------------------- dialog
    def apply(self):
        self._write_quiet()
        if self.hole_list is not None and not self.auto.isChecked() and list(self.obj.Holes) != self._ticked():
            self.obj.Holes = self._ticked()
        self.obj.touch()
        self.doc.recompute()
        self._show_status()

    def _show_status(self):
        text = "<b>%s</b>" % (self.obj.Summary or self.cls.KIND)
        prog = list(self.obj.Program)
        self.info.setToolTip("The program:\n" + "\n".join(prog[:40]) + ("\n..." if len(prog) > 40 else "")
                             if prog else "")
        if prog:
            text += " <span style='color:#777'>(hover for the program)</span>"
        if self.obj.Warnings:
            text += "<br>" + problems_html(self.obj.Warnings)
        else:
            text += "<br><span style='color:#2e7d32'>&#10004; No problems</span>"
        self.info.setText(text)

    def after_ok(self):
        job = tree.find_job(self.obj)
        if self.obj.ToolName and self.obj.Name in program.AUTO_TOOL:
            program.AUTO_TOOL.discard(self.obj.Name)        # you OK'd it: it's yours, and the next op starts with it
            program.set_tool(self.obj, self._current_tool() or TL.find(TL.load(), self.obj.ToolName))
        if tree.jigs(job):              # keep jigs you already generated up to date
            jigsets.generate(job)
            self.doc.recompute()


# ====================================================================== jig

# (title, settings, shown when, where): 'box' = its own task box, 'group' = a group inside the Drill guides box
# (shown only for that jig style), 'more' = a page of the More settings box. 'when' gets (resolved style, guide).
JIG_SECTIONS = [
    ("Fit on the stock", ["JigStyle", "Clearance", "HoleCompensation", "LocateOn", "CoverDepth"],
     lambda st, g: True, "box"),
    ("Drill guides", ["Bushings", "BushingLength", "GuideStyle", "GuideLength", "AutoSplit"], lambda st, g: g, "box"),
    ("Sleeve", ["EndStop", "SleeveMargin"], lambda st, g: g and st == "Sleeve", "group"),
    ("Clamshell", ["HalfAlignment", "PinDiameter", "ClampBolts", "BoltCount", "ClampGap", "KeyedHalves", "PrySlots",
                   "SplitOffset", "AutoSplitHeight", "ExplodeDistance"], lambda st, g: g and st == "Clamshell", "group"),
    ("Template", ["TemplateThickness"], lambda st, g: not g, "box"),
    ("Locating pegs", ["PegMode", "PegStyle", "PegCount", "PegLength", "PegClearance"], lambda st, g: True, "more"),
    ("Shape details", ["TrimToHoles", "WallThickness", "TopThickness", "ClampTabs", "ClampSlot", "DatumNotch",
                       "BossWall", "MinStickout", "ExitHoles", "Hollow", "BushingOD", "BushingPressFit", "MinGuideWall"],
     lambda st, g: True, "more"),
    ("Labels", ["Engrave", "LabelHeight", "EngraveDepth"], lambda st, g: True, "more"),
]
SECTION_ICONS = {"Fit on the stock": "Stock.svg", "Drill guides": "OpDrill.svg", "Template": "OpFile.svg"}


class JigPanel(_Panel, LivePick):
    """How a jig fits and looks. What it guides comes from its operations (edit those)."""
    TITLE = "Edit jig"
    ICON = "Setup.svg"

    def __init__(self, obj):
        self._begin(obj)
        self.guide = OPS.is_guide_family(obj.Family)
        self.add_header(obj.Label, "Made for: %s. Holes and tools are set in the operations; how the jig fits and "
                                   "looks is set here." % ", ".join(o.Label for o in obj.Operations))
        self.sections = []           # (widget, when) for the style-dependent groups
        boxes, more = {}, None
        for title, props, when, where in JIG_SECTIONS:
            props = [p for p in props if hasattr(obj, p)]
            if not props or (where == "box" and not when("Auto", self.guide)):
                continue
            if where == "box":
                sec = self.section(title, SECTION_ICONS.get(title))
                boxes[title], fl = sec, sec.form
            elif where == "group":
                host = boxes.get("Drill guides")
                if host is None:
                    continue
                grp = QtWidgets.QGroupBox(title)
                fl = QtWidgets.QFormLayout(grp)
                host.form.addRow(grp)
                self.sections.append((grp, when))
            else:
                if more is None:
                    self.box("More settings", "Settings.svg")
                    more = QtWidgets.QToolBox()
                    self.lay.addWidget(more)
                page = QtWidgets.QWidget()
                fl = QtWidgets.QFormLayout(page)
                more.addItem(page, title)
            for p in props:
                self.widgets[p] = editor(obj, p)
                add_row(fl, obj, p, self.widgets[p])
            if title == "Locating pegs":
                pb = QtWidgets.QPushButton("Use holes selected in 3D as pegs")
                pb.setToolTip("Select holes the part already has (or ones an earlier jig drilled), then click")
                pb.clicked.connect(self._pegs_from_selection)
                fl.addRow(pb)
        self.more = more
        self.widgets["JigStyle"].currentIndexChanged.connect(lambda *_: self._show_sections())
        self.holes = H.find_holes(part_shape(obj.Model)) if obj.Model is not None else []
        self.add_info()
        self.apply()

    def visible_sections(self):
        """{title: shown} for every task box, group and More-settings page (for tests and the docs)."""
        out = {w.windowTitle(): True for w in self.form}
        for grp, _ in self.sections:
            out[grp.title()] = not grp.isHidden()
        if self.more is not None:
            for i in range(self.more.count()):
                out[self.more.itemText(i)] = True
        return out

    def _style(self):
        st = self.widgets["JigStyle"].currentText()
        if st == "Auto":                  # what Auto turned into: the summary starts with it ('Sleeve jig: ...')
            st = (self.obj.Summary or "Cap").split()[0]
        return st

    def _show_sections(self):
        st = self._style()
        for grp, when in self.sections:
            grp.setVisible(bool(when(st, self.guide)))

    def _pegs_from_selection(self):
        names = {nm for nm, _ in picked_faces(self.obj.Model)}
        keys = [h.key for h in self.holes if names.intersection(h.faces)]
        if not keys:
            self.info.setText("Select the hole walls to peg into in the 3D view first.")
            return
        self.obj.PegMode, self.obj.PegHoles = "Manual", keys
        self.widgets["PegMode"].setCurrentIndex(self.widgets["PegMode"].findText("Manual"))
        self.info.setText("Pegs: %s" % ", ".join(keys))

    def apply(self):
        write(self.obj, self.widgets)
        self.obj.touch()
        self.doc.recompute()
        text = "<b>%s</b>" % self.obj.Summary
        if self.obj.PegInfo:
            text += "<br>Pegs: " + "; ".join(self.obj.PegInfo)
        if self.obj.Warnings:
            text += "<br>" + problems_html(self.obj.Warnings)
        else:
            text += "<br><span style='color:#2e7d32'>&#10004; No problems</span>"
        self.info.setText(text)
        self._show_sections()


# ====================================================================== stock

STOCK_SECTIONS = [
    ("Standard stock (catalog)", ["Catalog", "Profile", "Size", "AutoSize", "AngleCorner"]),
    ("Custom shape (dimensions)", ["CustomProfile", "CustomWidth", "CustomHeight", "CustomThickness", "CustomDiameter",
                                   "CustomLength", "CustomCorner"]),
    ("Placement on the part", ["BarAxis", "Alignment", "FlushCorner", "Turn", "LengthAllowance"]),
    ("Bounding box", ["ExtXneg", "ExtXpos", "ExtYneg", "ExtYpos", "ExtZneg", "ExtZpos"]),
    ("Cylinder", ["CylinderAxis", "ExtRadius", "ExtLength"]),
]
STOCK_HINTS = {
    "Part (holes filled)": "You already have a blank cut to the part's outline.",
    "Part - some holes already made": "Modifying a part you already have: tick the holes it already has, and the jig "
                                      "slides onto your part to drill only the new ones.",
    "Custom shape (dimensions)": "Your stock as a block, round, tube, angle (L) or channel (U) - type in its sizes, "
                                 "or Measure from part.",
    "Standard stock (catalog)": "Bar, plate or tube you buy by the foot (McMaster-Carr sizes, or metric).",
    "Existing solid": "Modifying a part you have: pick it as it is now in Your solid (the original Body, or a copy "
                      "of it) - the job's part is the changed copy. Only what's different is cut; holes it already "
                      "has are skipped. Or pick your own stock shape.",
    "Bounding box": "A rectangular block around the part with extra material on chosen sides.",
    "Cylinder": "Round stock around the part.",
}


class StockPanel(_Panel, LivePick):
    """What you start from: catalog bar / plate / tube, a custom shape, a block, your own solid, or the part you're
    modifying."""
    TITLE = "Edit stock"
    ICON = "Stock.svg"

    def __init__(self, obj):
        self._begin(obj)
        self.add_header("Stock", "What you start from. The part sits inside it; everything the jigs cut comes off it.")
        fl = QtWidgets.QFormLayout()
        self.type = QtWidgets.QComboBox()
        self._job = tree.find_job(obj)
        self._modify = self._job is not None and str(getattr(self._job, "Mode", "")) == "Modify"
        kinds = [t for t in obj.getEnumerationsOfProperty("StockType")
                 if t in (STK.MODIFY_TYPES if self._modify else STK.MANUFACTURE_TYPES) or t == obj.StockType]
        if self._modify:          # picked changes first: it's what a Modify job is for
            kinds = sorted(kinds, key=lambda t: STK.MODIFY_TYPES.index(t) if t in STK.MODIFY_TYPES else 9)
        self.type.addItems(kinds)
        self.type.setCurrentIndex(max(0, self.type.findText(obj.StockType)))
        self.type.currentIndexChanged.connect(self._type_changed)
        self.type.setToolTip("\n".join("%s: %s" % kv for kv in STOCK_HINTS.items()))
        fl.addRow("Start from", self.type)
        self.source = QtWidgets.QComboBox()
        self._solids = [None] + [o for o in self.doc.Objects if self._candidate(o)]
        self.source.addItems(["(pick a solid)"] + ["%s (%s)" % (o.Label, o.Name) for o in self._solids[1:]])
        if obj.Source in self._solids:
            self.source.setCurrentIndex(self._solids.index(obj.Source))
        fl.addRow("Your solid", self.source)
        self.lay.addLayout(fl)
        self.box("Size and placement", "Edit.svg")
        self.boxes = {}
        for title, props in STOCK_SECTIONS:
            box = QtWidgets.QGroupBox(title)
            box.form = QtWidgets.QFormLayout(box)
            for p in props:
                self.widgets[p] = editor(obj, p)
                add_row(box.form, obj, p, self.widgets[p])
            self.boxes[title] = box
            self.lay.addWidget(box)
        b = QtWidgets.QPushButton("Smallest size that fits")
        b.clicked.connect(self._smallest)
        self.boxes["Standard stock (catalog)"].form.addRow(b)
        b = QtWidgets.QPushButton("Measure from part")
        b.setToolTip("Fill in the outside sizes from the part (you still enter the wall thickness)")
        b.clicked.connect(self._measure)
        self.boxes["Custom shape (dimensions)"].form.addRow(b)
        self.widgets["CustomProfile"].currentIndexChanged.connect(self._custom_fields)
        for k in ("Catalog", "Profile"):
            self.widgets[k].currentIndexChanged.connect(self._refresh_sizes)
        for k in ("Profile", "Alignment"):
            self.widgets[k].currentIndexChanged.connect(lambda *_: self._relevant_rows())
        hb = QtWidgets.QGroupBox("Holes your part already has (tick them, or click them on the part)")
        hl = QtWidgets.QVBoxLayout(hb)
        self.holes = H.find_holes(part_shape(obj.Model)) if obj.Model is not None else []
        self.hole_list = QtWidgets.QListWidget()
        self.hole_list.setMinimumHeight(140)
        have = set(obj.ExistingHoles)
        for i, h in enumerate(self.holes):
            it = QtWidgets.QListWidgetItem("H%d  %s  [%s]" % (i + 1, h.label(_units(obj)), h.key))
            it.setData(QtCore.Qt.UserRole, h.key)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if h.key in have else QtCore.Qt.Unchecked)
            self.hole_list.addItem(it)
        self.hole_list.currentRowChanged.connect(
            lambda r: self.select_quietly(self.holes[r].faces) if 0 <= r < len(self.holes) else None)
        hl.addWidget(self.hole_list)
        self.boxes["Existing holes"] = hb
        self.lay.addWidget(hb)
        cb = QtWidgets.QGroupBox("What you changed (click it on the part)")
        cl = QtWidgets.QVBoxLayout(cb)
        tip = QtWidgets.QLabel("Click a face of each change on the part: a hole's wall takes the whole hole, a "
                               "countersink's cone just the countersink, one wall of a notch or pocket the whole of "
                               "it. Click a picked one again to drop it. What comes off shows red.")
        tip.setWordWrap(True)
        cl.addWidget(tip)
        self.change_list = QtWidgets.QListWidget()
        self.change_list.setMinimumHeight(110)
        self.change_list.currentRowChanged.connect(self._show_change)
        cl.addWidget(self.change_list)
        rb = QtWidgets.QPushButton("Drop the selected change")
        rb.clicked.connect(self._drop_change)
        cl.addWidget(rb)
        lrow = QtWidgets.QHBoxLayout()
        lrow.addWidget(QtWidgets.QLabel("Extra metal now at the"))
        from ..geom import changes as CH
        self.longer_side = QtWidgets.QComboBox()
        self.longer_side.addItems([sd for sd, _ in CH.SIDES])
        self.longer_side.setToolTip("Metal still to come off this side: the part you have carries on past the "
                                    "finished part here (an end to saw off, a face to grind or file down)")
        lrow.addWidget(self.longer_side)
        lrow.addWidget(QtWidgets.QLabel(":"))
        self.longer_mm = length_input(0.0)
        lrow.addWidget(self.longer_mm)
        lb = QtWidgets.QPushButton("Set")
        lb.setToolTip("Add (or change) how much extra metal there is now at that side; 0 drops it")
        lb.clicked.connect(self._set_longer)
        lrow.addWidget(lb)
        cl.addLayout(lrow)
        self.boxes["Changes"] = cb
        self.lay.addWidget(cb)
        self._custom_fields()
        self._relevant_rows()
        self.add_info()
        self._type_changed()
        self._show_result()
        self.watch_selection()

    def _candidate(self, o):
        return STK.source_candidate(o, self.obj.Model) and o is not self.obj and tree.role(o) is None

    def _type_changed(self, *_):
        t = self.type.currentText()
        if t == "Existing solid" and self.source.currentIndex() <= 0:
            # the part as it is now, most likely: the solid the finished part fits inside with the least to take off
            try:
                g = STK.guess_source(self._solids[1:], self.obj.Model)
                if g is not None:
                    self.source.setCurrentIndex(self._solids.index(g))
            except Exception:
                pass
        self.boxes["Standard stock (catalog)"].setVisible(t.startswith("Standard"))
        self.boxes["Custom shape (dimensions)"].setVisible(t.startswith("Custom"))
        self.boxes["Placement on the part"].setVisible(t.startswith(("Standard", "Custom")))
        self.boxes["Existing holes"].setVisible(t.startswith("Part - some"))
        self.boxes["Changes"].setVisible(t == STK.PICKED)
        if t == STK.PICKED:
            self._fill_changes()
        self.boxes["Bounding box"].setVisible(t == "Bounding box")
        self.boxes["Cylinder"].setVisible(t == "Cylinder")
        self._relevant_rows()
        self.source.setEnabled(t == "Existing solid")
        self.info.setText(STOCK_HINTS.get(t, ""))

    def _row(self, prop, on):
        """Show / hide a setting's whole row (label and field)."""
        w = self.widgets.get(prop)
        if w is None:
            return
        w.setVisible(on)
        form = w.parentWidget().layout() if w.parentWidget() is not None else None
        lbl = form.labelForField(w) if isinstance(form, QtWidgets.QFormLayout) else None
        if lbl is not None:
            lbl.setVisible(on)

    def _custom_fields(self, *_):
        kind = self.widgets["CustomProfile"].currentText()
        need = C.CUSTOM.get(kind, (None, ()))[1]
        for n in ("Width", "Height", "Thickness", "Diameter"):
            self._row("Custom" + n, n in need)
        self._row("CustomCorner", kind in ("Angle (L)", "Channel (U)"))
        self._relevant_rows()

    def _relevant_rows(self):
        """Only the settings that do something for this stock."""
        t = self.type.currentText()
        prof = (self.widgets["Profile"].currentText() if t.startswith("Standard")
                else self.widgets["CustomProfile"].currentText())
        self._row("AngleCorner", self.widgets["Profile"].currentText() == "Angle")
        self._row("Turn", "Round" not in prof)
        self._row("FlushCorner", self.widgets["Alignment"].currentText().startswith("Flush"))

    def _measure(self):
        if self.obj.Model is None:
            return
        w, h, d, L = GS.measure(part_shape(self.obj.Model), self.widgets["CustomProfile"].currentText(),
                                self.widgets["BarAxis"].currentText())
        self.widgets["CustomWidth"].setValue(w)
        self.widgets["CustomHeight"].setValue(h)
        self.widgets["CustomDiameter"].setValue(d)
        self.info.setText("Measured %.2f x %.2f mm (length %.2f mm). Check them against your real part and enter the "
                          "wall / leg thickness." % (w, h, L))

    def _refresh_sizes(self, *_):
        self.obj.Catalog = self.widgets["Catalog"].currentText()
        self.obj.Profile = self.widgets["Profile"].currentText()
        w = self.widgets["Size"]
        w.blockSignals(True)
        w.clear()
        w.addItems(self.obj.getEnumerationsOfProperty("Size"))
        w.setCurrentIndex(max(0, w.findText(self.obj.Size)))
        w.blockSignals(False)

    def _smallest(self):
        if self.obj.Model is None:
            return
        best = GS.auto_size(part_shape(self.obj.Model), self.widgets["Catalog"].currentText(),
                            self.widgets["Profile"].currentText(), self.widgets["BarAxis"].currentText(),
                            self.widgets["Turn"].currentText())
        if best is None:
            self.info.setText("<span style='color:#c00'>No size of this profile is big enough.</span>")
            return
        self.widgets["Size"].setCurrentIndex(max(0, self.widgets["Size"].findText(best[0])))
        self.info.setText("Smallest that fits: <b>%s</b>" % best[0])

    def live_enabled(self):
        # (by the stock type chosen: isVisibleTo() wants a widget, and the panel's form is a list of them)
        return self.type.currentText() in ("Part - some holes already made", STK.PICKED)

    def live_pick(self):
        if self.type.currentText() == STK.PICKED:
            return self._pick_change(list(getattr(self, "_clicked", []) or []))
        names = {nm for nm, _ in picked_faces(self.obj.Model)}
        for i, h in enumerate(self.holes):
            if names.intersection(h.faces):
                self.hole_list.item(i).setCheckState(QtCore.Qt.Checked)

    # ---- Modify: the changes picked on the part
    def _changes(self):
        from ..geom import changes as CH
        if self.obj.Model is None:
            return []
        names, _ = STK.picked_names(self.obj)
        return CH.features(part_shape(self.obj.Model), names, _units(self.obj))

    def _fill_changes(self):
        self.change_list.blockSignals(True)
        self.change_list.clear()
        from ..geom import changes as CH
        self._feats = self._changes() + [(CH.extra_words(e, _units(self.obj)), ["extra:" + e.split("|")[0]])
                                         for e in (getattr(self.obj, "LongerNow", []) or [])]
        for words, names in self._feats:
            it = QtWidgets.QListWidgetItem(words)
            it.setData(QtCore.Qt.UserRole, names)
            self.change_list.addItem(it)
        if not self._feats:
            self.change_list.addItem("(nothing picked yet - click what you changed on the part, or say where there's "
                                     "extra metal now)")
        self.change_list.blockSignals(False)

    def _show_change(self, r):
        if 0 <= r < len(getattr(self, "_feats", [])):
            self.select_quietly([n for n in self._feats[r][1] if not n.startswith("extra:")])

    def _set_longer(self):
        from ..doc import job as JOB
        if self._job is None:
            return
        self.obj.StockType = STK.PICKED
        JOB.set_longer(self._job, self.longer_side.currentText(), length_value(self.longer_mm))
        self._refresh_preview()

    def _pick_change(self, clicked):
        """A click on the part: a face of a picked change drops that change; any other face adds its feature."""
        from ..doc import job as JOB
        if self._job is None or not clicked:
            return
        self.obj.StockType = STK.PICKED
        have, _ = STK.picked_names(self.obj)
        for nm in clicked:
            if nm in have:
                JOB.unpick(self._job, [nm])
            else:
                JOB.set_changes(self._job, [nm], add=True)
            have, _ = STK.picked_names(self.obj)
        self._refresh_preview()

    def _drop_change(self):
        from ..doc import job as JOB
        r = self.change_list.currentRow()
        if self._job is not None and 0 <= r < len(getattr(self, "_feats", [])):
            names = self._feats[r][1]
            if names and names[0].startswith("extra:"):
                JOB.set_longer(self._job, names[0][6:], 0)
            else:
                JOB.unpick(self._job, names)
            self._refresh_preview()

    def _refresh_preview(self):
        from ..doc import job as JOB
        try:
            self.obj.recompute()
            pv = JOB.preview(self._job)
            if pv is not None:
                pv.recompute()
        except Exception:
            pass
        self._fill_changes()
        self.select_quietly([])
        self._show_result()

    def _show_result(self):
        text = ("<b>%s</b>" % self.obj.CutList) if self.obj.CutList else ""
        hint = STOCK_HINTS.get(self.type.currentText(), "")
        if hint:
            text += ("<br>" if text else "") + "<span style='color:#555'>%s</span>" % hint
        if self.obj.FitWarning:
            text += "<br>" + problems_html(["Stock: " + self.obj.FitWarning]).replace("#b36b00", "#c00")
        elif self.obj.CutList:
            text += "<br><span style='color:#2e7d32'>&#10004; The part fits</span>"
        if text:
            self.info.setText(text)

    def apply(self):
        o = self.obj
        o.StockType = self.type.currentText()
        o.ExistingHoles = [self.hole_list.item(i).data(QtCore.Qt.UserRole) for i in range(self.hole_list.count())
                           if self.hole_list.item(i).checkState() == QtCore.Qt.Checked]
        if self.source.currentIndex() > 0:
            o.Source = self._solids[self.source.currentIndex()]
        sizes = o.getEnumerationsOfProperty("Size")
        write(o, {k: w for k, w in self.widgets.items() if k != "Size" or w.currentText() in sizes})
        o.touch()
        self.doc.recompute()
        w = self.widgets["Size"]             # AutoSize may have changed it
        w.blockSignals(True)
        w.setCurrentIndex(max(0, w.findText(o.Size)))
        w.blockSignals(False)
        self._show_result()


# ====================================================================== job dashboard

STATE_MARK = {"done": ("&#10004;", "#2e7d32"), "warn": ("&#10004;", "#b36b00"), "todo": ("&#9675;", "#777"),
              "problem": ("&#10006;", "#c00"), "optional": ("&#9675;", "#777")}
OPENS_PANEL = ("JM_EditStock",)       # these open another task panel, so the dashboard closes first


class JobPanel(object):
    """The job at a glance: part, stock, operations, jigs, check, print - what's done, what's next, and a button
    for each step. Opens when you double-click the job; it never opens by itself."""

    def __init__(self, job):
        self.job = job
        from ..plan import check, status
        self.checked = check.LAST.get(job.Name) if status.jigs_up_to_date(job) else None
        steps_box = task_box(job.Label, "Job.svg")       # FreeCAD task boxes, like any workbench's panel
        self.lay = QtWidgets.QVBoxLayout(steps_box)
        self.next = QtWidgets.QLabel()
        self.next.setWordWrap(True)
        self.lay.addWidget(self.next)
        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.HLine)
        line.setFrameShadow(QtWidgets.QFrame.Sunken)
        self.lay.addWidget(line)
        self.grid = QtWidgets.QGridLayout()
        self.grid.setColumnStretch(1, 1)
        self.lay.addLayout(self.grid)
        tools_box = task_box("Simulate and tools", "Simulate.svg")
        self.form = [steps_box, tools_box]
        self.lay = QtWidgets.QVBoxLayout(tools_box)
        rows = (
            (("Simulate", "JM_Simulate", "Show the stock with everything the program removes"),
             ("\u25c0", "JM_SimBack", "Simulation: the stock after the previous operation"),
             ("\u25b6", "JM_SimNext", "Simulation: the stock after the next operation - step through the program "
                                      "one operation at a time"),
             ("Step through jigs", "JM_NextJig", "Show one jig at a time, in use order")),
            (("Fit coupon result...", "JM_FitCoupon", "After printing the fit-test coupon: set the guide hole size "
                                                      "for your printer"),
             ("Tool library", "JM_ToolLibrary", "The hand tools you own")))
        for buttons in rows:
            more = QtWidgets.QHBoxLayout()
            for text, cmd, tip in buttons:
                b = QtWidgets.QPushButton(text)
                b.setToolTip(tip)
                if len(text) == 1:
                    b.setMaximumWidth(34)
                b.clicked.connect(lambda _=False, c=cmd: self.run(c))
                more.addWidget(b)
            self.lay.addLayout(more)
        self.refresh()

    def getStandardButtons(self):
        return flag(QtWidgets.QDialogButtonBox.Close)

    def refresh(self):
        from ..plan import status
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self.steps = status.steps(self.job, self.checked)
        nxt = status.next_step(self.steps)
        for r, st in enumerate(self.steps):
            mark, color = STATE_MARK[st.state]
            bold = st is nxt
            lbl = QtWidgets.QLabel("<span style='color:%s;font-size:12pt'>%s</span>" % (color, mark))
            self.grid.addWidget(lbl, r, 0, QtCore.Qt.AlignTop)
            text = QtWidgets.QLabel("%s%d. %s%s<br><span style='color:#555'>%s</span>" % (
                "<b>" if bold else "", r + 1, st.title, "</b>" if bold else "", st.detail.replace("<", "&lt;")))
            text.setWordWrap(True)
            if st.problems:
                text.setToolTip("\n".join(errors.tag(p_, "warn") for p_ in st.problems[:12]))
                text.setText(text.text() + "<br>" + problems_html(st.problems[:2]) +
                             ("<br><span style='color:#777'>...and %d more (hover)</span>" % (len(st.problems) - 2)
                              if len(st.problems) > 2 else ""))
            self.grid.addWidget(text, r, 1)
            if st.command:
                b = QtWidgets.QPushButton(st.button)
                if bold:
                    b.setDefault(True)
                    f = b.font()
                    f.setBold(True)
                    b.setFont(f)
                b.clicked.connect(lambda _=False, c=st.command: self.run(c))
                self.grid.addWidget(b, r, 2, QtCore.Qt.AlignTop)
        if nxt is None:
            self.next.setText("<span style='color:#2e7d32'>&#10004; Everything is done.</span>")
        elif nxt.key == "post":
            self.next.setText("<b>Next:</b> make the STL files and the setup sheet, print the jigs, and follow the "
                              "sheet in the shop.")
        else:
            self.next.setText("<b>Next: %s</b> - %s" % (nxt.title, NEXT_HINT.get(nxt.key, nxt.detail)))

    def run(self, command):
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(self.job)
        if command in OPENS_PANEL:
            self.reject()
            Gui.runCommand(command)
            return
        Gui.runCommand(command)
        from ..plan import check
        if command == "JM_CheckJob":
            self.checked = check.LAST.get(self.job.Name)
        elif command in ("JM_AddSuggested", "JM_GenerateJigs", "JM_AutoPlan"):
            self.checked = None             # the job changed: check it again
        self.refresh()

    def accept(self):
        return self.reject()

    def reject(self):
        Gui.Control.closeDialog()
        try:
            Gui.ActiveDocument.resetEdit()
        except Exception:
            pass
        return True


NEXT_HINT = {
    "part": "the job needs a part.",
    "stock": "choose the bar, plate or tube you start from (the part sits in its corner).",
    "ops": "press Add suggested and tick what you want, or add operations from the toolbars.",
    "jigs": "turn the operations into printable jigs.",
    "check": "look everything over before printing: guide holes open, every hole drilled, fits the bed.",
}


# ====================================================================== tool library

class ToolLibraryDialog(object):
    """Your tools, saved for every job (CAM's ToolBit library, for hand tools)."""

    def __init__(self, parent=None, path=None):
        self.path = path
        self.tools = TL.load(path)
        self.dlg = QtWidgets.QDialog(parent)
        self.dlg.setWindowTitle("Jig Maker - tool library")
        self.dlg.resize(760, 520)
        lay = QtWidgets.QHBoxLayout(self.dlg)
        left = QtWidgets.QVBoxLayout()
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(["All"] + TL.KIND_NAMES)
        self.kind.currentIndexChanged.connect(self._refresh)
        left.addWidget(self.kind)
        self.list = QtWidgets.QListWidget()
        self.list.currentRowChanged.connect(self._show)
        left.addWidget(self.list, 1)
        row = QtWidgets.QHBoxLayout()
        for text, fn in (("Add", self._add_tool), ("Duplicate", self._dup), ("Delete", self._delete)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        left.addLayout(row)
        lay.addLayout(left, 1)
        right = QtWidgets.QVBoxLayout()
        form = QtWidgets.QFormLayout()
        self.f_kind = QtWidgets.QComboBox()
        self.f_kind.addItems(TL.KIND_NAMES)
        self.f_kind.currentIndexChanged.connect(self._kind_changed)
        self.f_name = QtWidgets.QLineEdit()
        form.addRow("Kind", self.f_kind)
        form.addRow("Name", self.f_name)
        self.fields = {}
        for k, (label, unit) in TL.FIELD_INFO.items():
            if k == "thread":
                w = QtWidgets.QLineEdit()
            else:
                w = QtWidgets.QDoubleSpinBox()
                w.setDecimals(3)
                w.setRange(0, 1000)
                if unit:
                    w.setSuffix(" " + unit)
            self.fields[k] = w
            form.addRow(label, w)
        right.addLayout(form)
        self.help = QtWidgets.QLabel("")
        self.help.setWordWrap(True)
        right.addWidget(self.help)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        b = QtWidgets.QPushButton("Apply changes to this tool")
        b.clicked.connect(self._store)
        right.addWidget(b)
        right.addStretch(1)
        note = QtWidgets.QLabel("Drills come from your drill set in Settings - add odd sizes here.")
        note.setWordWrap(True)
        right.addWidget(note)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.dlg.reject)
        right.addWidget(bb)
        lay.addLayout(right, 1)
        self._refresh()

    def _visible(self):
        k = self.kind.currentText()
        return [t for t in self.tools if k == "All" or t["kind"] == k]

    def _refresh(self, *_):
        self.list.blockSignals(True)
        self.list.clear()
        for t in self._visible():
            self.list.addItem("%s  -  %s" % (t["name"], TL.describe(t)))
        self.list.blockSignals(False)
        if self.list.count():
            self.list.setCurrentRow(0)
            self._show(0)

    def _current(self):
        v = self._visible()
        i = self.list.currentRow()
        return v[i] if 0 <= i < len(v) else None

    def _show(self, *_):
        t = self._current()
        if t is None:
            return
        self.f_kind.setCurrentIndex(self.f_kind.findText(t["kind"]))
        self.f_name.setText(t["name"])
        for k, w in self.fields.items():
            if isinstance(w, QtWidgets.QLineEdit):
                w.setText(str(t.get(k, "")))
            else:
                w.setValue(float(t.get(k, 0.0) or 0.0))
        self._kind_changed()

    def _kind_changed(self, *_):
        need, text = TL.KINDS.get(self.f_kind.currentText(), ([], ""))
        for f, w in self.fields.items():
            w.setEnabled(f in need)
        self.help.setText(text)

    def _store(self):
        t = self._current()
        if t is None:
            return
        t["kind"], t["name"] = self.f_kind.currentText(), self.f_name.text().strip()
        for k, w in self.fields.items():
            t[k] = w.text() if isinstance(w, QtWidgets.QLineEdit) else w.value()
        errs = TL.validate(t)
        self.status.setText("<span style='color:#c00'>%s</span>" % "<br>".join(errs) if errs else "Saved.")
        row = self.list.currentRow()
        self._refresh()
        self.list.setCurrentRow(min(row, self.list.count() - 1))

    def _add_tool(self):
        k = self.kind.currentText()
        self.tools.append(TL.tool(k if k != "All" else "Drill", "New tool"))
        self._refresh()
        self.list.setCurrentRow(self.list.count() - 1)

    def _dup(self):
        t = self._current()
        if t:
            c = dict(t)
            c["name"] = t["name"] + " copy"
            self.tools.append(c)
            self._refresh()

    def _delete(self):
        t = self._current()
        if t:
            self.tools.remove(t)
            self._refresh()

    def _save(self):
        TL.save(self.tools, self.path)
        self.dlg.accept()

    def run(self):
        return run(self.dlg)
