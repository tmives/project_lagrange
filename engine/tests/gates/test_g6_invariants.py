"""Gate G6: physical invariants and frame handling (no closed form needed).

div B = 0 everywhere and curl B = 0 outside windings, by central differences
normalised by |grad B| (tolerance 1e-6: truncation of the difference stencil).
Rotation/translation covariance, superposition, linearity and polarity are
exact identities of the model (tolerance 1e-10 or tighter: rounding only).
"""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from fluxlab_engine import CircularCoil, Discretization, Pose, field_B, field_B_per_coil, winding_clearance
from helpers import bench_coil, numerical_jacobian


def _coil(position=(0, 0, 0), axis=(0, 0, 1), current=2.0):
    return bench_coil(position, axis, current)


@pytest.fixture(scope="module")
def jacobians():
    coil = _coil((0.01, -0.02, 0.03), (1, 1, 0.5))
    rng = np.random.default_rng(4)
    pts = rng.uniform(-0.12, 0.12, size=(800, 3))
    pts = pts[winding_clearance(coil, pts) > 0.01]
    return numerical_jacobian([coil], pts)


def test_divergence_free(jacobians):
    scale = np.linalg.norm(jacobians, axis=(1, 2))
    div = np.trace(jacobians, axis1=1, axis2=2)
    assert np.max(np.abs(div) / scale) < 1e-6


def test_curl_free_outside_windings(jacobians):
    jac = jacobians
    scale = np.linalg.norm(jac, axis=(1, 2))
    curl = np.stack([jac[:, 2, 1] - jac[:, 1, 2], jac[:, 0, 2] - jac[:, 2, 0], jac[:, 1, 0] - jac[:, 0, 1]], axis=1)
    assert np.max(np.linalg.norm(curl, axis=1) / scale) < 1e-6


def test_rotation_covariance():
    rot = Rotation.from_euler("zyx", [30, 50, -20], degrees=True)
    base = _coil()
    moved = CircularCoil(**{**base.__dict__, "pose": Pose(np.zeros(3), rot)})
    pts = np.random.default_rng(5).uniform(-0.1, 0.1, size=(300, 3))
    np.testing.assert_allclose(field_B([moved], rot.apply(pts)), rot.apply(field_B([base], pts)),
                               rtol=1e-10, atol=1e-16)


def test_roll_about_the_coil_axis_does_not_change_the_field():
    base = _coil(axis=(1, 2, 3))
    roll = Rotation.from_rotvec(1.234 * base.axis)
    rolled = CircularCoil(**{**base.__dict__, "pose": Pose(base.pose.position, roll * base.pose.rotation)})
    pts = np.random.default_rng(15).uniform(-0.1, 0.1, size=(300, 3))
    np.testing.assert_allclose(field_B([rolled], pts), field_B([base], pts), rtol=1e-10, atol=1e-16)


def test_translation_invariance():
    off = np.array([0.3, -0.1, 0.2])
    pts = np.random.default_rng(6).uniform(-0.1, 0.1, size=(300, 3))
    np.testing.assert_allclose(field_B([_coil(off)], pts + off), field_B([_coil()], pts), rtol=1e-10, atol=1e-16)


def test_axis_antiparallel_equals_negated_current():
    pts = np.random.default_rng(7).uniform(-0.1, 0.1, size=(300, 3))
    np.testing.assert_allclose(field_B([_coil(axis=(0, 0, -1))], pts), field_B([_coil(current=-2.0)], pts),
                               rtol=1e-10, atol=1e-16)


def test_superposition_and_per_coil_breakdown():
    coils = [_coil((0, 0, 0.05)), _coil((0, 0, -0.05), current=-1.0), _coil((0.1, 0, 0), (1, 0, 0))]
    pts = np.random.default_rng(8).uniform(-0.2, 0.2, size=(200, 3))
    per = field_B_per_coil(coils, pts)
    assert per.shape == (3, 200, 3)
    np.testing.assert_allclose(per.sum(axis=0), field_B(coils, pts), rtol=1e-14, atol=1e-20)
    for k, c in enumerate(coils):
        np.testing.assert_allclose(per[k], field_B([c], pts), rtol=1e-14, atol=1e-20)


def test_linear_in_current():
    pts = np.random.default_rng(9).uniform(-0.1, 0.1, size=(100, 3))
    np.testing.assert_allclose(field_B([_coil(current=7.0)], pts), 3.5 * field_B([_coil(current=2.0)], pts),
                               rtol=1e-13, atol=1e-20)


def test_points_accept_arbitrary_grid_shapes():
    grid = np.stack(np.meshgrid(*[np.linspace(-0.1, 0.1, 5)] * 3, indexing="ij"), axis=-1)
    assert field_B([_coil()], grid, Discretization(2, 2)).shape == (5, 5, 5, 3)
