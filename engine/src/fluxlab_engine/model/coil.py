from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from fluxlab_engine.model.pose import Pose

#: Default fill factor of a winding: the share of its cross-section that is copper.
DEFAULT_FILL_FACTOR = 0.6


@dataclass(frozen=True, eq=False)
class CircularCoil:
    """Circular air-core coil with a rectangular winding cross-section. SI.

    Geometry is in the coil's local frame: the winding occupies
    inner_radius <= rho <= outer_radius and -length/2 <= z <= length/2.
    A zero-thickness / zero-length coil degenerates to a filament loop.

    Geometry (pose, radii, length, turns) is kept apart from drive (current,
    polarity, enabled): only geometry changes invalidate a cached field basis.

    `current` is the signed command current per turn [A]. `polarity` (+1/-1)
    models how the coil is wired, so the effective ampere-turns are
    turns * current * polarity. Positive effective current produces B along
    the local +z axis at the coil centre.

    `fill_factor` is the share of the winding cross-section that is copper
    (the rest is insulation, gaps and former). It does not change the field;
    it sets the resistance and the copper power (`analysis.copper`).
    """

    name: str
    pose: Pose
    inner_radius: float
    outer_radius: float
    length: float
    turns: int
    current: float
    polarity: int = 1
    enabled: bool = True
    fill_factor: float = DEFAULT_FILL_FACTOR

    def __post_init__(self) -> None:
        values = (self.inner_radius, self.outer_radius, self.length, self.current)
        if not all(math.isfinite(v) for v in values):
            raise ValueError(f"{self.name}: radii, length and current must be finite")
        if not (0 < self.inner_radius <= self.outer_radius):
            raise ValueError(f"{self.name}: need 0 < inner_radius <= outer_radius")
        if self.length < 0:
            raise ValueError(f"{self.name}: length must be >= 0")
        if self.turns < 1:
            raise ValueError(f"{self.name}: turns must be >= 1")
        if self.polarity not in (1, -1):
            raise ValueError(f"{self.name}: polarity must be +1 or -1")
        if not (math.isfinite(self.fill_factor) and 0 < self.fill_factor <= 1):
            raise ValueError(f"{self.name}: fill factor must be in (0, 1]")

    @classmethod
    def filament(cls, name, position, axis, radius, turns=1, current=1.0, polarity=1, enabled=True):
        return cls(name, Pose.from_axis(position, axis), radius, radius, 0.0, turns, current, polarity, enabled)

    @classmethod
    def from_diameters(cls, name, position, axis, inner_diameter, outer_diameter, length, turns, current,
                       polarity=1, enabled=True, fill_factor=DEFAULT_FILL_FACTOR):
        return cls(name, Pose.from_axis(position, axis), inner_diameter / 2, outer_diameter / 2, length,
                   turns, current, polarity, enabled, fill_factor)

    @property
    def mean_radius(self) -> float:
        return 0.5 * (self.inner_radius + self.outer_radius)

    @property
    def section_area(self) -> float:
        """Area of the winding cross-section [m^2]; 0 for a filament, a single layer or a flat spiral."""
        return (self.outer_radius - self.inner_radius) * self.length

    @property
    def ampere_turns(self) -> float:
        """Effective ampere-turns turns * current * polarity (ignores `enabled`)."""
        return self.turns * self.current * self.polarity

    @property
    def active_ampere_turns(self) -> float:
        """Effective ampere-turns, or 0 for a disabled coil."""
        return self.ampere_turns if self.enabled else 0.0

    @property
    def axis(self) -> np.ndarray:
        return self.pose.axis

    @property
    def is_filament(self) -> bool:
        return self.inner_radius == self.outer_radius and self.length == 0.0

    def with_drive(self, *, current: float | None = None, polarity: int | None = None,
                   enabled: bool | None = None) -> CircularCoil:
        """Copy with drive fields replaced; geometry untouched."""
        return replace(
            self,
            current=self.current if current is None else current,
            polarity=self.polarity if polarity is None else polarity,
            enabled=self.enabled if enabled is None else enabled,
        )

    def unit_drive(self) -> CircularCoil:
        """Same winding carrying exactly one effective ampere-turn, enabled.

        B is linear in the ampere-turns, so the field of this coil scaled by
        `active_ampere_turns` is the field of the original coil.
        """
        return replace(self, turns=1, current=1.0, polarity=1, enabled=True)
