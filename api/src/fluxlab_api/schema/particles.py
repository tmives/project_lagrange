"""Requests and results of the particle view: charged test particles moving
in the field of the coils. SI on the wire: charge in coulombs, mass in
kilograms, energy in joules. Electronvolts are a display unit of the UI."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fluxlab_api.schema.results import ArraySpec, AssumptionInfo, FieldCompute
from fluxlab_api.schema.scene import Finite, Scene, Vec3, WireModel

MAX_PARTICLES = 2000
#: Frames stored per particle, at most.
MAX_PARTICLE_FRAMES = 2048
#: Particles times frames, at most: bounds the size of a response (12 MB of positions).
MAX_PARTICLE_VERTICES = 1_000_000
MIN_LATTICE_CELLS = 4
MAX_LATTICE_CELLS = 64


class Particle(WireModel):
    """One kind of test particle. All particles of a request are alike."""

    charge_C: Finite = Field(description="Signed charge; must not be zero")
    mass_kg: Annotated[Finite, Field(gt=0)] = Field(description="Rest mass")
    kinetic_energy_J: Annotated[Finite, Field(gt=0)] = Field(
        description="Kinetic energy, constant along the path because B does no work")


class ParticleRegion(WireModel):
    """Axis-aligned box in the world frame in which particles are followed."""

    lower_m: Vec3
    upper_m: Vec3


class RegionStarts(WireModel):
    """Start points uniformly at random through the region."""

    kind: Literal["region"]


class PlaneStarts(WireModel):
    """Start points uniformly at random on a rectangle: centred on `origin_m`,
    spanning +-half extents along the perpendicular directions `u` and `v`.
    Points of the rectangle outside the region are not used."""

    kind: Literal["plane"]
    origin_m: Vec3
    u: Vec3 = Field(description="First in-plane direction (dimensionless)")
    v: Vec3 = Field(description="Second in-plane direction (dimensionless)")
    half_extent_u_m: Annotated[Finite, Field(gt=0)]
    half_extent_v_m: Annotated[Finite, Field(gt=0)]


class PointStarts(WireModel):
    """Every particle starts at the same point, like a small isotropic source."""

    kind: Literal["point"]
    point_m: Vec3


ParticleStarts = Annotated[RegionStarts | PlaneStarts | PointStarts, Field(discriminator="kind")]


class ParticlesRequest(WireModel):
    """Release particles and follow them under the magnetic force q v x B."""

    scene: Scene
    particle: Particle
    starts: ParticleStarts
    count: Annotated[int, Field(ge=1, le=MAX_PARTICLES)] = Field(description="Particles to release")
    path_length_m: Annotated[Finite, Field(gt=0)] = Field(
        description="Path length after which a particle that is still moving is no longer followed")
    region: ParticleRegion | None = Field(
        default=None, description="Box in which particles are followed; null means the workspace")
    lattice_cells: Annotated[int, Field(ge=MIN_LATTICE_CELLS, le=MAX_LATTICE_CELLS)] = Field(
        default=32, description="Cells along the longest side of the region of the lattice the field is "
                                "interpolated on")
    random_seed: Annotated[int, Field(ge=0, le=2**32 - 1)] = Field(
        default=0, description="Seed of the start positions and directions; the same seed repeats a run")
    coil_ids: list[str] | None = Field(
        default=None, description="Restrict the field to these coils (per-coil view); null means all enabled coils. "
                                  "Every coil's winding stops particles either way")


ParticleEndName = Literal["box", "winding", "path_limit"]
StartRejectionName = Literal["outside_region", "inside_winding"]


class ParticleLattice(WireModel):
    cells: tuple[int, int, int] = Field(description="Cells along X, Y and Z")
    pitch_m: float = Field(description="Largest distance between neighbouring nodes")


class ParticleFieldStats(WireModel):
    B_mag_min_T: float | None = Field(
        description="Smallest |B| at the lattice nodes outside the windings; null if there are none")
    B_mag_max_T: float | None
    interpolation_error_T: float = Field(
        description="Largest difference found between the interpolated field and the field itself")
    n_checked: int = Field(description="Points at which that difference was measured; 0 if none could be")


class ParticlesHeader(WireModel):
    """JSON header of a binary particle frame (see `fluxlab_api.encoding`).

    Per vertex, all particles back to back: `points_m` float32 [n, 3] and
    `mask` uint8 [n] with bit 1 = reduced accuracy (bit 0, inside winding, is
    never set: no vertex lies inside a winding).

    Per particle: `particle_offsets` uint32 [n_particles + 1], particle k
    being vertices particle_offsets[k] to particle_offsets[k + 1] - 1 in the
    order it passes them, and `particle_end` uint8 [n_particles], why it
    stopped, as an index into `end_names`.

    Consecutive vertices of a particle are `step_m` apart along its path and
    `frame_interval_s` apart in time (the last vertex of a particle that left
    the region or reached a winding is closer). All particles have the same
    speed, so vertex f of every particle is the same instant.

    Positions follow from an interpolated copy of the field, not from the
    quadrature behind probes, slices and arrows; `stats` says how far apart
    the two were found to be.
    """

    kind: Literal["particles"]
    units: Literal["m"]
    particle: Particle
    speed_m_per_s: float = Field(description="Speed of every particle, constant along its path")
    rigidity_T_m: float = Field(description="Momentum over |charge|: gyroradius times field strength")
    gyroradius_min_m: float | None = Field(
        description="Gyroradius where the field is strongest, for motion across the field; null without a field")
    gyroperiod_min_s: float | None = Field(description="Time of one gyration where the field is strongest")
    region: ParticleRegion
    starts: ParticleStarts
    random_seed: int
    lattice: ParticleLattice
    step_m: float = Field(description="Path length between consecutive vertices of a particle")
    frame_interval_s: float = Field(description="Time between consecutive vertices of a particle")
    substeps: int = Field(description="Integration steps per stored vertex")
    path_length_m: float = Field(
        description="Path length after which particles were no longer followed; below the request if it "
                    "would have taken more vertices than a response may carry")
    path_length_requested_m: float
    n_requested: int
    n_particles: int = Field(description="Particles released; below `n_requested` if start points were scarce")
    n_vertices: int
    n_reduced_accuracy: int = Field(description="Vertices flagged as reduced accuracy")
    starts_rejected: dict[StartRejectionName, int] = Field(
        description="Candidate start points that were discarded and drawn again, by reason")
    end_names: list[ParticleEndName] = Field(description="Meaning of the values in `particle_end`")
    end_counts: dict[ParticleEndName, int] = Field(description="Particles by why they stopped")
    active_coil_ids: list[str] = Field(description="Coils summed into the field; empty means no active sources")
    stats: ParticleFieldStats
    compute: FieldCompute
    arrays: list[ArraySpec]


class SpeciesInfo(WireModel):
    id: str
    name: str
    charge_C: float
    mass_kg: float


class ParticleModelInfo(WireModel):
    """What the particle view assumes, and the particles the engine knows by name."""

    assumptions: list[AssumptionInfo]
    result_statement: str
    species: list[SpeciesInfo]
    default_lattice_cells: int
    max_particles: int
