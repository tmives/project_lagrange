# V0.1 status

What exists in this repository against the V0.1 milestones, and what is still missing. V0.1 is field
visualisation only; forces, electrical and thermal models, dynamics, control and optimisation are later
versions and none of them is started.

## Milestones

| Milestone | State | Notes |
|---|---|---|
| M0 Bootstrap | Done | Monorepo (`engine/`, `api/`, `web/`, `docs/`, `tools/`, `examples/`), uv workspace, CI workflows, ADR 0001, `fluxlab serve`. |
| M1 Engine core | Done | Engine with the Magpylib kernel behind an adapter, scenes, five presets, drive modes, grids, probe, validity masks, basis cache, gates G1–G8, golden fixtures, validation report. |
| M2 API | Done except WebSocket jobs | Schema, conversion, HTTP endpoints, binary frames, basis cache, generated TypeScript types. No WebSocket job channel: see gaps. |
| M3 Single-coil slice | Done | All eight acceptance checks below. |
| M4 Multi-coil and presets | Mostly done | Scene tree with add, duplicate, delete; all five presets editable; drive-mode selector; per-coil or combined slice; per-coil probe table. No drag handles in the viewport. |
| M5 Visualisation completeness | Partly done | Axis-aligned magnitude slices with legend, masks and flags; arrow grids on the slice plane or through the workspace, with linear or log length and adjustable density; animated charged particles (below); mm/in and mT/G. No arbitrary-plane UI. Field lines are in review separately. |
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

## Particle animation

Charged test particles moving under the magnetic force q v × B of the coils, animated in the viewport
([ADR 0003](decisions/0003-particle-animation.md)). Switch it on in the left panel under Particles, "Show
moving particles".

| What | State |
|---|---|
| Model | Electron, positron or proton at a chosen kinetic energy (default: electron, 100 eV). Magnetic force only: no electric field, no gravity, no collisions, no force between particles. Assumptions P1–P5 are in the Assumptions dialog. |
| Start points | Through the workspace, on the slice plane, or at the probe; random directions; 1 to 2000 particles; "New particles" draws others. |
| Boundaries | A particle stops where it leaves the workspace or reaches any winding, then starts again from its start point. |
| Playback | Play and pause, speed ×0.25 to ×4, trails off, short or long. The legend states the time scale (about 4 ns of flight per second for the default) and the flight time shown. |
| Field | Follows "Field of" (all enabled coils or one coil). Current, polarity and enable changes reuse the cached lattice: about 0.1 s per update for 200 particles; 0.3–1.3 s the first time a geometry is seen. |
| Validity | Positions near the copper are drawn in the flag colour. The legend reports the measured difference between the interpolated field used for paths and the field itself (0.1–0.25 % of the strongest field on the presets). |
| Verified by | `engine/tests/unit/test_particles.py` (closed forms: gyroradius, sense of rotation, helix pitch, speed conservation, time reversal, convergence order, magnetic mirror), `test_lattice.py`, `api/tests/test_particles_http.py`, `web/tests/particles.test.ts`, `web/e2e/particles.spec.ts` |

Known limits: paths are drawings, less accurate than displayed field values; paths through a field null
(gradient mode, anti-Helmholtz) are chaotic and show the kind of motion, not one particle's position; there
is no directed source and no electric field.

## Gaps to finish V0.1

Field views

- Field lines with seeding and colour by |B|. The prototype tracer took about 5 s for 48 lines on six coils
  against a 1 s budget; it needs tracing on a cached grid or a compiled kernel.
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

- G9: cross-check against an axisymmetric FEM solve (FEMM). Not run.
- G10: comparison with a Hall-probe measurement of a wound coil. Not run; until then the accuracy statement
  is about the model, not about a physical coil.
- The UI has been run in Chromium only: the automated browser tests (software WebGL) and a manual pass in
  desktop Chrome on Linux. Firefox, Safari and Windows are untested.
