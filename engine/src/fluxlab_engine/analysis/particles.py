"""Charged test particles in the magnetic field of the coils.

A view, like arrows: it shows what the field does to a moving charge. It is
not a plasma or beam model. Each particle feels the magnetic part of the
Lorentz force and nothing else,

    dp/dt = q v x B,

with no electric field, no gravity, no collisions and no force between
particles. That force does no work, so the speed never changes and the path
is a property of the field and of one number, the magnetic rigidity p/|q|
[T m]. Writing u for the unit tangent and s for the arc length,

    dx/ds = u,      du/ds = (q/p) u x B.

The path is integrated in this form; time enters only as t = s / v. Because
p is the relativistic momentum, the same equations hold at any energy.

Where the particle goes is limited by matter: it is followed inside a box and
stops where it leaves the box or reaches a winding.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
from scipy import constants

from fluxlab_engine.analysis.basis import BasisCache
from fluxlab_engine.analysis.lattice import FieldLattice, LatticeCheck, lattice_cells
from fluxlab_engine.assumptions import Assumption
from fluxlab_engine.model.coil import CircularCoil

SPEED_OF_LIGHT = constants.c
ELEMENTARY_CHARGE = constants.e

#: Why a particle stopped, as stored in `Trajectories.end`.
END_BOX, END_WINDING, END_PATH = 0, 1, 2
END_NAMES = ("box", "winding", "path_limit")

#: Gyration angle [rad] between two stored frames where the field is strongest,
#: so that a drawn orbit has at least 16 corners.
MAX_TURN_PER_FRAME = 0.4
#: Gyration angle [rad] per integration step where the field is strongest.
MAX_TURN_PER_STEP = 0.15

#: Lattice cells along the longest side of the box, unless asked otherwise.
DEFAULT_LATTICE_CELLS = 32

Field = Callable[[np.ndarray], np.ndarray]

#: What the particle view assumes on top of the field model (A1-A5), as data
#: for any presentation layer, like `fluxlab_engine.assumptions`.
ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("P1", "Test particles: each particle moves in the field of the coils alone. Particles do not act "
                     "on each other or on the field, do not collide and do not radiate.",
               "Dense beams and plasmas, where the charge and current of the particles matter."),
    Assumption("P2", "The only force is the magnetic part of the Lorentz force, F = q v × B. There is no electric "
                     "field and no gravity, so a particle keeps its speed and kinetic energy.",
               "Electrodes or charged surfaces nearby; currents that change in time (induced electric field); "
               "particles slow or heavy enough for gravity to matter."),
    Assumption("P3", "Vacuum bounded by matter: a particle is followed inside the workspace and removed where it "
                     "leaves it or reaches a winding, energised or not.",
               "Gas in the way (scattering); walls and fixtures that are not in the scene."),
    Assumption("P4", "Along a path the field is interpolated between the nodes of a lattice spanning the "
                     f"workspace ({DEFAULT_LATTICE_CELLS} cells along its longest side). That positions a drawing; "
                     "it does not meet the accuracy target of displayed values. The legend states how far the "
                     "interpolated field is from the field itself.",
               "Paths that pass close to a winding (marked as reduced accuracy), and long paths through a "
               "field null, where motion is chaotic and the smallest difference in the field changes where a "
               "particle goes next: read both as qualitative."),
    Assumption("P5", "Particles start at the chosen points with directions spread evenly over the sphere, all "
                     "with the same kinetic energy. Momentum is relativistic, so any energy is valid.",
               "A real source, which has a direction and a spread of energies."),
)

RESULT_STATEMENT = (
    "A drawn particle is a test charge moving under the magnetic force of the configured coils alone. Its path "
    "is a picture of what the field does to a moving charge, not a prediction for a beam or a plasma, and it is "
    "less accurate than a displayed field value. Playback is slowed by many orders of magnitude; the legend "
    "states the time scale."
)


@dataclass(frozen=True)
class Species:
    """A kind of particle: charge [C] and rest mass [kg]."""

    id: str
    name: str
    charge: float
    mass: float


SPECIES: tuple[Species, ...] = (
    Species("electron", "Electron", -constants.e, constants.m_e),
    Species("positron", "Positron", constants.e, constants.m_e),
    Species("proton", "Proton", constants.e, constants.m_p),
)


@dataclass(frozen=True)
class ChargedParticle:
    """Charge [C], rest mass [kg] and kinetic energy [J] of a test particle.

    The kinetic energy is constant along the path, because a magnetic field
    does no work.
    """

    charge: float
    mass: float
    kinetic_energy: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(v) for v in (self.charge, self.mass, self.kinetic_energy)):
            raise ValueError("particle charge, mass and kinetic energy must be finite")
        if self.charge == 0:
            raise ValueError("particle charge must not be zero: a neutral particle does not feel B")
        if self.mass <= 0:
            raise ValueError("particle mass must be > 0")
        if self.kinetic_energy <= 0:
            raise ValueError("particle kinetic energy must be > 0")

    @property
    def rest_energy(self) -> float:
        return self.mass * SPEED_OF_LIGHT**2

    @property
    def gamma(self) -> float:
        """Lorentz factor."""
        return 1.0 + self.kinetic_energy / self.rest_energy

    @property
    def momentum(self) -> float:
        """Relativistic momentum [kg m/s]."""
        t = self.kinetic_energy
        return math.sqrt(t * (t + 2.0 * self.rest_energy)) / SPEED_OF_LIGHT

    @property
    def speed(self) -> float:
        """[m/s]; never above the speed of light."""
        return self.momentum * SPEED_OF_LIGHT**2 / (self.kinetic_energy + self.rest_energy)

    @property
    def rigidity(self) -> float:
        """Magnetic rigidity p/|q| [T m]: gyroradius times field strength for
        motion perpendicular to B."""
        return self.momentum / abs(self.charge)

    @property
    def curvature(self) -> float:
        """q/p [1/(T m)], signed: du/ds = curvature * u x B."""
        return self.charge / self.momentum

    def gyroradius(self, field_strength: float) -> float:
        """Radius [m] of the orbit of a particle moving perpendicular to a uniform field [T]."""
        return self.rigidity / field_strength if field_strength > 0 else math.inf

    def gyroperiod(self, field_strength: float) -> float:
        """Time [s] of one gyration in a uniform field [T]."""
        if field_strength <= 0:
            return math.inf
        return 2.0 * math.pi * self.gamma * self.mass / (abs(self.charge) * field_strength)


class Windings:
    """The winding volumes of coils, as matter a particle cannot enter.

    Unlike the validity masks of field values, this covers every coil it is
    given, energised or not: copper stops a particle whether or not it
    carries a current. A winding without volume (a filament, or a sheet of
    zero thickness) stops nothing.
    """

    def __init__(self, coils: Sequence[CircularCoil]) -> None:
        self._coils = tuple(coils)
        self._position = [c.pose.position for c in self._coils]
        # R maps local to world, so (world - position) @ R is R^T applied: local coordinates.
        self._rotation = [c.pose.rotation.as_matrix() for c in self._coils]
        sizes = [s for c in self._coils for s in (c.outer_radius - c.inner_radius, c.length) if s > 0]
        #: Smallest non-zero winding dimension [m]; infinite if there is no solid winding.
        self.thinnest = min(sizes, default=math.inf)

    def __len__(self) -> int:
        return len(self._coils)

    def near(self, lower, upper) -> Windings:
        """The windings whose bounding boxes reach into the box `lower`..`upper`."""
        lo, hi = np.asarray(lower, dtype=float), np.asarray(upper, dtype=float)
        keep = []
        for coil in self._coils:
            # Half-size, along each world axis, of the cylinder that encloses the winding.
            axis = np.clip(np.abs(coil.axis), 0.0, 1.0)
            half = 0.5 * coil.length * axis + coil.outer_radius * np.sqrt(1.0 - axis**2)
            centre = coil.pose.position
            if np.all(centre + half >= lo) and np.all(centre - half <= hi):
                keep.append(coil)
        return Windings(keep)

    def inside(self, points) -> np.ndarray:
        """True where `points` (n, 3) lie in a winding (its surface included)."""
        pts = np.asarray(points, dtype=float).reshape(-1, 3)
        hit = np.zeros(len(pts), dtype=bool)
        for coil, position, rotation in zip(self._coils, self._position, self._rotation, strict=True):
            local = (pts - position) @ rotation
            rho = np.hypot(local[:, 0], local[:, 1])
            hit |= ((rho >= coil.inner_radius) & (rho <= coil.outer_radius)
                    & (np.abs(local[:, 2]) <= coil.length / 2))
        return hit


@dataclass(frozen=True, eq=False)
class Trajectories:
    """Paths of particles, sampled at equal steps of arc length.

    Frame f of every particle lies `f * step` metres along its path. Because
    all particles of a run have the same speed, frame f is also the same
    instant for all of them.
    """

    points: np.ndarray  # (n, n_frames, 3) [m]; frames past a particle's last repeat its last point
    frame_count: np.ndarray  # (n,) valid frames per particle, >= 1
    end: np.ndarray  # (n,) uint8: END_BOX, END_WINDING or END_PATH
    direction: np.ndarray  # (n, 3) unit tangent after each particle's last step
    step: float  # arc length between frames [m]

    @property
    def n_particles(self) -> int:
        return self.points.shape[0]

    @property
    def n_frames(self) -> int:
        return self.points.shape[1]

    @property
    def valid(self) -> np.ndarray:
        """(n, n_frames) bool: frames on the particle's path."""
        return np.arange(self.n_frames)[None, :] < self.frame_count[:, None]


def _rotate(u: np.ndarray, b: np.ndarray, turn_per_tesla: float) -> np.ndarray:
    """Rotate unit vectors `u` about `b` by the gyration over one step.

    Exact for a uniform field, whatever the step: du/ds = k u x B turns u
    about B by -k |B| per metre. Preserves |u| to rounding.
    """
    strength = np.sqrt(np.einsum("ij,ij->i", b, b))
    with np.errstate(invalid="ignore", divide="ignore"):
        axis = np.where(strength[:, None] > 0, b / strength[:, None], 0.0)
    angle = -turn_per_tesla * strength
    cos = np.cos(angle)[:, None]
    sin = np.sin(angle)[:, None]
    along = np.einsum("ij,ij->i", axis, u)[:, None]
    cross = np.empty_like(u)
    cross[:, 0] = axis[:, 1] * u[:, 2] - axis[:, 2] * u[:, 1]
    cross[:, 1] = axis[:, 2] * u[:, 0] - axis[:, 0] * u[:, 2]
    cross[:, 2] = axis[:, 0] * u[:, 1] - axis[:, 1] * u[:, 0]
    return u * cos + cross * sin + axis * (along * (1.0 - cos))


def trace(field: Field, starts, directions, curvature: float, step: float, n_frames: int, lower, upper,
          substeps: int = 1, windings: Windings | None = None) -> Trajectories:
    """Follow particles from `starts` (n, 3), initially moving along `directions` (n, 3).

    `field(points)` returns B [T] at points (n, 3). `curvature` is q/p
    [1/(T m)]. A frame is stored every `step` metres of path, each made of
    `substeps` integration steps: drift half a step, turn about the field at
    the midpoint, drift the other half. The scheme is second order, time
    reversible, and keeps the speed exactly.

    A particle stops where it leaves the box `lower`..`upper` (its last point
    is on the face it crossed), where it reaches one of `windings` (its last
    point is just outside the copper), or after `n_frames` frames. A start
    outside the box or inside a winding gives a path of one frame.
    """
    x = np.array(starts, dtype=float).reshape(-1, 3)
    u = np.array(directions, dtype=float).reshape(-1, 3)
    if x.shape != u.shape:
        raise ValueError("starts and directions must have the same shape")
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(u))):
        raise ValueError("starts and directions must be finite")
    norm = np.linalg.norm(u, axis=1, keepdims=True)
    if np.any(norm == 0):
        raise ValueError("directions must be non-zero")
    u /= norm
    if not (math.isfinite(step) and step > 0) or n_frames < 1 or substeps < 1:
        raise ValueError("step must be > 0, with at least one frame and one substep")
    lo = np.asarray(lower, dtype=float).reshape(3)
    hi = np.asarray(upper, dtype=float).reshape(3)

    n = len(x)
    points = np.empty((n, n_frames, 3))
    points[:, 0] = x
    frame_count = np.ones(n, dtype=np.intp)
    end = np.full(n, END_PATH, dtype=np.uint8)
    solid = windings if windings is not None and len(windings) > 0 else None

    outside = np.any((x < lo) | (x > hi), axis=1)
    end[outside] = END_BOX
    alive = ~outside
    if solid is not None:
        buried = solid.inside(x) & alive
        end[buried] = END_WINDING
        alive &= ~buried

    h = step / substeps
    turn_per_tesla = curvature * h
    checks = min(8, max(1, math.ceil(2.0 * step / solid.thinnest))) if solid is not None else 0
    for frame in range(1, n_frames):
        index = np.flatnonzero(alive)
        if index.size == 0:
            break
        previous = x[index]
        xa, ua = previous, u[index]
        for _ in range(substeps):
            middle = xa + (0.5 * h) * ua
            ua = _rotate(ua, field(middle), turn_per_tesla)
            xa = middle + (0.5 * h) * ua

        stopped = np.zeros(index.size, dtype=bool)
        left = np.any((xa < lo) | (xa > hi), axis=1)
        if left.any():
            # Cut the chord where it first crosses a face.
            a, b = previous[left], xa[left]
            d = b - a
            with np.errstate(divide="ignore", invalid="ignore"):
                t = np.where(d > 0, (hi - a) / d, np.where(d < 0, (lo - a) / d, np.inf))
            cut = np.clip(t.min(axis=1), 0.0, 1.0)[:, None]
            xa[left] = np.clip(a + cut * d, lo, hi)
            end[index[left]] = END_BOX
            stopped |= left
        if solid is not None:
            # Look along the chord, so that a step longer than a thin winding cannot jump it.
            a = previous.copy()
            b = xa.copy()
            hit = np.zeros(index.size, dtype=bool)
            for k in range(1, checks + 1):
                p = previous + (k / checks) * (xa - previous)
                first = solid.inside(p) & ~hit
                b[first] = p[first]
                hit |= first
                a[~hit] = p[~hit]
            if hit.any():
                # Bisect for the last point outside the copper.
                a, b = a[hit], b[hit]
                for _ in range(24):
                    mid = 0.5 * (a + b)
                    inside = solid.inside(mid)[:, None]
                    a, b = np.where(inside, a, mid), np.where(inside, mid, b)
                xa[hit] = a
                end[index[hit]] = END_WINDING
                stopped |= hit

        x[index] = xa
        u[index] = ua
        points[index, frame] = xa
        frame_count[index] = frame + 1
        alive[index[stopped]] = False

    last = points[np.arange(n), frame_count - 1]
    hold = np.arange(n_frames)[None, :] >= frame_count[:, None]
    points[hold] = np.broadcast_to(last[:, None, :], points.shape)[hold]
    return Trajectories(points, frame_count, end, u, float(step))


def isotropic_directions(count: int, rng: np.random.Generator) -> np.ndarray:
    """Unit vectors (count, 3) uniformly distributed over the sphere."""
    v = rng.normal(size=(count, 3))
    norm = np.linalg.norm(v, axis=1, keepdims=True)
    # A zero-length draw has probability zero; keep the result finite anyway.
    return np.where(norm > 0, v / np.where(norm > 0, norm, 1.0), [0.0, 0.0, 1.0])


@dataclass(frozen=True, eq=False)
class BoxSampler:
    """Points uniformly at random in an axis-aligned box."""

    lower: np.ndarray
    upper: np.ndarray
    varied = True

    def __call__(self, count: int, rng: np.random.Generator) -> np.ndarray:
        return rng.uniform(np.asarray(self.lower, dtype=float).reshape(3),
                           np.asarray(self.upper, dtype=float).reshape(3), size=(count, 3))


@dataclass(frozen=True, eq=False)
class PlaneSampler:
    """Points uniformly at random on a rectangle centred on `origin`, spanning
    +-half extents along the perpendicular directions `u` and `v`."""

    origin: np.ndarray
    u: np.ndarray
    v: np.ndarray
    half_extent_u: float
    half_extent_v: float
    varied = True

    def __post_init__(self) -> None:
        o = np.asarray(self.origin, dtype=float).reshape(3)
        u = np.asarray(self.u, dtype=float).reshape(3)
        v = np.asarray(self.v, dtype=float).reshape(3)
        if not all(np.all(np.isfinite(a)) for a in (o, u, v)):
            raise ValueError("plane origin and axes must be finite")
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu == 0 or nv == 0:
            raise ValueError("plane axes u and v must be non-zero")
        u, v = u / nu, v / nv
        if abs(float(np.dot(u, v))) > 1e-9:
            raise ValueError("plane axes u and v must be perpendicular")
        if not (math.isfinite(self.half_extent_u) and math.isfinite(self.half_extent_v)
                and self.half_extent_u > 0 and self.half_extent_v > 0):
            raise ValueError("plane half-extents must be > 0")
        object.__setattr__(self, "origin", o)
        object.__setattr__(self, "u", u)
        object.__setattr__(self, "v", v)

    def __call__(self, count: int, rng: np.random.Generator) -> np.ndarray:
        a = rng.uniform(-self.half_extent_u, self.half_extent_u, size=(count, 1))
        b = rng.uniform(-self.half_extent_v, self.half_extent_v, size=(count, 1))
        return self.origin + a * self.u + b * self.v


@dataclass(frozen=True, eq=False)
class PointSampler:
    """Every particle starts at the same point."""

    point: np.ndarray
    varied = False

    def __call__(self, count: int, rng: np.random.Generator) -> np.ndarray:
        return np.tile(np.asarray(self.point, dtype=float).reshape(3), (count, 1))


Sampler = BoxSampler | PlaneSampler | PointSampler

#: Candidates drawn per particle asked for before a sampler is given up on.
MAX_DRAWS_PER_START = 200


@dataclass(frozen=True, eq=False)
class Starts:
    """Start points that lie in the box and outside every winding."""

    points: np.ndarray  # (n, 3)
    rejected_outside: int  # candidates discarded because they lay outside the box
    rejected_inside_winding: int  # candidates discarded because they lay in a winding


def draw_starts(sampler: Sampler, count: int, rng: np.random.Generator, lower, upper,
                windings: Windings | None = None) -> Starts:
    """Draw from `sampler` until `count` points are in the box and outside the windings.

    A sampler that rarely or never produces such a point is given up on after
    MAX_DRAWS_PER_START candidates per point asked for, and fewer points (or
    none) are returned; the rejection counts say why.
    """
    lo = np.asarray(lower, dtype=float).reshape(3)
    hi = np.asarray(upper, dtype=float).reshape(3)
    limit = MAX_DRAWS_PER_START * count if sampler.varied else count
    kept: list[np.ndarray] = []
    have = drawn = n_outside = n_inside = 0
    while have < count and drawn < limit:
        # Ask for what is missing, scaled up by the share accepted so far.
        need = count - have
        batch = need if have == 0 and drawn == 0 else math.ceil(1.25 * need * drawn / max(have, 1))
        batch = max(1, min(batch, limit - drawn))
        candidates = np.asarray(sampler(batch, rng), dtype=float).reshape(-1, 3)
        drawn += len(candidates)
        outside = np.any((candidates < lo) | (candidates > hi), axis=1)
        buried = np.zeros(len(candidates), dtype=bool)
        if windings is not None and len(windings) > 0:
            buried = windings.inside(candidates) & ~outside
        accepted = candidates[~outside & ~buried][:need]
        n_outside += int(outside.sum())
        n_inside += int(buried.sum())
        kept.append(accepted)
        have += len(accepted)
    points = np.concatenate(kept) if kept else np.empty((0, 3))
    return Starts(points, n_outside, n_inside)


@dataclass(frozen=True)
class StepPlan:
    step: float  # arc length between frames [m]
    substeps: int  # integration steps per frame
    n_frames: int  # frames per particle, the start included

    @property
    def path_length(self) -> float:
        """Longest path a particle is followed along [m]."""
        return self.step * (self.n_frames - 1)


def plan_steps(particle: ChargedParticle, strongest_field: float, pitch: float, path_length: float,
               max_frames: int) -> StepPlan:
    """Frame spacing and integration step for a field of at most `strongest_field` [T]
    known on a lattice of node spacing `pitch` [m].

    A frame is stored at least every node spacing, and often enough that the
    tightest orbit turns by no more than MAX_TURN_PER_FRAME between frames.
    If that takes more than `max_frames` frames, the path is cut short
    instead of being drawn more coarsely than it is.
    """
    if not (path_length > 0 and pitch > 0) or max_frames < 2:
        raise ValueError("path length and lattice pitch must be > 0, with room for at least two frames")
    tightest = particle.gyroradius(strongest_field)
    step = min(MAX_TURN_PER_FRAME * tightest, pitch, path_length)
    n_frames = min(max_frames, math.ceil(path_length / step - 1e-9) + 1)
    substeps = max(1, math.ceil(step / (MAX_TURN_PER_STEP * tightest) - 1e-9))
    return StepPlan(step, substeps, n_frames)


@dataclass(frozen=True, eq=False)
class ParticleRun:
    """Trajectories of one species through the field of a coil arrangement."""

    particle: ChargedParticle
    trajectories: Trajectories
    reduced_accuracy: np.ndarray  # (n, n_frames) bool: the field there is interpolated from doubtful nodes
    starts: Starts
    plan: StepPlan
    lattice: FieldLattice
    strongest_field: float  # largest |B| at lattice nodes outside the windings [T]
    weakest_field: float  # smallest such |B| [T]
    field_check: LatticeCheck  # how far the interpolated field is from the field itself

    @property
    def frame_interval(self) -> float:
        """Time between frames [s]."""
        return self.plan.step / self.particle.speed

    @property
    def has_free_nodes(self) -> bool:
        """False if every lattice node is inside a winding, so that no field strength is known."""
        return not bool(self.lattice.inside_winding.all())

    def end_counts(self) -> dict[str, int]:
        ends = self.trajectories.end
        return {name: int(np.count_nonzero(ends == code)) for code, name in enumerate(END_NAMES)}


def simulate(coils: Sequence[CircularCoil], particle: ChargedParticle, lower, upper, sampler: Sampler,
             count: int, path_length: float, *, seed: int = 0, cells_longest: int = DEFAULT_LATTICE_CELLS,
             max_frames: int = 2048, cache: BasisCache | None = None,
             include: Sequence[int] | None = None) -> ParticleRun:
    """Release `count` particles in the box `lower`..`upper` and follow them.

    Start points come from `sampler`; directions are isotropic. Both are
    drawn from a generator seeded with `seed`, so a run can be repeated. The
    field is that of the enabled coils (restricted to `include`), sampled on
    a lattice with `cells_longest` cells along the longest side of the box.
    Every coil's winding stops particles, enabled or not.
    """
    if count < 1:
        raise ValueError("at least one particle is needed")
    lattice = FieldLattice.sample(coils, lower, upper, lattice_cells(lower, upper, cells_longest), cache, include)
    windings = Windings(coils).near(lattice.lower, lattice.upper)

    magnitude = lattice.magnitude[~lattice.inside_winding]
    strongest = float(magnitude.max()) if magnitude.size else 0.0
    weakest = float(magnitude.min()) if magnitude.size else 0.0
    plan = plan_steps(particle, strongest, lattice.pitch, path_length, max_frames)

    rng = np.random.default_rng(seed)
    starts = draw_starts(sampler, count, rng, lattice.lower, lattice.upper, windings)
    directions = isotropic_directions(len(starts.points), rng)
    trajectories = trace(lattice, starts.points, directions, particle.curvature, plan.step, plan.n_frames,
                         lattice.lower, lattice.upper, plan.substeps, windings)
    reduced = lattice.unreliable(trajectories.points) & trajectories.valid
    check = lattice.check(coils, cache, include)
    return ParticleRun(particle, trajectories, reduced, starts, plan, lattice, strongest, weakest, check)
