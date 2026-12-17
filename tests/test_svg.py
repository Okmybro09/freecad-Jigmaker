import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from jigmaker.geom import svg as S  # noqa: E402

INKSCAPE_MM = """<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" width="120mm" height="80mm" viewBox="0 0 120 80">
  <rect x="10" y="10" width="100" height="60" rx="5"/>
  <g transform="translate(20,20)">
    <circle cx="0" cy="0" r="3.25"/>
    <circle cx="80" cy="0" r="3.25"/>
    <circle cx="80" cy="40" r="3.25" style="fill:none;stroke:#000"/>
    <circle cx="80" cy="40" r="3.25"/>
    <path d="M 0,37 A 3,3 0 1 1 0,43 A 3,3 0 1 1 0,37 Z"/>
  </g>
  <path d="M 50,35 h 20 v 10 h -20 z"/>
  <line x1="0" y1="0" x2="5" y2="5"/>
  <text x="5" y="5">label</text>
</svg>"""


def test_units():
    assert S.length_mm("100mm") == 100.0
    assert abs(S.length_mm("1in") - 25.4) < 1e-9
    assert abs(S.length_mm("96") - 25.4) < 1e-9 and abs(S.length_mm("96px") - 25.4) < 1e-9
    assert S.length_mm("50%") is None


def test_transforms():
    m = S.parse_transform("translate(10,5) scale(2)")
    assert S.apply(m, (1, 1)) == (12, 7)
    r = S.parse_transform("rotate(90)")
    x, y = S.apply(r, (1, 0))
    assert abs(x) < 1e-12 and abs(y - 1) < 1e-12
    assert S.is_similarity(r) and not S.is_similarity(S.parse_transform("scale(1,2)"))
    rc = S.parse_transform("rotate(180 10 10)")
    x, y = S.apply(rc, (0, 0))
    assert abs(x - 20) < 1e-9 and abs(y - 20) < 1e-9


def test_path_commands():
    (pts, closed), = S.flatten_path("M0,0 L10,0 10,10 H0 Z")
    assert closed and pts[0] == pts[-1] and (10, 10) in pts and len(pts) == 5
    (pts, closed), = S.flatten_path("m 0 0 l 10 0 v 5 h -10 z")
    assert pts[2] == (10, 5) and closed
    (pts, _), = S.flatten_path("M0,0 C0,10 10,10 10,0", 8)
    assert len(pts) == 9 and pts[-1] == (10, 0) and max(p[1] for p in pts) > 7
    (pts, _), = S.flatten_path("M0,0 Q5,10 10,0 T20,0", 4)
    assert pts[-1] == (20, 0) and min(p[1] for p in pts) < -3      # reflected control point
    # full circle from two arcs
    (pts, closed), = S.flatten_path("M 10,0 A 10 10 0 1 1 -10,0 A 10 10 0 1 1 10,0 Z")
    assert closed and all(abs(math.hypot(x, y) - 10) < 1e-6 for x, y in pts)
    two = S.flatten_path("M0,0 L1,0 L1,1 Z M5,5 L6,5 L6,6 Z")
    assert len(two) == 2


def test_parse_inkscape_document():
    items = S.parse(INKSCAPE_MM)
    circles = [i for i in items if i["type"] == "circle"]
    assert len(circles) == 4
    # viewBox in mm, Y flipped: circle at user (20,20) -> (20, -20)
    c = circles[0]
    assert abs(c["c"][0] - 20) < 1e-9 and abs(c["c"][1] + 20) < 1e-9 and abs(c["r"] - 3.25) < 1e-9
    res = S.classify(items)
    x0, y0, x1, y1 = S.bbox(res["outline"])
    assert abs((x1 - x0) - 100) < 1e-6 and abs((y1 - y0) - 60) < 1e-6
    assert len(res["holes"]) == 4                       # 3 unique circles + the arc-path circle
    assert sorted(round(2 * r, 2) for _, r in res["holes"]) == [6.0, 6.5, 6.5, 6.5]
    assert len(res["cutouts"]) == 1 and res["ignored"] == 1   # the line
    txt = S.summary(res)
    assert "100.00 mm x 60.00 mm" in txt and "3 x Ø6.50 mm" in txt and "1 x Ø6.00 mm" in txt
    assert "cut-out" in txt and "ignored" in txt
    assert 'Ø0.256"' in S.summary(res, inch=True)


def test_px_document_and_group_scale():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="384" height="384">
      <g transform="scale(2)"><rect x="0" y="0" width="96" height="96"/>
      <circle cx="48" cy="48" r="12"/></g></svg>"""
    res = S.classify(S.parse(svg))
    x0, y0, x1, y1 = S.bbox(res["outline"])
    assert abs((x1 - x0) - 50.8) < 1e-6                  # 192 px = 2 in
    (c, r), = res["holes"]
    assert abs(2 * r - 12.7) < 1e-6


def test_holes_only_gets_rectangle():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">
      <circle cx="10" cy="10" r="2"/><circle cx="60" cy="40" r="2"/></svg>"""
    res = S.classify(S.parse(svg), margin=8)
    assert res["made_outline"] and len(res["holes"]) == 2
    x0, y0, x1, y1 = S.bbox(res["outline"])
    assert abs((x1 - x0) - (50 + 4 + 16)) < 1e-6


def test_ellipse_and_scale():
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100mm" height="100mm">
      <rect width="100" height="100"/><ellipse cx="50" cy="50" rx="10" ry="5"/>
      <circle cx="20" cy="20" r="5" transform="scale(1,2)"/></svg>"""
    res = S.classify(S.parse(svg), scale=0.5)
    assert len(res["holes"]) == 0 and len(res["cutouts"]) == 2   # non-round shapes are cut-outs
    x0, y0, x1, y1 = S.bbox(res["outline"])
    assert abs((x1 - x0) - 50) < 1e-9


def test_as_circle_rejects_squares():
    sq = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)] * 3
    assert S.as_circle(sq) is None
    octagon = [(math.cos(t * math.pi / 4) * 10, math.sin(t * math.pi / 4) * 10) for t in range(9)]
    assert S.as_circle(octagon) is None
    # a circle exported as a 36-segment polyline (common from CAD) still counts
    pts = [(math.cos(t * math.pi / 18) * 4, math.sin(t * math.pi / 18) * 4) for t in range(37)]
    (cx, cy), r = S.as_circle(pts)
    assert abs(cx) < 1e-9 and abs(r - 4) < 1e-6


def test_empty():
    res = S.classify(S.parse('<svg xmlns="http://www.w3.org/2000/svg"><line x1="0" y1="0" x2="1" y2="1"/></svg>'))
    assert res["outline"] is None and "Nothing usable" in S.summary(res)


def test_icon_and_sample_paths():
    from jigmaker import paths
    assert os.path.exists(paths.icon("Workbench.svg"))
    assert os.path.exists(paths.icon("Svg.svg"))
    sample = os.path.join(paths.ROOT, "Resources", "samples", "sample_plate.svg")
    res = S.classify(S.parse(sample))
    assert len(res["holes"]) == 5 and len(res["cutouts"]) == 1 and not res["made_outline"]


def test_every_referenced_icon_exists():
    import glob
    import re
    from jigmaker import paths
    names = set()
    for f in glob.glob(os.path.join(paths.PKG, "**", "*.py"), recursive=True):
        names |= set(re.findall(r'"(\w+\.svg)"', open(f).read()))
    names.discard("sample_plate.svg")
    assert names and [n for n in names if not os.path.exists(paths.icon(n))] == []
