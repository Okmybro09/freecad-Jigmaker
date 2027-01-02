"""Filing a slot / window through a round tube's wall to the line: a printed sleeve round the tube with a window the
exact shape of the opening - file (or Dremel) until the file just touches the window's edge. It locates on a
printed pin dropped through the window into a hole drilled in the opening (a slot's round end: one pin in a hole
square to the wall holds a sleeve on a tube every way), or, with no hole, on a stop against the tube's end."""
import math

import FreeCAD as App
import Part

from ..geom import base as G
from ..geom import holes as H
from ..geom import tubeslot as TS

MARGIN = 12.0          # sleeve beyond the opening, each way along the tube
PIN_HEAD = 3.0         # pin head: this tall, 4 mm wider than the pin
STOP_NEAR = 60.0       # an opening with no hole to pin into: a stop on the tube's end if it's this close


def _group(opens):
    """Openings whose sleeves would overlap along the tube share one sleeve."""
    opens = sorted(opens, key=lambda o: o["u"][0])
    out = []
    for o in opens:
        if out and o["u"][0] - MARGIN <= out[-1][-1]["u"][1] + MARGIN:
            out[-1].append(o)
        else:
            out.append([o])
    return out


def window_sleeves(stock_shape, model, direction, p, only=None):
    """(shape, warnings, notes, names): a sleeve per group of openings facing this side, and its pins."""
    warnings, notes, pieces, names = [], [], [], []
    D = G.unit(direction)
    kind = TS.tube_of(model)
    opens = [o for o in TS.openings(model) if o["n"].dot(D) > math.cos(math.radians(TS.SNAP_DEG + 0.5))
             and not o.get("corner")]
    if only:
        opens = [o for o in opens if set(TS.faces_of(model, o)) & set(only)]
    if kind is None or not opens:
        return Part.Shape(), ["No slot or window through the tube's wall faces this side - nothing for a window "
                              "sleeve to file."], notes, names
    clr = float(p.get("Clearance", 0.25))
    wall = max(3.0, float(p.get("WallThickness", 3.0)))
    comp = float(p.get("HoleCompensation", 0.1))
    if kind[0] == "round":
        c, a, r_out, r_in, u0, u1 = kind[1]
        # round the tube as it is at this step (bigger than the part: an odd size from the next tube up)
        r_out = TS.outer_radius(stock_shape, c, a, r_out) if stock_shape is not None else r_out
        bx = None
    else:
        bx = kind[1]
        c, a, u0, u1 = bx["c"], bx["a"], bx["u0"], bx["u1"]
        r_out, r_in = 0.5 * max(bx["W"], bx["H"]), 0.5 * min(bx["iw"], bx["ih"])
        try:                                     # the tube as it is (a size up from the part's)
            sb_ = G._tbb(stock_shape)
            ext_ = [sb_.XLength, sb_.YLength, sb_.ZLength]
            bx = dict(bx, W=max(bx["W"], ext_[bx["u"]]), H=max(bx["H"], ext_[bx["v"]]))
        except Exception:
            pass
    R1, R2 = r_out + clr, r_out + clr + wall

    def cyl_or_box(grow, a0, a1):
        """The sleeve's outside (grow = clr + wall) or its inside (grow = clr), from a0 to a1 along the tube."""
        if bx is None:
            return Part.makeCylinder(r_out + grow, a1 - a0, c + a * a0, a)
        i, u, v = bx["i"], bx["u"], bx["v"]
        size = [0.0, 0.0, 0.0]
        size[i], size[u], size[v] = a1 - a0, bx["W"] + 2 * grow, bx["H"] + 2 * grow
        o = [c.x, c.y, c.z]
        o[i] += a0
        o[u] -= size[u] / 2
        o[v] -= size[v] / 2
        return Part.makeBox(size[0], size[1], size[2], App.Vector(*o))
    frame = G.setup_frame(D, stock_shape)
    back = frame.inverse()
    holes = []
    try:
        holes = [h for h in H.find_holes(model) if abs(G.unit(h.axis).dot(D)) > 0.999]
    except Exception:
        pass
    for k, grp in enumerate(_group(opens)):
        lo = min(o["u"][0] for o in grp) - MARGIN
        hi = max(o["u"][1] for o in grp) + MARGIN
        pins = []
        for o in grp:
            f = TS.footprint(o, frame)
            for h in holes:
                q = frame.multVec(h.center)
                if f is not None and f.isInside(App.Vector(q.x, q.y, G._tbb(f).ZMin), 0.01, True):
                    pins.append(h)
        stop = None
        if not pins:
            if lo - u0 <= STOP_NEAR:
                stop = "start"
            elif u1 - hi <= STOP_NEAR:
                stop = "end"
        lo_c, hi_c = max(lo, u0), min(hi, u1)
        if stop == "start":
            lo_c = u0 - wall
        if stop == "end":
            hi_c = u1 + wall
        body = cyl_or_box(clr + wall, lo_c, hi_c)
        bore = cyl_or_box(clr, u0, u1)
        if stop is None:
            bore = cyl_or_box(clr, lo_c - 1.0, hi_c + 1.0)
        body = body.cut(bore)
        # the windows: each opening's outline, straight out through the sleeve's wall on its side (the file is
        # held square to the wall, like the drill was)
        cuts = []
        for o in grp:
            f = TS.footprint(o, frame)
            if f is None:
                warnings.append("A slot's outline couldn't be found from %s - its window is left out." % (
                    TS.side_of(o["n"])[0]))
                continue
            zc = frame.multVec(c).z
            g = f.copy()
            g.translate(App.Vector(0, 0, zc - G._tbb(g).ZMin))
            cuts.append(G.xform(g.extrude(App.Vector(0, 0, R2 + 5.0)), back))
        if any(o.get("leans") for o in grp):
            warnings.append("A slot's ends lean - a slot wrapped round the tube (radial ends): the window stops where "
                            "the inside of the wall ends; file the rest of each end out to the scribed line by eye.")
        if cuts:
            try:
                body = body.cut(cuts)
            except Exception:
                warnings.append("The window couldn't be cut in the sleeve (%d)." % (k + 1))
        pieces.append(body)
        names.append("Window sleeve %d" % (k + 1) if len(opens) > 1 else "Window sleeve")
        for i, h in enumerate(pins[:2]):
            # the pin: on the hole's axis, from just inside the bore up through the wall and the sleeve, a head on top
            rp = h.radius - comp - 0.05
            if bx is None:
                R2_, rin_ = R2, r_in
            else:
                # a box tube: the wall this side (a rectangular tube's bore is wider one way - the pin went 15 mm
                # into the bore of a 60 x 30 through its narrow side)
                along_u = abs([D.x, D.y, D.z][bx["u"]]) > 0.5
                R2_ = 0.5 * (bx["W"] if along_u else bx["H"]) + clr + wall
                rin_ = 0.5 * (bx["iw"] if along_u else bx["ih"])
            t0 = (rin_ - 0.5) - (h.center - c).dot(D)
            base_pt = h.center + D * t0
            ln = (R2_ + 0.5) - (rin_ - 0.5)
            shank = Part.makeCylinder(rp, ln, base_pt, D)
            head = Part.makeCylinder(rp + 2.0, PIN_HEAD, base_pt + D * ln, D)
            pieces.append(shank.fuse(head))
            names.append("Pin %d" % (sum(1 for n_ in names if n_.startswith("Pin ")) + 1))
        if pins:
            notes.append("Slide the sleeve on, line its window up with the slot and drop the pin%s through the window "
                         "into the slot's drilled end%s - then file to the window's edge. Pull the pin%s to finish "
                         "the ends." % ("s" if len(pins[:2]) > 1 else "", "s" if len(pins[:2]) > 1 else "",
                                        "s" if len(pins[:2]) > 1 else ""))
        elif stop:
            notes.append("Slide the sleeve on until the tube's end touches its stop, turn it until the window lines up "
                         "with the roughed-out opening, and file to the window's edge.")
            warnings.append("The window sleeve has no drilled hole to pin into, only the stop on the tube's end: "
                            "nothing holds it from turning - line the window up with the rough opening by eye, or "
                            "drill the opening's corners first.")
        else:
            warnings.append("The window sleeve has no drilled hole to pin into and is too far from the tube's end "
                            "for a stop: nothing locates it - line it up with the rough opening by eye and hold it, "
                            "or give the slot round ends (drilled, they locate it).")
    if not pieces:
        return Part.Shape(), warnings, notes, names
    return Part.makeCompound(pieces), warnings, notes, names


def removal(model, direction):
    """The metal the window sleeve's filing takes away: the openings facing this side (their outline)."""
    D = G.unit(direction)
    opens = [o for o in TS.openings(model) if o["n"].dot(D) > math.cos(math.radians(TS.SNAP_DEG + 0.5))
             and not o.get("corner")]
    if not opens:
        return None
    sols = [o["solid"] for o in opens]
    return sols[0] if len(sols) == 1 else Part.makeCompound(sols)
