# ADR 0007: guided design: the smallest coils within a watt budget

Status: proposed with the implementation, 2026-12-04. The choices below were made while building the guided
Optimise flow and are open to review; each says what it costs and what the alternative was.

## Context

Stage 5 ([ADR 0006](0006-windings-and-heat.md)) ended on a design that can be built and left "mass, size and
cost as objectives" open. The layout search ranks on worst-case hold power: with the windings in the search
it prefers large coils, because a large coil sheds more heat and needs less power. That answers "how little
power can this take", not "how small can this be made".

The question now asked of the Optimise panel is the second one. Given a workspace, a ball and a number of
coils, find the coils of least copper that hold the ball everywhere, where

- the supply and the cooling are built for a known power, the watt budget;
- no coil overheats, by the coil model;
- a driver gives no more than a current and a voltage, if the user has drivers in mind, and otherwise the
  design should say what drivers it needs.

Two switches say what may change: whether the places of the coils are searched or kept, and whether the
coils are identical or sized one by one. The user watches a long job from a banner and decides at the end
whether a design replaces the scene.

Measured figures quoted here are from `engine/scripts/guided_study.py` on four cores, from gate G28 and
from the tests. The model is in [em-model.md](../em-model.md) §11.

## Decisions

### V-1. The objective is the winding volume of all coils

Σ π (r_outer² − r_inner²) × length over the coils. The copper mass follows it at a given fill factor and is
reported beside it.

- Volume is what the question names, and it is a property of the geometry alone: it does not change with
  the wire gauge the rule picks, so the search does not chase steps of the wire table.
- Price: formers, mounts and the room the coils take up are not counted. A least-volume design sits on one
  of its limits by nature and has no margin on it; the documents and the assumptions dialog (V1) say to
  ask for the margin wanted (a lower budget, a larger reserve) instead of adding it afterwards.
- Rejected: copper mass, which adds the gauge steps to the objective for no gain; the volume of the
  bounding box of the coil set, which is what a housing costs but would need a notion of the build that
  the scene does not have.

### V-2. The watt budget bounds the worst-case hold power in the warm copper

For each lattice node, the copper power of every coil at the steady temperature it reaches in that hold
(`warm_power`, the balance of ADR 0006 W-1), summed over the coils; the budget bounds the largest of these.
Default 100 W in the UI and the API; `null` is no budget.

- "Infrastructure" means the supply and the cooling, which see the warm power, not the 20 °C figure the
  scorecard quotes. At the heat limit the two differ by 18 %.
- It is a steady figure for a steady hold. The force reserve is taken for seconds and is not in the
  budget, nor are the losses of the drivers.
- Price: a second power figure beside the scorecard's. The result names it `supply_power_W` and the table
  calls it "Worst power, warm".
- Rejected: bounding the sum of the coils' continuous powers (what the coils could take if all ran at
  their heat limit at once). No hold does that: on the designs of the results below that sum is 1.4 to 2
  times the worst-case hold power.

### V-3. Heat is always a limit; current and voltage are limits only if given

Every candidate is wound by the rule of ADR 0006 W-3, so the continuous current of the drivers is the heat
limit of each coil, and a hold within that current cannot overheat a coil. That is not optional.

- A current limit is the most a channel gives. Holds are kept within the limit divided by the peak ratio
  (1.5 by default) and the reserve is taken within the limit, as in W-4.
- A voltage limit is the steady voltage across a coil at its heat limit carrying the largest current. The
  winding rule gained a cap on the turns for it (`WindingRule.max_voltage`).
- Left open, the current is not a variable of the search. Field, copper power and volume depend on the
  ampere-turns and the section; the turn count only trades amperes for volts. So a design with the current
  open is wound for the current at which its most loaded coil takes the voltage limit at its heat limit, or
  12 V (`NOMINAL_COIL_VOLTAGE`) if that is open too, and reports the current and the voltage it needs. The
  limits of the hold are then the design's own (`OptimisedLayout.limits`), not a setting of the search.
- Price: all coils of a design share one driver current, so with sizes per coil the small coils are not
  driven to their own best. With a wire table the trade of amperes for volts is in steps of a gauge.
- Rejected: the current as a search variable. It adds a dimension along which the objective is flat.
  Rejected: refusing to run without a current limit, which is what the layout search does; the request was
  that an empty limit means free.

### V-4. A kept layout is kept as lines, with its own symmetry

With the poses not searched, each coil stays on the line from the centre of the workspace through its own
centre, keeps its axis and keeps its standoff from the coil keep-out. As its section changes it moves along
that line (`kept_layout`, `kept_design`). The symmetry of the scene's coils is detected, and "a size per
coil" is a size per set of coils that symmetry maps onto each other; a layout without symmetry gets a size
for every coil.

- Frozen centres would make every smaller coil stand further from the ball than it needs to, and every
  larger one cut into the keep-out. The standoff is what the user chose; the centre followed from it.
- A size per symmetry set keeps a symmetric scene symmetric and keeps the unknowns few: three sets and
  nine variables for the six-coil cube, where a size per coil would be eighteen.
- Price: a scene whose coils were placed for other reasons than standoff is reshaped in a way its author
  did not intend. The kept layout keeps the names and the order of the scene's coils, so the result reads
  as the same scene resized.

### V-5. Four modes from two switches, and the joint one is named

| | identical coils | a size per coil |
|---|---|---|
| layout kept | `size`: one shape for all coils | `size_each`: a shape per symmetry set |
| layout searched | `layout_then_size`: the places first, for the least worst-case power with coils of the scene's first shape (clipped into the ranges); then one shape for each layout found and for the scene's own | `joint`: those two steps, a shape per symmetry set on each layout, then places and shapes as one search for the least volume, from those designs |

- `layout_then_size` is two searches because the first has a well-posed goal of its own and the second
  has three variables. It costs about a layout search. The layout that is best for the starting shape is
  not always the one that sizes smallest (at quick effort the six-coil cube sized where it stands came out
  smaller than the layouts found for it), so the scene's own layout is sized beside the layouts found,
  where it has the coil count and the symmetry searched.
- `joint` has the layout's variables and three per symmetry set, and its objective has plateaus where
  nothing holds. Three ways of running it were tried and dropped:
  - cold, at quick effort: no design that covers the lattice;
  - from the starting layouts sized where they stand: 2704 cm³ for eight coils at standard effort, where
    the two steps found 1230 cm³ with the same effort;
  - from the designs of the two steps: nothing smaller than those designs, neither for eight coils at
    standard effort with a population spread over the whole space, nor for six coils at quick effort
    with a population on those designs and near them.

  It therefore goes from coarse to fine. It runs the two steps (phases `layout` and `size`). In the same
  `size` phase it then sizes each layout per symmetry set, starting from the one shape found for it. The
  search of places and shapes together (phase `joint`) starts from all of these designs: the population of
  its first start is those designs and designs near them (every variable moved by a normal step of 4 % of
  its range), its other starts are anywhere. The designs it started from are scored beside what it finds.
  With the same seed it therefore returns nothing worse than `layout_then_size`, at about twice the
  runtime.
- The UI calls it "Joint layout & coil sizing" and says that it runs longer before it is started; the
  banner names the mode and the phase while it runs.
- The searches over sizes alone use less than the effort asked for (one start, a population of six per
  variable, at most 20 + 4 per variable generations), since they have few variables.

### V-6. The score keeps the tiers of the layout search, with the volume inside the first

A design that meets everything scores its volume. Below it, in this order: short of the reserve, over the
budget, over the current, no balance, collides, not placed (ADR 0005 L6, with the budget tier added). Each
lower tier slopes toward meeting what it misses, and carries 1 % of the volume score so that a plateau
still slopes toward smaller designs.

Returned designs are scored by the hold map like a scene and ranked on that: first on what they meet
(`all`, `reserve_short`, `over_budget`, `check_short`, `not_covered`; V-11 for the fourth), then on volume.

- Price: a search that cannot meet the budget returns the design that misses it by least, labelled
  `over_budget`, rather than failing. The summary line says so and names the miss.

### V-7. The quick bound scans the direction of the force asked for

The bound of ADR 0005 L5 looks for a balance along a fixed set of field directions. At the centre of a
layout whose symmetry leaves every coil's gradient diagonal in the same axes (the cube), a sideways push of
the reserve check has a balance only along the push itself or within a mirror plane, and none of the fixed
directions is one. The bound reported "no balance" there, and every sizing of the cube stalled on it. The
direction of the force asked for is now one of the directions scanned.

- This changes the bound for every search: it can only find a balance where it found none, so it stays on
  the safe side. Gates G22 to G24 and G27 and the search tests pass unchanged.

### V-8. One job channel, a second kind of job

`POST /api/jobs/guided` submits a job of kind `guided` to the registry of ADR 0005 L9. It is followed and
cancelled like a search, over the same events. Its progress and result are separate fields of the status
(`guided_progress`, `guided_result`), and those of the layout search stay as they were.

- Progress has a phase (`layout`, `size`, `joint`, `score`), its number and count, and a fraction over the
  whole job that weights the phases by the designs each is expected to score.
- Rejected: a union type in `progress` and `result`. Every client of the layout search would have had to
  narrow it.

### V-9. Nothing changes the scene but "apply", and apply can be taken back

A job reads the scene when it starts and returns scene documents. The panel lists the designs beside the
scene as it is. "Apply" loads a design as the scene, sets the hold limits to those the design was wound
for, and keeps the scorecard of the replaced scene as the reference of the score panel. The scene before
the first apply is held in the store until it is restored, kept or the result is dismissed; "Restore
previous scene" puts back the scene, its preset name, its limits and its heat model.

- The best design of a running or cancelled job can be applied and taken back the same way.
- Price: one snapshot, not an undo history. Applying a second design keeps the first snapshot.

### V-10. A banner for jobs, the status bar for the rest

While a job runs, a band under the toolbar shows the mode, "Phase k of n" with its name, a progress bar
with the percent, the best design so far in one line, the time, and Cancel. It is there whether or not the
panel is open, stays when the job ends ("Finished", with "Show results" and "Dismiss"), and shows the
layout search too. The status bar keeps reporting the ordinary computing of the scene.

### V-11. Designs are searched on 7 × 7 × 7 positions, checked on a finer lattice, and the check counts

The first runs searched on 5 × 5 × 5 positions, as the layout search does by default. Every design below
held all 125 of them, with the reserve and within the budget. On 7 × 7 × 7 they did not hold everywhere:

| Design, searched on 5 × 5 × 5 | Winding volume | Held on 7 × 7 × 7 | Current needed where not held |
|---|---|---|---|
| Six-coil cube, `size`, quick effort | 1294 cm³ | 319 of 343 | 1.01 to 1.39 × the design's continuous current |
| Six coils, `joint`, quick effort | 678 cm³ | 323 of 343 | 1.14 to 1.52 × |
| Eight coils, `layout_then_size`, standard effort | 1230 cm³ | 307 of 343 | 1.02 to 1.30 × |
| Eight coils, `joint`, standard effort | 1012 cm³ | 294 of 343 | 1.07 to 1.51 × |

The positions not held lie between the sampled ones, mostly in bands of heights. For the last design they
are all 49 nodes of the layer one third of the way up from the centre, between the layers at the centre and
half way up that the search sampled. Along a vertical edge of the region the current the hold
needs is 0.26 of the limit at mid-height, 1.51 a third of the way up from there, and 1.00 half way up.

This is what a search for the least volume does to a limit that is only sampled. It shrinks the coils
until the positions sampled are only just held (V-1), and the current a hold needs is not monotone between
them. The layout search for the least power has the same blind spot, but its designs have margin: the
Stage 5 design holds on 5, 7 and 9 nodes per side.

- The guided design therefore searches on 7 × 7 × 7 positions by default, in the API and in the UI, and
  checks what it finds on 9 × 9 × 9 unless the check is turned off.
- The check counts. A design that holds at every position of its own lattice and not at every position of
  the finer one is `check_short`, ranked after every design that holds on both, whatever else it meets,
  and before one that does not hold on its own lattice. The table shows the positions held on the finer
  lattice, and the summary says to search again with more positions per side.
- The layout search's ranking is not changed: there the check is reported and not ranked on, as before.
- Price: time. A hold map on 7 × 7 × 7 has 2.7 times the nodes of one on 5 × 5 × 5. The search itself judges candidates
  by the quick bound and grew less than that: the six-coil cube sized where it stands took 59 s on
  5 × 5 × 5 and 90 s on 7 × 7 × 7, six coils searched jointly 338 s and 478 s (quick effort, four cores).
  The check on 9 × 9 × 9 adds 30 to 45 s of one core per design returned.
- Price: with the defaults, a run often ends with no design that is `all` (Results). That is the finding
  reported, not hidden: the summary names the positions missed and the current the hardest of them needs.
- Rejected: a margin on the current (hold within a share of the continuous current). The bands need up
  to 1.5 times the current; a margin that large would oversize every design, and a smaller one would be
  a guess. Rejected: repeating the search on the lattice of the check when a design fails it; the result
  would then be unchecked in turn.
- Not solved: a design that passes holds at the nodes of two lattices. Nothing is known of a feature
  narrower than the spacing of the finer one (assumption V7).

## Results

Six-coil cube and eight coils on the corners, default ball and workspace, reserve 0.5 × weight, budget
100 W, the default heat limit, current and voltage free, AWG wire, seed 0, four cores. "Power" is the
worst-case hold power in the warm copper, the figure the budget counts. The scene as it is wound, held
within 5 A, does not hold everywhere in either preset (905 cm³ and 1206 cm³ of winding).

Searched on 7 × 7 × 7 positions and checked on 9 × 9 × 9, the defaults:

| Coils, mode, effort | Tried | Time | First design | Winding | Copper | Power | Drivers, continuous / peak | Held, 7³ | Held, 9³ |
|---|---|---|---|---|---|---|---|---|---|
| Six-coil cube, `size`, standard | 732 | 98 s | `not_covered` | 2452 cm³ | 13.2 kg | 86.1 W | 2.74 / 4.11 A, 11.9 V | 339 of 343 | 725 of 729 |
| Six-coil cube, `size`, quick | 524 | 90 s | `not_covered` | 2515 cm³ | 13.5 kg | 69.4 W | 2.69 / 4.04 A, 12.0 V | 339 of 343 | 725 of 729 |
| Six coils, `joint`, quick | 5100 | 478 s | `check_short` | 1731 cm³ | 9.29 kg | 54.4 W | 3.74 / 5.61 A, 10.2 V | 343 of 343 | 713 of 729 |
| Eight coils, `joint`, quick | 6022 | 639 s | `all` | 4207 cm³ | 22.6 kg | 95.0 W | 3.24 / 4.86 A, 11.7 V | 343 of 343 | 729 of 729 |

- The cube with identical coils kept in place does not hold four of the 343 positions; they need 1.04
  times the continuous current of the design. At both efforts the coils end at an outer diameter of
  108.7 mm, which looks like the clearance to their neighbours deciding it. That was not followed up.
- The six-coil joint design has three sizes. The 16 positions of the check it misses need 1.01 to 1.43
  times its continuous current (median 1.07), all within the peak current of its drivers: held for a
  while, with more heat than the limit allows. The second and third design of that run (1975 and
  2011 cm³) miss 8 and 9 positions of the check.
- The eight-coil joint design holds on 9 × 9 × 9 and on 11 × 11 × 11 too (1331 of 1331). It is the one
  design in this table that meets everything, at 3.5 times the winding of the eight-coil scene, which does
  not hold everywhere.
- The two joint runs were made before the check was part of the ranking; the designs of the first were
  scored on 9 × 9 × 9 afterwards with the same routine, and the order they are listed in is the one the
  ranking gives.

Searched on 5 × 5 × 5 positions, for what a coarser lattice returns. Every first design below meets
everything on its own lattice, and none holds all of 7 × 7 × 7 (V-11):

| Coils, mode, effort | Tried | Time | Winding | Copper | Power | Drivers, continuous / peak |
|---|---|---|---|---|---|---|
| Six-coil cube, `size`, quick | 569 | 59 s | 1294 cm³ | 6.95 kg | 65.2 W | 1.85 / 2.78 A, 10.8 V |
| Six-coil cube, `size`, quick, drivers of 6 A and 24 V | | | 1110 cm³ | 5.97 kg | 58.3 W | 4.00 / 6.00 A, 5.0 V |
| Six-coil cube, `size_each`, quick | 935 | 78 s | 1117 cm³ | 5.95 kg | 68.8 W | 2.45 / 3.68 A, 11.9 V |
| Six coils, `layout_then_size`, quick | 2675 | 171 s | 1316 cm³ | 7.07 kg | 64.0 W | 1.84 / 2.76 A, 10.9 V |
| Six coils, `joint`, quick | 6196 | 338 s | 678 cm³ | 3.56 kg | 38.2 W | 2.91 / 4.37 A, 12.0 V |
| Eight coils, `layout_then_size`, standard | 13018 | 447 s | 1230 cm³ | 6.60 kg | 63.8 W | 1.71 / 2.57 A, 11.2 V |
| Eight coils, `joint`, standard | 30670 | 959 s | 1012 cm³ | 5.29 kg | 73.9 W | 1.66 / 2.49 A, 12.0 V |

- The first design of the six-coil `layout_then_size` run is the cube's own layout sized; the layouts
  found for the starting shape sized to 1826 and 2317 cm³.
- Eight coils kept on the corners with one size (`size`, quick) end over the budget: 3433 cm³, 117.9 W.
- The difference between the two tables is the price of holding between the positions: the designs
  searched on the finer lattice have 1.9 to 4.2 times the winding of their counterparts here (the two
  eight-coil runs differ in effort as well).

## Consequences

- The Optimise panel opens on the guided design; the layout search of Stage 4 and 5 is its second goal,
  unchanged.
- `SearchSettings` has a goal (`power`, `volume`) and a budget; `Objective` asks the design for its limits.
  The layout search runs with the goal `power` and the same code as before.
- A design carries its own hold limits. Anything that rescored a result with the limits of the request
  must use the design's.

## Not settled here

- **Holding between the positions.** A design is known to hold at the nodes of the lattice it was searched
  on and of the check, and a design of least volume has no margin (V-11). With the defaults most runs
  above end `check_short` or `not_covered`. What would settle it is a limit that is not sampled: a bound on
  the current over a cell of the lattice, or a search that adds the hardest position found by the check to
  the positions it holds and repeats. Neither is here.
- **The reserve of the hold map is a lower bound from a local search.** Close to its limits a design can
  come out short of the reserve at one of several equivalent nodes where the bound, which builds the
  currents, found it (seen on a `size_each` design of the cube: 0.22 × weight at one corner node, at least
  0.5 by the bound). Such a design is listed as `reserve_short`, after those the map confirms (V6 of the
  assumptions). Starting the map's reserve search from the bound's currents would close most of this.
- A measured film coefficient (ADR 0006, open) moves every size found here.
- Per-coil driver currents, so that small coils beside large ones are driven to their own best.
- The room the coil set takes up, and formers, as part of the objective.
- A search over the coil count.
