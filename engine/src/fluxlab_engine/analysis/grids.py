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
