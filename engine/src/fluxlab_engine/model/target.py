from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.constants import mu_0

#: Standard gravity [m/s^2] (exact by definition).
STANDARD_GRAVITY = 9.80665
#: Default gravitational acceleration in the world frame: along -Z.
DEFAULT_GRAVITY = (0.0, 0.0, -STANDARD_GRAVITY)

#: Defaults of the target: a 1/2 in (12.7 mm) sphere of grade N42 neodymium.
DEFAULT_DIAMETER = 0.0127
DEFAULT_REMANENCE = 1.30
DEFAULT_DENSITY = 7500.0


@dataclass(frozen=True, eq=False)
class MagneticSphere:
    """Uniformly magnetised sphere: the object the coils act on. SI.

    In the field of sources outside it, such a sphere feels exactly the force
    and torque of a point dipole at its centre, so it is described by three
    numbers: where it is, its dipole moment and its mass.

    The moment is `remanence` x volume / mu0 unless `measured_moment` is
    given; the mass is `density` x volume unless `measured_mass` is given.

    `moment_direction` is the direction of the moment (south to north pole)
    in the world frame. None means the sphere is free to turn: its moment
    then lies along the local field, which is where a free magnet settles.
    """

    name: str
    position: np.ndarray
    diameter: float = DEFAULT_DIAMETER
    remanence: float = DEFAULT_REMANENCE
    density: float = DEFAULT_DENSITY
    measured_moment: float | None = None
    measured_mass: float | None = None
    moment_direction: np.ndarray | None = None

    def __post_init__(self) -> None:
        p = np.asarray(self.position, dtype=float).reshape(3)
        if not np.all(np.isfinite(p)):
            raise ValueError(f"{self.name}: position must be finite")
        object.__setattr__(self, "position", p)
        for label, value in (("diameter", self.diameter), ("remanence", self.remanence),
                             ("density", self.density)):
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{self.name}: {label} must be > 0")
        for label, value in (("measured moment", self.measured_moment), ("measured mass", self.measured_mass)):
            if value is not None and not (math.isfinite(value) and value > 0):
                raise ValueError(f"{self.name}: {label} must be > 0 when given")
        if self.moment_direction is not None:
            d = np.asarray(self.moment_direction, dtype=float).reshape(3)
            n = np.linalg.norm(d)
            if not np.isfinite(n) or n == 0:
                raise ValueError(f"{self.name}: moment direction must be finite and non-zero")
            object.__setattr__(self, "moment_direction", d / n)

    @property
    def radius(self) -> float:
        return self.diameter / 2

    @property
    def volume(self) -> float:
        return math.pi * self.diameter**3 / 6

    @property
    def moment(self) -> float:
        """Magnitude of the dipole moment [A m^2]."""
        return self.measured_moment if self.measured_moment is not None else self.remanence * self.volume / mu_0

    @property
    def mass(self) -> float:
        """Mass [kg]."""
        return self.measured_mass if self.measured_mass is not None else self.density * self.volume

    @property
    def is_free(self) -> bool:
        """True if the sphere turns with the field instead of holding a set direction."""
        return self.moment_direction is None

    def weight(self, gravity=DEFAULT_GRAVITY) -> np.ndarray:
        """Weight as a force vector [N] in the world frame."""
        return self.mass * np.asarray(gravity, dtype=float).reshape(3)

    def lift_gradient(self, gravity=DEFAULT_GRAVITY) -> float:
        """Field gradient along the moment [T/m] whose force equals the weight.

        For a moment of Br V / mu0 and a mass of rho V this is rho g mu0 / Br,
        whatever the size of the sphere.
        """
        return float(np.linalg.norm(self.weight(gravity))) / self.moment
