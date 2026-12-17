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
