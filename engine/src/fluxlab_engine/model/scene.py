from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.target import MagneticSphere

#: Default control volume: a 4 in (101.6 mm) cube centred on the origin.
DEFAULT_WORKSPACE_SIZE = 0.1016
#: Default grid pitch: 0.5 in, which divides the default workspace evenly.
DEFAULT_GRID_SPACING = 0.0127


@dataclass(frozen=True, eq=False)
class Workspace:
    """Axis-aligned control volume in the world frame [m].

    The workspace is the region of interest and the reference for default
    views. It does not limit where coils may sit or where B can be evaluated.
    """

    lower: np.ndarray
    upper: np.ndarray
    grid_spacing: float = DEFAULT_GRID_SPACING

    def __post_init__(self) -> None:
        lo = np.asarray(self.lower, dtype=float).reshape(3)
        hi = np.asarray(self.upper, dtype=float).reshape(3)
        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))):
            raise ValueError("workspace bounds must be finite")
        if not np.all(hi > lo):
            raise ValueError("workspace upper bound must exceed lower bound on every axis")
        if not (math.isfinite(self.grid_spacing) and self.grid_spacing > 0):
            raise ValueError("workspace grid spacing must be > 0")
        object.__setattr__(self, "lower", lo)
        object.__setattr__(self, "upper", hi)

    @classmethod
    def cube(cls, size: float = DEFAULT_WORKSPACE_SIZE, grid_spacing: float = DEFAULT_GRID_SPACING) -> Workspace:
        h = size / 2
        return cls(np.full(3, -h), np.full(3, h), grid_spacing)

    @property
    def center(self) -> np.ndarray:
        return 0.5 * (self.lower + self.upper)

    @property
    def size(self) -> np.ndarray:
        return self.upper - self.lower


@dataclass(frozen=True, eq=False)
class Scene:
    """A coil arrangement, its workspace and, optionally, the magnetic sphere
    the coils act on. Coil order is significant: per-coil results are indexed
    like `coils`."""

    coils: tuple[CircularCoil, ...]
    workspace: Workspace = field(default_factory=Workspace.cube)
    target: MagneticSphere | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "coils", tuple(self.coils))
