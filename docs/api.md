# FluxLab API

Served by `fluxlab serve` under `/api`. Interactive documentation: `/api/docs`. Machine-readable schema:
`/api/openapi.json` (a copy is committed at `web/src/api/openapi.json`; the web client's types are generated
from it with `tools/gen-types.sh`, and an API test fails if the copy is stale).

## Conventions

- **SI on the wire.** Every dimensional key carries its unit as a suffix: `position_m`, `current_A`, `B_T`,
  `force_N`, `torque_N_m`, `grad_B_T_per_m`, `mass_kg`, `resistance_ohm`, `power_W`, `voltage_V`,
  `current_density_A_per_m2`, `eigenvalues_N_per_m`, `direct_N_per_A`, `elapsed_ms`. Display units (mm, in, mT, G) exist only in the UI.
- **Stateless.** Every compute request carries the whole scene. The server keeps no scene between requests;
  its only state is two caches (per-coil basis arrays, and field tables for field lines), which are keyed by
  content and safe to lose.
- **Strict.** Unknown keys are rejected. Schema errors and physically invalid scenes both return HTTP 422
  with a `detail` that says what is wrong.
- **World frame.** Right-handed, Z up. A coil's axis is its orientation quaternion (x, y, z, w) applied to +Z.

## Scene document

```json
{
  "schema_version": 1,
  "workspace": {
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

The workspace's two margins define the regions that maps of the hold use: the ball's centre may be anywhere
in the workspace shrunk by the ball's radius plus `ball_clearance_m` (default 3 mm), and no winding should
enter the workspace grown by `coil_keepout_m` (default 5 mm). Both default when left out, so scene documents
written before they existed stay valid.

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
| `GET /api/model` | Assumptions A1–A5, the result statement, accuracy target, reduced-accuracy fraction and the accuracy target of the field table behind field lines; the target assumptions F1–F5, the force statement, gravity and the default ball; the hold assumptions H1–H5, the hold statement, the default hold limits and the copper resistivity; the map assumptions M1–M5, the map statement and the default reserve requirement. As shown in the UI's assumptions dialog. |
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
| `POST /api/copper` | Resistance, voltage, power and current density of every coil at its present current, and the total power. |
| `POST /api/solve/hold` | The coil currents that hold the scene's ball where it is, with power, stiffness, authority and force reserve (below). 422 if the scene has no ball or an enabled coil has no winding section. |
| `POST /api/workspace/regions` | The ball-centre region and the coil keep-out of the scene's workspace, and each coil's clearance to the keep-out (below). |
| `POST /api/compute/hold-map` | The hold solve with the ball's centre at every node of a lattice in the ball-centre region, as a binary frame whose header carries the layout's scorecard (below). 422 as for the hold solve, or if the workspace leaves the ball no room. |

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

`POST /api/solve/hold` takes `{ "scene": …, "limits": { "max_current_A": 5.0, "min_field_T": 0.0005 },
"reserve": true, "near_scene_currents": false }`. The scene's enabled coils are used with their polarity; the
ball's position and `moment_direction` (`null`: free to turn; a vector: B at the ball commanded along it) come
from the scene's `target`. The scene's currents do not affect the result, except that with
`near_scene_currents` the solution closer to them is returned where a free ball has two mirror solutions.
`reserve: false` skips the force reserve, which is most of the time of a solve.

| Key | Meaning |
|---|---|
| `status` | `feasible`, `over_current` (balanced, but not within the current limit), `no_balance` or `touches_winding` |
| `solved` | True for `feasible` and `over_current`: the currents given balance the ball |
| `coils` | Per coil: `current_A`, `resistance_ohm`, `voltage_V`, `power_W`, `current_density_A_per_m2`, `over_limit`; `used` is false for a disabled coil, whose figures are `null` |
| `limit_active` | Feasible only with at least one coil at the limit |
| `max_current_A`, `least_peak_current_A` | Largest \|current\| of the solution; for `over_current`, the smallest peak current found that still balances the ball |
| `total_power_W`, `B_T`, `B_mag_T`, `moment_A_m2` | Copper power, and the field and the ball's moment at the hold |
| `net_force_N`, `net_force_per_weight` | The residual of the balance |
| `stiffness` | `matrix_N_per_m`, `eigenvalues_N_per_m` (ascending; negative is unstable), `eigenvectors` (rows), `trace_N_per_m`, `unstable_count`, `unstable_direction`, `time_constant_ms` |
| `authority` | Net force per ampere of each coil, `direct_N_per_A` (moment kept as it is) and `turning_N_per_A` (ball following the field), keyed by coil id, with their singular values and directions |
| `reserve` | `directions` (26 unit vectors), `force_N` and `frozen_force_N` per direction, and the smallest of each with its direction. `null` unless requested and the hold is feasible |
| `compute` | `elapsed_ms` and the number of starting points the free search refined |

When there is no solution (`no_balance`, `touches_winding`) every current and derived figure is `null`. The
model behind these numbers is in [em-model.md](em-model.md) §7.

### Workspace regions

`POST /api/workspace/regions` takes `{ "scene": … }` and returns

| Key | Meaning |
|---|---|
| `ball_centre_region_m` | `{lower_m, upper_m}`: where the ball's centre may be. `null` if the scene has no ball or the workspace leaves it no room; `ball_centre_region_missing` then says which |
| `keepout_m` | `{lower_m, upper_m}`: the workspace grown by the keep-out margin |
| `coils` | Per coil: `coil_id`, `clearance_m` (distance from the winding to the keep-out; negative by the depth of a winding inside it) and `inside_keepout` |
| `inside_keepout_coil_ids` | The coils whose winding is inside the keep-out |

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
  the faces of the region. At most 33 nodes along an axis and 1100 in all.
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

Values are NaN where a node has no balance. The header has `kind: "hold_map"`, the `lattice` asked for,
`region_m` (the ball-centre region), `bounds_m` (the box the nodes span), `shape`, `spacing_m`, the `limits`,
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
| `objective_W` | What a layout is ranked on, smaller is better: the worst-case power. `null` if some node has no balance |
| `flags` | Why the layout does not hold everywhere within the limits: `no_balance`, `touches_winding`, `over_current`, `reserve_short`, `inside_keepout`. A flagged layout is still ranked |

A node that balances only above the current limit is not held. It enters `power_W` with the least power
found ignoring the limit and `peak_current_A` with the least peak current found, so `peak_current_A.worst`
is the limit the layout would need to hold everywhere sampled. A volume lattice gives the scorecard of a
layout; a slice lattice gives a map to draw, and its scorecard is about that cut only.

A map takes seconds: about 0.05 s to 0.1 s per node, between half and twice that again for the jump check,
and about 0.03 s more per node for the reserve on 6 directions. If the client closes the connection, the computation stops (the response
nobody reads has status 499). The model is in [em-model.md](em-model.md) §8.

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `FLUXLAB_BASIS_CACHE_MB` | 256 | Memory limit of the basis cache (field and gradient). |
| `FLUXLAB_TABLE_CACHE_MB` | 64 | Memory limit of the field tables used for field lines. |
| `FLUXLAB_WEB_DIST` | `web/dist` in the repository | Directory of the built UI to serve at `/`. |
