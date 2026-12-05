"""Responses. Every computed result states its units and carries validity
information: points inside a winding have no value, points close to the
copper are flagged as reduced accuracy."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fluxlab_api.schema.scene import DriveMode, Scene, Target, Vec3, WireModel
from fluxlab_api.schema.views import Bounds, Box, HeatModel, HoldLimits, MapLattice, Plane, Seeds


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


Mat3 = tuple[Vec3, Vec3, Vec3]


class ModelInfo(WireModel):
    assumptions: list[AssumptionInfo]
    result_statement: str
    target_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of `assumptions`, when a force or torque on the ball is shown")
    force_statement: str
    gravity_m_s2: Vec3 = Field(description="Gravitational acceleration in the world frame")
    default_target: Target = Field(description="The default ball, at the origin")
    accuracy_target: float = Field(description="Relative accuracy target for unflagged values")
    reduced_accuracy_fraction: float = Field(
        description="Values within this fraction of a winding dimension of the copper are flagged")
    quadrature: QuadratureInfo
    field_line_accuracy_target: float = Field(
        description="Relative accuracy target of the tabulated field that field lines are traced on")
    hold_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of the above, when a hold solve is shown")
    hold_statement: str
    default_hold_limits: HoldLimits
    copper_resistivity_ohm_m: float = Field(description="Resistivity of the winding copper, at 20 °C")
    map_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of the above, when a map of the hold or a scorecard is shown")
    map_statement: str
    default_reserve_requirement: float = Field(
        description="Force reserve a hold should have in every direction, as a multiple of the ball's weight")
    search_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of the above, when a search for coil layouts is run")
    search_statement: str
    winding_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed when a coil temperature, a winding spec or a search over winding shapes "
                    "is shown")
    winding_statement: str
    guided_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of those of the search and the windings, when a guided design is run")
    guided_statement: str
    control_assumptions: list[AssumptionInfo] = Field(
        description="What is assumed, on top of those of the hold and the windings, when a design is operated "
                    "in the Control view")
    control_statement: str
    nominal_coil_voltage_V: float = Field(
        description="Steady voltage across a coil at its heat limit and largest current that a guided design "
                    "winds for when neither a current nor a voltage limit is given")
    default_heat: HeatModel
    copper_temperature_coefficient_per_K: float = Field(
        description="Relative rise of the copper's resistance per kelvin, at 20 °C")
    copper_density_kg_m3: float
    awg_gauges: list[int] = Field(description="The wire gauges a winding is chosen from")


class PresetInfo(WireModel):
    id: str
    name: str
    description: str
    drive_modes: list[DriveMode]
    default_drive_mode: DriveMode | None


class TargetProperties(WireModel):
    """What follows from the ball's description."""

    radius_m: float
    moment_A_m2: float = Field(description="Magnitude of the dipole moment")
    mass_kg: float
    weight_N: Vec3 = Field(description="Weight as a force vector in the world frame")
    weight_mag_N: float
    lift_gradient_T_per_m: float = Field(
        description="Field gradient along the moment whose force equals the weight")
    orientation: Literal["free", "fixed"] = Field(
        description="free: the moment lies along B at the ball; fixed: it holds the direction given")


class TargetForces(WireModel):
    """Force and torque on the scene's ball with its centre at each probe point.

    Null where there is no value: at points where the ball would touch a
    winding, and, for the forces and the moment of a ball that is free to
    turn, at a field null, where it has no direction.
    """

    properties: TargetProperties
    moment_A_m2: list[Vec3 | None] = Field(description="Dipole moment vector of the ball at each point")
    force_N: list[Vec3 | None] = Field(description="Magnetic force of the active coils")
    net_force_N: list[Vec3 | None] = Field(description="Magnetic force plus weight")
    torque_N_m: list[Vec3 | None]
    per_coil_force_N: dict[str, list[Vec3 | None]] = Field(
        description="Each coil's share of `force_N`, keyed by coil id, for the moment the ball has in the "
                    "combined field; the shares add up to `force_N`")
    touches_winding: list[bool] = Field(description="True: the ball would touch a winding; no value")
    reduced_accuracy: list[bool] = Field(description="True: close to the copper; below the accuracy target")
    orientation_undefined: list[bool] = Field(
        description="True: a ball that is free to turn has no direction here (field null); no force")


class ProbeResponse(WireModel):
    units: Literal["T"]
    points_m: list[Vec3]
    B_T: list[Vec3 | None] = Field(description="Total field per point; null where the point is inside a winding")
    B_mag_T: list[float | None]
    grad_B_T_per_m: list[Mat3 | None] = Field(
        description="Gradient of the total field per point, entry [i][j] = dB_i/dx_j; symmetric and trace-free; "
                    "null where the point is inside a winding")
    target: TargetForces | None = Field(description="Force on the scene's ball; null if the scene has none")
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


class ForceStats(WireModel):
    F_mag_min_N: float | None = Field(description="Minimum |F| over valid samples; null if there are none")
    F_mag_max_N: float | None
    n_valid: int
    n_touching_winding: int
    n_reduced_accuracy: int
    n_orientation_undefined: int


class ForceArrowsHeader(WireModel):
    """JSON header of a binary force-arrow frame (see `fluxlab_api.encoding`).

    Arrays, one entry per sample in C order of `shape`: `points_m` float32
    [n, 3], the ball's centre; `F_N` float32 [n, 3] and `F_mag_N` float32
    [n], the force on the ball there; and `mask` uint8 [n] with bit 0 = the
    ball would touch a winding (no value), bit 1 = reduced accuracy and bit
    2 = the ball has no direction there (field null; no value).
    """

    kind: Literal["force_arrows"]
    units: Literal["N"]
    quantity: Literal["net", "magnetic"] = Field(
        description="net: magnetic force plus weight; magnetic: the coils' force alone")
    plane: Plane | None = Field(description="The sampled plane, or null for a box")
    box: Box | None = Field(description="The sampled box, or null for a plane")
    shape: list[int] = Field(description="[n_v, n_u] on a plane, [n_z, n_y, n_x] in a box")
    spacing_m: float = Field(description="Smallest distance between neighbouring samples")
    active_coil_ids: list[str] = Field(description="Coils summed into this result; empty means no active sources")
    target: TargetProperties
    stats: ForceStats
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


class CoilCopper(WireModel):
    """Copper figures of one winding at its command current. All null for a
    winding without a cross-section area (a filament, a single layer, a flat
    spiral), which has no copper model."""

    coil_id: str
    enabled: bool
    resistance_ohm: float | None
    voltage_V: float | None = Field(description="Current times resistance, signed like the current")
    power_W: float | None
    current_density_A_per_m2: float | None = Field(description="In the copper, signed like the current")
    copper_area_m2: float | None = Field(description="Conductor cross-section of one turn")
    wire_length_m: float | None = Field(description="All turns")
    temperature_rise_K: float | None = Field(
        description="Steady rise of the winding above ambient at its command current; null also where the coil "
                    "has no steady temperature (see `over_temperature`)")
    continuous_current_A: float | None = Field(
        description="Largest current the winding carries without end within the heat limit")
    over_temperature: bool = Field(description="True: at its command current the winding settles above the "
                                               "heat limit, or nowhere")


class CopperResponse(WireModel):
    coils: list[CoilCopper]
    total_power_W: float = Field(description="Sum over the enabled coils that have a copper model")
    resistivity_ohm_m: float
    heat: HeatModel


HoldStatus = Literal["feasible", "over_current", "no_balance", "touches_winding"]


class HoldCoil(WireModel):
    """One coil's part in a hold. The figures are null for a coil the solve did
    not use (disabled) and when there is no solution."""

    coil_id: str
    used: bool = Field(description="False: the coil is disabled and was left out")
    current_A: float | None = Field(description="Solved command current")
    resistance_ohm: float | None
    voltage_V: float | None
    power_W: float | None = Field(description="At the resistance of 20 °C")
    current_density_A_per_m2: float | None
    over_limit: bool = Field(description="True: the solved current exceeds the current limit")
    temperature_rise_K: float | None = Field(
        description="Steady rise of the winding above ambient if the hold is kept up; null also where the coil "
                    "has no steady temperature (see `over_temperature`)")
    over_temperature: bool = Field(description="True: kept up, the hold takes this winding above the heat "
                                               "limit")
    warm_resistance_ohm: float | None = Field(
        description="Of the winding at the temperature it settles at if the hold is kept up; null where the "
                    "coil has no steady temperature")
    warm_voltage_V: float | None = Field(
        description="Steady voltage across the warm winding, signed like the current: what the driver gives "
                    "once the coil has settled")
    warm_power_W: float | None = Field(description="In the warm winding: what the driver delivers")


class HoldStiffness(WireModel):
    """Second derivative of the ball's potential energy with respect to its
    position, at the solved currents, the ball staying aligned with the field.
    A negative eigenvalue pushes the ball away from the hold point."""

    matrix_N_per_m: Mat3
    eigenvalues_N_per_m: Vec3 = Field(description="Ascending: the most unstable first")
    eigenvectors: Mat3 = Field(description="Row k is the unit vector of eigenvalue k")
    trace_N_per_m: float = Field(description="Never positive (Earnshaw's theorem)")
    unstable_count: int
    unstable_direction: Vec3 | None = Field(
        description="Unit vector along which the ball leaves fastest; its sign is arbitrary. Null if none")
    time_constant_ms: float | None = Field(
        description="sqrt(mass / |most negative eigenvalue|); null if no direction is unstable")


class HoldAuthority(WireModel):
    """Net force per ampere of command current, at the solved currents.

    `direct`: with the ball's direction held where it is, which is what the
    coils do faster than the ball can turn. `turning`: with the ball
    following the field as the current changes.
    """

    direct_N_per_A: dict[str, Vec3] = Field(description="Keyed by coil id; zero for a coil that was not used")
    turning_N_per_A: dict[str, Vec3]
    direct_principal_N_per_A: Vec3 = Field(
        description="Singular values of the direct matrix, largest first: force per ampere of the best, second "
                    "and worst current patterns")
    direct_principal_directions: Mat3 = Field(description="Row k is the force direction of singular value k")
    turning_principal_N_per_A: Vec3
    turning_principal_directions: Mat3


class HoldReserve(WireModel):
    """Largest net force the limits allow along each of a set of directions.

    `force_N` is in the solve's orientation mode: for a ball that is free to
    turn it counts force made by tilting the field and is the best found (a
    lower bound); for a commanded direction B stays along it. `frozen_force_N`
    keeps the ball's direction where the hold left it and asks only for
    currents within the limit.
    """

    directions: list[Vec3] = Field(description="Unit vectors: the axes, then edge diagonals, then corner diagonals")
    force_N: list[float]
    frozen_force_N: list[float]
    reserve_N: float = Field(description="The smallest entry of `force_N`")
    reserve_direction: Vec3
    frozen_reserve_N: float = Field(description="The smallest entry of `frozen_force_N`")
    frozen_reserve_direction: Vec3


class HoldCompute(WireModel):
    elapsed_ms: float
    candidates: int = Field(description="Starting points the free search refined; 0 for a commanded direction")


class HoldResponse(WireModel):
    """Outcome of a hold solve for the scene's ball at its position.

    `status`: "feasible": the currents balance the ball within the limits.
    "over_current": currents that balance exist, but none found is within the
    current limit; the least-power ones are given and flagged. "no_balance":
    no currents were found that balance the ball with the field floor met.
    "touches_winding": the ball would touch a winding; nothing is solved.
    Without a solution the fields below are null.
    """

    status: HoldStatus
    solved: bool = Field(description="True for feasible and over_current: the currents given balance the ball")
    orientation: Literal["free", "commanded"]
    position_m: Vec3
    limits: HoldLimits
    properties: TargetProperties
    coils: list[HoldCoil]
    limit_active: bool = Field(description="Feasible only with at least one coil at the current limit")
    max_current_A: float | None = Field(description="Largest |current| of the solved currents")
    least_peak_current_A: float | None = Field(
        description="For over_current: the smallest peak current found that balances the ball")
    total_power_W: float | None = Field(description="At the resistance of 20 °C")
    total_current_A: float | None = Field(
        description="Sum of the magnitudes of the solved currents: what linear drivers draw from the supply "
                    "together, and more than switching drivers draw")
    total_warm_power_W: float | None = Field(
        description="Sum of `warm_power_W` over the coils: what the supply delivers and the cooling removes "
                    "if the hold is kept up; null without a solution or where a coil has no steady temperature")
    max_warm_voltage_V: float | None = Field(
        description="Largest magnitude of `warm_voltage_V`: what the supply must at least give a channel")
    heat: HeatModel
    max_temperature_rise_K: float | None = Field(
        description="Steady rise of the hottest coil if the hold is kept up; null without a solution or where "
                    "a coil has no steady temperature")
    over_temperature: bool = Field(description="True: kept up, the hold takes a winding above the heat limit")
    B_T: Vec3 | None = Field(description="Field at the ball at the solved currents")
    B_mag_T: float | None
    moment_A_m2: Vec3 | None
    net_force_N: Vec3 | None = Field(description="Magnetic force plus weight at the solved currents")
    net_force_per_weight: float | None
    reduced_accuracy: bool = Field(description="True: the ball's centre is close to the copper")
    stiffness: HoldStiffness | None
    authority: HoldAuthority | None
    reserve: HoldReserve | None = Field(description="Null unless requested and the hold is feasible")
    compute: HoldCompute


class CoilWinding(WireModel):
    """One coil as it is wound and driven: what to wind, and what it then is."""

    coil_id: str
    name: str
    inner_diameter_m: float
    outer_diameter_m: float
    length_m: float
    turns: int
    fill_factor: float = Field(description="Share of the section that is copper, with this wire")
    wire_diameter_m: float = Field(description="Bare diameter of a round wire with the copper area of one turn")
    wire_area_m2: float = Field(description="Copper cross-section of one turn")
    awg: int | None = Field(description="The nearest gauge of the wire table; null for wire outside it")
    awg_exact: bool = Field(description="True: the wire is that gauge. False: the turns and the fill factor "
                                        "were not chosen from the wire table")
    layers: float = Field(description="About how many layers: the radial build over the pitch of a turn")
    turns_per_layer: float = Field(description="About how many turns side by side along the length")
    wire_length_m: float
    copper_mass_kg: float
    resistance_ohm: float = Field(description="At 20 °C")
    resistance_hot_ohm: float = Field(description="At the heat limit")
    inductance_H: float = Field(description="Of the winding alone, in air")
    time_constant_ms: float = Field(description="Inductance over resistance at 20 °C")
    continuous_current_A: float = Field(
        description="The heat limit as a current: kept up, it takes the winding to the largest rise allowed")
    continuous_ampere_turns_A: float = Field(description="That current times the turns")
    continuous_power_W: float = Field(description="Copper power at that current, in the warm coil")
    hold_rise_K: float | None = Field(
        description="Steady rise at the current limit of the hold; null: the coil has no steady temperature there")
    within_heat_limit: bool = Field(
        description="True: the coil carries the current limit of the hold without end. False: a hold within "
                    "the current limit can overheat it")
    peak_ampere_turns_A: float = Field(description="The peak current times the turns")
    peak_voltage_V: float = Field(description="Across the warm coil at the peak current, steady")
    peak_power_W: float = Field(description="In the warm coil at the peak current")
    ampere_turn_rate_A_per_s: float = Field(
        description="How fast the ampere-turns change at the peak current, from the supply voltage: what the "
                    "supply leaves after the resistive voltage, over the inductance per turn. Negative: the "
                    "supply does not reach the peak current")


class DriverRequirements(WireModel):
    """What the coils ask of their drivers: one bipolar channel per coil."""

    channels: int
    bipolar: bool = Field(description="True: every channel drives its coil with either sign of current")
    continuous_current_A: float = Field(description="Per channel, either sign, without end")
    peak_current_A: float = Field(description="Per channel, for a short time")
    resistive_voltage_V: float = Field(
        description="Largest steady voltage of a coil: at the peak current, in the warm coil")
    supply_voltage_V: float
    supply_suggested: bool = Field(
        description="True: the supply was chosen here, the smallest of 12, 24, 36 and 48 V with twice the "
                    "resistive voltage. False: it was given")
    peak_power_W: float = Field(description="With every coil at the peak current at once: an upper bound")
    ampere_turn_rate_A_per_s: float = Field(description="Of the slowest coil, at the peak current")


class WindingReport(WireModel):
    """The winding spec of every coil of a layout, and what they ask of the drivers."""

    coils: list[CoilWinding]
    driver: DriverRequirements
    limits: HoldLimits
    heat: HeatModel
    copper_mass_kg: float = Field(description="Of all coils")


class WindingSpecResponse(WindingReport):
    scene: Scene = Field(description="The scene the spec is of: the request's, with its coils rewound if asked")
    rewound: bool


class CoilClearance(WireModel):
    coil_id: str
    clearance_m: float = Field(
        description="Distance from the winding to the coil keep-out; negative: the winding is that deep inside it")
    inside_keepout: bool


class BoxRegion(WireModel):
    """Axis-aligned box in the world frame."""

    shape: Literal["box"]
    lower_m: Vec3
    upper_m: Vec3


class SphereRegion(WireModel):
    """Ball in the world frame."""

    shape: Literal["sphere"]
    center_m: Vec3
    radius_m: float


#: A region derived from the workspace; it has the workspace's shape.
Region = Annotated[BoxRegion | SphereRegion, Field(discriminator="shape")]


class WorkspaceRegions(WireModel):
    """The two regions derived from the workspace, and where the coils stand against the keep-out."""

    ball_centre_region_m: Region | None = Field(
        description="Where the ball's centre may be: the workspace shrunk by the ball's radius plus the ball "
                    "clearance. Null if the scene has no ball or the workspace leaves no room")
    ball_centre_region_missing: str | None = Field(description="Why `ball_centre_region_m` is null, if it is")
    keepout_m: Region = Field(description="The workspace grown by the keep-out margin: no winding should enter")
    coils: list[CoilClearance]
    inside_keepout_coil_ids: list[str]


class ScoreStatistic(WireModel):
    """Worst and median of one quantity over the positions that have it; null if none has."""

    worst: float | None
    median: float | None
    best: float | None
    worst_position_m: Vec3 | None = Field(description="Ball-centre position of the worst value")
    count: int = Field(description="Positions the figures are taken over")


ScoreFlag = Literal["no_balance", "touches_winding", "over_current", "reserve_short", "over_temperature",
                    "inside_keepout"]


class Scorecard(WireModel):
    """A layout's hold over a lattice of ball-centre positions, reduced to a few figures.

    A position where the ball balances only above the current limit is not
    held. It still enters `power_W`, with the least power found ignoring the
    limit, and `peak_current_A`, with the least peak current found that
    balances there: `peak_current_A.worst` is the limit the layout would need
    to hold everywhere sampled. `time_constant_ms` and `B_mag_T` are over the
    same positions; `reserve_N` and `frozen_reserve_N` over the held
    positions where the reserve was evaluated, and `temperature_rise_K`
    over the held positions.
    """

    n_positions: int
    n_feasible: int = Field(description="Held within the limits")
    n_limit_active: int = Field(description="Of those, held only with a coil at the current limit")
    n_over_current: int = Field(description="A balance exists; none was found within the current limit")
    n_no_balance: int
    n_touches_winding: int
    n_reduced_accuracy: int
    coverage: float = Field(description="Share of the positions held within the limits")
    full_coverage: bool
    power_W: ScoreStatistic = Field(description="Total copper power; worst = largest")
    peak_current_A: ScoreStatistic = Field(description="Largest |current| of a coil; worst = largest")
    time_constant_ms: ScoreStatistic = Field(description="Fall-away time constant; worst = shortest")
    B_mag_T: ScoreStatistic = Field(description="|B| at the ball; worst = smallest")
    reserve_N: ScoreStatistic = Field(description="Force reserve counting the ball's turning; worst = smallest")
    frozen_reserve_N: ScoreStatistic = Field(
        description="Force reserve with the ball's direction frozen; worst = smallest")
    reserve_count: int = Field(description="Directions the reserve was evaluated on; 0 if it was not")
    reserve_requirement_N: float
    n_reserve_short: int = Field(description="Held positions whose reserve is below the requirement")
    reserve_met: bool | None = Field(description="Null if no reserve was evaluated")
    n_jump_positions: int = Field(description="Positions next to which the best hold changes solution branch")
    n_jump_pairs: int
    n_pairs: int = Field(description="Pairs of neighbouring positions that both have a balance")
    temperature_rise_K: ScoreStatistic = Field(
        description="Steady rise above ambient of the hottest coil if a hold is kept up; worst = largest. A "
                    "figure is null where a coil has no steady temperature")
    max_rise_K: float = Field(description="The heat limit the temperatures are held against")
    n_over_temperature: int = Field(
        description="Held positions where a coil would settle above the heat limit: held, but not for long")
    objective_W: float | None = Field(
        description="What a layout is ranked on, smaller is better: the worst-case power. Null if some "
                    "position has no balance at all")
    flags: list[ScoreFlag] = Field(
        description="What keeps the layout from holding everywhere within the limits, with the reserve, clear of "
                    "the keep-out. A flagged layout is still ranked")


class HoldMapHeader(WireModel):
    """JSON header of a binary hold-map frame (see `fluxlab_api.encoding`).

    Arrays, one entry per node in C order of `shape`: `points_m` float32
    [n, 3], the ball's centre; `status` uint8 [n], an index into
    `status_names`; `flags` uint8 [n] with bit 0 = held only with a coil at
    the current limit, bit 1 = reduced accuracy and bit 2 = the best hold
    changes solution branch between this node and a neighbour; and float32
    [n] each, NaN where there is no value: `peak_current_A` (over the limit:
    the least peak current found that balances), `total_power_W`,
    `time_constant_ms`, `B_mag_T`, `reserve_N` and `frozen_reserve_N` (held
    nodes where the reserve was evaluated), and `temperature_rise_K`, the
    steady rise of the hottest coil at the node's currents (infinite where a
    coil has no steady temperature).
    """

    kind: Literal["hold_map"]
    lattice: MapLattice
    region_m: Region = Field(description="The ball-centre region")
    bounds_m: Bounds = Field(
        description="The box around the nodes: around the region, or around its cut by the slice plane")
    shape: list[int] = Field(description="[n_z, n_y, n_x]; 1 along the normal of a slice")
    spacing_m: Vec3 = Field(
        description="Distance between neighbouring nodes along X, Y and Z; 0 across a slice. In a spherical "
                    "region it holds on the lines through the centre along the axes, and nodes elsewhere stand "
                    "between about half and 1.3 times as far apart")
    limits: HoldLimits
    heat: HeatModel
    orientation: Literal["free", "commanded"]
    target: TargetProperties
    active_coil_ids: list[str] = Field(description="Coils the solve used")
    status_names: list[HoldStatus]
    reserve_stride: int
    scorecard: Scorecard
    keepout: list[CoilClearance]
    compute: FieldCompute
    arrays: list[ArraySpec]
