"""Engraved labels: fonts, text solids, cutting them into a jig."""
import os

import FreeCAD as App
import Part

from .base import Z, extrude, rect_circle
from .holes import ray_segments
from .bbox import tight as _tbb  # noqa: E402


def font_ok():
    return find_font() is not None


def tile_label(t, text, p, warnings):
    """Engrave a tile number on the top, somewhere flat and away from holes."""
    bb = _tbb(t)
    hgt = p.get("LabelHeight", 3.5)
    for fx, fy in ((0.5, 0.5), (0.25, 0.5), (0.75, 0.5), (0.5, 0.2), (0.5, 0.8)):
        c = App.Vector(bb.XMin + bb.XLength * fx, bb.YMin + bb.YLength * fy, 0)
        before = t.Volume
        t2 = engrave(t, [(text, c, 0.0, hgt, [])], find_font(), p.get("EngraveDepth", 0.6), warnings)
        if t2.Volume < before - 1e-6:
            return t2
    return t


FONT_CANDIDATES = [
    "Mod/TechDraw/Resources/fonts/osifont-lgpl3fe.ttf",   # relative to FreeCAD's resource dir
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",           # Fedora
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial.ttf",
]


_FONT = []


def find_font():
    if _FONT:
        return _FONT[0]
    try:
        res = App.getResourceDir()
    except Exception:
        res = ""
    for f in FONT_CANDIDATES:
        path = f if os.path.isabs(f) else os.path.join(res, f)
        if os.path.exists(path):
            _FONT.append(path)
            return path
    return None


def text_shape(text, font, height):
    """Flat faces of the text in the XY plane, starting near the origin."""
    chars = None
    try:
        chars = Part.makeWireString(text, font, height)
    except Exception:
        try:
            chars = Part.makeWireString(text, os.path.dirname(font) + "/", os.path.basename(font), height)
        except Exception:
            return None      # no usable font: skip the label, never the jig
    faces = []
    for wires in chars:
        if not wires:
            continue
        try:
            faces.extend(Part.makeFace(wires, "Part::FaceMakerBullseye").Faces)
        except Exception:
            continue
    return Part.makeCompound(faces) if faces else None


def engrave(j, texts, font, depth, warnings):
    """Cut text into the top surface of the jig next to each guide hole (tries 4 sides).
    Labels are a nicety: if anything goes wrong the jig is returned unchanged."""
    try:
        return _engrave(j, texts, font, depth, warnings)
    except Exception as ex:
        warnings.append("Labels skipped (%s)." % ex)
        return j


def _engrave(j, texts, font, depth, warnings):
    cuts = []
    jb = _tbb(j)
    for text, center, gap, hgt, circles in texts:
        ts = text_shape(text, font, hgt)
        if ts is None:
            continue
        tb = _tbb(ts)
        w, h = tb.XLength, tb.YLength
        if gap > 0:
            cands = [App.Vector(gap + w / 2, 0, 0), App.Vector(-gap - w / 2, 0, 0),
                     App.Vector(0, gap + h / 2, 0), App.Vector(0, -gap - h / 2, 0)]
        else:
            cands = [App.Vector(w / 2, h / 2, 0)]
        placed = False
        for off in cands:
            cx, cy = center.x + off.x, center.y + off.y
            x0, x1, y0, y1 = cx - w / 2 - 0.5, cx + w / 2 + 0.5, cy - h / 2 - 0.5, cy + h / 2 + 0.5
            if x0 < jb.XMin + 1 or x1 > jb.XMax - 1 or y0 < jb.YMin + 1 or y1 > jb.YMax - 1:
                continue
            if any(rect_circle(x0, x1, y0, y1, c, r + 0.6) for c, r in circles):
                continue
            # the surface must be flat across the label
            zs = []
            for qx, qy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1), (cx, cy)):
                segs = ray_segments(j, App.Vector(qx, qy, jb.ZMax + 1), -Z)
                zs.append(jb.ZMax + 1 - segs[0][0] if segs else None)
            if None in zs or max(zs) - min(zs) > 0.05:
                continue
            ztop = zs[-1]
            t = ts.copy()
            t.translate(App.Vector(cx - (tb.XMin + w / 2), cy - (tb.YMin + h / 2), ztop - depth))
            try:
                cuts.append(extrude(t, App.Vector(0, 0, depth + 1.0)))
                placed = True
            except Exception:
                pass
            break
        if not placed and gap > 0:
            pass   # no room next to this hole - quietly skip its label
    if not cuts:
        return j
    try:
        return j.cut(cuts)
    except Exception:
        warnings.append("Engraving failed - labels skipped.")
        return j


def short_drill(name):
    n = name.replace(" mm", "")
    if n.endswith(".0"):
        n = n[:-2]
    return n
