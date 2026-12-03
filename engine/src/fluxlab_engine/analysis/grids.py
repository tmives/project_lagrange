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
