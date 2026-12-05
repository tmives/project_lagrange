"""A coil layout as a vector of design variables (ADR 0005).

A search over layouts needs three things from the geometry: a vector of
numbers that describes a layout, a way to turn any such vector into coils,
and the assurance that those coils are allowed. `LayoutSpace` gives all
three for a workspace, a set of windings and a few choices.

Variables. A coil is described by where it is seen from the centre of the
workspace and how it is turned, not by its position:

- the direction from the workspace centre to the coil's centre (azimuth
  about the vertical, and the cosine of the angle from it);
- the tilt of its axis away from that direction (two angles; zero tilt is
  a coil that faces the centre, as every preset coil does);
- its standoff: the gap between its winding and the coil keep-out, a box
  around a box workspace and a sphere around a spherical one.

The coil's distance from the centre is not a variable. It follows: the coil
sits on its ray as close to the centre as its standoff and the access
openings allow. So every vector decodes to coils that are outside the
keep-out and clear of the openings, by construction, and a standoff of zero
is a coil that touches the keep-out, which is where the field at the ball
is strongest. The one rule that is left to the search is that windings do
not run into each other (`violation`).

Symmetry. With a symmetry, coils come in sets that the symmetry maps onto
each other, and one coil of each set carries the variables:

- "mirror": the plane x = centre. Coils come in pairs; with an odd count
  one coil lies in the plane, its axis in the plane.
- "mirror2": the planes x = centre and y = centre. Coils come in fours.
- "rot2", "rot3", "rot4": turns about the vertical through the centre.
  Coils come in rings of two, three or four.

With "mirror2" and the turns, `on_axis` coils (0, 1 or 2) sit on the
vertical through the centre instead, above the workspace and then below,
their axes along it. The six-coil cube is "rot4" with two coils on the
axis; the eight corner coils are "rot4" or "mirror2" with none.

Access openings. An opening is a square passage from one face of the
workspace outward, kept free of copper; from a spherical workspace it runs
outward along the axis of that face. A coil may surround it: the passage
may run through a bore.

The clearances to a box used while searching are sampled (to about 0.1 mm);
`decode` with `exact` and `check` use the engine's own measures
(`analysis.region`). The clearance to a sphere is exact in both.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.region import (
    KEEPOUT_TOLERANCE,
    _box_distance,
    keepout_region,
    solid_distance,
    winding_clearance_to,
    winding_gap,
)
from fluxlab_engine.model.coil import DEFAULT_FILL_FACTOR, CircularCoil
from fluxlab_engine.model.pose import Pose
from fluxlab_engine.model.scene import Workspace
from fluxlab_engine.model.volume import Box, Sphere, Volume

SYMMETRIES = ("none", "mirror", "mirror2", "rot2", "rot3", "rot4")
FACES = ("+x", "-x", "+y", "-y", "+z", "-z")

#: Default least gap [m] between two windings.
DEFAULT_MIN_GAP = 0.002
#: Default largest standoff [m] of a winding from the keep-out.
DEFAULT_MAX_STANDOFF = 0.06
#: Default largest tilt [rad] of a coil's axis away from the direction to the workspace centre.
DEFAULT_MAX_TILT = math.radians(60.0)

_REACH = 1.0  # length [m] of an access opening beyond the workspace
# The tilt angles are measured in a frame that turns with the coil's direction. No such frame is
# smooth over the whole sphere; this one breaks down along a direction no symmetric layout favours.
_REFERENCE = np.array([0.31, 0.53, 0.79]) / np.linalg.norm([0.31, 0.53, 0.79])
_RIM_ANGLES = np.arange(72) * (2 * np.pi / 72)
_PAIR_ANGLES = np.arange(48) * (2 * np.pi / 48)
_EDGE = np.linspace(0.0, 1.0, 17)
_FAST_STEPS = 18  # halvings of the search for a coil's distance: to about a micrometre
_EXACT_BRACKET = 5e-4  # [m] how far the exact place of a coil is looked for around the sampled one
_EXACT_STEPS = 16  # halvings of that bracket: to about 0.02 micrometre
_FULL_STEPS = 34
_SAME_PLACE = 1e-6  # [m] and [rad]: tolerance when coils are matched to their mirror images

_VARIABLES = {"free": 5, "plane": 3, "axis": 1}


@dataclass(frozen=True)
class Winding:
    """The winding of a coil without its place: what a layout search keeps fixed."""

    inner_radius: float = 0.030
    outer_radius: float = 0.050
    length: float = 0.030
    turns: int = 200
    fill_factor: float = DEFAULT_FILL_FACTOR
    current: float = 3.0  # command current [A] given to the coils of a decoded layout

    @classmethod
    def of(cls, coil: CircularCoil) -> Winding:
        return cls(coil.inner_radius, coil.outer_radius, coil.length, coil.turns, coil.fill_factor, coil.current)

    @property
    def reach(self) -> float:
        """Radius [m] of the smallest sphere about the coil's centre that holds the winding."""
        return math.hypot(self.outer_radius, self.length / 2)

    def coil(self, name: str, position, axis) -> CircularCoil:
        pose = Pose.from_axis(position, axis)
        # The pose a saved scene gives back, so that a layout is equal to its own round trip.
        pose = Pose.from_quat(pose.position, pose.quat_xyzw)
        return CircularCoil(name, pose, self.inner_radius, self.outer_radius, self.length, self.turns, self.current,
                            1, True, self.fill_factor)


@dataclass(frozen=True)
class Opening:
    """A square passage of side `width` [m] from the middle of one face of the workspace outward.

    The faces of a spherical workspace are those of the cube around it: the
    passage runs along that axis, from where its corners leave the sphere.
    """

    face: str
    width: float

    def __post_init__(self) -> None:
        if self.face not in FACES:
            raise ValueError(f"an opening is on one of the faces {', '.join(FACES)}")
        if not (math.isfinite(self.width) and self.width > 0):
            raise ValueError("the width of an opening must be > 0")

    def box(self, workspace: Workspace) -> Box:
        """The passage."""
        axis = "xyz".index(self.face[1])
        lower = workspace.center - self.width / 2
        upper = workspace.center + self.width / 2
        # Where the passage starts: at the face of a box, and in a sphere where its corners
        # meet the surface, so that nothing is left between the two.
        low, high = workspace.lower[axis], workspace.upper[axis]
        volume = workspace.volume
        if isinstance(volume, Sphere):
            start = math.sqrt(max(volume.radius**2 - self.width**2 / 2, 0.0))
            low, high = volume.center[axis] - start, volume.center[axis] + start
        if self.face[0] == "+":
            lower[axis], upper[axis] = high, workspace.upper[axis] + _REACH
        else:
            lower[axis], upper[axis] = workspace.lower[axis] - _REACH, low
        return Box(lower, upper)


@dataclass(frozen=True, eq=False)
class LayoutCheck:
    """A layout against the rules, by the engine's own measures."""

    keepout: np.ndarray  # (n,) [m] clearance of each winding to the keep-out; negative: inside
    openings: float  # [m] least clearance of a winding to an access opening; inf without openings
    gap: float  # [m] least gap between two windings; 0 if two intersect; inf with one coil
    min_gap: float  # [m] the gap asked for

    @property
    def ok(self) -> bool:
        """True if no winding is inside the keep-out or an opening and no two intersect."""
        return bool(np.all(self.keepout >= -KEEPOUT_TOLERANCE) and self.openings >= -KEEPOUT_TOLERANCE
                    and self.gap > 0)


@dataclass(frozen=True)
class _Orbit:
    kind: str  # "free", "plane" or "axis"
    first: int  # index of its first coil
    size: int
    start: int  # index of its first variable
    winding: Winding
    sign: float = 1.0  # axis coils: above (+1) or below (-1)


def _operations(symmetry: str) -> np.ndarray:
    """The symmetry's maps about the workspace centre, (g, 3, 3), the identity first."""
    if symmetry == "none":
        return np.eye(3)[None]
    if symmetry == "mirror":
        return np.array([np.eye(3), np.diag([-1.0, 1.0, 1.0])])
    if symmetry == "mirror2":
        return np.array([np.diag(d) for d in ([1.0, 1, 1], [-1.0, 1, 1], [-1.0, -1, 1], [1.0, -1, 1])])
    order = int(symmetry[3:])
    out = []
    for k in range(order):
        angle = 2 * math.pi * k / order
        c, s = math.cos(angle), math.sin(angle)
        out.append([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return np.array(out)


def _frame(axis: np.ndarray) -> np.ndarray:
    """A rotation matrix whose third column is the unit vector `axis`."""
    helper = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(axis, helper)
    e1 /= np.linalg.norm(e1)
    return np.column_stack([e1, np.cross(axis, e1), axis])


def _tangent(direction: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Two unit vectors across `direction`, in which a coil's tilt is measured."""
    e1 = np.cross(_REFERENCE, direction)
    norm = float(np.linalg.norm(e1))
    if norm < 1e-9:
        e1 = np.cross([1.0, 0.0, 0.0], direction)
        norm = float(np.linalg.norm(e1))
    e1 = e1 / norm
    return e1, np.cross(direction, e1)


def _turn(vector: np.ndarray, about: np.ndarray) -> np.ndarray:
    """`vector` turned about the rotation vector `about`, which is perpendicular to it."""
    angle = float(np.linalg.norm(about))
    if angle < 1e-15:
        return vector
    return vector * math.cos(angle) + np.cross(about / angle, vector) * math.sin(angle)


def _solid_distance(local: np.ndarray, winding: Winding) -> np.ndarray:
    """Signed distance [m] from points in a coil's frame (..., 3) to its winding: negative inside the copper."""
    return solid_distance(local, winding.inner_radius, winding.outer_radius, winding.length)


def _circle(rho, z, angle, position: np.ndarray, rotation: np.ndarray) -> np.ndarray:
    """World points of a coil's frame at radius `rho`, height `z` and `angle` (broadcast together)."""
    rho, z, angle = np.broadcast_arrays(rho, z, angle)
    local = np.stack([rho * np.cos(angle), rho * np.sin(angle), z], axis=-1)
    return local @ rotation.T + position


def _box_edges(lower: np.ndarray, upper: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The two ends of each of the twelve edges of a box, (12, 3) each."""
    corners = np.array([[x, y, z] for x in (lower[0], upper[0]) for y in (lower[1], upper[1])
                        for z in (lower[2], upper[2])])
    pairs = [(a, b) for a in range(8) for b in range(a + 1, 8) if bin(a ^ b).count("1") == 1]
    return corners[[a for a, _ in pairs]], corners[[b for _, b in pairs]]


def _box_clearance(position: np.ndarray, rotation: np.ndarray, winding: Winding, lower: np.ndarray,
                   upper: np.ndarray, edges: tuple[np.ndarray, np.ndarray]) -> float:
    """Sampled signed distance [m] between a winding and a box: `winding_box_clearance`, a hundred times faster.

    The closest pair of points has one on a rim of the winding or one on an
    edge of the box. Both sets are sampled against the other body, whose
    distance to a point is exact, and the best sample of each is refined.
    """
    half = winding.length / 2
    rho = np.array([winding.inner_radius, winding.inner_radius, winding.outer_radius, winding.outer_radius])
    z = np.array([-half, half, -half, half])
    values = _box_distance(_circle(rho[:, None], z[:, None], _RIM_ANGLES[None, :], position, rotation), lower, upper)
    rim, k = np.unravel_index(int(np.argmin(values)), values.shape)
    best, centre, span = float(values[rim, k]), float(_RIM_ANGLES[k]), 2 * math.pi / len(_RIM_ANGLES)
    for _ in range(3):
        angles = centre + np.linspace(-span, span, 9)
        values = _box_distance(_circle(rho[rim], z[rim], angles, position, rotation), lower, upper)
        k = int(np.argmin(values))
        if values[k] <= best:
            best, centre = float(values[k]), float(angles[k])
        span /= 4

    start, end = edges
    points = start[:, None, :] + _EDGE[None, :, None] * (end - start)[:, None, :]
    values = _solid_distance((points - position) @ rotation, winding)
    edge, k = np.unravel_index(int(np.argmin(values)), values.shape)
    nearest, centre, span = float(values[edge, k]), float(_EDGE[k]), 1.0 / (len(_EDGE) - 1)
    for _ in range(3):
        along = np.clip(centre + np.linspace(-span, span, 9), 0.0, 1.0)
        points = start[edge] + along[:, None] * (end[edge] - start[edge])
        values = _solid_distance((points - position) @ rotation, winding)
        k = int(np.argmin(values))
        if values[k] <= nearest:
            nearest, centre = float(values[k]), float(along[k])
        span /= 4
    return min(best, nearest)


@dataclass(frozen=True, eq=False)
class _Obstacle:
    """A volume the windings stay clear of: the keep-out, or an access opening."""

    volume: Volume
    edges: tuple[np.ndarray, np.ndarray] | None  # of a box, for the sampled clearance

    @classmethod
    def of(cls, volume: Volume) -> _Obstacle:
        return cls(volume, _box_edges(volume.lower, volume.upper) if isinstance(volume, Box) else None)

    def clearance(self, position: np.ndarray, rotation: np.ndarray, winding: Winding) -> float:
        """Signed distance [m] between a winding and the obstacle: sampled for a box, exact for a sphere."""
        volume = self.volume
        if isinstance(volume, Sphere):
            return float(_solid_distance((volume.center - position) @ rotation, winding)) - volume.radius
        assert self.edges is not None
        return _box_clearance(position, rotation, winding, volume.lower, volume.upper, self.edges)

    def maps_onto(self, operation: np.ndarray, centre: np.ndarray, other: _Obstacle) -> bool:
        """True if `operation` about `centre` maps this obstacle onto `other`."""
        a, b = self.volume, other.volume
        if isinstance(a, Sphere):
            return isinstance(b, Sphere) and abs(a.radius - b.radius) <= 1e-9 and bool(
                np.allclose((a.center - centre) @ operation.T + centre, b.center, atol=1e-9))
        if not isinstance(b, Box):
            return False
        # A turn by other than a right angle does not map a box onto a box.
        if abs(abs(operation[0, 0]) + abs(operation[0, 1]) - 1.0) >= 1e-12:
            return False
        corners = (np.array([a.lower, a.upper]) - centre) @ operation.T + centre
        return bool(np.allclose(corners.min(axis=0), b.lower, atol=1e-9)
                    and np.allclose(corners.max(axis=0), b.upper, atol=1e-9))


def _surface(winding: Winding) -> tuple[np.ndarray, np.ndarray, float]:
    """Circles on a winding's surface that are sampled against another winding: radius and
    height of each, and the distance between two neighbouring ones on the outer cylinder."""
    half = winding.length / 2
    levels = np.linspace(-half, half, 5) if half > 0 else np.zeros(1)
    rho = np.full(len(levels), winding.outer_radius)
    z = levels
    if winding.inner_radius < winding.outer_radius:
        rho = np.concatenate([rho, [winding.inner_radius, winding.inner_radius]])
        z = np.concatenate([z, [-half, half]])
    return rho, z, float(levels[1] - levels[0]) if half > 0 else 0.0


def _pair_gap(a: tuple[np.ndarray, np.ndarray, Winding], b: tuple[np.ndarray, np.ndarray, Winding]) -> float:
    """Sampled signed gap [m] between two windings (position, rotation, winding each): negative if they intersect.

    The surface of each is sampled against the other, whose distance to a
    point is exact, and the best sample is refined.
    """
    best = math.inf
    for (p1, r1, w1), (p2, r2, w2) in ((a, b), (b, a)):
        rho, z, step = _surface(w1)
        half = w1.length / 2
        values = _solid_distance((_circle(rho[:, None], z[:, None], _PAIR_ANGLES[None, :], p1, r1) - p2) @ r2, w2)
        ring, k = np.unravel_index(int(np.argmin(values)), values.shape)
        value, angle, height = float(values[ring, k]), float(_PAIR_ANGLES[k]), float(z[ring])
        span = 2 * math.pi / len(_PAIR_ANGLES)
        # Only the outer cylinder has surface between its circles.
        rise = step if rho[ring] == w1.outer_radius else 0.0
        for _ in range(3):
            angles = angle + np.linspace(-span, span, 7)
            heights = np.clip(height + np.linspace(-rise, rise, 7 if rise else 1), -half, half)
            values = _solid_distance(
                (_circle(rho[ring], heights[:, None], angles[None, :], p1, r1) - p2) @ r2, w2)
            i, k = np.unravel_index(int(np.argmin(values)), values.shape)
            if values[i, k] <= value:
                value, angle, height = float(values[i, k]), float(angles[k]), float(heights[i])
            span /= 3
            rise /= 3
        best = min(best, value)
    return best


@dataclass(frozen=True, eq=False)
class LayoutSpace:
    """The layouts of `len(windings)` coils around a workspace, as vectors of variables.

    `windings` has one entry per coil, in the order of the coils `decode`
    returns: the sets of coils that the symmetry maps onto each other, one
    after the other, then the coils on the axis. The coils of a set share
    the winding of its first coil.
    """

    workspace: Workspace
    windings: tuple[Winding, ...]
    symmetry: str = "none"
    on_axis: int = 0
    openings: tuple[Opening, ...] = ()
    min_gap: float = DEFAULT_MIN_GAP
    max_standoff: float = DEFAULT_MAX_STANDOFF
    max_tilt: float = DEFAULT_MAX_TILT

    def __post_init__(self) -> None:
        object.__setattr__(self, "windings", tuple(self.windings))
        object.__setattr__(self, "openings", tuple(self.openings))
        count = len(self.windings)
        if count < 1:
            raise ValueError("a layout has at least one coil")
        if self.symmetry not in SYMMETRIES:
            raise ValueError(f"unknown symmetry {self.symmetry!r}; expected one of {', '.join(SYMMETRIES)}")
        for label, value in (("least gap between windings", self.min_gap), ("largest standoff", self.max_standoff)):
            if not (math.isfinite(value) and value >= 0):
                raise ValueError(f"the {label} must be >= 0")
        if not (math.isfinite(self.max_tilt) and 0 <= self.max_tilt <= math.pi / 2):
            raise ValueError("the largest tilt must be between 0 and 90 degrees")
        operations = _operations(self.symmetry)
        order = len(operations)
        has_axis = self.symmetry == "mirror2" or self.symmetry.startswith("rot")
        if self.on_axis not in (0, 1, 2) or (self.on_axis and not has_axis):
            raise ValueError("coils on the axis (0, 1 or 2) need the symmetry mirror2, rot2, rot3 or rot4")
        rest = count - self.on_axis
        if self.symmetry == "mirror":
            sets, in_plane = divmod(rest, 2)
        else:
            sets, in_plane = divmod(rest, order)
            if rest < 0 or in_plane:
                raise ValueError(
                    f"{count} coils with {self.on_axis} on the axis do not divide into sets of {order} "
                    f"for the symmetry {self.symmetry}")
        orbits: list[_Orbit] = []
        coil = variable = 0
        for kind, size, number in (("free", order, sets), ("plane", 1, in_plane), ("axis", 1, self.on_axis)):
            for k in range(number):
                orbits.append(_Orbit(kind, coil, size, variable, self.windings[coil], 1.0 if k == 0 else -1.0))
                coil += size
                variable += _VARIABLES[kind]
        # What the windings stay clear of: the keep-out first, then the access openings.
        obstacles = [_Obstacle.of(keepout_region(self.workspace))]
        obstacles += [_Obstacle.of(opening.box(self.workspace)) for opening in self.openings]
        centre = self.workspace.center
        # Does the symmetry map the obstacles onto themselves? Then the coils of a set are equally clear.
        invariant = all(
            all(any(obstacle.maps_onto(operation, centre, other) for other in obstacles) for obstacle in obstacles)
            for operation in operations)
        object.__setattr__(self, "_orbits", tuple(orbits))
        object.__setattr__(self, "_operations", operations)
        object.__setattr__(self, "_obstacles", tuple(obstacles))
        object.__setattr__(self, "_invariant", invariant)
        object.__setattr__(self, "_size", variable)
        object.__setattr__(self, "_last", (None, None))

    # The fields set in __post_init__, typed.
    @property
    def orbits(self) -> tuple[_Orbit, ...]:
        return self._orbits  # type: ignore[attr-defined]

    @property
    def operations(self) -> np.ndarray:
        """The symmetry's maps about the workspace centre, (g, 3, 3), the identity first."""
        return self._operations  # type: ignore[attr-defined]

    @property
    def count(self) -> int:
        return len(self.windings)

    @property
    def size(self) -> int:
        """Number of variables."""
        return self._size  # type: ignore[attr-defined]

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """Lower and upper limit of each variable."""
        azimuth = {"none": (-math.pi, math.pi), "mirror": (-math.pi / 2, math.pi / 2),
                   "mirror2": (0.0, math.pi / 2)}.get(self.symmetry)
        if azimuth is None:
            azimuth = (0.0, 2 * math.pi / len(self.operations))
        lower, upper = [], []
        for orbit in self.orbits:
            if orbit.kind == "free":
                lower += [azimuth[0], -1.0, -self.max_tilt, -self.max_tilt, 0.0]
                upper += [azimuth[1], 1.0, self.max_tilt, self.max_tilt, self.max_standoff]
            elif orbit.kind == "plane":
                lower += [-math.pi, -self.max_tilt, 0.0]
                upper += [math.pi, self.max_tilt, self.max_standoff]
            else:
                lower += [0.0]
                upper += [self.max_standoff]
        return np.array(lower), np.array(upper)

    def _pointing(self, orbit: _Orbit, values: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
        """Direction from the centre, axis and standoff of an orbit's first coil."""
        if orbit.kind == "free":
            azimuth, cosine, tilt_1, tilt_2, standoff = values
            sine = math.sqrt(max(1.0 - cosine * cosine, 0.0))
            direction = np.array([sine * math.cos(azimuth), sine * math.sin(azimuth), cosine])
            e1, e2 = _tangent(direction)
            return direction, _turn(-direction, tilt_1 * e1 + tilt_2 * e2), float(standoff)
        if orbit.kind == "plane":
            angle, tilt, standoff = values
            direction = np.array([0.0, math.sin(angle), math.cos(angle)])
            return direction, _turn(-direction, np.array([tilt, 0.0, 0.0])), float(standoff)
        direction = np.array([0.0, 0.0, orbit.sign])
        return direction, -direction, float(values[0])

    def _distance(self, orbit: _Orbit, direction: np.ndarray, axis: np.ndarray, standoff: float,
                  exact: bool) -> float | None:
        """Distance [m] from the workspace centre at which the orbit's coils
        are `standoff` clear of the keep-out and clear of the openings, as
        close as that allows; None if they are not clear however far out."""
        winding = orbit.winding
        centre = self.workspace.center
        images = self.operations[:orbit.size] if not self._invariant else self.operations[:1]  # type: ignore[attr-defined]
        placed = [(operation @ direction, _frame(operation @ axis)) for operation in images]
        obstacles: tuple[_Obstacle, ...] = self._obstacles  # type: ignore[attr-defined]

        def margin(distance: float, measured: bool = False) -> float:
            least = math.inf
            for towards, rotation in placed:
                position = centre + distance * towards
                for k, obstacle in enumerate(obstacles):
                    if measured:
                        clear = winding_clearance_to(winding.coil("probe", position, rotation[:, 2]), obstacle.volume)
                    else:
                        clear = obstacle.clearance(position, rotation, winding)
                    least = min(least, clear - standoff if k == 0 else clear)
                    if least < 0:
                        return least
            return least

        def bisect(inside: float, outside: float, steps: int, measured: bool) -> float:
            for _ in range(steps):
                middle = 0.5 * (inside + outside)
                if margin(middle, measured) >= 0:
                    outside = middle
                else:
                    inside = middle
            return outside

        far = obstacles[0].volume.reach + winding.reach + standoff + 1e-3
        if margin(far) < 0:
            return None
        found = bisect(0.0, far, _FAST_STEPS, False)
        if not exact:
            return found
        # The sampled clearances are good to a fraction of a millimetre: the exact place is that close.
        inside, outside = max(found - _EXACT_BRACKET, 0.0), found + _EXACT_BRACKET
        if margin(outside, True) >= 0 and (inside == 0.0 or margin(inside, True) < 0):
            return bisect(inside, outside, _EXACT_STEPS, True)
        if margin(far, True) < 0:
            return None
        return bisect(0.0, far, _FULL_STEPS, True)

    def _placed(self, x, exact: bool = False) -> list[tuple[np.ndarray, np.ndarray, Winding]] | None:
        """Position, axis and winding of every coil; None if a coil cannot be placed."""
        x = np.asarray(x, dtype=float).reshape(-1)
        if len(x) != self.size:
            raise ValueError(f"a layout of this space has {self.size} variables, got {len(x)}")
        lower, upper = self.bounds
        x = np.clip(x, lower, upper)
        # A search asks for the gaps of a layout and then for its coils: the last layout placed is kept.
        key = (x.tobytes(), exact)
        if self._last[0] == key:  # type: ignore[attr-defined]
            return self._last[1]  # type: ignore[attr-defined]
        centre = self.workspace.center
        out: list[tuple[np.ndarray, np.ndarray, Winding]] | None = []
        for orbit in self.orbits:
            direction, axis, standoff = self._pointing(orbit, x[orbit.start:orbit.start + _VARIABLES[orbit.kind]])
            distance = self._distance(orbit, direction, axis, standoff, exact)
            if distance is None:
                out = None
                break
            for operation in self.operations[:orbit.size]:
                assert out is not None
                out.append((centre + distance * (operation @ direction), operation @ axis, orbit.winding))
        object.__setattr__(self, "_last", (key, out))
        return out

    def decode(self, x, exact: bool = False) -> tuple[CircularCoil, ...] | None:
        """The coils of the layout `x`, named "Coil 1" onward; None if an
        access opening leaves a coil no place on its ray.

        With `exact` the coils are placed by the engine's own measure of the
        clearance to a box, which is slower: they then have their standoff
        from the keep-out to a fraction of a micrometre.
        """
        placed = self._placed(x, exact)
        if placed is None:
            return None
        return tuple(winding.coil(f"Coil {k + 1}", position, axis)
                     for k, (position, axis, winding) in enumerate(placed))

    def violation(self, x) -> float | None:
        """By how much [m] the windings of the layout `x` miss the least gap
        between them, summed over the pairs that do; 0 if none does. None if
        the layout cannot be placed."""
        placed = self._placed(x)
        if placed is None:
            return None
        bodies = [(position, _frame(axis), winding) for position, axis, winding in placed]
        firsts = {orbit.first for orbit in self.orbits}
        total = 0.0
        # Every pair is the image of a pair with the first coil of a set in it.
        for i in sorted(firsts):
            for j in range(len(bodies)):
                if j == i or (j in firsts and j < i):
                    continue
                apart = float(np.linalg.norm(bodies[i][0] - bodies[j][0]))
                if apart - bodies[i][2].reach - bodies[j][2].reach >= self.min_gap:
                    continue
                gap = _pair_gap(bodies[i], bodies[j])
                total += max(self.min_gap - gap, 0.0)
                if gap < 0:
                    # The depth inside a winding stops growing at half its thickness; how far the
                    # coils are from being apart does not, and tells a search which way is out.
                    total += 0.1 * (bodies[i][2].reach + bodies[j][2].reach - apart)
        return total

    def check(self, coils: Sequence[CircularCoil]) -> LayoutCheck:
        """`coils` against the rules of this space, by the engine's own measures."""
        obstacles: tuple[_Obstacle, ...] = self._obstacles  # type: ignore[attr-defined]
        keepout = np.array([winding_clearance_to(coil, obstacles[0].volume) for coil in coils])
        openings = min((winding_clearance_to(coil, obstacle.volume) for coil in coils for obstacle in obstacles[1:]),
                       default=math.inf)
        gap = math.inf
        for i, a in enumerate(coils):
            for b in coils[i + 1:]:
                gap = min(gap, winding_gap(a, b))
        return LayoutCheck(keepout, float(openings), float(gap), self.min_gap)

    def encode(self, coils: Sequence[CircularCoil]) -> np.ndarray | None:
        """The variables of a layout made of `coils`, or None if they are not
        a layout of this space: another number of coils, or not arranged
        with its symmetry.

        The windings of `coils` are not looked at: the layout has the
        windings of this space at the places and with the axes of `coils`.
        A coil inside the keep-out moves out to its surface, and a tilt or a
        standoff beyond the limits of the space is brought back to them.
        """
        if len(coils) != self.count:
            return None
        centre = self.workspace.center
        left = list(range(len(coils)))
        offsets = [coil.pose.position - centre for coil in coils]
        axes = [coil.axis for coil in coils]
        lower, upper = self.bounds
        x = np.zeros(self.size)
        tolerance = _SAME_PLACE * max(float(np.linalg.norm(self.workspace.size)), 1.0)

        def image_of(offset: np.ndarray, axis: np.ndarray) -> int | None:
            for k in left:
                if np.linalg.norm(offsets[k] - offset) <= tolerance \
                        and abs(abs(float(axes[k] @ axis)) - 1.0) <= _SAME_PLACE:
                    return k
            return None

        def standoff_of(orbit: _Orbit, k: int) -> float:
            keepout: _Obstacle = self._obstacles[0]  # type: ignore[attr-defined]
            clear = keepout.clearance(coils[k].pose.position, _frame(axes[k]), orbit.winding)
            return float(np.clip(clear, 0.0, self.max_standoff))

        for orbit in self.orbits:
            values = None
            for k in list(left):
                reach = float(np.linalg.norm(offsets[k]))
                if reach < tolerance:
                    continue
                direction = offsets[k] / reach
                inward = axes[k] if float(axes[k] @ direction) <= 0 else -axes[k]
                if orbit.kind == "axis":
                    on_axis = math.hypot(direction[0], direction[1]) <= _SAME_PLACE and direction[2] * orbit.sign > 0
                    if not (on_axis and abs(abs(inward[2]) - 1.0) <= _SAME_PLACE):
                        continue
                    members, values = [k], [standoff_of(orbit, k)]
                elif orbit.kind == "plane":
                    if abs(direction[0]) > _SAME_PLACE or abs(inward[0]) > _SAME_PLACE:
                        continue
                    tilt = math.atan2(float(np.cross(-direction, inward)[0]), float(-direction @ inward))
                    members = [k]
                    values = [math.atan2(direction[1], direction[2]), tilt, standoff_of(orbit, k)]
                else:
                    azimuth = math.atan2(direction[1], direction[0])
                    start = orbit.start
                    if self.symmetry.startswith("rot"):
                        azimuth %= 2 * math.pi
                    if not (lower[start] - 1e-9 <= azimuth <= upper[start] + 1e-9):
                        continue
                    found = [image_of(operation @ offsets[k], operation @ axes[k])
                             for operation in self.operations[:orbit.size]]
                    if any(m is None for m in found) or len(set(found)) != orbit.size:
                        continue
                    members = [m for m in found if m is not None]
                    e1, e2 = _tangent(direction)
                    turn = np.cross(-direction, inward)
                    sine = float(np.linalg.norm(turn))
                    angle = math.atan2(sine, float(-direction @ inward))
                    about = turn / sine * angle if sine > 1e-12 else np.zeros(3)
                    values = [azimuth, float(direction[2]), float(about @ e1), float(about @ e2), standoff_of(orbit, k)]
                for m in members:
                    left.remove(m)
                break
            if values is None:
                return None
            x[orbit.start:orbit.start + len(values)] = values
        return np.clip(x, lower, upper)

    def representatives(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """One of each set of `points` (n, 3) that the symmetry maps onto each
        other: their indices, and the number of points each stands for. If
        the symmetry does not map the points onto themselves, all of them.
        """
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        n = len(points)
        if n == 0:
            return np.zeros(0, dtype=int), np.zeros(0, dtype=int)
        centre = self.workspace.center
        tolerance = 1e-9 * max(float(np.linalg.norm(self.workspace.size)), 1.0)
        label = np.arange(n)
        for operation in self.operations[1:]:
            image = (points - centre) @ operation.T + centre
            distance = np.linalg.norm(image[:, None, :] - points[None, :, :], axis=2)
            nearest = distance.argmin(axis=1)
            if np.any(distance[np.arange(n), nearest] > tolerance):
                return np.arange(n), np.ones(n, dtype=int)
            for i in range(n):
                a, b = label[i], label[nearest[i]]
                if a != b:
                    label[label == max(a, b)] = min(a, b)
        index, counts = np.unique(label, return_counts=True)
        return index, counts
