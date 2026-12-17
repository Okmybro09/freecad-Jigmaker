# Jig Maker workbench for FreeCAD


class JigMakerWorkbench(Workbench):  # noqa: F821  (provided by FreeCAD)
    MenuText = "Jig Maker"
    ToolTip = "Program a part like CAM and get 3D-printed jigs for a drill press and hand tools"

    def __init__(self):
        from jigmaker import paths
        self.__class__.Icon = paths.icon("Workbench.svg")

    def Initialize(self):
        from jigmaker.gui import commands as C
        self.appendToolbar("Jig Maker job", C.JOB_TOOLBAR)
        self.appendToolbar("Drill press operations", C.DRILL_TOOLBAR)
        self.appendToolbar("Hand tool operations", C.HAND_TOOLBAR)
        self.appendToolbar("Jig Maker program", C.PROGRAM_TOOLBAR)
        self.appendMenu("Jig Maker", C.MENU)
        self.appendMenu(["Jig Maker", "Drill press operations"], C.DRILL_TOOLBAR)
        self.appendMenu(["Jig Maker", "Hand tool operations"], C.HAND_TOOLBAR)
        self.appendMenu(["Jig Maker", "Samples"], C.SAMPLES)

    def Activated(self):
        pass            # nothing pops up on start: Getting started is in the Jig Maker menu

    def Deactivated(self):
        pass

    def ContextMenu(self, recipient):
        from jigmaker.gui import commands as C
        self.appendContextMenu("Jig Maker", C.PROGRAM_TOOLBAR)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(JigMakerWorkbench())  # noqa: F821
