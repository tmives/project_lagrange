# FluxLab architecture

How the code in this repository is put together. The decisions behind it are in
[ADR 0001](decisions/0001-v0.1-foundation.md), for field lines [ADR 0002](decisions/0002-field-lines.md),
for the ball and the forces on it [ADR 0003](decisions/0003-ball-hold-problem.md), for maps of the hold
and the layout scorecard [ADR 0004](decisions/0004-maps-and-scorecard.md) and, for the layout search, jobs
and scene files, [ADR 0005](decisions/0005-layout-search.md);
the physics is in [em-model.md](em-model.md); the wire format is in
[api.md](api.md).

```
 Browser (web/)                         Local Python process (fluxlab serve)
┌──────────────────────────────┐       ┌────────────────────────────────────────────┐
│ React + React Three Fiber    │ HTTP  │ api/  FastAPI                              │
│  state/   scene document     │──────▶│  schema/   Pydantic scene and view models  │
│  panels/  editors, readouts  │ JSON, │  convert   wire  ⇄  engine dataclasses     │
│  viewport/ 3D scene, Z up    │ binary│  cache     basis cache, field-table cache  │
│  viz/     slice, arrows,     │ frames│  encoding  binary frames                   │
│           field lines, hold  │       │  routes/   presets, probe, slice, arrows,  │
│           maps, legend       │       │            force arrows, field lines,      │
│  units/   display units      │◀──────│            hold, regions, hold maps, jobs  │
│                              │ events│  jobs      layout searches in the          │
└──────────────────────────────┘       │            background, with progress       │
                                       ├────────────────────────────────────────────┤
                                       │ engine/  fluxlab_engine (no web, no I/O)   │
                                       │  model/     Pose, CircularCoil, Scene,     │
                                       │             MagneticSphere                 │
                                       │  fields/    Biot–Savart, kernel backend,   │
                                       │             loop gradient, second          │
                                       │             derivatives, field tables      │
                                       │  analysis/  grids, basis, probe, validity, │
                                       │             force, field lines, copper,    │
                                       │             hold, region, hold map,        │
                                       │             layout, quick hold, optimise   │
                                       │  presets    seven scenes, drive modes      │
                                       │  reference/ closed forms (tests, reports)  │
                                       └────────────────────────────────────────────┘
```

## Rules the layout enforces

1. **One physics implementation.** Only `engine/` computes fields and forces. The API converts and transports; the UI
   renders arrays, converts display units and maps colours. A test asserts that the engine imports no web
   or API package and that only one engine module imports Magpylib.
2. **SI inside, display units at the edge.** The engine and the wire use metres, amperes, tesla, newtons
   and kilograms. Only
   `web/src/units/units.ts` converts, for display and for input. Switching mm/in or mT/G leaves the scene
   document byte-identical (tested).
3. **The scene document is the source of truth.** The UI holds one scene document and sends it with every
   request. The server holds no scene. Geometry and drive are separate parts of each coil. The ball, if
   there is one, is part of the scene document.
4. **No value without its validity.** Every result carries which samples are inside a winding (no number is
   sent for those) and which are too close to the copper to meet the accuracy target (sent, flagged). A
   force carries where the ball would touch a winding and where a free ball has no defined direction (no
   number for either).

## Engine

- `model/` — immutable dataclasses. `volume.py` has the two shapes a workspace can have, a box aligned with
  the axes and a sphere, each with its extent, its distance to a point and the volume grown or shrunk by a
  margin; a `Workspace` is one of them with its grid spacing and two margins
  ([ADR 0008](decisions/0008-spherical-workspace.md)). A coil is a pose, a rectangular winding section (inner radius, outer
  radius, length), turns, current, polarity and an enabled flag. `discretize.py` turns a section into
  Gauss–Legendre filament loops, with the order chosen per evaluation point and per winding dimension.
  `target.py` is the ball: a uniformly magnetised sphere with its diameter, remanence or measured moment,
  density or measured mass, and a moment that is free to turn or held in a direction. A scene has at most one.
  A coil also carries its copper fill factor, which the field does not depend on.
- `fields/` — `biot_savart.py` sums filament-loop fields in each coil's local frame and rotates the result to
  world. The loop kernel sits behind the `FieldBackend` protocol; `magpylib_kernel.py` is the only module
  that imports Magpylib. The tests run the whole pipeline against a second kernel built on SciPy elliptic
  integrals. `loop_gradient.py` is the closed-form gradient of a loop's field, and `field_gradient` sums it
  over the same quadrature, one step tighter, behind the same protocol. `hessian.py` gives the second derivatives of B from
  differences of that gradient, for the stiffness of a held ball. `tabulated.py` holds an interpolated
  table of each winding shape's field, for field lines only.
- `analysis/` — what views are made of: plane grids and box lattices, the lattice of a sphere (`SphereGrid`:
  a box lattice drawn in onto the ball, with the box lattice's indices), validity masks, probes with per-coil
  breakdown, the on-axis profile with its closed-form comparison, the basis cache, the field-line
  tracer with its start points, and `force.py`: force and torque on the ball anywhere, with the weight, each
  coil's share, and the per-ampere field and force matrix of a fixed moment (`actuation`). `copper.py` gives
  a winding's resistance, power and current density. `hold.py` solves for the currents that balance the ball
  at a position within a current limit and a field floor at the least copper power, for a free or a commanded
  ball, and reports the stiffness, the unstable direction and its time constant, the force per ampere and
  the force reserve ([em-model.md](em-model.md) §7). `region.py` derives the ball-centre region and the coil
  keep-out from the workspace and its two margins, each in the workspace's shape, lays node lattices in the
  region (a `Lattice`: `NodeGrid` in a box, `SphereGrid` in a sphere), and measures the distance from a
  winding to a box (sampled), to a sphere (closed form) and between two windings. `holdmap.py` solves the hold at every node of
  such a lattice, each node continued from a solved neighbour, flags the pairs of neighbours between which
  the best hold changes solution branch, and reduces the map to a `Scorecard`: worst and median figures,
  counts, flags and the key layouts are ranked by ([em-model.md](em-model.md) §8). It takes a `should_stop`
  callback, checked between nodes. `layout.py` describes a layout of coils around a workspace as a vector
  of variables (direction, tilt and standoff of each coil, with an optional symmetry and access openings),
  every value of which is a placement outside the keep-out, a box or a sphere, and the openings. `quickhold.py` bounds the hold
  at all positions of a layout at once, from the safe side. `optimise.py` searches the variables with
  differential evolution from several starts and Powell's method, ranking with the bound, and returns
  distinct layouts with their scorecards from `holdmap.py` ([em-model.md](em-model.md) §9). It reports
  progress through a callback, takes a `should_stop` callback, and can score layouts in worker processes.
  `thermal.py` is the heat model: the steady temperature of a winding from its copper power and its
  surface, and the current and ampere-turns a section carries within a heat limit. `wire.py` has the wire
  table, the rule that winds a section for a driver (turns and gauge), the inductance of a section, and
  the winding spec with the driver requirements (`winding_report`). `design.py` is a layout together with
  the shapes of its windings as one vector of variables (`DesignSpace`), which `optimise.py` searches the
  same way as a layout alone, winding each candidate by the rule ([em-model.md](em-model.md) §10).
  `guided.py` is the guided design: the coils of least winding volume that hold the ball within a watt
  budget, the heat limit and the limits of the drivers, in four modes (the layout kept or searched, the
  coils identical or sized per symmetry set), each a sequence of searches by `optimise.py` with the goal
  `volume`, reported as phases ([em-model.md](em-model.md) §11, [ADR 0007](decisions/0007-guided-design.md)).
  For it `design.py` keeps a scene's layout as lines (`kept_layout`), `wire.py` has the drivers' limits with
  a current or a voltage left open (`DriveLimits`), and `thermal.py` the power in the warm copper.
  `load.py` is what coils draw at steady currents (`drive_load`): per coil the current, the resistance,
  voltage and power of the winding at its steady temperature and at 20 °C, and for the set the sum of the
  current magnitudes, the power and the largest voltage. The Control view reads it for the hold at the
  ball's position ([em-model.md](em-model.md) §12, [ADR 0009](decisions/0009-control-plant-view.md)).
- `presets.py` — single coil, opposing pair, Helmholtz, anti-Helmholtz, six-coil cube and eight coils on the
  corners, built around the workspace, plus the four drive modes of the cube; and one coil above a ball,
  the force check case.
- `assumptions.py` — the field assumptions (A1–A5), the target assumptions (F1–F5), the hold assumptions
  (H1–H5), the map assumptions (M1–M5), the search assumptions (L1–L5), the winding assumptions (W1–W5),
  those of the guided design (V1–V7) and of the Control view (P1–P3), and the result statements as data, so
  the UI and the documents show the same text.

### Basis cache

B and its gradient are linear in each coil's ampere-turns. For a set of sample points, the engine computes
each coil's field (and, when a force is asked for, its gradient) at one ampere-turn once and stores it under
a key made of the coil's geometry, the points, the quadrature settings and the kernel. An entry with the
gradient also serves requests for the field alone. Any view is then a weighted sum of cached arrays:

- changing current, polarity, turns or enabled state reuses every cached array;
- moving or resizing one coil recomputes that coil's array only;
- per-coil and combined views share the same arrays;
- changing the ball's size, moment, mass or direction reuses every cached array: the force is the cached
  gradient contracted with the moment.

The cache is bounded by memory and evicts least-recently-used entries. Measured times are in the
[validation report](validation/report.md).

### Field lines and the field table

A tracer needs B at a few points, thousands of times, which the quadrature is too slow for. A circular
coil's field is axisymmetric, so `fields/tabulated.py` samples it once per winding shape on a (ρ, z) grid
and interpolates. The table is keyed by shape only:

- identical coils share one table;
- moving or rotating a coil, or changing turns, current, polarity or enable, reuses it;
- changing a winding's inner radius, outer radius or length builds a new one (about 0.3 s).

`analysis/fieldlines.py` follows every line at once with fourth-order Runge–Kutta, the step set by how much
the line turns, and records why each line ended: the edge of the traced box, a winding, its own other end
(a closed loop), a field null, or the length limit. The table is an approximation with its own, looser
accuracy target (1e-3); it is used for nothing but field lines. [em-model.md](em-model.md) §5 has the
method and its error, [ADR 0002](decisions/0002-field-lines.md) the reasons.

## API

FastAPI application created by `fluxlab_api.main.create_app`. Routes are plain functions that convert the
request, call the engine, and encode the result. Field arrays travel as binary frames (float32 values, uint8
masks, uint32 offsets of field lines); probes and profiles travel as JSON in float64. The OpenAPI document is the contract: the web client's
types are generated from it, and a test fails when the committed copy is out of date.

A map of the hold is the one computation that takes seconds. Its route runs the engine in a worker thread
and watches the connection: when the client aborts the request, the engine is told to stop at its next node.
The UI aborts a map whenever its inputs change, so abandoned maps do not queue up in front of the one that
is wanted.

A layout search takes minutes and is a job (`jobs.py`, `routes/jobs.py`): a request starts it and returns
its id, and the client follows it over server-sent events or by asking for its status, and cancels it with
another request. Jobs run one at a time in a thread of the server, which hands the scoring of layouts to
worker processes; a registry in the application's state holds the running job, the queue and the last few
that ended. This is the only state the server keeps besides its caches, and it is not kept across a
restart ([ADR 0005](decisions/0005-layout-search.md), L9).

Temperatures and windings add no state: the heat model travels with each request (`heat`), the hold, the
maps and the scorecard carry the temperatures it gives, and `routes/winding.py` returns the winding spec of
a scene, rewound by the rule if asked. A search over windings is the same job as a layout search, with the
`winding` options ([ADR 0006](decisions/0006-windings-and-heat.md)).

The guided design is a second kind of job in the same registry (`POST /api/jobs/guided`, kind `guided`),
followed and cancelled like a search. Its status carries `guided_progress`, with the mode, the phase and
the best design so far, and `guided_result`; the fields of the layout search are untouched
([ADR 0007](decisions/0007-guided-design.md), V-8).

The Control view adds no route and no state: the hold response carries what its coils draw, worked out
by the engine from the currents of that hold (`routes/hold.py`), and the client asks for one hold per
ball position, without the force reserve ([ADR 0009](decisions/0009-control-plant-view.md), C-5).

`fluxlab serve` runs the API with uvicorn on 127.0.0.1 and, if `web/dist` exists, serves the built UI from the
same origin.

## Web client

- `state/store.ts` — one zustand store: the scene document, selection, display units, view settings, hold
  mode (on or off, its limits, the nudge step), score mode (on or off, the lattice size, the kept reference
  scorecard), the Control view (`control`: off, or the design as it was on entering, to give back on
  leaving) and the latest results. Scene edits are pure functions in `state/scene.ts`.
- `state/sceneFile.ts` — a scene as a file: the document as JSON, the name it is saved under, and the
  checks on a file before the server validates it. The toolbar's Scene → Save and Open use it. A design
  file, as the winding panel exports it, opens as its scene with its limits and heat model.
- `state/optimise.ts`, `state/optimiseJob.ts`, `api/jobs.ts` — the layout search: its settings and the
  request made from them, which symmetries fit a coil count, the words for a job's stage and estimate, the
  rows of the comparison of results; starting, following (server-sent events, with polling as a fallback),
  cancelling and resuming a job after a reload; and opening a result, the reference or the best layout so
  far as the scene, with the score panel set to the search's limits and lattice.
- `state/guided.ts` — the guided design: its settings and the request made from them, the mode the two
  switches choose and its name, the words for a phase and for the best design so far, the rows of the
  table of designs, and what the progress banner shows of any job. `optimiseJob.ts` starts it, and applies
  a design to the scene: the scene before it is kept in the store (`optimise.beforeApply`) and
  `restoreScene` puts it back with its limits and heat model.
- `state/winding.ts` — reading a winding spec: coils wound alike as one column, the rows of the table, the
  words for the drivers, and the spec as a CSV table and as a design file. The heat model is a field of the
  store beside the hold limits; `WindingPanel` shows the spec, rewinds the scene and exports the files.
- `state/useCompute.ts` — recomputes the slice, the arrow grid (field or force), the field lines, the probe,
  the force on the ball where it is, the copper figures, and the on-axis profile when their inputs change.
  In hold mode it also solves for the currents whenever the ball, the coils' geometry or the limits change,
  and writes them into the scene document; every other view then redraws from the scene as for a typed
  current. The solve is keyed on everything but the currents, so writing them back does not start another.
  A slice map of the hold is requested when the slice shows a hold quantity, and the layout's scorecard
  while score mode is on. Both are keyed on the layout: coil geometry, polarity and enable, the ball without
  its position, the workspace with its shape and margins, and the limits. Editing a coil therefore starts a new
  score, and writing solved currents or moving the ball does not. The regions are fetched when the
  workspace, the ball's size or a coil's geometry changes.
  Arrows and field lines placed in a spherical workspace are asked for on the cube around it: the arrow
  samples outside the sphere are marked and not drawn (`arrowsWithin`), and field lines start from the
  lattice points inside it (`workspaceSeeds`).
  A failed request clears its result so that a stale picture cannot stay on screen. Loading a scene
  empties the results, and every one of them is asked for again, also where the loaded scene says what
  the one before said.
- `state/requests.ts` — when a request is made. A `RequestChannel` carries the requests for one result
  under one of two policies. `settle`, for editing a design: a request waits 80 ms for the input to stop
  changing, and a newer one aborts the one in flight. `follow`, for the Control view: a request starts at
  once, one is in flight at a time and is never aborted by a newer one, only the newest waits behind it,
  and every result is shown, in order, so the picture keeps up with a ball that is being dragged instead
  of waiting for it to stop. A `Lane` makes tasks take turns. In the Control view the hold follows on its
  own, the quick pictures (slice, arrows, the force on the ball) follow in one lane so that they leave the
  server's time to the hold, the field lines follow on their own and trail, and the probe, the copper
  figures and the profile are not asked for ([ADR 0009](decisions/0009-control-plant-view.md), C-6).
- `state/control.ts` — what the plant panel shows of a hold: a row per coil and the totals, as text,
  with the load of each coil against the current limit.
- `viewport/` — the 3D scene: Z-up camera with view presets, the workspace's outline (a box, or a sphere as
  three great circles and its rim as the camera sees it, `SphereOutline.tsx`), dimensioned grid, coils as
  translucent annular solids with an arrow for the direction of B at the coil centre, probe marker, and the
  ball to scale with its poles coloured along its moment and an arrow for the net force on it (as long as a
  quarter of the workspace's half-size for a force equal to the weight, capped at three times that). In
  hold mode a dashed purple line with a head at each end marks the direction in which the ball leaves fastest.
  In the Control view the ball is dragged with the pointer (`useBallDrag.ts`, with the geometry in
  `drag.ts`): in the plane through it parallel to the slice, or facing the camera when that plane is seen
  nearly edge-on, kept inside the ball-centre region and on a lattice of 0.1 mm; a drag that starts
  anywhere else orbits the camera as before.
- `viz/` — the slice texture and its legend, both driven by the same colour-mapping functions, and the arrow
  grid. `arrows.ts` decides which samples get an arrow and how long it is; the instanced arrows in the
  viewport and the arrow legend are both made from it. Arrows are centred on their samples, point along B,
  and are at most 0.9 of the sample spacing long. A sample inside a winding gets no arrow, a
  reduced-accuracy value is drawn in the flag colour, and a sample at a field null (below 1e-12 of the
  largest |B| on the grid) gets no arrow because its direction would be rounding noise. The same layout
  draws the force on the ball over the lattice, net of its weight or magnetic only, in its own colour:
  no arrow where the ball would touch a winding or has no defined direction, and the legend counts both.
- `viz/holdmap.ts` turns a hold-map frame into a picture, one cell per node: a class colour (held, held at
  the limit, over the limit, no balance, touching a winding) or a value on a colour scale, with nodes over
  the limit hatched and jumps dotted; and into the counts the legend shows. `mapCells` places the picture: one four-sided cell per node, built from the nodes' positions, so the
  cut of a box is a rectangle of cells and the cut of a sphere a disc of bent ones. `HoldMapLayer.tsx`
  draws the cells on the slice plane and the scored positions as dots; a click on either moves the ball to that
  node. `state/score.ts` turns a scorecard into the rows, flags and words of the score panel and compares two.
- `viz/fieldlines.ts` turns the polylines of a field-line result into what is drawn and what the legend
  says: segments coloured per vertex by |B| (on the heatmap's scale while the slice is shown, otherwise on
  their own) or plain, reduced-accuracy stretches in the flag colour, arrowheads along B at regular
  distances, and counts of loops, line ends by reason and start points that gave no line.
  `FieldLineLayer.tsx` draws them as screen-space lines with a dark halo, so they read over any slice colour.
- `panels/` — toolbar, scene tree, slice, arrow and field-line controls, coil, ball and workspace editors,
  the hold (`HoldPanel`: ball position and nudge buttons, free or commanded, limits, per-coil current,
  voltage, power and temperature, the limits with the peak current and the heat model, feasibility,
  stability, force per ampere, force reserve), the force on the ball
  (`BallPanel`), the probe table with the gradient of B and the force on a ball
  centred at the probe (both through `ForceReadout`), on-axis chart, status bar, assumptions dialog; and `ScorePanel`, the layout's scorecard with its flags, the
  kept reference beside it and the verdict of the comparison; and `OptimisePanel`, which holds the two goals
  of Optimise: `GuidedPanel`, the guided design (what is held, what may change, the sizes to choose from,
  the limits, the search; its designs beside the scene as it is, each with "apply"), and the layout search
  with its winding options, its progress with the best layout so far, and its results beside the
  reference, each of which opens as a scene; `JobBanner`, the band under the toolbar while a job runs
  (mode, phase, percent, best so far, cancel) and after it ends; and `WindingPanel`, the winding spec of
  the scene. In the Control view the right side is `PlantPanel` alone: the ball's position (`BallMover`,
  shared with `HoldPanel`), the status of the hold, current, voltage and power per coil with a bar for
  the current against its limit, the totals, the hottest coil, and the way back to the design. The
  toolbar's Mode switch enters and leaves; the scene tree stays, for selecting, with its editing off.
- `viewport/RegionOutlines.tsx` — the ball-centre region and the coil keep-out as dashed outlines, boxes or
  spheres as the workspace is, the keep-out in red while a winding is inside it.

## Tests

| Layer | Where | What |
|---|---|---|
| Physics gates G1–G8, G11–G30 | `engine/tests/gates` | Closed forms, an independent kernel, field invariants, multi-coil identities, presets; the field table against the quadrature; the gradient of B, the force and torque on a dipole and on a sphere, the single-coil balance current; hold currents (balance, limits, least power), second derivatives and stiffness, copper power against turn count, hold figures as a regression; maps against the single solve and jump flags against their definition, layout scorecards as a regression; the layout search on planted problems, its layouts against the rules of placement, and its scorecards against the hold map; resistance and power of a wound coil against a hand calculation, the heat model as documented, and the search over winding shapes on planted problems; the guided design on planted problems with a known least volume, and a kept layout against what it must keep; what the coils of a hold draw against a hand calculation, and the hold without the force reserve against the hold with it |
| Engine units | `engine/tests/unit` | Poses, coils, the ball, quadrature, grids, basis cache, probe, masks, drive modes, field tables, the field-line tracer on analytic fields and on coils, regions and clearances, hold maps and scorecards, the quick bound on the hold, layouts as variables, the search, the heat model, the wire table and the winding rule, inductance, designs as variables, the parts of the guided design (warm power, drive limits, kept layouts, the volume score, its modes and phases), the load of coils at steady currents, import isolation |
| Golden fixtures | `engine/tests/golden`, `api/tests/test_golden_http.py` | Frozen (scene, points, B) values, checked in the engine and again over HTTP |
| API contract | `api/tests` | Schema strictness, endpoints, binary frames, forces in the probe and force arrows, the hold solve and copper figures, regions, hold maps, scorecards and their cancellation, the job registry, the layout search as a job with its event stream and cancellation, coil temperatures, the winding spec and the winding options of the search, the guided design as a job in its four modes, the example layouts and designs, cache behaviour, OpenAPI copy up to date |
| Web units | `web/tests` | Unit conversion and formatting, colour mapping and legend ticks, arrow layout for fields and forces, field-line geometry and counts, frame decoding, scene edits including the ball, hold mode, hold-map pictures, scorecard rows and comparison, score mode, scene files, the settings and words of the layout search, following a job, winding tables and their files, the settings, modes and words of the guided design, the progress banner, applying a design and restoring the scene, when requests are made (settling, following, taking turns), the Control view (entering and leaving, the rows of the plant panel, the drag of the ball), design files, store |
| End to end | `web/e2e` | The built UI against the real server in a headless browser |

## Not implemented

The force on the ball, the hold solve at one position, maps of the hold with a layout scorecard, the
search over coil layouts, and windings with a steady-state heat limit are the five stages of the work
[ADR 0003](decisions/0003-ball-hold-problem.md) defines up to a design that can be built; the guided design
puts the last two behind one question, the smallest coils within a watt budget. Not implemented:
a temperature against time, voltage-driven electrical models, dynamics and control. The Control view
shows a design at a ball position that is set by hand; it controls nothing
([ADR 0009](decisions/0009-control-plant-view.md)).
