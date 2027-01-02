# Jig Maker 1.0 - architecture

Jig Maker turns a part into a **program** of hand-tool operations and a set of **3D-printed jigs**, the way
FreeCAD's CAM workbench turns a part into tool paths and G-code. 1.0 is a rewrite of the 0.x workbench with
the same features, organised in layers that only depend downwards:

```
gui/        commands, task panels, view providers, live picking, guide, samples      (FreeCADGui, Qt)
doc/        FeaturePython objects: Job, Stock, Operation (one class per kind), Jig    (FreeCAD documents)
plan/       advisor, auto-program, jig grouping, leftover analysis, shop steps, check (no Qt)
output/     STL export + print orientation, extras (depth stops, fit coupon), sheet  (no Qt)
jigs/       jig builders: pure functions  (stock shape, steps, params) -> JigResult   (Part only)
geom/       OCC helpers and part analysis: frames, holes, faces, features, text      (Part only)
shop/       shop knowledge: units, drills + sets, materials, tool library, stock catalog, settings
```

Rules
- `shop` and `geom` never import FreeCAD document objects; `jigs` never touch a document. Everything below
  `doc` can be tested on plain shapes.
- Every jig builder returns a `JigResult(shape, warnings, notes, names)` - one shape type, one way
  to report problems.
- Every operation kind is one `doc.operations` class with a small, declared surface:
  `KIND`, `FAMILIES`, `TOOL_KINDS`, `FIELDS`, `make_steps(view, family)` (guide steps) or
  `template(obj, stock, params)` (a `jigs` builder call), `removed()` (material it takes off) and `describe()`.
- Units are mm internally. `shop.units` formats for the sheet (mm or inch) in one place.
- Nothing is programmed or generated without the user asking (no automatic jigs, nothing pops up on start).
- Drill-press turning is not part of Jig Maker.

Data flow
```
Job.Model + Job.Stock --(user / Add suggested)--> Operations (ordered)
Operations --plan.jigsets.generate()--> one Jig per (family, side[, op]) --jigs.*--> printable shapes
Job --output.post--> STL per piece (oriented by output.printing) + extras + HTML setup sheet with shop steps
```

Saved 0.x files are not compatible with 1.0 (new object types).

Error codes (1.1): `jigmaker/errors.py` holds the catalog. Problems are coded by matching their text (first
match wins), so messages can stay where they are written; `plan.check` tags every error / warning, `log.record`
and `doc.props` add a crash code `JM-Xnnnn` (CRC of the exception type + innermost jigmaker function). Add a
catalog entry when you add a new warning; the robustness sweep fails on a fallback code (JM-E900 / JM-W900),
and a unit test checks the README table lists every code.

GUI (1.2): `gui/fields.py` gives every setting a plain-English label, unit and 'Auto' / 'None' text for 0 (from the
tooltip's "(0 = ...)"); `panels.Section` folds; `panels.JIG_SECTIONS` holds (title, settings, when, open) - a test
checks every jig setting is in one. `plan/status.py` works out the job dashboard's steps (no GUI, tested);
`panels.JobPanel` shows them. `viewproviders` badge an icon when the object has warnings. `common.status()` puts
"Next:" hints in the status bar.

1.3: panels are lists of FreeCAD task boxes (`panels.task_box`, `_Panel.box` / `.section`; `self.form` is a list);
`quantity_box` uses `Gui::QuantitySpinBox` via `Gui.UiLoader` when FreeCAD is there (plain spin boxes for
settings where 0 means Auto, and outside FreeCAD); `flag()` turns Qt enums into ints on Qt 5 and 6;
`getStandardButtons` = OK | Apply | Cancel, `clicked(Apply)` -> `apply()`. `output/picture.py` draws shaded SVG
pictures from `shape.tessellate`; `shop/fit.py` turns the coupon result into settings; `doc/simulation.simulate(job,
upto)` + `Simulation.UpTo` for stepping.

1.4: `doc.props.part_shape(model)` is the ONLY way to read the part's shape (adds the containers' placement - a
part inside a moved App::Part / Link); `lock_placement` hides Placement on generated objects. Tap `SameSetup`:
drill + TAP steps in the "drill" family with `bush_od` (guide hole sized for the tap; `jigs.guide.coaxial` keeps
them one guide hole on one jig); `output.post.bushing_shape` makes the drop-in bushing. `shop.tools`:
full METRIC_TAPS / INCH_TAPS, `minor_diameter`, `thread_candidates`, `likely_thread` (sure = common thread at its
tap drill -0.05/+0.15). `shop.drills.EVERYTHING` default set. `plan.advisor`: `size_sides` / `_size_plan` (groups
"size" = saw >= 3 mm, "size-file" = filing guides, unticked), threads ticked when sure. `gui.commands`:
OPS_TOOLBAR (Cut / Drill / Tap / MoreOps drop-down), PROGRAM_MORE in menu + context menu; Auto-program = the
default-ticked suggestions. `shop.units.readable_name` decodes ISO 10303 \\X\\hh escapes.

1.5 (the job in stages): `plan/shopsteps.stages(job)` -> [(stage, lines)] in program order (Buy, Print, Cut to
length, Cut to size, Shape, Drill and tap, Mill, Finish and check; `stage_of(jig)`); `steps()` flattens it.
`plan/shopping.shopping(job)` reads the jigs' guide steps into the Buy list (drills, taps, cutters, end mills,
steel bushings counted per guide hole, collars, hand tools) - the sheet's Buy tables use the same object.
`output/sheet.html_sheet` is laid out by stage, each jig with "Locates on / Hold it" (`_locates`).
Steel bushings: `shop/bushings.py` (DIN 179 / ANSI P catalogs, `choose(bore, tool name, length)` - inch names
get ANSI). `jigs.guide.assign_bushings(steps, p)` sets `step.steel` (jig `Bushings` = steel, or any step of the
"mill" family; coaxial steps take the bigger bushing) and is called from `doc.jig.guide_steps`, so every
consumer sees it; `bore_radius()` = OD - press fit; bores get a `LEDGE` under the bushing, and the guide is at
least bushing length + ledge. `step.guide_name` = the tool that sizes a shared guide (tap thread / end mill).
`doc.operations.MillBushing` ("mill" family, kinds DRILL (pre-drill with `bush_od` = shank) + MILL),
`Operation.drills_itself(obj, hole)` narrows what a DrillFirst op takes from the Drill op; `Hole.flat_bottom`
(blind, no drill-point cone). `output.post`: drop-in `sleeve` STLs sized for the steel bore, `depth_spacer`,
`press_coupon`; `guide_length` samples the wall beside the hole. Cut to length = the old Cut-off (KIND kept for
saved files, `LABEL` used for new ones): `jigs.cutoff.end_slots` - inner wall = finished end, width = allowance
+ kerf. `plan.advisor`: `bar_axis`, `length_ends` (the length jig takes both bar ends out of `_size_plan`),
`rip_cuts` / `rip_advice` (JM-W324), `mill_holes`; `shop_order` puts Cut to length first. `doc.job.default_stock`
tries both catalogs (least cross-section, own units on a tie).

1.6 (jigs that can't shift): `plan.advisor.shop_order` = cut to length / size → holes (Drill, Ream, Tap, Punch,
Countersink, Counterbore) → Mill → shaping → sander, so shaping templates pin into holes. `doc.jig.peg_candidates`
returns `_SizedHole`s at the size drilled SO FAR (pilot before reaming), skips tapped holes, marks `reamed`
(preferred by `pegs`). Default `PegStyle` = loose pins; `jigs.outline._template_pegs` lets a loose pin reach 40 mm
down (a lower floor). `doc.jig.build_template` warns on a one-pin profile / filing template (JM-W410);
`plan.check.waste_contact` samples where a template touches the stock and how much is on its own ops' removal
(JM-W411, families in `SITS_ON_CUT`). `jigs.guide._hollow` hollows grown thick-plate caps on box stock (SKIN /
RIB / pads round bores and pin holes). `Drill.make_steps` stops a flat-bottom hole's point at the floor.
`jigs.outline.straightedge_template` keeps only pieces over waste. `gui.samples.every_operation` + workflow
`every_operation` (all 16 kinds; asserts two pins, pins in reamed holes, hollowing).

1.6.2 (break-it pass): `tests/break_ops.py` - 69 adversarial cases over all 16 operations with invariants (no
crash, no cut into the part beyond a 0.03 mm skin, jigs valid / not overlapping / not floating off the stock,
closed STLs, every warning coded, `expect` / `need_jigs` per case). Fixes: `jigs.chain.chain_outline` ring check
for clearing holes beside islands + points stop at blind floors; `jigs.outline.removal(..., tool_r)` with
`reach_limit` / grown-keeper sweep (round bit can't reach narrow gaps / sharp inside corners; `_unreached` →
JM-W418) used by DremelProfile / DremelPocket; Ream pilot point + reamer lead body (`steps.step_body` REAM);
`Operation.nothing_reason` (JM-W413; ChainDrill / MillBushing override); tiles no longer translated 6 mm
(`guide.build_one`); `pocket.pocket_regions` names the side to set (`geom.base.side_name`, JM-W419); Punch removal
point stops at floors; codes JM-W414..W417.

1.6.3 (push-home): `guide.datum_shift()` moves a Sleeve / Cap cavity so the stock, pushed into the end stop /
notched corner (and down on a sleeve's floor) as the sheet says, sits at its modelled position: the datum walls
touch it and all the clearance is on the far sides. Only rectangular stock moves sideways (a round or angle stock
has no corner to push into; a sleeve still moves to its end stop); clamshells and pinned jigs don't move, and a Cap
doesn't move up or down (its bores start at the clearance gap above the stock). `workflows.pushed_home()` checks it
by nudging the stock 0.1 mm each way. `cutoff.how_to()` gives the per-end saw / file plan from `end_slots()`, used
by the program line, the jig note and the shop step, so they match the slots.

1.7 (blocks + steps view): `jigs/flushblock.py` builds flush-cut blocks: sockets cut down from one top face, each
bottoming the part at its floor, pushed into the -X/-Y corner (notch, corner reliefs), with a printed spacer
(`spacer_for`, layer multiple), stop posts for partial cuts, windows in deep sockets, a push-out hole. Block frame =
`frame_for(n, D)`: cut normal (into the waste) up, saw side +X. `cutoff.length_block` (two sockets, socket 1 deeper
by half the extra; falls back to `cutoff_sleeve` past `MAX_BLOCK`) and `saw.saw_blocks` (one block per planned cut;
None -> `saw_fences`). Builders may return per-piece bench frames (`JigResult.bench`), stored as
`Jig.BenchFrames` (text placements). `output/steps.py`: `steps(job)` numbers jigs and saw blocks, `scene()` draws a
step in its bench frame (jig, part at that stage, removal in red, blade, spacer), `layout()` / `build_view()` /
`instructions()`; used by `picture.step_picture`, the setup sheet (strip + per-jig pictures) and
`gui/stepsview.StepsPanel` (command JM_JigSteps). `printing.wall_thickness` ignores flat skins >= 0.4 mm thin only
in Z (spacer plates). Tests: `workflows.blocks_ok()`, `test_panels.test_jig_steps_panel_numbers_and_steps_through`.

1.7.1 (real job attacked): `tests/break_body.py` - the user's Body and 29 variations through break_ops' chain, a
frame-free push-home check and `shop_sim()`: the blank processed with the jigs' own geometry (block top via
`steps._top_z`, posts = block material above the top, spacer thickness, socket 2 floor found by slicing), saw =
0.65 kerf from top-0.15 to the posts, freed pieces dropped, file = stubs <= spacer+0.6 above the top removed,
taller material shields its footprint (safe edge). `holes.shape_key` includes a hash of every face's area and
centre (moving a hole left stale caches - `_HOLE_CACHE`, `_PLAN_CACHE`, `_INSIDE_CACHE`, `work_stock`).
`saw._saw_plan` tests the blade path against the real part (holes open); `saw_removal` tests freeing against it.
`saw.waste_faces` / `unfreed`; `SawCut.faces(v)` (picked or automatic). `holes.edge_wall` (slices square to the
hole) -> JM-W425 in `Operation.run` for Drill.

1.8 (all plastic + export): `saw._saw_plan` returns (saw cuts, warnings, filed); `saw.file_plan` = faces under
`FILE_UNDER` (2 mm) of waste -> file-only blocks in `saw_blocks` (top = finished face, no spacer, posts on the line
as the file's fence when partial); saw cuts shallower than that are dropped when a file face exists; `saw_removal`
counts filed faces as cut planes. `filing.floor_file_guide`: cradle rails at the floor height, no pins.
`outline.profile_template(filing=True)`: openings for inside cut-outs, no strip slots. `jig.PEG_STYLES` default
"Printed pegs". Advisor: to-size always SawCut (labelled Saw / File to size). `post.post_process` writes
<folder>/<base>/{sheet, README.txt, STL/} and <folder>/<base>.zip; returned files are relative to folder.
`output/readme.py` + `shop/prices.py` (estimates; README only). GUI export defaults to ~/Downloads.

1.8.1 (threads): `plan/threads.py` reads PartDesign::Hole features with Threaded (ThreadType / ThreadSize ->
library tap via `feature_tap`), matches geometric holes inside the feature's AddSubShape (raw or with the body's
Placement) at the tap drill / minor / major size -> `modelled_threads()` {hole key: (tap, feature)}.
`advisor.tap_ream(modelled=)` taps those for sure; countersunk holes pass when `thread_chamfer()` (every csink
<= 1.35 x major + 0.5). `csink_sides()` -> one Countersink op per side. Auto drill ops left empty by a tap
("nothing left to drill here") are removed. Workflow `threads_detected`.

1.9 (walk-through, measured threads): `advisor.questions(job)` -> [dict(key, title, text, options [(value, label,
help)], default, faces, extra)] in shop order: "cutoff", "size:<side>" / "feature:step|pocket:<side>" (saw_file /
saw / file / skip), "hole:<side>:<d>:<key>" (drill / tap:<tool> / ream / skip; extra.thread, extra.taps), "mill:...",
"flats", "outline". `add_suggested(job, answers=)` derives the groups from the answers, sets SawCut.Finish
(`FINISH_OF`), adds Tap / Ream ops per hole answer and `_drop_from_drills` (skips + tapped). `summary()` for the last
page. GUI `gui/autowizard.py` (task panel; `section_pixmap` draws the measured section). `jigs/saw.py`: `finish=`
on saw_plan / file_plan / saw_removal / saw_blocks (cache key includes it): Saw only -> spacer 0, top = plane +
SAW_SET; File only -> every open face filed, faces sharing a step's waste dropped but the thinnest; outer (to-size)
faces prefer a through cut. `geom/threadsec.py`: non-round faces clustered by bbox, axis by circle fit (X / Y / Z),
the section cut through the faces' mesh (OCC's plane section of helical faces takes seconds), pitch from mid-radius
crossings, major / minor as medians of per-pitch peaks; `holes._add_threads` puts `h.thread` on the coaxial bore or
makes a hole at the minor diameter. `threads.match_measured` / `measured_threads` -> modelled taps. `Tap.removed`
adds the thread grooves (major cylinder minus the model). `holes.shape_key` hashes face corners (no areas).
Tests: `tests/threadmodel.py` builds real helical threads (two turns per boolean, Frenet sweep - OCC trips on long
or fine-pitch sweeps); workflows `step_modelled_threads`, `walkthrough_answers`; break_body Finish cases; panel tests
`auto_program_*`.

1.9.1: `gui/threadpic.section_pixmap` (moved out of autowizard; used by both). `OperationPanel._thread_box` for ops
whose TOOL_KINDS include Tap when any hole has `h.thread`: `_thread_hole` (current row > first ticked > first),
`_show_thread` (THR.describe_measured + THR.fit_text), `_match_thread`. `threads.fit(tap, th)` / `fit_text`.
`program.thread_tap(job, direction)`: `program.add` of a Tap with no tool takes the tap most modelled threads on
that side match (before `last_tool`).

1.9.4 (audit): `drills.tap_drill` (60-83 % thread rule, NPT exact), `thread_percent`; `operations.thread_reach` (tap a
modelled thread only as deep as it goes), `face_point` / `face_gap` (countersink / counterbore depths from the part's
face; a countersink too deep under waste -> `Countersink._late` -> hand step, removal cone at the face, JM-W433),
`tapped_holes` (burr note), `ream_drill` / `REAM_STOCK` (0.1-0.4 mm), Ream / Counterbore warnings (W434-W436),
Tap engagement warning (W432). `Tap.removed`: drill outside the tapped zones, inside them the part as modelled
(modelled thread: `threadsec.zone` exactly - a zone over the whole tap depth made OCC's model-minus-simulation
boolean fail silently; plain: the hole up to the major, the zone run past both stock faces when through).
`holes._merge_coaxial` (a thread over part of a bore no longer splits it). `steps.pick_drill`: Nearest never more
than 0.1 under - next larger up to 0.4 over. `threads` PITCH_TOL 4 %, major 0.15 mm. `advisor._drop_from` drops
skipped holes from Countersink / Counterbore / Mill ops. README bar count: (buy - 3) // (L + 1.5). break_ops:
`audit_*` cases, `overcut_ok` flag.

1.9.5 (bug hunt): `holes._add_threads` picks the bore by axial overlap and nearest minor size; `_threaded_steps`
drops "counterbores" that are a threaded bore (another hole's, or the hole's own thread in its wide step);
`thread_side_vector` (measured at the bore, past counterbores / countersinks) -> `advisor.tap_side` for modelled
threads (tap_ream, the walk-through's hole groups and answers); tap_ream lets modelled threads under a counterbore
through. Tap JM-W437 (`TAP_REACH` 3 x D), Countersink JM-W438 (angle off by > 2°). break_ops `bug_*` cases,
panel tests for an empty walk-through and a Tap with no tool.

1.9.6 (full workflow run): `Hole.reach_lo/reach_hi` (`holes._reachable`: straight on out along the axis must be
clear of the part) - `entries()` use them; `Hole.far_reachable(d)`; `hole_step` drills a through hole whose far end
breaks into a cavity just through (depth + point + 0.5), not on through the stock. `saw._through_first` key for both
saw and file-only candidates. `advisor._all_late` (rank 3.5: after shaping) and a second `shop_order` after a
recompute in `add_suggested` when a Countersink was made. `post.coupon_sizes` (<= 4 sizes up to 13 mm),
`COUPON_THICK` 6. `Operation.holes` / `select` cached on the View (`v._holes`, `v._selected`).

1.9.7 (home-shop pass): `Ream.SameSetup` (drill + ream steps share `STEP.shared_guide`; post exports a REAM
sleeve). `settings.print_grams` (walls `PrintWalls` + `PrintInfill`), `settings.slicer_note` (README, sheet).
`shop_order(round_bar=True)` ranks a round bar's SawCut/FileGuide 0.5/0.6 (before holes); `features.flats` skips the
end face (a wall must look back along the flat). `geom.base.analytic`: when a grown stock has spline / offset faces,
guide cavities are the 2D-offset slices raised by the clearance (`lift`), not the grown solid; `resolve_style` Auto
-> Clamshell for stock with no flat base. `filing._open` tests the open sides at the floor's height.
`operations._filed_later` quiets JM-W423 for floors a later FileGuide takes. `features.outline_file_only`
(`FILE_ONLY_MM3`) -> `pl["outline_file"]` skips Dremel / Straightedge. Slot ends (`Hole.open_side`) asked as slot
ends; `chain.centre_line` for narrow straight slots; `operations._in_drilled` drops chain holes inside earlier drilled
holes. `sander.sanded_away` (SanderRadius.removed), plates merged per (R, pin); `advisor.sand_only` -> walk-through
"sand" answer. `tests/threadmodel` falls back to FreeCAD's own `makeHelix` / `makePipeShell` without OCP.

1.9.8: `shop/bushings.Bushing.mcmaster_pick / mcmaster_url / mcmaster_catalog` (inch: /products/drill-bushings/id~0-XXXX/,
metric: /products/bearings/id~X-YY-mm/, the family page as the fallback) - used by `output/readme.py` and the
sheet's bushing table.

1.9.9 (milling pass): `guide._hollow(pegs=)` keeps a pad over printed pegs; a peg that adds a solid is left off
(JM-W439). `jig.pegs` gives each peg `skip` (an entry-side counterbore's depth) and the peg reaches skip + L.
`shopsteps.MILL_SET_DEPTH / MILL_HOW / MILL_ALIGN_*` (also the sheet's spacer note). `tools` end mills carry
`max_depth` (flutes) + `length`; `tools.end_mill_size / end_mill_reach` (DIN 844 K / inch regular tables).
`MillBushing.reach` -> JM-W440 / JM-W441 (`COLLAR_WIDTH`, `CHUCK_GRIP`, the jig's BushingLength);
`DRILL_OUT_LEAVE`; counterbores drilled out when `_drilled_before` is false; `under_waste` (raw stock) ->
`advisor._mill_late` rank 3.5; `advisor._mill_over_tap` rank 1.15 (else 2); Tap's JM-W437 subtracts an entry
counterbore made earlier (`_cbored_before`, `_entry_cbore`); counterbore choice needs a fitting pilot;
`MillBushing.nothing_reason` names the side with a match. `readme.COLLARS_URL`.

1.9.10 (bench simulation pass): `guide.datum_fill` / `apply_fill` - for non-box stock (and along the pins' axis
when pinned) the cavity runs on by the clearance on the far side, then is filled in beyond the stock's extreme on
the datum side (Sleeve: datum Y side + floor; Cap: datum X / Y). `guide.round_axis` / `key_pin` -> a "key pin: ..."
line in `PegInfo` (shown on the sheet as a Key pin tip and in the shop steps; not a locating peg). `ROOF_SAG` 0.3
under a sleeve roof wider than `ROOF_BRIDGE` 20. `printing.CEIL_BRIDGE` 45: flat ceilings 20-45 mm are bridges
(`support_report()["bridge"]`), scored after sag, so big guide holes print upright. `outline._tie_pads` ring +
straps + datum lips for straightedge templates. `operations._guided_after`: a Punch step whose hole a later Drill /
Tap / Ream takes says so and isn't in `Punch.removed`. Tests: `workflows.pushed_home` in the jig's own frame for
any drill guide; `key_pin_and_pushed`, `straightedge_located`. `filing.floor_file_guide` seats the bar with
`apply_fill` (floor + end stop). `outline._side_lips` for unpegged profile templates (sides the waste never
touches). A non-box Cap whose shell splits falls back to a box body (same bbox, `DatumEdgesOnly` walls cut).
Only pegs whose ray meets a piece's body count for `datum_shift` / `datum_fill`.


1.9.11 (real FreeCAD 26.3 diagnostic): the OCC stand-in (`tests/occ_shim`) now behaves like real FreeCAD where it
used to be kinder - `Shape.BoundBox` is OCC's quick box (loose around spline / helical faces and edges;
`optimalBoundingBox()` gives the exact one), and `Document.recompute()` only runs TOUCHED objects and what links to
them (setting a property, a new object, or a Shape set from outside touches; a Shape set inside execute doesn't).
`geom/bbox.tight()` is the exact box for decisions about sizes and cuts (stock, frames, saw lines, spacers); the hole
finder and the print checks keep the quick box (walking faces / edges for the check is slow on big chain-drilled
shapes). Operations read each other without links, so `operations.touch_siblings()` runs from `Operation.onChanged`
(not during execute, nor on restore), from `program.add` / `remove`, and from the Job's `Group` change. Tile joints
(`guide.split_for_bed`) keep `WALL_GAP` (2 mm) from flat walls across them. Tests: `workflows.pd_body()` builds a real
PartDesign Pad / Pocket / Hole body when `REAL_FREECAD`; `test_threads` imports FreeCAD before Part (a bare Part
import segfaults real FreeCAD).

1.9.12 (real FreeCAD GUI pass): panels start with `_Panel._begin(obj)` - FreeCAD calls a task panel's own `open()`
with no arguments. `OperationPanel` sets `hole_list` / `face_list` / `thread_pic` before `_fill_tools`;
`program.tool_for_holes(job, cls, keys)` (tap by tap drill, reamer / end mill by size) is used by `program.add`
(holes given, no tool) and by the panel while the tool is Jig Maker's pick (`program.AUTO_TOOL`; `set_tool(...,
remember=False)` for guesses; OK makes it yours). `panels.NEW_OPS`: the toolbar marks a new op; Cancel on its first
panel removes it (deferred with a 0 ms timer). `geom.base.edge_pts` skips degenerate edges (real FreeCAD raises on
them; the stand-in now does too). `check.guide_status`: one `distToShape` from the axis line per piece; tile
offsets only on tiled jigs. Tests: break_ops `run_check_job_finds_plastic_in_a_drill_path`; test_panels: every op
panel from the toolbar, tool follows picks, guesses not remembered, Cancel removes a new op, no `open` attribute.

1.9.13 (a PartDesign part that needs every operation, real FreeCAD GUI): `operations.readers(job, cls)` - who
reads an op of kind cls other than through PriorOps (hole ops each other + the chain drill; saw cut <- filing
guide; blank template <- cut-off); `touch_siblings` marks only those, except a real change of Active / Direction
(`onBeforeChange` keeps the old value) or a reorder; the Job's Group change marks readers of added / deleted
kinds. `panels.write` sets only changed fields. `holes`: countersink angle = 2 * |SemiAngle|.
`features.slice_level`: outlines are sliced mid-band between flat-face heights (fullest band), not at half the
thickness. `outline.straightedge_template`: CoverDepth + `_step_down`; `_tie_pads` uses `geom.base.checked_fuse`
(a union can't be smaller than a piece), keeps a tie only if it is one solid holding every pad, `clean()` takes
the cut against the stock only if it removed just the overlap; `_valid_pads` rebuilds an invalid lip-less pad
from its section. `ChainDrill`: `_skip_small_waste` (round the outline, no holes in waste <= FILE_ONLY_MM3).
`section_faces` checks for open wires first. Tests: workflows `wf_pd_bracket` (real PartDesign in FreeCAD, else
tests/data/pd_bracket.brep), break_ops `run_incremental_recompute_matches_a_full_one` (INC_ONLY / INC_HOLES to
run it in slices) and `run_countersink_drawn_narrowing_down_reads_90`.

1.9.14 (parts from other CAD programs, STEP): `holes.fill_holes` plugs a hole with a modelled internal thread out
to the thread's major diameter + 0.02 (the grooves were left in the blank, so `outline.regions` slices and
`leftover.parts` booleans waded through ~200 spline faces: 6 min -> 70 s on the STEP test). `holes.thread_side_vector`
returns None when the thread reaches both open ends within `THREAD_END_TIE` (0.1 mm) - `advisor.tap_side` then
takes the drilling side (it went by the hole axis's sign: a Y-up file tapped its through M8 from the bottom).
`leftover._on_edges`: waste on two outer faces counts as edge work ("corner", filed) when it lies wholly within
`EDGE_SKIN` (6 mm) of two of the part box's faces at once - three boxes, each shrunk by EDGE_SKIN across two axes,
hold under 2 % of it (chamfers all round joined the rounded corners into one ring the size of the part: JM-W204);
no decision when the part is under 2 x EDGE_SKIN across two ways (a thin round bar's turned-down length stays
"inner" -> the lathe advice). `advisor.job_plan` recomputes a Stock that is still empty or touched (a job made from
a script: real FreeCAD hadn't built it, so the cut to length went missing). Tests: workflows `wf_step_clamp`
(tests/step_part.py builds the part, tests/data/step_clamp.step; `feature(..., as_is=True)` keeps the split faces
- the helper's removeSplitter merged them, and fails on this shape in real FreeCAD); the overcut check also accepts
a skin under 0.05 mm (a 3/8" end mill for a 9.5 counterbore); break_ops `run_suggestions_right_after_a_new_job_
from_a_script`, `run_through_thread_tapped_from_the_drilling_side`, `run_edge_chamfers_round_rounded_corners_are_
file_work` (all fail on 1.9.13). Stand-in: `Shape.rotate`, `Shape.makeChamfer`, `DocumentObject.State`.

1.9.15 (inches, real FreeCAD GUI with FreeCAD's unit schema in inches and a fresh profile): `settings.get_all`
returns `freecad_units()` for Units while the setting is empty (FreeCAD's own UserString for 25.4 mm shows in /
" / ft). `units.localize` puts the inch size first - `'0.059" (1.5 mm)'` - converts "Ø5.5 mm" (Ø isn't a letter
to the pattern now), a bracketed "(12.0 mm)" -> `(0.472", 12.0 mm)` and ranges "0.1-0.2 mm", and leaves a length
already written both ways alone (idempotent). `jig._in_job_units` localizes a jig's Notes / PegInfo / Warnings in
an inch job; `Hole.label(units)` (simulation's MissingHoles, threads notes, the panels' hole lists);
`advisor.tap_ream` writes its sizes in the job's units; the sheet's `_locates` lines are localized.
`program.made_by_you(job)` = holes your own Drill / Tap / Ream / MillBushing / Punch make;
`program.auto_program(job, skip=)`; `add_suggested` drills every other hole (it skipped drilling altogether when
you had a Drill of your own). Tests: break_ops `run_your_own_drill_keeps_the_other_holes_suggested`,
`run_inch_job_says_it_in_inches` (both fail on 1.9.14); test_unit localize cases. GUI driver scenario `inch`
(private).

1.9.16 (the PartDesign Hole matrix, tests/hole_matrix.py: 55 cases under the real FreeCAD 26.3, 52 pass, counterdrill
/ tapered / blind-square-to-a-slope known). `threads`: TAPPED_KINDS / HAND_ONLY - left-hand, BSP / BSW / BSF and
ISOTyre declined with a note (`thread_features` returns the declined keys); NPT by name; `_inch_size`; `_tool_shapes`
carries the feature's Placement; `_pattern_cuts` taps Polar / Linear / Mirrored / MultiTransform copies. `advisor`:
CBORE_OVER / `_end_mill_over`, `_my_drills`, `round_stock`; `tap_ream` gets drill_set / my_drills / declined and names
the set's tap drill (else "not in your set"); angled taps along the hole's axis. `holes.metal_spans(shape, h, r)` -
four rays at r + 0.3, spans merged, `_walls_cover` fast path - so `fill_holes` plugs each wall, not the channel
between (U-channel cross hole: E-shaped guide, no false JM-W425); thread plugs r = major/2 + max(0.02, pitch/3) and
run through the hole's countersinks (modelled threads run ~1 mm up the cone); CONE_OVER 0.03. `tools.METRIC_END_MILLS`
2-20, 22, 24, 25. `saw._plane_span`: a sloped face's cut starts where its plane leaves the stock (V-notch depth);
`faces.slant_name`. `leftover`: every HOLE_FAMILIES feature is a cutter; `_cut_all` sequential recheck skipped past
SEQ_CUT_MAX cutters; `parts()` memoized on `_state(job)` (stock, model and active ops' shapes). `base.offset2d`:
orientation-safe makeOffset2D. `units._MM` converts a leading minus. Stand-in: `_discretize` passes theNbPoints /
theAbscissa by keyword (OCP 8 lists the float overload first: a bare 36 meant 36 mm spacing, round-bar spans read 0).
Tests: workflows `lowes_bracket`, `channel_cross_hole`; break_ops `run_v_notch_in_an_existing_bar_saw_depth` (both
fail on 1.9.15).

1.9.17 (modifying a part you have - tests/rework.py, 35 before/after cases through the whole break_ops chain plus
rework checks; tests/rework_pd.py, 7 real-PartDesign cases; GUI driver scenario `rework`, private). `advisor.job_plan`
plans an Existing solid against its Source (`features.plan(rework=True)`): `prismatic_features` with the before as
stock finds only steps / pockets whose waste is in it; `rework_outline` compares the outline with the before's
(trimmed to the after's box - what's past it is sawn to size: `_size_plan` / `size_sides` now run for a rework with a
before, `_has_before`); `new_faces` (faces with the before's metal just outside them - unchanged faces skipped by
area + centre, trimmed ones by their plane) sorted by `rework_faces` into slopes / straight outline / curved: straight
and sloped new faces get a Saw cut (no straightedge tool), with a walk-through question `feature:slopes`. Holes the
before has are dropped from the plan unless `_still_to_make` (drilled out - `holes.still_to_drill` probes a ring near
the wall once the axis is open; `_steps_to_make` - a countersink / counterbore the before hasn't) or
`threads.rework_threads` (a Hole feature Threaded in the after and not in the before Body; with a plain copy as the
before, Check job's JM-W209). `holes._outer_entry`: an existing hole is entered at its outermost step's end.
`stock.MISFIT` / `misfit` (JM-E115; Add suggested adds nothing), `check._same_as_before` (JM-W208),
`stock.source_candidate` / `guess_source` (the Stock panel's list and its pick). `jig.jig_stock` fills an Existing
solid's modelled-thread holes (`_threads_filled`). Saw blocks for a tilted part: `flushblock.projected_footprint`
(flat faces dropped straight down + merged, `_merge_touching`, `_drop_collinear`), up to the block's top
(`top_extra`); `saw._footprint` fills round holes for the socket; `footprint` drops sliver faces; `base.offset2d`
takes a one-face compound. Speed: `advisor._PLAN_CACHE` (key: volume / area / faces / centre - not the quick
BoundBox, which wobbles), `holes._STILL`, `stock._sticks_out` cache + `_inside_by_faces` for a rework. Advisor:
`_straightedge_tool` (a suggested Straightedge cut had no tool). Tests: break_ops V-notch case reads block notes.

1.9.18 (Manufacture / Modify modes). `Job.Mode` ("Manufacture" / "Modify"); `job.make(model, doc, mode, changes)`,
`job.set_changes` / `unpick`, `job.Preview` (ROLE "preview", "What comes off" = Stock.Shape minus the part, red,
click-through `VPPreview`); `api.modify_job`. Stock type `PICKED` ("Part - picked changes", in REWORK,
`MODIFY_TYPES` / `MANUFACTURE_TYPES` for the panel): `Stock.ChangedFaces` = face fingerprints
(`geom/changes.face_sig`: name|kind|area|centre|normal; `resolve` by name, else by shape, else - not planes - by
kind + centre, any size); `_picked_before` = `changes.before` (OCC defeaturing - `Shape.defeaturing`, added to the
stand-in - checked to hold the finished part and to put metal back, else `BeforeError`; holes alone fall back to
`fill_holes`), cached with its message. `changes.expand_pick`: a hole's wall -> `hole_faces_all` (walls + cones +
counterbore floors - the hole finder keeps those apart), a cone on a hole -> itself, a counterbore wall -> it + its
floor, else growth across `concave` edges (<= 40 faces). `changes.features` / `describe` for the panel and CutList.
StockPanel: Start-from list by mode, "What you changed" box (`_pick_change` toggles, `_drop_change`, live preview
recompute); `live_enabled` by stock type (isVisibleTo(list) raised); the selection observer unwatches itself when the
panel's widgets are gone. Commands: JM_CreateJob = "New manufacture job", JM_CreateModifyJob = "New modify job"
(faces clicked come with it; opens the Stock panel); `MANUFACTURE_ONLY` left out of More operations in a Modify job;
`Cmd.Activated(*_)` (a drop-down command gets the item index). Stock-is-the-part checks (operations, check) skip
PICKED. `Stock.JigsMadeFor` / `shape_tag` set by `jigsets.generate` -> JM-W210; JM-E116 / E117 / E118. Shop steps: fit
check for rework jobs. Advisor: "Compared with your part as it is now" header, "new hole(s)". Tests: rework.py
`modify_*` (12), rework_pd.py `pd_modify_*` (3), test_panels Modify cases, GUI driver scenario `modify` (private).

1.9.19 (every operation in Modify). `Stock.LongerNow` ('side|mm'; `changes.parse_extra` / `extended` - the before's
flat end faces on that side extruded on, fused; `extra_words`), applied after the picks in `stock._picked_before`
(cache key has them); `job.set_longer`, `api.modify_job(longer=)`; StockPanel "Longer now at the ... by ... Set" row
(`length_input` / `length_value`: FreeCAD's QuantitySpinBox, else mm), rows `extra:<side>` in the change list.
`advisor._has_before` counts LongerNow. More operations lists every op again (MANUFACTURE_ONLY gone); Blank template
allowed on Existing solid / PICKED; Cutoff's no-extra message points to Longer now for a rework. `changes.hole_faces_all`
takes a flat bottom (a plane whose every edge is on the hole). `Operation._select`: a hand-picked hole a Tap / Ream
drills itself (`claimed_holes`) is left out of a Drill - JM-W442. `holes.shape_key` hashes faces in order (results
name faces; sorted, two numberings of one solid shared a cache entry). Tests: rework.py `modify_op_*` (16) +
`modify_longer_now_suggested`; test_panels `test_modify_stock_panel_longer_now`; GUI driver `modify_allops` (private). `changes` checks surface kinds by name (`_kind`) and finds
an end with the tight box.

1.9.20 (a workshop day of modifying parts). `changes.extra_words` -> "N mm extra at the <side> - to come off"; the
StockPanel row reads "Extra metal now at the ... : ... Set" (still `Stock.LongerNow`). `cutoff.block_plan(one_end=)`:
for a rework stock with one end already flush, plug 0 / one socket / stick = extra - spacer (`finished_end_text`);
`Cutoff.template/how_to/describe` pass `STK.is_rework`. `saw._freed_by` probes each waste face at a grid of points with
the normal there (`_probe_points`), not just its middle. `check._closed_up`: a Clamshell's solids moved back by
ExplodeDistance along the setup's up before `guide_status`. `base.cut_each`: a multi-solid cutting tool cut one solid
at a time (guide.py's cavity cuts) - OCC 8.0.2 left the overlap as a loose solid. Shop steps: rework prep under the
"Get ready" stage. Tests: tests/workshop.py (10 PartDesign parts, real FreeCAD only), rework.py
`shaft_flat_and_cross_hole_*` (manufacture=True skips the rework shop-step checks; steps_text).

1.9.21 (hex bits). `base.setup_frame`: for a direction off the axes, `_square_up` turns the frame about Z to the
straight-edge angle with the smallest box across the drill (cached on rotation + shape). `guide.resolve_style(...,
ops)` (jig.py passes the steps): `sleeve_end` - a part-way sleeve when the covered stretch (stop end to far hole +
SleeveMargin) never spills past the full section near that end (taken a few mm in, past an end chamfer), is >=
SLEEVE_FULL full, every entry is on that section's outline, and the section isn't round. `_section`;
`sleeve_stop_high` puts the end stop at the end nearer the holes (`_stop_hi` in `datum_shift` / `datum_fill`); the
tunnel is the union of the sections over the covered stretch only. Tests: rework.py `modify_hex_bit_hole_on_a_flat`
(own hex bit model, flat 30 deg off X).

1.9.25 (square / rectangular tube slots). `geom/tubeslot.box_tube` (axis clear of metal, all four inside walls
flat and found at half the bore, each outside side >= 30% wall, walls <= 0.3 x width, length >= 0.4 x width),
`_box_blank`, `_box_opening` (through one wall inside to outside; two walls -> corner=True, never jigged), `tube_of`;
`openings` handles both kinds; `footprint` trims ends that lean (a Groove's radial ends: the outline stops where the
inside ends, opening["leans"] -> JM-W448), openings carry "part". `jigs/chain.tube_chain_ops` rays through the stock
(or the box blank); `jigs/tubeslot.window_sleeves` builds a box sleeve (`cyl_or_box`). features.plan `box_tube` (no
prismatic features / plate axis), advisor `_opening_advice` and tube-slot group / question / suggestions for any
tube. Stock: `stock.part_hollow` ignores rays escaping through an opening; `catalog.fits(hollow=)`;
`round_bar_axis` for box tubes too; `default_stock` tries Square / Rectangular tube and a Custom Rectangular tube.
`changes.before` puts back a tube opening's own metal when defeaturing can't. Tests: tube_slots.py (59: + 22
square / rect, 3 grooves, square Modify).

1.9.24 (tube slots). `geom/tubeslot.py`: `tube_axis`, `openings` (blank tube minus part, holes taken out;
through-wall, < 300 deg round; `cut_direction` from the opening's walls, `side_of` snaps to X/Y/Z within 0.5 deg),
`footprint`, `chain_points` (`_centre_row` between drilled holes, web-clear, >= drill + 0.3 apart), `outer_radius`;
`jigs/chain.tube_chain_ops` / `tube_faces_here` (ChainDrill uses them on a tube, never the plate chain);
`jigs/tubeslot.window_sleeves` / `removal` (FileGuide on a tube: jig type file-window, pins in drilled ends or a
stop on the tube's end); features.plan `openings` (their walls aren't flats); advisor group `tubeslots` (question,
suggestions after the holes, empty chain ops dropped, shop_order ranks 3 / 3.6 on round stock); JM-W443..W447.
Stock: `job.default_stock` tries Round tube (metal area) and a Custom tube for odd sizes; `stock.round_centre` /
`round_bar_axis`; `cutoff.block_plan` axis = where the stock sticks out most; `holes`: open-sided holes need
`_reachable`. Tests: tests/tube_slots.py (33).

1.9.23 (sizes / fits / ops / angles). `changes._in_box` (holes-only befores trimmed to the finished part's box;
`_plug_holes` too); `guide.resolve_style` SMALL_FREEFORM (80 x Clearance -> Clamshell); path reliefs + 0.3 d + 0.5
past the depth; `check.guide_status` ring lift also from the entry face's slope (distToShape face normal). Tests:
shape_zoo ZOO_OP (csink / cbore / tap / ream, with the angle suite's bore and path checks), angles ANG_D / ANG_T and 4
multi-hole cases, shop_jobs reads its arguments before break_ops clears them.

1.9.22 (contour to any shape). `base.silhouette_sweep`: each step reaches the next level (reach_next; False for an
exact outer), `refine_levels` adds levels where a step would stand off > STEP_GAP (size change or centre drift), free-
form sections `flatten`ed (Douglas-Peucker `_thin_loop`, FLAT_TOL, grown FLAT_GROW; lines / circles / `_is_arc` kept),
smear= (a cap's datum room per slice, instead of apply_fill's 3D fuse - apply_fill(shifted=)), coarse= (the outside: 8
levels, COARSE_TOL), slivers dropped, `fuse_disjoint` (volume-checked, 0.01 mm overlap fallback). `cut_each`: the
pieces as one compound, then as a list, each result checked (valid, no extra solid, something removed), then one at a
time with fuzz. `guide.parting_height` (widest section), `_prismatic_x` compares shapes, `sleeve_end` cheap tests
first. `changes.before`: `_plug_holes` when defeaturing hands back no metal. `advisor.csink_sides` /
`program.countersink_for`: a countersink's side by its middle. `catalog.fits(bore=)` / `stock.part_bore`; holes
BORE_RATIO 0.7. Cap lids: closed wires only. Tests: tests/zoo_make.py + tests/data/zoo (39 BREPs) + tests/shape_zoo.py
(bench checks, MeshInside numpy point tests), tests/shop_jobs.py (19), test_unit package.xml check; stand-in:
Shape.scale / exportBrep, BoundBox.intersect, discretize(Deflection=), Ellipse / Hyperbola / Parabola / BSpline curve
names. Real-FreeCAD pass (12-31): `union2d` -> `merge2d` (touching faces merged via a Shell), `fresh2d` (polygons rebuilt
from OrderedVertexes, tol 1e-4) / `bare` (in-memory BREP round trip: no history), `tidy` (removeSplitter on a copy,
original kept if the result is broken - used everywhere), `guide.repaired`, free-form stock (`_has_freeform_faces`,
`_flat`) skips `grow`, `fuse_disjoint`: `tree_fuse` for >12 pieces, tidy an invalid right-volume fuse, no grown
re-fuse of many pieces; `cut_each`: fuzzy compound try; `flatten`: `_round_face` (ROUND_TOL 0.01);
`printing._short_ray` / `_face_boxes`. Angled guides: bore / boss run on by r*tan(tilt) each end; `check.guide_status`
ring tried up a tilted axis. Tests: tests/angles.py (34).
