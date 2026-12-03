# Project Lagrange

Project Lagrange is an experimental engineering initiative exploring the precise, contactless positioning of
magnetic objects in three-dimensional space through electromagnetic field manipulation, real-time control,
and computational simulation.

## FluxLab

FluxLab is the project's coil simulation and visualisation tool. Version 0.1 does one thing: it shows the
static magnetic field of circular air-core coils in 3D, with numbers that can be checked.

- Place coils (inner and outer diameter, length, turns, current, polarity, position, axis) around a
  workspace, 4 in (101.6 mm) cubic by default.
- See |B| on a slice plane, the direction of B as arrows on that plane or through the workspace, and field
  lines in 3D coloured by |B|. Read B at a probe point with each coil's contribution, and compare a coil's
  on-axis field with its closed-form solution.
- Start from a preset: single coil, opposing pair, Helmholtz pair, anti-Helmholtz pair, or a six-coil cube
  with selectable drive modes (gradient, or uniform along X, Y or Z).
- Work in mm or inches, mT or gauss. The model is SI throughout.

Every value is the magnetostatic field of the configured coils, modelled as uniform current density over
their rectangular winding sections, in vacuum, with no background field. The accuracy target is 1e-4
relative to that model. Points close to the copper are flagged as reduced accuracy, and points inside a
winding have no value. Field lines are drawings of the field's shape, traced on an interpolated copy of it
that is good to 1e-3; they stop at the copper. The assumptions are listed in the app (Assumptions button) and in
[docs/em-model.md](docs/em-model.md).

FluxLab 0.1 does not compute forces, heating, electrical behaviour, dynamics or control.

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

Field arrows and field lines are off at first. Switch them on in the left panel: "Show B arrows" under
Field arrows, "Show field lines" under Field lines. Field lines start from the coil bores, the slice plane
or a lattice in the workspace ("Start from"), and are coloured by |B| or plain ("Colour").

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

To use the engine without the server, see [examples/single_coil.py](examples/single_coil.py):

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
| `docs/` | [Architecture](docs/architecture.md), [EM model and validation](docs/em-model.md), [API](docs/api.md), decisions ([foundation](docs/decisions/0001-v0.1-foundation.md), [field lines](docs/decisions/0002-field-lines.md), [holding a magnetic ball](docs/decisions/0003-ball-hold-problem.md)), [validation report](docs/validation/report.md), [status and gaps](docs/status.md). |
| `tools/` | Type generation for the web client. |
| `examples/` | Engine usage from a script. |

### Status

V0.1 is in progress. The engine, the API and the single-coil view are in place, along with multi-coil
editing, the presets, arrow grids and field lines. Arbitrary slice planes, in-viewport handles and project
save/load are not. [docs/status.md](docs/status.md) has the full list.

The work after field visualisation is holding a neodymium ball in the work area: forces on the ball, the
coil currents that balance it, then coil layouts and windings. None of it is implemented.
[ADR 0003](docs/decisions/0003-ball-hold-problem.md) defines the problem and its default limits.

## Licence

No licence is granted. All rights reserved.
