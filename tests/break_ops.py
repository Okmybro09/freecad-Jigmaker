"""Try to break every operation: awkward parts, stock, sides, tools and settings, one operation kind at a time.

For every case the whole chain runs - add the operation, recompute, generate the jigs, check the job, simulate,
shop steps, post-process (STLs + sheet) - and these must hold:
  * nothing crashes (a crash anywhere is a failure, with its traceback);
  * the simulated program never cuts into the part (< 1 mm3);
  * every jig is a valid, closed solid that doesn't overlap the stock it goes on (< 0.5 mm3);
  * every warning / error the user sees has a real error code (not the JM-W900 / JM-E900 fallback);
  * no leftover template text (None, %s, nan) in the shop steps or the sheet;
  * every exported STL is a closed mesh (when trimesh is installed).
A case may say what it expects instead (a warning, or that no jig can be made) - not crashing and saying so
plainly IS the right answer for a part that can't be done.

Run:  PYTHONPATH=tests/occ_shim:. python3 tests/break_ops.py [name-substring ...]
"""
import FreeCAD  # first: importing real FreeCAD from a script deletes re / time / ... from __main__  # noqa: E402,F401
import os
import re
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
ARGS = sys.argv[1:]
sys.argv = sys.argv[:1]
import workflows as W  # noqa: E402
from workflows import App, Part, V, jm, OPS, JIG, tool, feature, set_stock, face, facing, samples  # noqa: E402
from jigmaker import errors as ERR  # noqa: E402
from jigmaker.doc import simulation as SIM  # noqa: E402
from jigmaker.doc.props import part_shape, num as P_num  # noqa: E402
from jigmaker.geom import holes as H  # noqa: E402
from jigmaker.plan import shopsteps  # noqa: E402
from jigmaker.output import post  # noqa: E402

try:
    import trimesh
except Exception:
    trimesh = None

JUNK = re.compile(r"\bNone\b|%\(|%s|%d|%\.\d|\{\w*\}|\bnan\b")
CASES = []


def case(fn):
    CASES.append(fn)
    return fn


def plate(L=80, Wd=50, T=6, cuts=()):
    s = Part.makeBox(L, Wd, T)
    return s.cut(list(cuts)) if cuts else s


def cyl(x, y, r, z0=-1, h=100, axis=V(0, 0, 1)):
    return Part.makeCylinder(r, h, V(x, y, z0), axis)


def job_for(doc, name, shape, **stock):
    p = feature(doc, name, shape)
    j = jm.new_job(p, doc)
    if stock:
        set_stock(j, **stock)
    return j


# ------------------------------------------------------------------------------------------------ Drill
@case
def drill_hole_at_the_edge(doc):
    """A hole whose wall is 0.4 mm from the side of the part."""
    j = job_for(doc, "EdgeHole", plate(cuts=[cyl(3.6, 25, 3.2)]))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def drill_tiny_and_huge(doc):
    """A 0.5 mm hole and a 30 mm hole (bigger than any drill in the set)."""
    j = job_for(doc, "TinyHuge", plate(120, 60, 6, [cyl(15, 30, 0.25), cyl(70, 30, 15)]))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def drill_angled_30deg(doc):
    """A hole at 30 degrees through a block."""
    ax = V(0.5, 0, 0.866)
    s = Part.makeBox(60, 40, 20).cut(Part.makeCylinder(2.5, 80, V(10, 20, -20), ax))
    j = job_for(doc, "Angled", s)
    o = jm.add(j, OPS.Drill)
    o.MaxAngle = 45
    return j, {}


@case
def drill_blind_from_bottom(doc):
    s = Part.makeBox(60, 40, 15).cut([cyl(20, 20, 2.5, z0=-1, h=9), cyl(40, 20, 2.5, z0=-1, h=9)])
    j = job_for(doc, "BlindBottom", s)
    jm.add(j, OPS.Drill, direction="-Z (Bottom)")
    return j, {}


@case
def drill_part_longer_than_bed(doc):
    """300 mm plate: the drill jig has to be split to fit the bed."""
    cuts = [cyl(x, 20, 2.75) for x in range(15, 300, 30)]
    j = job_for(doc, "Long", plate(300, 40, 5, cuts))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def drill_sheet_1mm(doc):
    j = job_for(doc, "Sheet1", plate(100, 60, 1.0, [cyl(20, 20, 1.6), cyl(80, 40, 2.5)]))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def drill_radial_in_round_bar(doc):
    s = Part.makeCylinder(10, 80, V(0, 0, 0), V(1, 0, 0)).cut(
        [Part.makeCylinder(2.0, 30, V(x, 0, -15)) for x in (20, 50)])
    j = job_for(doc, "RoundRadial", s)
    jm.add(j, OPS.Drill)
    return j, {}


@case
def drill_steel_bushings_tiny_and_inch(doc):
    s = plate(80, 50, 8, [cyl(15, 15, 0.4), cyl(40, 25, 3.175), cyl(65, 35, 6.35)])
    j = job_for(doc, "SteelMix", s)
    jm.add(j, OPS.Drill)
    doc.recompute()
    return j, {"tweak": lambda js: [setattr(x, "Bushings", "Steel drill bushings") for x in js]}


@case
def drill_no_holes_at_all(doc):
    j = job_for(doc, "NoHoles", plate())
    jm.add(j, OPS.Drill)
    return j, {"no_jigs_ok": True}


# ------------------------------------------------------------------------------------------- Chain drill
@case
def chain_window_narrower_than_drill(doc):
    s = plate(80, 50, 5, [Part.makeBox(30, 2.0, 10, V(25, 24, -1))])
    j = job_for(doc, "NarrowSlot", s)
    jm.add(j, OPS.ChainDrill)
    return j, {}


@case
def chain_big_pocket_with_island(doc):
    s = Part.makeBox(100, 80, 12).cut(Part.makeBox(70, 50, 8, V(15, 15, 5))).fuse(
        Part.makeBox(10, 10, 8, V(45, 35, 4)))
    j = job_for(doc, "Island", s.removeSplitter())
    o = jm.add(j, OPS.ChainDrill)
    o.ClearPockets = True
    return j, {}


@case
def chain_outline_star(doc):
    import math
    pts = []
    for k in range(10):
        r = 35 if k % 2 == 0 else 15
        a = k * math.pi / 5
        pts.append(V(50 + r * math.cos(a), 50 + r * math.sin(a), 0))
    pts.append(pts[0])
    star = Part.Face(Part.makePolygon(pts)).extrude(V(0, 0, 4))
    j = job_for(doc, "Star", star, StockType="Bounding box")
    jm.add(j, OPS.ChainDrill)
    return j, {}


# --------------------------------------------------------------------------------------------------- Tap
@case
def tap_m3_in_2mm_sheet(doc):
    j = job_for(doc, "TapThin", plate(60, 40, 2, [cyl(15, 20, 1.25), cyl(45, 20, 1.25)]))
    jm.add(j, OPS.Tap, tool=tool("Tap M3x0.5"))
    return j, {}


@case
def tap_m20_near_edge(doc):
    j = job_for(doc, "TapEdge", plate(60, 40, 20, [cyl(12, 20, 8.75)]))
    jm.add(j, OPS.Tap, tool=tool("Tap M20x2.5"))
    return j, {}


@case
def tap_without_tool_odd_size(doc):
    j = job_for(doc, "TapOdd", plate(60, 40, 10, [cyl(20, 20, 3.65)]))
    jm.add(j, OPS.Tap)
    return j, {}


@case
def tap_blind_with_point_and_steel(doc):
    s = Part.makeBox(50, 40, 20).cut([cyl(25, 20, 2.5, z0=8, h=13), Part.makeCone(0, 2.5, 1.5, V(25, 20, 6.5))])
    j = job_for(doc, "TapBlind", s)
    j.Material = "Alloy steel (4140 / 4130)"
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    doc.recompute()
    return j, {"tweak": lambda js: [setattr(x, "Bushings", "Steel drill bushings") for x in js]}


@case
def tap_inch_in_metric_part_from_side(doc):
    s = Part.makeBox(60, 30, 30).cut(Part.makeCylinder(2.55, 70, V(-1, 15, 15), V(1, 0, 0)))
    j = job_for(doc, "TapSide", s)
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool('Tap 1/4"-20 UNC'))
    return j, {}


# ------------------------------------------------------------------------------------------------- Ream
@case
def ream_blind_and_unknown_size(doc):
    s = Part.makeBox(60, 40, 20).cut([cyl(15, 20, 3, z0=8, h=13), cyl(45, 20, 3.5)])
    j = job_for(doc, "ReamMix", s)
    jm.add(j, OPS.Ream, tool=tool("Reamer 6 mm H7"))
    jm.add(j, OPS.Ream)
    return j, {}


# ------------------------------------------------------------------------------------------- Countersink
@case
def countersink_near_edge_and_bigger_than_tool(doc):
    cuts = [cyl(6, 20, 2.75), Part.makeCone(0, 5.5, 5.5, V(6, 20, 6 - 5.5)),
            cyl(40, 20, 4.5), Part.makeCone(0, 9.0, 9.0, V(40, 20, 6 - 9.0))]
    j = job_for(doc, "CsinkEdge", plate(70, 40, 6, cuts))
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Countersink, tool=tool("Countersink 90° 12.4 mm"))
    return j, {}


@case
def countersink_82_inch_on_bottom(doc):
    import math
    h = 4.0 / math.tan(math.radians(41))
    cuts = [cyl(30, 20, 2.0), Part.makeCone(4.0, 0, h, V(30, 20, 0))]
    j = job_for(doc, "Csink82", plate(60, 40, 8, cuts))
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Countersink, direction="-Z (Bottom)", tool=tool('Countersink 82° 1/2"'))
    return j, {}


# ------------------------------------------------------------------------------------------- Counterbore
@case
def counterbore_bigger_than_any_cutter_and_bottom(doc):
    cuts = [cyl(20, 25, 2.75), cyl(20, 25, 8, z0=6, h=10),          # Ø16 cbore on top: no cutter
            cyl(60, 25, 2.75), cyl(60, 25, 5, z0=-1, h=6.5)]        # Ø10 cbore on the bottom
    j = job_for(doc, "CboreBig", plate(80, 50, 12, cuts))
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Counterbore)
    jm.add(j, OPS.Counterbore, direction="-Z (Bottom)", tool=tool("Counterbore M5 socket head (10.0 / pilot 5.5)"))
    return j, {}


# ----------------------------------------------------------------------------------------- Mill (bushing)
@case
def mill_no_matching_end_mill(doc):
    s = Part.makeBox(60, 40, 15).cut(cyl(30, 20, 3.5, z0=10, h=10))       # Ø7 flat: no 7 mm end mill
    j = job_for(doc, "MillNone", s)
    jm.add(j, OPS.MillBushing, tool=tool("End mill 8 mm"))
    return j, {}


@case
def mill_deep_flat_bottom(doc):
    s = Part.makeBox(60, 40, 40).cut(cyl(30, 20, 5, z0=10, h=40))          # Ø10 x 30 deep
    j = job_for(doc, "MillDeep", s)
    jm.add(j, OPS.MillBushing, tool=tool("End mill 10 mm"))
    return j, {}


@case
def mill_big_counterbore_no_bushing(doc):
    s = Part.makeBox(80, 80, 20).cut([cyl(40, 40, 5), cyl(40, 40, 15, z0=12, h=10)])   # Ø30 cbore
    j = job_for(doc, "MillBig", s)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.MillBushing, tool=tool("End mill 16 mm"))
    return j, {}


@case
def mill_tiny_end_mill_steel(doc):
    s = Part.makeBox(40, 30, 10).cut(cyl(20, 15, 1.0, z0=7, h=5))
    j = job_for(doc, "MillTiny", s)
    j.Material = "Mild steel"
    jm.add(j, OPS.MillBushing, tool=tool("End mill 2 mm"))
    return j, {}


@case
def mill_inch_end_mill(doc):
    s = Part.makeBox(60, 40, 15).cut(cyl(30, 20, 3.175, z0=9, h=10))
    j = job_for(doc, "MillInch", s)
    jm.add(j, OPS.MillBushing, tool=tool('End mill 1/4"'))
    return j, {}


# ------------------------------------------------------------------------------------------------ Punch
@case
def punch_on_top_and_on_round(doc):
    j = job_for(doc, "PunchTop", plate(80, 50, 3, [cyl(10, 10, 2), cyl(70, 40, 2), cyl(40, 25, 0.5)]))
    jm.add(j, OPS.Punch, tool=tool('Centre punch 1/4" body'))
    return j, {}


@case
def punch_radial_round_bar(doc):
    s = Part.makeCylinder(12, 80, V(0, 0, 0), V(1, 0, 0)).cut([Part.makeCylinder(2.0, 30, V(x, 0, -15))
                                                                for x in (20, 60)])
    j = job_for(doc, "PunchRound", s)
    jm.add(j, OPS.Punch, tool=tool('Centre punch 1/4" body'))
    return j, {}


# --------------------------------------------------------------------------------------- Cut to length
@case
def cutoff_no_allowance(doc):
    j = job_for(doc, "CutNone", Part.makeBox(100, 40, 10))
    set_stock(j, LengthAllowance=0.0)
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    return j, {"no_jigs_ok": True}


@case
def cutoff_round_bar_long(doc):
    j = job_for(doc, "CutRound", Part.makeCylinder(10, 260, V(0, 0, 0), V(1, 0, 0)))
    set_stock(j, LengthAllowance=6.0)
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    return j, {}


@case
def cutoff_tiny_part(doc):
    j = job_for(doc, "CutTiny", Part.makeBox(8, 10, 10))
    set_stock(j, LengthAllowance=4.0)
    jm.add(j, OPS.Cutoff, tool=tool("Jeweller's saw"))
    return j, {}


@case
def cutoff_one_end_only(doc):
    j = job_for(doc, "CutOneEnd", Part.makeBox(90, 40, 10))
    set_stock(j, LengthAllowance=5.0, Alignment="Flush to corner")
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    return j, {}


# ---------------------------------------------------------------------------------------------- Saw cut
@case
def saw_step_in_thin_sheet(doc):
    s = Part.makeBox(80, 40, 3).cut(Part.makeBox(30, 42, 1.5, V(50, -1, 1.5)))
    j = job_for(doc, "SawThin", s)
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    return j, {}


@case
def saw_no_faces_on_plain_block(doc):
    j = job_for(doc, "SawNone", Part.makeBox(60, 40, 20), StockType="Bounding box")
    jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    return j, {"no_jigs_ok": True}


@case
def saw_angled_face(doc):
    s = Part.makeBox(80, 40, 20)
    wedge = Part.Face(Part.makePolygon([V(50, -1, 20.01), V(81, -1, 20.01), V(81, -1, 5), V(50, -1, 20.01)])
                      ).extrude(V(0, 42, 0))
    s = s.cut(wedge)
    j = job_for(doc, "SawAngle", s)
    jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    return j, {}


@case
def saw_notch_full_depth(doc):
    s = Part.makeBox(80, 40, 10).cut(Part.makeBox(10, 20, 12, V(35, -1, -1)))
    j = job_for(doc, "SawNotch", s)
    jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    return j, {}


# --------------------------------------------------------------------------------------- Dremel profile
@case
def profile_sharp_inside_corners(doc):
    s = Part.Face(Part.makePolygon([V(0, 0, 0), V(60, 0, 0), V(60, 40, 0), V(32, 40, 0), V(30, 10, 0),
                                    V(28, 40, 0), V(0, 40, 0), V(0, 0, 0)])).extrude(V(0, 0, 4))
    j = job_for(doc, "SharpV", s, StockType="Bounding box")
    jm.add(j, OPS.DremelProfile, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    return j, {}


@case
def profile_thick_and_tiny(doc):
    s = Part.makeCylinder(6, 30)
    j = job_for(doc, "TinyThick", s, StockType="Bounding box")
    jm.add(j, OPS.DremelProfile, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    return j, {}


# ---------------------------------------------------------------------------------------- Dremel pocket
@case
def pocket_narrow_and_deep(doc):
    s = Part.makeBox(80, 50, 20).cut([Part.makeBox(30, 1.2, 3, V(10, 10, 17.5)),     # 1.2 mm wide
                                      Part.makeBox(20, 20, 15, V(50, 15, 6))])        # 14 deep
    j = job_for(doc, "PocketBad", s)
    jm.add(j, OPS.DremelPocket, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    return j, {}


@case
def pocket_with_island(doc):
    s = Part.makeBox(80, 60, 10).cut(Part.makeBox(50, 40, 4, V(15, 10, 7))).fuse(
        Part.makeBox(10, 10, 4, V(35, 25, 6))).removeSplitter()
    j = job_for(doc, "PocketIsland", s)
    jm.add(j, OPS.DremelPocket, tool=tool('Dremel 1/8" router bit + 5/16" bushing'))
    return j, {}


# ----------------------------------------------------------------------------------------- Straightedge
@case
def straightedge_round_part(doc):
    j = job_for(doc, "SERound", Part.makeCylinder(30, 5), StockType="Bounding box")
    jm.add(j, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    return j, {}


@case
def straightedge_shallow_angle(doc):
    s = Part.Face(Part.makePolygon([V(0, 0, 0), V(100, 0, 0), V(100, 33, 0), V(0, 50, 0), V(0, 0, 0)])
                  ).extrude(V(0, 0, 3))
    j = job_for(doc, "SEShallow", s, StockType="Bounding box")
    jm.add(j, OPS.Straightedge, tool=tool("Jigsaw, metal blade (measure offset!)"))
    return j, {}


# ---------------------------------------------------------------------------------------- Filing guide
@case
def file_curved_tiny(doc):
    j = job_for(doc, "FileTiny", Part.makeCylinder(5, 3), StockType="Bounding box")
    jm.add(j, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    return j, {}


@case
def file_one_face_of_block(doc):
    s = Part.makeBox(60, 40, 15)
    j = job_for(doc, "FileOne", s)
    set_stock(j, StockType="Bounding box", ExtXpos=1.5)
    o = jm.add(j, OPS.FileGuide, direction="+X (Right)", tool=tool("Flat file, safe edge"))
    o.Faces = [face(s, facing("x", 1, 60))]
    return j, {"need_jigs": 1}


# ---------------------------------------------------------------------------------------- Sander radius
@case
def sander_no_pivot_hole(doc):
    s = Part.makeBox(60, 30, 6).fuse(Part.makeCylinder(15, 6, V(60, 15, 0))).removeSplitter()
    j = job_for(doc, "SandNoPivot", s, StockType="Bounding box")
    jm.add(j, OPS.SanderRadius, tool=tool("Disc sander"))
    return j, {}


@case
def sander_both_ends_and_concave(doc):
    s = Part.makeBox(80, 30, 6, V(15, 0, 0)).fuse([Part.makeCylinder(15, 6, V(15, 15, 0)),
                                                    Part.makeCylinder(15, 6, V(95, 15, 0))]).removeSplitter()
    s = s.cut([cyl(15, 15, 3), cyl(95, 15, 3), cyl(55, 35, 10)])        # pivots + a concave scallop
    j = job_for(doc, "SandBoth", s, StockType="Bounding box")
    jm.add(j, OPS.SanderRadius, tool=tool("Disc sander"))
    return j, {}


# ------------------------------------------------------------------------------------- Blank template
@case
def blank_plate_bigger_than_bed(doc):
    j = job_for(doc, "BlankBig", plate(320, 250, 3, [cyl(20, 20, 3)]))
    set_stock(j, StockType="Bounding box", ExtXpos=3, ExtYpos=3)
    jm.add(j, OPS.BlankTemplate)
    return j, {}


@case
def blank_tiny(doc):
    j = job_for(doc, "BlankTiny", plate(12, 8, 1))
    set_stock(j, StockType="Bounding box", ExtXpos=2, ExtYpos=2)
    jm.add(j, OPS.BlankTemplate)
    return j, {}


# ------------------------------------------------------------------------------- 1.9: Finish, measured threads
def _finish_all(j, fin):
    for o in jm.operations(j):
        if isinstance(o.Proxy, OPS.SawCut):
            o.Finish = fin
    j.Document.recompute()


@case
def saw_finish_saw_only_step_and_slot_walls(doc):
    """Saw only on a slot's two walls and floor (closed at neither end): sawn on the line, no spacers anywhere."""
    s = Part.makeBox(60, 30, 15).cut(Part.makeBox(12, 32, 6, V(24, -1, 9)))
    j = job_for(doc, "SawOnlySlot", s)
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    o.Faces = [face(s, facing("x", 1, 24)), face(s, facing("x", -1, 36)), face(s, W.up(9))]
    _finish_all(j, "Saw only")
    return j, {}


@case
def saw_finish_file_only_thick_step(doc):
    """File only on an 8 mm step: one file block (the floor), its posts make the wall - and it warns it's a lot."""
    s = Part.makeBox(50, 20, 20).cut(Part.makeBox(30, 22, 8, V(20, -1, 12)))
    j = job_for(doc, "FileOnlyThick", s)
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    o.Faces = [face(s, facing("x", 1, 20)), face(s, W.up(12))]
    _finish_all(j, "File only")
    return j, {"expect": "a lot of filing"}


@case
def saw_finish_file_only_closed_pocket_wall(doc):
    """File only on a wall a file can't sweep across from a block (a closed-in shoulder): it says it's sawn."""
    s = Part.makeBox(60, 30, 15).cut(Part.makeBox(12, 32, 6, V(24, -1, 9)))
    j = job_for(doc, "FileOnlySlot", s)
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    o.Faces = [face(s, facing("x", 1, 24)), face(s, facing("x", -1, 36)), face(s, W.up(9))]
    _finish_all(j, "File only")
    return j, {}


@case
def tap_a_modelled_thread(doc):
    """An imported part's modelled M6x1 thread, tapped by hand (Tap M6x1, Auto holes): the tap finds it, drills
    the tap drill, cuts the grooves - nothing left inside the part."""
    import threadmodel as TM
    s = TM.threaded_hole(Part.makeBox(40, 20, 10), V(12, 10, 10), V(0, 0, -1), 10.0, 6.0, 1.0)
    j = job_for(doc, "TapModelled", s)
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    return j, {}


@case
def auto_program_answers_every_skip(doc):
    """The walk-through with every answer Skip: nothing is added, nothing breaks."""
    from jigmaker.plan import advisor as AD
    s = Part.makeBox(30, 11, 7).cut(cyl(10, 5.5, 2.5))
    j = job_for(doc, "AllSkipped", s)
    ans = {q["key"]: "skip" for q in AD.questions(j)}
    AD.add_suggested(j, answers=ans)
    assert not jm.operations(j), [o.Label for o in jm.operations(j)]
    return j, {"no_jigs_ok": True}


# ------------------------------------------------------------------------------- 1.9.2: tap any hole you can drill
def _tap_manual(doc, name, hole_d, tap_name):
    s = Part.makeBox(40, 20, 10).cut(cyl(20, 10, hole_d / 2.0))
    j = job_for(doc, name, s)
    o = jm.add(j, OPS.Tap, tool=tool(tap_name))
    hs = H.find_holes(part_shape(j.Model))
    o.HoleSelection, o.Holes = "Manual", [hs[0].key]
    j.Document.recompute()
    return j


@case
def tap_any_hole_bigger_than_the_tap_drill(doc):
    """A plain 5.7 hole you call an M6x1: drilled 5.0, tapped - and the hole as modelled counts as made."""
    return _tap_manual(doc, "TapAny57", 5.7, "Tap M6x1"), {}


@case
def tap_any_hole_smaller_than_the_tap_drill(doc):
    """A 3.0 hole you call an M6x1: it's drilled at the 5.0 tap drill (bigger than modelled) - and it says so."""
    return _tap_manual(doc, "TapAny30", 3.0, "Tap M6x1"), {"expect": "is bigger than the hole as modelled",
                                                            "overcut_ok": True}


@case
def tap_a_hole_as_big_as_the_thread(doc):
    """An 8.0 hole called an M6x1: nothing for the tap to cut - it says so."""
    return _tap_manual(doc, "TapAny80", 8.0, "Tap M6x1"), {"expect": "nothing left for the tap to cut"}


# ------------------------------------------------------------------------------- 1.9.3: countersink cutter size
def _csunk(doc, name, dc):
    s = Part.makeBox(40, 20, 10).cut(cyl(20, 10, 3.3)).cut(Part.makeCone(0.0, dc / 2.0, dc / 2.0,
                                                                          V(20, 10, 10 - dc / 2.0)))
    return job_for(doc, name, s)


@case
def countersink_cutter_smaller_than_the_countersink(doc):
    """A Ø14 countersink with the 10.4 mm cutter picked: it can't cut it (the guide hole is 10.4) - it says so."""
    j = _csunk(doc, "CsinkSmallCutter", 14.0)
    jm.add(j, OPS.Countersink, tool=tool("Countersink 90° 10.4 mm"))
    return j, {"expect": "it can't cut it, and its guide hole is that small"}


@case
def countersink_new_op_picks_a_wide_enough_cutter(doc):
    """A new Countersink operation on a Ø14 countersink takes the 16.5 mm cutter by itself, whatever was last used."""
    j = _csunk(doc, "CsinkPicks", 14.0)
    jm.add(j, OPS.Countersink, tool=tool("Countersink 90° 6.3 mm"))
    for o in jm.operations(j):
        j.Document.removeObject(o.Name)
    o = jm.add(j, OPS.Countersink)
    assert o.ToolName == "Countersink 90° 16.5 mm", o.ToolName
    return j, {}


# ------------------------------------------------------------------------------- 1.9.4: the audit
@case
def audit_countersink_on_a_step_floor(doc):
    """A countersunk hole in a step's floor (7 mm under the bar's top): too deep to countersink through the waste -
    done by hand after the saw cut, at the floor; the counterbore on the top is made from the top."""
    s = Part.makeBox(40, 20, 15).cut(Part.makeBox(22, 22, 7, V(20, -1, 8)))
    s = s.cut(cyl(30, 10, 3.3)).cut(Part.makeCone(0, 6.0, 6.0, V(30, 10, 2.0)))
    s = s.cut(cyl(10, 10, 2.25)).cut(Part.makeCylinder(4.0, 4.0, V(10, 10, 11)))
    j = job_for(doc, "AuditCsinkFloor", s, StockType="Standard stock (catalog)", Catalog="Metric",
                Profile="Flat bar", LengthAllowance=0)
    # in this order by hand (Auto-program puts the countersink after the saw cut, where it's guided)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Countersink, tool=tool("Countersink 90° 12.4 mm"))
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    o.Faces = [face(s, facing("x", 1, 20)), face(s, W.up(8))]
    return j, {"expect": "still covered by waste"}


@case
def audit_countersink_just_under_the_top(doc):
    """A countersink 0.3 mm under the stock's top (still to be filed off): cut deeper from the top so it's right
    once the 0.3 mm is gone - not by hand."""
    s = Part.makeBox(40, 20, 9.7).cut(cyl(20, 10, 2.75)).cut(Part.makeCone(0, 5.0, 5.0, V(20, 10, 4.7)))
    j = job_for(doc, "AuditCsinkShallow", s, StockType="Standard stock (catalog)", Catalog="Metric",
                Profile="Flat bar", LengthAllowance=0)
    jm.add(j, OPS.Drill)
    o = jm.add(j, OPS.Countersink, tool=tool("Countersink 90° 12.4 mm"))
    j.Document.recompute()
    assert any(x.startswith("CSINK") and "depth 5.30" in x for x in o.Program), list(o.Program)
    return j, {}


@case
def audit_thread_over_part_of_a_bore(doc):
    """A modelled M6 thread in the top 6 mm of a 15 mm bore: one hole, tapped 6.3 mm deep - not through."""
    import threadmodel as TM
    s = Part.makeBox(30, 20, 15).cut(Part.makeCylinder(4.917 / 2, 20, V(15, 10, -2)))
    s = TM.cut_helix(s, V(15, 10, 15), V(0, 0, -1), -0.5, 6.0, 4.917, 6.0, 1.0)
    j = job_for(doc, "AuditPartThread", s)
    o = jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    j.Document.recompute()
    taps = [x for x in o.Program if x.startswith("TAP")]
    assert len(taps) == 1 and "depth 6.30" in taps[0], list(o.Program)
    return j, {"overcut_ok": True}         # the 5.0 tap drill skims the bore modelled at the 4.92 minor


@case
def audit_m6_in_a_2mm_plate(doc):
    """Two threads of M6 in a 2 mm plate: it says that's weak."""
    j = job_for(doc, "AuditThin", plate(40, 20, 2, [cyl(20, 10, 2.5)]))
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    return j, {"expect": "weak: a screw can strip it"}


@case
def audit_reamer_with_half_mm_drills(doc):
    """A 6 mm reamer with only 0.5 mm-step drills: 5.5 would leave 0.5 mm for the reamer - it asks for a 5.80."""
    j = job_for(doc, "AuditReam", plate(30, 20, 10, [cyl(15, 10, 3.0)]))
    j.DrillSet = "Metric 0.5 mm steps (1-13)"
    o = jm.add(j, OPS.Ream, tool=tool("Reamer 6 mm H7"))
    j.Document.recompute()
    assert any("5.80 mm is not in your drill set" in x for x in o.Program), list(o.Program)
    return j, {}


@case
def audit_quarter_20_with_fractional_drills(doc):
    """1/4-20 with only fractional drills: 13/64" (a 72 % thread) instead of buying a #7."""
    j = job_for(doc, "AuditFrac", plate(30, 20, 10, [cyl(15, 10, 0.201 * 25.4 / 2)]))
    j.DrillSet = "Fractional 1/64 (1/16-1/2)"
    o = jm.add(j, OPS.Tap, tool=tool('Tap 1/4"-20 UNC'))
    j.Document.recompute()
    assert any(x.startswith("DRILL 13/64") for x in o.Program), list(o.Program)
    return j, {}


@case
def audit_counterbore_pilot_too_big(doc):
    """An M5 counterbore (pilot 5.5) on an M4 clearance hole (4.5) with a Ø10 counterbore modelled: the pilot won't go
    in - it says so."""
    s = plate(30, 20, 10, [cyl(15, 10, 2.25)]).cut(Part.makeCylinder(5.0, 4.0, V(15, 10, 6)))
    j = job_for(doc, "AuditPilot", s)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Counterbore, tool=tool("Counterbore M5 socket head (10.0 / pilot 5.5)"))
    return j, {"expect": "won't go into the"}


@case
def audit_walkthrough_skips_a_countersunk_hole(doc):
    """The walk-through skips the countersunk hole: no countersink is programmed for a hole that isn't drilled."""
    from jigmaker.plan import advisor as AD
    s = plate(40, 20, 10, [cyl(10, 10, 3.3), cyl(30, 10, 2.5)]).cut(Part.makeCone(0, 6.0, 6.0, V(10, 10, 4.0)))
    j = job_for(doc, "AuditSkipCsink", s)
    ans = {q["key"]: ("skip" if q["key"].startswith("hole:") and "6.60" in q["key"] else q["default"])
           for q in AD.questions(j)}
    AD.add_suggested(j, answers=ans)
    assert not [o for o in jm.operations(j) if isinstance(o.Proxy, OPS.Countersink)], \
        [o.Label for o in jm.operations(j)]
    return j, {}


@case
def audit_clearance_hole_never_drilled_undersize(doc):
    """A 3.2 mm M3 clearance hole with 0.5 mm-step drills: 3.5 (over), not the nearer 3.0 (the screw's own size)."""
    j = job_for(doc, "AuditClear", plate(30, 20, 6, [cyl(15, 10, 1.6)]))
    j.DrillSet = "Metric 0.5 mm steps (1-13)"
    o = jm.add(j, OPS.Drill)
    j.Document.recompute()
    assert any(x.startswith("DRILL 3.5") for x in o.Program), list(o.Program)
    return j, {"overcut_ok": True}          # 0.15 mm over the model on purpose


# ------------------------------------------------------------------------------- 1.9.5: bug hunt (new features)
def _ask_all(j, pick):
    from jigmaker.plan import advisor as AD
    return {q["key"]: pick(q) for q in AD.questions(j)}


@case
def bug_walkthrough_twice(doc):
    """Auto-program run twice with the same answers: the same program, not two of everything."""
    from jigmaker.plan import advisor as AD
    s = plate(40, 20, 10, [cyl(10, 10, 2.5), cyl(30, 10, 1.65)])
    j = job_for(doc, "BugTwice", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=3)
    ans = _ask_all(j, lambda q: "tap:" + q["extra"]["taps"][0] if q["key"].startswith("hole:") else q["default"])
    AD.add_suggested(j, answers=ans)
    first = sorted((o.Label, getattr(o, "ToolName", "")) for o in jm.operations(j))
    AD.add_suggested(j, answers=ans)
    again = sorted((o.Label, getattr(o, "ToolName", "")) for o in jm.operations(j))
    assert first == again, (first, again)
    return j, {}


@case
def bug_walkthrough_nonsense_answers(doc):
    """Answers that aren't options (a typo, a tap that doesn't exist, None): the suggestion is taken, nothing
    crashes."""
    from jigmaker.plan import advisor as AD
    s = plate(40, 20, 10, [cyl(10, 10, 2.5)])
    j = job_for(doc, "BugNonsense", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=3)
    ans = _ask_all(j, lambda q: {"cutoff": "maybe"}.get(q["key"], "tap:Tap M99x9" if q["key"].startswith("hole:")
                                                                  else None))
    ans["no such question"] = "yes"
    AD.add_suggested(j, answers=ans)
    assert AD.summary(j, ans)
    return j, {}


@case
def bug_walkthrough_ream_and_chain_pocket(doc):
    """Reamed hole + a pocket chain drilled instead of Dremelled, from the walk-through."""
    from jigmaker.plan import advisor as AD
    s = plate(60, 30, 12, [cyl(10, 15, 3.0)]).cut(Part.makeBox(16, 10, 5, V(30, 10, 7)))
    j = job_for(doc, "BugReamPocket", s)

    def pick(q):
        if q["key"].startswith("hole:"):
            return "ream" if any(o[0] == "ream" for o in q["options"]) else q["default"]
        if q["key"].startswith("feature:pocket"):
            return "chain"
        return q["default"]
    AD.add_suggested(j, answers=_ask_all(j, pick))
    kinds = {type(o.Proxy).__name__ for o in jm.operations(j)}
    assert "Ream" in kinds and "ChainDrill" in kinds and "DremelPocket" not in kinds, kinds
    return j, {}


@case
def bug_thread_at_an_angle(doc):
    """A modelled thread on a 30-degree axis: not measured (only X / Y / Z threads are), and nothing breaks."""
    import threadmodel as TM
    import math
    ax = V(math.sin(math.radians(30)), 0, -math.cos(math.radians(30)))
    s = TM.threaded_hole(Part.makeBox(40, 20, 20), V(15, 10, 20), ax, 10.0, 6.0, 1.0)
    j = job_for(doc, "BugAngled", s)
    jm.add(j, OPS.Drill)
    return j, {}


@case
def bug_two_threads_on_one_axis(doc):
    """An M8 from the top and an M5 from the bottom on the same axis (a stepped hole): two holes, each its tap."""
    import threadmodel as TM
    s = Part.makeBox(30, 20, 24)
    s = TM.threaded_hole(s, V(15, 10, 24), V(0, 0, -1), 10.0, 8.0, 1.25)
    s = TM.threaded_hole(s, V(15, 10, 0), V(0, 0, 1), 10.0, 5.0, 0.8)
    s = s.cut(cyl(15, 10, 2.0, z0=9, h=6))
    j = job_for(doc, "BugTwoThreads", s)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j)
    taps = sorted(o.ToolName for o in jm.operations(j) if isinstance(o.Proxy, OPS.Tap))
    assert taps == ["Tap M5x0.8", "Tap M8x1.25"], taps
    return j, {"overcut_ok": True}


@case
def bug_tap_deep_blind_small(doc):
    """M3 tapped 25 mm deep, blind: a hand tap won't reach (and snaps) - it says so."""
    j = job_for(doc, "BugDeepTap", plate(30, 20, 30, [cyl(15, 10, 1.25, z0=3)]))
    jm.add(j, OPS.Tap, tool=tool("Tap M3x0.5"))
    return j, {"expect": "deeper than a hand tap"}


@case
def bug_countersink_angle_mismatch(doc):
    """A 90-degree countersink in the model, the 82-degree cutter picked: it says the angle's wrong."""
    s = plate(40, 20, 10, [cyl(20, 10, 2.5)]).cut(Part.makeCone(0, 5.0, 5.0, V(20, 10, 5.0)))
    j = job_for(doc, "BugCsinkAngle", s)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Countersink, tool=tool('Countersink 82° 1/2"'))
    return j, {"expect": "won't sit flush", "overcut_ok": True}    # the wrong cutter cuts a wrong cone


@case
def bug_finish_changed_after_generating(doc):
    """Saw then file -> generate -> Finish: File only -> generate again: the blocks follow (no spacer now)."""
    s = Part.makeBox(40, 20, 10).cut(Part.makeBox(16, 22, 3, V(24, -1, 7)))
    j = job_for(doc, "BugFinish", s)
    o = jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    o.Faces = [face(s, W.up(7))]
    j.Document.recompute()
    jm.generate(j)
    o.Finish = "File only"
    j.Document.recompute()
    jigs = jm.generate(j)
    names = [n for jg in jigs for n in getattr(jg, "PieceNames", [])]
    assert not any(n.endswith("spacer") for n in names), names
    return j, {}


@case
def bug_modelled_thread_under_a_counterbore(doc):
    """A modelled M8 thread under a Ø14 counterbore (a recessed stud hole): tapped without asking, from the top,
    and the counterbore is still a counterbore."""
    import threadmodel as TM
    s = Part.makeBox(40, 30, 20).cut(Part.makeCylinder(7.0, 5.0, V(20, 15, 15)))
    s = TM.threaded_hole(s, V(20, 15, 15), V(0, 0, -1), 12.0, 8.0, 1.25, through_len=15.0)
    j = job_for(doc, "BugCboreThread", s)
    hs = [h for h in H.find_holes(part_shape(j.Model)) if h.thread]
    assert len(hs) == 1 and hs[0].cbore_info, [(h.label(), h.cbore_info) for h in hs]
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j)
    taps = [o for o in jm.operations(j) if isinstance(o.Proxy, OPS.Tap)]
    assert len(taps) == 1 and taps[0].ToolName == "Tap M8x1.25" and taps[0].Direction == "+Z (Top)", \
        [(o.Label, o.Direction) for o in jm.operations(j)]
    return j, {"overcut_ok": True}


# ------------------------------------------------------------------------------- 1.9.12: real FreeCAD 26.3
@case
def run_check_job_finds_plastic_in_a_drill_path(doc):
    """Check job's guide test: plastic across a drill's path is "blocked", even a 0.6 mm wall (it walked a point
    along the path 1 mm at a time - minutes on a big job in real FreeCAD, and a thin wall could fall between two
    points); the other hole stays "ok"."""
    j = job_for(doc, "RunBlocked", plate(80, 40, 6, [cyl(20, 20, 2.5), cyl(60, 20, 2.5)]))
    jm.add(j, OPS.Drill)
    from jigmaker.plan import check as CK

    def tweak(jigs):
        g = next(x for x in jigs if OPS.is_guide_family(x.Family))
        steps = [st for st in JIG.guide_steps(g) if st.kind not in ("CHAIN", "CLEAR")]
        assert len(steps) == 2 and all(CK.guide_status(g, st) == "ok" for st in steps), \
            [CK.guide_status(g, st) for st in steps]
        st = steps[0]
        d = st.direction.normalize() if hasattr(st.direction, "normalize") else st.direction
        clr = float(getattr(g.Clearance, "Value", g.Clearance))
        for thick in (3.0, 0.6):
            wall = Part.makeCylinder(1.2, thick, st.entry + d * (clr + 6.3), d)
            orig = g.Shape.copy()
            g.Shape = orig.fuse(wall)
            got = [CK.guide_status(g, x) for x in steps]
            g.Shape = orig
            assert got == ["blocked", "ok"], (thick, got)
    return j, {"tweak": tweak}


@case
def run_countersink_drawn_narrowing_down_reads_90(doc):
    """A countersink cone that narrows along its own axis (how a PartDesign Hole with a countersink builds it)
    has a negative semi-angle in OCC: it read as -90 degrees, so no 90 degree countersink matched (an 82 degree
    inch one was picked, with a warning that the screw won't sit)."""
    s = Part.makeBox(40, 30, 10).cut(Part.makeCylinder(2.75, 20, V(20, 15, -5)))
    s = s.cut(Part.makeCone(5.2, 2.75, 2.45, V(20, 15, 10), V(0, 0, -1)))
    cones = [f.Surface.SemiAngle for f in s.Faces if type(f.Surface).__name__ == "Cone"]
    assert cones and cones[0] < 0, cones                 # the case being tested
    from jigmaker.plan import advisor as AD
    j = job_for(doc, "RunCsinkNeg", s)
    keys = [k for k, _, on in AD.groups(j) if on]
    AD.add_suggested(j, only=keys)
    doc.recompute()
    cs = [o for o in jm.operations(j) if o.OpType == "Countersink"]
    assert cs and "90" in cs[0].ToolName and not any("-90" in w for w in cs[0].Warnings), \
        [(o.ToolName, list(o.Warnings)) for o in cs]
    return j, {}


@case
def run_v_notch_in_an_existing_bar_saw_depth(doc):
    """A 90-degree V-notch 5 deep across the top of a bar you already have (Existing solid), both sides picked for a
    Saw cut: each fence said "saw 31.8 mm deep" - measured to the bar's farthest corner along the slant, not to
    where the cut's own plane leaves the bar (7.07 mm along the slope) - and "from the direction (0.71, -0.00,
    0.71)". Now about 6.8 deep (the blade runs 0.3 into the waste) and "top-right, 45 degrees off vertical"."""
    import re
    before = Part.makeBox(80, 20, 10)
    w = Part.makePolygon([V(35, -1, 10.01), V(45, -1, 10.01), V(40, -1, 5), V(35, -1, 10.01)])
    after = before.cut(Part.Face(w).extrude(V(0, 22, 0)))
    b = doc.addObject("Part::Feature", "BarBefore")
    b.Shape = before
    a = doc.addObject("Part::Feature", "BarAfter")
    a.Shape = after
    j = jm.new_job(a, doc)
    j.Stock.StockType = "Existing solid"
    j.Stock.Source = b
    doc.recompute()
    faces = ["Face%d" % i for i, f in enumerate(after.Faces, 1)
             if abs(f.normalAt(0, 0).x) > 0.3 and abs(f.normalAt(0, 0).z) > 0.3]
    assert len(faces) == 2, faces
    jm.add(j, OPS.SawCut, direction="+Z (Top)", faces=faces)
    doc.recompute()
    jm.generate(j)
    doc.recompute()
    # flush-cut blocks since 1.9.17 (they used to fail on the tilted bar's socket and fall back to fences)
    notes = [n for x in jm.jigs(j) for n in x.Notes if n.startswith(("cut ", "block "))]
    assert len(notes) == 2, notes
    for n in notes:
        m = re.search(r"saw ([\d.]+) mm deep", n) or re.search(r"\(([\d.]+) mm deep\)", n)
        d = float(m.group(1))
        assert 6.0 < d < 7.2, n
        assert "45 degrees off vertical" in n and "direction (" not in n, n
    assert any(x.Notes and "saw blocks" in x.Notes[0] for x in jm.jigs(j)), "fell back to saw fences"
    return j, {}


@case
def run_your_own_drill_keeps_the_other_holes_suggested(doc):
    """One hole drilled by your own Drill operation (the end hole of the 1/4" bar sample, from the left), then Add
    suggested with "Drill the 4 hole(s)" ticked: the other three got nothing - any Drill of yours stopped the
    suggestions drilling the rest, and Check job listed them as not programmed."""
    from jigmaker.gui import samples as SM
    from jigmaker.plan import advisor as AD
    from jigmaker.geom import holes as H
    from jigmaker.doc import simulation as SIM
    p = SM.bar_part(doc)
    j = jm.new_job(p, doc)
    doc.recompute()
    end = [h for h in H.find_holes(p.Shape) if abs(h.axis.x) > 0.9]
    assert len(end) == 1, [h.key for h in end]
    mine = jm.add(j, OPS.Drill)
    mine.Direction = "-X (Left)"
    mine.HoleSelection = "Manual"
    mine.Holes = [end[0].key]
    doc.recompute()
    AD.add_suggested(j, only=[k for k, _, on in AD.groups(j) if on])
    doc.recompute()
    drills = [o for o in jm.operations(j) if o.OpType == "Drill"]
    assert len(drills) == 2 and mine in drills, [(o.Label, o.Summary) for o in drills]
    other = [o for o in drills if o is not mine][0]
    assert "3 hole" in other.Summary and other.Direction.startswith("+Z"), (other.Summary, other.Direction)
    assert "1 hole" in mine.Summary, mine.Summary          # yours is kept as you made it
    assert not SIM.simulate(j)["missing"], SIM.simulate(j)["missing"]
    return j, {}


@case
def run_inch_job_says_it_in_inches(doc):
    """An inch job: FreeCAD-side texts said mm - the length block's notes ("1.5 mm deeper"), Check job's
    "Not programmed: Face8 Ø3.26 THRU @ (12.7, 12.7, 3.2)", the tap suggestions ("(Ø2.26) ... drilled 2.26 mm").
    Now the inch size comes first everywhere (a mm value may follow it in brackets)."""
    import re
    from jigmaker.gui import samples as SM
    from jigmaker.plan import advisor as AD
    from jigmaker.plan import check as CK
    p = SM.bar_part(doc)
    j = jm.new_job(p, doc)
    j.SheetUnits = "inch"
    doc.recompute()
    labels = [t for _, t, _ in AD.groups(j)]
    jm.add(j, OPS.Cutoff)          # the length block: two sockets, notes with the step between them
    jm.add(j, OPS.Drill, "+Z (Top)")
    doc.recompute()
    jm.generate(j)
    doc.recompute()
    texts = list(labels)
    for x in jm.jigs(j):
        texts += list(x.Notes) + list(x.Warnings) + list(x.PegInfo)
    texts += [m for _, m in CK.check_job(j)]
    bad_mm = re.compile(r'(?<![\w.(])\d+(?:\.\d+)?\s?mm\b(?![23)])')        # a length in mm not after its inch size
    bare = re.compile(r'Ø\d+\.\d{1,2}(?![\d"])(?!\s?mm)|@ \(-?\d+\.\d, -?\d+\.\d, -?\d+\.\d\)(?! in)')
    left = [t for t in texts if bad_mm.search(t) or bare.search(t)]
    assert not left, left[:6]
    assert any('"' in t for t in texts if "deeper" in t), [t for t in texts if "deeper" in t]
    assert any("Not programmed" in t and '"' in t for t in texts), [t for t in texts if "Not programmed" in t]
    return j, {}


@case
def run_suggestions_right_after_a_new_job_from_a_script(doc):
    """A job made from a script / macro, suggestions asked for straight away: real FreeCAD hasn't built the stock
    yet (only touched objects recompute) - the cut to length went missing. The suggestions build it first."""
    from jigmaker.plan import advisor as AD
    s = Part.makeBox(100, 40, 20).cut(Part.makeCylinder(2.75, 30, V(30, 20, -5)))
    p = doc.addObject("Part::Feature", "ScriptPart")
    p.Shape = s
    j = jm.new_job(p, doc)                    # no recompute in between, as a macro would
    keys = [k for k, _, on in AD.groups(j)]
    assert "cutoff" in keys, keys
    jm.add(j, OPS.Drill)
    return j, {}


@case
def run_through_thread_tapped_from_the_drilling_side(doc):
    """A modelled thread the whole length of a through hole has no end it starts at: it's tapped from the side
    the hole is drilled from. It went by the way the hole's axis happened to point - a Y-up STEP part had its
    through M8 tapped from the bottom (another setup) while everything else went in from the top."""
    import threadmodel as TM
    from jigmaker.geom import holes as H
    from jigmaker.plan import advisor as AD
    s = TM.threaded_hole(Part.makeBox(40, 30, 20), V(20, 15, 20), V(0, 0, -1), 20.0, 8.0, 1.25)
    s.rotate(V(0, 0, 0), V(1, 0, 0), -90)      # Y-up: the top faces +Y
    s.translate(V(250, -80, 40))
    j = job_for(doc, "RunThroughThread", s)
    hs = [h for h in H.find_holes(s) if getattr(h, "thread", None)]
    assert len(hs) == 1 and H.thread_side_vector(hs[0]) is None, [H.thread_side_vector(h) for h in hs]
    taps = [k for k, _, on in AD.groups(j) if k.startswith("tap:")]
    assert taps == ["tap:Tap M8x1.25:%s" % AD.hole_side(hs[0])], (taps, AD.hole_side(hs[0]))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def run_edge_chamfers_round_rounded_corners_are_file_work(doc):
    """0.5 mm chamfers round the top and bottom join the four R4 corners into one ring of waste as big as the
    part: it read as an unplanned step or pocket ("add a Saw cut, Chain drill or Dremel pocket"). It's edge work
    for the file, like the corners alone."""
    from jigmaker.plan import leftover as LO
    s = Part.makeBox(100, 40, 20)
    s = s.makeFillet(4.0, [e for e in s.Edges if abs(e.BoundBox.ZLength - 20) < 1e-6])
    s = s.makeChamfer(0.5, [e for e in s.Edges if e.BoundBox.ZLength < 1e-6])
    s = s.cut(Part.makeCylinder(2.75, 30, V(50, 20, -5)))
    j = job_for(doc, "RunEdgeRing", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar")
    jm.add(j, OPS.Drill)
    doc.recompute()
    _, pieces = LO.parts(j)
    assert pieces and all(k == "corner" for _, k in pieces), pieces
    adv = LO.advice(j, sum(v for v, _ in pieces))
    assert LO.UNCUT not in adv, adv
    return j, {}


@case
def run_incremental_recompute_matches_a_full_one(doc):
    """Operations read each other, and only those that read a changed one are marked for recompute (marking all
    made each OK in a big job recompute everything). Here every change is made the ordinary way, then every
    operation is recomputed from scratch: nothing may differ (a stale op = one that should have been marked).
    Removing each of the 16 kinds in turn, and dropping a hole from each hole operation."""
    import workflows as WF
    from jigmaker.plan import program as PRG

    def snap(j):
        return {o.Name: (o.Summary, tuple(o.Program), tuple(o.Warnings)) for o in jm.operations(j)}

    def same_as_full(d, j, what):
        inc = snap(j)
        for o in jm.operations(j):
            o.touch()
        d.recompute()
        full = snap(j)
        bad = [n for n in full if inc.get(n) != full[n]]
        assert not bad, "%s: stale %s - %s" % (what, bad, [(inc.get(n), full[n]) for n in bad][:1])

    n_ops = len(jm.operations(WF.wf_every_operation(App.newDocument("probe"))[0]))
    only = os.environ.get("INC_ONLY")           # e.g. "3,4": just those removals (slow machines, in slices)
    for i in ([int(x) for x in only.split(",") if x != ""] if only is not None else range(n_ops)):
        d = App.newDocument("inc%d" % i)
        j = WF.wf_every_operation(d)[0]
        d.recompute()
        o = jm.operations(j)[i]
        kind = o.OpType
        PRG.remove(j, o)
        d.recompute()
        same_as_full(d, j, "removed %s" % kind)
    if os.environ.get("INC_HOLES", "1") == "0":
        done = job_for(doc, "RunIncDone", plate(30, 30, 4, [cyl(15, 15, 2.5)]))
        jm.add(done, OPS.Drill)
        return done, {}
    d = App.newDocument("incholes")
    j = WF.wf_every_operation(d)[0]
    d.recompute()
    from jigmaker.geom import holes as H
    from jigmaker.doc.props import part_shape
    for o in list(jm.operations(j)):
        if not getattr(o.Proxy, "HOLES", False):
            continue
        keys = [h.key for h, *_ in o.Proxy.selected(o)]
        if len(keys) < 2:
            continue
        o.HoleSelection = "Manual"
        o.Holes = keys[1:]
        d.recompute()
        same_as_full(d, j, "%s without %s" % (o.Label, keys[0]))
    assert H and part_shape
    done = job_for(doc, "RunIncDone", plate(30, 30, 4, [cyl(15, 15, 2.5)]))      # the harness wants jigs at the end
    jm.add(done, OPS.Drill)
    return done, {}


# ------------------------------------------------------------------------------- 1.9.6: from the full workflow run
@case
def run_hole_breaks_into_another_hole(doc):
    """A hole from the left end that breaks into a vertical hole inside the part: drilled from the left only, just
    through into it - never from the right end through 50 mm of the part."""
    s = plate(60, 24, 14, [cyl(12, 12, 3.0)]).cut(Part.makeCylinder(1.65, 10, V(0, 12, 7), V(1, 0, 0)))
    j = job_for(doc, "RunBreakIn", s)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j)
    sides = sorted(o.Direction for o in jm.operations(j) if isinstance(o.Proxy, OPS.Drill))
    assert "+X (Right)" not in sides and "-X (Left)" in sides, sides
    return j, {}


@case
def run_file_to_size_no_thin_posts(doc):
    """1 mm off the back and 1 mm off the top of a flat bar: each filed right across the bar - no stop posts on a
    0.6 mm rim (it used to print weak)."""
    s = Part.makeBox(60, 24, 14)
    j = job_for(doc, "RunFileThin", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=0)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j)
    return j, {}


@case
def run_countersink_on_a_step_floor_goes_after_the_saw(doc):
    """A countersink in a step's floor: Auto-program puts the Countersink after the Saw cut that uncovers the
    floor, so it's guided like any other - no hand step."""
    s = Part.makeBox(60, 24, 14).cut(Part.makeBox(21, 26, 4, V(40, -1, 10)))
    s = s.cut(cyl(50, 12, 3.3)).cut(Part.makeCone(0, 6.4, 6.4, V(50, 12, 10 - 6.4)))
    j = job_for(doc, "RunCsinkOrder", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=0)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j)
    j.Document.recompute()
    labels = [o.Label for o in jm.operations(j)]
    cs = [i for i, o in enumerate(jm.operations(j)) if isinstance(o.Proxy, OPS.Countersink)]
    sw = [i for i, o in enumerate(jm.operations(j)) if isinstance(o.Proxy, OPS.SawCut) and "to size" not in o.Label]
    assert cs and sw and cs[0] > sw[0], labels
    o = jm.operations(j)[cs[0]]
    assert not any("still covered by waste" in w for w in o.Warnings), list(o.Warnings)
    return j, {}


@case
def run_round_bar_flat_then_cross_hole(doc):
    """A shaft with a D-flat at one end and a cross hole: cut to length, then the flat (sawn at its shoulder, filed
    in the cradle - the bar's end face is no wall to saw), THEN the hole, so the drill guide's cavity holds the flat
    and the hole comes out square to it. The drill guide sits flat (a clamshell, not a cap that rocks)."""
    s = Part.makeCylinder(5, 60, V(0, 0, 0), V(1, 0, 0))
    s = s.cut(Part.makeBox(20, 12, 5, V(40, -6, 3.5))).cut(Part.makeCylinder(1.5, 20, V(15, 0, -10)))
    j = job_for(doc, "RunShaftFlat", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round bar",
                LengthAllowance=3)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})
    j.Document.recompute()
    ops = jm.operations(j)
    kinds = [type(o.Proxy) for o in ops]
    assert kinds == [OPS.Cutoff, OPS.SawCut, OPS.FileGuide, OPS.Drill], [o.Label for o in ops]
    assert list(ops[1].Faces) == ["Face4"], list(ops[1].Faces)
    assert not any("free the waste" in w or "no stock in front" in w for w in ops[1].Warnings), list(ops[1].Warnings)
    jigs = jm.generate(j)
    j.Document.recompute()
    fg = [x for x in jigs if "Filing" in x.Label][0]
    assert not any("closed in" in w for w in fg.Warnings), list(fg.Warnings)
    dg = [x for x in jigs if "Drill guide" in x.Label][0]
    assert not any("rock" in w for w in dg.Warnings), list(dg.Warnings)
    dg.ExplodeDistance = 0.0
    j.Document.recompute()
    st = OPS.View(ops[3]).stock.copy()
    st.Placement = App.Placement(V(), App.Rotation(V(1, 0, 0), 8)).multiply(st.Placement)
    assert dg.Shape.common(st).Volume > 0.5, "the drill guide lets the bar turn"
    return j, {}


@case
def run_rounded_plate_with_a_slot(doc):
    """R5 corners and a 6 mm slot with round ends: the slot ends are asked about as slot ends (no tap / ream), the
    chain drill puts one row down the slot's middle and doesn't drill the ends again, and the corners - a few mm3
    each - go straight to the filing template (no Dremel router)."""
    b = Part.makeBox(50, 30, 4)
    b = b.makeFillet(5, [e for e in b.Edges if abs(e.BoundBox.ZLength - 4) < 1e-6])
    slot = Part.makeBox(14, 6, 10, V(18, 12, -3)).fuse([Part.makeCylinder(3, 10, V(18, 15, -3)),
                                                        Part.makeCylinder(3, 10, V(32, 15, -3))])
    b = b.cut(slot).removeSplitter().cut([Part.makeCylinder(2.25, 10, V(x, 15, -3)) for x in (7, 43)])
    j = job_for(doc, "RunSlotPlate", b, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=3)
    from jigmaker.plan import advisor as AD
    qs = AD.questions(j)
    se = [q for q in qs if q["title"].startswith("Slot end")]
    assert se and [o[0] for o in se[0]["options"]] == ["drill", "skip"], [q["title"] for q in qs]
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in qs})
    j.Document.recompute()
    ops = jm.operations(j)
    assert not any(isinstance(o.Proxy, (OPS.DremelProfile, OPS.Straightedge)) for o in ops), [o.Label for o in ops]
    ch = [o for o in ops if isinstance(o.Proxy, OPS.ChainDrill)][0]
    pts = [l for l in ch.Program if l.startswith("CHAIN")]
    assert len(pts) == 2 and all("15.00, 4.00" in l for l in pts), list(ch.Program)
    return j, {}


@case
def run_arm_round_ends_sanded_on_pivots(doc):
    """A linkage arm (R10 ends round its two holes): the walk-through offers the disc sander on a pivot; chosen, it
    does the whole outline - one pivot plate for both ends (same radius, same pin), nothing left to file."""
    arm = Part.makeBox(60, 20, 6, V(10, 0, 0)).fuse([Part.makeCylinder(10, 6, V(10, 10, 0)),
                                                    Part.makeCylinder(10, 6, V(70, 10, 0))]).removeSplitter()
    arm = arm.cut([Part.makeCylinder(3, 10, V(x, 10, -2)) for x in (10, 70)])
    j = job_for(doc, "RunArm", arm, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Flat bar",
                LengthAllowance=3)
    from jigmaker.plan import advisor as AD
    qs = AD.questions(j)
    q = [q for q in qs if q["key"] == "outline"][0]
    assert "sand" in [o[0] for o in q["options"]], q["options"]
    AD.add_suggested(j, answers={q["key"]: ("sand" if q["key"] == "outline" else q["default"]) for q in qs})
    j.Document.recompute()
    ops = jm.operations(j)
    assert [type(o.Proxy) for o in ops] == [OPS.Cutoff, OPS.Drill, OPS.SanderRadius], [o.Label for o in ops]
    jigs = jm.generate(j)
    j.Document.recompute()
    sp = [x for x in jigs if "Sander" in x.Label][0]
    assert len(sp.Shape.Solids) == 2, "one plate + one gauge for both ends: %d pieces" % len(sp.Shape.Solids)
    return j, {}


@case
def run_ream_shares_the_drill_guide(doc):
    """A reamed dowel hole: drilled and reamed in one setup through printed sleeves in the same guide hole - one
    drill guide, no second jig for the reamer; turned off, the reamer gets its own guide again."""
    s = Part.makeBox(40, 20, 10).cut(cyl(20, 10, 3.0))
    j = job_for(doc, "RunReamShared", s, StockType="Bounding box")
    jm.add(j, OPS.Ream, tool=tool("Reamer 6 mm H7"))
    j.Document.recompute()
    jigs = jm.generate(j)
    j.Document.recompute()
    assert len(jigs) == 1 and "Drill guide" in jigs[0].Label, [x.Label for x in jigs]
    r = jm.operations(j)[0]
    assert any("REAM" in l for l in r.Program) and any("DRILL" in l for l in r.Program), list(r.Program)
    return j, {}


def _mill_plate():
    b = Part.makeBox(80, 50, 12)
    for x in (15, 65):
        b = b.cut(Part.makeCylinder(2.75, 30, V(x, 12, -5))).cut(Part.makeCylinder(5.0, 10, V(x, 12, 6.5)))
    return b.cut(Part.makeCylinder(4.0, 10, V(40, 30, 6))).cut(Part.makeCylinder(6.0, 10, V(20, 36, 8)))


@case
def run_mill_guide_one_piece_pegs_reach_past_counterbores(doc):
    """A motor-mount plate (2 counterbored M5, an Ø8 and an Ø12 pocket) through the walk-through: the mill guide is
    a thick, hollowed cap - its printed pegs must still hang from it (they used to print as loose pins) and reach
    6 mm into the Ø5.5 hole BELOW each counterbore (they used to stop 0.5 mm in). The sheet says to move the jig
    from hole to hole, to unlock the quill, and the drill-outs stop short of the floor."""
    j = job_for(doc, "RunMillPlate", _mill_plate(), StockType="Standard stock (catalog)", Catalog="Metric",
                Profile="Flat bar", LengthAllowance=3)
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})
    j.Document.recompute()
    jigs = jm.generate(j)
    j.Document.recompute()
    mj = [x for x in jigs if "Mill guide" in x.Label][0]
    assert len(mj.Shape.Solids) == 1, "%d pieces" % len(mj.Shape.Solids)
    assert mj.Shape.isInside(V(15, 12, 3.0), 1e-6, True), "the peg doesn't reach into the hole under the counterbore"
    for o in jm.operations(j):
        if isinstance(o.Proxy, OPS.MillBushing):
            sts = o.Proxy.make_steps(o.Proxy.view(o), "mill")
            for a, b in zip(sts, sts[1:]):
                if a.kind == "DRILL" and b.kind == "MILL":
                    assert a.depth + a.tip_extra <= b.depth - 0.35, (a.depth, a.tip_extra, b.depth)
    from jigmaker.plan import shopsteps as SS
    assert "unlock the quill" in SS.MILL_SET_DEPTH and "next hole" in SS.MILL_HOW
    return j, {}


@case
def run_mill_deep_holes_warn_flutes_and_reach(doc):
    """An Ø8 pocket 32 mm deep: past a short end mill's 19 mm flutes, and too deep for its 63 mm to reach through
    the bushing, collar and chuck - both say so (JM-W440, JM-W441); a 0.5 mm spot face isn't drilled out first."""
    s = Part.makeBox(60, 40, 40).cut(Part.makeCylinder(4, 40, V(30, 20, 8)))
    s = s.cut(Part.makeCylinder(6, 5, V(12, 20, 39.5)))
    j = job_for(doc, "RunMillDeep", s, StockType="Bounding box")
    o = jm.add(j, OPS.MillBushing, tool=tool("End mill 8 mm"))
    o2 = jm.add(j, OPS.MillBushing, tool=tool("End mill 12 mm"))
    j.Document.recompute()
    w = " ".join(o.Warnings)
    assert "flutes cut" in w and "too short to reach" in w, list(o.Warnings)
    assert [st.kind for st in o2.Proxy.make_steps(o2.Proxy.view(o2), "mill")] == ["MILL"]
    return j, {}


@case
def run_mill_from_the_wrong_side_names_the_right_one(doc):
    s = Part.makeBox(60, 40, 30).cut(Part.makeCylinder(4, 20, V(54, 20, 15), V(1, 0, 0)))
    j = job_for(doc, "RunMillSide", s, StockType="Bounding box")
    o = jm.add(j, OPS.MillBushing, tool=tool("End mill 8 mm"))
    j.Document.recompute()
    assert any("+X (Right)" in x for x in o.Warnings), list(o.Warnings)
    return j, {"expect": "Nothing for this Mill"}


@case
def run_mill_pocket_in_a_step_floor_after_the_saw(doc):
    """A pocket in a step floor: the walk-through saws the step first, then mills 4 mm from the floor (not 12 mm
    from the top of the uncut stock)."""
    s = Part.makeBox(60, 40, 20).cut(Part.makeBox(30, 41, 8, V(30, -0.5, 12)))
    s = s.cut(Part.makeCylinder(4, 10, V(45, 20, 8)))
    j = job_for(doc, "RunMillStep", s, StockType="Bounding box")
    from jigmaker.plan import advisor as AD
    AD.add_suggested(j, answers={q["key"]: q["default"] for q in AD.questions(j)})
    j.Document.recompute()
    ops = jm.operations(j)
    kinds = [type(x.Proxy) for x in ops]
    assert kinds.index(OPS.SawCut) < kinds.index(OPS.MillBushing), [x.Label for x in ops]
    m = ops[kinds.index(OPS.MillBushing)]
    mills = [st for st in m.Proxy.make_steps(m.Proxy.view(m), "mill") if st.kind == "MILL"]
    assert abs(mills[0].depth - 4.0) < 0.05, mills[0].depth
    return j, {}


@case
def run_pocket_over_a_tapped_hole_milled_first(doc):
    """An Ø8 x 5 pocket over an M5 tapped hole: no piloted counterbore whose pilot won't go into the tap drill hole -
    the end mill does the pocket, drilled out first (nothing's drilled there yet), BEFORE the tap, and the tap's
    reach counts only the 15 mm of thread below the pocket."""
    s = Part.makeBox(60, 40, 20).cut(Part.makeCylinder(2.1, 30, V(30, 20, -5))).cut(
        Part.makeCylinder(4, 10, V(30, 20, 15)))
    j = job_for(doc, "RunPocketTap", s, StockType="Bounding box")
    from jigmaker.plan import advisor as AD
    qs = AD.questions(j)
    ans = {q["key"]: q["default"] for q in qs}
    for q in qs:
        if q["key"].startswith("hole:"):
            ans[q["key"]] = "tap:" + [t for t in q["extra"]["taps"] if "M5" in t][0]
    AD.add_suggested(j, answers=ans)
    j.Document.recompute()
    ops = jm.operations(j)
    assert [type(x.Proxy) for x in ops] == [OPS.MillBushing, OPS.Tap], [x.Label for x in ops]
    assert [st.kind for st in ops[0].Proxy.make_steps(ops[0].Proxy.view(ops[0]), "mill")] == ["DRILL", "MILL"]
    assert not any("deeper than a hand tap" in w for w in ops[1].Warnings), list(ops[1].Warnings)
    return j, {}


@case
def run_round_bar_keyed_by_a_hole_not_tapped(doc):
    """Round bar, three cross holes: a key pin holds its angle. Tapped too (the Tap takes every hole here): the key
    stays in the first hole while the rest are drilled and tapped, then comes out to tap that one last."""
    s = Part.makeCylinder(10, 90, V(0, 0, 0), V(1, 0, 0))
    for x in (20, 45, 70):
        s = s.cut(Part.makeCylinder(2.5 if x == 20 else 3.0, 40, V(x, 0, -20)))
    j = job_for(doc, "RunRoundKey", s, StockType="Standard stock (catalog)", Catalog="Metric", Profile="Round bar",
                LengthAllowance=0)
    jm.add(j, OPS.Drill)
    t = jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    j.Document.recompute()
    jg = [x for x in jm.jigs(j) or jm.generate(j) if x.Family in ("drill", "tap")]
    j.Document.recompute()
    keys = [k for x in jm.jigs(j) for k in (x.PegInfo or []) if k.startswith("key pin")]
    assert keys, [list(x.PegInfo) for x in jm.jigs(j)]
    assert "drill N01 first" in keys[0] and "pull it out" in keys[0], keys
    return j, {}


@case
def run_disc_with_two_holes_keyed_one_hole_not(doc):
    """A Ø60 disc: one off-centre hole needs no key (any angle will do), two do."""
    one = Part.makeCylinder(30, 6).cut(Part.makeCylinder(3, 20, V(20, 0, -5)))
    j = job_for(doc, "RunDiscOne", one, StockType="Cylinder")
    jm.add(j, OPS.Drill)
    jm.generate(j)
    j.Document.recompute()
    assert not [k for x in jm.jigs(j) for k in (x.PegInfo or []) if k.startswith("key pin")]
    two = Part.makeCylinder(30, 6).cut(Part.makeCylinder(3, 20, V(20, 0, -5))).cut(
        Part.makeCylinder(3, 20, V(-20, 0, -5)))
    j2 = job_for(doc, "RunDiscTwo", two, StockType="Cylinder")
    jm.add(j2, OPS.Drill)
    jm.generate(j2)
    j2.Document.recompute()
    assert [k for x in jm.jigs(j2) for k in (x.PegInfo or []) if k.startswith("key pin")]
    return j2, {}


@case
def run_straightedge_on_a_hand_cut_blank_is_one_located_piece(doc):
    """Corners cut off a blank whose far edges were cut by hand: the straightedge template is one piece and locates
    on the two factory edges (before 1.9.10 it came apart into four loose corner pads)."""
    s = Part.makeBox(120, 60, 6)
    for c, a in ((V(120, 30, -5), 45), (V(0, 30, -5), 45)):
        k = Part.makeBox(30, 30, 20)
        k.Placement = App.Placement(c, App.Rotation(V(0, 0, 1), a))
        s = s.cut(k)
    j = job_for(doc, "RunStraightBlank", s, StockType="Bounding box")
    jm.add(j, OPS.BlankTemplate)
    jm.add(j, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    jm.generate(j)
    j.Document.recompute()
    se = [x for x in jm.jigs(j) if x.Family == "straightedge"]
    assert se and (len(se[0].Shape.Solids) == 1 or any("scribed outline" in n for n in se[0].Notes)), \
        [len(x.Shape.Solids) for x in se]
    st = JIG.jig_stock(se[0])
    m = st.copy()
    m.translate(V(-0.1, 0, 0))
    assert se[0].Shape.common(m).Volume > 0.2, "doesn't locate on the datum end"
    return j, {}


@case
def run_punch_then_guided_drill_leaves_the_holes_to_the_guide(doc):
    """A punch template, then a drill guide for the same holes: the punch marks only start them - the in-process
    part keeps its metal for the guide to drill, and the punch step says so."""
    s = Part.makeBox(60, 40, 3).cut(Part.makeCylinder(2, 10, V(15, 20, -2))).cut(Part.makeCylinder(2, 10, V(45, 20, -2)))
    j = job_for(doc, "RunPunchDrill", s, StockType="Bounding box")
    p = jm.add(j, OPS.Punch, tool=tool('Centre punch 1/4" body'))
    jm.add(j, OPS.Drill)
    j.Document.recompute()
    v = p.Proxy.view(p)
    rem = p.Proxy.removed(v)
    assert rem.isNull() or rem.Volume < 1e-6, rem.Volume
    assert all("drills it through its guide" in " ".join(st.notes) for st in p.Proxy.make_steps(v, "punch"))
    return j, {}


# ------------------------------------------------------------------------------- mixed / whole-job abuse
@case
def everything_inch_units(doc):
    j, exp = W.wf_every_operation(doc)
    j.SheetUnits = "inch"
    return j, {}


@case
def ops_in_the_wrong_order(doc):
    """Filing guide before the holes it should pin into, tap before drill: must still work or say why."""
    s = plate(100, 50, 8, [cyl(20, 25, 2.5), cyl(80, 25, 3.0)])
    j = job_for(doc, "WrongOrder", s, StockType="Bounding box", ExtXpos=2.0)
    jm.add(j, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def operation_disabled_and_tool_deleted(doc):
    j = job_for(doc, "Disabled", plate(60, 40, 6, [cyl(20, 20, 2.5)]))
    o = jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    o.ToolName = "a tool that isn't in the library"
    d = jm.add(j, OPS.Drill)
    d.Active = False
    return j, {}


@case
def rework_part_some_holes_exist(doc):
    s = plate(80, 50, 8, [cyl(20, 25, 2.5), cyl(60, 25, 3.3)])
    j = job_for(doc, "Rework", s)
    set_stock(j, StockType="Part - some holes already made")
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    return j, {}


# ======================================================================================= round two
@case
def r2_cross_drilled_holes(doc):
    s = Part.makeBox(60, 40, 30).cut([cyl(30, 20, 3), Part.makeCylinder(2.5, 80, V(-1, 20, 15), V(1, 0, 0))])
    j = job_for(doc, "Cross", s)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Tap, direction="+X (Right)", tool=tool("Tap M6x1"))
    return j, {}


@case
def r2_hole_on_sloped_face(doc):
    wedge = Part.Face(Part.makePolygon([V(0, 0, 0), V(80, 0, 0), V(80, 0, 10), V(0, 0, 30), V(0, 0, 0)])
                      ).extrude(V(0, 40, 0))
    s = wedge.cut([cyl(20, 20, 2.5), cyl(60, 20, 2.5)])
    j = job_for(doc, "Sloped", s)
    jm.add(j, OPS.Drill)
    return j, {}


@case
def r2_tube_wall_holes(doc):
    tube = Part.makeCylinder(15, 80, V(0, 0, 0), V(1, 0, 0)).cut(Part.makeCylinder(12, 82, V(-1, 0, 0), V(1, 0, 0)))
    s = tube.cut([Part.makeCylinder(2.0, 40, V(x, 0, -20)) for x in (20, 60)])
    j = job_for(doc, "Tube", s)
    jm.add(j, OPS.Drill)
    return j, {}


@case
def r2_rotated_and_moved_part(doc):
    """The part's Placement is rotated 37 deg and moved - jigs must still land on it."""
    s = plate(80, 40, 8, [cyl(20, 20, 2.75), cyl(60, 20, 2.5)])
    p = feature(doc, "Rotated", s)
    p.Placement = App.Placement(V(130, -45, 12), App.Rotation(V(0, 0, 1), 37))
    doc.recompute()
    j = jm.new_job(p, doc)
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    return j, {}


@case
def r2_steps_on_both_ends(doc):
    """The user's case: cuts on both sides - each fence must sit on metal that stays."""
    s = Part.makeBox(120, 40, 12).cut([Part.makeBox(20, 42, 5, V(-1, -1, 7)), Part.makeBox(20, 42, 5, V(101, -1, 7))])
    j = job_for(doc, "TwoSteps", s)
    jm.add(j, OPS.SawCut, tool=tool("Hacksaw"))
    return j, {}


@case
def r2_file_both_long_sides(doc):
    s = Part.makeBox(100, 36, 10)
    j = job_for(doc, "FileBoth", s)
    set_stock(j, StockType="Bounding box", ExtYpos=1.5, ExtYneg=1.5)
    a = jm.add(j, OPS.FileGuide, direction="+Y (Back)", tool=tool("Flat file, safe edge"))
    a.Faces = [face(s, facing("y", 1, 36))]
    b = jm.add(j, OPS.FileGuide, direction="-Y (Front)", tool=tool("Flat file, safe edge"))
    b.Faces = [face(s, facing("y", -1, 0))]
    return j, {"need_jigs": 2}


@case
def r2_file_face_from_wrong_side(doc):
    """Picking a side face with the operation still working from the top: it must say which side to set."""
    s = Part.makeBox(100, 36, 10)
    j = job_for(doc, "FileWrong", s)
    set_stock(j, StockType="Bounding box", ExtYpos=1.5)
    o = jm.add(j, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    o.Faces = [face(s, facing("y", 1, 36))]
    return j, {"no_jigs_ok": True, "expect": "set the operation's side (Direction) to +Y (Back)"}


@case
def r2_chamfer_both_corners_no_holes(doc):
    s = Part.Face(Part.makePolygon([V(0, 0, 0), V(90, 0, 0), V(100, 10, 0), V(100, 30, 0), V(90, 40, 0),
                                    V(0, 40, 0), V(0, 0, 0)])).extrude(V(0, 0, 6))
    j = job_for(doc, "Chamfers", s, StockType="Bounding box")
    jm.add(j, OPS.Straightedge, tool=tool("Angle grinder 1 mm cut-off (measure offset!)"))
    jm.add(j, OPS.FileGuide, tool=tool("Flat file, safe edge"))
    return j, {}


@case
def r2_bar_along_y_and_z(doc):
    j = job_for(doc, "BarY", Part.makeBox(20, 140, 10).cut([cyl(10, 30, 2.75), cyl(10, 110, 2.75)]))
    set_stock(j, LengthAllowance=4.0)
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def r2_tall_part_bar_along_z(doc):
    j = job_for(doc, "BarZ", Part.makeBox(20, 20, 120).cut([Part.makeCylinder(2.5, 30, V(-1, 10, 60), V(1, 0, 0))]))
    set_stock(j, LengthAllowance=4.0)
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    jm.add(j, OPS.Drill, direction="-X (Left)")
    return j, {}


@case
def r2_wood_and_plastic(doc):
    j = job_for(doc, "Wood", plate(80, 50, 12, [cyl(20, 25, 3), cyl(60, 25, 5, z0=6, h=10), cyl(60, 25, 2.75)]))
    j.Material = "Wood"
    jm.add(j, OPS.Drill)
    jm.add(j, OPS.Counterbore, tool=tool("Counterbore M5 socket head (10.0 / pilot 5.5)"))
    return j, {}


@case
def r2_mill_flat_hole_crossing_window(doc):
    s = Part.makeBox(80, 50, 12).cut([Part.makeBox(30, 10, 14, V(25, 20, -1)), cyl(25, 25, 4, z0=6, h=10)])
    j = job_for(doc, "MillWin", s)
    jm.add(j, OPS.MillBushing, tool=tool("End mill 8 mm"))
    return j, {}


@case
def r2_tap_m2_and_slot_end(doc):
    s = Part.makeBox(60, 40, 6).cut([cyl(10, 10, 0.8),
                                     Part.makeBox(20, 6, 8, V(30, 17, -1)), cyl(30, 20, 3)])   # slot end Ø6
    j = job_for(doc, "TapSmall", s)
    jm.add(j, OPS.Tap, tool=tool("Tap M2x0.4"))
    jm.add(j, OPS.Tap, tool=tool("Tap M6x1"))
    return j, {}


@case
def r2_sander_pivot_off_centre(doc):
    s = Part.makeBox(60, 30, 6).fuse(Part.makeCylinder(15, 6, V(60, 15, 0))).removeSplitter()
    s = s.cut(cyl(20, 15, 3))                      # a hole, but not at the arc's centre
    j = job_for(doc, "SandOff", s, StockType="Bounding box")
    jm.add(j, OPS.SanderRadius, tool=tool("Disc sander"))
    return j, {}


@case
def r2_punch_from_side_tall(doc):
    s = Part.makeBox(30, 20, 90).cut([Part.makeCylinder(2.0, 10, V(15, -1, z), V(0, 1, 0)) for z in (15, 45, 75)])
    j = job_for(doc, "PunchSide", s)
    jm.add(j, OPS.Punch, direction="-Y (Front)", tool=tool('Centre punch 1/4" body'))
    return j, {}


@case
def r2_cutoff_with_holes_at_the_ends(doc):
    s = Part.makeBox(100, 30, 10).cut([cyl(3.5, 15, 2.5), cyl(96.5, 15, 2.5)])
    j = job_for(doc, "CutHoles", s)
    set_stock(j, LengthAllowance=4.0)
    jm.add(j, OPS.Cutoff, tool=tool("Hacksaw"))
    jm.add(j, OPS.Drill)
    return j, {}


@case
def r2_motor_mount_inch_steel_everything(doc):
    j, exp = W.wf_motor_mount_demo(doc)
    j.SheetUnits = "inch"
    j.Material = "Stainless steel"
    return j, {"tweak": lambda js: [setattr(x, "Bushings", "Steel drill bushings") for x in js
                                    if x.Family in ("drill", "counterbore", "mill")]}


# =============================================================================================== runner
def coded(msg, level):
    c = ERR.classify(msg, level)
    return c not in ("JM-W900", "JM-E900")


def run(fn):
    name = fn.__name__
    fails, notes = [], []
    t0 = time.time()

    def bad(what, detail=""):
        fails.append("%s%s" % (what, (": " + str(detail).strip()[-700:]) if detail else ""))

    try:
        doc = App.newDocument(name)
        job, exp = fn(doc)
        doc.recompute()
    except Exception:
        bad("CRASH building the case", traceback.format_exc())
        return name, fails, notes, time.time() - t0
    for o in jm.operations(job):
        for w in o.Warnings:
            if not coded(w, "warn"):
                bad("uncoded operation warning", "%s: %s" % (o.Label, w))
    try:
        jigs = jm.generate(job)
        doc.recompute()
        if exp.get("tweak"):
            exp["tweak"](jm.jigs(job))
            doc.recompute()
    except Exception:
        bad("CRASH generating jigs", traceback.format_exc())
        return name, fails, notes, time.time() - t0
    jigs = jm.jigs(job)
    good = [g for g in jigs if not g.Shape.isNull() and g.Shape.Solids]
    if exp.get("need_jigs") and len(good) < exp["need_jigs"]:
        bad("expected %d usable jigs, got %d" % (exp["need_jigs"], len(good)),
            "; ".join("%s: %s" % (g.Label, list(g.Warnings)) for g in jigs))
    if exp.get("expect"):
        said = " ".join([w for o in jm.operations(job) for w in o.Warnings] + [w for g in jigs for w in g.Warnings])
        if exp["expect"] not in said:
            bad("didn't say what was expected", "wanted '%s' in: %s" % (exp["expect"], said[:300]))
    if not jigs and not exp.get("no_jigs_ok"):
        if not any(o.Warnings for o in jm.operations(job)):
            bad("no jigs and no warning saying why")
    for g in jigs:
        for w in g.Warnings:
            if not w.startswith("INFO") and not coded(w, "warn"):
                bad("uncoded jig warning", "%s: %s" % (g.Label, w))
        sh = g.Shape
        if sh.isNull() or not sh.Solids:
            if not any(not w.startswith("INFO") for w in g.Warnings):
                bad("empty jig with no warning", g.Label)
            continue
        if not sh.isValid():
            bad("invalid jig shape", g.Label)
        # (closedness is checked on the exported STLs below - the same test a slicer applies)
        try:
            st = JIG.jig_stock(g)
            # jig_stock takes off earlier saw / router cuts only; holes drilled by EARLIER jigs are open too when
            # this one is used (a printed peg sits in one) - take those off as well
            try:
                order = jm.jigs(job)
                earlier = order[:order.index(g)]
                holes = [o.Shape for e_ in earlier for o in e_.Operations
                         if o.Shape and not o.Shape.isNull() and o.Shape.Volume > 1e-6]
                if holes:       # fused first: a compound of overlapping tools makes OCC's cut go wrong
                    from jigmaker.geom import base as _G
                    st = st.cut(_G.safe_fuse(holes))
            except Exception:
                pass
            if g.Family not in ("saw",) or getattr(g, "BenchFrames", None):   # old fences sit beside the stock
                ov = 0.0
                for sol in sh.Solids:       # piece by piece: saw blocks overlap EACH OTHER round the same part
                    try:
                        ov += sol.common(st).Volume
                    except Exception:       # faces that touch exactly (a block on the floor it stops on)
                        ov += sol.common(st, 0.005).Volume
                if ov > 0.5:
                    bad("jig overlaps the stock", "%s by %.1f mm3" % (g.Label, ov))
            if g.Family not in ("saw", "sander", "blank"):   # these are laid out / used off the part
                gap = sh.distToShape(st)[0]
                if gap > P_num(g.Clearance) + 1.5:
                    bad("jig floats away from the stock", "%s is %.1f mm from it" % (g.Label, gap))
        except Exception:
            bad("CRASH checking jig vs stock", traceback.format_exc())
    try:
        res = jm.check(job)
        for lv, m in res:
            if lv in ("warn", "error") and not coded(m, lv):
                bad("uncoded check message", m)
            if lv == "error":
                notes.append("check error: " + m[:160])
    except Exception:
        bad("CRASH in Check job", traceback.format_exc())
    try:
        sim = SIM.simulate(job)
        cut_in = part_shape(job.Model).cut(sim["shape"])
        # skins thinner than 0.03 mm are a drill 0.005 mm over the modelled size - no tool holds that
        real = [x for x in cut_in.Solids if x.Volume > 1e-6 and 2 * x.Volume / max(x.Area, 1e-9) > 0.03]
        over = sum(x.Volume for x in real)
        if over > 1.0 and not exp.get("overcut_ok"):
            bad("the program cuts into the part", "%.1f mm3" % over)
    except Exception:
        bad("CRASH simulating", traceback.format_exc())
    for units in ("mm", "inch"):
        try:
            job.SheetUnits = units
            text = " ".join(x for _, ls in shopsteps.stages(job) for x in ls)
            if JUNK.search(text):
                bad("template junk in shop steps (%s)" % units, JUNK.search(text).group(0) + " in " +
                    text[max(0, JUNK.search(text).start() - 80):JUNK.search(text).end() + 40])
        except Exception:
            bad("CRASH in shop steps (%s)" % units, traceback.format_exc())
    try:
        out = tempfile.mkdtemp(prefix="brk_")
        path, files = post.post_process(job, out)
        html = re.sub(r"<[^>]+>", " ", open(path).read())
        html = re.sub(r"<svg.*?</svg>", " ", html, flags=re.S)
        m = JUNK.search(html)
        if m:
            bad("template junk in the sheet", html[max(0, m.start() - 80):m.end() + 40])
        if trimesh is not None:
            for f in files:
                if f.lower().endswith(".stl"):
                    try:
                        msh = trimesh.load(os.path.join(out, f), force="mesh")
                        if len(msh.faces) and not msh.is_watertight:
                            bad("STL not closed", f)
                    except Exception as ex:
                        bad("STL unreadable", "%s %r" % (f, ex))
    except Exception:
        bad("CRASH post-processing", traceback.format_exc())
    notes.append("%d jig(s): %s" % (len(jigs), "; ".join(g.Label for g in jigs)[:150]))
    return name, fails, notes, time.time() - t0


if __name__ == "__main__":
    picked = [c for c in CASES if not ARGS or any(a in c.__name__ for a in ARGS)]
    total = 0
    for fn in picked:
        try:
            name, fails, notes, secs = run(fn)
        except Exception:
            name, fails, notes, secs = fn.__name__, ["HARNESS CRASH: " + traceback.format_exc()[-600:]], [], 0.0
        total += bool(fails)
        print("%-4s %-46s %5.1fs" % ("ok" if not fails else "FAIL", name, secs), flush=True)
        for f in fails:
            print("       x " + f.replace("\n", "\n         "), flush=True)
        if os.environ.get("VERBOSE"):
            for n in notes:
                print("       - " + n)
    print("%d / %d cases clean" % (len(picked) - total, len(picked)))
