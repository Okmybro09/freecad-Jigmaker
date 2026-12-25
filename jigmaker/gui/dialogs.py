"""Dialogs: settings, Add suggested operations (tick boxes), Check job results, Plate from SVG, Getting started."""
import os
import re

from ..geom import svg
from ..shop import drills, materials, settings
from .. import errors
from .common import QtCore, QtWidgets, Gui, param, run


def _combo(items, cur):
    c = QtWidgets.QComboBox()
    c.addItems(items)
    c.setCurrentIndex(max(0, c.findText(cur)))
    return c


def _spin(lo, hi, value, suffix="", decimals=2, step=0.05, tip=""):
    w = QtWidgets.QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(decimals)
    w.setSingleStep(step)
    w.setSuffix(suffix)
    w.setValue(value)
    w.setToolTip(tip)
    return w


def _buttons(dlg, layout):
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    layout.addRow(bb) if isinstance(layout, QtWidgets.QFormLayout) else layout.addWidget(bb)


def bed_values(text):
    v = re.findall(r"[0-9.]+", text)
    if len(v) >= 2:
        return dict(BedX=v[0], BedY=v[1])
    return dict(BedX=v[0], BedY=v[0]) if v else {}


def settings_dialog():
    """Your shop: the drills you own, press speeds, material, units, printer bed and fit. Returns True if saved."""
    s = settings.get_all()
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Jig Maker settings")
    fl = QtWidgets.QFormLayout(dlg)
    w_set = _combo(drills.SET_NAMES, s["DrillSet"])
    w_match = _combo(drills.MATCH_MODES, s["DrillMatch"])
    w_mine = QtWidgets.QLineEdit(s["MyDrills"])
    w_mine.setToolTip("Comma separated. Examples: 3, 4.2mm, 1/4, 0.201in, #7, F")
    w_mat = _combo(materials.NAMES, s["Material"])
    w_units = _combo(["mm", "inch"], s["Units"])
    w_speeds = QtWidgets.QLineEdit(s["PressSpeeds"])
    w_speeds.setPlaceholderText("e.g. 620, 1100, 1720, 2340, 3100  (empty = show calculated rpm)")
    w_dens = QtWidgets.QLineEdit(s["PrintDensity"])
    w_infill = _spin(0.0, 100.0, settings.number("PrintInfill", 25.0), " %", decimals=0, step=5,
                     tip="The infill you slice the jigs with - for the filament estimate and the slicer note on the "
                         "sheet. 20-30 % is plenty: the walls carry the guide holes.")
    w_bed = QtWidgets.QLineEdit("%s x %s" % (s["BedX"], s["BedY"]))
    w_bed.setToolTip("Your printer's bed in mm, e.g. 220 x 220. Bigger jigs print as tiles that peg together.")
    for label, w in (("Drill set I own", w_set), ("Match holes to", w_match), ("My drills", w_mine),
                     ("Default material", w_mat), ("Setup sheet units", w_units),
                     ("Drill press speeds (rpm)", w_speeds), ("Filament density (g/cm³)", w_dens),
                     ("Infill you print with", w_infill), ("Printer bed (mm)", w_bed)):
        fl.addRow(label, w)
    fit = QtWidgets.QLabel("<b>Your printer's fit</b> (from the fit-test coupon) - used for every new jig:")
    fit.setWordWrap(True)
    fl.addRow(fit)
    w_comp = _spin(-1.0, 1.0, settings.number("HoleCompensation", 0.1), " mm",
                   tip="Added to the radius of every guide hole: raise it if drills are tight, lower it if they rattle.")
    w_clr = _spin(0.0, 2.0, settings.number("Clearance", 0.25), " mm",
                  tip="Gap between the stock and the jig: raise it if jigs are hard to push on.")
    w_eng = QtWidgets.QCheckBox("Engrave drill sizes and jig numbers")
    w_eng.setChecked(s["Engrave"] not in ("0", "False", "false", ""))
    from ..shop import bushings as BU
    w_bush = QtWidgets.QComboBox()
    w_bush.addItems(BU.STYLES)
    w_bush.setCurrentText(s.get("Bushings", BU.STYLES[0]))
    w_bush.setToolTip("Printed guide holes: the drill runs in the plastic. Steel drill bushings: a hardened DIN 179 / "
                      "ANSI P bushing pressed into the jig for each hole (the sheet lists them). Mill jigs always "
                      "use steel bushings.")
    fl.addRow("Hole compensation", w_comp)
    fl.addRow("Clearance on the stock", w_clr)
    fl.addRow("Guide the drills with", w_bush)
    fl.addRow(w_eng)
    note = QtWidgets.QLabel("These are defaults for new jobs. Each job also has Material / DrillSet / SheetUnits in "
                            "its properties.")
    note.setWordWrap(True)
    fl.addRow(note)
    _buttons(dlg, fl)
    if not run(dlg):
        return False
    settings.save(dict(DrillSet=w_set.currentText(), DrillMatch=w_match.currentText(), MyDrills=w_mine.text(),
                       Material=w_mat.currentText(), Units=w_units.currentText(), PressSpeeds=w_speeds.text(),
                       PrintDensity=w_dens.text(), PrintInfill="%.0f" % w_infill.value(), HoleCompensation="%.3f" % w_comp.value(),
                       Clearance="%.3f" % w_clr.value(), Engrave="1" if w_eng.isChecked() else "0",
                       Bushings=w_bush.currentText(), **bed_values(w_bed.text())))
    bad = [t for t in w_mine.text().split(",") if t.strip() and drills.parse(t) is None]
    if bad:
        QtWidgets.QMessageBox.information(Gui.getMainWindow(), "Jig Maker",
                                          "Could not read these drill sizes: %s" % ", ".join(bad))
    return True


def pick_suggestions(groups, advice=()):
    """One tick box per suggestion group. Returns the ticked keys ([] = cancelled)."""
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Add suggested operations")
    lay = QtWidgets.QVBoxLayout(dlg)
    head = QtWidgets.QLabel("<b>Tick what to add.</b> Your own operations are kept; pressing this again replaces only "
                            "the suggested operations of the groups you tick. Nothing is generated yet.")
    head.setWordWrap(True)
    lay.addWidget(head)
    boxes = []
    for key, text, on in groups:
        b = QtWidgets.QCheckBox(text)
        b.setChecked(on)
        b.setToolTip(key)
        lay.addWidget(b)
        boxes.append((key, b))
    if advice:
        more = QtWidgets.QLabel("<small>" + "<br>".join(advice) + "</small>")
        more.setWordWrap(True)
        lay.addWidget(more)
    _buttons(dlg, lay)
    return [k for k, b in boxes if b.isChecked()] if run(dlg) else []


def _coded_html(lvl, m, colors, marks):
    m = m.replace("<", "&lt;")
    found = errors.CODE_RE.search(m)
    if found and found.start() == 0:
        c = found.group(0)
        m = "<a href='code:%s' style='font-family:monospace;font-weight:bold'>%s</a> %s" % (c, c, m[found.end():])
    return "<span style='color:%s'>%s</span> %s" % (colors[lvl], marks[lvl], m)


def show_check(res, title):
    """Check job results. Problems carry a code: click it for what it means; Copy problems copies them all."""
    from ..plan import check
    colors = {"error": "#c00", "warn": "#b36b00", "ok": "#2e7d32"}
    marks = {"error": "&#10006;", "warn": "&#9888;", "ok": "&#10004;"}
    html = "<br>".join(_coded_html(l, m, colors, marks) for l, m in res)
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle(title)
    dlg.resize(680, 460)
    lay = QtWidgets.QVBoxLayout(dlg)
    tb = QtWidgets.QTextBrowser()
    tb.setOpenLinks(False)
    tb.setHtml(html)
    lay.addWidget(tb)
    explain = QtWidgets.QLabel("Click a code (JM-...) to see what it means and what to do.")
    explain.setWordWrap(True)
    explain.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    lay.addWidget(explain)
    tb.anchorClicked.connect(lambda url: explain.setText(
        errors.explain(url.toString().split(":", 1)[-1]).replace("\n", "<br>")))
    problems = [m for l, m in res if l in ("error", "warn")]
    row = QtWidgets.QHBoxLayout()
    cpp = QtWidgets.QPushButton("Copy problems (%d)" % len(problems))
    cpp.setEnabled(bool(problems))
    cpp.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText("\n".join(problems)))
    row.addWidget(cpp)
    cp = QtWidgets.QPushButton("Copy problem report")
    cp.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(check.problem_report()))
    row.addWidget(cp)
    close = QtWidgets.QPushButton("Close")
    close.clicked.connect(dlg.accept)
    row.addWidget(close)
    lay.addLayout(row)
    run(dlg)


def error_codes_dialog(code=""):
    """Every error code with what to do; type or paste a code (or a whole message) to find it."""
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Jig Maker error codes")
    dlg.resize(760, 520)
    lay = QtWidgets.QVBoxLayout(dlg)
    find = QtWidgets.QLineEdit()
    find.setPlaceholderText("Type or paste a code (e.g. JM-E102) or a message")
    lay.addWidget(find)
    table = QtWidgets.QTableWidget(len(errors.CATALOG), 3)
    table.setHorizontalHeaderLabels(["Code", "Problem", "What to do"])
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    for r, e in enumerate(errors.CATALOG):
        for c, v in enumerate((e.code if e.code != "JM-X0000" else "JM-Xnnnn", e.title, e.fix)):
            table.setItem(r, c, QtWidgets.QTableWidgetItem(v))
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)
    table.setWordWrap(True)
    lay.addWidget(table)

    def filt(text):
        t = text.strip()
        hit = errors.lookup(t) or (errors.lookup(errors.classify(t)) if errors.CODE_RE.search(t) or len(t) > 12
                                   else None)
        for r, e in enumerate(errors.CATALOG):
            show = (not t) or (hit is not None and e is hit) or (hit is None and t.lower() in
                                                                  (e.code + " " + e.title + " " + e.fix).lower())
            table.setRowHidden(r, not show)
    find.textChanged.connect(filt)

    def copy():
        rows = sorted({i.row() for i in table.selectedIndexes()}) or \
            [r for r in range(table.rowCount()) if not table.isRowHidden(r)]
        QtWidgets.QApplication.clipboard().setText("\n".join(
            "%s  %s - %s" % tuple(table.item(r, c).text() for c in range(3)) for r in rows))
    row = QtWidgets.QHBoxLayout()
    cp = QtWidgets.QPushButton("Copy")
    cp.clicked.connect(copy)
    row.addWidget(cp)
    close = QtWidgets.QPushButton("Close")
    close.clicked.connect(dlg.accept)
    row.addWidget(close)
    lay.addLayout(row)
    if code:
        find.setText(code)
    run(dlg)


def svg_dialog(path):
    """Thickness / scale / job options for Plate from SVG: (thickness, scale, make job, cut outline) or None."""
    items = svg.parse(path)
    par = param()
    inch = settings.get("Units") == "inch"
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Plate from SVG - " + os.path.basename(path))
    fl = QtWidgets.QFormLayout(dlg)
    info = QtWidgets.QLabel()
    info.setWordWrap(True)
    thick = _spin(0.1, 200, par.GetFloat("LastSvgThickness", 6.0), " mm", 3, 0.5)
    scale = _spin(0.001, 1000, 1.0, "", 4, 0.1,
                  "Use if the drawing came out the wrong size, e.g. 25.4 for a drawing made in inches without units, "
                  "or 0.75 / 1.333 for 72 vs 96 dpi exports")
    job_cb = QtWidgets.QCheckBox("Make the jig job now (part + stock; you add the operations)")
    job_cb.setChecked(True)
    cut_cb = QtWidgets.QCheckBox("Also cut the outline from oversize plate (chain drill)")

    def refresh(*_):
        res = svg.classify(items, scale.value())
        info.setText("<b>Found:</b><br>" + svg.summary(res, inch).replace("\n", "<br>") +
                     "<br><i>Check the size against your drawing before printing.</i>")
    scale.valueChanged.connect(refresh)
    refresh()
    fl.addRow(info)
    fl.addRow("Plate thickness", thick)
    fl.addRow("Scale", scale)
    fl.addRow(job_cb)
    fl.addRow(cut_cb)
    _buttons(dlg, fl)
    if not run(dlg):
        return None
    par.SetFloat("LastSvgThickness", thick.value())
    return thick.value(), scale.value(), job_cb.isChecked(), cut_cb.isChecked()


def getting_started():
    from . import guide
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Jig Maker - getting started")
    dlg.resize(640, 640)
    lay = QtWidgets.QVBoxLayout(dlg)
    tb = QtWidgets.QTextBrowser()
    tb.setHtml(guide.HTML)
    tb.setOpenExternalLinks(True)
    lay.addWidget(tb)
    b = QtWidgets.QPushButton("Close")
    b.clicked.connect(dlg.accept)
    lay.addWidget(b)
    run(dlg)



def fit_coupon_dialog(job=None):
    """After printing the fit-test coupon: which row fit, how the bar fit the pocket -> Settings (and this
    job's jigs). Returns (comp, clearance) when saved, else None."""
    from ..shop import fit
    from ..doc import tree
    jigs = tree.jigs(job) if job is not None else []
    first = jigs[0] if jigs else None
    comp = first.HoleCompensation.Value if first is not None else float(settings.get("HoleCompensation") or 0.1)
    clr = first.Clearance.Value if first is not None else float(settings.get("Clearance") or 0.25)
    dlg = QtWidgets.QDialog(Gui.getMainWindow())
    dlg.setWindowTitle("Fit coupon result")
    lay = QtWidgets.QVBoxLayout(dlg)
    lab = QtWidgets.QLabel("<b>Push each drill (shank end) into the coupon's holes.</b> The rows are marked with 1, 2 "
                           "and 3 dots on the left. Which row do your drills slide through with no play?")
    lab.setWordWrap(True)
    lay.addWidget(lab)
    vals = fit.row_values(comp)
    holes = QtWidgets.QButtonGroup(dlg)
    for i, ch in enumerate(fit.HOLE_CHOICES):
        txt = ch + ("   (guide hole oversize %.2f mm)" % vals[i] if i < 3 else "")
        b = QtWidgets.QRadioButton(txt)
        b.setChecked(i == 1)
        holes.addButton(b, i)
        lay.addWidget(b)
    lab2 = QtWidgets.QLabel("<b>The square pocket:</b> how does a 20 mm bar (or your stock) fit?")
    lab2.setWordWrap(True)
    lay.addWidget(lab2)
    pocket = QtWidgets.QButtonGroup(dlg)
    for i, ch in enumerate(fit.POCKET_CHOICES):
        b = QtWidgets.QRadioButton(ch)
        b.setChecked(i == 3)
        pocket.addButton(b, i)
        lay.addWidget(b)
    upd = QtWidgets.QCheckBox("Also update the %d jig(s) in %s" % (len(jigs), job.Label) if jigs else "")
    upd.setChecked(bool(jigs))
    upd.setVisible(bool(jigs))
    lay.addWidget(upd)
    result = QtWidgets.QLabel()
    result.setWordWrap(True)
    result.setObjectName("card")
    lay.addWidget(result)

    def preview(*_):
        c, k, notes = fit.result(comp, fit.HOLE_CHOICES[holes.checkedId()], clr, fit.POCKET_CHOICES[pocket.checkedId()])
        result.setText("New settings: guide hole oversize <b>%.2f mm</b>, clearance on the stock <b>%.2f mm</b>.%s"
                       % (c, k, ("<br>" + " ".join(notes)) if notes else ""))
    holes.buttonClicked.connect(preview)
    pocket.buttonClicked.connect(preview)
    preview()
    bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    if not run(dlg):
        return None
    c, k, _ = fit.result(comp, fit.HOLE_CHOICES[holes.checkedId()], clr, fit.POCKET_CHOICES[pocket.checkedId()])
    settings.save({"HoleCompensation": "%.3f" % c, "Clearance": "%.3f" % k})
    if jigs and upd.isChecked():
        for j in jigs:
            j.HoleCompensation, j.Clearance = c, k
            j.touch()
        job.Document.recompute()
    return c, k
