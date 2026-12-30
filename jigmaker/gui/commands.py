"""The workbench's commands, toolbars and menus."""
import os

import Part

from .. import errors, log, paths
from ..doc import job as JOB
from ..doc import operations as OPS
from ..doc import simulation as SIM
from ..doc import svgplate as SVG
from ..doc import tree
from ..geom import base as G
from ..geom import holes as H
from ..geom import mesh
from ..plan import advisor, check, jigsets, program
from ..shop import settings
from . import dialogs
from .common import App, Gui, QtCore, QtGui, QtWidgets, guarded, msg, param, picked_faces, selected_job, status
from ..doc.props import part_shape
from ..doc import props as P


class Cmd(object):
    ICON, MENU, TIP = "Workbench.svg", "", ""
    NEEDS_DOC = True
    NEEDS_JOB = False

    def GetResources(self):
        return {"Pixmap": paths.icon(self.ICON), "MenuText": self.MENU, "ToolTip": self.TIP}

    def IsActive(self):
        return not self.NEEDS_DOC or App.ActiveDocument is not None

    def Activated(self, *_):
        # (*_: FreeCAD hands a drop-down-style command - More operations - the index of the item clicked)
        if self.NEEDS_JOB:
            job = selected_job()
            if job is None:
                msg("Select a jig job in the tree first (or make one with New manufacture job / New modify job).", code="JM-U501")
                return
            return self.run(job)
        return self.run()

    def run(self, *a):
        pass


def _in_transaction(name, fn):
    doc = App.ActiveDocument
    doc.openTransaction(name)
    try:
        out = fn()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise
    doc.recompute()
    return out


# ====================================================================== the job

class NewJob(Cmd):
    ICON, MENU = "Job.svg", "New manufacture job"
    TIP = ("Manufacture: make the part from stock. Select the finished part (a solid or Body), then click. Sets up "
           "the job with the part and its stock - nothing is programmed and no jigs are made until you add "
           "operations.")

    def run(self):
        sel = [o for o in Gui.Selection.getSelection() if hasattr(o, "Shape") and o.Shape.Solids]
        if not sel:
            msg("Select the finished part (a solid body) first.", code="JM-U502")
            return
        job = _in_transaction("New manufacture job", lambda: JOB.make(sel[0]))
        try:
            job.Model.ViewObject.Visibility = True          # keep the part visible: you click faces on it
        except Exception:
            pass
        Gui.Selection.clearSelection()
        msg("\n".join([
            "Job made for %s (%d holes found). Nothing is programmed yet." % (job.Model.Label,
                                                                            len(H.find_holes(part_shape(job.Model)))),
            "",
            "Double-click the job in the tree any time: it lists the steps (stock, operations, jigs, check,",
            "print), shows what's done and what's next, and has a button for each.",
            "",
            "Order matters: each jig fits the stock as earlier cuts leave it (saw the step, then drill holes",
            "on it, then cut off). Reorder with Move operation up / down."]), "New manufacture job")
        status("Next: choose the stock (double-click Stock), then Add suggested operations.")


class NewModifyJob(Cmd):
    ICON, MENU = "Modify.svg", "New modify job"
    TIP = ("Modify: change a part you already have. Model the part as it will be (the new hole, notch, pocket...), "
           "select it - or click a face of what you changed - then click. Pick each change on the part: only what "
           "you changed is cut, and the jigs sit on your part as it is now.")

    def run(self):
        sel = [o for o in Gui.Selection.getSelection() if hasattr(o, "Shape") and o.Shape.Solids]
        if not sel:
            msg("Select the finished part (the part as it will be, with your changes modelled) first - or click a "
                "face of what you changed on it.", code="JM-U502")
            return
        model = P.part_root(sel[0])
        names = [nm for nm, _ in picked_faces(model)]
        job = _in_transaction("New modify job", lambda: JOB.make(sel[0], mode="Modify", changes=names))
        try:
            job.Model.ViewObject.Visibility = True          # you click the changes on it
            job.Stock.ViewObject.Visibility = False         # the red preview shows what's different
        except Exception:
            pass
        Gui.Selection.clearSelection()
        App.ActiveDocument.recompute()
        status("Click each change on the part (a face of it is enough) - what comes off shows red. Then OK, and "
               "Add suggested operations.")
        Gui.ActiveDocument.setEdit(job.Stock, 0)            # straight to picking the changes


class PartFromFile(Cmd):
    ICON, MENU = "ImportMesh.svg", "Part from file (STEP / STL)"
    TIP = ("Bring in the part to make: a STEP / IGES file comes in exact; an STL (or a selected mesh) becomes a solid "
           "with its faceted holes and slot ends rebuilt as true circles. Then it says which operations it needs.")
    NEEDS_DOC = False

    def run(self):
        doc = App.ActiveDocument or App.newDocument()
        sel = [o for o in Gui.Selection.getSelection() if hasattr(o, "Mesh")]
        if sel:
            src, label = sel[0], sel[0].Label
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                Gui.getMainWindow(), "Part from file", "",
                "Parts (*.step *.stp *.iges *.igs *.brep *.stl *.obj *.ply *.off *.amf *.3mf);;"
                "CAD (*.step *.stp *.iges *.igs *.brep);;Meshes (*.stl *.obj *.ply *.off *.amf *.3mf)")
            if not path:
                return
            src, label = path, os.path.splitext(os.path.basename(path))[0]
        cad = isinstance(src, str) and os.path.splitext(src)[1].lower() in mesh.CAD_EXT
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if cad:
                clean, rep = mesh.part_from_file(src)
            else:
                so = mesh.load_mesh_shape(src) if isinstance(src, str) else mesh.solid_from_mesh(src.Mesh)
                clean, rep = mesh.rebuild_cylinders(so)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        def make():
            o = doc.addObject("Part::Feature", (label.replace(" ", "_") or "Part") + "_solid")
            o.Label = label + " (solid)"
            o.Shape = clean
            return o
        obj = _in_transaction("Part from file", make)
        if not isinstance(src, str):
            try:
                src.ViewObject.Visibility = False
            except Exception:
                pass
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(obj)
        Gui.SendMsgToActiveView("ViewFit")
        msg("Made %s.\n\n%s\n\nIt's selected - click New manufacture job next.%s" % (
            obj.Label, "\n".join(rep[:25]),
            "" if cad else "\nCheck the sizes against your drawing: a mesh only stores corners, so diameters are as "
                           "exact as the STL export was fine."), "Part from file")


def svg_plate_job(path, thickness, scale, make_job=True, cut_outline=False):
    """Plate part from an SVG, plus (optionally) its jig job: (plate, job)."""
    doc = App.ActiveDocument or App.newDocument("JigMakerSVG")

    def make():
        plate = SVG.make(path, thickness, scale, doc)
        doc.recompute()
        job = None
        if make_job and plate.Shape.Solids:
            job = JOB.make(plate, doc)
            if cut_outline:
                st = job.Stock
                st.StockType = "Standard stock (catalog)"
                st.Catalog = "Inch" if settings.get("Units") == "inch" else "Metric"
                st.Profile = "Plate / sheet"
                st.LengthAllowance = 8.0
        return plate, job
    return _in_transaction("Plate from SVG", make)


class PlateFromSvg(Cmd):
    ICON, MENU = "Svg.svg", "Plate from SVG"
    TIP = ("Make a plate from an SVG drawing (Inkscape, laser-cutter files, CAD exports): the biggest closed shape is "
           "the outline, circles are holes, other closed shapes are cut-outs.")
    NEEDS_DOC = False

    def run(self):
        par = param()
        path, _ = QtWidgets.QFileDialog.getOpenFileName(Gui.getMainWindow(), "SVG drawing of the plate",
                                                        par.GetString("LastSvgFolder", os.path.expanduser("~")),
                                                        "SVG drawings (*.svg)")
        if not path:
            return
        par.SetString("LastSvgFolder", os.path.dirname(path))
        try:
            opts = dialogs.svg_dialog(path)
        except Exception as ex:
            msg("Could not read the SVG:\n%s" % ex, code="JM-U503")
            return
        if opts is None:
            return
        plate, job = svg_plate_job(path, *opts)
        if not plate.Shape.Solids:
            msg("Nothing usable in the SVG:\n" + plate.Summary, code="JM-U504")
            return
        Gui.SendMsgToActiveView("ViewFit")
        if job is not None:
            plate.ViewObject.Visibility = False
            msg("%s\n\nThe job is ready - press Add suggested operations next." % plate.Summary.replace("; ", "\n"),
                "Plate from SVG")


class EditStock(Cmd):
    ICON, MENU, NEEDS_JOB = "Stock.svg", "Choose stock", True
    TIP = "Bar / plate / tube from the stock catalog, your own stock shape, or the part you are modifying"

    def run(self, job):
        Gui.ActiveDocument.setEdit(job.Stock, 0)


class ToolLibrary(Cmd):
    ICON, MENU, NEEDS_DOC = "Library.svg", "Tool library", False
    TIP = "The hand tools you own: taps, reamers, Dremel bits, saws..."

    def run(self):
        from .panels import ToolLibraryDialog
        ToolLibraryDialog(Gui.getMainWindow()).run()


# ====================================================================== the program

class AddSuggested(Cmd):
    ICON, MENU, NEEDS_JOB = "Suggest.svg", "Add suggested operations", True
    TIP = ("Read the part and add the operations it needs (saw cuts, chain drilling, Dremel pockets, drilling, "
           "cut-off, taps / reamers you tick), with their faces already picked. Your own operations are kept. It "
           "doesn't make jigs - check the program, then Generate jigs.")

    def run(self, job):
        groups = advisor.groups(job)
        if not groups:
            msg("Nothing to suggest for this part:\n\n" + "\n".join("- " + a for a in advisor.advise(job)))
            return
        keys = dialogs.pick_suggestions(groups, advisor.advise(job))
        if not keys:
            return
        made = _in_transaction("Add suggested operations", lambda: advisor.add_suggested(job, only=keys))
        msg("Added %d operation(s):\n%s\n\nCheck each one (double-click to edit), then Generate jigs."
            % (len(made), "\n".join("%s - %s" % (o.Label, (list(o.Program) or [""])[0]) for o in made)), "Program")
        status("Next: check the operations (double-click to edit), then Generate jigs.")


class AutoProgram(Cmd):
    ICON, MENU, NEEDS_JOB = "Plan.svg", "Auto-program (walk through each cut and hole)", True
    TIP = ("Program the part one question at a time, in the task panel: for each side of the stock and each step - "
           "saw it then file it flush, saw it only, file it down or skip it; for each group of holes - a plain "
           "hole, a threaded one (which tap: a modelled thread in a STEP is measured from a 2D section and matched) "
           "or reamed. The faces it asks about light up on the part. Replaces earlier auto-made operations; yours "
           "stay. It doesn't make jigs.")

    def run(self, job):
        from . import autowizard
        if not advisor.questions(job):
            msg("Nothing to program for this part:\n\n" + "\n".join("- " + a for a in advisor.advise(job)))
            return
        autowizard.open_panel(job)
        status("Auto-program: answer each question in the task panel (the faces it's about light up on the part).")


MENU_NAMES = {"Saw cut": "Cut (saw)", "Drill": "Drill", "Tap": "Tap (thread)", "Cut-off": "Cut to length",
              "Mill (bushing)": "Mill (end mill in a steel bushing)"}


def op_command(cls):
    class AddOperation(Cmd):
        ICON, MENU = cls.ICON, MENU_NAMES.get(cls.KIND, cls.KIND)
        TIP = cls.HELP + (" Click faces / holes on the part in its panel - or select them first." if
                          cls.FACES_HELP or cls.HOLES else "")
        NEEDS_JOB = True

        def run(self, job):
            picked = [x for x in picked_faces(job.Model) if x[1] is not None]
            flats = [n for n, f in picked if isinstance(f.Surface, Part.Plane)] if cls.FACES_HELP else []
            holes, custom = [], None
            if cls.HOLES:
                found = H.find_holes(part_shape(job.Model))
                for name, f in picked:
                    if isinstance(f.Surface, Part.Cylinder):
                        for h in found:
                            if name in h.faces and h.key not in holes:
                                holes.append(h.key)
                                if custom is None:
                                    ent = h.best_entry(App.Vector(0, 0, 1))
                                    custom = ent[1] if ent else None
            if custom is None and picked and not flats:      # a flat face picked for a hole op: work from its side
                u0, u1, v0, v1 = picked[0][1].ParameterRange
                custom = picked[0][1].normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            if cls is OPS.DremelPocket and flats:             # clear down to the floor: from the side it looks at
                f0 = picked[0][1]
                u0, u1, v0, v1 = f0.ParameterRange
                custom = f0.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
            direction = "+Z (Top)"
            if custom is not None and G.direction_name(custom):
                direction, custom = G.direction_name(custom), None
            op = _in_transaction("Add " + cls.KIND, lambda: program.add(job, cls, direction, custom, holes=holes,
                                                                        faces=flats))
            Gui.Selection.clearSelection()
            from . import panels
            panels.NEW_OPS.add(op.Name)
            Gui.ActiveDocument.setEdit(op, 0)
    AddOperation.__name__ = "Add" + cls.__name__
    return AddOperation()


class _MoveOp(Cmd):
    DELTA = -1

    def run(self):
        sel = [o for o in Gui.Selection.getSelection() if tree.role(o) == "operation"]
        if not sel:
            msg("Select an operation in the tree first. Order matters: a drill jig made after a saw cut sits on the "
                "sawn shape.", code="JM-U505")
            return
        job = tree.find_job(sel[0])

        def move():
            for o in sorted(sel, key=lambda o: program.operations(job).index(o), reverse=self.DELTA > 0):
                program.move(o, self.DELTA)
            if tree.jigs(job):
                jigsets.generate(job)
        _in_transaction("Move operation", move)


class MoveUp(_MoveOp):
    ICON, MENU, DELTA = "MoveUp.svg", "Move operation up", -1
    TIP = "Do the selected operation earlier in the program (jigs are remade to match)"


class MoveDown(_MoveOp):
    ICON, MENU, DELTA = "MoveDown.svg", "Move operation down", 1
    TIP = "Do the selected operation later in the program (jigs are remade to match)"


# ====================================================================== jigs and output

class GenerateJigs(Cmd):
    ICON, MENU, NEEDS_JOB = "Generate.svg", "Generate jigs", True
    TIP = "Turn the program into jigs and templates: one per kind of guide and side (like CAM's post processor)."

    def run(self, job):
        if not program.operations(job):
            msg("No operations yet - press Add suggested operations or use the operation toolbars.", code="JM-W202")
            return
        jigs = _in_transaction("Generate jigs", lambda: jigsets.generate(job))
        msg("%d jig(s):\n%s\n\nHow to use the jigs shows them numbered, step by step; Check job looks everything over."
            % (len(jigs), "\n".join("%s - %s" % (j.Label, j.Summary) for j in jigs)), "Jigs")
        status("Next: Check job, then Post process (STLs + setup sheet).")


class _StepJig(Cmd):
    STEP, NEEDS_JOB = 1, True

    def run(self, job):
        if not tree.jigs(job):
            msg("No jigs yet - add operations and click Generate jigs.", code="JM-U506")
            return
        j = jigsets.show_next(job, self.STEP)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(j)
        try:
            Gui.getMainWindow().statusBar().showMessage("%s - %s" % (j.Label, j.Summary), 15000)
        except Exception:
            pass


class NextJig(_StepJig):
    ICON, MENU, STEP = "NextJig.svg", "Show next jig", 1
    TIP = "Show the next jig on its own, in the order you use them"


class PrevJig(_StepJig):
    ICON, MENU, STEP = "PrevJig.svg", "Show previous jig", -1
    TIP = "Show the previous jig on its own"


class JigSteps(Cmd):
    ICON, MENU, NEEDS_JOB = "Steps.svg", "How to use the jigs (step by step)", True
    TIP = ("Every jig - and every saw block - numbered 1, 2, 3... in the order you use them, standing the way you "
           "clamp it with the part in it and what comes off in red. Back / Next steps through them.")

    def run(self, job):
        if not tree.jigs(job):
            msg("No jigs yet - add operations and click Generate jigs.", code="JM-U506")
            return
        from . import stepsview
        stepsview.open_panel(job)


class ShowAll(Cmd):
    ICON, MENU, NEEDS_JOB = "Show.svg", "Show part + all jigs", True
    TIP = "Show the part with every jig at once (hide the simulation)"

    def run(self, job):
        sim = tree.simulation(job)
        if sim is not None:
            sim.ViewObject.Visibility = False
        for o in [job.Stock, job.Model] + tree.jigs(job):
            if o is not None:
                o.ViewObject.Visibility = True


class Simulate(Cmd):
    ICON, MENU, NEEDS_JOB = "Simulate.svg", "Simulate", True
    TIP = "Take everything the program removes off the stock, and list holes nothing drills."

    def run(self, job):
        sim = _in_transaction("Simulate", lambda: SIM.make(job))
        sim.UpTo = 0
        sim.touch()
        App.ActiveDocument.recompute()
        for o in [job.Stock, job.Model] + tree.jigs(job):
            if o is not None:
                o.ViewObject.Visibility = False
        sim.ViewObject.Visibility = True
        if sim.MissingHoles:
            msg("%d steps simulated.\n\nNot covered by any operation:\n%s" % (sim.DrilledHoles,
                                                                           "\n".join(sim.MissingHoles)), "Simulation")
        else:
            msg("%d steps simulated. Every hole on the part is covered." % sim.DrilledHoles, "Simulation")


class SimulateStep(Cmd):
    """Step the simulation one operation forward / back: the stock as it is after each operation, in order."""
    ICON, NEEDS_JOB, STEP = "Simulate.svg", True, 1
    MENU = "Simulate: next operation"
    TIP = "Show the stock after the next operation (in program order) - see what each one takes off"

    def run(self, job):
        sim = SIM.make(job) if tree.simulation(job) is None else tree.simulation(job)
        total = len(tree.active_operations(job))
        cur = sim.UpTo if 0 < sim.UpTo <= total else (total if self.STEP < 0 else 0)
        sim.UpTo = max(0, min(total, cur + self.STEP)) if total else 0
        if sim.UpTo == total:
            sim.UpTo = 0                  # 0 = the whole program
        sim.touch()
        App.ActiveDocument.recompute()
        for o in [job.Stock] + tree.jigs(job):
            if o is not None:
                o.ViewObject.Visibility = False
        sim.ViewObject.Visibility = True
        ops = tree.active_operations(job)
        for i, o in enumerate(ops):          # show what the current operation takes off
            o.ViewObject.Visibility = (sim.UpTo or total) - 1 == i
        status("Simulation: %s. %s" % (sim.Showing, "Next / Back steps through the program." if total else
                                        "No operations yet."))


class SimulateBack(SimulateStep):
    STEP = -1
    MENU = "Simulate: previous operation"
    TIP = "Show the stock after the previous operation"


class CheckJob(Cmd):
    ICON, MENU, NEEDS_JOB = "Check.svg", "Check job", True
    TIP = "Look the whole job over: guide holes open, holes not programmed, tools, stock fit, printer bed..."

    def run(self, job):
        App.ActiveDocument.recompute()
        res = check.check_job(job)
        check.LAST[job.Name] = res          # the job dashboard shows the counts
        dialogs.show_check(res, "Check job - " + job.Label)
        errs = sum(1 for lv, _ in res if lv == "error")
        status("Fix the %d error(s) Check job found, then check again." % errs if errs else
               "Next: Post process (STLs + setup sheet), print the jigs, follow the sheet.")


class PostProcess(Cmd):
    ICON, MENU, NEEDS_JOB = "Post.svg", "Post process (STL + setup sheet)", True
    TIP = ("Export the job: a folder (and a .zip of it) with the setup sheet, a README of what to buy with rough "
           "prices, and every printed piece as an STL standing the way it prints.")

    def run(self, job):
        from ..output import post
        par = param()
        doc = App.ActiveDocument
        dl = os.path.join(os.path.expanduser("~"), "Downloads")
        start = par.GetString("LastFolder", "") or (dl if os.path.isdir(dl) else os.path.expanduser("~"))
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            Gui.getMainWindow(), "Where to save the jigs (a folder and a .zip of it go here)", start)
        if not folder:
            return
        par.SetString("LastFolder", folder)
        if program.operations(job):
            jigsets.generate(job)
        doc.recompute()
        path, files = post.post_process(job, folder)
        zp = [f for f in files if f.endswith(".zip")]
        msg("Saved in %s:\n\n  %s/  - the setup sheet, README.txt (what to buy) and STL/ (%d printed pieces)\n"
            "  %s  - all of it in one zip\n\nOpen the setup sheet and follow the steps."
            % (folder, os.path.dirname(files[0]).split("/")[0] if files else "", len([f for f in files
               if f.endswith(".stl")]), zp[0] if zp else ""))
        status("Done: slice and print the STLs, then follow the setup sheet in the shop.")
        try:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))
        except Exception:
            pass


# ====================================================================== help

class Settings(Cmd):
    ICON, MENU, NEEDS_DOC = "Settings.svg", "Settings (drills, speeds, units, printer)", False
    TIP = "The drills you own, your drill press speeds, default material and units, printer bed and fit"

    def run(self):
        dialogs.settings_dialog()


class FitCoupon(Cmd):
    ICON, MENU, NEEDS_DOC = "Settings.svg", "Fit coupon result...", False
    TIP = ("After printing the fit-test coupon: say which row your drills fit and how the bar fit the pocket - "
           "Jig Maker sets the guide hole size and clearance for your printer")

    def run(self):
        job = selected_job() if App.ActiveDocument is not None else None
        res = dialogs.fit_coupon_dialog(job)
        if res:
            status("Saved: guide hole oversize %.2f mm, clearance %.2f mm. New jigs use them." % res)


class MoreOps(Cmd):
    """One toolbar button for the less common operations: click it for a menu (works the same in every FreeCAD
    version - a drop-down group gets spread out over the toolbar in some)."""
    ICON, MENU, NEEDS_DOC = "Workbench.svg", "More operations...", True
    TIP = ("Chain drill, ream, countersink, counterbore, punch, cut-off, straightedge, filing guide, Dremel pocket / "
           "profile, sander radius, blank template")

    def run(self):
        menu = QtWidgets.QMenu(Gui.getMainWindow())
        try:
            job = selected_job()
        except Exception:
            job = None
        skip = MANUFACTURE_ONLY if job is not None and JOB.is_modify(job) else ()
        for name in MORE_OPS:
            if name == "Separator":
                menu.addSeparator()
                continue
            if name in skip:
                continue
            cmd = dict(COMMANDS).get(name)
            if cmd is None:
                continue
            r = cmd.GetResources()
            act = menu.addAction(QtGui.QIcon(r["Pixmap"]), r["MenuText"])
            act.setToolTip(r["ToolTip"])
            act.triggered.connect(lambda _=False, n=name: Gui.runCommand(n))
        menu.exec_(QtGui.QCursor.pos()) if hasattr(menu, "exec_") else menu.exec(QtGui.QCursor.pos())

    def GetCommands(self):            # for the tests / docs: what's in the menu
        return tuple(c for c in MORE_OPS if c != "Separator")


class GettingStarted(Cmd):
    ICON, MENU, NEEDS_DOC = "Help.svg", "Getting started", False
    TIP = "How to go from a part to drilled metal"

    def run(self):
        dialogs.getting_started()


class ProblemReport(Cmd):
    ICON, MENU, NEEDS_DOC = "Report.svg", "Copy problem report", False
    TIP = "Copies versions, settings, the job and recent errors - paste it when asking for help"

    def run(self):
        text = check.problem_report()
        QtWidgets.QApplication.clipboard().setText(text)
        path = os.path.join(log.log_dir(), "problem_report.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            path = "(could not save)"
        msg("The problem report is on the clipboard - paste it into your message.\n\nAlso saved to:\n%s" % path,
            "Problem report")


class ErrorCodes(Cmd):
    ICON, MENU, NEEDS_DOC = "Help.svg", "Error codes", False
    TIP = "Look up a Jig Maker error code (JM-E102...): what it means and what to do. Paste a code or a message"

    def run(self):
        clip = QtWidgets.QApplication.clipboard().text() or ""
        found = errors.CODE_RE.search(clip)
        dialogs.error_codes_dialog(found.group(0) if found else "")


class RunTests(Cmd):
    ICON, MENU, NEEDS_DOC = "Check.svg", "Run workflow tests", False
    TIP = "Takes about 30 different parts the whole way from New jig job to STLs and setup sheet, and checks every step"

    def run(self):
        import contextlib
        import io
        r = QtWidgets.QMessageBox.question(Gui.getMainWindow(), "Run workflow tests",
                                           "This runs about 30 complete jobs in new documents. It takes several "
                                           "minutes and FreeCAD will be busy. Run it?")
        if r != QtWidgets.QMessageBox.Yes:
            return
        script = os.path.join(paths.ROOT, "tests", "workflows.py")
        before = set(App.listDocuments().keys())
        buf = io.StringIO()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            with contextlib.redirect_stdout(buf):
                g = {"__file__": script, "__name__": "__jigmaker_tests__"}
                exec(compile(open(script, encoding="utf-8").read(), script, "exec"), g)
                g["main"]()
        except Exception as ex:
            buf.write("\nTESTS CRASHED: %s\n" % log.record("Workflow tests", ex))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
            for name in set(App.listDocuments().keys()) - before:
                try:
                    App.closeDocument(name)
                except Exception:
                    pass
        text = "Jig Maker %s workflow tests, FreeCAD %s\n\n%s" % (log.version(), ".".join(App.Version()[:3]),
                                                                buf.getvalue())
        path = os.path.join(log.log_dir(), "workflow_report.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        QtWidgets.QApplication.clipboard().setText(text)
        last = [l for l in text.splitlines() if "workflows passed" in l]
        fails = [l for l in text.splitlines() if l.startswith("FAIL")]
        msg("%s\n\n%s\n\nThe full report is on the clipboard and saved to:\n%s"
            % (last[0] if last else "Finished.", "\n".join(fails[:15]) or "No failures.", path), "Workflow tests")


class Sample(Cmd):
    ICON, NEEDS_DOC = "Sample.svg", False

    def __init__(self, fn, menu, tip):
        self.FN, self.MENU, self.TIP = fn, menu, tip

    def run(self):
        from . import samples
        doc = App.ActiveDocument or App.newDocument("JigMakerSample")
        o = getattr(samples, self.FN)(doc)
        doc.recompute()
        Gui.Selection.clearSelection()
        Gui.Selection.addSelection(o)
        Gui.SendMsgToActiveView("ViewFit")
        Gui.activeDocument().activeView().viewIsometric()


class SampleSvg(Cmd):
    ICON, MENU, NEEDS_DOC = "Svg.svg", "Sample: plate from SVG", False
    TIP = "Loads the bundled sample SVG and sets up its jig job (no operations yet)"

    def run(self):
        plate, job = svg_plate_job(os.path.join(paths.ROOT, "Resources", "samples", "sample_plate.svg"), 6.0, 1.0)
        plate.ViewObject.Visibility = False
        Gui.SendMsgToActiveView("ViewFit")
        Gui.activeDocument().activeView().viewIsometric()


# ====================================================================== registration

COMMANDS = [
    ("JM_ImportMesh", PartFromFile()), ("JM_CreateJob", NewJob()), ("JM_CreateModifyJob", NewModifyJob()),
    ("JM_SvgPlate", PlateFromSvg()),
    ("JM_EditStock", EditStock()), ("JM_ToolLibrary", ToolLibrary()),
    ("JM_AddSuggested", AddSuggested()), ("JM_AutoPlan", AutoProgram()), ("JM_MoveOpUp", MoveUp()),
    ("JM_MoveOpDown", MoveDown()), ("JM_GenerateJigs", GenerateJigs()), ("JM_PrevJig", PrevJig()),
    ("JM_NextJig", NextJig()), ("JM_JigSteps", JigSteps()), ("JM_Simulate", Simulate()), ("JM_ShowJigs", ShowAll()), ("JM_CheckJob", CheckJob()),
    ("JM_PostProcess", PostProcess()), ("JM_Settings", Settings()), ("JM_GettingStarted", GettingStarted()),
    ("JM_ProblemReport", ProblemReport()), ("JM_ErrorCodes", ErrorCodes()), ("JM_FitCoupon", FitCoupon()),
    ("JM_SimNext", SimulateStep()), ("JM_SimBack", SimulateBack()), ("JM_WorkflowTest", RunTests()),
    ("JM_MoreOps", MoreOps()),
    ("JM_SamplePlate", Sample("plate", "Sample: 100x100 plate", "2D example part")),
    ("JM_SampleBracket", Sample("bracket", "Sample: L bracket", "Holes on two faces (two drill operations)")),
    ("JM_SampleTube", Sample("tube", "Sample: tube", "Round stock, saddle jig + cross hole")),
    ("JM_SampleMilled", Sample("milled_plate", "Sample: milled plate (profile + pocket)",
                               "Chain-drill / Dremel example: set Stock to Bounding box with extra material")),
    ("JM_SampleBar", Sample("bar_part", 'Sample: part from 1/4" x 1" flat bar',
                            "Sleeve jig example: set Stock to the flat bar catalog")),
    ("JM_SampleBigPlate", Sample("big_plate", "Sample: big plate (jig set)",
                                 "Bigger than the printer bed and two crowded holes: tiles + jigs A/B")),
    ("JM_SampleStepped", Sample("stepped_block", "Sample: stepped block (saw the step)",
                                "A step to cut from a rectangular block")),
    ("JM_SampleMotorMount", Sample("motor_mount", "Sample: motor mount (cut to length, drill, tap, mill)",
                                   "The whole workflow on one part: from 10 x 40 flat bar - length jig, counterbored "
                                   "and tapped holes, a flat-bottom hole milled through a steel bushing")),
    ("JM_SampleEveryOp", Sample("every_operation", "Sample: every operation (from 12 x 60 flat bar)",
                                "One part that needs all 16 operations, from bar stock - see the Every operation "
                                "example in the README for the program")),
    ("JM_SampleSvg", SampleSvg()),
]
OP_COMMANDS = []
for _cls in OPS.KINDS:
    _name = "JM_Op" + _cls.__name__
    COMMANDS.append((_name, op_command(_cls)))
    OP_COMMANDS.append(_name)

for _name, _cmd in COMMANDS:
    if hasattr(_cmd, "Activated"):        # a drop-down (MoreOps) has no action of its own
        _cmd.Activated = guarded(_cmd.GetResources().get("MenuText", _name), _cmd.Activated)
    Gui.addCommand(_name, _cmd)

# The toolbars keep to what most parts need; everything else is one click away in a drop-down / the menu.
JOB_TOOLBAR = ["JM_CreateJob", "JM_CreateModifyJob", "JM_EditStock", "JM_ToolLibrary"]
# a part you already have isn't cut from a bar: no cut to length, no blank template (in the More menu of a Modify job)
MANUFACTURE_ONLY = ("JM_OpCutoff", "JM_OpBlankTemplate")
OPS_TOOLBAR = ["JM_OpSawCut", "JM_OpDrill", "JM_OpTap", "JM_MoreOps"]
MORE_OPS = ["JM_OpMillBushing", "JM_OpChainDrill", "JM_OpReam", "JM_OpCountersink", "JM_OpCounterbore",
            "JM_OpPunch", "Separator", "JM_OpCutoff", "JM_OpStraightedge", "JM_OpFileGuide", "JM_OpDremelPocket", "JM_OpDremelProfile",
            "JM_OpSanderRadius", "JM_OpBlankTemplate"]
PROGRAM_TOOLBAR = ["JM_AutoPlan", "JM_AddSuggested", "JM_GenerateJigs", "JM_JigSteps", "JM_Simulate",
                   "JM_CheckJob", "JM_PostProcess"]
PROGRAM_MORE = ["JM_MoveOpUp", "JM_MoveOpDown", "Separator", "JM_PrevJig", "JM_NextJig", "JM_ShowJigs",
                "Separator", "JM_SimBack", "JM_SimNext"]
# old names, kept for anything that still refers to them
DRILL_TOOLBAR = ["JM_OpDrill", "JM_OpChainDrill", "JM_OpTap", "JM_OpReam", "JM_OpCountersink", "JM_OpCounterbore",
                 "JM_OpPunch"]
HAND_TOOLBAR = ["JM_OpBlankTemplate", "JM_OpCutoff", "JM_OpSawCut", "JM_OpDremelProfile", "JM_OpDremelPocket",
                "JM_OpStraightedge", "JM_OpFileGuide", "JM_OpSanderRadius"]
MENU = JOB_TOOLBAR + ["JM_ImportMesh", "JM_SvgPlate", "Separator"] + PROGRAM_TOOLBAR + ["Separator"] + \
    PROGRAM_MORE + ["Separator", "JM_Settings", "JM_FitCoupon", "JM_GettingStarted", "Separator",
                    "JM_ErrorCodes", "JM_ProblemReport", "JM_WorkflowTest"]
SAMPLES = ["JM_SamplePlate", "JM_SampleBracket", "JM_SampleTube", "JM_SampleMilled", "JM_SampleBar", "JM_SampleSvg",
           "JM_SampleBigPlate", "JM_SampleStepped", "JM_SampleMotorMount",
           "JM_SampleEveryOp"]
