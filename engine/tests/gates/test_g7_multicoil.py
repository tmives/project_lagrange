"""Gate G7: multi-coil closed forms (filament loops).

Helmholtz centre: (4/5)^(3/2) mu0 N I / R, tolerance 1e-12 (closed forms both sides).
Helmholtz uniformity: 1 - Bz(z)/Bz(0) = (144/125)(z/R)^4 + O((z/R)^6), tolerance
2 % of the coefficient at z <= 0.1 R (the next term is of relative size ~(z/R)^2).
Opposed pair: dBz/dz closed form and the Maxwell constraint
dBx/dx = dBy/dy = -1/2 dBz/dz, tolerance 1e-7 (central differences, h = 1e-6 m).
"""

import numpy as np
import pytest

from fluxlab_engine import CircularCoil, field_B
from fluxlab_engine.reference import analytic as ref
from helpers import numerical_jacobian


def test_helmholtz_center_and_uniformity():
    R, N, I = 0.1, 100, 1.0
    pair = [CircularCoil.filament(n, (0, 0, s * R / 2), (0, 0, 1), R, N, I) for n, s in (("a", 1), ("b", -1))]
    b0 = field_B(pair, [0, 0, 0])[2]
    assert b0 == pytest.approx(ref.helmholtz_center_B(R, N, I), rel=1e-12)
    z = np.array([0.05, 0.1]) * R
    bz = field_B(pair, np.column_stack([0 * z, 0 * z, z]))[:, 2]
    np.testing.assert_allclose(1 - bz / b0, 144 / 125 * (z / R) ** 4, rtol=0.02)


def test_opposed_pair_gradient_and_maxwell_constraint():
    R, N, I, d = 0.1, 100, 1.0, np.sqrt(3) * 0.1
    pair = [
        CircularCoil.filament("a", (0, 0, d / 2), (0, 0, 1), R, N, I),
        CircularCoil.filament("b", (0, 0, -d / 2), (0, 0, 1), R, N, I, polarity=-1),
    ]
    jac = numerical_jacobian(pair, np.zeros((1, 3)), h=1e-6)[0]
    g = ref.opposed_pair_center_gradient(R, d, N, I)
    assert jac[2, 2] == pytest.approx(g, rel=1e-7)
    assert jac[0, 0] == pytest.approx(-g / 2, rel=1e-7)
    assert jac[1, 1] == pytest.approx(-g / 2, rel=1e-7)
