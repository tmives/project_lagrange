from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.target import MagneticSphere
from fluxlab_engine.model.volume import Box, Sphere, Volume

#: Default control volume: a 4 in (101.6 mm) cube centred on the origin.
DEFAULT_WORKSPACE_SIZE = 0.1016
#: Default grid pitch: 0.5 in, which divides the default workspace evenly.
DEFAULT_GRID_SPACING = 0.0127
#: Defaults of ADR 0003 (T5): the ball's surface stays 3 mm inside the
#: workspace, and windings stay 5 mm outside it.
DEFAULT_BALL_CLEARANCE = 0.003
DEFAULT_COIL_KEEPOUT = 0.005

WorkspaceShape = Literal["box", "sphere"]


@dataclass(frozen=True, eq=False)
class Workspace:
    """Control volume in the world frame [m]: an axis-aligned box or a sphere (ADR 0008).

    The workspace is the region of interest and the reference for default
    views. It does not limit where coils may sit or where B can be evaluated.

    Two regions are derived from it (`analysis.region`), for the maps of the
    hold and for the layout search, not as rules about which scenes are valid:

    - the ball-centre region: the workspace drawn in by the ball's radius
      plus `ball_clearance` (every face of a box, the radius of a sphere).
      A hold is asked for there;
    - the coil keep-out: the workspace grown by `coil_keepout` the same way.
      No part of a winding should be inside it.

    `lower`, `upper`, `center` and `size` are those of the box that bounds
    the workspace, which for a box is the workspace itself: what views,
    grids and presets are laid out by.
    """

    volume: Volume
    grid_spacing: float = DEFAULT_GRID_SPACING
    ball_clearance: float = DEFAULT_BALL_CLEARANCE
    coil_keepout: float = DEFAULT_COIL_KEEPOUT

    def __post_init__(self) -> None:
        volume = self.volume
        if isinstance(volume, Sphere):
            if not volume.radius > 0:
                raise ValueError("workspace radius must be > 0")
        elif isinstance(volume, Box):
            if not np.all(volume.upper > volume.lower):
                raise ValueError("workspace upper bound must exceed lower bound on every axis")
        else:
            raise ValueError("a workspace is a Box or a Sphere")
        if not (math.isfinite(self.grid_spacing) and self.grid_spacing > 0):
            raise ValueError("workspace grid spacing must be > 0")
        for label, value in (("ball clearance", self.ball_clearance), ("coil keep-out", self.coil_keepout)):
            if not (math.isfinite(value) and value >= 0):
                raise ValueError(f"workspace {label} must be >= 0")

    @classmethod
    def box(cls, lower, upper, grid_spacing: float = DEFAULT_GRID_SPACING,
            ball_clearance: float = DEFAULT_BALL_CLEARANCE, coil_keepout: float = DEFAULT_COIL_KEEPOUT) -> Workspace:
        """The axis-aligned box from `lower` to `upper` [m]."""
        lo = np.asarray(lower, dtype=float).reshape(3)
        hi = np.asarray(upper, dtype=float).reshape(3)
        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))):
            raise ValueError("workspace bounds must be finite")
        if not np.all(hi > lo):
            raise ValueError("workspace upper bound must exceed lower bound on every axis")
        return cls(Box(lo, hi), grid_spacing, ball_clearance, coil_keepout)

    @classmethod
    def cube(cls, size: float = DEFAULT_WORKSPACE_SIZE, grid_spacing: float = DEFAULT_GRID_SPACING) -> Workspace:
        h = size / 2
        return cls.box(np.full(3, -h), np.full(3, h), grid_spacing)

    @classmethod
    def sphere(cls, center=(0.0, 0.0, 0.0), radius: float = DEFAULT_WORKSPACE_SIZE / 2,
               grid_spacing: float = DEFAULT_GRID_SPACING, ball_clearance: float = DEFAULT_BALL_CLEARANCE,
               coil_keepout: float = DEFAULT_COIL_KEEPOUT) -> Workspace:
        """The sphere of `radius` [m] about `center` [m]; by default the one inscribed in the default cube."""
        c = np.asarray(center, dtype=float).reshape(3)
        if not np.all(np.isfinite(c)):
            raise ValueError("workspace centre must be finite")
        if not (math.isfinite(radius) and radius > 0):
            raise ValueError("workspace radius must be > 0")
        return cls(Sphere(c, radius), grid_spacing, ball_clearance, coil_keepout)

    @property
    def shape(self) -> WorkspaceShape:
        return "sphere" if isinstance(self.volume, Sphere) else "box"

    @property
    def lower(self) -> np.ndarray:
        return self.volume.lower

    @property
    def upper(self) -> np.ndarray:
        return self.volume.upper

    @property
    def center(self) -> np.ndarray:
        return self.volume.center

    @property
    def size(self) -> np.ndarray:
        return self.volume.size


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
