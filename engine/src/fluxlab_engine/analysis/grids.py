"""Sampling grids. Pure geometry: a grid only produces points [m]."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

_AXIS_PLANES = {
    # plane name -> (u, v); the remaining world axis is the plane normal.
    "xy": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    "xz": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    "yz": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
}
_NORMAL_AXIS = {"xy": 2, "xz": 1, "yz": 0}


def points_key(points: np.ndarray) -> str:
    """Content hash of a point array (shape and exact float64 values)."""
    p = np.ascontiguousarray(points, dtype=float)
    h = hashlib.sha1(repr(p.shape).encode())
    h.update(p.tobytes())
    return h.hexdigest()


@dataclass(frozen=True, eq=False)
class PlaneGrid:
    """Rectangular, cell-centred sampling grid on an arbitrary plane.

    The rectangle is centred on `origin` and spans +-half_extent_u along the
    unit vector `u` and +-half_extent_v along the unit vector `v` (u ⟂ v).
    It is divided into n_u x n_v equal cells and sampled at the cell centres,
    so sample (j, i) is the value of texel (row j, column i) of an image
    stretched over the rectangle, rows running along +v.
    """

    origin: np.ndarray
    u: np.ndarray
    v: np.ndarray
    half_extent_u: float
    half_extent_v: float
    n_u: int
    n_v: int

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
        if not (np.isfinite(self.half_extent_u) and np.isfinite(self.half_extent_v)
                and self.half_extent_u > 0 and self.half_extent_v > 0):
            raise ValueError("plane half-extents must be > 0")
        if self.n_u < 1 or self.n_v < 1:
            raise ValueError("plane resolution must be >= 1 in each direction")
        object.__setattr__(self, "origin", o)
        object.__setattr__(self, "u", u)
        object.__setattr__(self, "v", v)

    @classmethod
    def axis_aligned(cls, plane: str, offset: float, half_extent: float, resolution: int,
                     center=(0.0, 0.0, 0.0)) -> PlaneGrid:
        """Square grid on a world plane ("xy", "xz" or "yz").

        `offset` is the plane's coordinate along its normal axis; the grid is
        centred on `center` in the two in-plane coordinates.
        """
        if plane not in _AXIS_PLANES:
            raise ValueError(f"plane must be one of {sorted(_AXIS_PLANES)}")
        u, v = _AXIS_PLANES[plane]
        origin = np.asarray(center, dtype=float).reshape(3).copy()
        origin[_NORMAL_AXIS[plane]] = offset
        return cls(origin, np.array(u), np.array(v), half_extent, half_extent, resolution, resolution)

    @property
    def normal(self) -> np.ndarray:
        return np.cross(self.u, self.v)

    @property
    def shape(self) -> tuple[int, int]:
        return (self.n_v, self.n_u)

    @property
    def spacing(self) -> float:
        """Smallest distance between neighbouring samples [m]."""
        return min(2 * self.half_extent_u / self.n_u, 2 * self.half_extent_v / self.n_v)

    def coordinates(self) -> tuple[np.ndarray, np.ndarray]:
        """In-plane cell-centre coordinates (along u, along v) relative to `origin`."""
        cu = (np.arange(self.n_u) + 0.5) * (2 * self.half_extent_u / self.n_u) - self.half_extent_u
        cv = (np.arange(self.n_v) + 0.5) * (2 * self.half_extent_v / self.n_v) - self.half_extent_v
        return cu, cv

    def points(self) -> np.ndarray:
        """World points, shape (n_v, n_u, 3)."""
        cu, cv = self.coordinates()
        return self.origin + cv[:, None, None] * self.v + cu[None, :, None] * self.u

    def key(self) -> str:
        return points_key(np.concatenate([
            self.origin, self.u, self.v,
            [self.half_extent_u, self.half_extent_v, float(self.n_u), float(self.n_v)],
        ]))


@dataclass(frozen=True, eq=False)
class BoxGrid:
    """Cell-centred sampling lattice in an axis-aligned box.

    The box from `lower` to `upper` is divided into n_x x n_y x n_z equal
    cells and sampled at the cell centres, so no sample lies on a face of the
    box. Sample (k, j, i) is the centre of cell i along x, j along y and k
    along z.
    """

    lower: np.ndarray
    upper: np.ndarray
    counts: tuple[int, int, int]  # (n_x, n_y, n_z)

    def __post_init__(self) -> None:
        lower = np.asarray(self.lower, dtype=float).reshape(3)
        upper = np.asarray(self.upper, dtype=float).reshape(3)
        if not (np.all(np.isfinite(lower)) and np.all(np.isfinite(upper))):
            raise ValueError("box corners must be finite")
        if np.any(upper <= lower):
            raise ValueError("box upper corner must exceed its lower corner on every axis")
        counts = tuple(int(n) for n in self.counts)
        if len(counts) != 3 or min(counts) < 1:
            raise ValueError("box sample counts must be three integers >= 1")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)
        object.__setattr__(self, "counts", counts)

    @property
    def shape(self) -> tuple[int, int, int]:
        n_x, n_y, n_z = self.counts
        return (n_z, n_y, n_x)

    @property
    def spacing(self) -> float:
        """Smallest distance between neighbouring samples [m]."""
        return float(np.min((self.upper - self.lower) / self.counts))

    def coordinates(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Cell-centre world coordinates along x, y and z."""
        cx, cy, cz = (lo + (np.arange(n) + 0.5) * (hi - lo) / n
                      for lo, hi, n in zip(self.lower, self.upper, self.counts, strict=True))
        return cx, cy, cz

    def points(self) -> np.ndarray:
        """World points, shape (n_z, n_y, n_x, 3)."""
        cx, cy, cz = self.coordinates()
        z, y, x = np.meshgrid(cz, cy, cx, indexing="ij")
        return np.stack([x, y, z], axis=-1)

    def key(self) -> str:
        return points_key(np.concatenate([self.lower, self.upper, np.asarray(self.counts, dtype=float)]))


@dataclass(frozen=True, eq=False)
class NodeGrid:
    """Node-centred lattice in an axis-aligned box: n_x x n_y x n_z points
    from `lower` to `upper`, both included, so the faces, edges and corners
    of the box are sampled.

    An axis with one node has it at the middle of the box on that axis, and
    the box may have no extent there: a planar slice is a `NodeGrid` with one
    count of 1. Node (k, j, i) is node i along x, j along y and k along z.
    """

    lower: np.ndarray
    upper: np.ndarray
    counts: tuple[int, int, int]  # (n_x, n_y, n_z)

    def __post_init__(self) -> None:
        lower = np.asarray(self.lower, dtype=float).reshape(3)
        upper = np.asarray(self.upper, dtype=float).reshape(3)
        if not (np.all(np.isfinite(lower)) and np.all(np.isfinite(upper))):
            raise ValueError("box corners must be finite")
        counts = tuple(int(n) for n in self.counts)
        if len(counts) != 3 or min(counts) < 1:
            raise ValueError("node counts must be three integers >= 1")
        for lo, hi, n in zip(lower, upper, counts, strict=True):
            if hi < lo or (n > 1 and hi <= lo):
                raise ValueError("box upper corner must exceed its lower corner on every axis with more than one node")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)
        object.__setattr__(self, "counts", counts)

    @property
    def shape(self) -> tuple[int, int, int]:
        n_x, n_y, n_z = self.counts
        return (n_z, n_y, n_x)

    @property
    def size(self) -> int:
        n_x, n_y, n_z = self.counts
        return n_x * n_y * n_z

    @property
    def steps(self) -> np.ndarray:
        """Distance between neighbouring nodes along x, y and z [m]; 0 on an axis with one node."""
        return np.array([(hi - lo) / (n - 1) if n > 1 else 0.0
                         for lo, hi, n in zip(self.lower, self.upper, self.counts, strict=True)])

    def coordinates(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Node world coordinates along x, y and z."""
        cx, cy, cz = (np.linspace(lo, hi, n) if n > 1 else np.array([0.5 * (lo + hi)])
                      for lo, hi, n in zip(self.lower, self.upper, self.counts, strict=True))
        return cx, cy, cz

    def points(self) -> np.ndarray:
        """World points, shape (n_z, n_y, n_x, 3)."""
        cx, cy, cz = self.coordinates()
        z, y, x = np.meshgrid(cz, cy, cx, indexing="ij")
        return np.stack([x, y, z], axis=-1)

    def key(self) -> str:
        return points_key(np.concatenate([[1.0], self.lower, self.upper, np.asarray(self.counts, dtype=float)]))


def cube_to_ball(q: np.ndarray) -> np.ndarray:
    """Points (..., 3) of the cube [-1, 1]^3 drawn in onto the unit ball.

    A point keeps its share of the way out: one on the cube's surface
    scaled by s lands on the sphere of radius s. Its direction is that of
    the equiangular cubed sphere (Ronchi, Iacono and Paolucci 1996): along
    a face of the cube, equal steps become equal angles seen from the
    centre, so the points of a regular lattice end up spread evenly, where
    a plain projection would crowd them toward the cube's corners.

    The map is continuous and one to one, keeps the centre, the three axes
    and the planes through two of them, and commutes with the 48 maps of
    the cube onto itself (mirrors and quarter turns).
    """
    q = np.asarray(q, dtype=float)
    s = np.abs(q).max(axis=-1, keepdims=True)
    t = np.tan((np.pi / 4) * q / np.where(s > 0, s, 1.0))
    norm = np.linalg.norm(t, axis=-1, keepdims=True)
    return np.where(s > 0, s * t / np.where(norm > 0, norm, 1.0), 0.0)


@dataclass(frozen=True, eq=False)
class SphereGrid:
    """Node lattice in a sphere: what `NodeGrid` is to a box.

    The n_x x n_y x n_z nodes of the lattice of the cube around the sphere,
    its faces included, drawn in onto the ball by `cube_to_ball`. So

    - every node is inside the sphere, and the nodes of the cube's surface
      (all but (n_x - 2)(n_y - 2)(n_z - 2) of them) lie on the sphere;
    - with the same count on every axis the nodes lie on concentric
      spheres whose radii are evenly spaced;
    - nodes that are neighbours in index are neighbours in space, as in a
      box, and the straight line between them stays inside the sphere;
    - the lattice has the symmetries of the cube's.

    An axis with one node has it in the plane through the centre across
    that axis: a planar slice is a `SphereGrid` with one count of 1, a
    lattice over the disc of radius `radius` in that plane. Node (k, j, i)
    is node i along x, j along y and k along z.
    """

    center: np.ndarray
    radius: float
    counts: tuple[int, int, int]  # (n_x, n_y, n_z)

    def __post_init__(self) -> None:
        center = np.asarray(self.center, dtype=float).reshape(3)
        if not np.all(np.isfinite(center)):
            raise ValueError("sphere centre must be finite")
        counts = tuple(int(n) for n in self.counts)
        if len(counts) != 3 or min(counts) < 1:
            raise ValueError("node counts must be three integers >= 1")
        if not (np.isfinite(self.radius) and self.radius >= 0):
            raise ValueError("sphere radius must be >= 0")
        if max(counts) > 1 and not self.radius > 0:
            raise ValueError("sphere radius must be > 0 for a lattice of more than one node")
        object.__setattr__(self, "center", center)
        object.__setattr__(self, "radius", float(self.radius))
        object.__setattr__(self, "counts", counts)

    @property
    def shape(self) -> tuple[int, int, int]:
        n_x, n_y, n_z = self.counts
        return (n_z, n_y, n_x)

    @property
    def size(self) -> int:
        n_x, n_y, n_z = self.counts
        return n_x * n_y * n_z

    @property
    def lower(self) -> np.ndarray:
        """Lower corner [m] of the box the nodes span: no extent on an axis with one node."""
        return self.center - self.radius * (np.asarray(self.counts) > 1)

    @property
    def upper(self) -> np.ndarray:
        return self.center + self.radius * (np.asarray(self.counts) > 1)

    @property
    def steps(self) -> np.ndarray:
        """Distance between neighbouring nodes along the diameters parallel to x, y and z [m]; 0 on an
        axis with one node. Elsewhere neighbours are between about half and 1.3 times as far apart."""
        return np.array([2 * self.radius / (n - 1) if n > 1 else 0.0 for n in self.counts])

    def points(self) -> np.ndarray:
        """World points, shape (n_z, n_y, n_x, 3)."""
        ux, uy, uz = (np.linspace(-1.0, 1.0, n) if n > 1 else np.zeros(1) for n in self.counts)
        z, y, x = np.meshgrid(uz, uy, ux, indexing="ij")
        return self.center + self.radius * cube_to_ball(np.stack([x, y, z], axis=-1))

    def key(self) -> str:
        return points_key(np.concatenate([[2.0], self.center, [self.radius], np.asarray(self.counts, dtype=float)]))


#: A lattice of nodes with the neighbours of a box lattice: what a map of the hold is solved on.
Lattice = NodeGrid | SphereGrid
