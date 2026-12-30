"""Task panels with real Qt (offscreen), the OCC shim document and a stand-in FreeCADGui.

Run:  PYTHONPATH=tests/occ_shim:. python3 -m pytest -q tests/test_panels.py
Opens every panel on a real job, clicks faces / holes on the part, and checks OK writes back and Cancel doesn't.
"""
import os
import sys
import types

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PySide6 import QtCore, QtGui as _QtGui, QtWidgets  # noqa: E402


def _install_gui():
    gui = types.ModuleType("PySide.QtGui")
    for mod in (_QtGui, QtWidgets):
        for k in dir(mod):
            if not k.startswith("_"):
                setattr(gui, k, getattr(mod, k))
    pyside = types.ModuleType("PySide")
    pyside.QtGui, pyside.QtCore, pyside.QtWidgets = gui, QtCore, QtWidgets
    sys.modules.update({"PySide": pyside, "PySide.QtGui": gui, "PySide.QtCore": QtCore,
                        "PySide.QtWidgets": QtWidgets})
    sel = types.SimpleNamespace(ex=[], plain=[], observers=[])
    sel.clearSelection = lambda: sel.ex.clear()
    sel.addSelection = lambda o, sub="": None
    sel.getSelectionEx = lambda: sel.ex
    sel.getSelection = lambda: sel.plain
    sel.addObserver = lambda o: sel.observers.append(o)
    sel.removeObserver = lambda o: sel.observers.remove(o) if o in sel.observers else None
    fc = types.ModuleType("FreeCADGui")
    fc.Selection = sel
    fc.Control = types.SimpleNamespace(closeDialog=lambda: None, showDialog=lambda d: None)
    fc.ActiveDocument = types.SimpleNamespace(resetEdit=lambda: None)
    fc.getMainWindow = lambda: None
    fc.addCommand = lambda *a: None
    sys.modules["FreeCADGui"] = fc
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([]), fc


APP, GUI = _install_gui()
import workflows as W  # noqa: E402
from workflows import App, Part, jm  # noqa: E402
from jigmaker.gui import panels as PN  # noqa: E402
import threadmodel as TM  # noqa: E402  (at module level: test_unit swaps in a stand-in Part later)
import break_body as BB  # noqa: E402
from jigmaker.gui import autowizard as AW  # noqa: E402


def _click(obj, *faces):
    GUI.Selection.ex[:] = [types.SimpleNamespace(Object=obj, SubElementNames=list(faces), SubObjects=[])]


@pytest.fixture(scope="module")
def job():
    doc = App.newDocument("panels")
    j, _ = W.wf_plate_drill_tap(doc)
    doc.recompute()
    return j


def test_operation_panel_hole_pick_and_ok(job):
    op = jm.operations(job)[0]
    p = PN.OperationPanel(op)
    assert p.hole_list is not None and p.hole_list.count() == 6
    for i in range(p.hole_list.count()):
        p.hole_list.item(i).setCheckState(QtCore.Qt.Unchecked)
    p.hole_pick.setChecked(True)
    assert p.live_enabled()
    hole = p.holes[0]
    _click(job.Model, hole.faces[0])
    p.live_pick()
    ticked = [p.holes[i].key for i in range(p.hole_list.count())
              if p.hole_list.item(i).checkState() == QtCore.Qt.Checked]
    assert ticked == [hole.key] and hole.key in p.info.text()
    p.accept()
    assert list(op.Holes) == [hole.key]


def test_operation_panel_cancel_keeps_old_tool(job):
    tap = jm.operations(job)[1]
    before = tap.ToolName
    p = PN.OperationPanel(tap)
    p.tool.setCurrentIndex((p.tool.currentIndex() + 1) % p.tool.count())
    p.reject()
    assert tap.ToolName == before


def test_face_operation_panel_adds_clicked_faces():
    doc = App.newDocument("panels_faces")
    j, _ = W.wf_slot_bar(doc)
    doc.recompute()
    op = [o for o in jm.operations(j) if type(o.Proxy).FACES_HELP][0]
    p = PN.OperationPanel(op)
    assert p.face_list is not None
    p.pick.setChecked(True)
    names = ["Face%d" % (i + 1) for i in range(len(j.Model.Shape.Faces))][:2]
    _click(j.Model, *names)
    p.live_pick()
    p.accept()
    assert set(names) <= set(op.Faces)


def test_jig_and_stock_panels_open_and_close(job):
    jigs = jm.generate(job)
    job.Document.recompute()
    jp = PN.JigPanel(jigs[0])
    assert isinstance(jp.form, list) and all(w.windowTitle() for w in jp.form)   # FreeCAD task boxes
    jp.accept()
    sp = PN.StockPanel(job.Stock)
    sp.reject()
    assert job.Stock.Shape.isValid()


def test_tool_library_dialog(tmp_path):
    d = PN.ToolLibraryDialog(path=str(tmp_path / "tools.json"))
    assert d is not None


def _capture(monkeypatch, module):
    shown = []
    monkeypatch.setattr(module, "run", lambda d: shown.append(d))
    return shown


def test_check_dialog_shows_codes_and_copies_problems(monkeypatch):
    from jigmaker.gui import dialogs
    shown = _capture(monkeypatch, dialogs)
    res = [("error", "JM-E102 The stock has no shape - double-click Stock."), ("ok", "Part 10 x 10 x 5 mm"),
           ("warn", "JM-W203 Not programmed: Face7")]
    dialogs.show_check(res, "Check job")
    dlg = shown[0]
    html = dlg.findChildren(QtWidgets.QTextBrowser)[0].toHtml()
    assert "code:JM-E102" in html and "code:JM-W203" in html
    btn = [b for b in dlg.findChildren(QtWidgets.QPushButton) if b.text().startswith("Copy problems")][0]
    assert btn.text() == "Copy problems (2)"
    btn.click()
    assert QtWidgets.QApplication.clipboard().text().splitlines() == [res[0][1], res[2][1]]
    label = [lb for lb in dlg.findChildren(QtWidgets.QLabel) if "Click a code" in lb.text()][0]
    dlg.findChildren(QtWidgets.QTextBrowser)[0].anchorClicked.emit(QtCore.QUrl("code:JM-E102"))
    assert "Double-click Stock" in label.text()


def test_error_codes_dialog_finds_a_pasted_message(monkeypatch):
    from jigmaker.gui import dialogs
    from jigmaker import errors
    shown = _capture(monkeypatch, dialogs)
    dialogs.error_codes_dialog("JM-W301")
    dlg = shown[0]
    table = dlg.findChildren(QtWidgets.QTableWidget)[0]
    visible = [table.item(r, 0).text() for r in range(table.rowCount()) if not table.isRowHidden(r)]
    assert visible == ["JM-W301"]
    find = dlg.findChildren(QtWidgets.QLineEdit)[0]
    find.setText("02 Saw cut: Face3 is not a flat face of the part - a saw cut follows a flat face.")
    visible = [table.item(r, 0).text() for r in range(table.rowCount()) if not table.isRowHidden(r)]
    assert visible == ["JM-W303"]
    find.setText("")
    assert all(not table.isRowHidden(r) for r in range(table.rowCount())) and \
        table.rowCount() == len(errors.CATALOG)


def test_crash_dialog_copies_code(monkeypatch):
    from jigmaker.gui import common
    from jigmaker import errors
    boxes = []

    def fake_run(box):
        boxes.append(box)
        btn = [b for b in box.buttons() if b.text() == "Copy code"][0]
        monkeypatch.setattr(box, "clickedButton", lambda: btn)
    monkeypatch.setattr(common, "run", fake_run)
    try:
        {}["nope"]
    except KeyError as ex:
        common.show_error("Generate jigs", ex, "trace")
        code = errors.crash_code(ex)
    assert code in boxes[0].windowTitle() and code in boxes[0].text()
    assert QtWidgets.QApplication.clipboard().text().startswith(code + " Generate jigs failed")


def test_every_jig_setting_is_in_a_panel_section():
    from jigmaker.doc import jig as JIG
    shown = {p for _, props, _, _ in PN.JIG_SECTIONS for p in props}
    assert {f[1] for f in JIG.FIELDS if f[0] != "App::PropertyStringList"} - shown == set()


def test_jig_panel_shows_only_sections_that_apply(job):
    jigs = jm.generate(job)
    job.Document.recompute()
    p = PN.JigPanel(jigs[0])
    titles = p.visible_sections()
    assert titles["Fit on the stock"] and titles["Drill guides"] and "Template" not in titles
    assert titles["Locating pegs"] and titles["Labels"]          # pages of the More settings box
    assert not (titles["Sleeve"] and titles["Clamshell"])
    p.widgets["JigStyle"].setCurrentIndex(p.widgets["JigStyle"].findText("Clamshell"))
    titles = p.visible_sections()
    assert titles["Clamshell"] and not titles["Sleeve"]
    assert p.widgets["CoverDepth"].specialValueText() == "Auto (60%)" and p.widgets["Clearance"].suffix() == " mm"
    p.reject()


def test_dashboard_walks_through_the_steps():
    from jigmaker.plan import status, check
    doc = App.newDocument("dash")
    j, _ = W.wf_plate_drill_tap(doc)
    doc.recompute()
    for o in list(jm.operations(j)):
        jm.remove(j, o)
    doc.recompute()
    s = status.steps(j)
    assert [x.key for x in s] == ["part", "stock", "ops", "jigs", "check", "post"]
    assert status.next_step(s).key == "ops"
    jm.add(j, W.OPS.Drill)
    doc.recompute()
    assert status.next_step(status.steps(j)).key == "jigs"
    jm.generate(j)
    doc.recompute()
    assert status.jigs_up_to_date(j)
    assert status.next_step(status.steps(j)).key == "check"
    res = jm.check(j)
    s = status.steps(j, res)
    assert s[4].state in ("done", "warn") and status.next_step(s).key == "post"
    jm.add(j, W.OPS.Countersink)
    jm.operations(j)[0].Active = False
    doc.recompute()
    s = status.steps(j)
    assert s[3].state == "todo" and "Out of date" in s[3].detail
    check.LAST[j.Name] = res
    ran = []
    GUI.runCommand = lambda c: ran.append(c)
    p = PN.JobPanel(j)
    assert "Next: Jigs" in p.next.text()
    assert isinstance(p.getStandardButtons(), int)
    p.run("JM_GenerateJigs")
    assert ran == ["JM_GenerateJigs"]


def test_warning_badge_icon(tmp_path, monkeypatch):
    import types as T_
    from jigmaker import log, paths
    from jigmaker.gui import viewproviders as VP
    monkeypatch.setattr(log, "log_dir", lambda: str(tmp_path))
    out = VP.badged(paths.icon("OpDrill.svg"))
    assert out.endswith("_warn.png") and os.path.exists(out)
    assert VP.has_problems(T_.SimpleNamespace(Warnings=["Choose a tap from your tool library."]))
    assert not VP.has_problems(T_.SimpleNamespace(Warnings=["INFO: hardware: 4 x M4 bolts"]))
    assert VP.has_problems(T_.SimpleNamespace(Warnings=[], FitWarning="The part sticks out of the stock"))


def test_stock_lets_clicks_through_to_the_part():
    import types as T_
    from jigmaker.gui import viewproviders as VP
    vo = T_.SimpleNamespace(Object=None, Selectable=True, DisplayMode="", ShapeColor=None, Transparency=0)
    VP.VPStock(vo)
    assert vo.Selectable is False
    vo.Selectable = True                       # a file saved before: fixed when it's opened
    vo.Proxy.attach(vo)
    assert vo.Selectable is False


def test_picking_makes_jigs_and_previews_click_through(monkeypatch):
    import types as T_
    from jigmaker.doc import tree
    vos = [T_.SimpleNamespace(Selectable=True) for _ in range(3)]
    objs = [T_.SimpleNamespace(ViewObject=v) for v in vos]
    monkeypatch.setattr(tree, "find_job", lambda o: "job")
    monkeypatch.setattr(tree, "jigs", lambda j: objs[:1])
    monkeypatch.setattr(tree, "operations", lambda j: objs[1:2])
    monkeypatch.setattr(tree, "simulation", lambda j: objs[2])
    lp = PN.LivePick()
    lp.obj = object()
    lp.watch_selection()
    assert [v.Selectable for v in vos] == [False, False, False]
    lp.unwatch()
    assert [v.Selectable for v in vos] == [True, True, True]


def test_freecad_apply_button_updates_without_closing(job):
    op = jm.operations(job)[0]
    p = PN.OperationPanel(op)
    B = QtWidgets.QDialogButtonBox
    assert p.getStandardButtons() == PN.flag(B.Ok) | PN.flag(B.Apply) | PN.flag(B.Cancel)
    called = []
    p.apply = lambda: called.append(1)
    p.clicked(PN.flag(B.Apply))
    p.clicked(PN.flag(B.Ok))
    assert called == [1]
    assert all(w.windowTitle() for w in p.form)


def test_stock_panel_hides_settings_that_dont_apply(job):
    p = PN.StockPanel(job.Stock)
    p.type.setCurrentIndex(p.type.findText("Standard stock (catalog)"))
    prof = p.widgets["Profile"]
    prof.setCurrentIndex(prof.findText("Flat bar"))
    assert p.widgets["AngleCorner"].isHidden() and not p.widgets["Turn"].isHidden()
    prof.setCurrentIndex(prof.findText("Round bar"))
    assert p.widgets["Turn"].isHidden()
    prof.setCurrentIndex(prof.findText("Angle"))
    assert not p.widgets["AngleCorner"].isHidden()
    al = p.widgets["Alignment"]
    al.setCurrentIndex(al.findText("Centered"))
    assert p.widgets["FlushCorner"].isHidden()
    p.reject()


def test_clicking_a_listed_face_again_removes_it():
    doc = App.newDocument("toggle")
    j, _ = W.wf_slot_bar(doc)
    doc.recompute()
    op = [o for o in jm.operations(j) if type(o.Proxy).FACES_HELP][0]
    p = PN.OperationPanel(op)
    p.pick.setChecked(True)
    for _ in range(2):
        _click(j.Model, "Face1")
        p._clicked = ["Face1"]
        p.live_pick()
    assert "Face1" not in list(op.Faces)
    _click(j.Model, "Face1")
    p._clicked = ["Face1"]
    p.live_pick()
    assert "Face1" in list(op.Faces)
    p.reject()


def test_simulation_steps_through_operations():
    from jigmaker.doc import simulation as SIM
    doc = App.newDocument("simstep")
    j, _ = W.wf_slot_bar(doc)
    doc.recompute()
    n = len(jm.operations(j))
    full = SIM.simulate(j)
    first = SIM.simulate(j, 1)
    assert "(1 of %d)" % n in first["showing"] and first["missing"] == []
    assert first["shape"].Volume > full["shape"].Volume
    assert full["showing"].startswith("after all")


def test_toolbars_are_cut_drill_tap_and_every_command_exists():
    from jigmaker.gui import commands as C
    names = {n for n, _ in C.COMMANDS} | {"JM_Op" + cls.__name__ for cls in C.OPS.KINDS}
    assert C.OPS_TOOLBAR == ["JM_OpSawCut", "JM_OpDrill", "JM_OpTap", "JM_MoreOps"]
    for lst in (C.JOB_TOOLBAR, C.OPS_TOOLBAR, C.MORE_OPS, C.PROGRAM_TOOLBAR, C.PROGRAM_MORE, C.MENU):
        for n in lst:
            assert n == "Separator" or n in names, n
    every_op = {"JM_Op" + cls.__name__ for cls in C.OPS.KINDS}
    assert every_op <= set(C.OPS_TOOLBAR) | set(C.MORE_OPS)
    res = C.MoreOps().GetResources()
    assert res["MenuText"] == "More operations..." and len(C.MoreOps().GetCommands()) == 13


def test_new_job_starts_from_a_standard_bar():
    """A 10 x 40 mm part comes from 10 x 40 mm flat bar (metric and inch catalogs are both tried)."""
    from jigmaker.gui import samples
    doc = App.newDocument("defaultstock")
    p = samples.motor_mount(doc)
    doc.recompute()
    j = jm.new_job(p, doc)
    doc.recompute()
    assert j.Stock.StockType == "Standard stock (catalog)" and j.Stock.Profile == "Flat bar"
    assert j.Stock.Catalog == "Metric" and j.Stock.Size == "10 x 40 mm" and j.Stock.CutList


def test_motor_mount_cut_to_length_drill_tap_mill():
    """The demo part the whole way: length jig first, drill + tap in one setup, counterbores, a flat-bottom hole
    milled through a steel bushing, a staged setup sheet with what to buy."""
    import os
    import tempfile
    from jigmaker.gui import samples
    from jigmaker.output import post
    from jigmaker.plan import advisor, shopsteps
    doc = App.newDocument("motormount")
    p = samples.motor_mount(doc)
    doc.recompute()
    j = jm.new_job(p, doc)
    W.set_stock(j, LengthAllowance=4)
    g = {k: ticked for k, _, ticked in advisor.groups(j)}
    assert g["cutoff"] and g["holes"] and g["mill:End mill 8 mm:+Z (Top)"]
    assert g["tap:Tap M6x1:+Z (Top)"] is False        # plain tap-drill holes: the tap is offered, you tick it
    assert not [k for k in g if k.startswith("tap:") and "M6" not in k]     # counterbored / flat holes aren't taps
    assert "size" not in g and "size-file" not in g                       # the bar is the part's section: no rips
    advisor.add_suggested(j, only=[k for k, t in g.items() if t] + ["tap:Tap M6x1:+Z (Top)"])
    doc.recompute()
    ops = jm.operations(j)
    assert [o.Label for o in ops] == ["01 Cut to length", "02 Drill", "03 Tap", "04 Counterbore", "05 Mill (bushing)"]
    assert "4 hole(s)" in ops[1].Summary                                  # tap / mill holes are drilled by them
    assert [l.split()[0] for l in ops[2].Program] == ["DRILL", "TAP"] * 2
    assert [l.split()[0] for l in ops[4].Program][:2] == ["DRILL", "MILL"]
    jigs = jm.generate(j)
    doc.recompute()
    assert [x.Family for x in jigs] == ["cutoff", "drill", "counterbore", "mill"]
    from jigmaker.doc import jig as JIG
    st = JIG.guide_steps(jigs[-1])
    assert all(s.steel is not None and s.steel.describe().startswith("DIN 179 A 8 x 12 x 16") for s in st)
    assert sum(n.startswith(("1st end", "2nd end")) for n in jigs[0].Notes) == 2   # the length block's two sockets
    res = jm.check(j)
    assert not [m for lv, m in res if lv == "error"]
    titles = [t for t, _ in shopsteps.stages(j)]
    assert titles == ["Buy", "Print", "Cut to length", "Drill and tap", "Mill", "Finish and check"]
    out = tempfile.mkdtemp()
    path, files = post.post_process(j, out)
    html = open(path).read()
    for w in ("Shop steps", "Steel drill bushings", "DIN 179", "Depth spacers", "shaft collar", "Locates on",
              "Drill and tap without unclamping", "Drill out, then mill"):
        assert w in html, w
    assert any("depth_spacer" in f for f in files) and any("press_fit_coupon" in f for f in files)
    assert os.path.exists(os.path.join(out, [f for f in files if "depth_spacer" in f][0]))
    # one organized folder + a zip of it; the README says what to buy, with prices only there
    import zipfile
    zp = [f for f in files if f.endswith(".zip")]
    assert len(zp) == 1 and os.path.exists(os.path.join(out, zp[0]))
    names = zipfile.ZipFile(os.path.join(out, zp[0])).namelist()
    assert any(n.endswith("/README.txt") for n in names) and any(n.endswith("_setup_sheet.html") for n in names)
    assert all("/STL/" in n for n in names if n.endswith(".stl"))
    rd = open(os.path.join(out, [f for f in files if f.endswith("README.txt")][0])).read()
    for w in ("WHAT TO BUY", "McMaster-Carr", "Estimated prices", "drill", "Hand tools", "This job", "STL/"):
        assert w in rd, w
    assert "$" in rd and "Estimated prices" not in html


def test_settings_dialog_saves_the_bushing_choice(monkeypatch):
    from jigmaker.gui import dialogs as D
    from jigmaker.shop import settings
    saved = {}

    def accept(dlg):
        for cb in dlg.findChildren(QtWidgets.QComboBox):
            if cb.findText("Steel drill bushings") >= 0:
                cb.setCurrentText("Steel drill bushings")
        return True
    monkeypatch.setattr(D, "run", accept)
    monkeypatch.setattr(settings, "save", lambda d: saved.update(d))
    assert D.settings_dialog()
    assert saved["Bushings"] == "Steel drill bushings"


def test_jig_steps_panel_numbers_and_steps_through():
    """How to use the jigs: steps 1..4 for the Body (length block, drill guide, two saw blocks), Back / Next show one
    step at a time, closing removes the view and shows the part again."""
    from jigmaker.gui import stepsview as SV
    doc = App.newDocument("steps")
    job, _ = W.wf_small_body_pushed_home(doc)
    doc.recompute()
    jm.generate(job)
    doc.recompute()
    p = SV.StepsPanel(job)
    assert [st.number for st, _ in p.view] == [1, 2, 3, 4]
    assert "length block" in p.head.text().lower() and p.where.text() == "Step 1 of 4"
    assert doc.getObject("JigMakerSteps") is not None
    p.next.click()
    p.next.click()
    assert p.head.text().startswith("3.") and "saw block 1" in p.head.text()
    assert "posts" in p.text.toPlainText()
    p.next.click()
    assert not p.next.isEnabled()
    p.all.click()
    assert "4 steps" in p.where.text()
    p.reject()
    assert doc.getObject("JigMakerSteps") is None
    import shiboken6                # FreeCAD's task dialog owns the form; here it must go before Qt shuts down
    shiboken6.delete(p.form)


def _walk_job(doc, shape, name="Walk", allowance=3.0):
    from workflows import feature, set_stock
    job = jm.new_job(feature(doc, name, shape), doc)
    set_stock(job, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar")
    job.Stock.LengthAllowance = allowance
    doc.recompute()
    return job


def _pick(p, value):
    for rb in p.radios:
        if rb.property("value") == value:
            rb.setChecked(True)
            return rb
    raise AssertionError("no option %s on %s" % (value, p.head.text()))


def test_auto_program_walks_through_each_question():
    """Auto-program asks one thing at a time: the length block, the step (saw it only, here), the 5.0 hole (threaded:
    M6x1 picked from the list), the 5.7 hole (plain). The summary says what was chosen; Add operations makes exactly
    that - a Saw cut with Finish Saw only, a Tap M6x1 on the 5.0 hole, the 5.7 hole drilled."""
    from jigmaker.doc import operations as OPS
    doc = App.newDocument("walk")
    job = _walk_job(doc, BB.body_shape().cut(Part.makeCylinder(2.5, 30, App.Vector(24, 7.5, -5))))
    p = AW.AutoProgramPanel(job)
    assert p.where.text() == "Question 1 of 4" and "length" in p.head.text().lower()
    p.next.click()
    assert "step" in p.head.text() and "top (+Z)" in p.head.text()
    assert [rb.property("value") for rb in p.radios] == ["saw_file", "saw", "file", "skip"]
    _pick(p, "saw")
    p.next.click()
    assert "5.00" in p.head.text() and "tap drill size for M6x1" in p.text.text()
    assert p.group.checkedButton().property("value") == "drill"         # a plain hole can't say: drilled
    assert not p.tap.isEnabled()
    _pick(p, "tap")
    assert p.tap.isEnabled() and p.tap.currentText().startswith("M6x1")
    p.next.click()
    assert "5.70" in p.head.text() and [rb.property("value") for rb in p.radios] == ["drill", "tap", "skip"]
    assert p.tap.currentText().startswith('1/4"-28')     # any hole can be tapped: the closest tap drill (5.41) first
    p.back.click()                                                       # back: the answer is kept
    assert p.group.checkedButton().property("value") == "tap" and p.tap.currentText().startswith("M6x1")
    p.next.click()
    p.next.click()
    assert p.where.text() == "Summary" and p.next.text() == "Add operations"
    s = p.summary.toPlainText()
    assert "Saw it only" in s and "M6x1" in s and "A plain drilled hole" in s
    p.next.click()                                                       # Add operations
    ops = jm.operations(job)
    saws = [o for o in ops if isinstance(o.Proxy, OPS.SawCut)]
    taps = [o for o in ops if isinstance(o.Proxy, OPS.Tap)]
    assert len(saws) == 1 and saws[0].Finish == "Saw only"
    assert len(taps) == 1 and taps[0].ToolName == "Tap M6x1" and len(taps[0].Holes) == 1
    assert any(isinstance(o.Proxy, OPS.Cutoff) for o in ops) and any(isinstance(o.Proxy, OPS.Drill) for o in ops)
    import shiboken6
    shiboken6.delete(p.form)


def test_auto_program_measures_a_modelled_thread():
    """An imported part with a MODELLED M6x1 thread (helical faces): its question shows the 2D section, says what was
    measured, suggests tapping it with M6x1 (the best match, first in the list) - and skipping the hole works."""
    from jigmaker.doc import operations as OPS
    doc = App.newDocument("walkthread")
    s = TM.threaded_hole(Part.makeBox(30, 20, 10), App.Vector(15, 10, 10), App.Vector(0, 0, -1), 10.0, 6.0, 1.0)
    job = _walk_job(doc, s, "Threaded", allowance=0.0)
    p = AW.AutoProgramPanel(job)
    while "hole" not in p.head.text().lower():
        p.next.click()
    assert "modelled thread" in p.text.text() and "pitch 1.000 mm" in p.text.text() and "M6x1" in p.head.text()
    assert p.group.checkedButton().property("value") == "tap"
    assert p.tap.currentText().startswith("M6x1") and "matches" in p.tap.currentText()
    assert not p.picture.isHidden() and not p.picture.pixmap().isNull()
    first = p.tap.itemText(0)
    assert first.startswith("M6x1")
    _pick(p, "skip")
    p.rest.click()
    assert "Skip them" in p.summary.toPlainText()
    p.next.click()
    assert not [o for o in jm.operations(job) if isinstance(o.Proxy, (OPS.Tap, OPS.Drill))]
    import shiboken6
    shiboken6.delete(p.form)


def test_tap_panel_shows_the_modelled_thread():
    """A Tap operation on an imported part's modelled M6x1 thread: its panel has a Thread box with the 2D section,
    the measurements, and a tick that Tap M6x1 fits it. Change the tap to M8x1.25 and it says it doesn't, and names
    the closest. Holes without a modelled thread: no Thread box at all."""
    from jigmaker.doc import operations as OPS
    doc = App.newDocument("tappic")
    s = TM.threaded_hole(Part.makeBox(30, 20, 10), App.Vector(15, 10, 10), App.Vector(0, 0, -1), 10.0, 6.0, 1.0)
    job = _walk_job(doc, s, "TapPic", allowance=0.0)
    tap = jm.add(job, OPS.Tap, tool=next(t for t in __import__("jigmaker.shop.tools", fromlist=["x"]).load()
                                         if t["name"] == "Tap M6x1"))
    doc.recompute()
    p = PN.OperationPanel(tap)
    assert p.thread_pic is not None and not p.thread_pic.pixmap().isNull()
    t = p.thread_text.text()
    assert "pitch 1.000 mm" in t and "M6x1 matches it" in t, t
    assert any("modelled thread, pitch 1.00" in p.hole_list.item(i).text() for i in range(p.hole_list.count()))
    k = next(i for i in range(p.tool.count()) if p.tool.itemText(i).startswith("Tap M8x1.25"))
    p.tool.setCurrentIndex(k)
    t = p.thread_text.text()
    assert "M8x1.25 does NOT match it" in t and "closest in your library: M6x1" in t, t
    assert p.thread_match.isEnabled()
    p.thread_match.click()                                    # one click back to the tap that fits
    assert p.tool.currentText().startswith("Tap M6x1") and "M6x1 matches it" in p.thread_text.text()
    assert not p.thread_match.isEnabled()
    p.reject()
    # a new Tap operation on that side picks the matching tap by itself (not the last tap used)
    jm.add(job, OPS.Tap, tool=next(t for t in __import__("jigmaker.shop.tools", fromlist=["x"]).load()
                                   if t["name"] == "Tap M3x0.5"))
    fresh = jm.add(job, OPS.Tap)
    assert fresh.ToolName == "Tap M6x1", fresh.ToolName
    import shiboken6
    shiboken6.delete(p.form if not isinstance(p.form, list) else p.form[0])
    plain = jm.new_job(__import__("workflows").feature(doc, "Plain", Part.makeBox(30, 20, 10).cut(
        Part.makeCylinder(2.5, 20, App.Vector(15, 10, -5)))), doc)
    tap2 = jm.add(plain, OPS.Tap)
    doc.recompute()
    p2 = PN.OperationPanel(tap2)
    assert p2.thread_pic is None
    p2.reject()


def test_auto_program_with_nothing_to_ask_and_cancel():
    """A part the stock already is (exact bounding-box stock, no holes): the walk-through goes straight to its
    summary and says there's nothing to ask; Cancel adds nothing."""
    doc = App.newDocument("walknothing")
    from workflows import feature
    job = jm.new_job(feature(doc, "Plain", Part.makeBox(30, 20, 10)), doc)
    job.Stock.StockType = "Bounding box"
    doc.recompute()
    p = AW.AutoProgramPanel(job)
    assert p.where.text() == "Summary" and "Nothing to ask" in p.text.text()
    assert p.reject() and not jm.operations(job)
    import shiboken6
    shiboken6.delete(p.form)


def test_tap_panel_without_a_tool_or_holes():
    """A Tap operation on a part with no holes and no tool picked: the panel opens, no Thread box, no crash."""
    from jigmaker.doc import operations as OPS
    doc = App.newDocument("tapnothing")
    from workflows import feature
    job = jm.new_job(feature(doc, "NoHoles", Part.makeBox(30, 20, 10)), doc)
    o = jm.add(job, OPS.Tap)
    doc.recompute()
    p = PN.OperationPanel(o)
    assert p.thread_pic is None
    p.reject()


def _fresh_tool_memory():
    """Like a new FreeCAD profile: no 'last tap / reamer used' remembered."""
    from jigmaker.shop import settings
    pr = settings._param()          # the same store Jig Maker reads (test_unit's stand-in can swap FreeCAD)
    for k in ("LastTool_Tap", "LastTool_Ream", "LastTool_MillBushing"):
        pr.SetString(k, "")         # (the stand-in has no RemString; empty = nothing remembered)


def _plate_with_holes(name):
    from workflows import feature
    doc = App.newDocument(name)
    s = Part.makeBox(60, 30, 8).cut([Part.makeCylinder(2.5, 20, App.Vector(15, 15, -5)),      # M6 tap drill
                                     Part.makeCylinder(3.0, 20, App.Vector(45, 15, -5))])     # 6 mm reamer size
    job = jm.new_job(feature(doc, name, s), doc)
    doc.recompute()
    return doc, job


def test_new_tap_from_the_toolbar_opens_and_follows_the_picked_hole():
    """Real FreeCAD 26.3: a Tap added from the toolbar has no tool yet - its panel crashed as it opened (no panel
    at all) and the tap stayed the first in the list (M1.6) whatever hole you picked. Now it opens, and the tap
    follows the hole you tick until you choose one yourself."""
    from jigmaker.doc import operations as OPS
    _fresh_tool_memory()
    doc, job = _plate_with_holes("newtap")
    o = jm.add(job, OPS.Tap)
    doc.recompute()
    assert not o.ToolName
    p = PN.OperationPanel(o)
    assert p.hole_list is not None and p.hole_list.count() == 2
    m6 = next(h for h in p.holes if abs(h.diameter - 5.0) < 0.01)
    _click(job.Model, m6.faces[0])
    p.hole_pick.setChecked(True)
    p.live_pick()
    assert o.ToolName == "Tap M6x1", o.ToolName
    p.tool.setCurrentIndex((p.tool.currentIndex() + 1) % p.tool.count())      # you choose a tap: it stays
    mine = o.ToolName
    other = next(h for h in p.holes if h is not m6)
    _click(job.Model, other.faces[0])
    p.live_pick()
    assert o.ToolName == mine
    p.accept()


def test_holes_picked_first_give_a_new_op_its_tool():
    from jigmaker.doc import operations as OPS
    _fresh_tool_memory()
    doc, job = _plate_with_holes("pickedfirst")
    from jigmaker.geom import holes as H
    from jigmaker.doc.props import part_shape
    hs = {round(h.diameter, 1): h.key for h in H.find_holes(part_shape(job.Model))}
    t = jm.add(job, OPS.Tap, holes=[hs[5.0]])
    r = jm.add(job, OPS.Ream, holes=[hs[6.0]])
    assert t.ToolName == "Tap M6x1" and "6 mm" in r.ToolName, (t.ToolName, r.ToolName)
    for o in (t, r):                     # their panels open too
        PN.OperationPanel(o).reject()


def test_every_operation_panel_opens_from_the_toolbar():
    """Each kind added with no tool and nothing picked (a new FreeCAD profile, straight from the toolbar): its panel
    opens. (Real FreeCAD 26.3: Tap, Ream, Countersink, Counterbore, Mill, Dremel and Straightedge panels crashed.)"""
    from jigmaker.doc import operations as OPS
    doc, job = _plate_with_holes("everypanel")
    for cls in OPS.KINDS:
        _fresh_tool_memory()
        o = jm.add(job, cls)
        doc.recompute()
        PN.OperationPanel(o).reject()


def test_a_guessed_tool_isnt_remembered_as_yours():
    from jigmaker.doc import operations as OPS
    _fresh_tool_memory()
    doc, job = _plate_with_holes("guess")
    first = jm.add(job, OPS.Tap)
    doc.recompute()
    PN.OperationPanel(first).reject()           # opened and cancelled: it guessed the first tap in the list
    second = jm.add(job, OPS.Tap)
    doc.recompute()
    assert not second.ToolName, second.ToolName  # the guess wasn't saved as "the tap you last used"
    p = PN.OperationPanel(second)
    m6 = next(h for h in p.holes if abs(h.diameter - 5.0) < 0.01)
    _click(job.Model, m6.faces[0])
    p.hole_pick.setChecked(True)
    p.live_pick()
    assert second.ToolName == "Tap M6x1"
    p.accept()                                    # OK: now it's yours
    assert jm.add(job, OPS.Tap).ToolName == "Tap M6x1"


def test_cancel_on_a_just_added_operation_removes_it():
    from jigmaker.doc import operations as OPS
    doc, job = _plate_with_holes("cancelnew")
    o = jm.add(job, OPS.Tap, tool=W.tool("Tap M6x1"))
    old = jm.add(job, OPS.Drill)
    doc.recompute()
    name = o.Name                                # (real FreeCAD: a deleted object can't even give its name)
    PN.NEW_OPS.add(name)                         # as the toolbar command marks it
    PN.OperationPanel(o).reject()
    for _ in range(5):
        APP.processEvents()
    assert name not in [x.Name for x in jm.operations(job)] and doc.getObject(name) is None
    PN.OperationPanel(old).reject()             # an op you already had stays
    for _ in range(5):
        APP.processEvents()
    assert old in jm.operations(job)


def test_panels_leave_open_to_freecad():
    """FreeCAD calls a task panel's open() with no arguments as it shows it: ours mustn't have one."""
    for cls in (PN.OperationPanel, PN.JigPanel, PN.StockPanel, PN.JobPanel):
        assert not hasattr(cls, "open"), cls


def test_fit_coupon_keeps_to_a_few_sizes():
    """The coupon tests one hole oversize for every size: up to 4 sizes spread over the range (big countersink
    bodies left off), near-equal sizes once - not a hole for every guide."""
    from jigmaker.output import post
    many = [("3.3", 3.3), ("3.4", 3.45), ("5.0", 5.0), ("5.8", 5.8), ("6.0", 6.0), ("6.6", 6.6), ("8.5", 8.5),
            ("csink", 16.5)]
    got = post.coupon_sizes(many)
    assert len(got) == 4 and got[0][1] == 3.3 and got[-1][1] == 8.5, got
    assert post.coupon_sizes([("csink", 16.5)]) == [("csink", 16.5)]
    c = post.fit_coupon(got, 0.1, post.COUPON_THICK, 0.25)
    bb = c.BoundBox
    assert bb.ZLength == post.COUPON_THICK and bb.XLength < 110 and bb.YLength < 60, (bb.XLength, bb.YLength)


def _modify_job(name):
    import rework as RW
    doc = App.newDocument(name)
    j = RW.modify(doc, name, RW.notch_plate(), [(80, 42.5, 4)], suggest=False)
    return doc, j, RW


def test_modify_stock_panel_lists_and_toggles_changes():
    """A Modify job's Stock panel: only Modify stock types; the change list; a click on a new hole adds it, a click
    on it again drops it; Cancel puts the picks back."""
    doc, j, RW = _modify_job("modpanel")
    from jigmaker.doc import stock as STK
    p = PN.StockPanel(j.Stock)
    kinds = [p.type.itemText(i) for i in range(p.type.count())]
    assert kinds[0] == STK.PICKED and "Standard stock (catalog)" not in kinds, kinds
    assert p.live_enabled() and not p.boxes["Changes"].isHidden()
    rows = lambda: [p.change_list.item(i).text() for i in range(p.change_list.count())]
    assert any("Notch" in r for r in rows()), rows()
    hole = RW.face_where(j.Model.Shape, (50, 25, 4))
    before = list(j.Stock.ChangedFaces)
    p._pick_change([hole])
    assert any(r.startswith("Hole") for r in rows()), rows()
    p._pick_change([hole])
    assert not any(r.startswith("Hole") for r in rows()), rows()
    p._pick_change([hole])
    p.reject()
    assert list(j.Stock.ChangedFaces) == before


def test_manufacture_stock_panel_has_no_modify_types(job):
    from jigmaker.doc import stock as STK
    p = PN.StockPanel(job.Stock)
    kinds = [p.type.itemText(i) for i in range(p.type.count())]
    assert STK.PICKED not in kinds and "Part - some holes already made" not in kinds, kinds
    p.reject()


def test_more_operations_takes_an_index_and_lists_every_op_in_modify(monkeypatch):
    from jigmaker.gui import commands as CM
    doc, j, RW = _modify_job("modmore")
    shown = []
    monkeypatch.setattr(QtWidgets.QMenu, "exec_", lambda self, *a: shown.extend(x.text() for x in self.actions()),
                        raising=False)
    monkeypatch.setattr(QtWidgets.QMenu, "exec", lambda self, *a: shown.extend(x.text() for x in self.actions()),
                        raising=False)
    monkeypatch.setattr(CM, "selected_job", lambda: j)
    CM.MoreOps().Activated(0)                 # FreeCAD hands a drop-down command the item's index
    assert any("Cut to length" in t for t in shown) and any("Blank template" in t for t in shown), shown



def test_modify_stock_panel_longer_now():
    """'Longer now at the right by 20 mm': listed, the part as it is now is 20 mm longer, droppable."""
    doc, j, RW = _modify_job("modlonger")
    p = PN.StockPanel(j.Stock)
    v0 = j.Stock.Shape.Volume
    p.longer_side.setCurrentIndex(p.longer_side.findText("-X (Left)"))
    if PN.is_quantity_box(p.longer_mm):
        p.longer_mm.setProperty("rawValue", 20.0)
    else:
        p.longer_mm.setValue(20.0)
    p._set_longer()
    rows = [p.change_list.item(i).text() for i in range(p.change_list.count())]
    assert any("Longer now by 20.0 mm at the left" in r for r in rows), rows
    assert abs(j.Stock.Shape.Volume - v0 - 20 * 50 * 8) < 1.0, (j.Stock.Shape.Volume, v0, j.Stock.FitWarning,
                                                                list(j.Stock.LongerNow))
    p.change_list.setCurrentRow(len(rows) - 1)
    p._drop_change()
    assert not list(j.Stock.LongerNow)
    p.accept()
