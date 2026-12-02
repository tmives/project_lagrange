"""Responses. Every computed result states its units and carries validity
information: points inside a winding have no value, points close to the
copper are flagged as reduced accuracy."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from fluxlab_api.schema.scene import DriveMode, Vec3, WireModel
from fluxlab_api.schema.views import Bounds, Box, Plane, Seeds


class Health(WireModel):
    status: Literal["ok"]
    api_version: str
    engine_version: str
    backend: str
    schema_version: int


class AssumptionInfo(WireModel):
    id: str
    statement: str
    breaks_when: str


class QuadratureInfo(WireModel):
    tolerance: float = Field(description="Convergence parameter of the winding quadrature (not an error bound)")
    max_order: int


class ModelInfo(WireModel):
    assumptions: list[AssumptionInfo]
    result_statement: str
    accuracy_target: float = Field(description="Relative accuracy target for unflagged values")
    reduced_accuracy_fraction: float = Field(
        description="Values within this fraction of a winding dimension of the copper are flagged")
    quadrature: QuadratureInfo
    field_line_accuracy_target: float = Field(
        description="Relative accuracy target of the tabulated field that field lines are traced on")


class PresetInfo(WireModel):
    id: str
    name: str
    description: str
    drive_modes: list[DriveMode]
    default_drive_mode: DriveMode | None


class ProbeResponse(WireModel):
    units: Literal["T"]
    points_m: list[Vec3]
    B_T: list[Vec3 | None] = Field(description="Total field per point; null where the point is inside a winding")
    B_mag_T: list[float | None]
    per_coil_T: dict[str, list[Vec3 | None]] = Field(
        description="Contribution of each coil, keyed by coil id; null where the point is inside a winding")
    active_coil_ids: list[str] = Field(description="Enabled coils; empty means there are no active sources")
    inside_winding: list[bool] = Field(description="True: the point is inside a winding and has no value")
    reduced_accuracy: list[bool] = Field(description="True: close to the copper; below the accuracy target")


class AxisProfileResponse(WireModel):
    units: Literal["T"]
    coil_id: str
    s_m: list[float] = Field(description="Signed distance along the coil axis from its centre")
    B_axial_T: list[float] = Field(description="Engine result: this coil's B along its own axis")
    B_axial_closed_form_T: list[float]
    closed_form: str = Field(description="Which closed-form solution applies to this winding shape")
    max_rel_deviation: float = Field(description="max |engine - closed form| / max |closed form|")
    accuracy_target: float


class ArraySpec(WireModel):
    name: str
    dtype: Literal["float32", "uint8", "uint32"]
    shape: list[int]
    offset: int = Field(description="Byte offset from the start of the frame payload")
    nbytes: int


class FieldStats(WireModel):
    B_mag_min_T: float | None = Field(description="Minimum |B| over valid points; null if there are none")
    B_mag_max_T: float | None
    n_valid: int
    n_inside_winding: int
    n_reduced_accuracy: int


class FieldCompute(WireModel):
    elapsed_ms: float
    basis_hits: int = Field(description="Coils whose cached unit-current basis was reused")
    basis_misses: int = Field(description="Coils whose field had to be computed")


class SliceHeader(WireModel):
    """JSON header of a binary slice frame (see `fluxlab_api.encoding`).

    Arrays: `B_T` float32 [n_v, n_u, 3], `B_mag_T` float32 [n_v, n_u], `mask`
    uint8 [n_v, n_u] with bit 0 = inside winding (no value) and bit 1 =
    reduced accuracy. Row j, column i is the cell centre at
    origin + (i + 1/2 - n_u/2) du u + (j + 1/2 - n_v/2) dv v.
    """

    kind: Literal["slice"]
    units: Literal["T"]
    plane: Plane
    shape: list[int] = Field(description="[n_v, n_u]")
    active_coil_ids: list[str] = Field(description="Coils summed into this result; empty means no active sources")
    stats: FieldStats
    compute: FieldCompute
    arrays: list[ArraySpec]


class ArrowsHeader(WireModel):
    """JSON header of a binary arrow-grid frame (see `fluxlab_api.encoding`).

    Arrays, one entry per sample in C order of `shape`: `points_m` float32
    [n, 3], `B_T` float32 [n, 3], `B_mag_T` float32 [n], and `mask` uint8 [n]
    with bit 0 = inside winding (no value) and bit 1 = reduced accuracy.
    """

    kind: Literal["arrows"]
    units: Literal["T"]
    plane: Plane | None = Field(description="The sampled plane, or null for a box")
    box: Box | None = Field(description="The sampled box, or null for a plane")
    shape: list[int] = Field(description="[n_v, n_u] on a plane, [n_z, n_y, n_x] in a box")
    spacing_m: float = Field(description="Smallest distance between neighbouring samples")
    active_coil_ids: list[str] = Field(description="Coils summed into this result; empty means no active sources")
    stats: FieldStats
    compute: FieldCompute
    arrays: list[ArraySpec]


LineEndName = Literal["bounds", "winding", "closed", "length_limit", "field_null"]
SeedStatusName = Literal["traced", "inside_winding", "outside_bounds", "no_field"]


class FieldLineStats(WireModel):
    B_mag_min_T: float | None = Field(description="Minimum |B| over the line vertices; null if there are none")
    B_mag_max_T: float | None
    n_reduced_accuracy: int = Field(description="Vertices flagged as reduced accuracy")


class FieldLinesCompute(WireModel):
    elapsed_ms: float
    table_hits: int = Field(description="Winding shapes whose cached field table was reused")
    table_misses: int = Field(description="Winding shapes whose field table had to be computed")
    iterations: int = Field(description="Batched integration steps taken")


class FieldLinesHeader(WireModel):
    """JSON header of a binary field-line frame (see `fluxlab_api.encoding`).

    Per vertex, all lines back to back: `points_m` float32 [n, 3], `B_mag_T`
    float32 [n], and `mask` uint8 [n] with bit 1 = reduced accuracy (bit 0,
    inside winding, is never set: no vertex lies inside a winding).

    Per line: `line_offsets` uint32 [n_lines + 1], line k being vertices
    line_offsets[k] to line_offsets[k + 1] - 1 in the direction of B;
    `line_ends` uint8 [n_lines, 2], why the line stopped at its upstream and
    downstream end, as an index into `line_end_names`; `line_seed` uint32
    [n_lines], the seed each line was traced from. A closed line repeats its
    first vertex at the end.

    Per seed: `seed_status` uint8 [n_seeds], an index into
    `seed_status_names`. Seeds that are not "traced" have no line.

    Lines are traced on an interpolated table of the field, not on the
    quadrature behind probes, slices and arrows. `accuracy_target` is the
    relative accuracy of that table, and so of `B_mag_T`, where not flagged.
    """

    kind: Literal["fieldlines"]
    units: Literal["T"]
    seeds: Seeds
    bounds_m: Bounds = Field(description="Box in which the lines were followed")
    max_length_m: float = Field(description="Arc length after which a line was cut off, per direction")
    closure_m: float = Field(description="Distance within which the two ends of a line were joined into a loop")
    accuracy_target: float = Field(description="Relative accuracy target of the traced field where not flagged")
    n_seeds: int
    n_lines: int
    n_vertices: int
    line_end_names: list[LineEndName] = Field(description="Meaning of the values in `line_ends`")
    seed_status_names: list[SeedStatusName] = Field(description="Meaning of the values in `seed_status`")
    line_end_counts: dict[LineEndName, int] = Field(description="Line ends by reason; two ends per line")
    seed_status_counts: dict[SeedStatusName, int]
    active_coil_ids: list[str] = Field(description="Coils summed into this result; empty means no active sources")
    stats: FieldLineStats
    compute: FieldLinesCompute
    arrays: list[ArraySpec]
