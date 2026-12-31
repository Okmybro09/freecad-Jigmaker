"""A plate part made from an SVG drawing: biggest closed shape = outline, circles = holes, other closed shapes
= cut-outs. Re-reads the file on recompute."""
import os

import FreeCAD as App
import Part

from .. import log
from ..geom import base as G
from ..geom import svg
from . import props as P
from ..geom.base import tidy


class SvgPlate(P.Proxy):
    ROLE = "svgplate"

    def setup(self, obj):
        P.add(obj, "App::PropertyFile", "File", "SVG", "The SVG drawing")
        P.add(obj, "App::PropertyLength", "Thickness", "SVG", "Plate thickness", 6.0)
        P.add(obj, "App::PropertyFloat", "Scale", "SVG", "Scale factor if the SVG came out the wrong size", 1.0)
        P.add(obj, "App::PropertyLength", "Margin", "SVG", "Holes-only drawings: border added around the holes", 10.0)
        P.add(obj, "App::PropertyString", "Summary", "Result", "What was found in the SVG", "", readonly=True)

    def run(self, obj):
        if not obj.File:
            return
        res = svg.classify(svg.parse(obj.File), obj.Scale or 1.0, P.num(obj.Margin))
        obj.Summary = svg.summary(res).replace("\n", "; ")
        if res["outline"] is None:
            log.warn("SVG plate: %s" % obj.Summary)
            return
        P.set_shape(obj, plate_shape(res, P.num(obj.Thickness)))


def _poly_face(pts):
    clean = []
    for x, y in pts:
        if not clean or abs(clean[-1][0] - x) > 1e-6 or abs(clean[-1][1] - y) > 1e-6:
            clean.append((x, y))
    if abs(clean[0][0] - clean[-1][0]) > 1e-6 or abs(clean[0][1] - clean[-1][1]) > 1e-6:
        clean.append(clean[0])
    else:
        clean[-1] = clean[0]
    return Part.Face(Part.makePolygon([App.Vector(x, y, 0) for x, y in clean]))


def plate_shape(res, T):
    x0, y0, _, _ = svg.bbox(res["outline"])
    o = res["outline"]
    if o["type"] == "circle":
        plate = Part.makeCylinder(o["r"], T, App.Vector(o["c"][0], o["c"][1], 0))
    else:
        plate = G.extrude(_poly_face(o["pts"]), App.Vector(0, 0, T))
    cuts = [Part.makeCylinder(r, T + 2, App.Vector(c[0], c[1], -1)) for c, r in res["holes"]]
    for pts in res["cutouts"]:
        try:
            f = _poly_face(pts)
            f.translate(App.Vector(0, 0, -1))
            cuts.append(G.extrude(f, App.Vector(0, 0, T + 2)))
        except Exception:
            log.warn("SVG plate: a cut-out could not be made (self-intersecting path?)")
    if cuts:
        plate = plate.cut(cuts)
    plate.translate(App.Vector(-x0, -y0, 0))            # outline corner at the origin
    try:
        plate = tidy(plate)
    except Exception:
        pass
    return plate


def make(path, thickness=6.0, scale=1.0, doc=None):
    doc = doc or App.ActiveDocument or App.newDocument("JigMakerSVG")
    o = doc.addObject("Part::FeaturePython", "SvgPlate")
    SvgPlate(o)
    o.Label = os.path.splitext(os.path.basename(path))[0]
    o.File = path
    o.Thickness = thickness
    o.Scale = scale
    P.view_provider(o, "VPSvgPlate")
    return o
