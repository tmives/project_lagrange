"""Gate G3: far field tends to a point dipole with m = N I pi R^2.

Tolerance: the leading correction to the dipole term scales as (R/r)^2, so
5e-3 at r = 20 R and 5e-5 at r = 200 R (coefficient of order 1.5).
"""

import numpy as np

from fluxlab_engine import CircularCoil, field_B
from fluxlab_engine.reference import analytic as ref
from helpers import rel_err

R = 0.05
I = 2.5
N = 100


def test_far_field_tends_to_point_dipole():
    loop = CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), R, turns=N, current=I)
    m = np.array([0.0, 0.0, N * I * np.pi * R**2])
    dirs = np.random.default_rng(2).normal(size=(200, 3))
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    for scale, tol in [(20 * R, 5e-3), (200 * R, 5e-5)]:
        pts = dirs * scale
        assert rel_err(field_B([loop], pts), ref.dipole_B(pts, m)).max() < tol
