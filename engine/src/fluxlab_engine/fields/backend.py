"""Field backend interface.

A backend supplies the field of coaxial filament current loops in a coil's
local cylindrical frame. Everything else (winding quadrature, poses,
superposition, masks) is backend-independent and lives in `biot_savart`.

Reserved for V0.2: a `loop_jacobian_cyl` method returning the spatial
derivatives of the same field. Not implemented in V0.1.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import numpy as np


@runtime_checkable
class FieldBackend(Protocol):
    name: str

    def loop_B_cyl(self, radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                   current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(B_rho, B_z) [T] of filament loops lying in the z = 0 plane.

        All arguments are 1-D arrays of equal length, one entry per
        (loop, observer) pair: loop radius [m], observer radial and axial
        position relative to the loop centre [m], loop current [A].
        """
        ...
