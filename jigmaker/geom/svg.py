# -*- coding: utf-8 -*-
# Jig Maker - minimal SVG reader for plate jigs (pure Python, no FreeCAD needed).
# Reads <path>, <rect>, <circle>, <ellipse>, <line>, <polyline>, <polygon> with group
# transforms and document units, flattens curves and returns geometry in millimetres
# with Y pointing up. Then classifies it: outline / holes (circles) / cut-outs.

import math
import re
import xml.etree.ElementTree as ET

PX = 25.4 / 96.0
UNITS = {"px": PX, "": PX, "mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72.0, "pc": 25.4 / 6.0, "q": 0.25}
SKIP = {"defs", "clipPath", "mask", "symbol", "metadata", "text", "title", "desc", "style", "marker",
        "pattern", "linearGradient", "radialGradient", "filter", "use", "image", "namedview"}
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _tag(el):
    return el.tag.split("}")[-1]


def length_mm(text, default_unit="px"):
    """'100mm' -> 100.0, '4in' -> 101.6, '96' -> 25.4 (px)."""
    if text is None:
        return None
    m = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-zA-Z%]*)", text)
    if not m:
        return None
    unit = m.group(2).lower() or default_unit
    if unit == "%":
        return None
    return float(m.group(1)) * UNITS.get(unit, PX)


# ------------------------------------------------------------------ affine 2D (a b c d e f)

def mat_mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)


def apply(m, p):
    a, b, c, d, e, f = m
    return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)


IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def parse_transform(text):
    m = IDENT
    if not text:
        return m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text):
        v = [float(x) for x in NUM.findall(args)]
        if name == "matrix" and len(v) == 6:
            t = tuple(v)
        elif name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0)
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            r = math.radians(v[0])
            t = (math.cos(r), math.sin(r), -math.sin(r), math.cos(r), 0, 0)
            if len(v) == 3:
                t = mat_mul(mat_mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = mat_mul(m, t)
    return m


def is_similarity(m):
    a, b, c, d, _, _ = m
    return abs(a * a + b * b - (c * c + d * d)) < 1e-9 * max(1.0, a * a + b * b) and abs(a * c + b * d) < 1e-9


# ------------------------------------------------------------------ path flattening

def _bez(p, n):
    pts = []
    for i in range(1, n + 1):
        t = i / float(n)
        if len(p) == 3:
            x = (1 - t) ** 2 * p[0][0] + 2 * (1 - t) * t * p[1][0] + t * t * p[2][0]
            y = (1 - t) ** 2 * p[0][1] + 2 * (1 - t) * t * p[1][1] + t * t * p[2][1]
        else:
            x = ((1 - t) ** 3 * p[0][0] + 3 * (1 - t) ** 2 * t * p[1][0] + 3 * (1 - t) * t * t * p[2][0]
                 + t ** 3 * p[3][0])
            y = ((1 - t) ** 3 * p[0][1] + 3 * (1 - t) ** 2 * t * p[1][1] + 3 * (1 - t) * t * t * p[2][1]
                 + t ** 3 * p[3][1])
        pts.append((x, y))
    return pts


def _arc(p0, rx, ry, phi, large, sweep, p1, seg_deg=6.0):
    """SVG elliptical arc (endpoint form) -> points, excluding p0."""
    if rx == 0 or ry == 0 or p0 == p1:
        return [p1]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large == sweep:
        co = -co
    cxp, cyp = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cxp - sp * cyp + (p0[0] + p1[0]) / 2.0
    cy = sp * cxp + cp * cyp + (p0[1] + p1[1]) / 2.0

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry)
    dt = ang((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(2, int(math.ceil(abs(math.degrees(dt)) / seg_deg)))
    pts = []
    for i in range(1, n + 1):
        t = t1 + dt * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cp * x - sp * y + cx, sp * x + cp * y + cy))
    pts[-1] = p1
    return pts


def flatten_path(d, n_curve=16):
    """SVG path data -> list of (points, closed)."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|" + NUM.pattern, d or "")
    out, cur, start = [], [], (0.0, 0.0)
    pos = (0.0, 0.0)
    cmd, i = None, 0
    last_c, last_q = None, None

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def finish(closed):
        nonlocal cur
        if len(cur) > 1:
            out.append((cur, closed))
        cur = []

    while i < len(toks):
        t = toks[i]
        if re.match(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur:
                    if cur[-1] != cur[0]:
                        cur.append(cur[0])
                    finish(True)
                pos = start
                last_c = last_q = None
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        C = cmd.upper()
        ox, oy = pos if rel else (0.0, 0.0)
        if C == "M":
            finish(False)
            pos = (ox + num(), oy + num())
            start = pos
            cur = [pos]
            cmd = "l" if rel else "L"          # following pairs are line-tos
            last_c = last_q = None
        elif C == "L":
            pos = (ox + num(), oy + num())
            cur.append(pos)
            last_c = last_q = None
        elif C == "H":
            pos = ((pos[0] if rel else 0.0) + num(), pos[1])
            cur.append(pos)
            last_c = last_q = None
        elif C == "V":
            pos = (pos[0], (pos[1] if rel else 0.0) + num())
            cur.append(pos)
            last_c = last_q = None
        elif C in "CS":
            if C == "C":
                c1 = (ox + num(), oy + num())
            else:
                c1 = (2 * pos[0] - last_c[0], 2 * pos[1] - last_c[1]) if last_c else pos
            c2 = (ox + num(), oy + num())
            p = (ox + num(), oy + num())
            cur.extend(_bez([pos, c1, c2, p], n_curve))
            last_c, last_q, pos = c2, None, p
        elif C in "QT":
            if C == "Q":
                q = (ox + num(), oy + num())
            else:
                q = (2 * pos[0] - last_q[0], 2 * pos[1] - last_q[1]) if last_q else pos
            p = (ox + num(), oy + num())
            cur.extend(_bez([pos, q, p], n_curve))
            last_q, last_c, pos = q, None, p
        elif C == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = int(num()) != 0, int(num()) != 0
            p = (ox + num(), oy + num())
            cur.extend(_arc(pos, rx, ry, phi, large, sweep, p))
            pos = p
            last_c = last_q = None
        else:
            i += 1
        if not cur:
            cur = [pos]
    finish(False)
    return out


# ------------------------------------------------------------------ document walk

def _f(el, k, default=0.0):
    v = el.get(k)
    if v is None:
        return default
    m = NUM.match(v.strip())
    return float(m.group(0)) if m else default


def root_matrix(root):
    """User units -> mm, with Y flipped so it points up."""
    vb = root.get("viewBox")
    w, h = length_mm(root.get("width")), length_mm(root.get("height"))
    if vb:
        x0, y0, vw, vh = [float(v) for v in NUM.findall(vb)[:4]]
        sx = (w / vw) if (w and vw) else PX
        sy = (h / vh) if (h and vh) else sx
        return (sx, 0, 0, -sy, -x0 * sx, y0 * sy)
    return (PX, 0, 0, -PX, 0, 0)


def parse(source, n_curve=16):
    """Parse an SVG file path or SVG text. Returns a list of items:
    {"type": "circle", "c": (x, y), "r": r}  or  {"type": "poly", "pts": [...], "closed": bool}"""
    if source.lstrip().startswith("<"):
        root = ET.fromstring(source)
    else:
        root = ET.parse(source).getroot()
    items = []

    def walk(el, m):
        tag = _tag(el)
        if tag in SKIP:
            return
        if el.get("display") == "none" or "display:none" in (el.get("style") or "").replace(" ", ""):
            return
        m = mat_mul(m, parse_transform(el.get("transform")))
        if tag in ("circle", "ellipse"):
            cx, cy = _f(el, "cx"), _f(el, "cy")
            rx = _f(el, "r") if tag == "circle" else _f(el, "rx")
            ry = rx if tag == "circle" else _f(el, "ry")
            if rx > 0 and abs(rx - ry) < 1e-9 and is_similarity(m):
                a, b = m[0], m[1]
                items.append({"type": "circle", "c": apply(m, (cx, cy)), "r": rx * math.hypot(a, b)})
            elif rx > 0 and ry > 0:
                pts = [apply(m, (cx + rx * math.cos(t * math.pi / 36), cy + ry * math.sin(t * math.pi / 36)))
                       for t in range(73)]
                items.append({"type": "poly", "pts": pts, "closed": True})
        elif tag == "rect":
            x, y, w, h = _f(el, "x"), _f(el, "y"), _f(el, "width"), _f(el, "height")
            rx, ry = _f(el, "rx", None), _f(el, "ry", None)
            rx = rx if rx is not None else (ry or 0.0)
            ry = ry if ry is not None else rx
            rx, ry = min(rx, w / 2), min(ry, h / 2)
            if w > 0 and h > 0:
                if rx > 0:
                    d = ("M%g,%g H%g A%g,%g 0 0 1 %g,%g V%g A%g,%g 0 0 1 %g,%g H%g A%g,%g 0 0 1 %g,%g V%g "
                         "A%g,%g 0 0 1 %g,%g Z" % (x + rx, y, x + w - rx, rx, ry, x + w, y + ry, y + h - ry, rx, ry,
                                                    x + w - rx, y + h, x + rx, rx, ry, x, y + h - ry, y + ry, rx, ry,
                                                    x + rx, y))
                    for pts, closed in flatten_path(d, n_curve):
                        items.append({"type": "poly", "pts": [apply(m, q) for q in pts], "closed": True})
                else:
                    pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
                    items.append({"type": "poly", "pts": [apply(m, q) for q in pts], "closed": True})
        elif tag == "line":
            pts = [(_f(el, "x1"), _f(el, "y1")), (_f(el, "x2"), _f(el, "y2"))]
            items.append({"type": "poly", "pts": [apply(m, q) for q in pts], "closed": False})
        elif tag in ("polyline", "polygon"):
            v = [float(x) for x in NUM.findall(el.get("points") or "")]
            pts = list(zip(v[0::2], v[1::2]))
            if len(pts) > 1:
                closed = tag == "polygon"
                if closed and pts[0] != pts[-1]:
                    pts.append(pts[0])
                items.append({"type": "poly", "pts": [apply(m, q) for q in pts], "closed": closed})
        elif tag == "path":
            for pts, closed in flatten_path(el.get("d"), n_curve):
                if not closed and len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6:
                    closed = True
                items.append({"type": "poly", "pts": [apply(m, q) for q in pts], "closed": closed})
        for ch in el:
            walk(ch, m)

    walk(root, root_matrix(root))
    return items


# ------------------------------------------------------------------ classification

def poly_area(pts):
    a = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def as_circle(pts, rel_tol=0.01, abs_tol=0.02):
    """A closed polyline that is really a circle (e.g. Inkscape 'object to path')."""
    q = pts[:-1] if pts[0] == pts[-1] else pts
    if len(q) < 8:
        return None
    # centre from the area centroid, robust to uneven point spacing
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1]):
        cr = x0 * y1 - x1 * y0
        a += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    if abs(a) < 1e-12:
        return None
    cx, cy = cx / (3 * a), cy / (3 * a)
    rv = [math.hypot(x - cx, y - cy) for x, y in q]
    r = sum(rv) / len(rv)            # vertices lie on the circle
    # edge midpoints too: a square or octagon has every corner on a circle, but not its edges
    rm = [math.hypot((x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy) for (x0, y0), (x1, y1) in zip(q, q[1:] + q[:1])]
    if max(abs(v - r) for v in rv + rm) <= max(abs_tol, rel_tol * r):
        return (cx, cy), r
    return None


def bbox(item):
    if item["type"] == "circle":
        (x, y), r = item["c"], item["r"]
        return x - r, y - r, x + r, y + r
    xs = [p[0] for p in item["pts"]]
    ys = [p[1] for p in item["pts"]]
    return min(xs), min(ys), max(xs), max(ys)


def _inside(inner, outer, tol=1e-6):
    a, b = bbox(inner), bbox(outer)
    return a[0] >= b[0] - tol and a[1] >= b[1] - tol and a[2] <= b[2] + tol and a[3] <= b[3] + tol


def point_in_poly(p, pts):
    x, y = p
    inside = False
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _center(item):
    if item["type"] == "circle":
        return item["c"]
    x0, y0, x1, y1 = bbox(item)
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def classify(items, scale=1.0, margin=10.0):
    """Split SVG geometry into outline / holes / cut-outs.
    Returns dict(outline=item, holes=[(c, r)], cutouts=[pts], ignored=int, made_outline=bool)."""
    closed = []
    ignored = 0
    for it in items:
        it = dict(it)
        if scale != 1.0:
            if it["type"] == "circle":
                it["c"] = (it["c"][0] * scale, it["c"][1] * scale)
                it["r"] *= scale
            else:
                it["pts"] = [(x * scale, y * scale) for x, y in it["pts"]]
        if it["type"] == "poly":
            if not it["closed"]:
                ignored += 1
                continue
            c = as_circle(it["pts"])
            if c:
                it = {"type": "circle", "c": c[0], "r": c[1]}
            elif poly_area(it["pts"]) < 1e-6:
                ignored += 1
                continue
        closed.append(it)
    # drop duplicates (fill + stroke copies, double-drawn circles)
    uniq = []
    for it in closed:
        if it["type"] == "circle" and any(u["type"] == "circle" and math.hypot(u["c"][0] - it["c"][0], u["c"][1] - it["c"][1]) < 0.01
                                          and abs(u["r"] - it["r"]) < 0.01 for u in uniq):
            continue
        if it["type"] == "poly" and any(u["type"] == "poly" and bbox(u) == bbox(it) and len(u["pts"]) == len(it["pts"])
                                        for u in uniq):
            continue
        uniq.append(it)

    def area(it):
        return math.pi * it["r"] ** 2 if it["type"] == "circle" else poly_area(it["pts"])

    res = dict(outline=None, holes=[], cutouts=[], ignored=ignored, made_outline=False)
    if not uniq:
        return res
    big = max(uniq, key=area)
    others = [u for u in uniq if u is not big]
    contains = others and all(_inside(o, big) for o in others)
    if contains or not others:
        outline = big
    else:   # only holes drawn: make a rectangle around them
        xs0, ys0, xs1, ys1 = zip(*[bbox(u) for u in uniq])
        x0, y0, x1, y1 = min(xs0) - margin, min(ys0) - margin, max(xs1) + margin, max(ys1) + margin
        outline = {"type": "poly", "pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], "closed": True}
        others = uniq
        res["made_outline"] = True
    res["outline"] = outline
    opts = outline["pts"][:-1] if outline["type"] == "poly" else None
    for o in others:
        if opts is not None and not point_in_poly(_center(o), opts) and o["type"] == "circle":
            res["ignored"] += 1
            continue
        if o["type"] == "circle":
            res["holes"].append((o["c"], o["r"]))
        else:
            res["cutouts"].append(o["pts"])
    return res


def summary(res, inch=False):
    def L(v):
        return '%.3f"' % (v / 25.4) if inch else "%.2f mm" % v
    if res["outline"] is None:
        return "Nothing usable found in the SVG (need closed shapes or circles)."
    x0, y0, x1, y1 = bbox(res["outline"])
    sizes = {}
    for _, r in res["holes"]:
        k = round(2 * r, 2)
        sizes[k] = sizes.get(k, 0) + 1
    parts = ["Plate %s x %s%s" % (L(x1 - x0), L(y1 - y0), " (rectangle added around the holes)" if res["made_outline"] else "")]
    parts.append("%d hole(s): %s" % (len(res["holes"]), ", ".join("%d x Ø%s" % (n, L(d)) for d, n in sorted(sizes.items()))
                                     or "none"))
    if res["cutouts"]:
        parts.append("%d cut-out(s) - chain drilled" % len(res["cutouts"]))
    if res["ignored"]:
        parts.append("%d open path(s) / stray shape(s) ignored" % res["ignored"])
    return "\n".join(parts)
