"""Jobs: work that takes minutes, started with one request and followed with others.

Two kinds: the layout search (`OptimiseRequest`) and the guided design
(`GuidedRequest`), which sizes the coils for the least winding volume
within a watt budget and searches their places if asked.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from fluxlab_api.schema.results import Scorecard, WindingReport
from fluxlab_api.schema.scene import Finite, Positive, Scene, WireModel
from fluxlab_api.schema.views import MAX_MAP_NODES, HeatModel, HoldLimits, MapCount, WindingRule

MAX_OPTIMISE_COILS = 16

JobState = Literal["queued", "running", "done", "failed", "cancelled"]
Symmetry = Literal["none", "mirror", "mirror2", "rot2", "rot3", "rot4"]
Face = Literal["+x", "-x", "+y", "-y", "+z", "-z"]
Effort = Literal["quick", "standard", "thorough"]
SearchStage = Literal["search", "polish", "score"]
Meets = Literal["all", "reserve_short", "over_current", "no_balance", "collides", "not_placed"]


class OptimiseOpening(WireModel):
    """A square passage from the middle of one face of the workspace outward, kept free of copper.
    A coil may surround it: the passage may run through a bore. On a spherical workspace the face is the
    side of the sphere that the axis leaves through, and the passage starts where its corners meet the sphere."""

    face: Face
    width_m: Annotated[Finite, Field(gt=0)] = Field(description="Side of the passage")


Length = Annotated[Finite, Field(ge=0, le=1)]


class OptimiseWinding(WindingRule):
    """Wind every coil of a candidate for the drivers, and search the shape of the section with the layout.

    Each dimension is a range from its smallest to its largest value; null
    keeps the dimension of the scene's first coil (the placeholder winding
    without one), and a range of one value fixes it. With no range at all
    the shape is kept and only the turns and the wire are chosen.
    """

    shapes: Literal["identical", "per_set"] = Field(
        default="identical", description="identical: one shape for all coils; per_set: one for each set of coils "
                                         "the symmetry maps onto each other, and each coil on the axis")
    inner_radius_m: tuple[Length, Length] | None = None
    build_m: tuple[Length, Length] | None = Field(default=None, description="Outer radius minus inner radius")
    length_m: tuple[Length, Length] | None = None


class OptimiseRequest(WireModel):
    """Search for layouts of `coil_count` coils that hold the scene's ball
    over the whole ball-centre region at the least worst-case power.

    The scene gives the workspace, the ball (the default ball at the centre
    of the workspace if it has none) and the windings: every coil of a
    layout has the winding of the scene's first coil, or with
    `identical_coils` false coil k that of the scene's coil k (repeating if
    the scene has fewer). A scene without coils gives the placeholder
    winding. Where the scene's coils stand does not matter, except that they
    are one of the layouts the search starts from if they fit the symmetry.

    With `winding` the coils are not taken as wound: every candidate is
    wound by the winding rule for the current limits of `limits`, and the
    shape of its section can be searched too. `identical_coils` is then
    not used.
    """

    scene: Scene
    coil_count: Annotated[int, Field(ge=1, le=MAX_OPTIMISE_COILS)]
    symmetry: Symmetry = Field(
        default="none",
        description="none; mirror: the plane x = centre; mirror2: the planes x = centre and y = centre; "
                    "rot2, rot3, rot4: turns about the vertical through the centre")
    on_axis: Annotated[int, Field(ge=0, le=2)] = Field(
        default=0, description="Coils on the vertical through the centre, above and then below the workspace "
                               "(mirror2 and the turns only). The rest must divide into the symmetry's sets")
    identical_coils: bool = True
    openings: Annotated[list[OptimiseOpening], Field(max_length=6)] = Field(default_factory=list)
    min_gap_m: Annotated[Finite, Field(ge=0)] = Field(default=0.002, description="Least gap between two windings")
    max_standoff_m: Annotated[Finite, Field(ge=0)] = Field(
        default=0.06, description="Largest gap between a winding and the coil keep-out")
    max_tilt_rad: Annotated[Finite, Field(ge=0, le=1.5707963267948966)] = Field(
        default=1.0471975511965976,
        description="Largest tilt of a coil's axis away from the direction to the centre of the workspace")
    limits: HoldLimits = Field(default_factory=HoldLimits)
    heat: HeatModel = Field(default_factory=HeatModel)
    winding: OptimiseWinding | None = Field(
        default=None, description="Wind the coils for the drivers and search their shape; null: the windings "
                                  "are those of the scene")
    reserve_requirement: Annotated[Finite, Field(ge=0)] = Field(
        default=0.5, description="Force reserve a hold must have in every direction, as a multiple of the "
                                 "ball's weight; 0: none is asked for")
    counts: tuple[MapCount, MapCount, MapCount] = Field(
        default=(5, 5, 5), description="Lattice of ball-centre positions over the region: nodes along X, Y and Z")
    fine_counts: tuple[MapCount, MapCount, MapCount] | None = Field(
        default=(7, 7, 7), description="Finer lattice on which the layouts found are checked; null: no check")
    detect_jumps: bool = Field(default=True, description="In the scorecards of the layouts found")
    reference: Literal["cube", "scene", "none"] = Field(
        default="cube", description="What the layouts found are compared with: the six-coil cube preset around "
                                    "this workspace with the same winding, or the scene's own coils")
    effort: Effort = Field(
        default="standard", description="How hard the search looks: starts, layouts per start, generations")
    islands: Annotated[int, Field(ge=1, le=16)] | None = Field(
        default=None, description="Independent starts of the search; null: from `effort`")
    population: Annotated[int, Field(ge=5, le=200)] | None = None
    generations: Annotated[int, Field(ge=0, le=1000)] | None = None
    polish_evaluations: Annotated[int, Field(ge=0, le=5000)] | None = None
    results: Annotated[int, Field(ge=1, le=6)] = Field(default=3, description="Distinct layouts to return")
    seed: Annotated[int, Field(ge=0, le=2**31 - 1)] = 0

    @model_validator(mode="after")
    def _bounded_node_count(self) -> OptimiseRequest:
        for counts in (self.counts, self.fine_counts):
            if counts is not None and counts[0] * counts[1] * counts[2] > MAX_MAP_NODES:
                raise ValueError(f"a lattice has at most {MAX_MAP_NODES} nodes")
        return self


class OptimiseEstimate(WireModel):
    """What the search knows of a layout while it runs: a bound on its hold.
    A position counted as held is held; the power is not below the least
    power of the hold. The scorecard of a finished layout replaces it."""

    meets: Meets = Field(description="all: holds at every position with the reserve; otherwise what it misses first")
    n_positions: int
    n_held: int
    n_no_balance: int
    worst_power_W: float | None
    mean_power_W: float | None
    worst_peak_A: float | None = Field(
        description="Largest |current| of a coil; over the limit, an estimate of the limit the layout would need")
    n_reserve_checked: int = Field(description="Positions at which the reserve was checked; 0 if not yet")
    n_reserve_short: int
    violation_m: float = Field(description="By how much windings miss the least gap between them, summed")


class OptimiseProgress(WireModel):
    stage: SearchStage = Field(
        description="search: the global search; polish: local refinement of the best; score: their scorecards")
    fraction: float = Field(description="Share of the whole job that is done, 0 to 1")
    evaluations: int = Field(description="Layouts scored so far")
    island: int = Field(description="Start of the search that is running, from 1; 0 after the search")
    islands: int
    generation: int
    generations: int
    best: OptimiseEstimate | None = Field(description="The best layout so far")
    best_scene: Scene | None = Field(description="That layout as a scene")


class LayoutClearance(WireModel):
    """A layout against the placement rules, by the engine's measures of clearance."""

    keepout_m: float = Field(description="Least clearance of a winding to the coil keep-out; negative: inside it")
    openings_m: float | None = Field(description="Least clearance of a winding to an access opening; null: none")
    gap_m: float | None = Field(description="Least gap between two windings; 0: two intersect; null: one coil")
    ok: bool = Field(description="No winding inside the keep-out or an opening, and no two intersect")


class OptimisedLayout(WireModel):
    scene: Scene = Field(description="The layout as a scene: the request's workspace and ball, the coils found")
    scorecard: Scorecard = Field(
        description="Of the hold map of `scene` on the request's lattice, with the reserve on every second node "
                    "and six directions: what `/api/compute/hold-map` returns for it with the same settings")
    fine: Scorecard | None = Field(description="Of the map on the finer lattice, without reserve and jumps")
    estimate: OptimiseEstimate = Field(description="What the search knew of it")
    clearance: LayoutClearance
    meets: Literal["all", "reserve_short", "not_covered"] = Field(
        description="What the layout is ranked on first: all: holds at every position with the reserve; "
                    "reserve_short: holds everywhere; not_covered: does not")
    beats_reference: bool | None = Field(
        description="True if it ranks before the reference: on what it meets, then on worst-case power")
    winding: WindingReport = Field(description="The winding spec of its coils and what they ask of the drivers")


class OptimiseReference(WireModel):
    name: str
    scene: Scene
    scorecard: Scorecard
    fine: Scorecard | None
    meets: Literal["all", "reserve_short", "not_covered"]
    winding: WindingReport = Field(description="The winding spec of its coils and what they ask of the drivers")


class OptimiseResult(WireModel):
    """The layouts found, best first, each scored like a scene."""

    layouts: list[OptimisedLayout]
    reference: OptimiseReference | None
    limits: HoldLimits
    heat: HeatModel
    winding: OptimiseWinding | None = Field(description="How the coils were wound, as in the request")
    reserve_requirement: float
    counts: tuple[int, int, int]
    fine_counts: tuple[int, int, int] | None
    reserve_stride: int
    reserve_count: int
    detect_jumps: bool
    evaluations: int
    elapsed_ms: float


GuidedMode = Literal["size", "size_each", "layout_then_size", "joint"]
GuidedPhase = Literal["layout", "size", "joint", "score"]
GuidedMeets = Literal["all", "reserve_short", "over_budget", "check_short", "not_covered"]
GuidedEstimateMeets = Literal["all", "reserve_short", "over_budget", "over_current", "no_balance", "collides",
                              "not_placed"]


class GuidedRequest(WireModel):
    """Design coils that hold the scene's ball over the whole ball-centre
    region, with the force reserve, and have the least winding volume.

    Every candidate is wound so that no coil settles above the heat limit
    at any hold. `power_budget_W` bounds what the supply must deliver
    without end. `max_current_A` and `max_voltage_V` bound what a driver
    channel must give; either left null is free, and the result says what
    the design needs.

    Two switches give four modes (`GuidedResult.mode`):

    - `search_poses` false: the scene's coils keep their layout. Each
      stays on its line from the centre of the workspace, with its axis and
      its standoff from the coil keep-out, and moves along that line as
      its size changes. `identical_coils` true is mode "size": one shape
      for all coils. False is "size_each": a shape for each set of coils
      that the layout's own symmetry maps onto each other, or for each
      coil if it has none.
    - `search_poses` true: the places are searched as in the layout search
      (`OptimiseRequest`), with `coil_count`, `symmetry`, `on_axis` and
      `openings`. `identical_coils` true is "layout_then_size": first the
      places, for the least worst-case power with coils of the scene's
      first shape, then one shape for the coils of each layout found and
      of the scene's own layout, if it is one of those searched. False is
      "joint": those two steps; then a shape per symmetry set on each
      layout, from the one shape found for it; then places and shapes as
      one search that starts from all of these designs and returns
      nothing worse. The longest of the four.
    """

    scene: Scene
    search_poses: bool = Field(default=False, description="Search where the coils stand; false: keep the layout")
    identical_coils: bool = Field(
        default=True, description="One shape for all coils; false: a shape per coil (per symmetry set)")
    power_budget_W: Positive | None = Field(
        default=100.0, description="Most power the hold may take at any position, in the warm copper, each coil "
                                   "at its own steady temperature; null: no budget")
    max_current_A: Positive | None = Field(
        default=None, description="Most current a driver channel gives, for a short time; holds are kept within "
                                  "this over `peak_ratio`. Null: free, the result says what is needed")
    max_voltage_V: Positive | None = Field(
        default=None, description="Most steady voltage across a coil at its heat limit carrying the largest "
                                  "current; null: free, the result says what is needed")
    peak_ratio: Annotated[Finite, Field(ge=1, le=10)] = Field(
        default=1.5, description="Largest current of a channel over the current it gives without end: the force "
                                 "reserve is taken within the larger, the holds within the smaller")
    min_field_T: Positive = Field(default=5e-4, description="Smallest |B| at the ball")
    heat: HeatModel = Field(default_factory=HeatModel)
    inner_radius_m: tuple[Length, Length] = Field(default=(0.010, 0.050), description="Range of the bore radius")
    build_m: tuple[Length, Length] = Field(
        default=(0.008, 0.050), description="Range of the outer radius minus the inner radius")
    length_m: tuple[Length, Length] = Field(default=(0.010, 0.070), description="Range of the winding's length")
    max_fill: Annotated[Finite, Field(gt=0, le=1)] = Field(
        default=0.6, description="Largest share of the section that is copper")
    wire: Literal["awg", "ideal"] = "awg"
    coil_count: Annotated[int, Field(ge=1, le=MAX_OPTIMISE_COILS)] | None = Field(
        default=None, description="Coils of a layout that is searched; null: as many as the scene has")
    symmetry: Symmetry = Field(default="rot4", description="Of a layout that is searched, as in `OptimiseRequest`")
    on_axis: Annotated[int, Field(ge=0, le=2)] = 0
    openings: Annotated[list[OptimiseOpening], Field(max_length=6)] = Field(default_factory=list)
    min_gap_m: Annotated[Finite, Field(ge=0)] = Field(default=0.002, description="Least gap between two windings")
    max_standoff_m: Annotated[Finite, Field(ge=0)] = 0.06
    max_tilt_rad: Annotated[Finite, Field(ge=0, le=1.5707963267948966)] = 1.0471975511965976
    reserve_requirement: Annotated[Finite, Field(ge=0)] = Field(
        default=0.5, description="Force reserve a hold must have in every direction, as a multiple of the "
                                 "ball's weight; 0: none is asked for")
    reference_limits: HoldLimits = Field(
        default_factory=HoldLimits,
        description="The limits the scene's own coils are held within for the comparison, where no current "
                    "limit is given; with one, they are held within it like the designs")
    counts: tuple[MapCount, MapCount, MapCount] = Field(
        default=(7, 7, 7),
        description="Lattice of ball-centre positions the designs are searched on. Finer by default than the "
                    "layout search's: the smallest coils only just hold the positions sampled, and on a "
                    "coarse lattice the ball is then not held in bands between them")
    fine_counts: tuple[MapCount, MapCount, MapCount] | None = Field(
        default=(9, 9, 9),
        description="Finer lattice on which the designs found are checked; null: no check. A design that "
                    "holds on `counts` and not on this is ranked `check_short`")
    detect_jumps: bool = True
    effort: Effort = "standard"
    islands: Annotated[int, Field(ge=1, le=16)] | None = None
    population: Annotated[int, Field(ge=5, le=200)] | None = None
    generations: Annotated[int, Field(ge=0, le=1000)] | None = None
    polish_evaluations: Annotated[int, Field(ge=0, le=5000)] | None = None
    results: Annotated[int, Field(ge=1, le=6)] = Field(default=3, description="Distinct designs to return")
    seed: Annotated[int, Field(ge=0, le=2**31 - 1)] = 0

    @model_validator(mode="after")
    def _checked(self) -> GuidedRequest:
        for counts in (self.counts, self.fine_counts):
            if counts is not None and counts[0] * counts[1] * counts[2] > MAX_MAP_NODES:
                raise ValueError(f"a lattice has at most {MAX_MAP_NODES} nodes")
        for name in ("inner_radius_m", "build_m", "length_m"):
            low, high = getattr(self, name)
            if low > high:
                raise ValueError(f"{name}: the range must run from its smallest to its largest value")
        return self


class GuidedEstimate(WireModel):
    """What the search knows of its best design while it runs: a bound on
    its hold, as `OptimiseEstimate`. The figures of a finished design
    replace it."""

    meets: GuidedEstimateMeets = Field(
        description="all: holds at every position with the reserve, within the budget; otherwise what the "
                    "bound misses first. The bound can miss a reserve that the finished design has")
    volume_m3: float | None = Field(description="Winding volume of all coils")
    supply_power_W: float | None = Field(description="Worst-case power of the hold in the warm copper")
    continuous_current_A: float | None = Field(description="Current the coils are wound for")
    n_positions: int
    n_held: int
    worst_peak_A: float | None


class GuidedProgress(WireModel):
    mode: GuidedMode = Field(description="What the job does, as in its result")
    phase: int = Field(description="Part of the job that is running, from 1")
    phases: int
    phase_key: GuidedPhase = Field(
        description="layout: the search of the places; size: the search of the coil sizes; joint: both as one "
                    "search; score: the hold maps of the designs found")
    phase_fraction: float = Field(description="Share of this part that is done, 0 to 1")
    stage: SearchStage
    fraction: float = Field(description="Share of the whole job that is done, 0 to 1")
    evaluations: int = Field(description="Designs scored so far")
    island: int
    islands: int
    generation: int
    generations: int
    best: GuidedEstimate | None = Field(description="The best design so far")
    best_scene: Scene | None = Field(description="That design as a scene")


class GuidedDesign(WireModel):
    """One design, or the scene it is compared with: the figures it is ranked and judged on."""

    scene: Scene
    scorecard: Scorecard = Field(
        description="Of the hold map of `scene` within `limits` on the request's lattice: what "
                    "`/api/compute/hold-map` returns for it with the same settings")
    fine: Scorecard | None
    limits: HoldLimits = Field(
        description="The current limits the design is wound for and held within: the continuous current of "
                    "the drivers as `max_current_A`, their largest as `peak_current_A`")
    meets: GuidedMeets = Field(
        description="What it is ranked on first: all: holds at every position, with the reserve, within the "
                    "watt budget, and at every position of the finer lattice if `fine_counts` asked for the "
                    "check; reserve_short: without the reserve somewhere; over_budget: holds everywhere but "
                    "takes more than the budget; check_short: holds at every position of the request's "
                    "lattice and not at every position of the finer one; not_covered: does not hold "
                    "everywhere on the request's lattice")
    volume_m3: float = Field(description="Winding volume of all coils: what it is ranked on next")
    copper_mass_kg: float
    supply_power_W: float | None = Field(
        description="Worst-case power of the hold over the lattice, in the warm copper; null: holds nowhere")
    within_budget: bool | None = Field(description="Null: no budget was given")
    hold_current_A: float | None = Field(description="Largest current a coil carries in a hold of the lattice")
    peak_voltage_V: float = Field(
        description="Steady voltage a channel must give: across the coil that needs most, at its heat limit, "
                    "at the largest current")
    winding: WindingReport = Field(description="The winding spec of its coils and what they ask of the drivers")


class GuidedLayout(GuidedDesign):
    clearance: LayoutClearance
    beats_reference: bool | None = Field(
        description="True if it ranks before the reference: on what it meets, then on volume")


class GuidedReference(GuidedDesign):
    name: str


class GuidedResult(WireModel):
    """The designs found, best first, each scored like a scene."""

    mode: GuidedMode
    layouts: list[GuidedLayout]
    reference: GuidedReference | None = Field(
        description="The scene's own coils as they are wound, held within the current limit given (5 A if "
                    "free); null: the scene has no coils")
    symmetry: Symmetry = Field(description="Of the layouts: the one searched with, or the one a kept layout has")
    shape_count: int = Field(description="Sizes a design has: 1 with identical coils")
    power_budget_W: float | None
    max_current_A: float | None
    max_voltage_V: float | None
    peak_ratio: float
    min_field_T: float
    heat: HeatModel
    reserve_requirement: float
    counts: tuple[int, int, int]
    fine_counts: tuple[int, int, int] | None
    reserve_stride: int
    reserve_count: int
    detect_jumps: bool
    evaluations: int
    elapsed_ms: float


class JobStatus(WireModel):
    """A job. `progress` and `result` are of the kind of the job: those of
    the layout search for "optimise", `guided_progress` and `guided_result`
    for "guided"; the two of the other kind are null."""

    id: str
    kind: Literal["optimise", "guided"]
    state: JobState = Field(
        description="queued: waiting for a job before it; running; done: the result is there; failed: `error` "
                    "says why; cancelled")
    progress: OptimiseProgress | None
    result: OptimiseResult | None
    guided_progress: GuidedProgress | None = None
    guided_result: GuidedResult | None = None
    error: str | None
    elapsed_ms: float
