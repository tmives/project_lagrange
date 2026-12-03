# Project Lagrange

Project Lagrange is an experimental engineering initiative exploring the precise, contactless positioning of
magnetic objects in three-dimensional space through electromagnetic field manipulation, real-time control,
and computational simulation.

## FluxLab

FluxLab is the project's coil simulation and visualisation tool. It shows the static magnetic field of
circular air-core coils in 3D, the force that field puts on a magnetic ball and the coil currents that
balance the ball at a position, with numbers that can be checked.

- Place coils (inner and outer diameter, length, turns, current, polarity, position, axis) around a
  workspace, 4 in (101.6 mm) cubic by default.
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
- Start from a preset: single coil, opposing pair, Helmholtz pair, anti-Helmholtz pair, a six-coil cube
  with selectable drive modes (gradient, or uniform along X, Y or Z), or one coil above a ball.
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

FluxLab does not yet compute maps of the hold over the work area, coil layouts or windings, heating,
dynamics or control.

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
force on a ball and the currents that hold it, [examples/ball_force.py](examples/ball_force.py) and
[examples/hold_ball.py](examples/hold_ball.py):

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

Field visualisation (V0.1) is in place except for arbitrary slice planes, in-viewport handles and project
save/load. [docs/status.md](docs/status.md) has the full list.

The work after it is holding a neodymium ball in the work area, in the stages
[ADR 0003](docs/decisions/0003-ball-hold-problem.md) defines. Stages 1 and 2, the force on the ball and the
coil currents that balance it at one position, are implemented. Maps over the work area and the search over
coil layouts and windings are not.

## Licence

No licence is granted. All rights reserved.
