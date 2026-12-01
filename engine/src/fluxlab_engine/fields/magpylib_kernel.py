"""Magpylib adapter. The only module in the engine that imports Magpylib.

Uses `magpylib.core.current_circle_Hfield`, the closed-form current-loop
field of Ortner et al., Magnetism 2023, 3(1), 11-31 (numerically stable near
the axis and in the far field). It returns exactly 0 on the loop itself,
where the true field is singular; callers mask such points.
"""

from __future__ import annotations

import numpy as np
from magpylib.core import current_circle_Hfield
from scipy.constants import mu_0


class MagpylibBackend:
    name = "magpylib.core.current_circle_Hfield"

    def loop_B_cyl(self, radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                   current: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        h = current_circle_Hfield(radius, rho, z, current)
        return mu_0 * h[0], mu_0 * h[2]


DEFAULT_BACKEND = MagpylibBackend()
