"""Gate G1: single filament loop on its axis.

Reference: B_z = mu0 I R^2 / (2 (R^2 + z^2)^(3/2)); at the centre mu0 N I / (2 R).
Tolerance 1e-12: both sides are closed forms in float64, so only rounding separates them.
"""

import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import CircularCoil, field_B
from fluxlab_engine.reference import analytic as ref

R = 0.05
I = 2.5
N = 100


@pytest.fixture
def loop():
    return CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), R, turns=N, current=I)


def test_center_field_matches_mu0_NI_over_2R(loop):
    b = field_B([loop], [0.0, 0.0, 0.0])
    assert b[2] == pytest.approx(mu_0 * N * I / (2 * R), rel=1e-13)
    assert abs(b[0]) < 1e-18 and abs(b[1]) < 1e-18


def test_on_axis_profile(loop):
    z = np.linspace(-10 * R, 10 * R, 2001)
    pts = np.column_stack([np.zeros_like(z), np.zeros_like(z), z])
    b = field_B([loop], pts)
    expected = ref.loop_on_axis_Bz(z, R, N * I)
    np.testing.assert_allclose(b[:, 2], expected, rtol=1e-12)
    np.testing.assert_allclose(b[:, :2], 0.0, atol=1e-18)


def test_polarity_and_sign_convention():
    """Positive effective current gives B along +axis at the centre; polarity -1 negates everything."""
    up = CircularCoil.filament("up", (0, 0, 0), (0, 0, 1), R, current=1.0)
    flipped = CircularCoil.filament("down", (0, 0, 0), (0, 0, 1), R, current=1.0, polarity=-1)
    b_up = field_B([up], [0, 0, 0.01])
    assert b_up[2] > 0
    np.testing.assert_allclose(field_B([flipped], [0, 0, 0.01]), -b_up, rtol=0, atol=1e-20)


def test_disabled_coil_contributes_nothing():
    off = CircularCoil.filament("off", (0, 0, 0), (0, 0, 1), R, current=1.0, enabled=False)
    np.testing.assert_array_equal(field_B([off], np.ones((4, 3))), 0.0)
