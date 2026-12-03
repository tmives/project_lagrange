# Status

What exists in this repository and what is still missing, in two parts: the V0.1 milestones (field
visualisation), and the stages of holding a magnetic ball in the work area, which
[ADR 0003](decisions/0003-ball-hold-problem.md) defines. Stage 1 of those, the force on the ball, is done.
The hold solve, maps, layout and winding searches, electrical and thermal models, dynamics and control are
not started.

## Ball-hold stages

| Stage | State | Notes |
|---|---|---|
| 0 Problem definition | Done | [ADR 0003](decisions/0003-ball-hold-problem.md). |
| 1 Force on a target | Done | Gradient of B, the magnetic ball, force and torque with the weight, in the engine, the API and the UI; gates G12–G15. Details below. |
| 2 Hold solve | Not started | The engine already returns the per-ampere field and force matrix it will solve on (`analysis.force.actuation`). |
| 3 Maps and scorecard | Not started | |
| 4 Layout search | Not started | |
| 5 Winding search | Not started | |

## V0.1 milestones

| Milestone | State | Notes |
|---|---|---|
| M0 Bootstrap | Done | Monorepo (`engine/`, `api/`, `web/`, `docs/`, `tools/`, `examples/`), uv workspace, CI workflows, ADR 0001, `fluxlab serve`. |
| M1 Engine core | Done | Engine with the Magpylib kernel behind an adapter, scenes, five field presets, drive modes, grids, probe, validity masks, basis cache, gates G1–G8, golden fixtures, validation report. |
| M2 API | Done except WebSocket jobs | Schema, conversion, HTTP endpoints, binary frames, basis cache, generated TypeScript types. No WebSocket job channel: see gaps. |
| M3 Single-coil slice | Done | All eight acceptance checks below. |
| M4 Multi-coil and presets | Mostly done | Scene tree with add, duplicate, delete; all presets editable; drive-mode selector; per-coil or combined slice; per-coil probe table. No drag handles in the viewport. |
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
  (not modelled) would steer it.
- The ball is placed by numbers; it cannot be dragged in the viewport. One ball per scene.
- No force has been measured. ADR 0003 (T10) asks for a scale test under one wound coil before wire is
  bought; until then the statement is about the model.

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
  lines, and G12–G15, gradient and force, are in place and run in CI.)
- G10: comparison with a Hall-probe measurement of a wound coil. Not run; until then the accuracy statement
  is about the model, not about a physical coil.
- The UI has been run in Chromium only: the automated browser tests (software WebGL) and a manual pass in
  desktop Chrome on Linux. Firefox, Safari and Windows are untested.
