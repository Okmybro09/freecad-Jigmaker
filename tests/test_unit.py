"""Fast unit tests for the pure-Python layers (shop data, catalog, tools, log, operation metadata).

Run:  PYTHONPATH=tests/occ_shim:. python3 -m pytest -q tests/test_unit.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import fake_freecad  # noqa: E402,F401  (installs stand-ins when real FreeCAD is missing)

from jigmaker.shop import drills as DR, materials as MAT, units as U, catalog as CAT, tools as TL  # noqa: E402
from jigmaker.shop import bushings as BU  # noqa: E402
from jigmaker import log, paths  # noqa: E402

IN = 25.4


# ------------------------------------------------------------------ drills

def test_drill_sets_sizes():
    m = DR.sizes(DR.SET_NAMES[0])
    assert m[0] == ("1.0 mm", 1.0) and m[-1] == ("13.0 mm", 13.0) and len(m) == 25
    f = DR.sizes(DR.SET_NAMES[2])
    assert f[0][0] == '1/16"' and f[-1][0] == '1/2"' and len(f) == 29 and ('1/4"', 6.35) in f
    us = dict(DR.sizes(DR.SET_NAMES[3]))
    assert len(us) == 29 + 60 + 26
    assert us["#7"] == round(.201 * IN, 3) and us["F"] == round(.257 * IN, 3)
    assert DR.sizes("Any size (no snapping)") == []


def test_parse_drill():
    assert DR.parse("4.2") == ("4.20 mm", 4.2)
    assert DR.parse("4.2mm") == ("4.20 mm", 4.2)
    assert DR.parse('1/4"')[1] == 6.35 and DR.parse("1/4")[1] == 6.35
    assert DR.parse("#29")[1] == round(.136 * IN, 3)
    assert DR.parse("f")[0] == "F"
    assert abs(DR.parse("0.201in")[1] - 5.105) < 1e-3
    assert DR.parse("banana") is None and DR.parse("#99") is None and DR.parse("") is None


def test_snap_modes():
    s = DR.SET_NAMES[0]
    assert DR.snap(6.6, s)[:2] == ("6.5 mm", 6.5)
    assert DR.snap(6.6, s, "Next larger")[:2] == ("7.0 mm", 7.0)
    assert DR.snap(6.6, s, "Next smaller")[:2] == ("6.5 mm", 6.5)
    assert DR.snap(6.0, s)[2] == "" and "vs model" in DR.snap(6.3, s)[2]
    assert DR.snap(5.5, DR.SET_NAMES[3])[0] == '7/32"'
    assert DR.snap(4.0, DR.SET_NAMES[4], custom="3, 4.2, #7")[1] == 4.2
    assert DR.snap(4.37, "Any size (no snapping)")[1] == 4.37


def test_harbor_freight_sets():
    hf = [s for s in DR.SETS if s.name.startswith("Harbor Freight")]
    assert len(hf) == 3
    t29, c29, s115 = hf
    assert len(t29.sizes()) == 29 and len(c29.sizes()) == 29 and len(s115.sizes()) == 115
    assert c29.cobalt and not t29.cobalt and "WARRIOR" in t29.note
    assert DR.snap(3.302, c29.name)[0] == '1/8"' and DR.snap(3.302, s115.name)[0] == "#30"
    assert DR.SET_NAMES[0].startswith("Metric") and DR.SET_NAMES[4].startswith("My drills")


def test_drill_reach_is_longer_than_flutes():
    for d in (1.5, 3.175, 6.35, 12.7):
        assert DR.reach(d) > DR.flute(d)
    assert 45 < DR.reach(3.175) < 52


def test_rpm_and_speeds():
    assert abs(MAT.rpm("Mild steel", 6.35) - 1220) <= 10
    assert MAT.rpm("Aluminum", 6.35) > MAT.rpm("Mild steel", 6.35) > MAT.rpm("Stainless steel", 6.35)
    speeds = [620, 1100, 1720, 2340, 3100]
    assert MAT.rpm("Mild steel", 6.35, speeds) == 1100
    assert MAT.rpm("Stainless steel", 25, speeds) == 620
    assert MAT.parse_speeds("620, 1100;x, 3100") == [620, 1100, 3100]
    assert all(MAT.get(n).advice for n in MAT.NAMES)


def test_units():
    assert U.length(25.4, "inch").startswith("1.0")
    assert U.length(3.14159).startswith("3.14")
    assert U.frac_in(6.35).startswith("1/4")
    assert U.localize("drill 6.35 mm deep", "inch") == 'drill 0.250" (6.35 mm) deep'
    assert U.localize('cut to 4.12" (104.6 mm), 1.5 mm left', "inch") == 'cut to 4.12" (104.6 mm), 0.059" (1.5 mm) left'
    assert U.localize(U.localize("1.5 mm", "inch"), "inch") == '0.059" (1.5 mm)'
    assert U.localize("within about 0.15 mm (printed guides)", "inch") == 'within about 0.006" (0.15 mm) (printed guides)'
    r = U.localize("about 0.1-0.2 mm", "inch")
    assert r == 'about 0.004-0.008" (0.1-0.2 mm)' and U.localize(r, "inch") == r
    assert U.localize("Ø5.5 mm, 2.5 mm2", "inch") == 'Ø0.217" (5.5 mm), 2.5 mm2'


# ------------------------------------------------------------------ catalog

def test_catalog_contents():
    assert set(CAT.CATALOG["Inch"]) == set(CAT.PROFILES) == set(CAT.CATALOG["Metric"])
    names = CAT.size_names("Inch", "Flat bar")
    assert '1/4" x 1"' in names and '1/8" x 1/2"' in names and '1" x 1"' not in names
    assert CAT.lookup("Inch", "Flat bar", '1/4" x 1-1/2"') == (0.25 * IN, 1.5 * IN)
    assert CAT.lookup("Inch", "Round tube", '1" OD x 0.065" wall') == (IN, 0.065 * IN)
    assert CAT.lookup("Metric", "Square bar", "20 mm") == (20.0,)
    assert CAT.size_names("Inch", "Nope") == ["-"]


def test_axes_and_fits():
    assert CAT.choose_axes("Flat bar", [100, 20, 6]) == (0, 1, 2)
    assert CAT.choose_axes("Plate / sheet", [100, 80, 6]) == (2, 0, 1)
    assert CAT.choose_axes("Round bar", [10, 10, 50], "Z") == (2, 0, 1)
    ext = [4 * IN, 0.9 * IN, 0.2 * IN]
    assert CAT.smallest_fit("Inch", "Flat bar", ext)[0] == '1/4" x 1"'
    assert CAT.fits("Flat bar", (0.25 * IN, 1.0 * IN), [4 * IN, 0.2 * IN, 0.9 * IN]) == (True, False)
    assert CAT.fits("Flat bar", (0.25 * IN, 1.0 * IN), ext) == (True, True)
    assert not CAT.fits("Flat bar", (0.25 * IN, 1.0 * IN), ext, turn="Normal")[0]
    assert CAT.smallest_fit("Metric", "Round bar", [120, 40, 40], radius=20.0)[0] == "40 mm"
    assert CAT.smallest_fit("Metric", "Round bar", [120, 40, 40])[0] == "60 mm"
    assert CAT.smallest_fit("Inch", "Plate / sheet", [100, 100, 6])[0] == '0.250"'
    assert CAT.smallest_fit("Metric", "Square bar", [80, 18, 15])[0] == "20 mm"
    assert CAT.smallest_fit("Metric", "Square bar", [200, 90, 85]) is None


def test_cut_list_and_custom():
    assert CAT.cut_list("Flat bar", '1/4" x 1"', 4.0 * IN, "Inch") == '1/4" x 1" flat bar, cut to 4.00" (101.6 mm)'
    assert CAT.cut_list("Plate / sheet", "6 mm", 0, "Metric", (103, 103)) == "6 mm plate, cut to 103.0 x 103.0 mm"
    assert CAT.custom_dims("Angle (L)", 60, 56, 6, 0) == ("Angle", (60.0, 56.0, 6.0))
    assert CAT.custom_dims("Round tube", 0, 0, 2, 25) == ("Round tube", (25.0, 2.0))
    assert CAT.custom_dims("Block", 30, 10, 0, 0) == ("Flat bar", (30.0, 10.0))
    assert CAT.cross_section("Channel", (50, 25, 3)) == (50, 25)
    assert CAT.fits("Angle", (60, 56, 6), [80, 60, 56]) == (True, False)
    assert len(CAT.FLUSH_CORNERS) >= 4 and CAT.corner_signs(CAT.FLUSH_CORNERS[0])


# ------------------------------------------------------------------ tool library

def test_default_library_is_valid_except_offsets():
    lib = TL.defaults()
    assert {"Tap", "Reamer", "Countersink", "Center punch", "Rotary bit (Dremel)", "Saw", "File",
            "Straightedge tool", "Sander"} <= {t["kind"] for t in lib}
    for t in lib:
        errs = TL.validate(t)
        if t["kind"] == "Straightedge tool":
            assert errs and "offset" in errs[0]
        else:
            assert errs == [], (t["name"], errs)


def test_match_tap_and_reamer():
    lib = TL.defaults()
    assert TL.match_tap(lib, 4.2)["thread"] == "M5x0.8"
    assert TL.match_tap(lib, 5.0)["thread"] == "M5x0.8"
    assert TL.match_tap(lib, 0.201 * IN)["thread"] == '1/4"-20 UNC'
    assert TL.match_tap(lib, 7.3) is None
    assert TL.match_tap(lib, 5.0, nominal=False)["thread"] == "M6x1"
    assert TL.match_diameter(lib, "Reamer", 6.0)["name"] == "Reamer 6 mm H7"
    assert TL.match_diameter(lib, "Reamer", 6.2) is None


def test_validate_describe_and_roundtrip(tmp_path):
    t = TL.tool("Rotary bit (Dremel)", "x", diameter=6.0, bushing_od=4.0)
    assert any("bushing" in e for e in TL.validate(t)) and "bushing Ø4.00" in TL.describe(t)
    assert TL.validate(TL.tool("Tap", "bad", thread="M5", diameter=5, tap_drill=5.5, pitch=0.8))
    assert TL.validate(TL.tool("Nope", "x")) == ["Unknown tool kind 'Nope'"]
    path = str(tmp_path / "tools.json")
    assert TL.load(path) == TL.defaults()
    lib = TL.defaults()[:3] + [TL.tool("Drill", "Drill 4.37 odd", diameter=4.37)]
    TL.save(lib, path)
    assert TL.load(path) == lib
    open(path, "w").write("{broken")
    assert TL.load(path) == TL.defaults()
    d = TL.drill_tools("Fractional 1/64 (1/16-1/2)")
    assert d[0]["name"] == 'Drill 1/16"' and len(d) == 29


# ------------------------------------------------------------------ log

def test_log_version_and_record(tmp_path, monkeypatch):
    v = log.version()
    assert v.count(".") == 2 and v[0].isdigit()
    monkeypatch.setattr(log, "log_dir", lambda: str(tmp_path))
    try:
        raise ValueError("bad shape")
    except ValueError as ex:
        log.record("Generate jigs", ex)
    text = open(os.path.join(str(tmp_path), log.LOG_NAME)).read()
    assert "Generate jigs: bad shape" in text and "ValueError" in text
    assert any("bad shape" in e for e in log.recent())


# ------------------------------------------------------------------ operations

def test_every_operation_has_icon_family_help_and_tool_kind():
    from jigmaker.doc import operations as OPS
    assert len(OPS.KINDS) == 16
    for cls in OPS.KINDS:
        assert os.path.exists(paths.icon(cls.ICON)), cls
        assert cls.HELP and cls.FAMILIES and cls.KIND and OPS.BY_KIND[cls.KIND] is cls
        for fam in cls.FAMILIES:
            assert fam in OPS.FAMILY_NAMES and fam in OPS.FAMILY_RANK
        for k in cls.TOOL_KINDS:
            assert k in TL.KINDS, (cls, k)


def test_no_turning_left():
    import glob
    for f in glob.glob(os.path.join(paths.PKG, "**", "*.py"), recursive=True):
        txt = open(f, encoding="utf-8").read().lower()
        assert "drill-press turning" not in txt and "drill press turning" not in txt, f


# ------------------------------------------------------------------ error codes

def test_error_catalog_is_well_formed():
    from jigmaker import errors as ERR
    codes = [e.code for e in ERR.CATALOG]
    assert len(codes) == len(set(codes))
    for e in ERR.CATALOG:
        assert ERR.CODE_RE.fullmatch(e.code), e.code
        assert e.title and e.fix and e.title[0].isupper()
        assert ERR.lookup(e.code) is e
    assert ERR.lookup("e102").code == "JM-E102" and ERR.lookup("JM-E999") is None
    assert ERR.lookup("JM-X1A2B").code == "JM-X0000"


def test_classify_and_tag():
    from jigmaker import errors as ERR
    assert ERR.classify("The stock has no shape - double-click Stock") == "JM-E102"
    assert ERR.classify("Stock: No metric flat bar is big enough for this part.") == "JM-E105"
    assert ERR.classify("Stock: something else") == "JM-E103"
    assert ERR.classify("Jig 3 has no shape: the stock is the finished part itself (Stock type ...)") == "JM-E109"
    assert ERR.classify("01 Drill: Choose a tap from your tool library.", "warn") == "JM-W301"
    assert ERR.classify("Not programmed: Face7  Ø6.00 THRU", "warn") == "JM-W203"
    assert ERR.classify("something nobody planned", "warn") == "JM-W900"
    assert ERR.tag("JM-E102 already coded") == "JM-E102 already coded"
    assert ERR.tag_all([("ok", "fine"), ("warn", "No operations yet - press")]) == \
        [("ok", "fine"), ("warn", "JM-W202 No operations yet - press")]


def test_crash_code_is_stable_and_points_at_the_place():
    from jigmaker import errors as ERR

    def boom():
        raise ZeroDivisionError("x")
    codes = set()
    for _ in range(3):
        try:
            boom()
        except ZeroDivisionError as ex:
            codes.add(ERR.crash_code(ex))
    assert len(codes) == 1 and ERR.CODE_RE.fullmatch(codes.pop())
    try:
        raise ValueError("y")
    except ValueError as ex:
        other = ERR.crash_code(ex)
    try:
        boom()
    except ZeroDivisionError as ex:
        assert ERR.crash_code(ex) != other


def test_log_record_carries_crash_code(tmp_path, monkeypatch):
    from jigmaker import errors as ERR
    monkeypatch.setattr(log, "log_dir", lambda: str(tmp_path))
    try:
        raise KeyError("k")
    except KeyError as ex:
        text = log.record("Simulate", ex)
        code = ERR.crash_code(ex)
    assert code in text and ("%s Simulate" % code) in text


def test_readme_lists_every_code():
    from jigmaker import errors as ERR
    readme = open(os.path.join(paths.ROOT, "README.md"), encoding="utf-8").read()
    missing = [e.code for e in ERR.CATALOG if e.code != "JM-X0000" and "`%s`" % e.code not in readme]
    assert missing == [], "run: python3 -c 'from jigmaker import errors; print(errors.reference_markdown())'"


# ------------------------------------------------------------------ panel field labels

def test_field_labels_units_and_zero_words():
    from jigmaker.gui import fields as F
    assert F.label("HoleCompensation") == "Guide hole oversize"
    assert F.label("SomeNewThingOD") == "Some new thing OD"
    assert F.unit("App::PropertyLength") == " mm" and F.unit("App::PropertyBool") == ""
    assert F.zero_text("Cap: how far (0 = auto 60%)", "CoverDepth") == "Auto (60%)"
    assert F.zero_text("Bolts per long side (0 = auto: 2, or 3 if long)") == "Auto"
    assert F.zero_text("Gap between the halves (0 = none)") == "None"
    assert F.zero_text("Material left between holes") is None


def test_every_panel_field_has_a_written_label():
    """Every setting shown in a panel gets a hand-written label (not just split-up CamelCase)."""
    from jigmaker.gui import fields as F
    from jigmaker.doc import operations as OPS, jig as JIG
    names = {"Direction"} | {f[1] for c in OPS.KINDS for f in c.FIELDS if f[0] != "App::PropertyStringList"}
    names |= {f[1] for f in JIG.FIELDS if f[0] != "App::PropertyStringList"}
    missing = sorted(n for n in names if n not in F.LABELS)
    assert missing == []



def test_drill_size_codes_survive_inch_text():
    from jigmaker import errors as ERR
    from jigmaker.shop import drills as DR
    m = ('03 Drill: The Ø4.20 mm hole(s) would be drilled 3.5 mm (0.138") - 0.70 mm (0.028") under size, the '
         'closest drill in your set.')
    assert ERR.classify(m, "warn") == "JM-W321"
    assert ERR.classify(m.replace("under", "over"), "warn") == "JM-W322"
    assert DR.suggest(3.46) == "3.5 mm or #29 (3.45 mm)"


def test_fit_coupon_result():
    from jigmaker.shop import fit
    assert fit.row_values(0.1) == [0.0, 0.1, 0.2]
    assert fit.result(0.1, "3 dots", 0.25, "Didn't check")[:2] == (0.2, 0.25)
    c, k, notes = fit.result(0.1, "All too tight", 0.25, "Too tight")
    assert (c, k) == (0.3, 0.35) and notes
    assert fit.result(0.1, "All too loose", 0.1, "Too loose (wobbles)")[:2] == (-0.1, 0.05)
    assert fit.result(0.55, "All too tight", 0.25, "Good: slides in, doesn't wobble")[0] == 0.6


# ------------------------------------------------------------------ 1.4: threads, drills, placement, names

def test_full_thread_library():
    lib = TL.defaults()
    taps = {t["thread"]: t for t in TL.of_kind(lib, "Tap")}
    assert len(taps) >= 75
    for name in ("M1.6x0.35", "M20x1.5", "M30x3.5", "#0-80 UNF", '1"-8 UNC', '1"-12 UNF', '1/4"-18 NPT (taper)'):
        assert name in taps, name
    assert taps["M20x1.5"]["tap_drill"] == 18.5 and abs(TL.minor_diameter(taps["M20x1.5"]) - 18.376) < 1e-3
    for t in taps.values():
        assert t["tap_drill"] < t["diameter"], t["thread"]
        assert TL.validate(t) == [], t["thread"]


def test_threads_are_recognised_but_plain_holes_are_not():
    lib = TL.defaults()
    t, sure = TL.likely_thread(lib, 18.62)            # the user's modelled M20x1.5 (thread crests)
    assert t["thread"] == "M20x1.5" and sure
    t, sure = TL.likely_thread(lib, 4.2)
    assert t["thread"] == "M5x0.8" and sure
    t, sure = TL.likely_thread(lib, 0.201 * IN)
    assert t["thread"] == '1/4"-20 UNC' and sure
    hit = TL.likely_thread(lib, 9.525)                # a plain 3/8" hole: at most a hesitant guess
    assert hit is None or not hit[1]
    hit = TL.likely_thread(lib, 6.35)
    assert hit is None or not hit[1]


def test_mcmaster_drill_set_is_default_and_complete():
    from jigmaker.shop import settings
    assert settings.DEFAULTS["DrillSet"] == DR.EVERYTHING
    s = dict(DR.sizes(DR.EVERYTHING))
    assert s["#80"] == round(.0135 * IN, 3) and s['1"'] == 25.4 and s["18.5 mm"] == 18.5 and "Z" in s
    assert DR.snap(3.46, DR.EVERYTHING)[0] == "#29" and DR.snap(18.5, DR.EVERYTHING)[0] == "18.5 mm"
    assert DR.parse("#75")[1] == round(.0210 * IN, 3)


def test_readable_part_names():
    assert U.readable_name(r"\X\C7\X\B9\X\B9\X\DC\X\D7\X\F9") == "\u67aa\u7ba1\u5ea7"
    assert U.readable_name("Body") == "Body"
    assert U.readable_name(r"Part \X\E9") == "Part \u00e9"


def test_part_shape_includes_the_containers_placement():
    import types
    from jigmaker.doc import props as P

    class Shape(object):                   # just what part_shape touches
        def __init__(self, pl):
            self.Placement = pl

        def copy(self):
            return Shape(self.Placement)
    class Pl(object):                      # a translation-only placement
        def __init__(self, x):
            self.x = x
            self.Base = types.SimpleNamespace(x=x, Length=abs(x))
            self.Rotation = types.SimpleNamespace(Angle=0.0)

        def multiply(self, o):
            return Pl(self.x + o.x)

        def inverse(self):
            return Pl(-self.x)
    own, glob = Pl(1.0), Pl(101.0)
    b = Shape(own)
    s = P.part_shape(types.SimpleNamespace(Shape=b, Placement=own, getGlobalPlacement=lambda: glob))
    assert s is not b and abs(s.Placement.Base.x - 101) < 1e-9
    assert P.part_shape(types.SimpleNamespace(Shape=b, Placement=own, getGlobalPlacement=lambda: own)) is b
    assert P.part_shape(types.SimpleNamespace(Shape=b)) is b        # no getGlobalPlacement: as it is


def test_bushings_link_to_mcmaster_by_bore():
    """Every steel bushing names the McMaster-Carr family, the bore / OD / length to pick, and links to McMaster's
    listing of that bore (their own filter: inch 0.2500" -> id~0-25, metric 6.05 mm -> id~6-05-mm)."""
    m = BU.choose(6.05, "")
    assert m.mcmaster_url() == "https://www.mcmaster.com/products/bearings/id~6-05-mm/"
    assert "Metric Press-Fit" in m.mcmaster_pick() and "12 mm OD" in m.mcmaster_pick()
    assert m.mcmaster_catalog().endswith("/metric-drill-bushings/")
    i = BU.choose(6.35, 'End mill 1/4"')
    assert i.mcmaster_url() == "https://www.mcmaster.com/products/drill-bushings/id~0-25/"
    assert 'type P' in i.mcmaster_pick() and '0.406" OD' in i.mcmaster_pick()
    assert BU.choose(3.4544, "#29").mcmaster_url().endswith("id~0-136/")
    assert BU.choose(25.4, 'End mill 1"').mcmaster_url() == BU.MCMASTER_INCH


def test_package_xml_is_whole_and_matches_the_readme():
    """package.xml parses, names the workbench and carries the version the README's newest 'What's new' gives (1.9.21
    was once released with it empty: FreeCAD needs it to know the workbench)."""
    import re
    import xml.dom.minidom
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = xml.dom.minidom.parse(os.path.join(root, "package.xml"))
    ver = doc.getElementsByTagName("version")[0].firstChild.data.strip()
    assert doc.getElementsByTagName("name")[0].firstChild.data.strip() == "Jig Maker"
    assert re.match(r"^\d+\.\d+\.\d+$", ver), ver
    first = re.search(r"## What's new in (\d+\.\d+\.\d+)", open(os.path.join(root, "README.md")).read())
    assert first and first.group(1) == ver, (first and first.group(1), ver)
