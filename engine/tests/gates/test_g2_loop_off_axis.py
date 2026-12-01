"""Gate G2: single filament loop off axis.

Reference: independent elliptic-integral implementation (SciPy ellipk/ellipe;
Jackson 3e §5.5, Simpson et al. NASA/TM-2001-210935).
Tolerance 1e-9: two different closed-form arrangements of the same integrals;
cancellation near the wire limits agreement well above rounding.
"""

import numpy as np

from fluxlab_engine import CircularCoil, Discretization, field_B
from fluxlab_engine.reference import analytic as ref
from helpers import EllipticBackend, bench_coil, rel_err

R = 0.05
I = 2.5
N = 100


def test_off_axis_matches_independent_elliptic_implementation():
    loop = CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), R, turns=N, current=I)
    rng = np.random.default_rng(1)
    pts = rng.uniform(-3 * R, 3 * R, size=(5000, 3))
    rho = np.hypot(pts[:, 0], pts[:, 1])
    pts = pts[np.hypot(rho - R, pts[:, 2]) > 1e-3 * R]
    err = rel_err(field_B([loop], pts), ref.loop_B_cartesian(pts, R, N * I))
    assert err.max() < 1e-9


def test_whole_pipeline_agrees_between_two_independent_kernels():
    """Quadrature, pose handling and superposition give the same answer with
    the Magpylib kernel and with the SciPy elliptic kernel (tilted, offset
    thick coil; points away from the copper so both kernels are well conditioned)."""
    coil = bench_coil((0.01, -0.02, 0.03), (1, 1, 0.5))
    rng = np.random.default_rng(21)
    pts = rng.uniform(-0.15, 0.15, size=(2000, 3))
    disc = Discretization(6, 6)
    err = rel_err(field_B([coil], pts, disc), field_B([coil], pts, disc, backend=EllipticBackend()))
    assert err.max() < 1e-9
