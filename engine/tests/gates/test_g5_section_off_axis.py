"""Gate G5: finite winding sections off axis, sampled densely near the copper.

References: (a) independent: a current sheet K = N I / L has the same B as an
axially magnetised cylinder with polarisation mu0 N I / L, for which Magpylib
uses an unrelated closed form; (b) self-reference: the same quadrature run to
convergence (tol 1e-12, cap 256) on five winding shapes.
Tolerance: 1e-4 local relative error on points not flagged `reduced_accuracy`
(decision D5; measured worst case 1.4e-5).
"""

import magpylib as magpy
import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import CircularCoil, Discretization, Pose, field_B, reduced_accuracy, winding_clearance
from helpers import CONVERGED, R1, R2, SHAPES, I, near_winding_sample, rel_err


def test_fixed_4x4_gauss_degrades_near_winding(thick):
    """Why the default is adaptive: a fixed order is fine far away and wrong close in."""
    pts, c = near_winding_sample(thick, 4000, 10)
    err = rel_err(field_B([thick], pts, Discretization(4, 4)), field_B([thick], pts, CONVERGED))
    assert err[c > 1.0].max() < 2e-5
    assert err[c < 0.25].max() > 1e-2


@pytest.mark.parametrize("r1,r2,length", SHAPES)
def test_adaptive_default_meets_target_for_varied_winding_shapes(r1, r2, length):
    coil = CircularCoil("C", Pose.identity(), r1, r2, length, 100, 1.0)
    pts, _ = near_winding_sample(coil, 4000, 11)
    err = rel_err(field_B([coil], pts), field_B([coil], pts, CONVERGED))
    flagged = reduced_accuracy(coil, pts)
    assert flagged.mean() < 0.05
    assert err[~flagged].max() < 1e-4


def test_adaptive_sheet_solenoid_off_axis_matches_equivalent_magnet():
    length, turns = 0.08, 400
    sol = CircularCoil("S", Pose.identity(), R2, R2, length, turns, I)
    cyl = magpy.magnet.Cylinder(polarization=(0, 0, mu_0 * turns * I / length), dimension=(2 * R2, length))
    pts, _ = near_winding_sample(sol, 4000, 12)
    flagged = reduced_accuracy(sol, pts)
    err = rel_err(field_B([sol], pts), cyl.getB(pts))
    assert err[~flagged].max() < 1e-4


def test_thin_solenoid_off_axis_matches_equivalent_magnet():
    """Fixed dense quadrature, everywhere except near the sheet (error relative to the peak field)."""
    length, turns = 0.08, 400
    sol = CircularCoil("S", Pose.identity(), R2, R2, length, turns, I)
    cyl = magpy.magnet.Cylinder(polarization=(0, 0, mu_0 * turns * I / length), dimension=(2 * R2, length))
    rng = np.random.default_rng(3)
    pts = rng.uniform(-0.15, 0.15, size=(3000, 3))
    pts = pts[winding_clearance(sol, pts) > 0.005]
    b = field_B([sol], pts, Discretization(1, 400))
    b_ref = cyl.getB(pts)
    err = np.linalg.norm(b - b_ref, axis=1) / np.max(np.linalg.norm(b_ref, axis=1))
    assert err.max() < 1e-4


def test_reduced_accuracy_flags_points_inside_and_touching_winding(thick):
    pts = np.array([[0.04, 0, 0], [0.0505, 0, 0], [0.07, 0, 0], [0, 0, 0]])
    np.testing.assert_array_equal(reduced_accuracy(thick, pts), [True, True, False, False])


def test_reduced_accuracy_zone_is_about_1p6_mm_for_the_bench_coil(thick):
    """5.4 % of the 30 mm winding length: flagged at 1.5 mm from the copper, clear at 1.7 mm."""
    pts = np.array([[R2 + 0.0015, 0, 0], [R2 + 0.0017, 0, 0], [R1 - 0.0015, 0, 0], [R1 - 0.0017, 0, 0]])
    np.testing.assert_array_equal(reduced_accuracy(thick, pts), [True, False, True, False])


def test_winding_clearance(thick):
    pts = np.array([[0, 0, 0], [0.04, 0, 0], [0.06, 0, 0], [0.04, 0, 0.025]])
    np.testing.assert_allclose(winding_clearance(thick, pts), [R1, 0.0, 0.01, 0.01], atol=1e-15)
