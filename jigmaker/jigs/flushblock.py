"""Flush-cut blocks: ONE saw cut per block, always along the block's top face.

How a block is used (cut to length and saw cuts alike):
  1. slide the part into the socket until it bottoms out, push it into the notched corner, clamp the block in the
     vise by its sides (jaws below the top face) - the jaws squeeze the thin walls onto the part;
  2. saw off what sticks up with the blade lying flat on the top face (a partial cut stops at the two posts);
  3. drop the spacer (printed with the block) into the socket under the part: that lifts the part by exactly what
     the saw left on, so filing the stub flush with the top face lands on the finished line.

The top face sits one spacer-thickness above the finished face. So the saw - however much its teeth are set - can
never reach the part, and the file has a hard plastic face to stop on.

A socket never touches anything the cut removes: it holds the part below the cut, by its ends and factory faces.

Cut to length uses one block with two sockets side by side, both open at the same top face:
  socket 1 (one dot) is deeper by the plug - the rough end goes down and the first end is cut square, leaving
  that much extra on the other end;
  socket 2 (two dots) is the finished length - the filed first end goes down and the second end is cut."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from ..geom.bbox import tight as _tbb  # noqa: E402

SPACER = 0.6            # spacer plate: 3 layers at 0.2 mm - what the saw leaves for the file
WALL = 3.0              # socket wall (thin enough for the vise to squeeze it onto the part)
FLOOR = 3.0
MIN_HEIGHT = 18.0       # tall enough to stand in a vise with the jaws below the top face
POST_H = 6.0            # stop posts for a cut that stops part way
POST_L = 5.0
SAW_MIN = 1.5           # less than this sticking up: not worth sawing - file it
MAX_DEPTH = 240.0       # deeper sockets than this: use the old jigs
PUSH_HOLE = 6.0         # push-out hole in each socket floor (also pokes the spacer out)
WINDOW_OVER = 50.0      # deeper sockets get windows in their long walls (filament, print time)
TOP_BAND = 25.0         # solid band under the top face: the vise grips it, the saw rides on it
FLOOR_BAND = 12.0
RAIL = 5.0


def frame_for(n, D):
    """Placement global -> block: n (out of the part, into the waste) -> +Z, D (the side the saw comes from) -> +X."""
    fr = G.local_frame(n)
    d = fr.Rotation.multVec(G.unit(D))
    if math.hypot(d.x, d.y) < 1e-9:
        return fr
    ang = math.degrees(math.atan2(d.y, d.x))
    return App.Placement(App.Vector(), App.Rotation(G.Z, -ang)).multiply(fr)


def footprint(stock_local, z_lo, z_hi):
    """What the part shows looking down into the socket between z_lo and z_hi (round voids filled), as one flat
    face at z = 0. None if there's nothing."""
    faces = []
    for z in G.z_levels(stock_local, z_lo, z_hi, 8):
        faces += G.outer_faces(stock_local, z)
    if not faces:
        return None
    f = G.fuse2d(faces)
    if f is None:
        return None
    f = f.copy()
    f.translate(App.Vector(0, 0, -_tbb(f).ZMin))
    fs = f.Faces
    if len(fs) > 1:
        try:
            f = Part.makeCompound(fs).fuse(fs[0]).removeSplitter()
        except Exception:
            pass
    return f


def _straight(face):
    try:
        return all(isinstance(e.Curve, Part.Line) for e in face.OuterWire.Edges)
    except Exception:
        return False


def _offset(face, d, sharp=False):
    try:
        return face.makeOffset2D(d, 2 if sharp else 0, False, False, False)
    except Exception:
        return None


def _prism(face, z0, z1):
    f = face.copy()
    f.translate(App.Vector(0, 0, z0 - _tbb(f).ZMin))
    return G.extrude(f, App.Vector(0, 0, z1 - z0))


class Socket(object):
    """One socket: the part's footprint (z = 0 face, in block coordinates), where its bottom sits (floor) and a
    sideways shift (to put a second socket beside the first)."""

    def __init__(self, foot, floor, shift=None, dots=0):
        self.foot, self.floor, self.dots = foot, floor, dots
        self.shift = shift or App.Vector(0, 0, 0)

    def placed(self, face):
        g = face.copy()
        g.translate(self.shift)
        return g


def build(sockets, top, clr, posts=None, push=True, wall=WALL, floor_t=FLOOR, spacer=SPACER):
    """The block, in block coordinates: sockets cut down from the top face, each bottoming out at its floor; the part
    is pushed into the socket's -X/-Y corner (marked by a notch) so all the clearance is on the far sides.
    posts = x_stop for a cut that stops part way: a post on the rim either side of the part, its +X face on the stop
    line (the saw comes from +X). Returns (block, spacer plate or None, notes) - notes say what came out differently."""
    notes = []
    bottom = min(min(s.floor for s in sockets) - floor_t, top - MIN_HEIGHT)
    bodies, cavities, plates = [], [], []
    for s in sockets:
        cav = _offset(s.foot, clr, sharp=True)
        out = _offset(s.foot, clr + wall)
        if cav is None or out is None:
            raise ValueError("could not offset the socket outline")
        rect = _straight(s.foot) and push
        sh = App.Vector(clr, clr, 0) if rect else App.Vector(0, 0, 0)
        cav.translate(sh)
        out.translate(sh * 0.5)
        bodies.append(_prism(s.placed(out), bottom, top))
        cavities.append(_prism(s.placed(cav), s.floor, top + 1.0))
        if rect:      # corner reliefs: a printed inside corner is never sharp, the bar's corner must still go home
            for v in cav.OuterWire.Vertexes:
                c = s.placed(Part.Vertex(v.Point)).Point
                cavities.append(Part.makeCylinder(0.8, top + 1.0 - s.floor, App.Vector(c.x, c.y, s.floor)))
        fb = _tbb(s.foot)
        if min(fb.XLength, fb.YLength) >= PUSH_HOLE + 3.0:
            cc = s.placed(Part.Vertex(s.foot.CenterOfMass)).Point
            cavities.append(Part.makeCylinder(PUSH_HOLE / 2.0, s.floor - bottom + 2.0,
                                              App.Vector(cc.x, cc.y, bottom - 1.0)))
        if spacer > 0 and not plates:
            pl = _offset(s.foot, clr - 0.25)
            if pl is not None:
                plates.append(pl)
    body = G.safe_fuse(bodies)
    if len(bodies) > 1:     # one solid block round both sockets
        bb = _tbb(body)
        body = body.fuse(Part.makeBox(bb.XLength, bb.YLength, top - bottom, App.Vector(bb.XMin, bb.YMin, bottom)))
    if posts is not None:
        x_stop = posts
        bb = _tbb(body)
        cb = _tbb(cavities[0])
        x0 = max(x_stop - POST_L, bb.XMin)
        for ya, yb in ((bb.YMin, cb.YMin), (cb.YMax, bb.YMax)):
            if yb - ya < 1.0 or x_stop - x0 < 1.0:
                continue
            body = body.fuse(Part.makeBox(x_stop - x0, yb - ya, POST_H, App.Vector(x0, ya, top)))
        notes.append("posts")
    # the push-home corner: a notch on the outside of the block at the socket's -X/-Y corner
    s0 = sockets[0]
    if _straight(s0.foot) and push:
        bb = _tbb(body)
        x0, y0, leg = bb.XMin - 0.01, bb.YMin - 0.01, 6.0
        tri = Part.Face(Part.makePolygon([App.Vector(x0, y0, bottom - 1.0), App.Vector(x0 + leg, y0, bottom - 1.0),
                                          App.Vector(x0, y0 + leg, bottom - 1.0), App.Vector(x0, y0, bottom - 1.0)]))
        body = body.cut(G.extrude(tri, App.Vector(0, 0, top - bottom + 2.0 + POST_H)))
    # dots on the top rim next to each socket: 1 = first, 2 = second
    for s in sockets:
        if not s.dots:
            continue
        fb = _tbb(s.placed(s.foot))
        for k in range(s.dots):
            x = fb.XMin + 3.0 + 3.5 * k
            body = body.cut(Part.makeCone(0.4, 1.1, 1.0, App.Vector(x, fb.YMax + clr + wall / 2.0 + 0.2, top - 1.0)))
    block = body.cut(G.safe_fuse(cavities))
    win = _windows(sockets, top, clr)
    if win:
        block = block.cut(G.safe_fuse(win))
        notes.append("windows")
    if block.Solids:
        block = max(block.Solids, key=lambda x: x.Volume)
    plate = None
    if plates:
        bb = _tbb(block)
        f = plates[0].copy()
        f.translate(App.Vector(bb.XMax + 6.0 - _tbb(f).XMin, bb.YMin - _tbb(f).YMin, 0))
        plate = _prism(f, bottom, bottom + spacer)
    return block, plate, notes


def _windows(sockets, top, clr):
    """Deep sockets: tall windows through the two long walls, between a solid band under the top face and one above
    the floor, with rails between them. Each window has a pointed (45 degree) top, so it prints without bridging."""
    out = []
    for s in sockets:
        depth = top - s.floor
        z0, z1 = s.floor + FLOOR_BAND, top - TOP_BAND
        if depth <= WINDOW_OVER or z1 - z0 < 20.0:
            continue
        fb = _tbb(s.placed(s.foot))
        along_x = fb.XLength >= fb.YLength
        span_ = (fb.XLength if along_x else fb.YLength) + 2 * clr - 2 * RAIL
        if span_ < 8.0:
            continue
        n = max(1, int(math.ceil(span_ / 22.0)))
        w = (span_ - (n - 1) * RAIL) / n
        lo = (fb.XMin if along_x else fb.YMin) + RAIL
        for k in range(n):
            a = lo + k * (w + RAIL)
            b, m, r = a + w, a + w / 2.0, w / 2.0 * 1.6      # roof ~58 deg from level: no support needed
            if z1 - r <= z0 + 2.0:
                continue
            pts = [(a, z0), (b, z0), (b, z1 - r), (m, z1), (a, z1 - r), (a, z0)]
            big = 4 * (fb.XLength + fb.YLength) + 50.0
            if along_x:
                poly = [App.Vector(u, fb.YMin - big, z) for u, z in pts]
                out.append(G.extrude(Part.Face(Part.makePolygon(poly)), App.Vector(0, 2 * big, 0)))
            else:
                poly = [App.Vector(fb.XMin - big, u, z) for u, z in pts]
                out.append(G.extrude(Part.Face(Part.makePolygon(poly)), App.Vector(2 * big, 0, 0)))
    return out


def spacer_for(allowance):
    """The spacer: a whole number of 0.2 mm layers, at least what the saw needs left on (its teeth are set)."""
    return max(SPACER, math.ceil(max(allowance, 0.0) / 0.2 - 1e-6) * 0.2)
