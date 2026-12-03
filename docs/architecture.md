# FluxLab architecture (V0.1)

How the code in this repository is put together. The decisions behind it are in
[ADR 0001](decisions/0001-v0.1-foundation.md) and, for field lines, [ADR 0002](decisions/0002-field-lines.md);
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
│           field lines, legend│       │  routes/   presets, probe, slice, arrows,  │
│  units/   display units      │◀──────│            field lines, profile            │
└──────────────────────────────┘       ├────────────────────────────────────────────┤
                                       │ engine/  fluxlab_engine (no web, no I/O)   │
                                       │  model/     Pose, CircularCoil, Scene      │
                                       │  fields/    Biot–Savart, kernel backend,   │
                                       │             field tables                   │
                                       │  analysis/  grids, basis, probe, validity, │
                                       │             field lines                    │
                                       │  presets    five scenes, drive modes       │
                                       │  reference/ closed forms (tests, reports)  │
                                       └────────────────────────────────────────────┘
```

## Rules the layout enforces

1. **One physics implementation.** Only `engine/` computes fields. The API converts and transports; the UI
   renders arrays, converts display units and maps colours. A test asserts that the engine imports no web
   or API package and that only one engine module imports Magpylib.
2. **SI inside, display units at the edge.** The engine and the wire use metres, amperes and tesla. Only
   `web/src/units/units.ts` converts, for display and for input. Switching mm/in or mT/G leaves the scene
   document byte-identical (tested).
3. **The scene document is the source of truth.** The UI holds one scene document and sends it with every
   request. The server holds no scene. Geometry and drive are separate parts of each coil.
4. **No value without its validity.** Every result carries which samples are inside a winding (no number is
   sent for those) and which are too close to the copper to meet the accuracy target (sent, flagged).

## Engine

- `model/` — immutable dataclasses. A coil is a pose, a rectangular winding section (inner radius, outer
  radius, length), turns, current, polarity and an enabled flag. `discretize.py` turns a section into
  Gauss–Legendre filament loops, with the order chosen per evaluation point and per winding dimension.
- `fields/` — `biot_savart.py` sums filament-loop fields in each coil's local frame and rotates the result to
  world. The loop kernel sits behind the `FieldBackend` protocol; `magpylib_kernel.py` is the only module
  that imports Magpylib. The tests run the whole pipeline against a second kernel built on SciPy elliptic
  integrals. `tabulated.py` holds an interpolated table of each winding shape's field, for field lines only.
- `analysis/` — what views are made of: plane grids and box lattices, validity masks, probes with per-coil
  breakdown, the on-axis profile with its closed-form comparison, the basis cache, and the field-line
  tracer with its start points.
- `presets.py` — single coil, opposing pair, Helmholtz, anti-Helmholtz and six-coil cube, built around the
  workspace, plus the four drive modes of the cube.
- `assumptions.py` — the assumptions and the accuracy statement as data, so the UI and the documents show
  the same text.

### Basis cache

B is linear in each coil's ampere-turns. For a set of sample points, the engine computes each coil's field
at one ampere-turn once and stores it under a key made of the coil's geometry, the points, the quadrature
settings and the kernel. Any view is then a weighted sum of cached arrays:

- changing current, polarity, turns or enabled state reuses every cached array;
- moving or resizing one coil recomputes that coil's array only;
- per-coil and combined views share the same arrays.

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

`fluxlab serve` runs the API with uvicorn on 127.0.0.1 and, if `web/dist` exists, serves the built UI from the
same origin.

## Web client

- `state/store.ts` — one zustand store: the scene document, selection, display units, view settings and the
  latest results. Scene edits are pure functions in `state/scene.ts`.
- `state/useCompute.ts` — recomputes the slice, the arrow grid, the field lines, the probe and the on-axis
  profile when their inputs change.
  Requests are debounced and the newest one wins: an older request still in flight is aborted, and a failed
  request clears its result so that a stale picture cannot stay on screen.
- `viewport/` — the 3D scene: Z-up camera with view presets, workspace box, dimensioned grid, coils as
  translucent annular solids with an arrow for the direction of B at the coil centre, probe marker.
- `viz/` — the slice texture and its legend, both driven by the same colour-mapping functions, and the arrow
  grid. `arrows.ts` decides which samples get an arrow and how long it is; the instanced arrows in the
  viewport and the arrow legend are both made from it. Arrows are centred on their samples, point along B,
  and are at most 0.9 of the sample spacing long. A sample inside a winding gets no arrow, a
  reduced-accuracy value is drawn in the flag colour, and a sample at a field null (below 1e-12 of the
  largest |B| on the grid) gets no arrow because its direction would be rounding noise.
- `viz/fieldlines.ts` turns the polylines of a field-line result into what is drawn and what the legend
  says: segments coloured per vertex by |B| (on the heatmap's scale while the slice is shown, otherwise on
  their own) or plain, reduced-accuracy stretches in the flag colour, arrowheads along B at regular
  distances, and counts of loops, line ends by reason and start points that gave no line.
  `FieldLineLayer.tsx` draws them as screen-space lines with a dark halo, so they read over any slice colour.
- `panels/` — toolbar, scene tree, slice, arrow and field-line controls, coil and workspace editors, probe
  table, on-axis chart, status bar, assumptions dialog.

## Tests

| Layer | Where | What |
|---|---|---|
| Physics gates G1–G8, G11 | `engine/tests/gates` | Closed forms, an independent kernel, field invariants, multi-coil identities, presets; the field table against the quadrature |
| Engine units | `engine/tests/unit` | Poses, coils, quadrature, grids, basis cache, probe, masks, drive modes, field tables, the field-line tracer on analytic fields and on coils, import isolation |
| Golden fixtures | `engine/tests/golden`, `api/tests/test_golden_http.py` | Frozen (scene, points, B) values, checked in the engine and again over HTTP |
| API contract | `api/tests` | Schema strictness, endpoints, binary frames, cache behaviour, OpenAPI copy up to date |
| Web units | `web/tests` | Unit conversion and formatting, colour mapping and legend ticks, arrow layout, field-line geometry and counts, frame decoding, scene edits, store |
| End to end | `web/e2e` | The built UI against the real server in a headless browser |

## Not in V0.1

Forces and torques, electrical and thermal models, dynamics, control and optimisation are not implemented.
The places they would attach are the `FieldBackend` protocol (field gradients) and the basis cache (forces
are also linear in the currents), but nothing in the code depends on them.
[ADR 0003](decisions/0003-ball-hold-problem.md) defines the first problem they will serve: holding a magnetic
ball in the work area.
