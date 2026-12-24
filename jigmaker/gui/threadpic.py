"""The picture of a modelled thread's 2D section (an imported STEP's helical faces, measured in geom/threadsec.py):
shown in Auto-program's question for the hole and in a Tap operation's panel."""
from .common import QtCore, QtGui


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
