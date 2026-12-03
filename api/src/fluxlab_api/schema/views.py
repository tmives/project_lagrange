"""Requests for computed views. Each carries the scene it applies to, so the
server keeps no session state."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from fluxlab_api.schema.scene import Finite, Positive, Scene, Vec3, WireModel

MAX_RESOLUTION = 512
MAX_PROBE_POINTS = 1000
MAX_ARROWS_PER_AXIS = 64
MAX_ARROWS = 32768
MAX_FIELD_LINES = 512
MAX_MAP_NODES_PER_AXIS = 33
MAX_MAP_NODES = 1100


class Plane(WireModel):
    """Rectangular slice: centred on `origin_m`, spanning +-half extents along
    the unit vectors `u` and `v` (perpendicular), sampled at cell centres."""

    origin_m: Vec3
    u: Vec3 = Field(description="In-plane direction of image columns (dimensionless)")
    v: Vec3 = Field(description="In-plane direction of image rows (dimensionless)")
    half_extent_u_m: Annotated[Finite, Field(gt=0)]
    half_extent_v_m: Annotated[Finite, Field(gt=0)]
    resolution_u: Annotated[int, Field(ge=2, le=MAX_RESOLUTION)]
    resolution_v: Annotated[int, Field(ge=2, le=MAX_RESOLUTION)]


class SliceRequest(WireModel):
    scene: Scene
    plane: Plane
    coil_ids: list[str] | None = Field(
        default=None, description="Restrict the field to these coils (per-coil view); null means all enabled coils")


ArrowCount = Annotated[int, Field(ge=1, le=MAX_ARROWS_PER_AXIS)]


class Box(WireModel):
    """Axis-aligned box in the world frame, divided into equal cells and
    sampled at the cell centres."""

    lower_m: Vec3
    upper_m: Vec3
    counts: tuple[ArrowCount, ArrowCount, ArrowCount] = Field(description="Samples along X, Y and Z")


class ArrowsRequest(WireModel):
    """Field vectors on a lattice: either a plane (as for a slice) or a box."""

    scene: Scene
    plane: Plane | None = Field(default=None, description="Sample a planar grid; exclusive with `box`")
    box: Box | None = Field(default=None, description="Sample a 3D lattice; exclusive with `plane`")
    coil_ids: list[str] | None = Field(
        default=None, description="Restrict the field to these coils (per-coil view); null means all enabled coils")

    @model_validator(mode="after")
    def _one_bounded_lattice(self) -> ArrowsRequest:
        if self.plane is not None and self.box is None:
            n = self.plane.resolution_u * self.plane.resolution_v
        elif self.box is not None and self.plane is None:
            n = self.box.counts[0] * self.box.counts[1] * self.box.counts[2]
        else:
            raise ValueError("give exactly one of `plane` and `box`")
        if n > MAX_ARROWS:
            raise ValueError(f"{n} samples requested; an arrow grid has at most {MAX_ARROWS}")
        return self


class ForceArrowsRequest(ArrowsRequest):
    """Force on the scene's ball, with its centre at each point of a lattice."""

    quantity: Literal["net", "magnetic"] = Field(
        default="net", description="net: magnetic force plus weight; magnetic: the coils' force alone")


class BoreSeeds(WireModel):
    """Seeds spread evenly over the bore mid-planes of the contributing coils:
    the flux each coil links, whatever the arrangement."""

    kind: Literal["coil_bores"]
    count: Annotated[int, Field(ge=1, le=MAX_FIELD_LINES)] = Field(
        description="Total number of seeds, shared equally between the coils")


class PlaneSeeds(WireModel):
    """One seed at each cell centre of a planar grid."""

    kind: Literal["plane"]
    plane: Plane


class BoxSeeds(WireModel):
    """One seed at each cell centre of a box lattice."""

    kind: Literal["box"]
    box: Box


class PointSeeds(WireModel):
    kind: Literal["points"]
    points_m: Annotated[list[Vec3], Field(min_length=1, max_length=MAX_FIELD_LINES)]


Seeds = Annotated[BoreSeeds | PlaneSeeds | BoxSeeds | PointSeeds, Field(discriminator="kind")]


class Bounds(WireModel):
    """Axis-aligned box in the world frame."""

    lower_m: Vec3
    upper_m: Vec3


class FieldLinesRequest(WireModel):
    """Field lines through a set of seed points, each followed both ways."""

    scene: Scene
    seeds: Seeds
    bounds_m: Bounds | None = Field(
        default=None,
        description="Box in which lines are followed; null picks a cube around the workspace and every coil")
    coil_ids: list[str] | None = Field(
        default=None, description="Restrict the field to these coils (per-coil view); null means all enabled coils")

    @model_validator(mode="after")
    def _bounded_seed_count(self) -> FieldLinesRequest:
        seeds = self.seeds
        if isinstance(seeds, PlaneSeeds):
            n = seeds.plane.resolution_u * seeds.plane.resolution_v
        elif isinstance(seeds, BoxSeeds):
            n = seeds.box.counts[0] * seeds.box.counts[1] * seeds.box.counts[2]
        else:
            return self
        if n > MAX_FIELD_LINES:
            raise ValueError(f"{n} seeds requested; a request traces at most {MAX_FIELD_LINES} lines")
        return self


class ProbeRequest(WireModel):
    scene: Scene
    points_m: Annotated[list[Vec3], Field(min_length=1, max_length=MAX_PROBE_POINTS)]


class AxisProfileRequest(WireModel):
    scene: Scene
    coil_id: str
    half_length_m: Annotated[Finite, Field(gt=0)] | None = Field(
        default=None, description="Half length of the sampled segment; null picks 4x the coil's largest dimension")
    samples: Annotated[int, Field(ge=2, le=2001)] = 201


class DriveModeRequest(WireModel):
    scene: Scene
    mode: Literal["gradient", "uniform_x", "uniform_y", "uniform_z"]


class HoldLimits(WireModel):
    """What a hold must respect besides the force balance."""

    max_current_A: Positive = Field(default=5.0, description="Largest command current per coil, either sign")
    min_field_T: Positive = Field(default=5e-4, description="Smallest |B| at the ball")


class HoldRequest(WireModel):
    """Solve for the currents that hold the scene's ball where it is.

    The scene's enabled coils are used, with their polarity; their present
    currents do not affect the result except through `near_scene_currents`.
    """

    scene: Scene
    limits: HoldLimits = Field(default_factory=HoldLimits)
    reserve: bool = Field(default=True, description="Also evaluate the force reserve (the slowest part)")
    near_scene_currents: bool = Field(
        default=False,
        description="A ball that is free to turn has two mirror solutions (all currents reversed, the ball "
                    "turned over). true: return the one closer to the scene's present currents, so that a hold "
                    "following a moving ball does not flip. false: the one with the ball's north pole up")


class CopperRequest(WireModel):
    scene: Scene


MapCount = Annotated[int, Field(ge=1, le=MAX_MAP_NODES_PER_AXIS)]
SliceCount = Annotated[int, Field(ge=2, le=MAX_MAP_NODES_PER_AXIS)]


class RegionSlice(WireModel):
    """Nodes on the cut of the ball-centre region by a plane normal to a world axis."""

    kind: Literal["slice"]
    normal: Literal["x", "y", "z"]
    offset_m: Finite = Field(description="World coordinate of the plane along its normal")
    counts: tuple[SliceCount, SliceCount] = Field(
        description="Nodes along the two in-plane axes, in the order X, Y, Z with the normal left out")


class RegionVolume(WireModel):
    """Nodes throughout the ball-centre region."""

    kind: Literal["volume"]
    counts: tuple[MapCount, MapCount, MapCount] = Field(description="Nodes along X, Y and Z")


MapLattice = Annotated[RegionSlice | RegionVolume, Field(discriminator="kind")]


class HoldMapRequest(WireModel):
    """Solve the hold with the ball's centre at every node of a lattice in the ball-centre region.

    The nodes include the faces of the region. The scene's enabled coils are
    used, with their polarity; their currents and the ball's position are not.
    """

    scene: Scene
    limits: HoldLimits = Field(default_factory=HoldLimits)
    lattice: MapLattice
    reserve: bool = Field(default=False, description="Also evaluate the force reserve (the slowest part)")
    reserve_count: Literal[6, 14, 26] = Field(
        default=6, description="Directions the reserve is evaluated on: the axes, plus the corner diagonals, "
                               "plus the edge diagonals")
    reserve_stride: Annotated[int, Field(ge=1, le=MAX_MAP_NODES_PER_AXIS)] = Field(
        default=1, description="Evaluate the reserve at every n-th node along each axis, counted from the first")
    reserve_requirement: Positive = Field(
        default=0.5, description="Reserve a hold must have in every direction, as a multiple of the ball's weight")
    detect_jumps: bool = Field(
        default=True, description="Flag neighbouring nodes between which the best hold changes solution branch")

    @model_validator(mode="after")
    def _bounded_node_count(self) -> HoldMapRequest:
        n = 1
        for count in self.lattice.counts:
            n *= count
        if n > MAX_MAP_NODES:
            raise ValueError(f"{n} nodes requested; a map has at most {MAX_MAP_NODES}")
        return self


class RegionsRequest(WireModel):
    scene: Scene
