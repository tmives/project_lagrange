"""Field backend interface.

A backend supplies the field of coaxial filament current loops in a coil's
local cylindrical frame, and the spatial derivatives of that field.
Everything else (winding quadrature, poses, superposition, masks) is
backend-independent and lives in `biot_savart`.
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

    def loop_jacobian_cyl(self, radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                          current: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(dB_rho/drho, dB_rho/dz, dB_z/dz) [T/m] of the same loops, same arguments.

        These three are the whole gradient of an axisymmetric field in
        current-free space: dB_z/drho = dB_rho/dz (curl B = 0) and
        B_rho/rho = -(dB_rho/drho + dB_z/dz) (div B = 0). Values must be
        finite on the axis and in the loop's plane.
        """
        ...
