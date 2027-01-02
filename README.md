# Jig Maker: a FreeCAD workbench

**Make "milled" metal parts with a 3D printer, a drill press and hand tools.**

Jig Maker works like FreeCAD's **CAM workbench**. You bring in your part, pick the stock, and program it with **the tools you own**. Instead of G-code, the post processor gives you **printed jigs and templates** plus a setup sheet that walks you through the job.

| CAM workbench | Jig Maker |
|---|---|
| Job: model + stock | **Jig job**: your part + your stock (bar, plate or tube; your own shape; or the part you're modifying) |
| ToolBit library | **Tool library**: your drill set, taps, reamers, countersinks, end mills, centre punch, Dremel bits and bushings, saws, files, sander, grinder and jigsaw |
| Operations | **Operations**: Cut to length, Saw cut, Drill, Tap, Mill (bushing), Chain drill, Ream, Countersink, Counterbore, Punch template, Dremel profile, Dremel pocket, Straightedge cut, Filing guide, Sander radius |
| Simulator | **Simulate**: removes each operation's material from the stock, then flags holes nothing drills and material still to remove |
| Post processor → G-code | **Generate jigs** + **Post process** → one folder (and a .zip of it, in Downloads by default): an STL per printed piece, a fit-test coupon, a printable setup sheet and a README of what to buy, with rough prices |

## What's new in 1.9.25: square and rectangular tubing, and wrapped slots

Slots and windows through the wall of **square or rectangular tube** are now planned the same bench way as round
tube: drill any round ends, Chain drill down the middle (straight through the flat wall, from a sleeve that slides
over the tube), break the webs, then file to the line in a **rectangular window sleeve** (Filing guide) pinned into
the drilled ends. Any wall, top, bottom or side, several walls in one job, slots open at the tube's end, the whole
length, or off-centre in the wall. Works in Modify too (a slot in a square tube you have).
- **Stock**: a square / rectangular tube part now gets **Square tube** or **Rectangular tube** from the catalog
  (its bore checked clear of the part), or a tube of its own size typed in (Custom shape) if no catalog size fits.
  Before, it got solid square bar and its bore was planned as a 37 mm deep "step" to chain drill out.
- **A window round a corner** (into two walls) can't be filed square to both from one sleeve: the advice says so
  and tells you to mark it out and cut it by hand.
- **Wrapped slots in round tube** (a Part Design Groove round the tube - radial ends, like a twist-lock track):
  straight through at the slot's outside edge would cut metal the part keeps near the bore, so the chain and the
  window stop where the inside of the wall ends; file the rest of each end out to the scribed line by eye
  (JM-W448).
- A block with a hole along it, a plate with a big window, a U channel or a block with a step across it is never
  taken for a tube.

## What's new in 1.9.24: slots and windows in round tubing

A slot or window through a round tube's wall is now planned the bench way, all from printed jigs:
1. **Drill the slot's round ends** at full width, through a Drill guide sleeve that slides over the tube.
2. **Chain drill** down the middle of the slot: a row of holes square through the wall (in two sleeves, every
   other hole in each, so a hole is never drilled beside one just made), kept a web clear of the end holes and the
   finish allowance inside the line. Break the webs with a small chisel or pliers.
3. **File to the line in a window sleeve** (Filing guide): a sleeve round the tube with a window the exact shape of
   the slot. A printed pin through the window into a drilled end locates it (one pin in a hole square to the wall
   holds a sleeve on a tube every way); pull the pins to finish the ends. A window with no round ends stops on the
   tube's end instead (JM-W446 / W447 say it can turn).

Add suggested plans it all (Cut to length, Drill, Chain drill, Filing guide, in that order), one side per way the
slots face - square to the tube, at any angle round it, or cut straight down beside the axis (it goes by the
slot's own walls). Works in Modify too (a slot in a tube you have). Fixed on the way:
- **A tube got solid bar as its stock** (the default stock never tried tube): a part with a bore down its axis now
  gets round tube - or a tube of its own size typed in (Custom shape) if no catalog tube fits.
- **Round stock was centred on the part's box, not its axis**: a slot the length of a tube (or a deep flat down a
  bar) gave stock a size up, off centre. **A tube shorter than it's wide** had its long side taken for the bar's
  axis (and was planned as a plate); the length block did the same.
- **A slot's round end in the far wall of a tube was drilled from the near side** - through the near wall.
  Open-sided holes (a slot's ends) now need a way in, like any hole.
- The chain drill never falls back to the plate's outline chain on a tube (it drilled at the tube's end).

Tested: tests/tube_slots.py, 33 ways to break it - along, across, both, square and wide windows, open at the end,
at 45 deg round the tube, top and bottom, through both walls, narrower than the chain drill, Ø10 x 0.5 to Ø100 x 5,
thick wall, inch tube, odd sizes, a cross hole beside it, one round end, three in a row, six round the tube, a
diagonal slot, chamfered ends, standing tubes, a slot the whole length, 2 mm from the end, a 25 mm long tube,
two side by side, a hole in its middle, Modify. 32 pass in the real FreeCAD (the six-slot tube is too slow for
the test machine there; it passes in the cloud), all 33 in the cloud; the regression suites all pass.

## What's new in 1.9.23: sizes, fits, more operations and more angles

Five more hours of testing in the real FreeCAD: the shape zoo at a quarter, half, twice and three times its size
and at 0.1 / 0.4 / 0.6 mm clearance (78 runs), countersinks, counterbores, taps and reams on 20 of its shapes (80),
the angled-hole grid with drills from Ø1.5 to Ø12 in plates 2 to 40 mm thick (85 more), and a bolt circle of 8
holes leaning in, a 24-hole plate at mixed angles, 6 radial holes round a tube, two angled holes in a knob.
Fixed from it:
- **Add suggested planned filing a knob's top and bottom to size** when two angled holes were picked in Modify:
  OCC's healing of the holes left the part "as it is now" 0.4 mm taller on top and 1 mm below. With only holes
  picked, the part before is never bigger than the finished part's box.
- **A small curved part rocked in a Cap** (a 19 x 13 mm pebble turned 10 deg+): a cap's datum walls touch a curved
  part at a point each. Auto gives free-form parts under 80 x the clearance across (20 mm at 0.25) a Clamshell.
- **A drill's tip hit the plug in a channel** (a cross hole drilled half way from each side, and an I-beam's): the
  relief along the drill's path through the plug now runs past the hole's depth by the drill's point.
- **Check job said a guide was missing** on a hole into a sloping face (a tilted block at twice the size).

Worth knowing (not bugs): a big Clearance on a small or oval part lets it turn in its jig - 0.4 mm on a 10 mm hex
bar lets it turn 8 deg, 0.6 mm on an egg 4 deg - keep Clearance small for small or nearly-round parts. Very large
organic parts (a 230 mm pebble) take minutes to build.

## What's new in 1.9.22: jigs that contour to any shape

A shape zoo of 39 parts (tests/shape_zoo.py, made by tests/zoo_make.py): plain stock, beams, tubes, fillets and
chamfers, revolved / lofted / swept "organic" parts (an egg, a vase, a knob, a finger-grip handle, a banana, a bent
rod, a J-hook, freeform blobs and pebbles), undercuts (a mushroom, an hourglass), a part modelled at an odd angle,
6 mm and 200 mm parts. Each gets a hole drilled in a Modify job and its drill guide built as a Clamshell and as
Auto, then checked like at the bench: valid pieces, no plastic in the part, plastic close round every surface a half
can reach, the part can't shift or twist (enough to move the hole 1 mm), and each half comes off without catching.
Plus tests/shop_jobs.py: 19 everyday jobs (a shaft collar's set screw, a hub's two set screws, a bolt circle, a
knob tapped in its bottom, a handle tapped at both ends, a cotter-pin hole, a tube drilled two ways, spacers, a
countersunk hinge leaf, inch tapped holes, rounded plate corners, a slotted bracket, a clevis, the pocket block,
and repairs: a hole drilled out, a stripped thread re-tapped bigger, a hole tapped in a bar's end, a new hole
through a rounded housing).

Fixed from them:
- **Clamshells round curved parts had plastic inside the part** (a ball: 165 mm3). The halves' cavities are built
  from slices; between two slices a curved surface keeps rising and stuck through the steps. Each step now reaches
  the next slice, and slices are added where the steps would stand more than 0.3 mm off a slope.
- **Organic parts' jigs took 5-10 minutes, or failed**: spline sections are flattened to fine polygons (within
  0.04 mm, grown past it); a slanted slice through a cone or cylinder (an ellipse or hyperbola) too - a cone on its
  side went from 3.5 minutes to 30 s. The jig's outside is built coarsely (it only sets the walls). A cap's room to
  push into its corner is made slice by slice instead of fusing the whole cavity with a shifted copy.
- **The halves split at the part's widest section**, like a mould's parting line (it was half way up): on a pyramid
  the slopes under the old split had no plastic on them.
- **A finger-grip handle's clamshell came out solid** - OCC "cut" 89 touching cavity pieces and took nothing out.
  The cavity is cut with its pieces as one, every result is checked (valid, no extra solid, something came out),
  and pieces that only touch are fused with a hair of overlap when that fails.
- **Modify mode couldn't drill into a curved face** (a cone's side, an ellipsoid: "the changes picked don't put any
  metal back"). Holes OCC can't heal are plugged instead, a little proud of the surface (room, never metal).
- **A countersink in thin sheet was planned from the wrong side** (a 3 mm hinge leaf's top countersinks from the
  bottom - it would have cut 117 mm3 into the part).
- **Round tube was picked by its outside only**: a 16 x 1.5 tube for a spacer with a Ø8.5 bore. A tube's hollow
  must clear the part now, and when none does it says so ("...it needs a wall of 3.8 mm. Use round bar and drill
  the bore"). A thick-walled spacer's bore (more than 30% wall) is a hole to drill, not the tube's own hollow.
- **A twisted bar got a Sleeve** (its sections all weigh the same): a sleeve needs the same shape all along now.
- **Two copies of one part in a file (or a part moved / tilted after making its job)**: a Modify job's jig was built
  round the *other* copy - a cache knew parts only by volume, area and face count. It knows where they are now.
- A crash (OCC itself, a segfault) building a cap's lid from a broken slice of its outside: open wires and bad faces
  are skipped.
- 1.9.21 was released with an empty package.xml (fixed on GitHub the same night); a test now checks it.

Then the whole lot in the real FreeCAD 26.3 (OCC 8.0.2) - 76 of the zoo's 78 jigs, all 19 shop jobs, and the
existing test suites - which found:
- **A bent rod's jig never finished** (over 3 minutes a half): touching slices of its outline weren't merged, so
  they piled up - 995 pieces by the 130th slice, each union slower. Merged, the jig takes about a minute.
- **A lying cone ran out of memory** (over 3.5 GB) and then came out "unorientable": every 2D step carried
  FreeCAD's naming history with it, and removeSplitter (the tidy-up after a boolean) can break the very shape it's
  called on in this OCC. Slices are history-free now, and the tidy-up runs on a copy and is dropped if it breaks
  anything; a broken jig piece is repaired if the repair keeps its surface.
- **Organic jigs were slow**: a finger-grip handle's 92 cavity slices fused "invalid" and were cut one at a time
  (49 s a cut), a lying mushroom's 58 fused in one go ran past 3 minutes. Tidied, and fused in pairs: a minute.
  Slices within 0.01 mm of a circle stay circles.
- **Check job took over half a minute on a contoured jig** (its wall-thickness rays): now under a second.
- The grip handle still fails one bench check: its oval section turns about 5 deg in a 0.25 mm-clearance cavity
  before it binds, moving the hole about 1 mm. That's the clearance, not a bug - use a smaller Clearance for
  nearly-round parts, or a key pin.

And drilling at an angle - tests/angles.py, 34 cases: 10-60 deg every which way, compound angles, converging holes,
one breaking out of a side, 2 mm sheet, from below, round bar, tube wall, square to / into a slope, tapped, steel
bushings, Modify on a bracket, a bar and a pebble. Each checks the guide bore is on the hole's axis, the drill's
whole path is clear, how far it's guided and the gap to the part. All 34 pass in the real FreeCAD after:
- **A tilted guide left plastic across the drill's path**: the bore was measured along its axis, but the jig's top
  is higher on the uphill side - 0.3 mm3 at 30 deg, 2.8 at 45, up to 9 at 60, right where the drill goes in. The
  bore and boss now run on by radius x tan(tilt) at each end.
- **Check job said steep guides were missing** (45 deg and up): it now also looks higher up a tilted guide.

## What's new in 1.9.21: hex bits and holes on a slanted flat

- **A Custom drill direction squares the part up in the jig.** A hole on a face that isn't square to X / Y / Z (a
  hex bit's flat, 30 degrees round) left the part lying at an angle inside the jig's frame: a 6.35 mm hex bit sat in
  a 22 x 15 mm box. Auto then picked a Cap, and the Cap came out broken (JM-E111) after minutes of work. The frame
  now turns about the drill until the part's straight edges line up with it.
- **A sleeve for bars that are only the same near one end.** Auto made a Sleeve only for a bar with the same
  section all along. Now a hex bit, or a stepped shaft drilled near its big end, gets one too: a block with a
  tunnel the bar's shape, slid on up to the end stop. Conditions: the stretch the sleeve covers never gets bigger
  than the end the bar goes in by, at least half of it is the full section, every hole starts on that full
  section's outside, and the section isn't round (a round tunnel can't stop the bar turning, so a round shaft with
  a flat keeps the clamshell that holds the flat).
- **The sleeve's end stop is at the end nearer the holes**, and its tunnel is shaped from just the stretch it covers.

## What's new in 1.9.20: a workshop day of modifying parts

Ten parts you already have, each with an everyday change, run end to end in the real FreeCAD 26.3 (tests/workshop.py,
PartDesign Bodies with real Hole features): two holes drilled in a plate; an M6 hole drilled and tapped; a plate's
whole top ground down 1 mm; a tab ground down; an edge re-chamfered (by picking it, and with a copy of the part as
it is now); a shaft shortened, flatted and tapped; a bracket's corner cut off plus a new hole; counterbores on holes
it already has; a V-groove. Fixes from it:

- **"Extra metal now at the [side] : [length]"** - the Stock panel row that was *Longer now*. The same row covers an
  end to saw off and a face to grind or file down; the changes list says *1.0 mm extra at the top - to come off*.
- **Cut to length on a part you have, extra at one end only**: the length block has one socket - the finished end
  goes down, untouched, and all the extra comes off the other end. (It used to split the extra between both ends,
  cutting the end that was already finished.)
- A slot or flat whose floor has a hole through its middle: the two saw cuts down its walls were taken to free the
  whole slot (the check looked only at the middle of each face - in the hole), so the Filing guide after them had
  "no stock above it" (JM-E110). Every face is now probed all over.
- **Clamshell drill guides**: the check looked for the guide holes where the halves are *shown* (10 mm apart, *Show
  halves apart by*), so a clamshell at that default called every guide hole missing (JM-E112). It closes them up
  first. This was there since 1.3 - the tests all had the gap at 0.
- A clamshell round a bar with a flat could come out with a loose bar-shaped lump in its top half and a guide-hole
  column 1.8 m tall (OCC 8.0.2 cutting two overlapping cavity solids at once). They're cut one at a time.
- A Modify job's shop steps start under **Get ready** (clean and deburr, try each jig on), not under Cut to length.

## What's new in 1.9.19: every operation in Modify mode

All 16 operations now work in a Modify job, each tested on a part you're changing (tests/rework.py
`modify_op_*`, in the cloud and in the real FreeCAD 26.3) and from its own toolbar button in the FreeCAD window:
Drill, Chain drill, Tap, Ream, Countersink, Counterbore, Mill (bushing), Punch template, Dremel profile, Dremel
pocket, Filing guide, Straightedge cut, Blank template, Cut to length, Saw cut and Sander radius.

- **"Longer now"** in a Modify job's Stock panel (*Longer now at the [side] by [length] - Set*): the part you have
  carries on past the finished part's end there - an end you'll saw off. With it, Cut to length works on a bar you
  have, and a Blank template cuts a plate you have down to size (longer at two sides). Add suggested saws the end
  off like any other change. Listed with the changes; Drop takes it away.
- Cut to length and Blank template are back in a Modify job's More operations.
- A flat-bottomed hole is picked whole (its floor came apart from its wall, so the part as it is now couldn't be
  worked out - JM-E118).
- A hole picked in a Drill that a Tap or Ream also takes is left out of the Drill (JM-W442): the Ream drills its own
  undersize hole first, and drilling it full size first broke the guide (it failed in Manufacture jobs too).
- Fixed: the hole finder could hand back another shape's face names - the same solid with its faces numbered
  another way (a Modify job's worked-out part, then the next job's part) shared a cache entry.
- A Modify job's Cut to length with nothing to cut off points to Longer now, not to a bar's length allowance.

## What's new in 1.9.18: two modes - Manufacture and Modify

Every job is now one of two kinds, chosen by the button you make it with:

- **New manufacture job** - making the part from stock, as before.
- **New modify job** - changing a part you already have. Model the part as it will be (add the hole, the notch,
  the pocket...), select it - or click a face of what you changed - and click. The Stock panel opens for you to click
  each change on the part:
  - a hole's wall takes the whole hole; a countersink's cone just the countersink (the plain hole is already
    there); a counterbore's wall the counterbore; one wall of a notch, slot or pocket (or one side of a V-notch) the
    whole of it; a chamfer or a rounded corner is a face of its own;
  - click a picked one again to drop it; the list says what each change is;
  - **what comes off shows red** on the part as you pick (clicks go through it);
  - the part as it is now is worked out from your picks (FreeCAD's defeaturing): no copy to make, only what you
    picked is cut, and holes you modelled but didn't pick count as already there.
  Picks follow the model: edit it and they're found again by shape (a hole made bigger too); if one is gone,
  Check job says so (JM-E117).
- A Modify job's Stock panel offers only what fits it (your picks, a copy of the part as it is - Existing solid -
  or ticked holes), and More operations leaves out Cut to length and Blank template. A Manufacture job's panel
  leaves the Modify choices out.
- **Fit check:** a Modify job's steps start with trying each jig on your part - it should go on without forcing
  and sit flat; if not, your part isn't quite like the model.
- **Check job says** what it compared with, when there's nothing picked yet (JM-E116), when a pick can't be put
  back - an end sawn shorter has nothing to rebuild it from: use Existing solid with a copy (JM-E118) - and when
  the part as it is changed after the jigs were made (JM-W210).
- Fixed on the way: More operations... failed when FreeCAD handed it the item clicked ("Activated() takes 1
  positional argument"); a closed Stock panel kept listening to clicks; "tick the holes it already has" clicks on
  the part didn't tick anything.

Tested: 12 Modify cases (tests/rework.py) and 3 on real PartDesign Bodies (tests/rework_pd.py), in the cloud and in
the real FreeCAD 26.3 - and in its window: New modify job with a face clicked, more picks in the panel, the red
preview, Add suggested, Generate jigs, Check job, save and reopen.

## What's new in 1.9.17: modifying a part you already have

Tested with a new suite of 35 jobs on parts you have (tests/rework.py) and 7 made the PartDesign way
(tests/rework_pd.py): a drilled plate, an L bracket, square and round bar, a U-channel, a rectangular tube and a
STEP import, each getting the changes you'd make at the bench, plus the setup mistakes. All pass in the real
FreeCAD 26.3, and in its window: Edit > Duplicate selection on a Body, change the copy, Existing solid in the
Stock panel, Add suggested, Generate jigs. Fixed:

- **Add suggested plans the change, not just new holes.** With Stock = Existing solid it compares the finished
  part with the part you have and programs only what's different: notches, steps and rebates, slots and windows,
  pockets, an end sawn off, rounded or chamfered corners, a V-notch, a flat on a round bar. Before, a part you have
  only ever got its new holes - a notch got nothing at all.
- **Straight new edges are sawn in a flush-cut block** (a corner notch, an end sawn shorter) - no straightedge
  tool to measure. Sloped faces (a V-notch, a chamfer) go in a block that holds the part tilted, so you saw
  straight down to the line; a thin one is just filed flush.
- **Existing holes are left alone** - unless the finished part changes them: drilled out bigger, a countersink
  or counterbore added, or (with the original Body as the before) a plain hole made Threaded. A threaded hole the
  part already has isn't tapped again.
- **Countersinking an existing hole** sank the cutter from the bottom of the new cone - 4 mm into the part.
- **Setup mistakes are said plainly**: a before copy that was moved, or a finished part with added metal
  (JM-E115 - Jig Maker only takes metal away, and nothing is suggested until it fits); before and after the same
  (JM-W208, "nothing to cut"); a plain copy as the before of a part with threaded holes (JM-W209 - it can't tell
  whether they're tapped yet).
- **The Stock panel picks the part as it is now by itself** when you choose Existing solid, and its list shows
  whole parts only - the features inside a Body (a Pad is the part before its later features: picked by mistake it
  was a part with no holes yet) are gone from it.
- **Saw blocks for a tilted part fit**: the socket was up to 0.4 mm too small along a slanted bar, and on a drilled
  bar it couldn't be made at all (the job fell back to slow saw fences - a V-notch took 80 s, now 6 s).
- A part you have from a STEP file with modelled threads: planning took over 10 minutes, a drill guide over 2 -
  now about a minute each.

### Modifying a part you have

1. Model the part as it will be: add the holes, pockets, notches to your Body.
2. Select it (or click a face of one of the changes) and click **New modify job**.
3. Click each change on the part - one face of each is enough. What comes off shows red. OK.
4. **Add suggested operations** (or Auto-program), **Generate jigs**. Only what you picked is cut, and the jigs sit
   on your part as it is now.

An end you'll saw off, or a face you'll grind down, can't be clicked (the extra metal isn't on the finished part):
say it in the Stock panel - *Extra metal now at the right : 20 mm*. (Or keep a copy of the part as it is now - Edit > Duplicate selection - and pick it in the
Stock panel as Existing solid.)

## What's new in 1.9.16: every kind of Hole, U-channels and V-notches

Tested with a matrix of 55 PartDesign Hole cases in the real FreeCAD 26.3 (tests/hole_matrix.py): plain,
stepped, reversed, on an angled face, through a tube and in patterns, with every thread standard and every
counterbore / countersink screw standard FreeCAD offers. 52 pass; 3 are known limits (below). Fixed:

- **Threaded holes are tapped, not countersunk.** A threaded Hole with a modelled countersink was read as a
  countersink only, and Add suggested skipped the tap. Threads in Polar / Linear / Mirrored / MultiTransform
  copies are tapped too, NPT is read by name, and angled holes are tapped along their own axis.
- **Threads Jig Maker can't tap are said so**: left-hand, British (BSP / BSW / BSF) and tyre-valve threads get a
  note to cut them by hand instead of a wrong tap.
- **The tap drill is named from your drill set** - "not in your set" when you don't have it.
- **Counterbores for every ISO screw size**: metric end mills 2-20, 22, 24 and 25 mm are in the tool library (an
  ISO 4762 + washer M6 counterbore needs 15 mm). Saved libraries get the new sizes.
- **A hole through both walls of a U-channel** makes an E-shaped drill guide: plastic in front, in the channel and
  behind, with the bore open the whole way. It used to warn "0.00 mm of metal" (JM-W425) because it plugged the
  gap between the walls.
- **A V-notch sawn into a bar** says the right depth - a 5 mm deep notch read "saw 31.8 mm deep" - and names the
  slant: "from the top-right, 45 degrees off vertical".
- **Negative lengths in inch jobs** are converted too.
- Faster checking on parts with many holes or a big pocket.

Known limits: a Counterdrill Hole needs a cutter you'd buy for it; a tapered Hole isn't read as a hole; a blind
hole square to a sloped face gets a guide that doesn't reach the face.

## What's new in 1.9.15: inches all the way through

Tested in the real FreeCAD 26.3 window with FreeCAD set to inches and a brand-new profile (the 1/4" x 1" bar
sample, from job to exported jigs). Fixed:

- **Jig Maker follows FreeCAD's units** until you pick its own in Settings: with FreeCAD in inches a new job is
  in inches (it started in mm).
- **Inch jobs say it in inches** in FreeCAD as on the setup sheet, with the inch size first and the mm after it
  in brackets - `0.059" (1.5 mm)`: the length block's notes, every jig's notes and pin notes, Check job's
  "Not programmed" list and the simulation's hole list (`Ø0.128" THRU @ (0.500, 0.500, 0.125) in`), the hole lists
  in the panels, the tap and reamer suggestions, and the sheet's accuracy and clearance lines (a range too:
  `0.004-0.008" (0.1-0.2 mm)`). Printer settings stay in mm (nozzle, layers, hole compensation) - printers are set
  up in mm.
- **Add suggested drills the holes your own operations don't.** One hole drilled by a Drill operation of your own
  stopped the suggestions drilling any of the others - ticking "Drill the 4 hole(s)" added nothing, and Check job
  listed three holes as not programmed. Your operations keep their holes; every other hole gets a suggested Drill.

## What's new in 1.9.14: parts from other CAD programs (STEP)

A clamp block made the way SolidWorks, Fusion or Onshape hand a part over (tests/step_part.py,
tests/data/step_clamp.step): Y-up and away from the origin, faces split in halves, modelled M8 and M6 threads as
swept spline faces, M5s drawn at the tap drill, an M6 drawn at the full 6.0, counterbores, a countersink, rounded
corners and 0.5 mm edge chamfers. Imported with File > Import in the real FreeCAD 26.3 window and taken all the
way to the STL files. Both modelled threads are read and tapped by themselves, all 8 holes are found through the
split faces. Fixed:

- **Jobs on parts with modelled threads are much faster** (6 min -> 70 s for the whole test). Filling the holes to
  picture the blank left the thread grooves in, so every slice and boolean after it worked through 200 spline
  faces; threaded holes are now filled out to the thread's full size.
- **A through hole threaded end to end is tapped from the side it's drilled from.** It went by the way the
  hole happened to point in the file: the Y-up part had its M8 tapped from the bottom (an extra setup) while
  everything else went in from the top.
- **Small chamfers all round a part are filing, not a missing operation.** 0.5 mm chamfers round the top and
  bottom joined the rounded corners into one ring of waste, and Check job asked for a Saw cut, Chain drill or
  Dremel pocket for it (JM-W204). It now says to file the edges, as it does for the corners alone.
- **Suggestions right after a job is made from a script or macro** include the cut to length again: FreeCAD
  hadn't built the stock yet, so it was quietly left out. (From the toolbar this didn't happen.)

## What's new in 1.9.13: a real part that needs every operation

A mounting bracket modelled in PartDesign the way you would (sketches, a Pad, Pockets, Hole features: threaded,
countersunk, counterbored, flat-bottomed, drill-pointed) that needs all 16 kinds of operation
(tests/pd_bracket.py), driven through the real FreeCAD 26.3 window and checked end to end. Fixed:

- **Pressing OK on a panel is fast again in a big job** (6.5 s -> 0.1 s on a slow PC for the last operation of
  the every-operation sample). Only the operations that read the one you changed recompute; a panel writes only
  the fields you changed.
- **Countersinks read their real angle.** A PartDesign countersink came out as -90 degrees, so no 90 degree
  countersink matched and an 82 degree inch one was picked with a "screw won't sit" warning.
- **A step at exactly half the thickness** (a tenon) no longer confuses the outline: it showed up as a second
  window, or the outline was missed - no Dremel profile suggested.
- **Straightedge templates:** they come down to a step already sawn (they floated over a tenon); they keep their
  locating lips (OCC could return a "valid" union smaller than the template - lips and half a pad gone); a tied
  template must still hold every pad; a broken pad over a curve is rebuilt.
- **Chain drilling round the outline skips corners a file takes off** (it put two holes in a 10 mm corner the
  straightedge cuts, where the guide had no plastic to steer them).
- No more "Wire is not closed" lines in the Report view.

## What's new in 1.9.12: the real FreeCAD window, tested

The whole interface was driven inside a real FreeCAD 26.3 (every command, every operation's panel, OK / Cancel,
picks on the part, the dialogs, saving and reopening), and every test suite ran there too - all 233 cases pass.
Fixed:

- **Tap, Ream, Countersink, Counterbore, Mill (bushing), Dremel and Straightedge panels open from the toolbar.**
  A new one with no tool yet crashed as its panel opened, so you got the operation in the tree but no panel.
- **The tool follows the holes you pick.** Add a Tap and click a 5 mm hole: it becomes an M6x1 tap (it used to keep
  the first tap in the list, M1.6). Holes selected before the command do the same; a tool you choose yourself
  is never changed, and only a tool you chose or OK'd is remembered for the next operation.
- **Cancel on an operation you just added removes it**, like any FreeCAD feature you cancel straight away.
- **Blind drilled holes with a drill point** are no longer taken for flat-bottomed holes (that asked for an end
  mill and a steel bushing you don't need). FreeCAD can't sample the zero-length edge at a cone's tip, and the
  whole cone was skipped.
- **Check job is ~5x faster** (87 s -> 17 s on the every-operation sample) and stricter: it measures the drill's
  path exactly instead of testing a point every 1 mm, so a wall under 1 mm thick in a guide hole is caught. It
  also no longer calls a blocked hole "ok" because another hole sat 6 mm along (that search is for bed tiles only).
- No more harmless-but-noisy error in the Report view every time a Jig Maker panel opened.

## What's new in 1.9.11: tested against real FreeCAD 26.3

Every test suite (232 cases) was run inside a real FreeCAD 26.3 on Fedora, not just the stand-in used for quick
testing. What that turned up, now fixed:

- **Modelled threads (imported STEP)** no longer get a phantom "saw to size" step and empty saw-block jigs.
  FreeCAD's quick bounding box bulges ~1 mm around helical faces; stock, saw lines and spacers now use an exact box
  whenever a part has spline / helical faces or edges.
- **Round bar with cross holes**: the stock is centred exactly (the quick box read 0.008 mm proud, enough for the
  simulation to report metal cut off the part).
- **A newly added operation updates the ones it affects.** Add a Mill (bushing) or Tap after a Drill and the Drill
  now leaves that hole to it straight away (it used to keep drilling it until you recomputed it by hand). Adding,
  deleting, moving or changing any operation marks the rest of the job for recompute.
- **Tiled jigs** (bigger than the bed) keep each joint 2 mm clear of the pockets inside, so no tile gets a sliver
  of plastic a few tenths thick.
- **Tool library** edits are picked up even when saved twice in the same second.
- Uses FreeCAD 26.3's `getGlobalPlacementOf` (the old `getGlobalPlacement` is deprecated and goes in 27.2), with a
  fallback for older FreeCADs.
- Tests build real PartDesign Pad / Pocket / Hole features when run inside FreeCAD (a threaded Hole reads
  "M8x1.25", and its tap is found).

## What's new in 1.9.10: jigs put the part where the model has it

Every jig was set up on a simulated bench - the part as it is at that point of the job, pushed home the way the
sheet says, the real tools, bushings, sleeves and pins - and moved until something touched. What it found, fixed:

* **Angle, channel, tube and round bar are pushed home too.** A sleeve or cap on anything but a plain rectangular
  bar used to grow its cavity evenly, so the part could sit anywhere in 0.5 mm and the holes came out up to
  0.25 mm off. Now the datum walls touch the part's own outermost face (or a round bar's side) and the clearance
  is all on the far side - the same as a rectangular bar. The same for a plate already sawn, and for jigs pinned
  into earlier holes: along the pins' own axis the part still slides, so that way is pushed home too.
* **Round parts get a key pin.** A round bar in its sleeve, or a disc in its cap, can turn: with two or more holes
  off its axis nothing held the angle between them. The sheet now says: drill N01 first and leave a drill shank in
  it while you drill the rest (if that hole is tapped too, pull the shank to tap it last).
* **Straightedge templates locate.** The outline cut used to leave loose corner pads with nothing to locate them.
  Each pad now has lips down the stock's edges it reaches (only the factory edges on a hand-cut blank), and where
  it prints cleanly they're tied into one piece by a ring above the plate (a steel straightedge lying on the part
  passes under it). A pad that reaches no edge it may locate on is named on the sheet: line it up by eye.
* **Punch template + drill guide for the same holes:** the punch marks only start them - the drill guide drills
  them (the in-process part no longer shows them drilled freehand, which left the guide drilling air).
* **Filing cradles seat the bar.** The cradle's cavity was grown evenly, so a bar lay a clearance low and the
  flat came out 0.25 mm too deep; it now sits on the floor and against the end stop where the model has it.
* **Filing and Dremel templates with no holes to peg into** get lips on the part's sides that the cut never
  touches (a slot in the middle of a bar leaves all four), instead of only a warning.
* **A cap that came apart.** A cap following the stock's shape round a step or boss could split into its plate
  and four loose walls (a chain-drill guide from the side of a stepped block printed as 5 pieces per pass). It
  now falls back to a plain box round the same area, in one piece; the workflow tests check one solid per piece.
* **Big guide holes print upright.** Sleeves used to print on their side to avoid bridging the roof, so bushing
  pockets and counterbore guides of 12 mm and up came out sagged. They now print standing: the roof bridges
  (up to 45 mm, fine with the fan on) and gets 0.3 mm of room to sag into.

## What's new in 1.9.9: milling, gone through end to end

A full workflow and a bug hunt on Mill (bushing) - a motor-mount plate with counterbored screws and two pockets,
plus deep, shallow, tiny, side-on, step-floor and pocket-over-a-thread parts.

* **Mill guide pegs fixed.** A thick, hollowed cap (every mill guide - the bushings make it tall) lost the plastic
  over its printed locating pegs, so they printed as loose pins that located nothing. Now they hang from a solid
  pad; a peg that ever has nothing to hang from is left off with a warning (JM-W439). This was true of any thick
  cap jig with printed pegs, not only mill guides.
* **Pegs reach past counterbores.** A peg into a counterbored hole stopped 0.5 mm into the hole under the
  counterbore; it now reaches its full length into the hole itself.
* **The mill steps say what to do at the bench, in order:** the jig and part move together from hole to hole (and
  how to re-line each bushing up with the spindle), motor off while setting the depth, the collar goes on the
  shank before the end mill goes down through the bushing, unlock the quill before plunging, lift out to clear
  chips.
* **End mill lengths.** The tool library now has each end mill's flute length and overall length (standard short
  end mills filled in; enter your own). A hole deeper than the flutes (JM-W440) or deeper than the end mill can
  reach past the bushing, collar and chuck (JM-W441) says so.
* **Drilling out stops 0.4 mm short of the floor**, so a depth stop that's a little off can't leave a drill-point
  mark below the finished floor; a shallow spot face isn't drilled out at all (the drill would have gone through
  its floor).
* **Common-sense order:** a pocket in a step floor is milled after the saw uncovers the floor (4 mm from the
  floor, not 12 mm from the top of the uncut stock); a pocket over a tapped hole is milled first - drilled out,
  since nothing's drilled there yet - and then the hole is drilled and tapped from the pocket's floor, with only
  the real thread counted for the tap's reach.
* **No counterbore whose pilot won't fit.** A pocket over a tap drill hole no longer gets a screw counterbore
  whose pilot is too big for the hole; it goes to the end mill.
* **A mill with nothing to do from its side** says which side the matching hole is on ("there is one from +X
  (Right)").
* **Shaft collars from McMaster-Carr** in the README buy list, next to each end mill.

## What's new in 1.9.8: steel bushings sourced from McMaster-Carr

* Every steel bushing (the mill guide's insert, and steel drill bushings if you choose them) now says which
  McMaster-Carr family to buy from - *Press-Fit Drill Bushings* (headless, type P) for inch tools, *Metric Press-Fit
  Drill Bushings* (headless, DIN 179) for metric - with the bore, OD and length to pick, and a link to McMaster's
  listing of that bore. In the README's buy list and as a link in the setup sheet's bushing table.
* The README says to buy exactly the OD listed: the jig's press-fit hole is made for it. If a link ever shows
  nothing, the family's catalogue page is listed too.
* Part numbers aren't stored (McMaster changes them); their bore filter stays put, and shows the price.

## What's new in 1.9.7: fewer jigs, less plastic, round bar that can't turn

A pass over the whole workbench for home shop sense: how many jigs a part takes, how much filament, how many
setups, and what the walk-through asks. Three new everyday test parts (a shaft with a D-flat and a cross hole, a
plate with rounded corners and a slot, a linkage arm with round ends) found most of these.

* **Reamed holes share the drill guide.** Drill and ream in one setup (new *Same setup* setting, on by default): one
  guide hole, a printed drill sleeve, then a printed reamer sleeve in the same hole without unclamping. It used to
  make a second jig just for the reamer.
* **Filament estimate counts your infill.** Jigs print with walls plus infill, not solid: the estimate (and the
  README's filament total) now uses 4 walls and your infill (new *Infill you print with* setting, 25 % to start).
  The bracket test part's jigs: about 226 g, not 338 g. The setup sheet and README say the slicer settings.
* **Round bar: the flat comes first.** A round bar has nothing to stop it turning, so the flat is the first datum:
  cut to length, then the flat (sawn at its shoulder, filed in the cradle), then the holes. The drill guide's cavity
  holds the flat, so a cross hole comes out square to it. The drill guide on a bar with a flat is a two-piece
  clamshell that sits flat (a cap left it rocking on the table).
* **Flats on round bar:** the bar's end face beside a flat isn't sawn any more ("nothing to saw there"); the saw no
  longer warns that the floor is still attached when the filing step right after takes it off; the filing cradle no
  longer calls a flat on round bar "closed in on every side"; and it tells you to turn the bar so the saw cut is on
  top.
* **Rounded or chamfered corners go straight to the file template** when each corner is only a little metal (up to
  about 300 mm³): no Dremel router pass and no router template.
* **Slots:** the walk-through asks about a slot's round ends as slot ends (drill or skip - not tap or ream), the
  chain drill runs one row down a narrow slot's middle, and it doesn't drill the already-drilled ends again.
* **Round ends on holes can be sanded on a pivot:** the walk-through offers *Sand the round ends on a pivot (disc
  sander)* when every round end has a hole at its centre. Both ends of a linkage arm use one plate and one setting;
  the sheet says what to use as the pin (the shank of a drill bit that size).
* **Fixed:** a drill guide on a bar with a flat could take many minutes (or end up with the bar solid inside the
  jig); the menu's *Run workflow tests* no longer needs anything FreeCAD doesn't ship to build its threaded parts.

## What's new in 1.9.6: fixes from a full workflow run

A fresh test part run end to end (a bracket with a step, a modelled M6 thread, a countersunk hole in the step's
floor, a reamed dowel hole and an M4 tapped hole in the end): walk-through, jigs, export, and every check on the
jigs and the finished part.

* **A hole that breaks into another hole inside the part** (the M4 from the end ran into the M6) was taken as open
  at both ends: it was programmed from the *other* end of the part, drilling 50 mm through solid metal. An end now
  only counts as a way in if a drill can reach it from outside; from the side that can, it's drilled just deep
  enough to break through.
* **Filing the bar to size** now files right across the bar, like sawing to size since 1.9 - a filed side's stop
  posts used to stand on a 0.6 mm rim that prints weak.
* **A countersink in a step's floor** is put after the saw cut that uncovers the floor, so it's guided like any
  other (it used to be a "countersink by hand" step listed before the saw cut).
* **The fit-test coupon is small now:** up to 4 hole sizes spread over the range, 6 mm thick (it had a hole for
  every guide, the 16.5 mm countersink body too: 160 x 75 x 12 mm, about 155 g).
* **Faster:** an operation looks up its holes once per recompute (on a part with a modelled thread, a countersink
  looked them up again and again - the run took over 20 minutes before it got anywhere).

## What's new in 1.9.5: bug hunt on the new features

* **Stepped holes with two threads** (an M8 from the top, an M5 up from the bottom, a neck between): both are
  tapped, each from the end its thread starts at. The M8 bore used to be taken for a counterbore of the M5 hole
  (a counterbore would have cut the thread), and the M5 was never tapped.
* **A modelled thread under a counterbore** (a recessed stud hole) is tapped without asking, from the counterbore's
  side. It used to be skipped.
* **Too deep for a hand tap** (JM-W437): a hand tap's threads are about 3 x its diameter long, and its shank won't
  follow into the thread - an M3 tapped 25 mm deep now says to get a long or reduced-shank tap.
* **Countersink angle** (JM-W438): an 82° cutter on a 90° countersink (or the other way) is flagged - a flat-head
  screw wouldn't sit flush.
* Tried and fine: Auto-program run twice (same program, nothing doubled), nonsense answers, a reamed hole plus a
  chain-drilled pocket from the walk-through, a thread on a 30° axis (left alone), changing a saw cut's Finish
  after generating, the walk-through with nothing to ask, Cancel, a Tap panel with no tool or holes.

## What's new in 1.9.4: an audit of the whole chain

I went through every operation looking for logic that's wrong in the shop, with test parts for each. Fixed:

* **Tap drills by thread percentage.** The drill from your set nearest the chart's tap drill that still leaves a
  60-83 % thread is used, so 13/64" for 1/4-20 instead of "buy a #7". Taper pipe threads (NPT) keep the chart size.
* **Modelled threads that stop short** (a thread over the top 6 mm of a longer bore) are tapped only that deep, not
  through, and the bore is one hole (it used to split into two, both tapped).
* **Too little thread to hold** is flagged (JM-W432): under 3 threads or under 0.4 x the diameter (M6 in a 2 mm
  plate). Waste still to come off over the face doesn't count.
* **Blind taps** say to start with a taper or plug tap and finish with a bottoming tap; **NPT** says to stop by
  feel, not at a depth.
* **Countersinks and counterbores on a face that's still under waste** (a step floor, sawn later) used to be
  measured from the bar's top: the countersink ended up in the waste and was lost. Now a counterbore goes deeper by
  the waste; a countersink goes deeper while the cone still fits the cutter, or else is a **CSINK BY HAND** step
  after the cut that uncovers the face (JM-W433).
* **Countersinking a tapped hole** says to run the tap back through by hand for the burr.
* **Reamers** get a drill that leaves 0.1-0.4 mm to ream (it took 0.5 mm with 0.5 mm-step drills), or it says which
  drill to buy; a reamer that doesn't match the hole is flagged (JM-W434).
* **Counterbore pilots** that won't go into the hole (JM-W435) or rattle in it (JM-W436) are flagged; "nothing to
  do" says which counterbore size the model needs.
* **Clearance holes are never drilled undersize:** when the nearest drill is more than 0.1 mm under the hole, the
  next size up (up to 0.4 mm over) is used - a 3.2 mm M3 clearance hole gets 3.5, not 3.0.
* **Measured threads match more tightly** (pitch within 4 %, major within 0.15 mm), so M5x0.8 and #10-32 can't
  both "match".
* **The walk-through:** skipping a countersunk or counterbored hole no longer leaves its countersink or counterbore in
  the program.
* The README's "enough for N parts" counts a kerf and the first squaring cut.

## What's new in 1.9.3: countersink cutters that fit

* **A countersink cutter too small for the countersink now says so** (JM-W431). A cutter can only make a
  countersink narrower than its body, and the printed guide hole is the body's size - so a guide hole narrower
  than the countersink meant the cutter you'd picked couldn't make it.
* **A new Countersink operation picks a cutter wide enough** for the countersinks on that side (their angle, the
  smallest body at least as wide), instead of the last one you used.
* **More countersinks in the library:** the sizes McMaster-Carr sells - 90° 6.3 to 25 mm and 82° 1/4" to 1".

## What's new in 1.9.2: tap any hole you can drill

* **Any hole you can drill can be tapped.** Auto-program offers "A threaded hole" for every hole (not only ones
  already at a tap drill size), with the threads closest to that hole first in the list. In a Tap operation,
  untick Auto and tick any hole (or click it on the part): it's drilled at the tap drill size and tapped. The
  hole as modelled counts as made (it stands for the threaded hole).
* Two new warnings for sizes that make no sense: JM-W429 (the hole is as big as the thread, nothing to tap) and
  JM-W430 (the tap drill is bigger than the hole as modelled, so it's drilled bigger than the model shows).

## What's new in 1.9.1: the thread picture in the Tap panel, the tap picked for you

* **Tap operation → Thread box.** When a hole the tap works on has a modelled thread, the Tap's own panel shows
  the same 2D section as Auto-program: the measured pitch and diameters, and the tap's major diameter in orange.
  A green tick says the tap fits; a red cross says by how much it's off and names the closest tap you have.
  **Use the tap that matches this thread** switches to it in one click. With more than one threaded hole, click
  one in the hole list to see its thread. The hole list marks holes with a modelled thread.
* **A new Tap operation picks its tap by itself** when the part has modelled threads on that side: the tap most
  of them match, instead of the last tap you used.

## What's new in 1.9: Auto-program asks, and modelled threads are measured

* **Auto-program is a walk-through.** Instead of programming everything in one click, it asks about each thing in
  turn in the task panel, and lights up the faces it's asking about on the part:
  * **each side of the stock and each step:** saw it then file it flush (exact), saw it only (left as sawn), file it
    down (no saw), or skip it;
  * **each group of holes:** a plain drilled hole, a threaded hole (pick the tap from a list, closest first), a
    reamed hole, or skip them;
  * then cutting to length, flats, the outline and milled holes.

  Back keeps your answers, **Suggested for the rest** takes the suggestion for everything still to come, and the
  last page sums it all up before **Add operations**. Nothing is generated until you click Generate jigs.
* **Modelled threads in an imported STEP are measured.** A STEP file has no "threaded hole" feature, only the
  thread's helical faces. Jig Maker finds them, takes a **2D section through the thread's axis** and measures the
  pitch and the major and minor diameters from the zigzag, then matches the nearest tap (metric coarse / fine,
  UNC / UNF). The question for that hole shows the section with the measured sizes and the picked tap's major
  diameter on top, so you can see they match, or pick another thread. A thread that matches a tap is tapped
  without asking. An external thread (a stud) is a die's job and is left alone.
* **Saw cut → Finish.** Saw then file flush (the default), Saw only (the block's top sits 0.15 mm above the line,
  the hacksaw's set, so the cut lands on it and stays as sawn), or File only (filed flush with the block's top - for
  a step, one block files the floor and its posts make the wall). Under 1 mm to take off can't be sawn and is
  filed whatever you pick. New codes JM-W426 (a lot to file by hand), JM-W427 (too thin to saw - filed),
  JM-W428 (can't be filed from a block - sawn).
* Fixed: sawing the bar to size now cuts right across the bar. It used to stop short of the far side when the next
  side's waste was there, which left a lip if that side was skipped and put the stop posts on a 0.6 mm rim.
* Faster on imported threads: caches key on face corners instead of face areas.

## What's new in 1.8.1: threads found, both chamfers made

* **Threaded Hole features are tapped automatically.** If you made the hole with FreeCAD's Hole tool and ticked
  **Threaded** (say M6, or 1/4-20 UNC), auto-program reads the thread from the feature and adds the Tap, drilled
  and tapped in one setup. It works whether FreeCAD cut the hole at the tap drill, minor or major size, and the
  suggestion says it came from the model.
* **A hole with thread-entry chamfers is a thread again.** Holes with any countersink used to be skipped when
  looking for threads, so a chamfered M6 tap-drill hole got only a drill and countersinks. Now a countersink no
  wider than a thread chamfer (up to about 1.35 x the thread) doesn't stop it. A flat-head screw's big
  countersink on a clearance hole is still never tapped.
* **Plain holes are only suggested, never tapped on a guess.** A plain 5.0 mm hole could be an M6 tap drill or
  a pin / clearance hole, and only you know which. A size match, chamfered or not, is offered unticked ("Thread 1
  hole M6x1? tick if it's threaded"). Before, an exact tap-drill size was ticked for you.
* **A hole chamfered at both ends gets both countersinks:** one Countersink operation for each side they open to.
* A drill operation left with nothing to drill, because the tap drills its own hole, is removed.

## What's new in 1.8: all printed plastic, and an export you can hand to someone

**Every jig is printed plastic.** No dowel pins, steel strips or other hardware to buy. The only exception is the
mill guide's bushing (an insert the end mill needs). You need the stock, your drills and hand tools, and a printer.

* **Saw, then file flush.** A flat face with plenty to come off gets a saw block: saw along its top face, then
  file flush on its spacer. With less than 2 mm to come off, it gets a **file-only block**: the block's top face
  *is* the finished face, so you just file flush with it. If the face stops part way, like a shallow step's
  floor, two posts on the line guide the file's smooth edge. A saw cut too shallow to bite is left to the file.
* **Auto-program saws and files.** Cutting the stock to size is always a saw / file block now (never a filing
  guide with strips). Steps and shoulders are saw blocks. A flat between shoulders, where no saw can reach, is
  filed in the printed cradle.
* **Filing guides are all printed.** The outline guide's plastic edge is the line (no strip slots). The floor
  cradle's two rails stop at the floor's height (no dowel pins). File until the file just touches the plastic.
* **Templates locate with printed pegs** by default. A drill shank pushed through (the drill that made the hole)
  is still the option where a printed peg can't reach.

**Post process makes one tidy export.** It goes in Downloads unless you pick somewhere else:

    Jigs_for_<part>/
        Jigs_for_<part>_setup_sheet.html   every step, in order, with pictures
        README.txt                         what's in it, and what to buy
        STL/                               every printed piece, standing the way it prints
    Jigs_for_<part>.zip                    all of the above

README.txt lists everything to buy for the job, with a rough US price for each:

* the bar, the length to order and how many parts it makes;
* each drill, tap, reamer, cutter or end mill;
* the hand tools;
* the filament.

It totals the job and the one-off tools and says where to look: McMaster-Carr, Online Metals or a hardware
store. The prices are estimates and appear only in the README.

## What's new in 1.7.1: a real job, attacked

A real Body job (30 x 15 x 10 aluminium, one 5.7 mm hole, a 3 mm step) and 29 variations of it went through a
new shop simulation. It follows the sheet using only the printed jigs' geometry: saws along the blocks' top
faces, files on the spacers, drills the holes. For the job as sent, the finished metal is the part: 30.000 mm
long, nothing cut into it, 0.07 mm³ of burr left in one corner. Fixed along the way:

* **Moving a hole could leave the drill program on the old position.** Cached hole lists and saw plans were keyed
  on the part's size, volume and face count, which don't change when a hole moves, so a second document or an
  edited part could pick up the old one's holes. The key now includes every face's area and position.
* **A hole crossing a saw cut was treated as solid metal**, so a full-length rebate over a hole couldn't be sawn.
  Holes are drilled before anything is sawn, so the blade's path through one is air.
* **Picking only the step's floor, or only its wall, did nothing and said nothing.** It now warns that the cuts
  don't free the waste and names the face to add (JM-W423).
* **Saw cut with no faces picked** printed "saw along fence 1" but modelled nothing. It now saws along every face
  with waste in front of it (for a step: wall and floor) and says so (JM-W424).
* **Holes close to the edge are flagged** (JM-W425): under 1.5 mm of metal, spot-drill and feed gently; under
  0.5 mm, it will likely break out. The Body's hole has 1.45 mm.

## What's new in 1.7: one cut per block, and the jigs shown step by step

**Saw blocks and the length block.** Cutting to length and sawing a step no longer use fences and slots. Every
cut has its own block: slide the part into the socket until it bottoms out, push it toward the notched corner,
clamp the block in the vise, and saw off what sticks up with the blade lying flat on the top face. Nothing to
scribe, nothing to measure, and one saw cut per block.

* The top face sits one **spacer** thickness (0.6 mm, three layers) above the finished face, so the saw can't
  reach the part however much its teeth are set. The spacer prints with the block. Drop it into the socket under
  the part and file the stub flush with the top face: that lands exactly on the line.
* A cut that stops part way (the wall of a step) stops at **two posts** on the top face.
* The socket only holds the part below the cut, by its ends and factory faces. It never touches anything the cut
  removes, so the part can't shift as the cut goes through.
* **Cut to length:** one block with two sockets under the same top face. Socket 1 (one dot) is deeper: the
  rough end goes down and the first end is cut square. Turn the part over into socket 2 (two dots) and cut the
  second end. That's the finished length. With 1.5 mm or less to take off, the sheet says to file it, not saw.
* Deep sockets (a long part standing on end) get windows in their long walls to save filament. They still print
  standing up with no supports.
* Parts too long for a socket (over about 240 mm) fall back to the old slotted sleeve and fences.

**How to use the jigs (step by step)** is a new button on the Program toolbar. Every jig, and every saw block,
is numbered 1, 2, 3... in the order you use it. Each one stands the way you clamp it on the bench, with the part
in it as it is at that step:

* the jig is orange and see-through;
* the part is grey;
* what comes off is red;
* a block's saw blade, lying on the top face, is blue;
* its spacer is yellow.

**Back** and **Next** show one step at a time, with what it locates on, which way to push, how to hold it and what
to do. **All steps** lays them out in a row, left to right. Close the panel and the normal view comes back.

The setup sheet has the same numbered pictures: a row of every step at a glance near the top, and each jig's own
step pictures in its section.

## What's new in 1.6.3: guide holes right where the part is pushed

Checked against a real job (a 30 x 15 x 10 mm body from flat bar, measured from its exported STLs):

* **Drill guides were off by the clearance.** The sheet tells you to push the part into the end stop and the
  notched side before you clamp - but the pocket was grown evenly round the part, so pushed home the guide holes
  ended up 0.25 mm (the Clearance) off in both directions. A Sleeve or Cap on rectangular stock now touches the
  part on the end stop, the notched side (and a sleeve's floor), with all the clearance on the far sides, so the
  holes land where the model has them. Round, angle and channel stock only moves to the end stop; clamshells
  centre the part and pinned jigs locate on their pins, as before.
* **The length jig said "saw" when it meant "file".** With only 1.5 mm of extra bar at an end the jig gives a
  scribe line and no saw slot, but the program line and shop step still said to saw on the slot's outer wall. Both
  now say what the jig does at each end: saw-then-file, file to the line, or just file flat.

## What's new in 1.6.2: every operation, attacked

A new test, `tests/break_ops.py`, throws 69 awkward cases at all 16 operations - a 0.5 mm and a 30 mm hole,
holes 0.4 mm from the edge, angled and cross-drilled holes, holes on a sloped face and through a tube wall, a part
rotated and moved in FreeCAD, 1 mm sheet, a 300 mm part (bigger than the bed), steps and filing on both sides,
islands in pockets, V-notches sharper than the bit, inch units, steel, wood, a missing or wrong-size tool, the
operations in the wrong order. Every case must not crash, never cut into the part, give jigs that sit on the stock
without overlapping it, export closed STLs, and give every warning a real error code. Fixed:

* **Chain drilling cut into the part** round a pocket with an island: clearing holes clipped the island, and the
  chain holes round a blind pocket sent their points through its floor.
* **A router bit "reached" everywhere.** Gaps narrower than the bit and sharp inside corners are now left (they
  come out at the bit's radius) and the operation says how much is left to file (`JM-W418`).
* **Reamed blind holes:** the undersize pilot's point went through a flat floor, and the reamer was modelled with a
  drill point; both fixed (a blind reamed hole notes that its last 1 mm stays drill size).
* **Operations that silently did nothing** (a chain too big for the slot, an end mill matching no hole) now say
  why (`JM-W413`).
* **Jigs too big for the bed** were drawn with their tiles shifted 6 mm apart, putting a lip inside the stock on
  screen - tiles now show where they go.
* **Picking a side face** with the operation still working from the top now tells you which side to set
  (`JM-W419`) instead of talking about "an opening".
* Freehand-drilled punched holes stop their point at a flat floor; warnings that had no error code now do
  (`JM-W414`-`W417`).

## What's new in 1.6.1: checked against the real files

The every-operation part was re-checked with an independent mesh checker (not the workbench's own code) on the
exported STLs, and with a new rule in every test: the program must never cut into the finished part. That found
real problems, now fixed:

* **Drop-in sleeves were too thin to print.** Drilling and tapping (or drilling out and milling) in one setup used a
  guide hole the size of the tap, so the sleeve for the tap drill had a 0.3-0.4 mm wall - and the pre-drill for
  a milled hole was nearly the end mill's size, leaving no wall at all. Now the shared guide hole is the tap
  size + 3.2 mm and there are **two sleeves, one for the drill and one for the tap**, both with 1.6 mm walls; the
  milling pre-drill is sized to leave the sleeve a 1.6 mm wall. A sleeve that would still be too thin is reported
  (`JM-W412`).
* **Steel bushing seat printed in mid-air.** The flat ledge under a steel bushing hung over the hole when the jig
  printed top-down; it is now a cone steeper than 45 deg (prints without supports, still stops the bushing).
* **Milled holes, punched holes and overlapping tools weren't removed in the simulation**, so "nothing missed"
  could hide metal left in the part. Each operation's tools are now fused before cutting, and a punch template
  counts the holes you drill from its marks.
* **Two blind holes on one axis** (tapped from each end of a spacer) were read as one through hole and drilled
  straight through the solid middle. They are now separate holes.
* **Drill points past flat floors:** blind holes, tapped holes and chain-drill clearing holes now stop the drill's
  point at a modelled flat floor instead of cutting past it.
* The Buy list now includes the tools the templates need (router bit, grinder and straightedge, sander, punch) and
  the hardened strips for filing guides; the punch step says to drill the holes; on bar stock the blank template
  step says what it really does (marks where to saw the blank off).

## What's new in 1.6: jigs that can't shift

Built and checked against one part that needs all 16 operations (*Samples → every operation*: a 200 x 60 x 12 mm
arm from 12 x 60 flat bar - length jig, drilled / reamed / tapped / countersunk / counterbored / milled holes,
punched edge holes, a sawn step, a routed pocket, grinder-cut chamfers, a chain-drilled and filed window, a routed
outline and a sanded round end). The program runs it to the finished part with nothing cut into the part and
nothing left but filing allowance.

* **Datums that survive.** The shop order is now: cut to length (the ends and the bar's factory faces become the
  datums) → every hole, drilled from those datums while the whole bar is still there to sit the jig on → ream
  (reamed holes are the best locating pins) → tap → countersinks, counterbores and milled holes → shaping. Every
  shaping template **pins into those holes** instead of sitting against an edge it is about to cut, so it can't
  shift as the cut goes round.
* **Pins sized for the hole as it is at that step.** A jig used before a hole is reamed used to get a pin the
  finished size - too big for the undersize pilot. Pins now match the hole's size at that point, skip tapped
  holes, and prefer reamed holes. **Loose pins** (a drill shank or dowel through the jig) are the default: they
  locate to a few hundredths and reach holes on a lower floor (a template on the top face pinned into a hole in a
  step). Printed pegs are still a choice.
* **Check job catches jigs that will shift:** a template that sits on only one pin (it can turn round it,
  `JM-W410`) and a template that sits on metal its own cut removes (`JM-W411`).
* **Push before you clamp.** Every jig on the sheet now says what it locates on, which way to push the part (into
  the notched corner / against the end stop, so the clearance is all on the far side), how to hold it, and the
  accuracy to expect.
* **Hollow thick plates.** Thick-plate drill jigs (and the taller plates steel bushings need) are hollowed from
  underneath - ribs, a rim and a pad round every guide and pin - 35-50 % less plastic, and they still print flat
  on their top face with no supports.
* Fixed: drilling a flat-bottom hole no longer sends the drill point through its floor; a hole the Mill operation
  makes is left out of the Drill operation; the straightedge template no longer leaves loose strips along edges
  that aren't cut; thick profiles get a top-bearing pattern bit (a trim router) instead of a Dremel bit that can't
  reach; a blank template on bar stock is flagged as redundant (`JM-W325`); the slot ends of a window are no
  longer offered as threads, and a hole that is exactly a reamer size is offered as a dowel hole, not a thread.

## What's new in 1.5: how a job goes, rethought

Every job now runs the way you'd do it in a home shop, in stages - **buy, print, cut to length, cut to size,
drill and tap, mill, check** - and every jig sits on faces an earlier stage finished.

* **Cut to length first, with a length jig.** The bar slides into a sleeve with a slot at each end of the part.
  Scribe along each slot's inner wall - those are the finished ends, and both come from one rigid jig, so the
  length is right however rough the saw cut was. Saw with the blade pressed on the slot's outer wall (the slot
  steers the saw, the cut lands just outside the line), then file to the lines. Every later jig stops on these
  finished ends. (The old Cut-off operation is now **Cut to length**; it moved to the front of the program.)
* **Steel drill bushings.** Any drill jig can hold a hardened steel bushing for each hole instead of running the
  drill in plastic: *Guide the drills with: Steel drill bushings* on the jig (or in Settings for every new jig).
  Metric drills get **DIN 179** bushings, inch / number / letter drills **ANSI type P**; the jig is printed with a
  press-fit hole and a ledge under the bushing so drilling can't push it through. The setup sheet lists exactly
  which bushings to buy and prints a **press-fit coupon** for them. Drill + tap in one setup still works: the
  tap's bushing guides the tap, a printed sleeve inside it guides the tap drill.
* **Mill (bushing): flat-bottom holes and counterbores with an end mill in the drill press.** The end mill's
  shank runs in a steel bushing, so it can't wander, and it only ever plunges straight down. The hole is drilled
  out first through a printed sleeve in the same bushing (without unclamping), then the end mill cleans up the
  floor. A printed **depth spacer**, sanded to the depth with calipers, sets a shaft collar on the shank (or the
  press's depth stop). Add Suggested operations offers it for every flat-bottom hole you have an end mill for;
  counterbores use it when there's no piloted counterbore of that size in your library. End mills (metric and
  inch, with their real shank sizes) are in the tool library.
* **Stock that matches the part.** A new job picks the bar with the least metal to cut away from both the metric
  and inch catalogs - a 10 x 40 mm part comes from 10 x 40 mm flat, not 1/2" x 2" - so the bar's factory faces
  are the part's faces. When the part still needs **cuts down the length of the bar** (rip cuts - slow and hard
  to keep straight with a hacksaw), the advice and Check job say so and what size to draw it instead
  (`JM-W324`).
* **Better thread guesses.** Counterbored / countersunk holes (screw heads) and flat-bottom holes an end mill
  makes are no longer offered as tapped holes, and a thread from the other unit system (1/4"-28 in a metric
  part) is offered unticked instead of assumed.
* **A staged setup sheet.** Shop steps come in numbered stages; **Buy** lists the bar, drills, taps, steel
  bushings, end mills, shaft collars and hand tools; each jig says what it **locates on** (so you know which
  faces must already be right) and **how to hold it**.
* **Sample: motor mount** (Jig Maker > Samples): one part that goes through every stage - cut to length,
  counterbored and tapped holes, a milled flat-bottom hole.
* Fixed: a depth stop used through a printed drop-in sleeve now allows for the sleeve's flange; the guide length
  for depth stops is measured in the wall beside the hole.

## What's new in 1.4.2

* **Fixed: jigs shown beside the bar and turned.** Jigs built in a turned working position (filing guides, side
  drill guides, sleeves) were moved back into place with the shape's own placement - and FreeCAD throws that
  away when a shape is set during a recompute, so they appeared rotated and off to the side of the bar (and the
  STLs / checks were right, but what you saw wasn't). Every shape is now handed to FreeCAD with its position in
  the geometry. The test stand-in now follows FreeCAD's rule, so the "jig clear of the stock" checks catch this.
* **Cut-to-size steps say what each cut is measured from.** Each to-size jig fits the bar as the one before
  leaves it; the setup sheet now says how much it takes off and what the bar sits on - the factory edge or the
  end you just finished (that cut sets the size exactly), or the rough end (that cut only squares it).

## What's new in 1.4.1

* **Every program starts by cutting the stock to size,** then drills, then taps. A new job now starts from the
  smallest standard bar the part fits in (it used to start from the part itself, so there was nothing to cut),
  and Auto-program / Add suggested tick the cut-to-size operations: saw cuts for 3 mm or more, filing guides
  for thinner slivers (untick them to file to a scribed line instead and save filament).
* **Cut to size squares the whole end / side** - corners included. Before, where two to-size cuts met, the corner
  piece belonged to neither and was left on.
* **More operations** is now one toolbar button that pops up a menu (some FreeCAD versions spread a drop-down
  group out over the toolbar).

## What's new in 1.4

* **Simpler toolbars.** The operations toolbar is now **Cut (saw)**, **Drill**, **Tap** and a **More operations**
  drop-down (chain drill, ream, countersink, counterbore, cut-off, straightedge, filing guide, Dremel, sander,
  blank template). The program toolbar keeps the main steps (Auto-program, Add suggested, Generate jigs,
  Simulate, Check job, Post process); moving operations, stepping through jigs and stepping the simulation are
  in the Jig Maker menu and the tree's right-click menu.
* **Auto-program does the whole part:** saw the stock to size, cut steps / pockets, drill every hole, tap the
  threaded ones and cut off - in one click (it still only runs when you press it, and never makes jigs).
* **Threads are found and tapped automatically.** A hole modelled at a common thread's tap drill - or as a
  modelled thread - gets a Tap operation, ticked. Holes only close to a thread's size are offered unticked.
* **Drill and tap in one setup: concentric, square threads.** The drill guide's hole fits the tap; a printed
  **drop-in bushing** (made with the STLs) guides the tap drill. Drill, lift the bushing out, tap through the same
  guide hole - nothing is unclamped, so the thread can't end up off-centre or crooked. (Tap > "Drill and tap in
  one setup" off gives the old separate tap guide.)
* **Cut to size.** Where the bar is bigger than the part, Auto-program saws it down (3 mm or more); thinner slivers
  are filed to a scribed line by hand, or with optional filing guides.
* **Full tool library (what McMaster-Carr sells):** every metric coarse thread M1.6-M30 and the common fine ones,
  UNC #1-1", UNF #0-1", NPT 1/8-1/2", each with its tap drill; and a new default drill set **All standard sizes**:
  #1-#80, A-Z, 1/64"-1", 0.5-25 mm. (Your own choice in Settings is kept.)
* **Jigs line up with the part wherever it is.** A part inside a moved / rotated container (App::Part, a Link) was
  read in the container's own coordinates, so the operation previews and jigs could appear shifted and turned
  away from it. They now use the part where you see it. Jig Maker's own objects no longer show a Placement to
  drag (moving them by hand can't line them up - they always follow the part).
* Part names from STEP / 3MF files that show as `\X\C7\X\B9...` are decoded for the job's name.
* The operation panel explains the see-through red shape: the metal that operation takes off.

## What's new in 1.3

* **Panels built like FreeCAD's own.** Every panel (operation, jig, stock, job dashboard) is now made of FreeCAD's
  task boxes - the title bars with an icon that you can fold, the same as the CAM and Part Design panels - and
  follows your FreeCAD theme. Lengths and angles use FreeCAD's unit-aware number boxes (your unit preference,
  expressions like `=6.35*2`). The panels have FreeCAD's **OK / Apply / Cancel** buttons: Apply updates the 3D
  view without closing (it replaces the old Preview button).
* **Pictures in the setup sheet.** The finished part at the top, and each jig shown on the stock as it is at that
  step (saw fences on their own). Drawn by Jig Maker itself, so nothing extra to install.
* **"Read before you print" box** at the top of the setup sheet, listing every operation and jig warning with
  its error code (e.g. a drill that comes out undersize).
* **Fit coupon result** (Jig Maker menu and the dashboard): after printing the fit-test coupon, pick the row your
  drills fit and how the bar fit the square pocket - Jig Maker sets the guide hole oversize and clearance for
  your printer, and can update the current job's jigs.
* **Simulate one operation at a time:** the &#9664; / &#9654; buttons (dashboard and toolbar) show the stock after
  each operation in order, with that operation's cut shown.
* **Click a face again to remove it** from an operation; clicking a ticked hole again unticks it.
* **The stock panel only shows settings that apply:** Angle corner only for angle stock, Turn the bar not for
  round stock, In the corner only when the part sits flush, custom sizes only for that shape.
* Fixed for Qt 6 (FreeCAD 1.1): the panels' button rows.

## What's new in 1.2.1

* **Clicks go through the stock to the part.** The see-through stock box no longer catches clicks in the 3D view,
  so you can pick the part's faces and holes with the stock shown. Open the stock from the tree (double-click
  Stock) or from the job dashboard's **Change stock** button. While an operation or jig panel is picking, the
  jigs, operation previews and simulation let clicks through too (put back when the panel closes).
* **Drill-size warning (`JM-W321` / `JM-W322`).** When no drill in your set is within 0.2 mm under (or 0.3 mm
  over) a hole's size, the operation warns and names the metric and inch drill to buy - e.g. a Ø3.46 hole with
  only a 3 mm drill: "get a 3.5 mm or #29 (3.45 mm) drill".

## What's new in 1.2: easier to use

* **Job dashboard.** Double-click the job in the tree: it lists the six steps (part, stock, operations, jigs,
  check, print & shop sheet), ticks off what's done, says **what's next**, and has a button for each step. It
  notices when the jigs are **out of date** because you changed the operations. It only opens when you
  double-click the job, never by itself.
* **Plain-English settings.** "Guide hole oversize 0.10 mm" instead of "HoleCompensation 0.100". Every number
  shows its unit, and settings where 0 means automatic say **Auto** / **None** instead of 0.000. Hover any setting
  for the full explanation.
* **A much shorter jig panel.** It shows only the sections that apply to this jig (Sleeve or Clamshell settings
  only for that style, Template only for templates). Rarely changed settings (pegs, shape details, labels) are
  folded away; click a heading to open one.
* **A status card at the top of every panel**: what you'll get (holes, pieces, grams of filament, cut list), its
  problems with their error codes, or a green "No problems". An operation's full program is on hover.
* **Warning badges in the tree.** An operation, jig or stock with a problem gets a small &#9888; on its icon.
* **"Next:" hints in the status bar** after each step (no pop-ups).
* Four jig settings that were only in the property editor (bushing press fit, clamp tab slot, guide-wall
  warning, clamshell display gap) are now in the panel too.

## What's new in 1.1: copyable error codes

* **Every problem has a short code** like `JM-E102` (the stock has no shape) or `JM-W203` (a hole no operation
  drills). The codes are shown in **Check job**, in every error box, in the Report view and in the problem report.
* **Copy it in one click.** Check job has **Copy problems**; error boxes have **Copy code** (just the code and the
  message) and **Copy report** (everything needed to fix it). The text in them can be selected too.
* **Click a code in Check job** to see what it means and what to do.
* **Jig Maker → Error codes** lists every code. Type or paste a code - or a whole message - to find it. If a code
  is on the clipboard when you open it, it's looked up straight away.
* **Crashes get a code too:** `JM-X` plus 4 characters that say where in Jig Maker it failed. The same bug
  gives the same code on every computer, so "I got JM-X3F2A in Generate jigs" is enough to find it.

## What's new in 1.0: rewritten from scratch

The whole workbench was rewritten for cleaner, more reliable code. Everything 0.22 could do, 1.0 does the
same way (same buttons, same jigs, same shop steps), on a new layered design (see `ARCHITECTURE.md`):

* **One class per operation.** Each operation (Drill, Tap, Saw cut, Filing guide...) declares its tool kinds,
  settings, the holes or faces it works on and the jig it makes, in one place. Jigs come only from operations.
* **Jig builders are pure functions** (stock + steps -> shape, warnings, notes), so every jig type is built and
  checked the same way, and they can be tested without a FreeCAD document.
* **Shop knowledge in one place:** drill sets, speeds, materials, units, tool library and the stock catalog.
* **Fixes found while rewriting:**
  * Simulate / Check job count a hole as done when another cut already opens it up (a slot end that is
    chain-drilled and filed), instead of reporting it "not programmed".
  * Clicking faces in the 3D view never drops a pick when FreeCAD only passes the face's name.
  * Cancel in an operation / jig / stock panel always puts the old values back.
* **Tested:** 33 complete parts from New jig job to STLs and setup sheet, a robustness sweep of all of them in
  mm and inch (0 issues), and unit and panel tests.
* **Not compatible with 0.x files:** jobs saved with 0.x don't open in 1.0 (new object types). Make a new jig job.
* Still no drill-press turning, and still nothing pops up on start.

## Install

1. Unzip so the `JigMaker` folder sits in your FreeCAD **Mod** folder:
   * Windows: `%APPDATA%\FreeCAD\Mod\` (FreeCAD 1.0: `%APPDATA%\FreeCAD\v1-0\Mod\`)
   * Linux: `~/.local/share/FreeCAD/Mod/` (1.0: `~/.local/share/FreeCAD/v1-0/Mod/`)
   * macOS: `~/Library/Application Support/FreeCAD/Mod/` (1.0: `.../FreeCAD/v1-0/Mod/`)
   * Not sure? Run `App.getUserAppDataDir()` in FreeCAD's Python console. The Mod folder is in there.
2. Restart FreeCAD and pick **Jig Maker**. Nothing opens by itself; the Getting started guide is in the Jig Maker menu.

**Upgrading from 0.x:** delete the old `JigMaker` folder first. Jobs saved with 0.x don't open in 1.0 - make a new jig job from the same part (it takes a minute: New jig job -> stock -> Add suggested operations).

## How a job goes

Every job goes the same way, and the setup sheet is laid out in these stages:

1. **Buy.** The sheet lists the bar (the catalog size and the length to saw off), every drill, tap, cutter, end
   mill, steel bushing and shaft collar, and the hand tools. Pick a part size that matches a standard bar where
   you can: the bar's factory faces are straighter than any hand cut.
2. **Print.** The fit-test coupon first (it sets the guide hole size for your printer), the press-fit coupon if
   you use steel bushings, then the jigs. Press the steel bushings in flush; sand the depth spacers to size.
3. **Cut to length.** Saw a blank off the bar with a tape measure. Then use the **length block**: socket 1 for
   the first end, socket 2 for the second. Saw each flush with the top face, then file flush on the spacer. Now
   both ends are finished faces.
4. **Cut to size.** Only if the bar is bigger than the part across its section: saw blocks and filing guides,
   each sitting on a face the one before finished (the sheet says which).
5. **Shape.** Steps, pockets, outlines: saw blocks (one per cut), chain drilling, Dremel templates, filing
   guides.
6. **Drill and tap.** Drill guides locate on the finished end and the bar's sides (or the datum corner). Threads
   are drilled and tapped in one setup without unclamping, so they come out square and on the hole.
7. **Mill.** Flat-bottom holes and counterbores: an end mill in a steel bushing, plunging to a depth collar.
8. **Finish and check.** Deburr, measure the overall size and the hole positions against the sheet.

## Workflow in FreeCAD

1. **Once:** set up **Settings** (your drill set, drill press speeds, units, printed holes or steel bushings) and the **Tool library** (taps, reamers, end mills, Dremel bits and bushings, saws...). For a grinder or jigsaw, measure the **straightedge offset**: the distance from the wheel or blade to the edge of the guard or shoe that rides the straightedge.
2. **Part:** design it in Part Design. For flat plates you can use **Plate from SVG** instead.
3. **New manufacture job:** select the part and click. (Changing a part you already have: **New modify job** - see
   "Modifying a part you have".) This only sets up the job (part + stock - the standard bar with the least to cut away). Nothing is programmed and no jigs are made until you add operations and click **Generate jigs**.
4. **Choose stock** if the suggested bar isn't what you have:
   * *Standard stock*: inch or metric catalog sizes, auto-sized, with a cut list
   * *Custom shape*: block, round, tube, angle or channel, by dimensions
   * *Existing solid*: your own stock shape
   * *Part (holes filled)*, or an oversize *Bounding box*
   * Changing a part you already have? Make a **Modify job** instead (see "Modifying a part you have" above).
5. **Program it:** **Auto-program** walks through the part one question at a time in the task panel, lighting up the faces it's asking about: for each side and step - saw then file flush, saw only, file it down or skip; for each group of holes - plain, threaded (pick the tap; a modelled thread is measured from a 2D section) or reamed. **Add suggested operations** offers each stage as a group you tick instead. Or add operations yourself: **Cut**, **Drill**, **Tap** on the toolbar, everything else under **More operations...**. Order matters: each operation works on the stock the ones before it leave, and holes drilled earlier become **locating pegs** for later jigs.
6. **Generate jigs:** operations are grouped into physical jigs, one per kind of guide and side. Double-click a jig to change how it fits and looks: clearance, walls, printed holes or steel bushings, pegs, labels, clamp tabs, jig style.
7. **How to use the jigs (step by step):** every jig and saw block numbered in order, standing as you clamp it,
   with the part in it and what comes off in red. Back / Next walk through them.
8. **Simulate**, **Check job**, then **Post process**. Print, follow the sheet, and tick off each step.

## Operations

| Toolbar | Operation | Tool | Makes |
|---|---|---|---|
| Drill press | **Drill** | your drill set (auto-matched) or one chosen drill | drill guide |
| | **Chain drill** | drill | a row of holes along outlines and windows, plus a grid in pockets; or, with faces picked, a grid that roughs out just that pocket / step / slot from its open side. Split into jigs A and B |
| | **Tap** | a tap you choose (one per thread) | tap drills in the drill guide, then a **tap guide** that keeps the tap square |
| | **Ream** | a reamer you choose | undersize drill, then a **reamer guide** |
| | **Countersink** / **Counterbore** | countersink / counterbore cutter | guide plus **depth stop**, so they all come out the same |
| | **Mill (bushing)** | end mill (centre-cutting) | **mill guide** with a steel bushing for the shank: drill out through a printed sleeve, then plunge the end mill to a **depth spacer** + shaft collar. Flat-bottom holes and counterbores; plunge only |
| | **Punch template** | centre punch | thin template to punch every hole, then drill freehand on the press (quick one-offs) |
| Hand tools | **Cut to length** | hacksaw / jeweller's saw | **length jig**: a sleeve with a slot at each end of the part - scribe on the inner wall, saw against the outer wall, file to the line |
| | **Dremel profile** | Dremel or trim-router bit with guide bushing or bearing | **template** shaped like the outline, grown by the bushing offset, pegged into earlier holes |
| | **Dremel pocket** | the same | cap with an **opening** for everything below the top of the stock: pockets, windows, and **open steps / rebates** (open sides run off the edge) |
| | **Saw cut** | hacksaw / jeweller's saw | with faces picked, a **saw block** per face (Finish: saw then file flush, saw only, or file only); with none, a **fence** for every flat face that runs straight down from that side; the blade runs flat against it. A step usually needs two: one from the top and one from the side. A cut the part blocks part-way stops at a scribed line; one the hacksaw's stroke can't reach is reported |
| | **Straightedge cut** | angle grinder / jigsaw | template that sets a **steel straightedge** at the tool's offset. The template comes off before you cut; plastic never goes near the wheel |
| | **Filing guide** | file | all printed: a template whose **edge is the finish line** - file until the file just touches the plastic. With a **floor face** picked (a flat, keyway or step open at both ends): a **cradle whose two rails** stop at the floor's height. (Flat faces are usually easier in Saw cut's blocks.) |
| | **Sander radius** | disc sander | **pivot plate + setting gauge** for perfect round ends around a hole |

Tap and Ream need a tool chosen. Hole size alone can't tell an M6 tap-drill hole (5.0 mm) from a 5 mm clearance hole, so you pick the tap and *Auto* finds the holes for it.

## Steps, shoulders and rebates: pick the faces, then saw

Example: an L-shaped block made from flat bar, with holes on the step.

1. **New manufacture job**, then **Choose stock**: *Standard stock → Flat bar* (it picks the smallest size that fits), plus some extra length to cut off.
2. In the 3D view, **Ctrl+click the step's wall and its floor**, then click **Saw cut**. Each chosen face gets its own **saw block**: the part drops into it with that face a spacer-thickness below the top, and you saw flush along the top. Each cut comes from the side with the shortest cut: down the wall from the top, then in along the floor from the end. A cut that stops part way stops at the block's two posts. When the waste is off, put the part back into each block on its spacer and file flush. You can change the faces later in the operation panel: *Use faces selected in 3D*, *Clear*, *Show*.
3. **Drill**: the drill jig is made for the bar **with the step already sawn off**. It's a cap that sits down on the step, so the guides start at the step's floor.
4. **Cut-off**: the length block - two sockets, each end cut flush with the top face.
5. **Generate jigs** → **Post process**. You get one folder and a .zip of it: the setup sheet (the jigs in the
   order you use them), README.txt (what to buy, with rough prices) and STL/.

**Order matters.** Every operation works on the stock as the operations before it left it (CAM calls this *in-process stock*). Use **Move operation up / down** on the Program toolbar to change the order, and the jigs are remade to match.

Two other ways to cut a step:
* **Saw cut with no faces chosen** makes a fence for every flat face that runs straight down from its Direction. On its own it doesn't count as removing the step, so later jigs still see the full bar.
* **Dremel pocket from the top**: the template's opening runs off the open side.

Try *Samples → stepped block*.

## Jig sets

When a part needs more than one jig, Jig Maker makes a **set**, numbered in the order you use them:
* **One jig per side and per kind of guide.** For example: J1 drill guide (top), J2 tap guide (top), J3 drill guide (front), J4 Dremel template.
* **Crowded holes are shared over jigs A, B, C…** If two guide holes would leave less than *MinGuideWall* of plastic between them, they go on different jigs (J2A, J2B), so every jig stays strong. Untick *AutoSplit* on a jig to keep them together.
* **Jigs bigger than your printer bed are split into tiles.** Set the bed size in Settings. The cuts go between guide holes, never through one, and the tiles join with printed pegs and sockets. Glue them with CA or bolt them to a flat board.
* **Labels and colours.** Every jig is engraved with its number (J1, J2A…) and every tile with its piece number (1/3, 2/3…), and each jig gets its own colour on screen.
* **Jig set table.** The setup sheet starts with it: each jig, what it's for, its files, filament, and a "printed" tick box.

Try *Samples → big plate (jig set)*: 300 × 160 mm with two crowded holes.

## Jig settings (double-click a jig)

Jig style (Auto / Cap / Sleeve / Clamshell), guide style (thick plate that prints flat with no supports, or bosses), clearance and hole compensation, walls, cover depth, steel drill bushings, **locating pegs** (printed or loose pins, into existing holes or holes from earlier operations), clamp tabs, datum notch, engraved drill sizes and jig number, template thickness, and the clamshell's alignment pegs.

## Setup sheet

* **Program:** every operation in order, with its tool and which jig to use
* **Drills needed:** with rpm for your material, rounded to your drill press speeds
* **The steps at a glance:** a numbered picture of every step, in order
* **For each jig:**
  * numbered pictures of it in use: standing as you clamp it, the part in it, what comes off in red
  * how to load it
  * a drill chart with numbered holes
  * the steps, with tick boxes
  * pegs to seat
  * depth-stop settings
  * how to use templates
* Cut list, fit-test coupon reminder, and inch or mm units throughout

## Plate jigs from an SVG

Click **Plate from SVG**:
* the biggest closed shape becomes the outline
* circles become holes (including circles saved as paths, and CAD polylines)
* other closed shapes become cut-outs: add a Chain drill operation for them (the job's Notes say how many there are)

Units come from the file, and there's a Scale box for drawings that come out the wrong size. The plate stays linked to the SVG. Try *Samples → plate from SVG*.

## Printed extras

* **Depth stops:** for every blind hole, countersink and counterbore, a collar plus a setting gauge.
* **Fit-test coupon:** one guide hole per drill plus a clearance pocket. Print it first.
* **Drop-in sleeves:** drill a tap drill (or drill out a milled hole) through the sleeve, lift it out, then tap
  or mill through the same guide without unclamping. In a steel bushing the sleeve fits the bushing's bore.
* **Depth spacers:** a horseshoe for each milled depth, printed 0.2 mm thick - sand it to the size on the sheet.
* **Press-fit coupon** (steel bushings): three hole sizes per bushing OD; the tightest one the bushing presses
  into is the *Bushing press fit* to use.

## When something goes wrong

* **Check job** (on the Program toolbar) looks the whole job over:
  * every guide hole is open and actually has a guide around it
  * holes nothing drills
  * tools still to set up (e.g. a grinder offset)
  * whether the stock fits
  * jigs split for your printer bed

  It runs by itself after *Generate jigs*.
* **Errors don't fail silently.** If a button fails, you get a message with its **error code** and **Copy code** / **Copy report** buttons, and the error is saved to `<FreeCAD user data>/JigMaker/last_errors.txt`. Every problem Check job finds has a code too - see [Error codes](#error-codes) or **Jig Maker → Error codes**.
* **Jig Maker → Copy problem report** puts everything needed to fix a problem on the clipboard: versions, settings, the job's operations and jigs, check results and recent errors. Paste it into your message.
* **Jig Maker → Run workflow tests** takes about 30 different parts the whole way (job, stock, operations, jigs, check, STLs, sheet) inside *your* FreeCAD and copies the report to the clipboard.

## Error codes

| Code | Problem | What to do |
|---|---|---|
| `JM-E101` | The job points at a feature, not the Body | Save and reopen the file (Jig Maker relinks it to the Body), or make a new job from the Body. |
| `JM-E102` | The stock has no shape | Double-click Stock, choose a stock type and size, then recompute (Ctrl+R). |
| `JM-E104` | The part sticks out of the stock | Choose bigger stock, or check the part sits where you expect (Stock > Alignment / FlushCorner). |
| `JM-E105` | No catalog size is big enough | Pick another profile or catalog, or use Custom shape / Bounding box for the stock. |
| `JM-E115` | The finished part doesn't fit inside the part you have | Pick the part as it is now in Source, at the same place as the finished part (copy it - don't move the copy). Jig Maker only takes metal away. |
| `JM-E106` | Existing-solid stock has no solid picked | Double-click Stock and pick the solid to use in Source. |
| `JM-E107` | Rework stock with no existing holes ticked | Double-click Stock and tick the holes your part already has. |
| `JM-E103` | The stock doesn't suit the part | Read the rest of the message, then double-click Stock to change it. |
| `JM-E108` | No jigs yet | Click Generate jigs. |
| `JM-E109` | The stock is the finished part, so there's nothing to cut away | Double-click Stock and choose the bar / plate you start from, or Bounding box. |
| `JM-E110` | A jig has no shape | Recompute (Ctrl+R) and read the jig's Warnings; often a setting (CoverDepth, JigStyle, side) needs changing. |
| `JM-E111` | A jig solid is broken | Regenerate the jig. If it stays broken, send a problem report (Jig Maker > Copy problem report). |
| `JM-E112` | Guide holes are missing or blocked | 'missing': the jig doesn't reach that hole - try CoverDepth, JigStyle or another side. 'blocked': plastic in the hole - send a problem report. |
| `JM-E113` | Couldn't list a jig's holes | Recompute (Ctrl+R). If it keeps happening, send a problem report. |
| `JM-E114` | A recompute failed | Recompute again (Ctrl+R). If it keeps failing, send a problem report - the crash code is in the message. |
| `JM-E120` | A printed piece isn't a valid solid | Regenerate the jig; if it stays, send a problem report. |
| `JM-E121` | A printed piece's surface isn't closed | Regenerate the jig; if it stays, send a problem report. |
| `JM-E122` | A piece doesn't fit the printer bed | Turn on Split for bed on the jig, or set your real bed size in Settings. |
| `JM-E123` | A piece is taller than the printer | Set your printer's height in Settings, or lower GuideLength / CoverDepth. |
| `JM-E124` | A piece has nothing flat on the bed | Send a problem report - every jig should print without supports. |
| `JM-W125` | A piece needs supports | Print it with supports for now, and send a problem report. |
| `JM-W126` | Horizontal holes will sag a little | Check the fit after printing; clean the top of the hole with a round file. |
| `JM-W127` | Walls thinner than the printer can do well | Raise Walls / clearance settings on the jig, or check your nozzle size. |
| `JM-W128` | Couldn't check the jigs are printable | Recompute and run Check job again; send a problem report if it repeats. |
| `JM-W201` | Broken links were repaired | Recompute (Ctrl+R) before trusting the jigs. |
| `JM-W208` | The finished part is the same as the part you have | In Source pick the part as it is now, and make the job from the changed copy. |
| `JM-E116` | Modify job: no changes picked yet | Double-click Stock and click what you changed on the part - a face of the new hole, notch or pocket is enough, the rest of it is picked with it. |
| `JM-E117` | Picked changes are gone from the part | The model changed and some faces you picked aren't there any more: double-click Stock and pick them again. |
| `JM-E118` | The part as it is now couldn't be worked out | Pick every face of each change (the walls and floor of a pocket), or use Existing solid with a copy of the part as it is. |
| `JM-W210` | The part as it is now changed after the jigs were made | Generate jigs again - they were made for the part as it was. |
| `JM-W209` | Threaded holes on a plain copy: tapped already or not? | Add a Tap operation for them if they aren't tapped yet, or pick the original Body (with its Hole features) in Source. |
| `JM-W202` | No operations yet | Press Add suggested operations or use the operation toolbars. |
| `JM-W203` | A hole isn't drilled by any operation | Add a Drill operation from that side, or tick the hole in an existing one. |
| `JM-W204` | Material is left that no operation cuts | Add the operation the message suggests (saw cut, filing guide, Dremel pocket...). |
| `JM-W205` | A hole is deeper than a jobber drill reaches | Use a long-series (aircraft extension) drill, or lower the jig's GuideLength. |
| `JM-W206` | A jig prints as tiles | Fine if your bed really is that size; otherwise fix the bed size in Settings. |
| `JM-W207` | A tool's straightedge offset isn't measured | Measure from the blade / wheel to the edge of the shoe or guard and enter it in Tool library. |
| `JM-W301` | The operation has no tool | Double-click the operation and choose a tool (or add one in Tool library). |
| `JM-W302` | The stock isn't chosen | Double-click Stock and choose the bar / plate you start from (or Bounding box). |
| `JM-W303` | A picked face isn't flat | Pick flat faces (a floor or a wall), not curved ones. |
| `JM-W304` | A picked face doesn't face the operation's side | Pick a face you can see from the operation's Direction, or change Direction. |
| `JM-W305` | Nothing to cut at a picked face | That face already sits at the outside of the stock - remove it from the operation. |
| `JM-W306` | A cut can't be sawn | Use a Dremel pocket or filing guide for that one, or saw from another side. |
| `JM-W307` | Too little stock outside a cut to saw | File / sand down to the line instead. |
| `JM-W308` | The cutter won't cut this material | Choose a carbide cutter in the operation (or set the right Material on the job). |
| `JM-W309` | No room for the length jig's saw cut | Add length to the stock (Stock > LengthAllowance) or file the ends flat. |
| `JM-W310` | Nothing to cut off | The stock is already the part's length - delete the Cut to length operation. |
| `JM-W311` | A round end has no pivot hole | Drill a temporary pivot hole, or round that end with a filing guide. |
| `JM-W312` | A blank template needs sheet stock | Set the stock to a sheet / plate you cut the blank from. |
| `JM-W313` | A flat needs a narrow file | Use a needle file for that flat. |
| `JM-W314` | The stock will rock on the drill press table | Use the Sleeve or Clamshell jig style (they have a flat base). |
| `JM-W315` | Only part of a cut can be sawn | Saw the depth the message gives and stop at the scribed line; file / Dremel the rest. |
| `JM-W316` | A cut takes two saw cuts | Saw from both sides as the message says, meeting in the middle. |
| `JM-W317` | Two picked faces are the same saw cut | Nothing to do - one cut does both. You can remove one of the faces. |
| `JM-W318` | A picked wall runs out to the edge of the stock | Pick the floor of the pocket or step instead (or use a Saw cut for an open-ended one). |
| `JM-W319` | The operation's preview failed | Recompute (Ctrl+R). The jigs may still be right; send a problem report if it repeats. |
| `JM-W320` | A template couldn't be opened up | Recompute; if it repeats, send a problem report. |
| `JM-W321` | No drill in your set is close enough - the hole comes out undersize | Buy the drill size the message names and add it in Settings > My drills (or Drill set), or file the hole out. |
| `JM-W322` | No drill in your set is close enough - the hole comes out oversize | Fine for clearance holes. If the fit matters, buy the size the message names and add it in Settings. |
| `JM-W323` | A big end mill for a drill press | Drill the hole out first (DrillFirst), take it slowly - or use a smaller end mill. |
| `JM-W324` | Cuts down the length of the bar (rip cuts) | If the design allows, make the part the bar's size so the bar's own faces are the part's faces. Otherwise saw well outside the line and file to it. |
| `JM-W325` | A blank template on bar stock | The length jig already sets the length; this template only marks where to saw the blank off a long bar - a tape measure does that too. Delete it to save the filament, or keep it as a saw guide. |
| `JM-W401` | A hole is outside the jig | Raise CoverDepth, change JigStyle, or drill it from another side. |
| `JM-W402` | Guide holes too close together | Leave AutoSplit on (the holes go on jigs A / B), use BushingOD, or split the holes over two operations. |
| `JM-W403` | A tile joint crosses a guide hole | Change the bed size, or move / split the jig differently. |
| `JM-W404` | Labels weren't engraved | Install a TrueType font (e.g. DejaVu Sans), or untick the label options. |
| `JM-W405` | A locating peg isn't under the jig | Fine if another peg locates it; otherwise drill that hole earlier or pick other pegs. |
| `JM-W406` | No locating pegs | Put the Drill operation before this one so its holes become pegs, or locate by the edges. |
| `JM-W407` | A saw fence couldn't be made | Raise CoverDepth, or saw that cut with a straightedge instead. |
| `JM-W408` | A sleeve used the stock shape | Usually fine. Check the sleeve slides onto your stock before drilling. |
| `JM-W409` | A clamp tab was skipped | Clamp the jig directly instead. |
| `JM-W410` | A template sits on only one pin - it can turn | Drill or ream a second hole before this step, far from the first (a dowel hole is ideal), or set the jig's pegs to Manual and pick two. |
| `JM-W411` | A template sits on metal its own cut removes - it will shift | Drill or ream two holes earlier in the program so the template pins into them, or reorder the cuts so its seat goes last. |
| `JM-W412` | A drop-in sleeve would be too thin to print | Give the guide a bigger hole (steel bushing, or BushingOD) or use a smaller drill for that step. |
| `JM-W413` | This operation has nothing to do | Check the side it works from (Direction), the tool (its size must match the holes) and the holes / faces picked - or delete it. |
| `JM-W414` | No straight saw cuts from this side | A saw follows a flat face of the part that runs straight down from the side it works on. Pick the faces to cut along (the wall and floor of a step), or change the side. |
| `JM-W415` | The stock is thicker than the bit can cut | Cut from both sides (flip the part and the template), rough it out first (chain drill / saw), or use a longer bit (a trim router's pattern bit). |
| `JM-W416` | No edges long enough for the filing guide's steel strips | (Older jobs only - filing guides are all printed now.) The plastic edge is the guide - file lightly and check with calipers; it wears. |
| `JM-W417` | Nothing to file on that face | The face picked is already the stock's face (nothing sticks out past it). Pick a face the stock is bigger than, or delete the operation. |
| `JM-W418` | The bit can't reach all of the waste | Gaps narrower than the bit and sharp inside corners stay (corners come out rounded to the bit's radius). File / saw them out by hand, or use a smaller bit. |
| `JM-W419` | A picked face doesn't face the side the operation works from | Set the operation's side (Direction) to the side the face looks toward - one operation per face. |
| `JM-W420` | The part is too long for a length block | A socket that deep won't print well, so you get the slotted sleeve instead: scribe at the slots, saw, file to the lines. |
| `JM-W421` | Too little extra bar to square the first end in the length block | File one end square by eye and a square, then use the block for the other - or give the stock more Length allowance (3 mm or more). |
| `JM-W422` | The length block couldn't be made | The bar's cross-section couldn't be read. Check the stock is a plain bar; recompute. |
| `JM-W423` | The saw cuts don't free the waste | The cuts picked leave the waste joined to the part, so sawing them doesn't make the step. The message names the face it's still held along: pick it too (a step needs its wall AND its floor). |
| `JM-W424` | No faces picked - sawing along every face with waste in front of it | Fine for a plain step. To saw only some of them, Ctrl+click those faces in 3D and click Use faces selected. |
| `JM-W425` | A hole is very close to the edge of the part | Less than 1.5 mm of metal between the hole and the edge: spot-drill, feed gently and leave that edge alone after. Under 0.5 mm it will likely break out - move the hole or drill before cutting that edge. |
| `JM-W426` | A lot to file off by hand (Finish: File only) | Filing more than about 3 mm flat by hand is slow. Set the Saw cut's Finish to Saw then file flush: the block saws most of it and you file only the last spacer's worth. |
| `JM-W427` | Too thin to saw - filed instead (Finish: Saw only) | Under 1 mm to take off, a hacksaw can't bite: that face gets a file-only block (its top is the finished face) whatever the Finish says. |
| `JM-W428` | Can't be filed from a block - sawn instead (Finish: File only) | A file can't sweep across that face from any side (the part is in the way), so it's sawn in a block and filed flush on its spacer. |
| `JM-W429` | Hole as big as the thread - nothing to tap | The hole is modelled at (or over) the thread's major diameter, so a tap has nothing to cut. Pick a bigger tap, or model the hole at the tap drill size. |
| `JM-W430` | Tap drill bigger than the modelled hole | You chose to tap a hole modelled smaller than the tap drill: it's drilled at the tap drill size (the thread needs it), a little bigger than the model shows. |
| `JM-W431` | Countersink cutter too small for the countersink | A countersink cutter can only make a countersink smaller than its body, and the printed guide hole is the body's size. Pick a countersink at least as wide as the countersink at the surface. |
| `JM-W432` | Too little thread to hold | Fewer than 3 threads (or less than 0.4 x the diameter) of thread: a screw can strip it. Make the part thicker there, use a finer or smaller thread, or put a nut behind it. |
| `JM-W433` | Countersink on a face still under waste - done by hand later | The countersink's face is uncovered only by a later cut (a step floor), too deep to countersink through the waste from the stock's top. The program lists it as a CSINK BY HAND step after that cut: centre the countersink in the drilled hole and go to the size. |
| `JM-W434` | Reamer doesn't match the hole | The reamer makes a different size from the hole in the model. Pick the reamer for the hole. |
| `JM-W435` | Counterbore pilot won't go into the hole | A counterbore's pilot runs in the drilled hole: this one is bigger than the hole. Pick the counterbore for the screw size, or drill the hole bigger. |
| `JM-W436` | Counterbore pilot loose in the hole | The pilot is much smaller than the hole, so the counterbore can wander off centre; only the printed guide holds it. |
| `JM-W437` | Deeper than a hand tap reaches | A hand tap's threads are about 3 x its diameter long, and its shank is too thick to follow into the thread. Get a long or reduced-shank (DIN 376) tap, or make the thread shallower. Go gently: small taps snap. |
| `JM-W438` | Countersink cutter angle doesn't match the model | The countersink in the model has a different angle from the cutter: a flat-head screw won't sit flush. 90° for metric flat heads, 82° for inch. |
| `JM-W439` | A printed locating peg had nothing to hang from | The jig had no plastic over that hole, so a printed peg would have printed as a loose pin that locates nothing. It was left off: set Peg style to a loose pin (a drill shank through the jig), or make the jig thicker there. |
| `JM-W440` | Hole deeper than the end mill's flutes | Past its flutes an end mill is a plain shank the same size as the hole: it rubs instead of cutting. Use an end mill with longer flutes (enter its flute length as Max cutting depth in the Tool library), or make the hole shallower. |
| `JM-W442` | Holes picked in a Drill are drilled by a Tap / Ream | Nothing to do - the Tap / Ream drills them (pilot or undersize hole first); take them out of the Drill. |
| `JM-W443` | No slot or window through the tube's wall on this side | Set the Filing guide's Direction to the side the slot faces (straight out through the wall at its middle), or delete it. |
| `JM-W444` | A tube slot's outline couldn't be found | The slot's window is left out of the sleeve. Check the slot goes right through the wall, or file it to a scribed line. |
| `JM-W445` | The window couldn't be cut in the sleeve | Regenerate the jig; if it stays, file the slot to a scribed line. |
| `JM-W446` | Window sleeve held only by the tube's end | The sleeve stops on the tube's end but nothing stops it turning: line its window up with the roughed-out opening by eye, or give the slot round ends (drilled, a pin in one locates the sleeve). |
| `JM-W447` | Nothing locates the window sleeve | The opening has no drilled hole to pin into and is far from the tube's end: line the sleeve up with the rough opening by eye and hold it, or give the slot round ends. |
| `JM-W448` | A slot's ends lean (a wrapped slot) | Its ends are radial (a Groove round the tube): the window and the chain stop where the inside of the wall ends - file the rest of each end out to the scribed line on the outside by eye. |
| `JM-W441` | End mill too short to reach | From its tip at the hole's floor, the end mill has to pass the bushing, take the shaft collar and still have about 15 mm in the chuck. Get a long-series end mill (enter its overall length in the Tool library), or set the jig's Bushing length to Short. |
| `JM-U501` | No jig job selected | Select a jig job in the tree (or make one with New manufacture job / New modify job). |
| `JM-U502` | No part selected | Select the finished part (a solid Body) in the tree, then click New manufacture job (or New modify job for a part you have). |
| `JM-U503` | The SVG couldn't be read | Save it again as plain SVG and try again. |
| `JM-U504` | Nothing usable in the SVG | The drawing needs closed shapes: an outline and circles / shapes for holes. |
| `JM-U505` | No operation selected | Select an operation in the tree first. |
| `JM-U506` | No jigs to show | Add operations and click Generate jigs. |
| `JM-E900` | Other error | Read the message; if it isn't clear, send a problem report. |
| `JM-W900` | Other warning | Read the message; if it isn't clear, send a problem report. |
| `JM-Xnnnn` | Unexpected crash | Something inside Jig Maker failed. Copy the report (it names the code) and send it - the code says where. |

## Tests

* `PYTHONPATH=tests/occ_shim:. python3 -m pytest tests` - unit tests (drill sets, speeds, catalog, tool
  library, log, SVG reader, operation metadata), the operation / jig / stock panels and the Auto-program walk-through
  with real Qt offscreen, and `test_threads.py`: real helical threads (M3 to M8, coarse and fine, UNC / UNF, from
  any side, blind or through, a stud) measured from their sections and matched to the right tap.
* `PYTHONPATH=tests/occ_shim:. python3 tests/break_body.py` - a user's real job (a 30 x 15 x 10 body: a
  hole, a step) and 32 variations of it (Finish: saw only, file only, too thin to saw...), each run through the whole chain and then through a **shop
  simulation** that ignores what the workbench thinks each operation removes. It takes the rough blank and does
  what the sheet says, using only the printed jigs' own geometry: saws along each block's top face (with a
  hacksaw's set), lifts the part on the spacer, files flush, and drills. The metal left must be the part.
* `PYTHONPATH=tests/occ_shim:. python3 tests/workflows.py` - 41 complete workflows, and `tests/break_ops.py` (100 cases trying to break every operation) on real OpenCASCADE
  geometry (needs `pip install cadquery-ocp`). Every jig is checked valid, clear of the stock, printable
  without supports and on the bed; STLs and sheets go to `tests/test_output/`.
* `PYTHONPATH=tests/occ_shim:. python3 tests/robustness_sweep.py` - every workflow in mm and inch: restore,
  check, shop steps and post process, looking for crashes and leftover template text.
* Inside FreeCAD: **Jig Maker → Run workflow tests**.
