# Project Lagrange

Project Lagrange is an experimental engineering initiative exploring the precise, contactless positioning of
magnetic objects in three-dimensional space through electromagnetic field manipulation, real-time control,
and computational simulation.

## FluxLab

FluxLab is the project's coil simulation and visualisation tool. It shows the static magnetic field of
circular air-core coils in 3D, the force that field puts on a magnetic ball and the coil currents that
balance the ball at a position, with numbers that can be checked.

- Place coils (inner and outer diameter, length, turns, current, polarity, position, axis) around a
  workspace, 4 in (101.6 mm) cubic by default. The workspace can also be a sphere, a centre and a radius:
  the maps, the score and the searches then hold the ball in that sphere.
- See |B| on a slice plane, the direction of B as arrows on that plane or through the workspace, and field
  lines in 3D coloured by |B|. Read B at a probe point with each coil's contribution, and compare a coil's
  on-axis field with its closed-form solution.
- Put a neodymium ball in the scene (12.7 mm N42 by default; diameter, Br or measured moment, density or
  measured mass, free to turn or held in a direction). Read the magnetic force on it, its weight and the net
  force in mN and in multiples of its weight, and the torque. The probe gives the gradient of B and the
  force on the ball if it were centred there; arrows can show that force over the slice or the workspace.
- Let FluxLab solve for the currents: with the drive mode "Hold ball", the coil currents are those that
  balance the ball where it is, within a current limit (5 A) and a floor on the field at the ball (0.5 mT),
  at the least copper power. Move the ball and read per-coil current and power, whether the limits are met,
  the direction in which the ball leaves the hold and how fast, and the force left to correct it.
- Map the hold over the work area: on a slice, each ball position is coloured by whether it is held, the
  peak current, the total power, the fall-away time, the force reserve or |B| at the ball.
- Score a layout: the hold is solved over the whole region the ball's centre may occupy, and the scorecard
  gives the worst and the median of those quantities. It is recomputed when a coil is moved, and a kept
  scorecard of one layout can be compared with another's.
- Find the smallest coils: "Optimise" opens on a guided design. For the scene's workspace, ball and coils it
  looks for the coils of least winding volume (least copper) that hold the ball everywhere, within a watt
  budget, the heat limit of the coil model and, if given, a current and a voltage limit of the drivers; a
  limit left empty is free, and each design then says what current and voltage it needs. Two switches say
  what may change: whether the coil poses are searched, and whether the coils are identical or sized one by
  one. A banner across the top shows the phase, the percent and the best design so far, with Cancel.
  Nothing changes the scene until a design is applied, and an applied design can be taken back.
- Search for a layout: the second goal of "Optimise" looks for placements of six, eight or another number of coils that hold
  the ball everywhere in that region within the current limit, with a force reserve, at the least
  worst-case power. It runs in the background, shows the best layout so far, can be cancelled, and returns
  several different layouts beside the six-coil cube, each of which opens as a scene to edit.
- See how warm the coils get: every hold gives the steady temperature of each coil, a map can show the rise
  of the hottest coil, and a hold that is within the current limit but above the heat limit is flagged.
- Search for the windings with the layout: the same search can vary the bore, the build and the length of
  the coils, winding each candidate for the drivers so that any hold within the current limit can be kept
  up without end.
- Get a winding spec: "Winding spec" lists for every coil its dimensions, turns, wire gauge, wire length,
  copper mass, resistance, inductance and heat limit, and what the coils ask of the drivers (channels,
  continuous and peak current, voltage, power). It exports as a table and as one design file.
- See a design in operation: "Control" in the toolbar's Mode switch keeps the scene and the 3D view and
  replaces the right-hand panels by what the coils draw to hold the ball where it is: current, voltage and
  power of every coil, and the total current and power of the set. Drag the ball, and the figures, the
  field lines and the force arrows follow it.
- Save a scene to a file and open it again (Scene → Save, Open). A design file opens the same way, with
  its limits.
- Start from a preset: single coil, opposing pair, Helmholtz pair, anti-Helmholtz pair, a six-coil cube
  with selectable drive modes (gradient, or uniform along X, Y or Z), eight coils on the corners, or one
  coil above a ball.
- Work in mm or inches, mT or gauss. The model is SI throughout.

Every value is the magnetostatic field of the configured coils, modelled as uniform current density over
their rectangular winding sections, in vacuum, with no background field. The accuracy target is 1e-4
relative to that model. Points close to the copper are flagged as reduced accuracy, and points inside a
winding have no value. Field lines are drawings of the field's shape, traced on an interpolated copy of it
that is good to 1e-3; they stop at the copper.

A force is that of a point dipole at the ball's centre, which is exact for a uniformly magnetised sphere
clear of the copper; no force is given where the ball would touch a winding. A net force of zero is a
balance point, not a stable hold: with steady currents the ball leaves it in at least one direction
(Earnshaw's theorem). The assumptions are listed in the app (Assumptions button) and in
[docs/em-model.md](docs/em-model.md).

A hold is such a balance point with the least copper power found. It is not stable: the hold panel gives
the time constant with which the ball leaves it when nothing corrects the currents.

A map or a scorecard is that hold at the positions of a lattice and nowhere between them. A layout that
does not hold the ball everywhere within the current limit is still scored, and flagged. The positions
fill the region the ball's centre may occupy, a box or a sphere as the workspace is; scores of the two
shapes are over different positions and are not compared with each other.

A layout search finds good layouts, not the best one, and judges them at the positions of its lattice: its
results come with a check on a finer lattice, which can read much worse.

A coil temperature is the steady one at which the coil's copper power leaves through its surface to still
air. It rests on a film coefficient (12 W/m²K) that is an estimate and has not been measured on a wound
coil: wind one and check its rise before winding a set.

FluxLab does not compute how fast a winding warms or cools, dynamics or control.

### Run it

Requirements: Python 3.11 or newer with [uv](https://docs.astral.sh/uv/), and Node.js 22 or newer with
[pnpm](https://pnpm.io/).

```bash
uv sync                      # Python environment: engine, API, dev tools
pnpm --dir web install       # web dependencies
pnpm --dir web build         # build the UI into web/dist
uv run fluxlab serve --open  # http://127.0.0.1:8000
```

`fluxlab serve` runs the compute server and serves the built UI from the same address. Options: `--host`,
`--port`, `--web-dist`, `--open`.

The app opens on a single coil: ID 60 mm, OD 100 mm, 30 mm long, 200 turns, 3 A. The probe at the centre
reads 8.958 mT.

Arrows and field lines are off at first. Switch them on in the left panel: "Show arrows" under
Arrows, "Show field lines" under Field lines. Field lines start from the coil bores, the slice plane
or a lattice in the workspace ("Start from"), and are coloured by |B| or plain ("Colour").

To see a force, choose the preset "Coil above a ball": one coil with its near face 55.8 mm above a 12.7 mm
ball. "Force on the ball" on the right shows the coil carrying 0.529 of the ball's weight at 3 A. Set the
coil's current to 5.6706 A, the value the closed-form on-axis gradient gives, and the net force reads zero.
Any scene takes a ball: "Add ball" in the scene tree. Under Arrows, "Quantity" selects the field, the net
force on the ball or the magnetic force alone.

To see a hold, choose the preset "Six-coil cube" and the drive mode "Hold ball (solve currents)". A ball is
placed at the centre and held with 2.53 A in the top coil and 5.56 W in all. Nudge it down with "−Z" in the
Hold panel: 15 mm below the centre the top coil is at the 5 A limit, and 20 mm below the hold needs more than
5 A.

To see where a layout holds the ball, keep the six-coil cube and its ball, and under Slice set "Quantity"
to "Held or not": the slice becomes a map of 9 × 9 ball positions, green where the ball is held within the
limit, yellow where a coil is at the limit, hatched orange where a balance needs more than the limit. The
other quantities colour the same positions by value. Click a cell to put the ball there. The dashed green
box is the region the ball's centre may occupy and the dashed amber box the coil keep-out; their margins
are in the workspace's properties.

To hold the ball in a sphere instead, select the workspace in the scene tree and set "Shape" to "Sphere".
The box becomes the largest sphere inside it (⌀ 101.6 mm for the default), with a centre and a radius to
edit; "Box" turns it back into the cube around it. The workspace, the region of the ball's centre and the
keep-out are then drawn as spheres, a map of the hold is a disc, and the score and the searches sample
the sphere. The presets keep their coils where they stand around the box.

### Score a layout and move coils

1. Load "Six-coil cube" and press "Score layout" in the toolbar. A ball is added if the scene has none.
   After about half a minute the Layout score panel reads: worst-case power 127.8 W, flagged; held within 5 A at
   108 of 125 positions; and a table with the worst and the median of power, peak current, fall-away
   time, force reserve and |B|. "go" in a row puts the ball where that quantity is worst.
2. Select a coil in the scene tree and change its position, axis or winding in the properties panel. The
   panel shows "Rescoring" and then the new figures. The same happens when the ball's properties, the
   workspace, its margins or a limit change. Coil currents are not an input: the score solves for them.
   Example: select Z+ and change its Z position from 70.8 mm to 100.8 mm. The worst-case power stays at
   127.8 W, the layout holds 96 positions instead of 108, and the median power goes from 10.2 W to 17.0 W.
3. To compare, press "Keep as reference" before the edit, or before loading another preset. The reference's
   figures appear under each row, with a sentence saying which layout is ahead and why. With the cube kept
   as the reference, "Eight coils on the corners" reads 84.6 W worst case, held at 100 of 125 positions:
   ahead on worst-case power, with both layouts flagged.

"Positions" sets the lattice: 3 × 3 × 3 answers in a few seconds and is enough to see the direction of a
change; 5 × 5 × 5 is the default. The worst case is set by a few positions at the faces of the region and
changes with the lattice, so compare layouts on the same one.

In a spherical workspace the same number of positions fills the sphere, the outer ones on its surface.
The six-coil cube then reads 48.9 W worst case and holds 120 of 125 positions: the corners and edges of
the box, where it holds worst, are not asked for. Scores of a sphere and of a box are over different
positions; compare layouts within one shape. The coloured dots in the 3D view are the
scored positions; click one to put the ball there.

### Find the smallest coils (guided design)

1. Load a layout to start from, for example the six-coil cube, and press "Optimise" in the toolbar. The
   panel opens on "Smallest coils". "What is held" reads the workspace, the ball (the default ball if the
   scene has none) and the coils from the scene.
2. "What may change" has two switches, and the card under them names the mode they give:

   | | Identical coils | Per-coil sizes |
   |---|---|---|
   | Search coil poses off | Coil sizing on the current layout | Per-coil sizing on the current layout |
   | Search coil poses on | Layout search, then coil sizing | Joint layout & coil sizing |

   With the poses off, every coil stays on its line from the centre of the workspace, with its direction
   and its gap to the keep-out, and moves along that line as its size changes. "Per-coil sizes" gives one
   size to each set of coils that are mirror images or turns of each other. The joint search runs the
   two-step search first, sizes each layout found per set, and then treats places and sizes as one
   problem starting from those designs. It returns nothing worse than the two steps and runs about twice
   as long; the card says so.
3. "Coil sizes to choose from" are the ranges of the bore, the radial build and the length. "Limits" are
   the watt budget (100 W; empty for none), the heat limit, and a current and a voltage limit of the
   drivers, each empty for free, and the force reserve. "Search" has the effort and the lattice: the
   designs are searched on 7 × 7 × 7 positions and checked on 9 × 9 × 9. A design that holds on the first
   and not on the second is listed as "does not hold between the positions searched", after those that
   hold on both.
4. Press "Start design". A banner under the toolbar shows that it runs, the mode, "Phase 1 of 2 · Coil
   sizing" with a progress bar and the percent, the best design so far (volume, power against the budget,
   current) and "Cancel". It stays while the panel is closed and after a reload. The status bar goes on
   reporting the ordinary computing of the scene. The scene is not changed and stays editable.
5. When it ends, the panel lists the designs found beside the scene as it is: what each meets, winding
   volume, copper, worst-case power in the warm copper, hottest coil, positions held, reserve, the current
   and voltage its drivers must give, turns, wire and size. "apply" makes a design the scene, with the
   limits it was wound for, scored beside the scene it replaces; "Restore previous scene", in the banner
   and under the table, puts the scene back as it was.

What to expect (default ball and workspace, 100 W, current and voltage free, four cores): eight coils
with "Joint layout & coil sizing" at quick effort end after 11 minutes with a design that meets
everything, 4207 cm³ of winding and 22.6 kg of copper on drivers of 3.24 A continuous and 4.86 A peak at
11.7 V. Six coils the same way end after 8 minutes with 1731 cm³ that hold all 343 positions searched
and 713 of the 729 of the check. The six-coil cube sized in place ends after 2 minutes four positions
short. A design of least volume has no margin, so the check often fails; the summary says by how much.
The measurements are in [ADR 0007](docs/decisions/0007-guided-design.md).

The same from a script: `uv run python engine/scripts/guided_study.py --preset six --mode size`.

### Search for a layout

1. Press "Optimise" in the toolbar and choose "Least hold power". The panel asks for the number of coils (8), a symmetry (a quarter turn
   about the vertical: the coils come in rings of four), whether the coils are identical (the winding of the
   scene's first coil), the current limit and the force reserve asked for, the lattice (5 × 5 × 5), limits
   on the placement (the least gap between windings, how far a coil may stand off the keep-out, how far it
   may lean), access openings to keep clear, and the effort.
2. Press "Start search". The search runs on the server; the panel shows how far it is and what the
   search knows of the best layout so far (positions held, worst-case power, peak current, reserve), and
   "Open best so far as the scene" loads it. The rest of the app stays usable, and the search goes on if
   the page is reloaded. "Cancel" stops it and keeps the best so far.
3. When it is done (standard effort: about 10 000 layouts, some ten minutes on four cores) the panel lists
   the layouts found, best first, beside the six-coil cube: positions held, worst-case power, peak current,
   force reserve, and the same on a finer lattice. "Open" loads a layout as the scene, with the cube kept as
   the reference of the Layout score panel, which rescores it and reads the same figures. From there it is
   a scene like any other: move a coil, save it.

With the default ball, the placeholder coils and 5 A, the first layout of this search holds the ball at all
125 positions at a worst-case power of 50.4 W, where the cube holds 108 at 127.8 W. It does not have the
force reserve of half the weight, and no layout found at 5 A does: at their worst positions these layouts
hold with a coil at the current limit. With the limit at 8 A the same layout has the reserve everywhere it
is checked. [docs/status.md](docs/status.md) has the results for six and eight coils, and
`examples/layouts/` the layouts as scene files, which Scene → Open loads.

The same search from a script, with its results written as scene files:

```bash
uv run python engine/scripts/layout_study.py --coils 8 --symmetry rot4 --out eight.json
```

### Wind the coils

The coils of the presets are a placeholder: 200 turns in a 20 mm × 30 mm section. Hold the ball 15 mm below
the centre of the six-coil cube and the hold panel reads "Held, but not for long": the top coil carries 5 A
and would settle 48 K above the air, where the heat limit is 40 K.

1. Press "Winding spec" in the toolbar. The table has one column per group of coils wound alike. For the
   cube: 200 turns of a 1.51 mm wire, which is no gauge of the wire table, 0.481 Ω, and a heat limit of
   4.61 A, below the current limit of 5 A.
2. "Derive turns and wire" winds every coil of the scene for the drivers: the most turns of one gauge that
   fit the section at a fill of 0.6 and keep the coil within the heat limit at the current limit. The cube's
   coils become 173 turns of AWG 14, which carry 5 A at +34.5 K. Each coil keeps its place and its section.
3. The limits at the top of the panel are those of the hold, with two more: a peak current, within which the
   force reserve is taken, and the heat limit (under "Heat model", the air temperature and the film
   coefficient). "Supply" is the voltage of the drivers; 0 suggests one. The Drivers line reads what the
   set needs: channels, continuous and peak current, the voltage across a warm coil at the peak, the power.
4. "Export table (CSV)" writes one line per coil with its place, axis, dimensions, turns, gauge and
   figures. "Export design (JSON)" writes the scene, the spec and, if the layout is being scored, its
   scorecard.

To search for the shape of the windings with the layout, set "Windings" under "Least hold power" in the Optimise panel to "Wound for
the drivers" and tick the dimensions to vary, with their ranges. Every layout tried is then wound as in
step 2, so the layouts found have no heat flag, and their rows list the winding, the coil size, the copper
mass and the voltage. "spec" beside a layout opens it with its winding spec.

`examples/layouts/eight-coils-wound.json` is the design this ends on: eight identical coils of 76 mm bore,
140 mm outer diameter and 52 mm length, 379 turns of AWG 13 each (3.0 kg, 0.85 Ω, 12 mH), on eight bipolar
channels of 5 A continuous and 7.5 A peak from 24 V. It holds the ball at every position of the 5 × 5 × 5,
7 × 7 × 7 and 9 × 9 × 9 lattices within 5 A at no more than 46 W, with a force reserve of at least 0.97 ×
weight and no coil more than 36 K above the air. Its winding table and design file are in
`examples/designs/`; [docs/em-model.md](docs/em-model.md) §10 has the model, the other designs found and
what the figures leave out.

```bash
uv run python engine/scripts/winding_study.py --start examples/layouts/eight-coils-8A.json \
    --symmetry rot4 --continuous 5 --peak 7.5 --inner 10:50 --build 8:50 --length 10:70 --out wound.json
```

### Operate a design (Control view)

The panels up to here make a design. The Control view shows one at work: the coils as they are wound,
the ball put somewhere, and what each coil then carries.

1. Scene → Open, and choose a scene or a design file, for example
   `examples/designs/eight-coils-wound-design.json`. A design file brings its limits and heat model with
   it (5 A continuous, 7.5 A peak, +40 K for this one).
2. Set "Mode" in the toolbar to "Control". The scene tree stays on the left and the 3D view in the middle,
   with the field lines and the net force on the ball switched on. The right side is now one panel. For
   this design with the ball at the centre it reads 14.94 A and 42.7 W in all, with 4.19 A in the coil
   that carries most and 3.95 V across the winding that needs most.
3. Drag the ball in the 3D view. It moves in the plane through it parallel to the slice plane, and stays
   inside the region its centre may occupy; a drag that starts anywhere else turns the camera as before.
   The position can also be typed, or stepped with the buttons under it. The table, the slice, the arrows
   and the field lines follow the ball while it moves, the field lines a second or two behind.
4. Read the table: per coil the current, the voltage across the winding and the power in it, with a bar
   for the current against its limit; under it the totals, the largest current and voltage and the
   hottest coil. A coil over its current limit or over the heat limit is marked, and where the ball cannot
   be held the panel says why and the figures are blank.
5. "Design" in the Mode switch gives the scene back as it was: the ball where it stood, the currents, the
   selection and the view. Nothing done in the Control view changes the design.

Each position is the hold of the hold panel: the currents that balance the ball there at the least
copper power, solved anew. Voltage and power are steady figures with each winding at the temperature it
settles at after minutes in that hold; the figure for copper at 20 °C is beside the total. The total
current is the sum of the magnitudes of the coil currents. Nothing here is a controller: the ball is
placed, not moved, and the view says nothing of the way between two positions or of what keeps the ball
in a hold, which is a balance and not a stable one. Where several holds take the same power, as on the
axis of a symmetric layout, the one that continues from the position before is shown, and its figures
then depend on where the ball came from. [docs/em-model.md](docs/em-model.md) §12 has the model and
[ADR 0009](docs/decisions/0009-control-plant-view.md) the decisions.

### Develop

Run the API and the UI's dev server side by side; the dev server proxies `/api` to port 8000 and reloads on
edits.

```bash
uv run fluxlab serve         # terminal 1: API on http://127.0.0.1:8000
pnpm --dir web dev           # terminal 2: UI on http://localhost:5173
```

Checks:

```bash
uv run pytest                # engine validation gates, unit tests, golden fixtures, API contract
uv run ruff check .
uv run pyright

pnpm --dir web typecheck
pnpm --dir web lint
pnpm --dir web test          # unit tests
pnpm --dir web exec playwright install chromium   # once
pnpm --dir web test:e2e      # after `pnpm --dir web build`: the built UI against fluxlab serve
```

After changing the API schema, regenerate the web client's types: `tools/gen-types.sh`.

To use the engine without the server, see [examples/single_coil.py](examples/single_coil.py) and, for the
force on a ball, the currents that hold it and the scorecard of a layout,
[examples/ball_force.py](examples/ball_force.py), [examples/hold_ball.py](examples/hold_ball.py) and
[examples/layout_score.py](examples/layout_score.py):

```python
from fluxlab_engine import presets, probe

scene = presets.single_coil()
print(probe(scene.coils, [[0.0, 0.0, 0.0]]).B)  # tesla
```

### Layout

| Path | Content |
|---|---|
| `engine/` | `fluxlab_engine`: the physics. NumPy, SciPy and Magpylib; no web code, no I/O. |
| `api/` | `fluxlab_api`: FastAPI service and the `fluxlab` command. No physics. |
| `web/` | React + React Three Fiber client. Renders results; computes no physics. |
| `docs/` | [Architecture](docs/architecture.md), [EM model and validation](docs/em-model.md), [API](docs/api.md), decisions ([foundation](docs/decisions/0001-v0.1-foundation.md), [field lines](docs/decisions/0002-field-lines.md), [holding a magnetic ball](docs/decisions/0003-ball-hold-problem.md), [maps and the layout scorecard](docs/decisions/0004-maps-and-scorecard.md), [the layout search, jobs and scene files](docs/decisions/0005-layout-search.md), [windings, the heat limit and the winding spec](docs/decisions/0006-windings-and-heat.md), [the guided design](docs/decisions/0007-guided-design.md), [the spherical workspace](docs/decisions/0008-spherical-workspace.md), [the Control view](docs/decisions/0009-control-plant-view.md)), [validation report](docs/validation/report.md), [status and gaps](docs/status.md). |
| `tools/` | Type generation for the web client. |
| `examples/` | Engine usage from a script; `examples/layouts/`, layouts found by the search, as scene files; `examples/designs/`, the winding tables and design files of the wound designs. |

### Status

Field visualisation (V0.1) is in place except for arbitrary slice planes and in-viewport handles. [docs/status.md](docs/status.md) has the full list.

The work after it is holding a neodymium ball in the work area, in the stages
[ADR 0003](docs/decisions/0003-ball-hold-problem.md) defines. Stages 1 to 5 are implemented: the force on
the ball, the coil currents that balance it at one position, maps of that hold over the work area with
a scorecard per layout, the search for coil layouts, and the windings: a heat limit, turns and wire for the
drivers, and the search over the winding shape. On top of them the guided design finds the smallest coils
within a watt budget. The workspace all of this holds the ball in is a box or a sphere. The Control view
shows a design in operation: what its coils draw as the ball is moved by hand. The heat model has not
been checked against a wound coil, and nothing is controlled yet.

## Licence

No licence is granted. All rights reserved.
