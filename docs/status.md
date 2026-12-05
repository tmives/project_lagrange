# Status

What exists in this repository and what is still missing, in two parts: the V0.1 milestones (field
visualisation), and the stages of holding a magnetic ball in the work area, which
[ADR 0003](decisions/0003-ball-hold-problem.md) defines. Stages 1 to 5 of those, the force on the ball, the
hold solve at one position, maps of the hold with a layout scorecard, the search for coil layouts, and the
windings with a heat limit, are done: Stage 5 ends on a design that can be built. On top of them the guided
design answers one question from the Optimise panel: the smallest coils that hold the ball within a watt
budget. The workspace in which the ball is held is a box (the default, 4 inches a side) or a sphere. A
design can be looked at in operation: the Control view shows what each coil and the set of coils draw as
the ball is moved by hand. The heat model has not been checked against a wound coil. Dynamics and control
are not started.

## Ball-hold stages

| Stage | State | Notes |
|---|---|---|
| 0 Problem definition | Done | [ADR 0003](decisions/0003-ball-hold-problem.md). |
| 1 Force on a target | Done | Gradient of B, the magnetic ball, force and torque with the weight, in the engine, the API and the UI; gates G12–G15. Details below. |
| 2 Hold solve at one position | Done | Currents that balance the ball within a current limit and a field floor at the least copper power, free or commanded; copper model; stiffness, unstable direction and time constant; force per ampere; force reserve. In the engine, the API and the UI (drive mode "Hold ball"); gates G16–G19. Details below. |
| 3 Maps and scorecard | Done | The hold solve over a lattice of ball-centre positions, each node continued from a neighbour, with changes of solution branch flagged; ball-centre region and coil keep-out on the workspace; a scorecard (worst and median of power, peak current, fall-away time, reserve and \|B\|) that ranks layouts which miss the current limit and flags them; an eight-coil reference layout. In the engine, the API and the UI (slice quantity, "Score layout"); gates G20–G21; [ADR 0004](decisions/0004-maps-and-scorecard.md). Details below. |
| 4 Layout search | Done | A layout as variables that always give a placement outside the keep-out and the access openings, with optional symmetry and identical or given windings; a quick bound on the hold that the search ranks with; differential evolution from several starts and a local polish; several distinct layouts returned, each with the scorecard of its scene and a check on a finer lattice, beside the six-coil cube. Jobs on the server with progress and cancel; scene files. In the engine, the API and the UI ("Optimise", Scene → Save and Open); gates G22–G24; [ADR 0005](decisions/0005-layout-search.md). Results for six and eight coils below. |
| 5 Windings | Done | A steady-state heat model per coil (copper power against surface, with a film coefficient that is an estimate); coil temperatures in the hold, on maps and in the scorecard, with a flag for holds above the heat limit; a wire table and a rule that winds a coil for the drivers; a peak current for the force reserve; inductance; a winding spec per coil and driver requirements for the set, exportable; the winding shape (bore, build, length) as variables of the layout search. In the engine, the API and the UI ("Winding spec", "Windings" in Optimise, temperatures in the hold panel, maps and score); gates G25–G27; [ADR 0006](decisions/0006-windings-and-heat.md). The design it ends on is below. |
| Guided design | Done | The coils of least winding volume that hold the ball everywhere within a watt budget (worst-case power in the warm copper), the heat limit and, if given, a current and a voltage limit of the drivers; a limit left open is reported by each design. Four modes from two switches: the layout kept (each coil on its line, with its axis and standoff) or searched, the coils identical or sized per symmetry set; the joint search of places and sizes is named as such. A second kind of job on the same channel, with phases; a progress banner; designs applied to the scene only on request, with the scene before kept. In the engine, the API and the UI ("Optimise", "Smallest coils"); gate G28; [ADR 0007](decisions/0007-guided-design.md). Details below. |
| Spherical workspace | Done | The workspace as a sphere (centre and radius) beside the box, which stays the default. The ball-centre region and the coil keep-out are spheres; maps, scorecards, the layout search and the guided design sample the sphere on a box lattice drawn in onto the ball, with the same node counts and API limits; the clearance to the keep-out sphere is exact, and searched layouts stand against it. In the engine, the API (a `shape` on the workspace and on the regions; documents without one are boxes) and the UI (shape control, sphere outlines, disc maps); gate G29. Details below. |
| Control view | Done | A design in operation: with the scene, or a design file, loaded, the toolbar's Mode switch replaces the right-hand panels by the plant panel: current, voltage and power of every coil in the hold at the ball's position, each winding at its steady temperature, and the total current (the sum of the magnitudes) and power of the set. The ball is dragged in the 3D view or stepped; the figures, the slice, the force arrows and the field lines follow it while it moves. The design is not edited, and leaving gives it back. In the engine (`drive_load`), the API (in the hold response) and the UI; gate G30; assumptions P1–P3; [ADR 0009](decisions/0009-control-plant-view.md). Details below. |

## V0.1 milestones

| Milestone | State | Notes |
|---|---|---|
| M0 Bootstrap | Done | Monorepo (`engine/`, `api/`, `web/`, `docs/`, `tools/`, `examples/`), uv workspace, CI workflows, ADR 0001, `fluxlab serve`. |
| M1 Engine core | Done | Engine with the Magpylib kernel behind an adapter, scenes, five field presets, drive modes, grids, probe, validity masks, basis cache, gates G1–G8, golden fixtures, validation report. |
| M2 API | Done | Schema, conversion, HTTP endpoints, binary frames, basis cache, generated TypeScript types. The job channel with progress and cancel is server-sent events and plain requests, not a WebSocket ([ADR 0005](decisions/0005-layout-search.md), L9); the layout search uses it. |
| M3 Single-coil slice | Done | All eight acceptance checks below. |
| M4 Multi-coil and presets | Mostly done | Scene tree with add, duplicate, delete; all presets editable; drive-mode selector; per-coil or combined slice; per-coil probe table. No drag handles in the viewport. |
| M5 Visualisation completeness | Mostly done | Axis-aligned magnitude slices with legend, masks and flags; arrow grids on the slice plane or through the workspace, with linear or log length and adjustable density; field lines from the coil bores, the slice plane or the workspace, coloured by \|B\| or plain, with a legend of where and why lines end; mm/in and mT/G. No arbitrary-plane UI. |
| M6 Hardening | Partly done | Assumptions dialog and docs; scenes are saved to and opened from files. No coarse-on-drag preview, saved view settings or enforced performance budgets. |

## M3 acceptance checks

| Check | How it is verified |
|---|---|
| Probe at the centre of the default coil reads 8.958 mT | `web/e2e`, `api/tests`, gate G4 |
| On-axis chart deviates from the closed form by less than 1e-4 | Measured 9.5e-8; `web/e2e`, `api/tests` |
| Flipping polarity negates the field | `web/e2e`, `api/tests`, gate G1 |
| A disabled coil gives zero field and a "no active sources" notice | `web/e2e`, `api/tests` |
| Switching display units leaves the scene document byte-identical | `web/tests/scene.test.ts` |
| The winding cross-section renders as "no data" | `web/tests/colormaps.test.ts`, `api/tests` (no number is sent) |
| A probe within about 1.6 mm of the copper is flagged | `web/e2e`, `api/tests`, gate G5 |
| Browser smoke test: load, edit current, probe updates | `web/e2e/single-coil.spec.ts` |

## Field lines

Enable with "Show field lines" in the left panel's Field lines section. Decisions and their trade-offs are
in [ADR 0002](decisions/0002-field-lines.md); measurements are in the
[validation report](validation/report.md).

| Check | Result | How it is verified |
|---|---|---|
| 48 lines on the six-coil cube inside the 1 s budget | About 0.5 s the first time (one field table built), 0.12 s afterwards; the prototype took about 5 s | Validation report; `web/e2e` checks that edits reuse the table |
| Lines follow B | Tangent to the quadrature's field along every line; agree with a trace on the quadrature itself | `engine/tests/unit/test_fieldlines.py` |
| Field table accuracy | Below 1e-3 of the quadrature wherever not flagged, on seven winding shapes (measured 7e-5 to 9e-4) | Gate G11 |
| No line inside copper | Lines are clipped at the winding surface; start points inside a winding give no line and are counted | Engine and API tests, `web/e2e` |
| Reduced accuracy is shown | Stretches near the copper are drawn in the flag colour; the table flags at least what the quadrature flags | Gate G11, `web/tests/fieldlines.test.ts` |
| Colour means \|B\| | Same scale as the heatmap while it is shown, own colour bar otherwise | `web/tests/fieldlines.test.ts`, `web/e2e` |
| Every line end is explained | Edge of the traced region, winding, closed loop, field null or length limit, counted in the legend | API tests, `web/e2e` |

Known limits: values on a line come from the table (1e-3), not the quadrature (1e-4), so lines are for
shape and direction and the probe is for numbers. Line spacing follows the start points, not the field
strength. A line that passes a winding corner within a few hundredths of a millimetre can end on the
winding or miss it depending on the step size.

## Force on the ball (Stage 1)

Choose the preset "Coil above a ball", or "Add ball" in any scene. The model, its assumptions F1–F5 and
what a zero net force means are in [em-model.md](em-model.md) §6; measurements are in the
[validation report](validation/report.md).

| Check | Result | How it is verified |
|---|---|---|
| Exit check: one coil above the ball shows zero net force at the closed-form current | 5.6706 A from the closed-form on-axis gradient; net force 1e-8 of the weight in the engine, below 1e-5 of the weight in the UI at the typed current | Gate G15, `api/tests/test_force.py`, `web/e2e/ball.spec.ts` |
| Gradient of B agrees with differences of the validated B and with closed forms | 6e-9 against fourth-order differences (both converged), 3e-7 at default settings; loop on axis and opposed-pair centre to rounding; symmetric and trace-free to rounding | Gate G12 |
| Gradient meets the 1e-4 target where B does | Worst of five winding shapes near the copper: 7e-6 on unflagged points | Gate G12 |
| Dipole force agrees with the closed-form loop–dipole force | 5e-16 on the axis; 2e-14 off axis against the Lorentz force of the dipole's field on the loop | Gate G13 |
| Sphere volume integral equals the point dipole | 1e-14 with the field converged; 3e-9 (force) and 6e-8 (torque) at default settings | Gate G14 |
| Force is linear in the currents for a fixed moment | Per-ampere matrix reproduces the force to 1e-12 | Gate G13 |
| Probe shows the gradient of B, force in mN and in multiples of the weight, torque, and net force | Values against closed forms for a single coil and the check case | `web/e2e/ball.spec.ts`, `api/tests/test_force.py` |
| Arrows show the net or magnetic force on the ball over the slice or the workspace | Legend states the quantity, the scale and what was left out | `web/e2e/ball.spec.ts`, `web/tests/ball.test.ts` |
| No force where there is none to give | Ball touching a winding, and a free ball at a field null, show no number and say why | Gate G13, `api/tests/test_force.py`, `web/e2e/ball.spec.ts` |
| A change of current, polarity or ball reuses the cached field and gradient | No basis is recomputed; only a geometry change recomputes it | `api/tests/test_force.py`, `engine/tests/unit/test_basis.py` |
| The ball is part of the scene document | It survives validation and drive modes; a preset without a ball keeps the one in the scene | `api/tests/test_force.py`, `web/tests/ball.test.ts` |

Known limits:

- A zero net force is a balance point, not a stable hold (Earnshaw's theorem). Nothing here says whether the
  ball stays; the stiffness at a balance point is Stage 2.
- The check case needs 5.67 A, above the 5 A default limit of ADR 0003 (T4). It checks the force model; it
  is not a design.
- A free ball's direction is taken from the coil field alone. Below about 0.5 mT at the ball, Earth's field
  (not modelled) would steer it. The hold solve keeps the field at the ball above that floor.
- The ball is placed by numbers; it cannot be dragged in the viewport. One ball per scene.
- No force has been measured. ADR 0003 (T10) asks for a scale test under one wound coil before wire is
  bought; until then the statement is about the model.

## Hold solve (Stage 2)

Choose the preset "Six-coil cube", then "Hold ball (solve currents)" as the drive mode: a ball is added at the
centre and the coil currents are solved for. Type the ball's position or nudge it; the currents, the slice,
the arrows and the force readout follow. The model and its assumptions H1–H5 are in
[em-model.md](em-model.md) §7; measurements are in the [validation report](validation/report.md).

| Check | Result | How it is verified |
|---|---|---|
| Solved currents balance the ball | Net force at most 7e-14 of the weight over 125 positions, free and commanded (gate: 1e-6), from the force routine of Stage 1 and not the solver's own | Gate G16, `api/tests/test_hold.py` |
| Limits are met or the miss is stated | \|B\| at or above the floor at every solved point; `feasible` within the current limit; `over_current` with the least peak current found, which a scan of 400 random field directions does not beat | Gate G16 |
| Least power | A second formulation solved from 24 random starts never finds less power; the commanded problem is convex and agrees to 1e-6 | Gate G16 |
| Stiffness trace is never positive | At every solved point, and equal to its closed form; stiffness against second differences of the energy to 7e-7 | Gate G17 |
| Power does not depend on the turn count at fixed ampere-turns | 50, 200 and 800 turns give the same power to 1e-8 | Gate G18 |
| Centre figures as a regression | 2.533 A peak, 5.56 W, 0.5 mT, 57.3 ms; one coil above the ball 5.6706 A, 15.5 W, 50.9 ms | Gate G19 |
| Exit check: move the ball through the cube and see where the hold stops being feasible at 5 A | Down the vertical axis the hold is within 5 A at −15 mm (a coil at the limit) and not at −20 mm (6.46 A at least power; the least peak current of any hold there is 5.23 A); raising the limit to 7 A makes it feasible | `web/e2e/hold.spec.ts`, `api/tests/test_hold.py`, gate G19 |
| Hold panel | Per-coil current, voltage and power, peak current against the limit, \|B\| against the floor, unstable direction and time constant, force per ampere, force reserve; the unstable direction is drawn at the ball | `web/e2e/hold.spec.ts`, `web/tests/hold.test.ts` |
| Copper figures per coil | Fill factor in the coil's properties; resistance, voltage, power and current density at its current | `api/tests/test_hold.py`, `web/e2e/hold.spec.ts` |

Where the six-coil cube of placeholder coils stops holding the default ball at 5 A (9 × 9 × 9 positions over
±40 mm; 672 hold, 57 do not): below the centre, on and near the vertical axis around z = −20 mm (on the axis
from −21.4 mm to −18.8 mm, where the least peak current is 5.0 A to 5.3 A), in a band at z = −10 to −20 mm
toward the side faces and vertical edges, at the bottom corners, and at a few points near the vertical edges
at z = +30 mm. Everywhere else in that region the hold is within 5 A, from 0.64 W near the top to 38 W; just
outside the band on the axis it takes up to 60 W with a coil at the limit.

Known limits:

- A hold is a balance point. With steady currents the ball leaves it with a time constant of 10 ms to 80 ms; nothing here closes
  a loop.
- For a ball that is free to turn, the least-power currents and the reserve are the best a deterministic
  search finds, not proven optima. "Over the limit" means no hold within the limit was found: the least
  peak current comes from a scan of 256 directions of the field, which a scan of 400 random directions with
  every one polished does not beat at the positions checked (gate G16).
- On the vertical axis of the cube a hold with the field tilted off the axis is one of a family: turning
  the pattern of the four side coils about the axis leaves the force, \|B\| and the power unchanged. The
  power reported is that of all of them; the peak current is that of the member the search lands on
  (4.31 A to 4.39 A at z = −30 mm), which is within the limit whenever one of them is.
- The reserve of a commanded ball keeps B strictly along the commanded direction, so it is small or zero
  sideways with six coils; the reserve of a free ball assumes the ball has had time to turn.
- Copper is at 20 °C with an assumed fill factor. Heating, supply voltage and the wire gauge that goes
  with a turn count are not modelled; voltage is reported for steady current only.
- The limits and the nudge step are view settings: they are not saved in the scene document.
- A solve takes about 0.02 s to 0.05 s without the reserve where the least-power hold fits the limit and
  0.07 s to 0.2 s where the limit is active or missed; the reserve adds 0.15 s to 0.7 s (six to eight
  coils). The panel follows typing and nudging, not dragging.

## Maps and the layout scorecard (Stage 3)

Under Slice, "Quantity" turns the slice into a map of the hold by ball position. "Score layout" in the
toolbar scores the layout over the whole ball-centre region and rescoring follows every edit of a coil; the
README has the steps. The model and its assumptions M1–M5 are in [em-model.md](em-model.md) §8, the decisions
in [ADR 0004](decisions/0004-maps-and-scorecard.md), measurements in the
[validation report](validation/report.md).

Scorecards of the two reference layouts: default ball free to turn, placeholder coils, 5 A, 0.5 mT, 5 × 5 × 5
positions over the ball-centre region (±41.45 mm, faces included), reserve on 6 directions at 27 of the
positions.

| | Six-coil cube | | Eight coils on the corners | |
|---|---|---|---|---|
| Held within 5 A | 108 of 125 | | 100 of 125 | |
| Of those, with a coil at the limit | 12 | | 40 | |
| Balance only above 5 A | 17 | | 25 | |
| | worst | median | worst | median |
| Copper power [W] | 127.8 | 10.18 | 84.6 | 33.84 |
| Peak current [A] | 11.43 | 3.439 | 5.984 | 5.0 |
| Fall-away time constant [ms] | 9.206 | 23.99 | 12.06 | 27.85 |
| \|B\| at the ball [mT] | 0.5 | 1.355 | 0.5 | 0.6056 |
| Force reserve [× weight] | 0.696 | 1.25 | 0.018 | 0.70 |
| Held positions short of 0.5 × weight | 0 of 23 | | 8 of 23 | |
| Jumps between neighbouring positions, about | 136 of 300 pairs | | 86 of 300 pairs | |
| Flags | over current | | over current, reserve short | |

Neither layout holds the ball everywhere within 5 A, so both are flagged. Ranked on worst-case power all the
same, the eight corner coils are ahead (84.6 W against 127.8 W). They would hold everywhere sampled with a
6 A limit, where the cube needs 11.4 A; but they hold fewer positions at 5 A, have a coil at the limit at 40
of them, cost three times the median power and have almost no reserve at the worst held position.

| Check | Result | How it is verified |
|---|---|---|
| Exit check: scorecards for the six-coil cube and one eight-coil layout | The table above, in the engine, over HTTP and in the UI | Gate G21, `api/tests/test_maps.py`, `web/e2e/score.spec.ts` |
| Exit check: move a coil by hand and watch the score | With the top coil of the cube moved 30 mm outward the panel shows "Rescoring" and then the new figures beside the kept reference, with a verdict. On 5 × 5 × 5 positions: held at 96 instead of 108, median power 17.0 W against 10.2 W, worst case unchanged at 127.8 W. On 3 × 3 × 3, which the browser test uses: median 14.8 W against 5.8 W | `web/e2e/score.spec.ts` |
| Compare two scenes by scorecard | The cube kept as reference, then the eight-coil preset loaded: both sets of figures, the verdict and the flags of each | `web/e2e/score.spec.ts`, `web/tests/holdmap.test.ts` |
| A map is the hold solve at its nodes | Every node of a 7 × 7 map equals a single solve there; the map has the mirror symmetry of the cube | Gate G20, `engine/tests/unit/test_holdmap.py` |
| Continuation between neighbours | Each node is started from a solved neighbour, so the mirror solution with every current reversed is never picked next to its twin | `engine/tests/unit/test_holdmap.py` |
| Jumps of the free-direction solution are flagged | On three lines of the cube at 20 A a pair is flagged exactly where the hold of neither node, stepped to the other in 0.5 mm steps on its own branch, arrives at a hold as good as the one found there; a pair whose followed branch ends at the limit is flagged; a hold at the limit is not compared with one over it; a commanded ball has none. On the cube's scorecard lattice 136 of the 152 jumps found in 0.26 mm steps are flagged, and no connected pair | Gate G20; the comparison in 0.26 mm steps was run once and is not a test |
| Ball-centre region and coil keep-out | Region ±41.45 mm and keep-out ±55.8 mm for the default workspace and ball; margins in the scene document; both drawn; a winding inside the keep-out is named and flags the scorecard | `engine/tests/unit/test_region.py`, `api/tests/test_maps.py`, `web/e2e/score.spec.ts` |
| Layouts that miss the limit are ranked and flagged | `over_current` positions enter with the least power ignoring the limit and the least peak current; the rank key can put full coverage first | Gate G21, `engine/tests/unit/test_holdmap.py` |
| Slice maps | Held or not, peak current, total power, fall-away time, force reserve, \|B\| at the ball, one cell per position; a click puts the ball there | `web/e2e/score.spec.ts`, `web/tests/holdmap.test.ts` |
| An abandoned map stops | The server stops computing a map whose client has closed the connection | `api/tests/test_maps.py` |

Known limits:

- A scorecard is about the lattice it was computed on. The cube's worst-case power is 32 W on a 5 × 5 × 5
  lattice over ±40 mm, 76.9 W on 3 × 3 × 3 over the region and 127.8 W on 5 × 5 × 5 over the region: the
  worst positions are on the faces and edges of the region, a few millimetres from where the hold is cheap
  (validation report). Compare layouts on the same lattice, ball and limits; the UI says so when a
  reference was scored on another.
- A single figure does not order layouts in every respect. Moving the cube's top coil 30 mm outward lowers
  the worst-case power on the 3 × 3 × 3 lattice (61.6 W against 76.9 W) and raises the median from 5.8 W to
  14.8 W and the worst peak current from 5.9 A to 7.8 A (`examples/layout_score.py`).
- The worst-case power of a flagged layout is not achievable at the limit: it is the least power found with
  the limit ignored (M3).
- The reserve on a scorecard is on 6 directions at every second position along each axis, and on a slice
  map on 6 directions at every position. The hold panel's 26 directions can give somewhat less (M5).
- The least-power hold of a free ball is broken up: on the cube's scorecard lattice (nodes 20.7 mm apart)
  nearly half of the neighbouring pairs are jumps. The power and current figures are for holding still at
  each position, not for moving between them.
- Jump flags are a lower bound and not exact to the pair (M4). A branch that ends and one that begins
  within one 5 mm step of the check are taken for one, and a change of branch and its return between two
  nodes is not seen. For the eight corner coils about 16 of the 86 flagged pairs are connected when followed
  in 0.26 mm steps, and the count moves by one or two pairs with rounding.
- At positions where equal-power holds form a family (Stage 2), the peak current is that of the member
  found, so a map of peak current is not exactly symmetric there.
- A scorecard of 125 positions takes about 27 s for the cube and 18 s for the eight corner coils, a 9 × 9
  slice map 6 s to 9 s without the reserve and about 4 s more with it. About two thirds of the cube's
  scorecard time is the jump check. Dragging is not followed; an edit while a
  score is running abandons it and starts again.
- The hold limits, the lattice size and the kept reference are view settings: they are not saved in the
  scene document. The reference is lost on reload.
- The eight-coil layout is one placement of the placeholder coil, not an optimised one.

## Layout search (Stage 4)

"Optimise" in the toolbar opens the search; the README has the steps. The model and its assumptions L1–L5
are in [em-model.md](em-model.md) §9, the decisions in [ADR 0005](decisions/0005-layout-search.md),
measurements in the [validation report](validation/report.md).

### Results for six and eight coils

Default workspace and margins, the 12.7 mm N42 ball free to turn, the placeholder winding for every coil,
a force reserve of 0.5 × weight asked for on 6 directions at every second position, standard effort, seed 0.
The symmetry is a quarter turn about the vertical, for six coils with two of them on the axis. Each search
scored about 10 000 layouts in 6 to 14 minutes on four cores. Every layout below keeps the rules of
placement, and is a scene file in `examples/layouts/`.

```bash
uv run python engine/scripts/layout_study.py --coils 6 --symmetry rot4 --on-axis 2                 # six-coils-5A
uv run python engine/scripts/layout_study.py --coils 6 --symmetry rot4 --on-axis 2 --nodes 7 --fine-nodes 9
uv run python engine/scripts/layout_study.py --coils 6 --symmetry rot4 --on-axis 2 --max-current 8
uv run python engine/scripts/layout_study.py --coils 8 --symmetry rot4                             # eight-coils-5A
uv run python engine/scripts/layout_study.py --coils 8 --symmetry rot4 --max-current 8             # eight-coils-8A
```

Each row is the first layout of one search. All rows of a table are scored the same way, by the hold map:
on 5 × 5 × 5 positions with the reserve, and on 7 × 7 × 7 and 9 × 9 × 9 positions without it. "Held" is
positions held within the current limit; the powers are the worst case over the positions held.

#### Scored with a current limit of 5 A

| Layout | Searched with | Held, 5³ | Worst-case power | Median | Peak current | Short of reserve | Held, 7³ | Power, 7³ | Held, 9³ | Power, 9³ |
|---|---|---|---|---|---|---|---|---|---|---|
| Six-coil cube (preset) | not searched | 108/125 | 127.8 W | 10.2 W | 11.4 A | 0/23 | 295/343 | 295.7 W | 660/729 | 127.8 W |
| Eight on the corners (preset) | not searched | 100/125 | 84.6 W | 33.8 W | 6.0 A | 8/23 | 275/343 | 100.0 W | 572/729 | 105.3 W |
| `six-coils-5A` | 5 A, 5³ | **125/125** | **30.5 W** | 12.6 W | 5.0 A | 12/27 | 335/343 | 184.9 W | 705/729 | 170.0 W |
| `six-coils-5A-7x7x7` | 5 A, 7³ | 109/125 | 80.6 W | 13.1 W | 8.8 A | 16/23 | 319/343 | 36.0 W | 681/729 | 80.6 W |
| `six-coils-8A` | 8 A, 5³ | 104/125 | 50.6 W | 16.8 W | 7.0 A | 13/27 | 286/343 | 175.5 W | 587/729 | 298.2 W |
| `eight-coils-5A` | 5 A, 5³ | **125/125** | **50.4 W** | 29.1 W | 5.0 A | 21/27 | 339/343 | 51.2 W | 713/729 | 72.7 W |
| `eight-coils-8A` | 8 A, 5³ | **125/125** | **42.1 W** | 24.0 W | 5.0 A | 13/27 | **343/343** | 45.9 W | **729/729** | 58.5 W |

#### Scored with a current limit of 8 A

| Layout | Searched with | Held, 5³ | Worst-case power | Median | Peak current | Short of reserve | Least reserve | Held, 7³ | Power, 7³ | Held, 9³ | Power, 9³ |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Six-coil cube (preset) | not searched | 121/125 | 127.8 W | 10.2 W | 11.4 A | 4/27 | 0.35 × weight | 335/343 | 295.7 W | 725/729 | 127.8 W |
| Eight on the corners (preset) | not searched | 125/125 | 89.7 W | 33.8 W | 8.0 A | 8/27 | 0.32 × weight | 343/343 | 108.4 W | 729/729 | 105.9 W |
| `six-coils-5A` | 5 A, 5³ | 125/125 | 29.9 W | 12.6 W | 5.9 A | 8/27 | 0.16 × weight | 339/343 | 184.9 W | 725/729 | 170.0 W |
| `six-coils-5A-7x7x7` | 5 A, 7³ | 121/125 | 80.6 W | 13.1 W | 8.8 A | 8/27 | 0.11 × weight | 343/343 | 36.0 W | 725/729 | 80.6 W |
| `six-coils-8A` | 8 A, 5³ | **125/125** | **50.6 W** | 16.8 W | 7.9 A | **0/27** | 1.00 × weight | 327/343 | 175.5 W | 725/729 | 298.2 W |
| `eight-coils-5A` | 5 A, 5³ | **125/125** | **50.4 W** | 24.4 W | 6.7 A | **0/27** | 0.70 × weight | 343/343 | 50.4 W | 729/729 | 61.5 W |
| `eight-coils-8A` | 8 A, 5³ | **125/125** | **42.1 W** | 22.4 W | 6.2 A | **0/27** | 0.66 × weight | 343/343 | 44.6 W | 729/729 | 55.8 W |

What the tables say:

- **Six and eight coils beat the cube on the objective agreed for this stage** (5 A, 5 × 5 × 5, coverage
  first): `six-coils-5A` and `eight-coils-5A` hold the ball at all 125 positions, at a worst case of 30.5 W
  and 50.4 W, where the cube holds 108 at 127.8 W.
- **No layout has the reserve of 0.5 × weight at 5 A.** The layouts that hold everywhere do so with a coil
  at the limit at their worst positions, where nothing is left in hand. At 8 A the eight-coil layouts have
  the reserve at every position checked and hold on all three lattices: they meet everything that is asked.
  `six-coils-8A` has the reserve on the lattice it was searched on and loses positions on the finer ones.
- **The eight-coil layouts carry over to finer lattices, the six-coil layouts do not.** `eight-coils-8A`
  holds at every position of all three lattices at 5 A too. Every six-coil layout loses positions between
  the nodes it was searched on: `six-coils-5A` goes from 30.5 W on 5³ to 184.9 W on 7³, and on 9³ the cube
  is ahead of it on worst-case power while holding fewer positions. `six-coils-5A-7x7x7`, searched on the
  finer lattice, is ahead of the cube on all three lattices and holds everywhere on none.
- **A search finds a good layout, not the best one.** At 5 A the layout from the 8 A search is ahead of the
  layout from the 5 A search (42.1 W against 50.4 W, and full coverage on the finer lattices).
- Other arrangements, same effort, 5 A, 5³: eight coils with two mirror planes, 104/125 at 68.4 W; six
  coils with a half turn, 57/125 at 76.2 W; six coils with a third of a turn, where neither preset fits and
  the search starts from random layouts, 44/125 at 145.9 W, behind the cube. A search without symmetry
  started from the quarter-turn results (30 and 40 variables) returned them unchanged.
- Between 101 and 164 of the 300 pairs of neighbouring positions have a jump of the hold at 5 A, about as
  many as the cube (136). The search does not look at jumps.

| Check | Result | How it is verified |
|---|---|---|
| Exit check: layouts of six and of eight coils that beat the six-coil cube, with the comparison shown | The tables above; the layouts are in `examples/layouts/` and their scorecards are tests | `engine/scripts/layout_study.py`; `api/tests/test_example_layouts.py`; the Optimise panel's table (`web/e2e/optimise.spec.ts`) |
| Planted problem | One thin loop above the ball is put at half its radius, the closed-form optimum, within 1 µm, from three seeds; a thick coil with three ball positions is put where a scan of the height with the hold map finds the least worst-case power | Gate G22 |
| No rule of placement is broken | Layouts of random variables in every symmetry, the best-so-far layouts of a search and its results are outside the keep-out and the openings and have their windings apart, by the engine's exact clearances | Gate G23, `engine/tests/unit/test_layout_search.py` |
| The scorecard reproduces | A returned layout, saved and built again, has the returned scorecard from the hold map; over HTTP, the result's scene sent to `/api/compute/hold-map` returns the result's scorecard; in the UI, opening a result and letting the Layout score panel rescore it gives the same worst-case power | Gate G24, `api/tests/test_jobs.py`, `web/e2e/optimise.spec.ts` |
| The bound errs on the safe side | Every hold it reports balances the ball within the limits, and the hold solve needs no more power there | `engine/tests/unit/test_layout_search.py`, gate G24, validation report |
| Design variables | Direction, tilt and standoff per coil; none, one or two mirror planes, or a half, third or quarter turn, with up to two coils on the vertical; identical coils or the scene's windings | `engine/tests/unit/test_layout_search.py`, `api/tests/test_jobs.py` |
| Background run with live best-so-far | A search is a job: the panel shows its stage, the layouts tried and the best layout so far, which opens as the scene; the rest of the app stays usable; a reload of the page finds the job again | `web/e2e/optimise.spec.ts`, `api/tests/test_jobs.py` |
| Cancel | A running search stops within about 0.1 s and keeps its best layout so far | `api/tests/test_jobs.py`, `web/e2e/optimise.spec.ts` |
| Results open as editable scenes | "Open" loads a layout with the search's limits and lattice in the Layout score panel and the search's reference kept beside it | `web/e2e/optimise.spec.ts` |
| Scene files | Scene → Save downloads the scene document; Scene → Open validates a file on the server and loads it; a file that is not a scene is refused with the reason | `web/e2e/optimise.spec.ts`, `web/tests/optimise.test.ts` |
| A search is repeatable | The same request and seed give the same layouts, with or without worker processes | `engine/tests/unit/test_layout_search.py` |

Known limits:

- A search does not show that its result is the best layout (L1). Standard effort is about 10 000 layouts.
- The results are tuned to the lattice they were searched on (L3). Read the finer check beside every
  figure; the tables above have both.
- No layout found has the force reserve of 0.5 × weight at 5 A with the placeholder coils. The layouts that
  hold everywhere do so with coils at the current limit at their worst positions, where nothing is left in
  hand. At 8 A the eight-coil layouts have it.
- The best-so-far figures during a search are a bound and can be worse than the final ones (L2).
- The search does not look at jumps between neighbouring positions; the results have about as many as the
  cube.
- The six-coil layouts found do not hold everywhere between the positions they were searched on.
- A search without symmetry has not improved on a symmetric result: started from one, it returned it.
- These layouts are in the placeholder winding, which carries 4.61 A without end: within 5 A they hold
  everywhere, but at 33 to 73 of 125 positions not for long, and rewound for 5 A none of them holds
  everywhere (Stage 5, below). Supports, leads and an outer envelope are not rules (L4).
- One search runs at a time; others queue. Jobs are kept in the server's memory: a restart loses them, and
  the last eight that ended are kept.
- A search with standard effort took 6 to 10 minutes on four cores for six or eight coils on 5 × 5 × 5
  positions, with a quarter-turn symmetry or without one, and 14 minutes on 7 × 7 × 7.
- A scene file holds the scene, not the view: units, slice, hold limits, score settings and the kept
  reference are not saved.

## Windings and heat (Stage 5)

"Winding spec" in the toolbar opens the table of what to wind; "Windings" in the Optimise panel adds the
winding shape to the search; the hold panel, the slice quantity "Coil temperature rise" and the Layout
score panel show temperatures. The README has the steps. The model and its assumptions W1–W5 are in
[em-model.md](em-model.md) §10, the decisions in [ADR 0006](decisions/0006-windings-and-heat.md).

### The design this stage ends on

`examples/layouts/eight-coils-wound.json` (the scene), `examples/designs/eight-coils-wound-windings.csv`
(one line per coil: place, axis, what to wind) and `examples/designs/eight-coils-wound-design.json` (scene,
winding spec, driver requirements and scorecard, as the UI exports them).

| | |
|---|---|
| Coils | 8 identical, in two rings of four about the vertical; places and axes in the scene file |
| Winding section | Bore 76.4 mm, outer diameter 140.0 mm, length 52.1 mm (build 31.8 mm) |
| Winding | 379 turns of AWG 13 (1.83 mm bare), fill 0.600, about 15 layers of 25 turns |
| Per coil | 129 m of wire, 3.03 kg of copper; 0.847 Ω at 20 °C, 0.996 Ω at the heat limit; 12.0 mH (L/R 14 ms) |
| Heat limit | 5.24 A without end = 1987 ampere-turns, 27.4 W; kept at 5 A it settles +35.9 K (61 °C in 25 °C air) |
| Drivers | 8 bipolar channels, 5 A continuous, 7.5 A peak; 7.5 V across a warm coil at the peak; 24 V supply suggested, which changes the ampere-turns at 524 kA·t/s; at most 448 W with every coil at the peak |
| Copper, all coils | 24.2 kg |
| Limits | 5 A, 0.5 mT floor, reserve of 0.5 × weight within 7.5 A, heat limit +40 K at 12 W/(m² K) |

Its scorecard, by the hold map, with the default ball free to turn:

| Lattice | Held within 5 A | Worst-case power | Median | Peak current | Short of reserve | Least reserve | Hottest coil | Held above +40 K |
|---|---|---|---|---|---|---|---|---|
| 5 × 5 × 5 | 125/125 | 38.9 W | 18.1 W | 4.86 A | 0/27 | 0.97 × weight | +33.6 K | 0 |
| 7 × 7 × 7 (searched on) | 343/343 | 38.9 W | 19.2 W | 5.00 A | 0/64 | 1.11 × weight | +35.9 K | 0 |
| 9 × 9 × 9 | 729/729 | 46.3 W | 19.5 W | 5.00 A | 0/27 | 0.97 × weight | +35.9 K | 0 |

No flags on any of the three. The same table for the Stage 4 layouts rewound for 5 A, for a compact
alternative (`eight-coils-wound-compact`: 243 turns of AWG 14, 11.1 kg of copper, 12 V, 47 to 80 W) and for
three other searches is in em-model.md §10.

```bash
S="--symmetry rot4 --continuous 5 --peak 7.5 --inner 10:50 --length 10:70"
uv run python engine/scripts/winding_study.py --start examples/layouts/eight-coils-8A.json $S --build 8:50 \
    --check-nodes 9 --out first.json                                                # searched on 5³
uv run python engine/scripts/winding_study.py --start examples/layouts/eight-coils-8A.json --start first.json \
    $S --build 8:50 --nodes 7 --fine-nodes 9 --check-nodes 5 --out wound.json       # eight-coils-wound
uv run python engine/scripts/winding_study.py --start examples/layouts/eight-coils-8A.json --symmetry rot4 \
    --continuous 5 --peak 7.5 --inner 10:50 --build 8:30 --length 10:40 --check-nodes 9   # compact, design 2
```

Each search scored about 10 000 designs in 6 to 9 minutes on four cores, 12 minutes on 7 × 7 × 7.

### What is in

| Capability | Result | Evidence |
|---|---|---|
| Resistance and power against a hand calculation | The spec of a coil wound by the rule against the wire table (173 turns of AWG 14: 43.48 m, 0.3603 Ω, 0.811 kg, 9.01 W at 5 A), the wire length against a sum over layers, the power of a hold as Σ I²R | Gate G25 |
| Heat model as documented | The placeholder coil at 5 A by hand (+48.26 K); its continuous power 10.25 W, the "about 10 W" of ADR 0003; every node of a map against the formula | Gate G26, `engine/tests/unit/test_thermal.py` |
| Coils wound by the rule stay within the heat limit | In coils wound for 5 A no hold within 5 A is above +40 K at any position; in the placeholder winding some are | Gate G26, `api/tests/test_example_layouts.py` |
| Search over winding shapes | Planted problems with a known answer: the length of least power, and the shortest coil that holds within the heat limit | Gate G27 |
| A returned design is what it says | Saved as a scene it has the same scorecard from the hold map, and its spec is within the heat limit | Gate G27, `api/tests/test_winding.py` |
| Temperatures in the hold, maps and score | Per-coil temperature and the hottest coil in the hold panel, "held, but not for long"; map quantity "Coil temperature rise"; scorecard row and flag | `web/e2e/winding.spec.ts`, `api/tests/test_winding.py`, `api/tests/test_maps.py` |
| Winding spec, exportable | Table per group of coils wound alike, driver requirements, CSV and design file; "Derive turns and wire" rewinds the scene | `web/e2e/winding.spec.ts`, `web/tests/winding.test.ts` |
| Winding options of the search | Wound as in the scene, or for the drivers with one shape for all or one per set; ranges per dimension, wire table or any diameter, largest fill, ampere-turn budget | `web/e2e/winding.spec.ts`, `api/tests/test_winding.py` |
| The examples are what the documents say | The two wound designs hold everywhere on 5 × 5 × 5 with no flag, have the turns, gauge, copper mass and supply quoted, and are unchanged by winding them again | `api/tests/test_example_layouts.py` |

Known limits:

- **The film coefficient (12 W/m²K) is an estimate; no coil has been wound and measured.** Every temperature
  and every heat limit follows it; the continuous current goes with its square root. Wind one coil, run it
  at 5 A until it settles, compare with +35.9 K, and set the coefficient in the heat model. Gate G26 gains
  that case then.
- One temperature per winding, each coil alone in still air: no gradient to the middle of the winding, no
  heating by neighbours, no former or mount (W1). No temperature against time: how long the peak current
  may be kept is not computed (W2).
- The fill factor of 0.6 counts copper only and needs a neat winding; layers and turns per layer are
  estimates (W3). Leads, the former and its flanges are not in the dimensions.
- Copper mass and the size of the device are not weighed by the layout search (W4): 24 kg of copper for a
  4 in work area is what least power asks for. The compact design shows the trade. The guided design
  (below) weighs them: it looks for the least winding volume within a watt budget.
- The supply voltage is a suggestion (W5). Mutual inductance between the coils and the rate a controller
  needs are not in it.
- A hold is not refused for heat, only flagged (ADR 0006, W-2). In a winding that was not chosen by the
  rule, "held" can mean held for a while.
- In the UI a search runs on one lattice with one finer check; the design above was searched on 7 × 7 × 7 and
  checked on two more from the script.
- A search over shapes takes as long as a layout search: 6 to 12 minutes with standard effort.

## Guided design

The Optimise panel opens on it. The model is in [em-model.md](em-model.md) §11, the decisions in
[ADR 0007](decisions/0007-guided-design.md).

### Results

Default ball and workspace, reserve 0.5 × weight, budget 100 W, current and voltage free, searched on
7 × 7 × 7 positions and checked on 9 × 9 × 9 (the defaults), seed 0, four cores. The scenes as they are
wound do not hold everywhere within 5 A (905 cm³ and 1206 cm³ of winding).

| Coils, mode, effort | Time | First design | Winding | Copper | Worst-case power, warm | Drivers, continuous / peak | Held, 7³ | Held, 9³ |
|---|---|---|---|---|---|---|---|---|
| Six-coil cube, `size`, standard | 98 s | `not_covered` | 2452 cm³ | 13.2 kg | 86.1 W | 2.74 / 4.11 A, 11.9 V | 339 of 343 | 725 of 729 |
| Six coils, `joint`, quick | 478 s | `check_short` | 1731 cm³ | 9.29 kg | 54.4 W | 3.74 / 5.61 A, 10.2 V | 343 of 343 | 713 of 729 |
| Eight coils, `joint`, quick | 639 s | `all` | 4207 cm³ | 22.6 kg | 95.0 W | 3.24 / 4.86 A, 11.7 V | 343 of 343 | 729 of 729 |

One of the three meets everything. Searched on 5 × 5 × 5 the same problems return much smaller designs
(678 to 1316 cm³) that meet everything on that lattice and hold 86 to 94 % of 7 × 7 × 7; that is why the
default lattice is the finer one and the check is ranked on. The tables and the account are in
ADR 0007, "Results" and V-11.

### What is in

| Capability | Result | Evidence |
|---|---|---|
| Least volume on planted problems | One coil kept on its line, its length the variable: the shortest coil that holds within the heat limit; the shortest within a watt budget; a budget that cannot be met returns the design of least power and says so | Gate G28 |
| Current and voltage left open | The same least volume as with drivers given, and a design that takes the nominal 12 V (or the voltage limit) at the current it names | Gate G28, `engine/tests/unit/test_guided.py` |
| A kept layout keeps what it must | Lines, axes and standoffs of the six-coil cube; coils of one symmetry set alike; heat limit and budget met by the hold map of the returned coils alone | Gate G28 |
| Four modes with their phases | `size` and `size_each`: size, score. `layout_then_size`: layout, size, score. `joint`: layout, size (one shape, then a shape per set), joint, score, and nothing worse than `layout_then_size` with the same seed. Searching the places also sizes the scene's own layout. The same request with the same seed gives the same result | `engine/tests/unit/test_guided.py`, `api/tests/test_guided.py` |
| A design is what it says | Its scene sent to `/api/compute/hold-map` with its limits returns its scorecard; its winding spec is within the heat limit and the voltage it names | `api/tests/test_guided.py` |
| One job channel | Kind `guided` beside `optimise`: queued, followed over server-sent events, cancelled with the best so far kept, found again after a reload | `api/tests/test_guided.py`, `web/e2e/guided.spec.ts` |
| Progress banner | Under the toolbar while a job runs and after it ends: mode, "Phase k of n" and its name, bar and percent, best so far, time, Cancel; "Show results", "Dismiss". The status bar keeps reporting ordinary computing | `web/e2e/guided.spec.ts`, `web/tests/guided.test.ts` |
| Guided panel | What is held, read from the scene; "Search coil poses" and "Identical coils / Per-coil sizes" with the mode they give, "Joint layout & coil sizing" with a note on its runtime; size ranges; watt budget, heat limit, current and voltage limit (empty: free); the designs beside the scene as it is | `web/e2e/guided.spec.ts` |
| Nothing changes the scene without "apply" | A finished job leaves the scene as it was; "apply" loads a design with its limits and scores it beside the scene it replaces; "Restore previous scene" puts back the scene, its limits and its heat model | `web/e2e/guided.spec.ts`, `web/tests/guided.test.ts` |

Known limits:

- A search finds good designs, not the best one (V1 with L1): another seed or more effort can find a smaller
  design. "Quick" is a first look; its results for the same problem differ by tens of percent.
- Holding is known at the positions of the lattice and of the check, not between them. A design of least
  volume only just holds the positions it was searched on, and the current a hold needs is not monotone
  between two of them. With the defaults a run often ends with a first design that is `check_short` or
  `not_covered` (two of the three above); the summary then names the positions missed and the current the
  hardest needs. A bound that holds between the positions is not in (ADR 0007, "Not settled here").
- The UI searches on at most 7 positions per side, since the check on two more must stay within the
  largest map the API computes (1100 nodes).
- The reserve of the hold map is a lower bound from a local search. Close to its limits a design can be
  listed as short of the reserve at a node where the reserve is there (V6; ADR 0007, "Not settled here").
- All coils of a design share one driver current (V3). With sizes per coil the small coils are not driven
  to their own best.
- The first step of "Layout search, then coil sizing" looks for the least power with coils of the scene's
  first shape. A layout that is best for that shape is not always the one that sizes smallest; the scene's
  own layout is sized beside the layouts found for that reason, and the joint search goes on from both.
- The budget counts the steady hold in the warm copper at the lattice nodes: not the force reserve, not the
  drivers' losses, not positions between the nodes (V2).
- One snapshot of the scene before an apply, not an undo history.
- Everything of Stage 5 that follows the film coefficient follows it here: every size found moves with it.

## Spherical workspace

The model is in [em-model.md](em-model.md) §8 and §9, the decisions in
[ADR 0008](decisions/0008-spherical-workspace.md).

### Results

The six-coil cube and the eight corner coils, standing where they do around the default box, scored on the
sphere of 101.6 mm diameter and on the box: default ball free to turn, 5 A, 0.5 mT, 5 × 5 × 5 positions,
reserve at every second node (gates G29 and G21).

| | Six-coil cube | | Eight coils on the corners | |
|---|---|---|---|---|
| | sphere | box | sphere | box |
| Held within 5 A | 120 of 125 | 108 of 125 | 100 of 125 | 100 of 125 |
| Worst-case power [W] | 48.9 | 127.8 | 75.3 | 84.6 |
| Median power [W] | 9.29 | 10.18 | 37.6 | 33.8 |
| Worst peak current [A] | 7.59 | 11.43 | 5.34 | 5.98 |
| Worst force reserve [× weight] | 0.70 | 0.70 | 0.39 | 0.02 |

The cube's worst case in the sphere is 38 % of its worst case in the box, whose worst positions are on its
lower edges; on 7 × 7 × 7 positions it is 54.7 W against 296 W. On worst-case power the corner coils rank
ahead of the cube in the box and behind it in the sphere. Neither layout holds everywhere at 5 A in either
shape.

The guided design for six coils on the sphere, with the settings of the section above (reserve
0.5 × weight, budget 100 W, current and voltage free, 7 × 7 × 7 searched and 9 × 9 × 9 checked, seed 0):

| Mode, effort | Time | First design | Winding | Copper | Worst-case power, warm | Drivers, continuous / peak | Held, 7³ | Held, 9³ |
|---|---|---|---|---|---|---|---|---|
| Six coils, `joint`, quick | 522 s | `all` | 703 cm³ | 3.45 kg | 42.9 W | 1.65 / 2.47 A, 12.0 V | 343 of 343 | 729 of 729 |
| Six-coil cube, `size`, quick | 74 s | `not_covered` | 3558 cm³ | 19.1 kg | 34.1 W | 3.02 / 4.53 A, 12.0 V | 339 of 343 | 729 of 729 |
| Six-coil cube, `size`, standard | 68 s | `not_covered` | 3433 cm³ | 18.4 kg | 36.1 W | 3.13 / 4.69 A, 12.0 V | 339 of 343 | 729 of 729 |

With the coils placed by the search the design meets everything on both lattices, with 41 % of the winding
of the box's `joint` design (1731 cm³, `check_short`). With the cube kept on its axes, 7.55 mm clear of
the keep-out sphere as the preset stands, the search finds no single size that holds four positions on
the lower half of the surface; the quick design misses them by 0.7 % of its continuous current and is
the one that misses by least, not the smallest. One run each, one seed.
The account is in ADR 0008, "Results".

### What is in

| Capability | Result | Evidence |
|---|---|---|
| A workspace with a shape | `Workspace` holds a box or a sphere with the grid spacing and the two margins; the ball-centre region and the keep-out have its shape. The default is the 4-inch box | `engine/tests/unit/test_volume.py`, `test_region.py` |
| The lattice of a sphere | A box lattice drawn in onto the ball (`SphereGrid`): the outer nodes on the surface, evenly spaced shells, the cube's symmetries, the box lattice's indices and node count; a cut by a plane is a disc with the outer nodes on its rim | `engine/tests/unit/test_grids.py`, gate G29 |
| Maps and scorecards of a sphere | A map equals the single hold solve at each node; nodes shared with the box lattice hold the same; the scorecards of the two reference layouts | Gate G29 |
| Keep-out of a sphere | The clearance of a winding to the keep-out sphere in closed form, against a dense sample of the winding's surface; the presets around a sphere stand clear of it (7.55 mm for the cube) | Gate G29, `engine/tests/unit/test_region.py` |
| Layouts around a sphere | Every layout tried is outside the keep-out sphere and the openings, in every symmetry; a coil with no standoff touches the sphere; an opening starts where its corners meet it; a search returns layouts that keep the rules, with the scorecards of their scenes | Gate G29, `engine/tests/unit/test_layout_search.py`, `api/tests/test_jobs.py` |
| Guided design for a sphere | A design is sized for the scene's sphere and its scorecard is that of its scene on the sphere | `api/tests/test_guided.py`, `web/e2e/sphere.spec.ts` |
| The shape on the wire | `workspace.shape` is `box` or `sphere`; regions and `region_m` name their shape; a document without `shape` is a box and is returned with it; a sphere without a radius, or with box fields, is rejected | `api/tests/test_schema.py`, `test_maps.py`, `test_example_layouts.py` |
| Shape control | Box and Sphere in the workspace's properties; a box becomes the largest sphere inside it and a sphere the cube around it, so the default box comes back unchanged; centre and radius are edited in mm or inches; a saved scene names the shape and a scene from before opens as a box | `web/e2e/sphere.spec.ts`, `web/tests/scene.test.ts` |
| The sphere in the 3D view | The workspace as three great circles and its rim as the camera sees it; the ball-centre region and the keep-out as dashed spheres, the keep-out red while a winding is inside it | `web/e2e/sphere.spec.ts` (the view changes); looked at by hand |
| Maps on any lattice | A slice map is drawn as one cell per node from the nodes' positions: the rectangle it was in a box, a disc of bent cells with a round outline in a sphere | `web/tests/holdmap.test.ts`, `web/e2e/sphere.spec.ts` |
| Arrows and field lines in a sphere | Placed in the workspace, arrows outside the sphere are not drawn and the legend counts them (164 of 343 at the default density); the length scale is over the arrows drawn; field lines start inside the sphere only | `web/tests/arrows.test.ts`, `web/tests/scene.test.ts`, `web/e2e/sphere.spec.ts` |

Known limits:

- A score of a sphere and one of a box are over different positions; only the centre and the nodes on the
  axes through it are shared. Compare layouts within one workspace (M2).
- The nodes of a sphere are not evenly spaced: between about half and 1.3 times the step along the axes.
  A jump is looked for across steps of different lengths, and a median is over nodes, not over volume.
- A slice map that is not through the centre of the sphere samples a disc lattice of its own, not a layer
  of the positions the scorecard used.
- The presets stand around the cube that bounds a sphere, not at its keep-out; a search or a guided design
  draws the coils in (ADR 0008, S-5).
- Arrows and field lines in a spherical workspace use the box lattice of the cube around it, clipped; near
  the surface of the sphere the arrows are as coarse as that lattice.
- An older FluxLab does not open a scene saved by this one: the workspace names its shape, which the older
  schema rejects (ADR 0008, S-6).
- An access opening is a square passage along an axis, also on a sphere.
- Holding between the positions is not known, as for a box.

## Control view

The model is in [em-model.md](em-model.md) §12, the decisions in
[ADR 0009](decisions/0009-control-plant-view.md).

### Results

The eight-coil wound design (`examples/designs/eight-coils-wound-design.json`: 5 A continuous, 7.5 A
peak, +40 K) opened and put in the Control view, the ball at the centre: 14.94 A in all and 42.7 W
(38.9 W in copper at 20 °C), the largest coil current 4.19 A, the largest voltage 3.95 V. Stepped 5 mm
down from there: 16.92 A and 58.9 W, the hottest coil 34.5 K above the air of the 40 K allowed. The
six-coil cube with its placeholder winding at the centre: 7.56 A and 5.82 W, 2.53 A in the top coil; 20 mm
lower the hold needs 6.46 A in a coil where 5 A is the limit, and the panel says so.

How fast the figures follow, measured against `fluxlab serve` on four cores with the requests of the
client played by a script, the ball moving all the time on the eight-coil design: a hold alone, 28 a
second; with the pictures as the view asks for them (the slice, the force arrows and the force on the
ball taking turns, the field lines on their own), 11 holds a second, 18 of the quick pictures, and a
field-line picture every 2 s. With every picture asked for at once the hold fell to 2.5 a second, which
is why they take turns (ADR 0009, C-6). The drawing in a browser with a graphics card has not been
timed: the automated tests run on software WebGL.

### What is in

| Capability | Result | Evidence |
|---|---|---|
| What coils draw | `drive_load`: per coil the resistance, voltage and power of the winding at its steady temperature and at 20 °C; for the set the sum of the current magnitudes, the power and the largest voltage; infinite where a coil has no steady temperature; a disabled coil draws nothing | Gate G30 (by hand for one coil and for the cube's hold), `engine/tests/unit/test_load.py` |
| The load in the hold response | `warm_resistance_ohm`, `warm_voltage_V`, `warm_power_W` per coil, `total_current_A`, `total_warm_power_W`, `max_warm_voltage_V`; `null` without a steady temperature and without a hold; P1–P3 and the statement in `/api/model` | `api/tests/test_hold.py` |
| A hold per position, quickly | The hold without the force reserve has the currents of the hold with it, to 1e-12 A; a few tens of milliseconds for eight coils | Gate G30 |
| Entering and leaving | Mode → Control: the ball is selected (a default ball is added to a scene without one), force arrows and field lines are switched on, the right side is the plant panel, the tools that edit or search are hidden, the scene tree selects only. Mode → Design gives back the scene, the selection and the view as they were; opening a scene or a design file in Control stays in Control | `web/tests/control.test.ts`, `web/e2e/control.spec.ts` |
| The plant panel | Per coil: current, voltage, power, a bar of the current against its limit, flags for a coil over the current or the heat limit; totals of current and power, the largest current and voltage, the hottest coil; the status of the hold in words, and the figures blank where nothing holds | `web/tests/control.test.ts`, `web/e2e/control.spec.ts` |
| Moving the ball | Dragged in the 3D view in the plane through it parallel to the slice (facing the camera when that plane is nearly edge-on), kept inside the ball-centre region, on a 0.1 mm lattice; typed and stepped as in the hold panel; a drag elsewhere orbits | `web/tests/control.test.ts` (the geometry), `web/e2e/control.spec.ts` (a drag in the browser) |
| Following | Requests start at once, one in flight per result, the newest waiting, results in order; the quick pictures take turns; a result that is behind the ball is shown and marked as still computing | `web/tests/requests.test.ts`, `web/e2e/control.spec.ts` |
| Design files | Scene → Open reads a design file as its scene with its limits and heat model | `web/tests/control.test.ts`, `web/e2e/control.spec.ts` |

Known limits:

- Nothing is controlled. The ball is placed, each position is a hold of its own, and nothing is said of
  the way between two positions, of the force a move takes or of what keeps the ball in a hold that is
  not stable (P1).
- The figures are steady: every winding at the temperature it reaches after minutes in that hold. While
  the ball is moved the copper is somewhere between, and so are voltage and power (P2). The voltage a
  change of current takes is not in them (W5).
- Where several holds take the same power, the one that continues from the position before is shown, and
  the figures then depend on where the ball came from: on the axis of the eight-coil design 5 mm under
  the centre, 16.92 A and 58.9 W from the centre against 17.63 A and 58.0 W from the currents the design
  is saved with (em-model.md §12).
- The total current is the sum of the coil currents' magnitudes, which is what linear drivers draw. A
  switching driver draws less from its supply (P3).
- The field lines trail the ball by a second or two while it is dragged, on four cores.
- The ball is dragged in one plane at a time; the third coordinate is typed or stepped, or the slice
  plane is changed.
- A coil cannot be switched off in the Control view, and limits are those of the design.

## Gaps to finish V0.1

Field views

- Field lines are in (see below). Not in: start points on an arbitrary plane, picking a line to read values
  along it, and line spacing that encodes field strength.
- Slices on arbitrary planes, and arrows on them. The API accepts any plane; the UI offers XY, XZ and YZ
  with an offset.
- Field components (Bx, By, Bz) as slice quantities; only |B| is drawn.

Interaction

- Move and rotate coils with handles in the viewport. Placement is by numbers in the properties panel.
- Coarse preview while a geometry edit is in progress, then refinement. Today every geometry edit runs at
  full resolution: about 0.25–0.4 s for one coil and 0.4 s for the six-coil cube at the default view, and
  about 1 s for a tight six-coil slice close to the copper, which is over the 500 ms budget.
- Undo and redo.

Server

- Only the layout search and the guided design are jobs with progress. Every other request is plain HTTP and the client aborts
  superseded requests. A map of the hold stops on the server when its request is aborted; every other
  computation already started runs to completion.

Project

- Saving of view settings with a scene (scenes themselves are saved and opened as files).
- Enforced performance budgets in CI.

Validation

- G9: cross-check against an axisymmetric FEM solve (FEMM). Not run. (G11, the field table behind field
  lines, G12–G15, gradient and force, G16–G19, the hold solve, G20–G21, maps and the scorecard, G22–G24, the
  layout search, G25–G27, windings and heat, G28, the guided design, G29, the spherical workspace, and G30,
  what the coils of a hold draw, are in place and run in CI.)
- G10: comparison with a Hall-probe measurement of a wound coil. Not run; until then the accuracy statement
  is about the model, not about a physical coil. The same coil would give the heat model its first
  measurement (G26).
- The UI has been run in Chromium only: the automated browser tests (software WebGL) and a manual pass in
  desktop Chrome on Linux. Firefox, Safari and Windows are untested.
