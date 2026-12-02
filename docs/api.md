# FluxLab API

Served by `fluxlab serve` under `/api`. Interactive documentation: `/api/docs`. Machine-readable schema:
`/api/openapi.json` (a copy is committed at `web/src/api/openapi.json`; the web client's types are generated
from it with `tools/gen-types.sh`, and an API test fails if the copy is stale).

## Conventions

- **SI on the wire.** Every dimensional key carries its unit as a suffix: `position_m`, `current_A`, `B_T`,
  `elapsed_ms`. Display units (mm, in, mT, G) exist only in the UI.
- **Stateless.** Every compute request carries the whole scene. The server keeps no scene between requests;
  its only state is the basis cache, which is keyed by content and safe to lose.
- **Strict.** Unknown keys are rejected. Schema errors and physically invalid scenes both return HTTP 422
  with a `detail` that says what is wrong.
- **World frame.** Right-handed, Z up. A coil's axis is its orientation quaternion (x, y, z, w) applied to +Z.

## Scene document

```json
{
  "schema_version": 1,
  "workspace": { "bounds_m": [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], "grid_spacing_m": 0.0127 },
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
        "turns": 200
      },
      "drive": { "current_A": 3.0, "polarity": 1, "enabled": true }
    }
  ]
}
```

`inner_radius_m == outer_radius_m` with `length_m == 0` is a single filament. `drive_mode` is `null`, one of
`gradient`, `uniform_x`, `uniform_y`, `uniform_z`, or `custom`.

## Endpoints

| Method and path | Purpose |
|---|---|
| `GET /api/health` | Versions, kernel name, schema version. |
| `GET /api/model` | Assumptions A1–A5, the result statement, accuracy target and reduced-accuracy fraction, as shown in the UI's assumptions dialog. |
| `GET /api/presets` | The available presets and their drive modes. |
| `GET /api/presets/{id}?drive_mode=` | A preset as a scene document. |
| `POST /api/scene/validate` | Check a scene; returns it normalised or 422 with the reason. |
| `POST /api/scene/drive-mode` | Apply a drive mode to a scene (sets polarity and enable from geometry). |
| `POST /api/probe` | B at up to 1000 points: total, per coil, and validity flags per point. |
| `POST /api/profile/on-axis` | B along one coil's axis, with the closed-form value and the maximum deviation. |
| `POST /api/compute/slice` | B on a planar grid, as a binary frame (below). `coil_ids` restricts the sum to some coils. |
| `POST /api/compute/arrows` | B vectors on a lattice of points, as a binary frame (below): a `plane` as for a slice, or a `box`. At most 32768 samples. |
| `POST /api/compute/particles` | Paths of charged test particles under q v × B, as a binary frame (below). At most 2000 particles and 1 000 000 positions. |
| `GET /api/particles/model` | Assumptions P1–P5 of the particle view, its result statement, and the particles known by name with charge and mass. |

A probe point inside a winding has `inside_winding: true` and `null` in place of every field value at that
point (total and per coil). A value with `reduced_accuracy: true` is reported but does not meet the accuracy
target.

## Binary frame

`POST /api/compute/slice`, `POST /api/compute/arrows` and `POST /api/compute/particles` return
`application/vnd.fluxlab.frame`:

| Bytes | Content |
|---|---|
| 0–3 | ASCII `FLXB` |
| 4–7 | Header length in bytes, uint32 little-endian |
| 8… | JSON header (UTF-8), space-padded so the payload starts on an 8-byte boundary |
| … | Arrays, little-endian, C order, each starting on an 8-byte boundary |

The header's `arrays` list gives each array's `name`, `dtype`, `shape`, `offset` (from the start of the
payload) and `nbytes`. A slice carries:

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

### Particles

`POST /api/compute/particles` takes the scene, optional `coil_ids`, and:

| Field | Meaning |
|---|---|
| `particle` | `{"charge_C", "mass_kg", "kinetic_energy_J"}`: signed charge, rest mass, kinetic energy. All particles of a request are alike. |
| `starts` | `{"kind": "region"}` (anywhere in the region), `{"kind": "plane", "origin_m", "u", "v", "half_extent_u_m", "half_extent_v_m"}` (on a rectangle), or `{"kind": "point", "point_m"}`. Positions are random within the choice; directions are isotropic. |
| `count` | Particles to release, 1 to 2000. |
| `path_length_m` | Path length after which a particle still in flight is no longer followed. |
| `region` | `{"lower_m", "upper_m"}`, the box in which particles are followed. Default: the workspace. |
| `lattice_cells` | Cells along the longest side of the region of the lattice the field is interpolated on, 4 to 64. Default 32. |
| `random_seed` | Default 0. The same request with the same seed returns the same paths. |

Each particle feels the magnetic force of the selected coils only (no electric field) and stops where it
leaves the region, where it reaches a winding of any coil in the scene, or at the path limit. The frame is
ragged, one run of positions per particle:

| Array | dtype | Shape | Meaning |
|---|---|---|---|
| `points_m` | float32 | (n_vertices, 3) | Positions in metres, world frame, all particles back to back |
| `mask` | uint8 | (n_vertices,) | Bit 1: reduced accuracy. Bit 0 is never set: no position lies inside a winding |
| `particle_offsets` | uint32 | (n_particles + 1,) | Particle k is positions `particle_offsets[k]` to `particle_offsets[k + 1] - 1` |
| `particle_end` | uint8 | (n_particles,) | Why it stopped, as an index into the header's `end_names`: `box`, `winding`, `path_limit` |

Consecutive positions of a particle are `step_m` of path and `frame_interval_s` of time apart; the last
position of a particle that was stopped is closer. Speed is constant and the same for all particles
(`speed_m_per_s`), so position f of every particle is the same instant.

The header also gives `rigidity_T_m`, the gyroradius and gyration period where the field is strongest (null
without a field), the lattice used, counts by reason of stopping (`end_counts`), start candidates that were
rejected and drawn again (`starts_rejected`), `n_particles` (below `n_requested` when no valid start point
exists), `path_length_m` (below `path_length_requested_m` when the request would exceed 2048 positions per
particle or 1 000 000 in all), and `stats`: the field range on the lattice, and `interpolation_error_T`, the
largest difference found between the interpolated field the paths were computed in and the field itself, over
`n_checked` points. Paths are less accurate than displayed field values; see
[ADR 0003](decisions/0003-particle-animation.md).

## Configuration

| Environment variable | Default | Meaning |
|---|---|---|
| `FLUXLAB_BASIS_CACHE_MB` | 256 | Memory limit of the basis cache. |
| `FLUXLAB_WEB_DIST` | `web/dist` in the repository | Directory of the built UI to serve at `/`. |
