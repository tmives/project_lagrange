# FluxLab API

Served by `fluxlab serve` under `/api`. Interactive documentation: `/api/docs`. Machine-readable schema:
`/api/openapi.json` (a copy is committed at `web/src/api/openapi.json`; the web client's types are generated
from it with `tools/gen-types.sh`, and an API test fails if the copy is stale).

## Conventions

- **SI on the wire.** Every dimensional key carries its unit as a suffix: `position_m`, `current_A`, `B_T`,
  `force_N`, `torque_N_m`, `grad_B_T_per_m`, `mass_kg`, `resistance_ohm`, `power_W`, `voltage_V`,
  `current_density_A_per_m2`, `eigenvalues_N_per_m`, `direct_N_per_A`, `elapsed_ms`, `temperature_rise_K`, `ambient_C`,
  `inductance_H`, `film_coefficient_W_per_m2_K`, `ampere_turn_rate_A_per_s`. Ampere-turns are `_A`. Display units (mm, in, mT, G) exist only in the UI.
- **Stateless, except for jobs.** Every compute request carries the whole scene. The server keeps no scene
  between requests; its caches (per-coil basis arrays, and field tables for field lines) are keyed by
  content and safe to lose. The one exception is a job (below): a layout search runs on the server for
  minutes, and the server keeps it, in memory, until it is deleted.
- **Strict.** Unknown keys are rejected. Schema errors and physically invalid scenes both return HTTP 422
  with a `detail` that says what is wrong.
- **World frame.** Right-handed, Z up. A coil's axis is its orientation quaternion (x, y, z, w) applied to +Z.

## Scene document

```json
{
  "schema_version": 1,
  "workspace": {
    "shape": "box",
    "bounds_m": [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]],
    "grid_spacing_m": 0.0127,
    "ball_clearance_m": 0.003,
    "coil_keepout_m": 0.005
  },
  "drive_mode": null,
  "coils": [
    {
      "id": "c1",
      "name": "Coil 1",
      "geometry": {
        "position_m": [0, 0, 0],
        "orientation_quat_xyzw": [0, 0, 0, 1],
        "inner_radius_m": 0.03,
        "outer_radius_m": 0.05,
        "length_m": 0.03,
        "turns": 200,
        "fill_factor": 0.6
      },
      "drive": { "current_A": 3.0, "polarity": 1, "enabled": true }
    }
  ],
  "target": {
    "name": "Ball",
    "position_m": [0, 0, 0],
    "diameter_m": 0.0127,
    "remanence_T": 1.3,
    "density_kg_m3": 7500,
    "moment_A_m2": null,
    "mass_kg": null,
    "moment_direction": null
  }
}
```

`inner_radius_m == outer_radius_m` with `length_m == 0` is a single filament. `fill_factor` (0 to 1, default
0.6) is the share of the winding section that is copper; it sets resistance and power and does not affect the
field. `drive_mode` is `null`, one of
`gradient`, `uniform_x`, `uniform_y`, `uniform_z`, or `custom`.

The workspace is a box aligned with the axes or a sphere, named by `shape`:

```json
{ "shape": "box", "bounds_m": [[x, y, z], [x, y, z]], "grid_spacing_m": 0.0127 }
{ "shape": "sphere", "center_m": [0, 0, 0], "radius_m": 0.0508, "grid_spacing_m": 0.0127 }
```

`bounds_m` is the lower and the upper corner; `radius_m` is greater than zero. A workspace without `shape`
is a box, so scene documents written before there was a choice stay valid; the server always writes it.
The shape decides where maps of the hold, scorecards, the layout search and the guided design sample the
ball's position, and what the keep-out is ([em-model.md](em-model.md) §8,
[ADR 0008](decisions/0008-spherical-workspace.md)).

The workspace's two margins define the regions that maps of the hold use: the ball's centre may be anywhere
in the workspace shrunk by the ball's radius plus `ball_clearance_m` (default 3 mm), and no winding should
enter the workspace grown by `coil_keepout_m` (default 5 mm). Both default when left out, so scene documents
written before they existed stay valid.

A scene file, as the UI's Scene → Save writes it and Scene → Open reads it, is this document as JSON and
nothing else. The UI checks an opened file with `POST /api/scene/validate`.

`target` is the magnetic ball the forces are computed on, or `null` (the default) for a scene without one.
Its dipole moment is `remanence_T` × volume / μ0 and its mass `density_kg_m3` × volume, unless a measured
`moment_A_m2` or `mass_kg` is given, which then takes precedence. `moment_direction` is `null` for a ball that
is free to turn (its moment follows B at its centre) or a vector, normalised by the server, for a moment held
in that direction. The defaults are a 12.7 mm N42 ball: 1.30 T, 7500 kg/m³. Gravity is not part of the scene:
it is 9.80665 m/s² along −Z, reported by `GET /api/model`.

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Versions, kernel name, schema version. |
| `GET /api/model` | Assumptions A1–A5, the result statement, accuracy target, reduced-accuracy fraction and the accuracy target of the field table behind field lines; the target assumptions F1–F5, the force statement, gravity and the default ball; the hold assumptions H1–H5, the hold statement, the default hold limits and the copper resistivity; the map assumptions M1–M5, the map statement and the default reserve requirement; the winding assumptions W1–W5, the winding statement, the default heat model, the temperature coefficient and density of copper and the gauges of the wire table; the assumptions P1–P3 and the statement of the Control view (`control_assumptions`, `control_statement`). As shown in the UI's assumptions dialog. |
| `GET /api/presets` | The available presets and their drive modes. |
| `GET /api/presets/{id}?drive_mode=` | A preset as a scene document. |
| `POST /api/scene/validate` | Check a scene; returns it normalised or 422 with the reason. |
| `POST /api/scene/drive-mode` | Apply a drive mode to a scene (sets polarity and enable from geometry). |
| `POST /api/probe` | B and its gradient at up to 1000 points: total, per coil (B only), and validity flags per point. With a ball in the scene, also the force and torque on the ball if its centre were at each point. |
| `POST /api/profile/on-axis` | B along one coil's axis, with the closed-form value and the maximum deviation. |
| `POST /api/compute/slice` | B on a planar grid, as a binary frame (below). `coil_ids` restricts the sum to some coils. |
| `POST /api/compute/arrows` | B vectors on a lattice of points, as a binary frame (below): a `plane` as for a slice, or a `box`. At most 32768 samples. |
| `POST /api/compute/force-arrows` | The force on the ball with its centre at each point of such a lattice, as a binary frame (below). 422 if the scene has no ball. |
| `POST /api/compute/fieldlines` | Field lines through a set of start points, as a binary frame of polylines (below). At most 512 lines. |
| `POST /api/copper` | Resistance, voltage, power and current density of every coil at its present current, the temperature it settles at (`temperature_rise_K`, `over_temperature`), the largest current it carries within the heat limit (`continuous_current_A`), and the total power. Takes an optional `heat` model (below). |
| `POST /api/winding/spec` | The winding spec of the scene's coils and what they ask of the drivers; optionally with turns and wire chosen for the drivers first (below). 422 if a coil has no winding section. |
| `POST /api/solve/hold` | The coil currents that hold the scene's ball where it is, with power, stiffness, authority and force reserve (below). 422 if the scene has no ball or an enabled coil has no winding section. |
| `POST /api/workspace/regions` | The ball-centre region and the coil keep-out of the scene's workspace, and each coil's clearance to the keep-out (below). |
| `POST /api/compute/hold-map` | The hold solve with the ball's centre at every node of a lattice in the ball-centre region, as a binary frame whose header carries the layout's scorecard (below). 422 as for the hold solve, or if the workspace leaves the ball no room. |

| `POST /api/jobs/optimise` | Start a search for coil layouts (below). Returns 202 and the job's status. 422 if the request cannot be searched. |
| `POST /api/jobs/guided` | Start a guided design: the smallest coils that hold the ball within a watt budget and the driver limits (below). Returns 202 and the job's status. 422 if the request cannot be designed for. |
| `GET /api/jobs` | The status of every job the server holds, oldest first. |
| `GET /api/jobs/{id}` | The status of one job: state, progress, and its result once done. 404 if unknown. |
| `GET /api/jobs/{id}/events` | The same status as server-sent events, one each time it changes, until the job ends. |
| `DELETE /api/jobs/{id}` | Cancel a job that is queued or running; forget one that has ended. Returns the status. |

A probe point inside a winding has `inside_winding: true` and `null` in place of every field value at that
point (total and per coil). A value with `reduced_accuracy: true` is reported but does not meet the accuracy
target.

### Gradient and force in the probe

`grad_B_T_per_m` holds one 3 × 3 matrix per point, `[i][j]` = ∂B_i/∂x_j in T/m, world frame; `null` inside a
winding. It is symmetric and has zero trace outside the windings.

`target` is `null` when the scene has no ball. Otherwise it describes the scene's ball placed with its centre
at each probe point (the ball's own position is not used; probe there to get the force where it is):

| Key | Meaning |
|---|---|
| `properties` | `radius_m`, `moment_A_m2` (magnitude), `mass_kg`, `weight_N` (vector), `weight_mag_N`, `lift_gradient_T_per_m` (the gradient of \|B\| that carries the weight), `orientation` (`free` or `fixed`) |
| `moment_A_m2` | The moment vector at each point: along B for a free ball |
| `force_N` | Magnetic force |
| `net_force_N` | Magnetic force plus weight |
| `torque_N_m` | m × B; zero for a free ball |
| `per_coil_force_N` | Per coil id, each coil's share of `force_N`: its gradient acting on the moment the ball has in the combined field. The shares add up to `force_N` |
| `touches_winding` | The ball would intersect a winding there. Every force and torque at that point is `null` |
| `orientation_undefined` | A free ball at a field null with a gradient: it has no preferred direction. Forces are `null` |
| `reduced_accuracy` | The value is given but does not meet the accuracy target |

With no enabled coil the magnetic force is zero and the net force is the weight; that is a value, not a
missing one.

### Hold solve

`POST /api/solve/hold` takes `{ "scene": …, "limits": { "max_current_A": 5.0, "min_field_T": 0.0005,
"peak_current_A": null }, "heat": { "film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0 },
"reserve": true, "near_scene_currents": false }`. `peak_current_A` is what a driver gives for a short time
(`null`: the current limit); the hold must be within `max_current_A`, the force reserve is taken within the
peak. `heat` is the heat model the coil temperatures are worked out with, and can be left out. The scene's enabled coils are used with their polarity; the
ball's position and `moment_direction` (`null`: free to turn; a vector: B at the ball commanded along it) come
from the scene's `target`. The scene's currents do not affect the power of the result. With
`near_scene_currents` they are one of the points the search for a free ball starts from, and of solutions
with the same power the one closest to them is returned: of the two mirror solutions a free ball always
has, and of the others a symmetric layout can have ([em-model.md](em-model.md) §12).
`reserve: false` skips the force reserve, which is most of the time of a solve, and changes nothing else
in the response. The Control view asks for it at every position of the ball: a few tens of milliseconds a
solve for eight coils, where the solve with the reserve takes some tenths of a second.

| Key | Meaning |
|---|---|
| `status` | `feasible`, `over_current` (balanced, but not within the current limit), `no_balance` or `touches_winding` |
| `solved` | True for `feasible` and `over_current`: the currents given balance the ball |
| `coils` | Per coil: `current_A`, `resistance_ohm`, `voltage_V`, `power_W`, `current_density_A_per_m2`, `over_limit`, `temperature_rise_K` (the steady rise above ambient if the hold is kept up; `null` with `over_temperature` true: no steady temperature) and `over_temperature`; `warm_resistance_ohm`, `warm_voltage_V` (signed as the current) and `warm_power_W`, the winding at that steady temperature where `resistance_ohm`, `voltage_V` and `power_W` are at 20 °C (`null` where there is no steady temperature); `used` is false for a disabled coil, whose figures are `null` |
| `max_temperature_rise_K`, `over_temperature`, `heat` | The rise of the hottest coil, whether a coil is above the heat limit, and the heat model used. A hold above the heat limit is still `feasible`: it is held, but not for long |
| `limit_active` | Feasible only with at least one coil at the limit |
| `max_current_A`, `least_peak_current_A` | Largest \|current\| of the solution; for `over_current`, the smallest peak current found that still balances the ball |
| `total_power_W`, `B_T`, `B_mag_T`, `moment_A_m2` | Copper power at 20 °C, and the field and the ball's moment at the hold |
| `total_current_A`, `total_warm_power_W`, `max_warm_voltage_V` | What the set of coils draws once every winding has settled: the sum of the magnitudes of the currents, the copper power, and the largest voltage across a winding. The last two are `null` if a coil has no steady temperature |
| `net_force_N`, `net_force_per_weight` | The residual of the balance |
| `stiffness` | `matrix_N_per_m`, `eigenvalues_N_per_m` (ascending; negative is unstable), `eigenvectors` (rows), `trace_N_per_m`, `unstable_count`, `unstable_direction`, `time_constant_ms` |
| `authority` | Net force per ampere of each coil, `direct_N_per_A` (moment kept as it is) and `turning_N_per_A` (ball following the field), keyed by coil id, with their singular values and directions |
| `reserve` | `directions` (26 unit vectors), `force_N` and `frozen_force_N` per direction, and the smallest of each with its direction. `null` unless requested and the hold is feasible |
| `compute` | `elapsed_ms` and the number of starting points the free search refined |

When there is no solution (`no_balance`, `touches_winding`) every current and derived figure is `null`. The
model behind these numbers is in [em-model.md](em-model.md) §7, that of the warm figures and the totals in §12.

### Workspace regions

`POST /api/workspace/regions` takes `{ "scene": … }` and returns

| Key | Meaning |
|---|---|
| `ball_centre_region_m` | A region: where the ball's centre may be. `null` if the scene has no ball or the workspace leaves it no room; `ball_centre_region_missing` then says which |
| `keepout_m` | A region: the workspace grown by the keep-out margin |
| `coils` | Per coil: `coil_id`, `clearance_m` (distance from the winding to the keep-out; negative by the depth of a winding inside it) and `inside_keepout` |
| `inside_keepout_coil_ids` | The coils whose winding is inside the keep-out |

A region has the workspace's shape: `{"shape": "box", "lower_m": [x, y, z], "upper_m": [x, y, z]}` or
`{"shape": "sphere", "center_m": [x, y, z], "radius_m": r}`. The clearance to a box is measured on a sample
of the winding's surface; to a sphere it is exact.

Disabled coils are included: the keep-out is about where copper is. A winding inside the keep-out is
reported, not rejected.

## Binary frame

`POST /api/compute/slice`, `POST /api/compute/arrows`, `POST /api/compute/force-arrows`,
`POST /api/compute/fieldlines` and `POST /api/compute/hold-map` return `application/vnd.fluxlab.frame`:

| Bytes | Content |
|---|---|
| 0–3 | ASCII `FLXB` |
| 4–7 | Header length in bytes, uint32 little-endian |
| 8… | JSON header (UTF-8), space-padded so the payload starts on an 8-byte boundary |
| … | Arrays, little-endian, C order, each starting on an 8-byte boundary |

The header's `arrays` list gives each array's `name`, `dtype` (`float32`, `uint8` or `uint32`), `shape`,
`offset` (from the start of the payload) and `nbytes`. A slice carries:

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `B_T` | float32 | (n_v, n_u, 3) | Field vector in tesla, world frame; NaN inside a winding |
| `B_mag_T` | float32 | (n_v, n_u) | Field magnitude in tesla; NaN inside a winding |
| `mask` | uint8 | (n_v, n_u) | Bit 0: inside a winding (no data). Bit 1: reduced accuracy |

Samples are cell-centred: row 0 is the lowest `v`, column 0 the lowest `u`. The header also carries the plane
actually used, `stats` over valid samples (minimum and maximum magnitude, counts per mask), the ids of the
coils that contributed, and compute time with basis-cache hits and misses.

### Arrow grids

`POST /api/compute/arrows` takes the scene, optional `coil_ids`, and exactly one of:

- `plane`: the same object as for a slice; `resolution_u` × `resolution_v` samples.
- `box`: `{"lower_m": [x, y, z], "upper_m": [x, y, z], "counts": [n_x, n_y, n_z]}`, an axis-aligned box divided
  into equal cells (1 to 64 along each axis) and sampled at the cell centres.

The frame lists the samples themselves, so a client draws one arrow per entry without reconstructing the
lattice:

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `points_m` | float32 | (n, 3) | Sample positions in metres, world frame |
| `B_T` | float32 | (n, 3) | Field vector in tesla; NaN inside a winding |
| `B_mag_T` | float32 | (n,) | Field magnitude in tesla; NaN inside a winding |
| `mask` | uint8 | (n,) | Bit 0: inside a winding (no data). Bit 1: reduced accuracy |

Entries are in C order of the header's `shape`: `[n_v, n_u]` on a plane, `[n_z, n_y, n_x]` in a box, so the
first axis of the plane (`u`) or X runs fastest. The header echoes the `plane` or `box` used (the other is
null) and gives `spacing_m`, the smallest distance between neighbouring samples, along with the same `stats`,
contributing coil ids and compute information as a slice. Arrow grids use the basis cache like slices do.

### Force arrows

`POST /api/compute/force-arrows` takes what `POST /api/compute/arrows` takes (scene, optional `coil_ids`, a
`plane` or a `box`), plus `quantity`: `net` (the default) or `magnetic`. The scene must have a ball. Each
sample is the force on that ball if its centre were at the sample:

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `points_m` | float32 | (n, 3) | Sample positions in metres, world frame |
| `F_N` | float32 | (n, 3) | Force in newtons: net of the weight, or magnetic only, as asked; NaN where there is no value |
| `F_mag_N` | float32 | (n,) | Its magnitude |
| `mask` | uint8 | (n,) | Bit 0: the ball would touch a winding (no value). Bit 1: reduced accuracy. Bit 2: orientation undefined, a free ball at a field null (no value) |

The header has `kind: "force_arrows"`, `units: "N"`, the `quantity`, the lattice as for arrows, the ball's
`target` properties (as in the probe, including the weight to scale by), `stats` (smallest and largest
magnitude over the valid samples and counts per mask bit) and compute information. The field and gradient
basis for the lattice is cached per coil, so a change of current, polarity, ball size or moment is a weighted
sum; only a geometry change recomputes it.

### Field lines

`POST /api/compute/fieldlines` takes the scene, optional `coil_ids`, and:

- `seeds`, the start points, one of
  - `{"kind": "coil_bores", "count": n}`: n points shared equally between the contributing coils, spread
    over each bore's mid-plane;
  - `{"kind": "plane", "plane": {...}}`: the cell centres of a plane grid, as for a slice;
  - `{"kind": "box", "box": {...}}`: the cell centres of a box lattice, as for arrows;
  - `{"kind": "points", "points_m": [[x, y, z], ...]}`: explicit points.
- `bounds_m`: `{"lower_m": [x, y, z], "upper_m": [x, y, z]}`, the box in which lines are followed, or `null`
  for a cube around the workspace and every coil.

Each start point is followed both ways along B until the line leaves `bounds_m`, reaches a winding, closes
on itself, runs into a field null or reaches the length limit. The frame carries all lines back to back:

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `points_m` | float32 | (n, 3) | Line vertices in metres, world frame |
| `B_mag_T` | float32 | (n,) | Field magnitude at each vertex in tesla |
| `mask` | uint8 | (n,) | Bit 1: reduced accuracy. Bit 0 is never set: no vertex lies inside a winding |
| `line_offsets` | uint32 | (n_lines + 1,) | Line k is vertices `line_offsets[k]` to `line_offsets[k + 1] - 1`, in the direction of B |
| `line_ends` | uint8 | (n_lines, 2) | Why the line stopped at its upstream and downstream end: an index into the header's `line_end_names` |
| `line_seed` | uint32 | (n_lines,) | Index of the start point each line was traced from |
| `seed_status` | uint8 | (n_seeds,) | What became of each start point: an index into `seed_status_names` |

`line_end_names` is `bounds`, `winding`, `closed`, `length_limit`, `field_null`; `seed_status_names` is
`traced`, `inside_winding`, `outside_bounds`, `no_field`. Start points that are not `traced` have no line.
A closed line repeats its first vertex at its end.

The header also gives the `seeds` and `bounds_m` used, `max_length_m` (the length limit per direction),
`closure_m` (how near its own other end a line must pass to count as closed), counts per line end and per
seed status, `stats` over the vertices, the contributing coil ids, and compute time with field-table hits
and misses.

**Accuracy.** Lines are traced on an interpolated table of each winding shape's field, not on the quadrature
behind the probe, slices and arrows. The header's `accuracy_target` (1e-3) is the relative accuracy of that
table, and therefore of `B_mag_T` here, where not flagged. Use `POST /api/probe` for values. Tables depend
only on a winding's shape, so moving coils or changing currents reuses them.

### Hold maps and the scorecard

`POST /api/compute/hold-map` takes

```json
{
  "scene": { },
  "limits": { "max_current_A": 5.0, "min_field_T": 0.0005 },
  "lattice": { "kind": "volume", "counts": [5, 5, 5] },
  "reserve": false,
  "reserve_count": 6,
  "reserve_stride": 1,
  "reserve_requirement": 0.5,
  "detect_jumps": true
}
```

- `lattice` is `{"kind": "volume", "counts": [n_x, n_y, n_z]}`, nodes throughout the ball-centre region, or
  `{"kind": "slice", "normal": "x" | "y" | "z", "offset_m": …, "counts": [n, n]}`, nodes on the region's cut by
  a plane normal to a world axis, the counts along the two remaining axes in the order X, Y, Z. Nodes include
  the boundary of the region. At most 33 nodes along an axis and 1100 in all, for either shape of workspace.
  In a box the nodes are evenly spaced from face to face. In a sphere the same lattice is drawn in onto the
  ball: the outer nodes lie on the surface of the region (on the rim of the disc, for a slice), the arrays
  keep the shape and order below, and a node's neighbours by index are its neighbours in space, between
  about half and 1.3 times the spacing apart ([em-model.md](em-model.md) §8). Read positions from
  `points_m`, not from `bounds_m` and `spacing_m`.
- `reserve` evaluates the force reserve at the held nodes, on `reserve_count` directions (6: the axes; 14:
  plus the corner diagonals; 26: plus the edge diagonals) at every `reserve_stride`-th node along each axis.
  `reserve_requirement` is the reserve a hold must have, as a multiple of the ball's weight.
- `detect_jumps: false` skips the check for changes of solution branch between neighbouring nodes.

The scene's enabled coils are used with their polarity. Their currents and the ball's position do not affect
the result. The arrays have one entry per node, in C order of the header's `shape` `[n_z, n_y, n_x]` (X runs
fastest; 1 along the normal of a slice):

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `points_m` | float32 | (n, 3) | The ball's centre |
| `status` | uint8 | (n,) | Index into the header's `status_names`: `feasible`, `over_current`, `no_balance`, `touches_winding` |
| `flags` | uint8 | (n,) | Bit 0: held only with a coil at the current limit. Bit 1: reduced accuracy. Bit 2: the best hold changes solution branch between this node and a neighbour |
| `peak_current_A` | float32 | (n,) | Largest \|current\| of the hold; for `over_current`, the least peak current found that balances |
| `total_power_W` | float32 | (n,) | Copper power; for `over_current`, of the least-power hold with the limit ignored |
| `time_constant_ms` | float32 | (n,) | Fall-away time constant; infinite where no direction is unstable |
| `B_mag_T` | float32 | (n,) | \|B\| at the ball |
| `reserve_N`, `frozen_reserve_N` | float32 | (n,) | Force reserve, and with the ball's direction frozen; NaN where not evaluated or not held |
| `temperature_rise_K` | float32 | (n,) | Steady rise above ambient of the hottest coil if the hold is kept up; infinite where a coil has no steady temperature |

Values are NaN where a node has no balance. The header has `kind: "hold_map"`, the `lattice` asked for,
`region_m` (the ball-centre region, a region as the regions endpoint gives it), `bounds_m` (the box the nodes
span), `shape`, `spacing_m` (in a sphere: on the axes through the centre), the `limits`, the `heat` model,
`orientation` (`free` or `commanded`), the ball's `target` properties, `active_coil_ids`, `status_names`,
`reserve_stride`, `keepout` (per-coil clearance as in the regions endpoint), `compute` and the `scorecard`:

| Key | Meaning |
|---|---|
| `n_positions`, `n_feasible`, `n_limit_active`, `n_over_current`, `n_no_balance`, `n_touches_winding`, `n_reduced_accuracy` | Counts of nodes. `n_limit_active` is part of `n_feasible` |
| `coverage`, `full_coverage` | Share of the nodes held within the limits, and whether that is all of them |
| `power_W`, `peak_current_A`, `time_constant_ms`, `B_mag_T` | Each `{worst, median, best, worst_position_m, count}` over the nodes with a balance. Worst is the largest power and peak current, the shortest time constant, the smallest field |
| `reserve_N`, `frozen_reserve_N` | The same over the held nodes where the reserve was evaluated; worst is the smallest. `count` is 0 and the figures `null` if it was not evaluated |
| `reserve_count`, `reserve_requirement_N`, `n_reserve_short`, `reserve_met` | Directions used, the requirement in newtons, the held nodes below it, and whether none is (`null` if not evaluated) |
| `n_jump_positions`, `n_jump_pairs`, `n_pairs` | Nodes next to a jump, pairs of neighbours that are a jump, and pairs of neighbours that both have a balance |
| `temperature_rise_K`, `max_rise_K`, `n_over_temperature` | The rise of the hottest coil as `{worst, median, …}` over the held nodes (worst is the largest; `null` where a coil has no steady temperature), the heat limit, and the held nodes above it |
| `objective_W` | What a layout is ranked on, smaller is better: the worst-case power. `null` if some node has no balance |
| `flags` | Why the layout does not hold everywhere within the limits: `no_balance`, `touches_winding`, `over_current`, `reserve_short`, `over_temperature` (held within the current limit at every such node, but at some only for a while), `inside_keepout`. A flagged layout is still ranked |

A node that balances only above the current limit is not held. It enters `power_W` with the least power
found ignoring the limit and `peak_current_A` with the least peak current found, so `peak_current_A.worst`
is the limit the layout would need to hold everywhere sampled. A volume lattice gives the scorecard of a
layout; a slice lattice gives a map to draw, and its scorecard is about that cut only.

A map takes seconds: about 0.05 s to 0.1 s per node, between half and twice that again for the jump check,
and about 0.03 s more per node for the reserve on 6 directions. If the client closes the connection, the computation stops (the response
nobody reads has status 499). The model is in [em-model.md](em-model.md) §8. The request takes `heat` as the
hold solve does.

### Winding spec

`POST /api/winding/spec` takes

```json
{
  "scene": { },
  "limits": { "max_current_A": 5.0, "min_field_T": 0.0005, "peak_current_A": 7.5 },
  "heat": { "film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0 },
  "supply_voltage_V": null,
  "rewind": { "max_fill": 0.6, "wire": "awg", "max_ampere_turns_A": null }
}
```

Only `scene` is required. Without `rewind` the coils are reported as they are. With it (`{}` for the
defaults) the turns and the fill factor of every coil are first chosen by the winding rule: the most turns of
one gauge of the wire table (`wire: "ideal"`: of any diameter) that fit the section at no more than
`max_fill`, keep the coil within the heat limit at `limits.max_current_A` and, if set, stay within
`max_ampere_turns_A` at the peak current. Each coil keeps its place, its section and its ampere-turns. The
response has the `scene` (rewound if asked, with the same coil ids), `rewound`, the `limits` and `heat` used,
`copper_mass_kg` of all coils, and:

| Key | Meaning |
|---|---|
| `coils[].inner_diameter_m`, `outer_diameter_m`, `length_m`, `turns` | The winding section and the turns |
| `coils[].awg`, `awg_exact`, `wire_diameter_m`, `wire_area_m2`, `fill_factor` | The nearest gauge and whether the wire is that gauge (false for a coil whose turns and fill factor were not chosen from the table), the bare diameter and copper area of one turn, and the share of the section that is copper |
| `coils[].layers`, `turns_per_layer` | About how many layers of how many turns (square packing) |
| `coils[].wire_length_m`, `copper_mass_kg` | Of all turns |
| `coils[].resistance_ohm`, `resistance_hot_ohm`, `inductance_H`, `time_constant_ms` | At 20 °C and at the heat limit; of the coil alone in air; inductance over the 20 °C resistance |
| `coils[].continuous_current_A`, `continuous_ampere_turns_A`, `continuous_power_W` | The heat limit: the current the coil carries without end, with its ampere-turns and the power of the warm coil |
| `coils[].hold_rise_K`, `within_heat_limit` | The steady rise at `limits.max_current_A` (`null`: none), and whether that is within the heat limit |
| `coils[].peak_ampere_turns_A`, `peak_voltage_V`, `peak_power_W`, `ampere_turn_rate_A_per_s` | At the peak current, in the warm coil; the rate is what the supply leaves after the resistive voltage, over the inductance per turn |
| `driver` | `channels`, `bipolar`, `continuous_current_A`, `peak_current_A`, `resistive_voltage_V` (largest over the coils), `supply_voltage_V` and `supply_suggested` (true: the smallest of 12, 24, 36 and 48 V with twice the resistive voltage), `peak_power_W` (every coil at the peak), `ampere_turn_rate_A_per_s` (of the slowest coil) |

A rule that leaves a coil no turn (a section too small for the thickest wire at this current) is refused
with 422. The model is in [em-model.md](em-model.md) §10.

### Jobs and the layout search

A job is work that takes minutes. It is started with one request, which returns at once, and followed and
cancelled with others. There are two kinds: `optimise`, the search for coil layouts
([em-model.md](em-model.md) §9, [ADR 0005](decisions/0005-layout-search.md)), described here, and `guided`,
the guided design, in the next section. Both run in the same queue, one at a time, and are followed and
cancelled the same way.

```json
POST /api/jobs/optimise
{
  "scene": { … },
  "coil_count": 8,
  "symmetry": "rot4",
  "on_axis": 0,
  "identical_coils": true,
  "openings": [{"face": "+z", "width_m": 0.04}],
  "min_gap_m": 0.002, "max_standoff_m": 0.06, "max_tilt_rad": 1.0472,
  "limits": {"max_current_A": 5.0, "min_field_T": 0.0005, "peak_current_A": null},
  "heat": {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0},
  "winding": null,
  "reserve_requirement": 0.5,
  "counts": [5, 5, 5],
  "fine_counts": [7, 7, 7],
  "detect_jumps": true,
  "reference": "cube",
  "effort": "standard",
  "results": 3,
  "seed": 0
}
```

Only `scene` and `coil_count` are required; the values shown are the defaults, except that `symmetry`
defaults to `none` and `openings` to none.

- The scene gives the workspace, the ball (the default ball if it has none) and the windings. With
  `identical_coils` every coil of a layout has the winding of the scene's first coil; without it, coil k has
  that of the scene's coil k. A scene without coils gives the placeholder winding. Where the scene's coils
  stand matters only in that they are one of the layouts the search starts from, if their number and
  arrangement fit.
- `winding` adds the windings to the search ([em-model.md](em-model.md) §10,
  [ADR 0006](decisions/0006-windings-and-heat.md)). `null`: the windings are given, as above. Otherwise
  `{"shapes": "identical" | "per_set", "inner_radius_m": [low, high] | null, "build_m": [low, high] | null,
  "length_m": [low, high] | null, "max_fill": 0.6, "wire": "awg" | "ideal", "max_ampere_turns_A": null}`:
  every coil of a layout tried is wound for the drivers by the rule of the winding spec, and each dimension
  given as a range is searched with the layout, for all coils alike or one shape per set of coils the
  symmetry maps onto each other. A dimension left `null` is that of the scene's first coil. `{}` searches no
  shape and only winds the coils. The reference is wound by the same rule.
- `symmetry` is `none`, `mirror` (the plane x = centre), `mirror2` (the planes x = centre and y = centre) or
  `rot2`, `rot3`, `rot4` (turns about the vertical through the centre). `on_axis` coils, 0 to 2, sit on that
  vertical, above the workspace and then below; the rest must divide into the symmetry's sets.
- `openings` are square passages from the middle of a face outward that are kept free of copper. On a
  spherical workspace the face is the side the axis leaves through, and the passage starts where its
  corners meet the sphere.
- `counts` is the lattice the search judges layouts on, and `fine_counts` a finer one on which the layouts it
  returns are checked (`null`: no check). Each has at most 1100 nodes.
- `reference` is what the results are compared with: `cube`, the six-coil cube preset around the scene's
  workspace (around the cube that bounds it, if it is a sphere) with the same winding; `scene`, the scene's own coils; or `none`.
- `effort` sets how hard the search looks: `quick` (1 start × 24 layouts × 20 generations, 150 evaluations
  of polish per result), `standard` (3 × 40 × 80, 600) or `thorough` (6 × 48 × 160, 1200). `islands`,
  `population`, `generations` and `polish_evaluations` override its parts.
- The same request with the same `seed` gives the same result.

A request is refused with 422 if the coil count does not divide into the symmetry's sets, a winding has no
cross-section, a range of a winding dimension is the wrong way round or leaves no coil that can be wound, the workspace leaves the ball no room, or the reference asked for does not exist (the cube
does not fit around the workspace with this winding, or the scene has no coils). For a ball held in a fixed
direction every position is solved, since such a ball does not turn with the layout's symmetry.

The status of a job, from any of the job endpoints:

| Key | Meaning |
|---|---|
| `id`, `kind` | The job's id, and `optimise` or `guided` |
| `state` | `queued` (one job runs at a time), `running`, `done`, `failed` or `cancelled` |
| `progress` | `null` until the first report. `stage`: `search`, `polish` or `score`. `fraction`: share of the whole job done, never decreasing. `evaluations`: layouts scored. `island` of `islands`, `generation` of `generations`. `best`: the search's estimate of the best layout so far, and `best_scene`: that layout as a scene |
| `result` | Once `done`: see below |
| `guided_progress`, `guided_result` | The same two for a job of kind `guided` (next section). The two of the other kind are `null` |
| `error` | Once `failed`: the reason |
| `elapsed_ms` | Since the job started running |

`best` is a bound, not a scorecard: `meets` (`all`, or what the layout misses first: `reserve_short`,
`over_current`, `no_balance`, `collides`, `not_placed`), `n_held` of `n_positions`, `worst_power_W`,
`mean_power_W`, `worst_peak_A`, `n_reserve_short` of `n_reserve_checked`. A position it counts as held is
held, and the true worst-case power is no higher where the layout holds everywhere; it can undercount the
held positions.

The result has `layouts`, best first, and the `reference`, with the settings they were scored with
(`limits`, `heat`, `winding`, `reserve_requirement`, `counts`, `fine_counts`, `reserve_stride`, `reserve_count`,
`detect_jumps`), the number of `evaluations` and `elapsed_ms`. Each layout has:

| Key | Meaning |
|---|---|
| `scene` | The layout as a scene document: the request's workspace and ball, and the coils found, named "Coil 1" onward |
| `scorecard` | The scorecard of that scene on `counts`, as `POST /api/compute/hold-map` returns it for the same lattice, limits, `reserve: true`, `reserve_count`, `reserve_stride` and `reserve_requirement` |
| `fine` | Its scorecard on `fine_counts`, without reserve and jumps; `null` if not asked for |
| `winding` | The winding spec of its coils and the driver requirements, as `POST /api/winding/spec` returns them (`coils`, `driver`, `limits`, `heat`, `copper_mass_kg`), with a suggested supply. The reference has one too |
| `estimate` | What the search knew of it, as `best` above |
| `clearance` | `keepout_m`, `openings_m`, `gap_m`: the least clearance of a winding to the keep-out, to an opening and to another winding, by the measures of the regions endpoint; `ok` if none is violated |
| `meets` | `all`: held at every node with the reserve; `reserve_short`: held at every node; `not_covered`: not |
| `beats_reference` | Whether it ranks before the reference: on `meets`, then on worst-case power by more than 0.1 %. `null` without a reference |

`GET /api/jobs/{id}/events` is a `text/event-stream`. Each event is named `status` and its data is the job's
status as JSON; the first is sent at once, the next whenever the state or the progress changes, and the
stream ends after the event of a state that is final. A comment line is sent every ten seconds to keep the
connection open.

```
event: status
data: {"id": "…", "kind": "optimise", "state": "running", "progress": {…}, …}
```

Cancelling a running search stops it within about a tenth of a second. Its status keeps the last progress,
with the best layout so far, and has no result. The server keeps the last eight jobs that have ended, and
none across a restart.

### Guided design

A guided design looks for the coils of least winding volume that hold the scene's ball at every node of the
lattice, with the force reserve, within a watt budget, the heat limit and the limits of the drivers
([em-model.md](em-model.md) §11, [ADR 0007](decisions/0007-guided-design.md)). It is a job of kind `guided`.
Nothing it does changes a scene: the designs come back as scene documents.

```json
POST /api/jobs/guided
{
  "scene": { … },
  "search_poses": false,
  "identical_coils": true,
  "power_budget_W": 100.0,
  "max_current_A": null,
  "max_voltage_V": null,
  "peak_ratio": 1.5,
  "min_field_T": 0.0005,
  "heat": {"film_coefficient_W_per_m2_K": 12.0, "ambient_C": 25.0, "max_rise_K": 40.0},
  "inner_radius_m": [0.010, 0.050], "build_m": [0.008, 0.050], "length_m": [0.010, 0.070],
  "max_fill": 0.6, "wire": "awg",
  "coil_count": null, "symmetry": "rot4", "on_axis": 0, "openings": [],
  "min_gap_m": 0.002, "max_standoff_m": 0.06, "max_tilt_rad": 1.0472,
  "reserve_requirement": 0.5,
  "reference_limits": {"max_current_A": 5.0, "min_field_T": 0.0005, "peak_current_A": null},
  "counts": [7, 7, 7],
  "fine_counts": [9, 9, 9],
  "detect_jumps": true,
  "effort": "standard",
  "results": 3,
  "seed": 0
}
```

Only `scene` is required; the values shown are the defaults.

- `search_poses` and `identical_coils` choose one of four modes, which the result names in `mode`:

  | `search_poses` | `identical_coils` | `mode` | What is searched |
  |---|---|---|---|
  | false | true | `size` | One winding shape for all coils of the scene, where they stand |
  | false | false | `size_each` | A shape for each set of coils that the layout's own symmetry maps onto each other (for each coil if it has none) |
  | true | true | `layout_then_size` | First the places, for the least worst-case power with coils of the scene's first shape; then one shape for the coils of each layout found, and of the scene's own layout if it has `coil_count` coils arranged with `symmetry` |
  | true | false | `joint` | The two steps of `layout_then_size`; then a shape per symmetry set on each layout, starting from the one shape found for it; then places and shapes as one search that starts from all of these designs. They are scored beside what it finds, so it returns nothing worse than they are. The longest of the four |

- A layout that is kept is kept as lines: each coil stays on the line from the centre of the workspace
  through its own centre, with its axis and its standoff from the coil keep-out, and moves along that line
  as its size changes. A layout that is searched is described by `coil_count` (`null`: as many as the scene
  has), `symmetry`, `on_axis`, `openings`, `min_gap_m`, `max_standoff_m` and `max_tilt_rad`, as in the layout
  search. The scene's coils and the presets with that many coils are among the layouts it starts from.
- `inner_radius_m`, `build_m` (outer radius minus inner radius) and `length_m` are the ranges of a winding's
  section. A range of one value keeps that dimension. Every coil tried is wound by the rule of the winding
  spec with the most turns of one wire (`wire`, `max_fill`) that the limits allow.
- `power_budget_W` bounds the power of the hold at its worst node, in the warm copper: each coil at the
  steady temperature it reaches in that hold. `null`: no budget.
- The heat limit of `heat` always applies: every coil is wound so that the continuous current of the drivers
  is its heat limit.
- `max_current_A` is the most a driver channel gives. Holds are kept within `max_current_A / peak_ratio`,
  and the force reserve is taken within `max_current_A`. `max_voltage_V` is the most steady voltage across a
  coil at its heat limit carrying the largest current. Either left `null` is free: each design then says
  what it needs. With the current free, a design is wound so that its most loaded coil takes
  `max_voltage_V` at the largest current, or 12 V (`nominal_coil_voltage_V` of `GET /api/model`) if that is
  free too.
- `reference_limits` are the limits the scene's own coils are held within for the comparison when no
  current limit is given. With one, they are held within it like the designs.
- `counts` is the lattice the designs are searched on and `fine_counts` a finer one they are scored on
  again; `null` is no check. Both default finer than in the layout search, and the check is ranked on
  (`check_short` below): the smallest coils only just hold the positions sampled, and on a coarse lattice
  the ball is then not held in bands between them.
- `reserve_requirement`, `detect_jumps`, `effort` and its overrides, `results` and `seed` are as in the
  layout search. The searches over sizes alone use less than the effort asked for, since they have few
  variables.

A request is refused with 422 if the scene has no coils and the layout is to be kept, a coil sits at the
centre of the workspace, a range runs the wrong way or no dimension has a range, the coil count does not
divide into the symmetry's sets, or the workspace leaves the ball no room.

`guided_progress` of the status has `mode`, `phase` of `phases` (from 1), `phase_key` (`layout`, `size`,
`joint` or `score`), `phase_fraction`, and `stage`, `fraction`, `evaluations`, `island` of `islands`,
`generation` of `generations` as the layout search; `fraction` runs from 0 to 1 over the whole job and
never decreases. The phases are `size`, `score` for the two modes that keep the layout; `layout`, `size`,
`score` for `layout_then_size`; and `layout`, `size`, `joint`, `score` for `joint`, whose `size` phase sizes
each layout twice (one shape, then a shape per set). `best` is the search's bound on its best design so far: `meets` (`all`, or
what it misses first: `reserve_short`, `over_budget`, `over_current`, `no_balance`, `collides`,
`not_placed`), `volume_m3`, `supply_power_W`, `continuous_current_A`, `n_held` of `n_positions`,
`worst_peak_A`; `best_scene` is that design as a scene.

`guided_result` has `mode`, `layouts`, best first, the `reference` (the scene's own coils as they are
wound; `null` if it has none), the `symmetry` of the layouts and the number of sizes a design has
(`shape_count`), and the settings they were scored with. Each design, and the reference, has:

| Key | Meaning |
|---|---|
| `scene` | The design as a scene document: the request's workspace and ball, and the coils. A kept layout keeps the names and the order of the scene's coils |
| `limits` | The current limits it is wound for and held within: the continuous current of the drivers as `max_current_A`, their largest as `peak_current_A` |
| `scorecard`, `fine` | The scorecard of `scene` within `limits`, as `POST /api/compute/hold-map` returns it with the same settings, and the one on `fine_counts` |
| `meets` | What it is ranked on first. `all`: held at every node, with the reserve, within the budget, and at every node of `fine_counts` if there is a check; `reserve_short`: without the reserve somewhere; `over_budget`: held everywhere but over the budget; `check_short`: held at every node of `counts` and not at every node of `fine_counts`; `not_covered`: not held at every node of `counts` |
| `volume_m3`, `copper_mass_kg` | Winding volume of all coils, what it is ranked on next, and their copper |
| `supply_power_W`, `within_budget` | Worst-case power over the held nodes in the warm copper (`null` if it holds nowhere), and whether that is within the budget (`null` without a budget) |
| `hold_current_A`, `peak_voltage_V` | The largest current a coil carries in a hold, and the steady voltage a channel must give at the largest current |
| `winding` | The winding spec of its coils and the driver requirements, as `POST /api/winding/spec` returns them |
| `clearance`, `beats_reference` | Designs only: as for the layout search; a design ranks before the reference on `meets`, then on volume |

Cancelling keeps the last progress with the best design so far, as for the layout search.

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `FLUXLAB_BASIS_CACHE_MB` | 256 | Memory limit of the basis cache (field and gradient). |
| `FLUXLAB_TABLE_CACHE_MB` | 64 | Memory limit of the field tables used for field lines. |
| `FLUXLAB_WEB_DIST` | `web/dist` in the repository | Directory of the built UI to serve at `/`. |
| `FLUXLAB_OPTIMISE_WORKERS` | The number of processor cores, at most 8 | Processes that score layouts for a search. 0: in the server's own process. |
