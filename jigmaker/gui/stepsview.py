"""How to use the jigs, step by step, in the 3D view.

Every step (one per jig, one per saw block) is laid out left to right, numbered 1, 2, 3 ... and standing the way you
clamp it: the jig (orange, see-through), the part as it is at that step (grey), what comes off (red), the saw blade
lying on a block's top face (blue), its spacer (yellow). The panel steps through them with Back / Next and says what
to do; All steps shows the whole row. Closing the panel puts the normal view back and removes the steps view."""
from ..doc import tree
from ..output import steps as ST
from .common import App, Gui, QtCore, QtWidgets
from .panels import flag


class StepsPanel(object):
    def __init__(self, job):
        self.job, self.doc = job, job.Document
        self.hidden = []
        for o in [job.Model, job.Stock] + tree.jigs(job) + [tree.simulation(job)]:
            try:
                if o is not None and o.ViewObject.Visibility:
                    o.ViewObject.Visibility = False
                    self.hidden.append(o)
            except Exception:
                pass
        self.view = ST.build_view(job, self.doc)
        self.doc.recompute()
        self.i = 0
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Jig steps")
        lay = QtWidgets.QVBoxLayout(self.form)
        self.head = QtWidgets.QLabel("")
        f = self.head.font()
        f.setPointSize(f.pointSize() + 4)
        f.setBold(True)
        self.head.setFont(f)
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.where = QtWidgets.QLabel("")
        lay.addWidget(self.where)
        row = QtWidgets.QHBoxLayout()
        self.back = QtWidgets.QPushButton("< Back")
        self.next = QtWidgets.QPushButton("Next >")
        self.all = QtWidgets.QPushButton("All steps")
        for b in (self.back, self.next, self.all):
            row.addWidget(b)
        lay.addLayout(row)
        self.text = QtWidgets.QTextBrowser()
        self.text.setOpenExternalLinks(False)
        lay.addWidget(self.text, 1)
        key = QtWidgets.QLabel("<span style='color:#e8801a'>&#9632;</span> jig &nbsp; "
                               "<span style='color:#999'>&#9632;</span> part &nbsp; "
                               "<span style='color:#d33'>&#9632;</span> comes off &nbsp; "
                               "<span style='color:#3b82f6'>&#9632;</span> saw blade &nbsp; "
                               "<span style='color:#d4b020'>&#9632;</span> spacer")
        lay.addWidget(key)
        self.back.clicked.connect(lambda: self.show(self.i - 1))
        self.next.clicked.connect(lambda: self.show(self.i + 1))
        self.all.clicked.connect(self.show_all)
        if self.view:
            self.show(0)
        else:
            self.head.setText("No jigs yet")
            self.text.setPlainText("Add operations and click Generate jigs first.")

    def show(self, i):
        if not self.view:
            return
        self.i = max(0, min(len(self.view) - 1, i))
        for k, (st, objs) in enumerate(self.view):
            for o in objs:
                try:
                    o.ViewObject.Visibility = (k == self.i)
                except Exception:
                    pass
        st = self.view[self.i][0]
        head, lines = ST.instructions(self.job, st)
        self.head.setText(head)
        self.where.setText("Step %d of %d" % (self.i + 1, len(self.view)))
        self.text.setHtml("<ol style='margin-left:-20px'>%s</ol>" % "".join(
            "<li style='margin-bottom:6px'>%s</li>" % _html(x) for x in lines))
        self.back.setEnabled(self.i > 0)
        self.next.setEnabled(self.i < len(self.view) - 1)
        self._fit()

    def show_all(self):
        for st, objs in self.view:
            for o in objs:
                try:
                    o.ViewObject.Visibility = True
                except Exception:
                    pass
        self.head.setText("All steps, in order")
        self.where.setText("%d steps, left to right" % len(self.view))
        self.text.setHtml("<ol>%s</ol>" % "".join("<li>%s</li>" % _html(st.title) for st, _ in self.view))
        self._fit()

    def _fit(self):
        try:
            v = Gui.ActiveDocument.ActiveView
            v.viewIsometric()
            v.fitAll()
        except Exception:
            pass

    def getStandardButtons(self):
        return flag(QtWidgets.QDialogButtonBox.Close)

    def _close(self):
        try:
            ST.clear_view(self.doc)
        except Exception:
            pass
        for o in self.hidden:
            try:
                o.ViewObject.Visibility = True
            except Exception:
                pass
        self.doc.recompute()
        try:
            Gui.Control.closeDialog()
        except Exception:
            pass
        return True

    def reject(self):
        return self._close()

    def accept(self):
        return self._close()


def _html(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def open_panel(job):
    if Gui.Control.activeDialog():
        Gui.Control.closeDialog()
    Gui.Control.showDialog(StepsPanel(job))
