"""The Getting started text (Jig Maker menu)."""
HTML = """
<h2>Jig Maker: program your part like CAM, get printed jigs</h2>
<p>Jig Maker works like FreeCAD's CAM workbench, for a 3D printer, a drill press and hand tools.
Instead of G-code you get <b>printed jigs and templates</b> and a <b>setup sheet</b>.</p>

<h3>Once</h3>
<ul>
<li><b>Settings</b>: your drill set (metric, fractional, number/letter, a Harbor Freight WARRIOR 29 / 115 pc set,
or your own list), drill press speeds, units, printer bed size.</li>
<li><b>Tool library</b>: your taps, reamers, countersinks, centre punch, Dremel bits with guide bushings, saws,
files, sander, and grinder or jigsaw. <i>For the grinder or jigsaw, measure the straightedge offset.</i></li>
</ul>

<h3>Each part</h3>
<p><b>Lost? Double-click the job in the tree.</b> Its dashboard lists the steps below, ticks off what's done,
says what's next and has a button for each. A small &#9888; on an icon in the tree means that operation, jig or
the stock has a problem - double-click it to see what.</p>
<ol>
<li><b>New manufacture job</b> - making the part from stock: select your part (or use <b>Part from file</b> for a
STEP / STL - it then tells you which operations the part needs - or <b>Plate from SVG</b>). This only sets up the
job - nothing is programmed and no jigs are made. (<b>Auto-program</b> adds a Drill operation for every hole if you
want it.)<br>
<b>New modify job</b> - changing a part you already have: model the part as it will be (add the hole, notch,
pocket...), select it and click; then click each change on the part (a face of it is enough - a hole's wall takes
the whole hole, one wall of a notch the whole notch). What comes off shows red. Only what you changed is cut, and
the jigs sit on your part as it is now.</li>
<li><b>Choose stock</b> (manufacture): catalog bar, plate or tube; a custom shape; your own solid; or an oversize
block. (Modify: the Stock panel is where you pick the changes; or pick a copy of the part as it is now -
Existing solid - or tick the holes it already has.)</li>
<li><b>Add operations</b> - press <b>Add suggested operations</b> to have Jig Maker read the part and add what it
needs, in shop order: cut to length, cut to size, drill and tap, mill (tick the groups you want; faces already
picked), or add them yourself - <b>Cut</b>, <b>Drill</b>, <b>Tap</b> on the toolbar, the rest under <b>More
operations...</b>:
  <ul>
  <li>Drill, Tap, Mill (end mill in a steel bushing), Chain drill, Ream, Countersink, Counterbore, Punch template</li>
  <li>Cut to length (length jig: scribe, saw, file to the line), Dremel profile, Dremel pocket,
  Straightedge cut (grinder / jigsaw), Filing guide (an outline, or a flat's floor), Sander radius, Saw cut</li>
  <li><b>Cutting from a bigger sheet?</b> Add a <b>Blank template</b>: it hooks on a square factory corner of the
  sheet and sets the straightedge (or the scribe lines) for the blank. It always goes first.</li>
  <li><b>Click the faces or holes on the part</b> with the operation's panel open (as many as you like):
  Saw cut takes the faces to cut along (a step's wall and floor); Dremel pocket takes the floor of each pocket or
  step, or one wall of a through window; Chain drill takes the same and roughs out just that with a grid of holes
  (break the webs, file to the line); Filing guide takes a flat's floor; drill operations tick the holes you click.</li>
  </ul>
  Order matters: holes drilled earlier become locating pegs for later templates, and every jig fits the
  stock as the earlier cuts leave it. Reorder with <b>Move operation up / down</b>.</li>
<li><b>Generate jigs</b>: you get a numbered <b>jig set</b>. That's one jig per kind of guide and side,
crowded holes shared over jigs A/B/C, and big jigs split into tiles that fit your printer bed
(set the bed size in Settings). Double-click a jig to change its fit, pegs, labels and clamp tabs.
Jigs are shown one at a time: step through them with <b>Show next / previous jig</b>.
For a <b>Clamshell</b>, set <i>Clamp bolts</i> to have the halves bolt together round the stock (nut pockets,
grip gap, keyed halves and pry slots are added for you).</li>
<li><b>Check job</b>: with nothing programmed it suggests what to add; it also tells you about metal no operation removes, what's left to file by hand, and
whether every jig piece prints flat with no supports.</li>
<li><b>Simulate</b>, then <b>Post process</b>. Print the fit-test coupon first, then the jigs.</li>
</ol>

<h3>At the bench</h3>
<ul>
<li>Follow the setup sheet's <b>Shop steps</b> checklist from top to bottom: cutting the blank, each jig in
turn, filing to size and the final check. The sections below it give each jig's details.</li>
<li>Seat the locating pegs, clamp the work, use the depth stops, and tick each step off.</li>
<li>Keep printed plastic away from grinder wheels: straightedge templates come off before you cut.</li>
</ul>
<h3>If something looks wrong</h3>
<p>Click <b>Check job</b>. Every problem has a code like <tt>JM-W203</tt>: click it to see what to do, or look
it up in <b>Jig Maker &rarr; Error codes</b>. For help, use <b>Jig Maker &rarr; Copy problem report</b> and paste the result into your
message. <b>Run workflow tests</b> takes about 30 parts the whole way through on your computer.</p>
<p>Try the samples (Jig Maker &rarr; Samples).</p>
"""
