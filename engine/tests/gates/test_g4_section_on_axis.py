"""Gate G4: finite winding sections on axis vs closed forms.

References: thick (uniform-J) coil, thin solenoid and flat spiral on-axis
closed forms (e.g. Montgomery, Solenoid Magnet Design, 1969).
Tolerances: 2e-5 for fixed 4x4 Gauss (measured 9e-6); 1e-6 for the adaptive
default (measured 1e-7); 1e-5 for dense single-dimension quadrature.
Convergence order is checked as well: midpoint ~2, Gauss spectral.
"""

import numpy as np

from fluxlab_engine import CircularCoil, Discretization, Pose, field_B
from fluxlab_engine.reference import analytic as ref
from helpers import R1, R2, I, L, N, axis_points


def _thick_axis_error(coil, disc=None):
    z = np.linspace(-0.2, 0.2, 801)
    expected = ref.thick_coil_on_axis_Bz(z, R1, R2, L, N, I)
    b = (field_B([coil], axis_points(z)) if disc is None else field_B([coil], axis_points(z), disc))[:, 2]
    return np.max(np.abs(b - expected)) / np.max(np.abs(expected))


def test_mean_radius_filament_is_not_adequate_for_thick_coils(thick):
    assert _thick_axis_error(thick, Discretization(1, 1)) > 0.04


def test_thick_coil_midpoint_converges_quadratically(thick):
    errs = np.array([_thick_axis_error(thick, Discretization(n, n, "midpoint")) for n in (2, 4, 8, 16)])
    rates = np.log2(errs[:-1] / errs[1:])
    assert np.all(rates > 1.8), (errs, rates)


def test_thick_coil_gauss_converges_spectrally(thick):
    errs = np.array([_thick_axis_error(thick, Discretization(n, n, "gauss")) for n in (2, 3, 4, 5, 6)])
    assert np.all(errs[:-1] / errs[1:] > 10), errs
    assert _thick_axis_error(thick, Discretization()) < 2e-5


def test_thick_coil_adaptive_default_on_axis(thick):
    assert _thick_axis_error(thick) < 1e-6


def test_bench_coil_centre_field_value(thick):
    """The number quoted in the docs and shown by the UI: 8.9585 mT at the centre."""
    b0 = field_B([thick], [0, 0, 0])[2]
    assert abs(b0 - 8.9585e-3) < 5e-8
    assert abs(b0 / ref.thick_coil_on_axis_Bz(0.0, R1, R2, L, N, I) - 1) < 1e-6


def test_thin_solenoid_on_axis():
    sol = CircularCoil("S", Pose.identity(), R2, R2, 0.1, 500, I)
    z = np.linspace(-0.3, 0.3, 601)
    b = field_B([sol], axis_points(z), Discretization(1, 400))[:, 2]
    expected = ref.thin_solenoid_on_axis_Bz(z, R2, 0.1, 500, I)
    assert np.max(np.abs(b - expected)) / np.max(expected) < 1e-5


def test_flat_spiral_on_axis():
    pancake = CircularCoil("P", Pose.identity(), R1, R2, 0.0, 50, I)
    z = np.linspace(-0.2, 0.2, 401)
    b = field_B([pancake], axis_points(z), Discretization(200, 1))[:, 2]
    expected = ref.flat_spiral_on_axis_Bz(z, R1, R2, 50, I)
    assert np.max(np.abs(b - expected)) / np.max(expected) < 1e-5
