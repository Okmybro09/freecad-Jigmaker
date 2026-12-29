"""Shaded 3D pictures of shapes as plain SVG (no extra libraries, so it works inside any FreeCAD).

Each shape is tessellated, projected along a fixed isometric-ish view, shaded by facing and drawn back to front.
"""
import math
from ..geom.bbox import tight as _tbb  # noqa: E402

VIEW = (32.0, -55.0)          # elevation, azimuth (degrees): from the front-right, a little above
JIG = (1.0, 0.55, 0.10)
STOCK = (0.76, 0.77, 0.80)
PART = (0.60, 0.65, 0.72)


def _camera(elev, azim):
    e, a = math.radians(elev), math.radians(azim)
    d = (math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e))        # towards the viewer
    up = (0.0, 0.0, 1.0)
    r = (up[1] * d[2] - up[2] * d[1], up[2] * d[0] - up[0] * d[2], up[0] * d[1] - up[1] * d[0])
    n = math.sqrt(sum(c * c for c in r)) or 1.0
    r = tuple(c / n for c in r)
    u = (d[1] * r[2] - d[2] * r[1], d[2] * r[0] - d[0] * r[2], d[0] * r[1] - d[1] * r[0])
    return r, u, d


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _triangles(shape):
    bb = _tbb(shape)
    diag = math.sqrt(bb.XLength ** 2 + bb.YLength ** 2 + bb.ZLength ** 2) or 1.0
    pts, tris = shape.tessellate(max(0.05, diag / 250.0))
    out = []
    for t in tris:
        out.append(tuple((p.x, p.y, p.z) if hasattr(p, "x") else tuple(p) for p in (pts[t[0]], pts[t[1]], pts[t[2]])))
    return out


def svg(items, width=420, height=300, view=VIEW, title="", badge=None):
    """items: [(shape, (r, g, b) 0..1)] or [(shape, rgb, opacity)]. Returns an <svg> string ('' if there's
    nothing to draw)."""
    r, u, d = _camera(*view)
    light = tuple(0.55 * d[i] + 0.6 * u[i] - 0.35 * r[i] for i in range(3))
    ln = math.sqrt(_dot(light, light))
    light = tuple(c / ln for c in light)
    polys = []
    for item in items:
        shape, rgb = item[0], item[1]
        alpha = item[2] if len(item) > 2 else 1.0
        if shape is None or shape.isNull():
            continue
        for a, b, c in _triangles(shape):
            e1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            e2 = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            nrm = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            nl = math.sqrt(_dot(nrm, nrm))
            if nl < 1e-12:
                continue
            nrm = tuple(x / nl for x in nrm)
            if _dot(nrm, d) <= 0:            # facing away: hidden behind the front faces
                continue
            shade = 0.35 + 0.65 * max(0.0, _dot(nrm, light))
            col = tuple(int(255 * min(1.0, ch * shade)) for ch in rgb)
            pp = [(_dot(p, r), _dot(p, u)) for p in (a, b, c)]
            depth = sum(_dot(p, d) for p in (a, b, c)) / 3.0
            polys.append((depth, pp, col, alpha))
    if not polys:
        return ""
    xs = [x for _, pp, _, _ in polys for x, _ in pp]
    ys = [y for _, pp, _, _ in polys for _, y in pp]
    m = 12.0
    s = min((width - 2 * m) / ((max(xs) - min(xs)) or 1.0), (height - 2 * m) / ((max(ys) - min(ys)) or 1.0))
    ox = m + ((width - 2 * m) - s * (max(xs) - min(xs))) / 2.0 - s * min(xs)
    oy = m + ((height - 2 * m) - s * (max(ys) - min(ys))) / 2.0 + s * max(ys)
    polys.sort(key=lambda t: t[0])
    out = ["<svg xmlns='http://www.w3.org/2000/svg' class='pic' width='%d' height='%d' viewBox='0 0 %d %d'>"
           % (width, height, width, height)]
    if title:
        out.append("<title>%s</title>" % title.replace("<", "&lt;"))
    for _, pp, col, alpha in polys:
        c = "#%02x%02x%02x" % col
        pts = " ".join("%.1f,%.1f" % (ox + s * x, oy - s * y) for x, y in pp)
        if alpha >= 1.0:
            out.append("<polygon points='%s' fill='%s' stroke='%s' stroke-width='1.1' stroke-linejoin='round'/>"
                       % (pts, c, c))
        else:          # see-through: no stroke (it would double up on shared edges)
            out.append("<polygon points='%s' fill='%s' fill-opacity='%.2f'/>" % (pts, c, alpha))
    if badge is not None:       # the step number, big, top left
        out.append("<circle cx='24' cy='24' r='18' fill='#1f2933'/><text x='24' y='31' font-family='sans-serif' "
                   "font-size='20' font-weight='bold' fill='white' text-anchor='middle'>%s</text>"
                   % str(badge).replace("<", "&lt;"))
    out.append("</svg>")
    return "".join(out)


def jig_picture(jig, stock_shape, width=420, height=300):
    """The jig in place on the stock as it is when the jig is used (saw fences, laid out apart, on their own)."""
    if getattr(jig, "Family", "") == "saw" or stock_shape is None:
        return svg([(jig.Shape, JIG)], width, height, title=jig.Label)
    return svg([(stock_shape, STOCK), (jig.Shape, JIG, 0.55)], width, height, title=jig.Label)


def step_picture(step, width=420, height=300):
    """One numbered step as it's used on the bench: the jig standing as you clamp it, the part in it, what comes off
    in red, a saw block's blade lying on its top face."""
    from . import steps as ST
    items = [(sh, rgb, a) for sh, rgb, a, role in ST.scene(step)]
    return svg(items, width, height, title="%d. %s" % (step.number, step.title), badge=step.number)
