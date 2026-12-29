"""Modelled threads (an imported STEP's helical faces): found, sliced through the axis, measured and matched to a tap.

Run:  PYTHONPATH=tests/occ_shim:. python3 -m pytest -q tests/test_threads.py
Real helical threads built with OCC (tests/threadmodel.py), like a STEP's modelled thread.
"""
import os
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
try:                                   # real FreeCAD, or the OCC stand-in (needs OCP)
    import FreeCAD as _App  # noqa: F401  (FreeCAD first: a bare Part import segfaults real FreeCAD)
    import Part as _Part  # noqa: F401
except ImportError:
    pytest.skip("needs FreeCAD's Part module or OCP for the stand-in", allow_module_level=True)
import workflows as W  # noqa: E402  (module level: test_unit swaps in a stand-in Part later)
import threadmodel as TM  # noqa: E402
from workflows import App, Part  # noqa: E402
from jigmaker.geom import holes as H, threadsec as TS  # noqa: E402
from jigmaker.plan import threads as THR  # noqa: E402
from jigmaker.shop import tools as TL  # noqa: E402

V = App.Vector
LIB = TL.defaults()
# (name, block, top of the hole, into the metal, thread length, major, pitch, bore depth, the tap)
CASES = [("M6x1 through", (30, 20, 10), V(15, 10, 10), V(0, 0, -1), 10.0, 6.0, 1.0, None, "Tap M6x1"),
         ("M8x1.25 blind", (30, 20, 15), V(15, 10, 15), V(0, 0, -1), 10.0, 8.0, 1.25, 13.0, "Tap M8x1.25"),
         ("1/4-20 from the side", (20, 20, 20), V(20, 10, 10), V(-1, 0, 0), 12.0, 6.35, 1.27, None,
          'Tap 1/4"-20 UNC'),
         ("M6x0.75 fine", (30, 20, 10), V(15, 10, 10), V(0, 0, -1), 10.0, 6.0, 0.75, None, "Tap M6x0.75"),
         ("M3x0.5 small", (30, 20, 6), V(15, 10, 6), V(0, 0, -1), 6.0, 3.0, 0.5, None, "Tap M3x0.5"),
         ("#10-32 UNF upside down", (20, 20, 10), V(10, 10, 0), V(0, 0, 1), 10.0, 4.826, 0.79375, None,
          "Tap #10-32 UNF")]


@pytest.fixture(scope="module")
def shapes():
    out = {}
    for name, box, top, ax, L, D, P, bore_len, _tap in CASES:
        out[name] = TM.threaded_hole(Part.makeBox(*box), top, ax, L, D, P, through_len=bore_len)
    return out


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_measured_from_the_section(shapes, case):
    name, box, top, ax, L, D, P, bore_len, tap = case
    sh = shapes[name]
    ths = [t for t in TS.find(sh) if not t["external"]]
    assert len(ths) == 1, ths
    th = ths[0]
    minor = D - 2 * 0.5413 * P
    assert abs(th["pitch"] - P) < 0.01 * P, th["pitch"]
    assert abs(th["major"] - D) < 0.03 and abs(th["minor"] - minor) < 0.03, (th["major"], th["minor"])
    assert abs(abs(th["axis"].dot(ax)) - 1) < 1e-6
    best = THR.match_measured(LIB, th, 3)
    assert best[0][0]["name"] == tap and best[0][3], [(t["name"], ok) for t, _p, _d, ok in best]
    hs = [h for h in H.find_holes(sh) if h.thread]
    assert len(hs) == 1 and abs(hs[0].diameter - minor) < 0.1


def test_tapped_without_asking(shapes):
    """measured_threads: the hole's tap and a description of what was measured."""
    sh = shapes["M8x1.25 blind"]
    hs = H.find_holes(sh)
    got, notes = THR.measured_threads(hs, LIB)
    assert len(got) == 1 and not notes
    t, text = list(got.values())[0]
    assert t["name"] == "Tap M8x1.25" and "pitch 1.250 mm" in text and "2D section" in text


def test_no_tap_fits_says_so():
    """An M7x1 isn't in the library: no tap is picked for it; the note says to pick one."""
    sh = TM.threaded_hole(Part.makeBox(30, 20, 10), V(15, 10, 10), V(0, 0, -1), 10.0, 7.0, 1.0)
    got, notes = THR.measured_threads(H.find_holes(sh), LIB)
    assert not got and notes and "no tap in the library matches" in notes[0]


def test_a_stud_is_left_alone():
    """An external thread is a die's job: measured as external, no hole made of it."""
    st = TM.threaded_stud(5, 12, 8.0, 1.25)
    ths = TS.find(st)
    assert len(ths) == 1 and ths[0]["external"] and abs(ths[0]["pitch"] - 1.25) < 0.02
    assert not [h for h in H.find_holes(st) if h.thread]


def test_a_thread_with_no_plain_bore_is_still_a_hole(shapes):
    """Threaded the whole way, nothing round left to find: the thread itself becomes the hole (minor diameter),
    open at both ends."""
    sh = shapes["M6x1 through"]
    holes = []
    H._add_threads(sh, holes, 0.0, 1e9)
    assert len(holes) == 1
    h = holes[0]
    assert h.thread and abs(h.diameter - 4.917) < 0.05 and h.through


def test_plain_parts_have_no_threads():
    s = Part.makeBox(40, 20, 10).cut(Part.makeCylinder(2.5, 20, V(10, 10, -5))).cut(
        Part.makeCone(2.5, 4.0, 1.5, V(10, 10, 8.5)))
    assert TS.find(s) == []
    assert TS.find(Part.makeCylinder(5, 20)) == []


def test_quick(shapes):
    """Measuring is a few tenths of a second (an exact OCC plane section of helical faces took seconds)."""
    sh = TM.threaded_hole(Part.makeBox(30, 20, 12), V(15, 10, 12), V(0, 0, -1), 12.0, 6.0, 1.0)
    t = time.time()
    TS.find(sh)
    assert time.time() - t < 1.5
