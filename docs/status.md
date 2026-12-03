# V0.1 status

What exists in this repository against the V0.1 milestones, and what is still missing. V0.1 is field
visualisation only; forces, electrical and thermal models, dynamics, control and optimisation are later
versions and none of them is started. The problem those versions solve first, holding a magnetic ball in
the work area, is defined in [ADR 0003](decisions/0003-ball-hold-problem.md).

## Milestones

| Milestone | State | Notes |
|---|---|---|
| M0 Bootstrap | Done | Monorepo (`engine/`, `api/`, `web/`, `docs/`, `tools/`, `examples/`), uv workspace, CI workflows, ADR 0001, `fluxlab serve`. |
| M1 Engine core | Done | Engine with the Magpylib kernel behind an adapter, scenes, five presets, drive modes, grids, probe, validity masks, basis cache, gates G1–G8, golden fixtures, validation report. |
| M2 API | Done except WebSocket jobs | Schema, conversion, HTTP endpoints, binary frames, basis cache, generated TypeScript types. No WebSocket job channel: see gaps. |
| M3 Single-coil slice | Done | All eight acceptance checks below. |
| M4 Multi-coil and presets | Mostly done | Scene tree with add, duplicate, delete; all five presets editable; drive-mode selector; per-coil or combined slice; per-coil probe table. No drag handles in the viewport. |
| M5 Visualisation completeness | Mostly done | Axis-aligned magnitude slices with legend, masks and flags; arrow grids on the slice plane or through the workspace, with linear or log length and adjustable density; field lines from the coil bores, the slice plane or the workspace, coloured by \|B\| or plain, with a legend of where and why lines end; mm/in and mT/G. No arbitrary-plane UI. |
| M6 Hardening | Partly done | Assumptions dialog and docs. No coarse-on-drag preview, project save/load or enforced performance budgets. |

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

- WebSocket job channel with progress and server-side cancellation. Requests are plain HTTP; the client
  aborts superseded requests, but a computation already started on the server runs to completion.

Project

- Save and load of scene documents (the schema is versioned; there is no file UI), and saving of view settings.
- Enforced performance budgets in CI.

Validation

- G9: cross-check against an axisymmetric FEM solve (FEMM). Not run. (G11, the field table behind field
  lines, is in place and runs in CI.)
- G10: comparison with a Hall-probe measurement of a wound coil. Not run; until then the accuracy statement
  is about the model, not about a physical coil.
- The UI has been run in Chromium only: the automated browser tests (software WebGL) and a manual pass in
  desktop Chrome on Linux. Firefox, Safari and Windows are untested.
