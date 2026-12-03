"""Magpylib adapter. The only module in the engine that imports Magpylib.

Uses `magpylib.core.current_circle_Hfield`, the closed-form current-loop
field of Ortner et al., Magnetism 2023, 3(1), 11-31 (numerically stable near
the axis and in the far field). It returns exactly 0 on the loop itself,
where the true field is singular; callers mask such points.

Magpylib has no field gradient. The derivatives come from the closed forms
in `loop_gradient`, which are the derivatives of the same function.
"""

from __future__ import annotations

import numpy as np
from magpylib.core import current_circle_Hfield
from scipy.constants import mu_0

from fluxlab_engine.fields import loop_gradient


class MagpylibBackend:
    name = "magpylib.core.current_circle_Hfield"

    def loop_B_cyl(self, radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                   current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h = current_circle_Hfield(radius, rho, z, current)
        return mu_0 * h[0], mu_0 * h[2]

    def loop_jacobian_cyl(self, radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                          current: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return loop_gradient.loop_jacobian_cyl(radius, rho, z, current)


DEFAULT_BACKEND = MagpylibBackend()
