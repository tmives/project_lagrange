"""The two shapes a volume can have: an axis-aligned box and a sphere.

A workspace is one of them, and so are the two regions derived from it (the
ball-centre region and the coil keep-out, `analysis.region`). Both shapes
answer the same questions, so code that only needs a volume's extent, its
distance to a point or the same shape with a margin does not ask which one
it has.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, eq=False)
class Box:
    """Axis-aligned box from `lower` to `upper` [m]. It may have no extent on an axis."""

    lower: np.ndarray
    upper: np.ndarray

    def __post_init__(self) -> None:
        lower = np.asarray(self.lower, dtype=float).reshape(3)
        upper = np.asarray(self.upper, dtype=float).reshape(3)
        if not (np.all(np.isfinite(lower)) and np.all(np.isfinite(upper))):
            raise ValueError("box corners must be finite")
        if np.any(upper < lower):
            raise ValueError("box upper corner must not be below its lower corner on any axis")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)

    @property
    def center(self) -> np.ndarray:
        return 0.5 * (self.lower + self.upper)

    @property
    def size(self) -> np.ndarray:
        """Extent along x, y and z [m]."""
        return self.upper - self.lower

    @property
    def reach(self) -> float:
        """Radius [m] of the smallest sphere about the centre that holds the box: half its diagonal."""
        return float(np.linalg.norm(self.upper - self.lower)) / 2

    def grown(self, margin: float) -> Box:
        """The box with every face moved outward by `margin` [m], inward if negative.

        Raises ValueError if that leaves nothing: a negative margin of more
        than half the box's smallest side.
        """
        return Box(self.lower - margin, self.upper + margin)

    def distance(self, points) -> np.ndarray:
        """Signed distance [m] from points (..., 3) to the box's surface: negative inside."""
        q = np.abs(np.asarray(points, dtype=float) - self.center) - 0.5 * self.size
        return np.linalg.norm(np.maximum(q, 0.0), axis=-1) + np.minimum(q.max(axis=-1), 0.0)


@dataclass(frozen=True, eq=False)
class Sphere:
    """Sphere of `radius` [m] about `center` [m]: the surface and everything inside it. The radius may be zero."""

    center: np.ndarray
    radius: float

    def __post_init__(self) -> None:
        center = np.asarray(self.center, dtype=float).reshape(3)
        if not np.all(np.isfinite(center)):
            raise ValueError("sphere centre must be finite")
        if not (math.isfinite(self.radius) and self.radius >= 0):
            raise ValueError("sphere radius must be >= 0")
        object.__setattr__(self, "center", center)
        object.__setattr__(self, "radius", float(self.radius))

    @property
    def lower(self) -> np.ndarray:
        """Lower corner [m] of the cube that bounds the sphere."""
        return self.center - self.radius

    @property
    def upper(self) -> np.ndarray:
        """Upper corner [m] of the cube that bounds the sphere."""
        return self.center + self.radius

    @property
    def size(self) -> np.ndarray:
        """Extent along x, y and z [m]: the diameter."""
        return np.full(3, 2 * self.radius)

    @property
    def reach(self) -> float:
        """Radius [m] of the smallest sphere about the centre that holds the volume: its own."""
        return self.radius

    def grown(self, margin: float) -> Sphere:
        """The sphere with its radius changed by `margin` [m].

        Raises ValueError if that leaves nothing: a negative margin of more
        than the radius.
        """
        return Sphere(self.center, self.radius + margin)

    def distance(self, points) -> np.ndarray:
        """Signed distance [m] from points (..., 3) to the sphere's surface: negative inside."""
        return np.linalg.norm(np.asarray(points, dtype=float) - self.center, axis=-1) - self.radius


#: A workspace, or a region derived from one.
Volume = Box | Sphere
