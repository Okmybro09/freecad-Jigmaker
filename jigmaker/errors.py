"""Error codes: a short, copyable code for every problem Jig Maker reports.

    JM-E1xx  errors in the job or the stock          JM-W3xx  operation warnings
    JM-E12x  a jig can't be printed                  JM-W4xx  jig warnings
    JM-W2xx  job warnings (Check job)                JM-U5xx  a button needs something first
    JM-Xnnnn an unexpected crash - the 4 hex digits say where it happened, so the same bug always has the
             same code

Problems are coded by matching their text against CATALOG (first match wins, so specific entries come before
general ones). Nothing that's merely 'ok' or a tip gets a code.
"""
import re
import traceback
import zlib

CODE_RE = re.compile(r"\bJM-(?:[EWU]\d{3}|X[0-9A-F]{4})\b")


class Entry(object):
    def __init__(self, code, title, fix, pattern=None):
        self.code, self.title, self.fix = code, title, fix
        self.rx = re.compile(pattern, re.I) if pattern else None

    @property
    def level(self):
        return {"E": "error", "W": "warn", "U": "error", "X": "error"}[self.code[3]]


E = Entry
CATALOG = [
    # ---------------------------------------------------------------- job and stock
    E("JM-E101", "The job points at a feature, not the Body",
      "Save and reopen the file (Jig Maker relinks it to the Body), or make a new job from the Body.",
      r"The job is linked to .*, a feature inside"),
    E("JM-E102", "The stock has no shape",
      "Double-click Stock, choose a stock type and size, then recompute (Ctrl+R).",
      r"The stock has no shape"),
    E("JM-E104", "The part sticks out of the stock",
      "Choose bigger stock, or check the part sits where you expect (Stock > Alignment / FlushCorner).",
      r"part sticks out of the stock"),
    E("JM-E105", "No catalog size is big enough",
      "Pick another profile or catalog, or use Custom shape / Bounding box for the stock.",
      r"No \w+ .* is big enough for this part"),
    E("JM-E106", "Existing-solid stock has no solid picked",
      "Double-click Stock and pick the solid to use in Source.",
      r"Pick the solid to use in Source"),
    E("JM-E115", "The finished part doesn't fit inside the part you have",
      "Pick the part as it is now in Source, at the same place as the finished part (copy it - don't move the copy). "
      "Jig Maker only takes metal away.",
      r"finished part has metal the part you have hasn't"),
    E("JM-W208", "The finished part is the same as the part you have",
      "In Source pick the part as it is now, and make the job from the changed copy.",
      r"same as the part you have"),
    E("JM-E116", "Modify job: no changes picked yet",
      "Double-click Stock and click what you changed on the part - a face of the new hole, notch or pocket is "
      "enough, the rest of it is picked with it.",
      r"No changes picked yet"),
    E("JM-E117", "Picked changes are gone from the part",
      "The model changed and some faces you picked aren't there any more: double-click Stock and pick them again.",
      r"of the changes you picked are gone from the part"),
    E("JM-E118", "The part as it is now couldn't be worked out",
      "Pick every face of each change (the walls and floor of a pocket), or use Existing solid with a copy of the "
      "part as it is.",
      r"Couldn't work out the part as it is now"),
    E("JM-W210", "The part as it is now changed after the jigs were made",
      "Generate jigs again - they were made for the part as it was.",
      r"changed after the jigs were made"),
    E("JM-W209", "Threaded holes on a plain copy: tapped already or not?",
      "Add a Tap operation for them if they aren't tapped yet, or pick the original Body (with its Hole features) in "
      "Source.",
      r"can't tell whether they're tapped yet"),
    E("JM-E107", "Rework stock with no existing holes ticked",
      "Double-click Stock and tick the holes your part already has.",
      r"Tick the holes your part already has"),
    E("JM-E103", "The stock doesn't suit the part",
      "Read the rest of the message, then double-click Stock to change it.",
      r"^Stock: "),
    E("JM-E108", "No jigs yet",
      "Click Generate jigs.",
      r"No jigs - click Generate jigs"),
    E("JM-E109", "The stock is the finished part, so there's nothing to cut away",
      "Double-click Stock and choose the bar / plate you start from, or Bounding box.",
      r"stock is (set to )?the finished part itself"),
    E("JM-E110", "A jig has no shape",
      "Recompute (Ctrl+R) and read the jig's Warnings; often a setting (CoverDepth, JigStyle, side) needs changing.",
      r" has no shape: "),
    E("JM-E111", "A jig solid is broken",
      "Regenerate the jig. If it stays broken, send a problem report (Jig Maker > Copy problem report).",
      r"jig solid is broken"),
    E("JM-E112", "Guide holes are missing or blocked",
      "'missing': the jig doesn't reach that hole - try CoverDepth, JigStyle or another side. 'blocked': plastic "
      "in the hole - send a problem report.",
      r"guide holes not right"),
    E("JM-E113", "Couldn't list a jig's holes",
      "Recompute (Ctrl+R). If it keeps happening, send a problem report.",
      r"could not list its holes"),
    E("JM-E114", "A recompute failed",
      "Recompute again (Ctrl+R). If it keeps failing, send a problem report - the crash code is in the message.",
      r"Recompute failed"),
    # ---------------------------------------------------------------- printing
    E("JM-E120", "A printed piece isn't a valid solid",
      "Regenerate the jig; if it stays, send a problem report.", r"isn't a valid solid"),
    E("JM-E121", "A printed piece's surface isn't closed",
      "Regenerate the jig; if it stays, send a problem report.", r"surface isn't closed"),
    E("JM-E122", "A piece doesn't fit the printer bed",
      "Turn on Split for bed on the jig, or set your real bed size in Settings.", r"doesn't fit the .* bed"),
    E("JM-E123", "A piece is taller than the printer",
      "Set your printer's height in Settings, or lower GuideLength / CoverDepth.", r"more than the printer's"),
    E("JM-E124", "A piece has nothing flat on the bed",
      "Send a problem report - every jig should print without supports.", r"nothing flat sits on the bed"),
    E("JM-W125", "A piece needs supports",
      "Print it with supports for now, and send a problem report.", r"needs supports under"),
    E("JM-W126", "Horizontal holes will sag a little",
      "Check the fit after printing; clean the top of the hole with a round file.", r"will sag a little"),
    E("JM-W127", "Walls thinner than the printer can do well",
      "Raise Walls / clearance settings on the jig, or check your nozzle size.", r"thinner than .* print weak"),
    E("JM-W128", "Couldn't check the jigs are printable",
      "Recompute and run Check job again; send a problem report if it repeats.",
      r"Could not check the jigs are printable"),
    # ---------------------------------------------------------------- job warnings
    E("JM-W201", "Broken links were repaired",
      "Recompute (Ctrl+R) before trusting the jigs.", r"Repaired broken links"),
    E("JM-W202", "No operations yet",
      "Press Add suggested operations or use the operation toolbars.", r"No operations yet"),
    E("JM-W203", "A hole isn't drilled by any operation",
      "Add a Drill operation from that side, or tick the hole in an existing one.", r"^Not programmed: "),
    E("JM-W204", "Material is left that no operation cuts",
      "Add the operation the message suggests (saw cut, filing guide, Dremel pocket...).",
      r"isn't cut by any operation"),
    E("JM-W205", "A hole is deeper than a jobber drill reaches",
      "Use a long-series (aircraft extension) drill, or lower the jig's GuideLength.",
      r"deeper than an ordinary \(jobber\) drill"),
    E("JM-W206", "A jig prints as tiles",
      "Fine if your bed really is that size; otherwise fix the bed size in Settings.",
      r"printer bed, so it prints as tiles"),
    E("JM-W207", "A tool's straightedge offset isn't measured",
      "Measure from the blade / wheel to the edge of the shoe or guard and enter it in Tool library.",
      r"straightedge offset"),
    # ---------------------------------------------------------------- operation warnings
    E("JM-W301", "The operation has no tool",
      "Double-click the operation and choose a tool (or add one in Tool library).",
      r"Choose a .* from your tool library"),
    E("JM-W302", "The stock isn't chosen",
      "Double-click Stock and choose the bar / plate you start from (or Bounding box).", r"Choose stock: the bar"),
    E("JM-W303", "A picked face isn't flat",
      "Pick flat faces (a floor or a wall), not curved ones.", r"is not a flat face of the part"),
    E("JM-W304", "A picked face doesn't face the operation's side",
      "Pick a face you can see from the operation's Direction, or change Direction.",
      r"doesn't face the Direction side"),
    E("JM-W305", "Nothing to cut at a picked face",
      "That face already sits at the outside of the stock - remove it from the operation.",
      r"has no stock (above|in front of) it"),
    E("JM-W306", "A cut can't be sawn",
      "Use a Dremel pocket or filing guide for that one, or saw from another side.", r"can't be sawn"),
    E("JM-W307", "Too little stock outside a cut to saw",
      "File / sand down to the line instead.", r"too thin to saw"),
    E("JM-W308", "The cutter won't cut this material",
      "Choose a carbide cutter in the operation (or set the right Material on the job).",
      r"won't cut .* carbide"),
    E("JM-W309", "No room for the length jig's saw cut",
      "Add length to the stock (Stock > LengthAllowance) or file the ends flat.",
      r"too little for a saw cut|nothing to saw or scribe"),
    E("JM-W310", "Nothing to cut off",
      "The stock is already the part's length - delete the Cut to length operation.", r"nothing to cut off"),
    E("JM-W311", "A round end has no pivot hole",
      "Drill a temporary pivot hole, or round that end with a filing guide.",
      r"has no hole at its centre to pivot"),
    E("JM-W312", "A blank template needs sheet stock",
      "Set the stock to a sheet / plate you cut the blank from.", r"A blank template is for stock you cut"),
    E("JM-W313", "A flat needs a narrow file",
      "Use a needle file for that flat.", r"very narrow file"),
    E("JM-W314", "The stock will rock on the drill press table",
      "Use the Sleeve or Clamshell jig style (they have a flat base).", r"no flat underside here"),
    E("JM-W315", "Only part of a cut can be sawn",
      "Saw the depth the message gives and stop at the scribed line; file / Dremel the rest.",
      r"only part of it can be sawn"),
    E("JM-W316", "A cut takes two saw cuts",
      "Saw from both sides as the message says, meeting in the middle.", r"takes two cuts"),
    E("JM-W317", "Two picked faces are the same saw cut",
      "Nothing to do - one cut does both. You can remove one of the faces.", r"is the same saw cut as"),
    E("JM-W318", "A picked wall runs out to the edge of the stock",
      "Pick the floor of the pocket or step instead (or use a Saw cut for an open-ended one).",
      r"is a wall of an opening that runs out to the edge"),
    E("JM-W319", "The operation's preview failed",
      "Recompute (Ctrl+R). The jigs may still be right; send a problem report if it repeats.", r"Preview failed"),
    E("JM-W320", "A template couldn't be opened up",
      "Recompute; if it repeats, send a problem report.", r"Could not open the template"),
    E("JM-W321", "No drill in your set is close enough - the hole comes out undersize",
      "Buy the drill size the message names and add it in Settings > My drills (or Drill set), or file the hole out.",
      r"under size, the closest drill in your set"),
    E("JM-W322", "No drill in your set is close enough - the hole comes out oversize",
      "Fine for clearance holes. If the fit matters, buy the size the message names and add it in Settings.",
      r"over size, the closest drill in your set"),
    # ---------------------------------------------------------------- jig warnings
    E("JM-W323", "A big end mill for a drill press",
      "Drill the hole out first (DrillFirst), take it slowly - or use a smaller end mill.",
      r"end mill plunging into .* is a lot for a drill press"),
    E("JM-W324", "Cuts down the length of the bar (rip cuts)",
      "If the design allows, make the part the bar's size so the bar's own faces are the part's faces. Otherwise "
      "saw well outside the line and file to it.", r"cuts down the length of the bar"),
    E("JM-W325", "A blank template on bar stock",
      "The length jig already sets the length; this template only marks where to saw the blank off a long bar - a "
      "tape measure does that too. Delete it to save the filament, or keep it as a saw guide.",
      r"blank template on bar stock"),
    E("JM-W401", "A hole is outside the jig",
      "Raise CoverDepth, change JigStyle, or drill it from another side.", r"is outside the jig body"),
    E("JM-W402", "Guide holes too close together",
      "Leave AutoSplit on (the holes go on jigs A / B), use BushingOD, or split the holes over two operations.",
      r"of plastic between the guide holes"),
    E("JM-W403", "A tile joint crosses a guide hole",
      "Change the bed size, or move / split the jig differently.", r"tile joint crosses a hole"),
    E("JM-W404", "Labels weren't engraved",
      "Install a TrueType font (e.g. DejaVu Sans), or untick the label options.",
      r"Labels skipped|Engraving failed|No font found"),
    E("JM-W405", "A locating peg isn't under the jig",
      "Fine if another peg locates it; otherwise drill that hole earlier or pick other pegs.",
      r"is not under the (jig|template) - skipped"),
    E("JM-W406", "No locating pegs",
      "Put the Drill operation before this one so its holes become pegs, or locate by the edges.",
      r"No locating pegs"),
    E("JM-W407", "A saw fence couldn't be made",
      "Raise CoverDepth, or saw that cut with a straightedge instead.",
      r"Saw fence \d+ (came out empty|could not be made)"),
    E("JM-W408", "A sleeve used the stock shape",
      "Usually fine. Check the sleeve slides onto your stock before drilling.",
      r"Could not read the stock's cross-section"),
    E("JM-W409", "A clamp tab was skipped",
      "Clamp the jig directly instead.", r"Clamp tab skipped"),
    # ---------------------------------------------------------------- buttons
    E("JM-W410", "A template sits on only one pin - it can turn",
      "Drill or ream a second hole before this step, far from the first (a dowel hole is ideal), or set the jig's "
      "pegs to Manual and pick two.", r"only one locating pin under this template"),
    E("JM-W411", "A template sits on metal its own cut removes - it will shift",
      "Drill or ream two holes earlier in the program so the template pins into them, or reorder the cuts so its "
      "seat goes last.", r"sits on metal its own cut removes"),
    E("JM-W412", "A drop-in sleeve would be too thin to print",
      "Give the guide a bigger hole (steel bushing, or BushingOD) or use a smaller drill for that step.",
      r"sleeve for .* would have a .* wall - too thin"),
    E("JM-W413", "This operation has nothing to do",
      "Check the side it works from (Direction), the tool (its size must match the holes) and the holes / faces "
      "picked - or delete it.", r"nothing for this .* to do from|no room for a single chain hole"),
    E("JM-W414", "No straight saw cuts from this side",
      "A saw follows a flat face of the part that runs straight down from the side it works on. Pick the faces "
      "to cut along (the wall and floor of a step), or change the side.", r"no straight cuts from this side"),
    E("JM-W415", "The stock is thicker than the bit can cut",
      "Cut from both sides (flip the part and the template), rough it out first (chain drill / saw), or use a "
      "longer bit (a trim router's pattern bit).", r"thicker than the bit can cut"),
    E("JM-W416", "No edges long enough for the filing guide's steel strips",
      "(Older jobs only - filing guides are all printed now.) The plastic edge is the guide - file lightly and "
      "check with calipers; it wears.",
      r"no straight edges long enough for steel strips"),
    E("JM-W417", "Nothing to file on that face",
      "The face picked is already the stock's face (nothing sticks out past it). Pick a face the stock is "
      "bigger than, or delete the operation.", r"nothing to file above that face"),
    E("JM-W418", "The bit can't reach all of the waste",
      "Gaps narrower than the bit and sharp inside corners stay (corners come out rounded to the bit's radius). "
      "File / saw them out by hand, or use a smaller bit.", r"bit can't reach .* of the waste"),
    E("JM-W419", "A picked face doesn't face the side the operation works from",
      "Set the operation's side (Direction) to the side the face looks toward - one operation per face.",
      r"faces .*, not the side this works from"),
    E("JM-W420", "The part is too long for a length block",
      "A socket that deep won't print well, so you get the slotted sleeve instead: scribe at the slots, saw, file "
      "to the lines.", r"too long for a length block"),
    E("JM-W421", "Too little extra bar to square the first end in the length block",
      "File one end square by eye and a square, then use the block for the other - or give the stock more Length "
      "allowance (3 mm or more).", r"too little to square the first end"),
    E("JM-W422", "The length block couldn't be made",
      "The bar's cross-section couldn't be read. Check the stock is a plain bar; recompute.",
      r"cross-section for the length block"),
    E("JM-W423", "The saw cuts don't free the waste",
      "The cuts picked leave the waste joined to the part, so sawing them doesn't make the step. The message names "
      "the face it's still held along: pick it too (a step needs its wall AND its floor).",
      r"cuts don't free the waste"),
    E("JM-W424", "No faces picked - sawing along every face with waste in front of it",
      "Fine for a plain step. To saw only some of them, Ctrl+click those faces in 3D and click Use faces selected.",
      r"No faces picked, so it saws"),
    E("JM-W425", "A hole is very close to the edge of the part",
      "Less than 1.5 mm of metal between the hole and the edge: spot-drill, feed gently and leave that edge alone "
      "after. Under 0.5 mm it will likely break out - move the hole or drill before cutting that edge.",
      r"of metal between it and the edge"),
    E("JM-W426", "A lot to file off by hand (Finish: File only)",
      "Filing more than about 3 mm flat by hand is slow. Set the Saw cut's Finish to Saw then file flush: the block "
      "saws most of it and you file only the last spacer's worth.", r"to file off by hand - that's a lot of filing"),
    E("JM-W427", "Too thin to saw - filed instead (Finish: Saw only)",
      "Under 1 mm to take off, a hacksaw can't bite: that face gets a file-only block (its top is the finished face) "
      "whatever the Finish says.", r"too thin for a saw to bite"),
    E("JM-W428", "Can't be filed from a block - sawn instead (Finish: File only)",
      "A file can't sweep across that face from any side (the part is in the way), so it's sawn in a block and "
      "filed flush on its spacer.", r"a file can't sweep across it from a block - it's sawn instead"),
    E("JM-W429", "Hole as big as the thread - nothing to tap",
      "The hole is modelled at (or over) the thread's major diameter, so a tap has nothing to cut. Pick a bigger "
      "tap, or model the hole at the tap drill size.", r"nothing left for the tap to cut"),
    E("JM-W430", "Tap drill bigger than the modelled hole",
      "You chose to tap a hole modelled smaller than the tap drill: it's drilled at the tap drill size (the thread "
      "needs it), a little bigger than the model shows.", r"tap drill \(.*\) is bigger than the hole as modelled"),
    E("JM-W431", "Countersink cutter too small for the countersink",
      "A countersink cutter can only make a countersink smaller than its body, and the printed guide hole is the "
      "body's size. Pick a countersink at least as wide as the countersink at the surface.",
      r"it can't cut it, and its guide hole is that small"),
    E("JM-W432", "Too little thread to hold",
      "Fewer than 3 threads (or less than 0.4 x the diameter) of thread: a screw can strip it. Make the part "
      "thicker there, use a finer or smaller thread, or put a nut behind it.", r"thread \(.*threads\) - weak"),
    E("JM-W433", "Countersink on a face still under waste - done by hand later",
      "The countersink's face is uncovered only by a later cut (a step floor), too deep to countersink through the "
      "waste from the stock's top. The program lists it as a CSINK BY HAND step after that cut: centre the "
      "countersink in the drilled hole and go to the size.", r"still covered by waste - it can't be cut through"),
    E("JM-W434", "Reamer doesn't match the hole",
      "The reamer makes a different size from the hole in the model. Pick the reamer for the hole.",
      r"pick the reamer for the hole"),
    E("JM-W435", "Counterbore pilot won't go into the hole",
      "A counterbore's pilot runs in the drilled hole: this one is bigger than the hole. Pick the counterbore for "
      "the screw size, or drill the hole bigger.", r"pilot .* won't go into the"),
    E("JM-W436", "Counterbore pilot loose in the hole",
      "The pilot is much smaller than the hole, so the counterbore can wander off centre; only the printed guide "
      "holds it.", r"pilot .* is loose in the"),
    E("JM-W437", "Deeper than a hand tap reaches",
      "A hand tap's threads are about 3 x its diameter long, and its shank is too thick to follow into the thread. "
      "Get a long or reduced-shank (DIN 376) tap, or make the thread shallower. Go gently: small taps snap.",
      r"deeper than a hand tap's threaded length reaches"),
    E("JM-W438", "Countersink cutter angle doesn't match the model",
      "The countersink in the model has a different angle from the cutter: a flat-head screw won't sit flush. 90° "
      "for metric flat heads, 82° for inch.", r"won't sit flush"),
    E("JM-W439", "A printed locating peg had nothing to hang from",
      "The jig had no plastic over that hole, so a printed peg would have printed as a loose pin that locates "
      "nothing. It was left off: set Peg style to a loose pin (a drill shank through the jig), or make the jig "
      "thicker there.", r"printed locating peg had no plastic to hang from"),
    E("JM-W440", "Hole deeper than the end mill's flutes",
      "Past its flutes an end mill is a plain shank the same size as the hole: it rubs instead of cutting. Use an "
      "end mill with longer flutes (enter its flute length as Max cutting depth in the Tool library), or make the "
      "hole shallower.", r"deeper than the .* flutes cut"),
    E("JM-W442", "Holes picked in a Drill are drilled by a Tap / Ream",
      "Nothing to do - the Tap / Ream drills them (pilot or undersize hole first); take them out of the Drill.",
      r"drilled by a Tap / Ream operation"),
    E("JM-W441", "End mill too short to reach",
      "From its tip at the hole's floor, the end mill has to pass the bushing, take the shaft collar and still have "
      "about 15 mm in the chuck. Get a long-series end mill (enter its overall length in the Tool library), or set "
      "the jig's Bushing length to Short.", r"is too short to reach: the bushing"),
    E("JM-W443", "No slot or window through the tube's wall on this side",
      "Set the Filing guide's Direction to the side the slot faces (straight out through the wall at its middle), "
      "or delete it.", r"No slot or window through the tube's wall faces this side"),
    E("JM-W444", "A tube slot's outline couldn't be found",
      "The slot's window is left out of the sleeve. Check the slot goes right through the wall, or file it to a "
      "scribed line.", r"slot's outline couldn't be found"),
    E("JM-W445", "The window couldn't be cut in the sleeve",
      "Regenerate the jig; if it stays, file the slot to a scribed line.", r"window couldn't be cut in the sleeve"),
    E("JM-W446", "Window sleeve held only by the tube's end",
      "The sleeve stops on the tube's end but nothing stops it turning: line its window up with the roughed-out "
      "opening by eye, or give the slot round ends (drilled, a pin in one locates the sleeve).",
      r"window sleeve has no drilled hole to pin into, only the stop"),
    E("JM-W447", "Nothing locates the window sleeve",
      "The opening has no drilled hole to pin into and is far from the tube's end: line the sleeve up with the "
      "rough opening by eye and hold it, or give the slot round ends.",
      r"window sleeve has no drilled hole to pin into and is too far"),
    E("JM-W448", "A slot's ends lean (a wrapped slot)",
      "Its ends are radial (a Groove round the tube), so straight through at the outside edge would cut metal the "
      "part keeps near the bore. The window and the chain stop where the inside of the wall ends: file the rest of "
      "each end out to the scribed line on the outside by eye, tilting the file to follow the line.",
      r"ends lean - a slot wrapped round the tube"),
    E("JM-U501", "No jig job selected", "Select a jig job in the tree (or make one with New manufacture job / New modify job).",
      r"Select a jig job in the tree"),
    E("JM-U502", "No part selected", "Select the finished part (a solid Body) in the tree, then click New manufacture job (or New modify job for a part you have).",
      r"Select the finished part"),
    E("JM-U503", "The SVG couldn't be read", "Save it again as plain SVG and try again.", r"Could not read the SVG"),
    E("JM-U504", "Nothing usable in the SVG",
      "The drawing needs closed shapes: an outline and circles / shapes for holes.", r"Nothing usable in the SVG"),
    E("JM-U505", "No operation selected", "Select an operation in the tree first.",
      r"Select an operation in the tree"),
    E("JM-U506", "No jigs to show", "Add operations and click Generate jigs.", r"No jigs yet"),
    # ---------------------------------------------------------------- fallbacks
    E("JM-E900", "Other error", "Read the message; if it isn't clear, send a problem report."),
    E("JM-W900", "Other warning", "Read the message; if it isn't clear, send a problem report."),
    E("JM-X0000", "Unexpected crash",
      "Something inside Jig Maker failed. Copy the report (it names the code) and send it - the code says where."),
]
del E
BY_CODE = {e.code: e for e in CATALOG}


def classify(text, level="error"):
    """The code for a problem message (falls back to JM-E900 / JM-W900)."""
    found = CODE_RE.search(text or "")
    if found:
        return found.group(0)
    body = text or ""
    for e in CATALOG:
        if e.rx is not None and (e.rx.search(body) or e.rx.search(body.split(": ", 1)[-1])):
            return e.code
    return "JM-W900" if level == "warn" else "JM-E900"


def tag(text, level="error"):
    """'JM-E102 The stock has no shape...' - leaves an already-coded message alone."""
    if CODE_RE.search(text or ""):
        return text
    return "%s %s" % (classify(text, level), text)


def tag_all(messages):
    """[(level, text)] -> problems ('error' / 'warn') get codes; 'ok' lines stay as they are."""
    return [(lvl, tag(m, lvl) if lvl in ("error", "warn") else m) for lvl, m in messages]


def crash_code(exc=None, tb=None):
    """JM-X plus 4 hex digits from the exception type and the innermost Jig Maker function it went through -
    the same bug gives the same code on every computer."""
    tb = tb if tb is not None else (exc.__traceback__ if exc is not None else None)
    where = ""
    for fr in traceback.extract_tb(tb) if tb is not None else []:
        f = fr.filename.replace("\\", "/")
        if "/jigmaker/" in f:
            where = "%s:%s" % (f.split("/jigmaker/")[-1], fr.name)
    key = "%s|%s" % (type(exc).__name__ if exc is not None else "?", where)
    return "JM-X%04X" % (zlib.crc32(key.encode("utf-8")) & 0xFFFF)


def lookup(code):
    """Entry for a code ('jm-e102', 'E102' and 'JM-X1A2B' all work); None if unknown."""
    c = (code or "").strip().upper()
    if c and not c.startswith("JM-"):
        c = "JM-" + c
    if c in BY_CODE:
        return BY_CODE[c]
    if re.match(r"^JM-X[0-9A-F]{4}$", c):
        return BY_CODE["JM-X0000"]
    return None


def explain(code):
    e = lookup(code)
    if e is None:
        return "%s: not a Jig Maker error code." % code
    head = code.strip().upper() if e.code == "JM-X0000" else e.code
    return "%s - %s\nWhat to do: %s" % (head, e.title, e.fix)


def reference_markdown():
    rows = ["| Code | Problem | What to do |", "|---|---|---|"]
    rows += ["| `%s` | %s | %s |" % (e.code if e.code != "JM-X0000" else "JM-Xnnnn", e.title, e.fix)
             for e in CATALOG]
    return "\n".join(rows)
