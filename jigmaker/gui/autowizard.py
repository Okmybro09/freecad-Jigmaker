"""Auto-program as a walk-through: one question per thing it would do, in shop order.

Each side of the stock and each step: saw it then file it flush, saw it only, file it down, or skip it. Each group of
holes: a plain drilled hole, a threaded hole (which tap - a modelled thread in an imported STEP is measured from a 2D
section through its axis and the nearest taps are offered), a reamed hole, or skip. Then the rest (cut to length,
flats, the outline, milled holes). The faces a question is about are highlighted on the part. The last page sums it
up; Add operations makes them (nothing is generated - Generate jigs does that)."""
from ..plan import advisor as AD
from ..plan import threads as THR
from ..shop import tools as TL
from .common import App, Gui, QtCore, QtGui, QtWidgets, status
from .panels import flag


def _side_words(text):
    """'... from the +Z (Top)' -> '... from the top (+Z)'."""
    for d in ("+X (Right)", "-X (Left)", "+Y (Back)", "-Y (Front)", "+Z (Top)", "-Z (Bottom)"):
        sign, word = d.split(" ")
        text = text.replace(d, "%s (%s)" % (word.strip("()").lower(), sign))
    return text


def section_pixmap(th, tap=None, w=380, h=170):
    """The measured 2D section of a modelled thread: the metal (grey) above the zigzag, the major and minor
    diameters dashed, one pitch bracketed - and the picked tap's major diameter (orange) to compare."""
    pm = QtGui.QPixmap(w, h)
    pm.fill(QtGui.QColor("white"))
    prof = sorted(th.get("profile") or [])
    if len(prof) < 4:
        return pm
    pitch = th.get("pitch") or 1.0
    t0 = prof[0][0]
    span = min(4.0 * pitch, prof[-1][0] - t0)
    pts = [(t, s) for t, s in sorted(prof) if t0 <= t <= t0 + span]
    if len(pts) < 4:
        return pm
    rmin, rmax = th["minor"] / 2.0, th["major"] / 2.0
    dep = max(rmax - rmin, 0.05)
    lo, hi = rmin - 0.35 * dep, rmax + 0.35 * dep
    if tap is not None:
        hi = max(hi, tap["diameter"] / 2.0 + 0.15 * dep)
    mx, my = 12, 22

    def X(t):
        return mx + (t - t0) / max(span, 1e-6) * (w - mx - 12)

    def Y(s):
        return h - my - (s - lo) / (hi - lo) * (h - 2 * my)
    p = QtGui.QPainter(pm)
    try:
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        poly = QtGui.QPolygonF([QtCore.QPointF(X(t), Y(s)) for t, s in pts] +
                               [QtCore.QPointF(X(pts[-1][0]), 4), QtCore.QPointF(X(pts[0][0]), 4)])
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor("#c8c8c8"))
        p.drawPolygon(poly)
        p.setPen(QtGui.QPen(QtGui.QColor("#333"), 2))
        p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(X(t), Y(s)) for t, s in pts]))
        dash = QtGui.QPen(QtGui.QColor("#1565c0"), 1, QtCore.Qt.DashLine)
        p.setPen(dash)
        for r, name in ((rmax, "major Ø%.2f" % th["major"]), (rmin, "minor Ø%.2f" % th["minor"])):
            p.drawLine(QtCore.QPointF(mx, Y(r)), QtCore.QPointF(w - 10, Y(r)))
        p.setPen(QtGui.QColor("#1565c0"))
        p.drawText(QtCore.QPointF(mx + 4, Y(rmax) - 4), "major Ø%.2f" % th["major"])
        p.drawText(QtCore.QPointF(mx + 4, Y(rmin) + 14), "minor Ø%.2f" % th["minor"])
        if th.get("pitch"):
            # bracket one pitch: from the first peak to the next
            peaks = [t for (t, s) in pts if s >= rmax - 0.08 * dep]
            if peaks:
                a = peaks[0]
                b = a + pitch
                y = h - 6
                p.setPen(QtGui.QPen(QtGui.QColor("#2e7d32"), 1))
                p.drawLine(QtCore.QPointF(X(a), y), QtCore.QPointF(X(b), y))
                p.drawLine(QtCore.QPointF(X(a), y - 4), QtCore.QPointF(X(a), y + 2))
                p.drawLine(QtCore.QPointF(X(b), y - 4), QtCore.QPointF(X(b), y + 2))
                p.drawText(QtCore.QPointF(X(b) + 4, y), "pitch %.3f mm" % pitch)
        if tap is not None:
            p.setPen(QtGui.QPen(QtGui.QColor("#e8801a"), 2, QtCore.Qt.DashLine))
            y = Y(tap["diameter"] / 2.0)
            p.drawLine(QtCore.QPointF(mx, y), QtCore.QPointF(w - 10, y))
            p.drawText(QtCore.QPointF(w - 150, y - 4), "%s major Ø%.2f" % (tap["thread"], tap["diameter"]))
    finally:
        p.end()
    return pm


class AutoProgramPanel(object):
    """The walk-through, in FreeCAD's task panel."""

    def __init__(self, job):
        self.job, self.doc = job, job.Document
        self.lib = TL.load()
        self.qs = AD.questions(job)
        self.ans = {}
        self.i = 0
        self.made = None
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Auto-program")
        lay = QtWidgets.QVBoxLayout(self.form)
        self.where = QtWidgets.QLabel("")
        lay.addWidget(self.where)
        self.head = QtWidgets.QLabel("")
        f = self.head.font()
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.head.setFont(f)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.text = QtWidgets.QLabel("")
        self.text.setWordWrap(True)
        lay.addWidget(self.text)
        self.picture = QtWidgets.QLabel()
        self.picture.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.picture)
        self.box = QtWidgets.QGroupBox("Your choice")
        self.box_lay = QtWidgets.QVBoxLayout(self.box)
        lay.addWidget(self.box)
        self.radios = []
        self.group = QtWidgets.QButtonGroup(self.form)
        self.tap_row = QtWidgets.QWidget()
        tr = QtWidgets.QHBoxLayout(self.tap_row)
        tr.setContentsMargins(24, 0, 0, 0)
        tr.addWidget(QtWidgets.QLabel("Thread:"))
        self.tap = QtWidgets.QComboBox()
        self.tap.setToolTip("The tap to cut it with. For a modelled thread the closest matches come first - pick "
                            "the one whose pitch and major diameter match the measured ones.")
        tr.addWidget(self.tap, 1)
        self.tap.currentIndexChanged.connect(self._tap_changed)
        self.summary = QtWidgets.QTextBrowser()
        lay.addWidget(self.summary, 1)
        row = QtWidgets.QHBoxLayout()
        self.back = QtWidgets.QPushButton("< Back")
        self.next = QtWidgets.QPushButton("Next >")
        self.rest = QtWidgets.QPushButton("Suggested for the rest")
        self.rest.setToolTip("Take the suggested answer for every question still to come, and go to the summary")
        for b in (self.back, self.next, self.rest):
            row.addWidget(b)
        lay.addLayout(row)
        lay.addStretch(0)
        self.back.clicked.connect(lambda: self.show(self.i - 1))
        self.next.clicked.connect(self._next)
        self.rest.clicked.connect(lambda: self.show(len(self.qs)))
        self.show(0 if self.qs else len(self.qs))

    # ------------------------------------------------------------------ pages
    def _clear_options(self):
        for b in self.radios:
            self.group.removeButton(b)
        while self.box_lay.count():
            it = self.box_lay.takeAt(0)
            wdg = it.widget()
            if wdg is not None and wdg is not self.tap_row:
                wdg.setParent(None)
                wdg.deleteLater()
        self.box_lay.removeWidget(self.tap_row)
        self.tap_row.hide()
        self.tap_row.setParent(self.form)      # kept, owned by the panel (an orphan widget crashes Qt at exit)
        self.radios = []

    def show(self, i):
        self._record()
        self.i = max(0, min(len(self.qs), i))
        self._clear_options()
        if self.i == len(self.qs):
            return self._show_summary()
        q = self.qs[self.i]
        self.where.setText("Question %d of %d" % (self.i + 1, len(self.qs)))
        self.head.setText(_side_words(q["title"]))
        self.text.setText(_side_words(q["text"]))
        self.box.show()
        self.summary.hide()
        cur = AD.answer_value(q, self.ans)
        base, _, tname = str(cur).partition(":")
        for k, (val, label, helptext) in enumerate(q["options"]):
            rb = QtWidgets.QRadioButton(label + ("   (suggested)" if val == q["default"] else ""))
            rb.setProperty("value", val)
            self.group.addButton(rb, k)
            self.box_lay.addWidget(rb)
            self.radios.append(rb)
            if helptext:
                hl = QtWidgets.QLabel("<small>%s</small>" % helptext)
                hl.setWordWrap(True)
                hl.setContentsMargins(24, 0, 0, 4)
                self.box_lay.addWidget(hl)
            if val == "tap":
                self.box_lay.addWidget(self.tap_row)
                self.tap_row.show()
                self._fill_taps(q, tname)
            rb.setChecked(val == base)
            rb.toggled.connect(self._option_changed)
        self._option_changed()
        self._highlight(q)
        self.back.setEnabled(self.i > 0)
        self.next.setText("Next >")
        self.rest.setEnabled(True)
        return None

    def _show_summary(self):
        self.where.setText("Summary")
        self.head.setText("Here's the program")
        self.text.setText("Add operations makes these (your own operations stay). Nothing is generated yet - check "
                          "the operations, then Generate jigs." if self.qs else
                          "Nothing to ask about for this part - the stock is the part's size and it has no holes.")
        self.box.hide()
        self.picture.hide()
        self.summary.show()
        rows = AD.summary(self.job, self.ans)
        self.summary.setHtml("<table cellspacing=4>%s</table>" % "".join(
            "<tr><td>%d.</td><td><b>%s</b></td><td>%s</td></tr>" % (k + 1, _h(_side_words(t)), _h(c))
            for k, (t, c) in enumerate(rows)))
        self.back.setEnabled(bool(self.qs))
        self.next.setText("Add operations")
        self.rest.setEnabled(False)
        self._highlight(None)

    def _fill_taps(self, q, want=""):
        self.tap.blockSignals(True)
        self.tap.clear()
        names = list(q["extra"].get("taps") or [])
        th = q["extra"].get("thread")
        self._taps = []
        ranked = THR.match_measured(self.lib, th, 6) if th and th.get("pitch") else []
        fit = {t["name"]: (ep, ed, ok) for t, ep, ed, ok in ranked}
        for nm in names:
            t = TL.find(self.lib, nm)
            if t is None:
                continue
            if nm in fit:
                ep, ed, ok = fit[nm]
                label = "%s   pitch %.3f, major %.2f%s" % (t["thread"], t["pitch"], t["diameter"],
                                                         "  - matches" if ok else "  - %.0f%% off the pitch" %
                                                         (100 * ep) if ep > 0.005 else "")
            else:
                label = "%s   (tap drill %.2f mm)" % (t["thread"], t["tap_drill"])
            self.tap.addItem(label)
            self._taps.append(t)
        # every other tap too: you may know better
        for t in sorted(TL.of_kind(self.lib, "Tap"), key=lambda t: (t["diameter"], t["pitch"])):
            if t not in self._taps:
                self.tap.addItem("%s   (other)" % t["thread"])
                self._taps.append(t)
        want = want or q["extra"].get("tap") or ""
        idx = next((k for k, t in enumerate(self._taps) if t["name"] == want), 0)
        self.tap.setCurrentIndex(idx)
        self.tap.blockSignals(False)

    def _option_changed(self, *_):
        q = self.qs[self.i] if self.i < len(self.qs) else None
        tapping = self._chosen() == "tap"
        self.tap.setEnabled(tapping)
        th = q["extra"].get("thread") if q else None
        if th and th.get("profile"):
            self.picture.setPixmap(section_pixmap(th, self._tap_tool() if tapping else None))
            self.picture.setToolTip("The thread, sliced through its axis: the metal is grey")
            self.picture.show()
        else:
            self.picture.hide()

    def _tap_changed(self, *_):
        self._option_changed()

    def _tap_tool(self):
        k = self.tap.currentIndex()
        return self._taps[k] if 0 <= k < len(getattr(self, "_taps", [])) else None

    def _chosen(self):
        b = self.group.checkedButton()
        return b.property("value") if b is not None else None

    def _record(self):
        if not (0 <= self.i < len(self.qs)) or not self.radios:
            return
        v = self._chosen()
        if v is None:
            return
        if v == "tap":
            t = self._tap_tool()
            v = "tap:" + (t["name"] if t else "")
        self.ans[self.qs[self.i]["key"]] = v

    def _next(self):
        if self.i >= len(self.qs):
            self.accept()
            return
        self.show(self.i + 1)

    def _highlight(self, q):
        try:
            Gui.Selection.clearSelection()
            if q:
                for fc in q["faces"]:
                    Gui.Selection.addSelection(self.job.Model, fc)
        except Exception:
            pass

    # ------------------------------------------------------------------ task panel
    def getStandardButtons(self):
        return flag(QtWidgets.QDialogButtonBox.Cancel)

    def apply(self):
        self._record()
        self.doc.openTransaction("Auto-program")
        try:
            self.made = AD.add_suggested(self.job, answers=dict(self.ans))
            self.doc.commitTransaction()
        except Exception:
            self.doc.abortTransaction()
            raise
        self.doc.recompute()
        return self.made

    def accept(self):
        made = self.apply()
        self._close()
        status("Auto-program added %d operation(s) - check them (double-click to edit), then Generate jigs."
               % len(made or []))
        return True

    def reject(self):
        self._close()
        return True

    def _close(self):
        self._highlight(None)
        try:
            Gui.Control.closeDialog()
        except Exception:
            pass


def _h(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def open_panel(job):
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    Gui.Control.showDialog(AutoProgramPanel(job))
