"""Jobs: work that takes minutes, started with one request and followed with others.

The only job so far is the layout search (`OptimiseRequest`).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from fluxlab_api.schema.results import Scorecard, WindingReport
from fluxlab_api.schema.scene import Finite, Scene, WireModel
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
    A coil may surround it: the passage may run through a bore."""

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


class JobStatus(WireModel):
    id: str
    kind: Literal["optimise"]
    state: JobState = Field(
        description="queued: waiting for a job before it; running; done: `result` is there; failed: `error` says "
                    "why; cancelled")
    progress: OptimiseProgress | None
    result: OptimiseResult | None
    error: str | None
    elapsed_ms: float
