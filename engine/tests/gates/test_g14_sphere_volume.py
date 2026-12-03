"""Gate G14: a uniformly magnetised sphere is a point dipole at its centre.

The force and torque on the sphere are integrated over its volume from the
force density (M . grad) B and the torque density r x (M . grad) B + M x B,
with magnetisation M = m / V, and compared with the point-dipole values at
the centre. The sphere is placed close to a thick coil, in a field that
varies strongly across it.

Tolerance 1e-9 with the field run to quadrature convergence (the two are
equal exactly, because each component of B is harmonic outside the windings;
measured 1e-12), and 1e-5 for the engine's default settings.
"""

import numpy as np
import pytest

from fluxlab_engine import MagneticSphere, field_B, field_gradient, target_force, winding_clearance
from helpers import CONVERGED, bench_coil, sphere_quadrature

CASES = [
    # centre [m], direction of the moment
    ((0.0, 0.0, 0.035), (0.0, 0.0, 1.0)),
    ((0.012, -0.008, 0.03), (0.6, 0.0, 0.8)),
    ((0.066, 0.01, 0.004), (0.0, 1.0, 0.0)),
    ((0.012, 0.006, -0.004), (1.0, 2.0, -0.5)),
]


def _volume_integral(coil, ball, disc):
    nodes, weights = sphere_quadrature(ball.radius)
    pts = ball.position + nodes
    assert winding_clearance(coil, pts).min() > 0
    magnetisation = ball.moment * ball.moment_direction / ball.volume
    kwargs = {} if disc is None else {"disc": disc}
    density = np.einsum("i,nij->nj", magnetisation, field_gradient([coil], pts, **kwargs))
    force = (weights[:, None] * density).sum(axis=0)
    torque_density = np.cross(nodes, density) + np.cross(magnetisation, field_B([coil], pts, **kwargs))
    return force, (weights[:, None] * torque_density).sum(axis=0)


def test_quadrature_integrates_the_sphere():
    nodes, weights = sphere_quadrature(0.00635)
    assert weights.sum() == pytest.approx(4 / 3 * np.pi * 0.00635**3, rel=1e-13)
    second_moment = (weights[:, None, None] * nodes[:, :, None] * nodes[:, None, :]).sum(axis=0)
    np.testing.assert_allclose(second_moment, np.eye(3) * weights.sum() * 0.00635**2 / 5, rtol=1e-12, atol=1e-25)


@pytest.mark.parametrize("centre,direction", CASES)
def test_volume_integral_equals_point_dipole(centre, direction):
    coil = bench_coil()
    ball = MagneticSphere("b", centre, moment_direction=direction)
    point = target_force([coil], ball, disc=CONVERGED)
    assert not point.touches_winding
    force, torque = _volume_integral(coil, ball, CONVERGED)
    assert np.linalg.norm(force - point.force) < 1e-9 * np.linalg.norm(point.force)
    torque_scale = ball.moment * np.linalg.norm(point.B)
    assert np.linalg.norm(torque - point.torque) < 1e-9 * torque_scale


@pytest.mark.parametrize("centre,direction", CASES)
def test_volume_integral_equals_point_dipole_at_default_settings(centre, direction):
    coil = bench_coil()
    ball = MagneticSphere("b", centre, moment_direction=direction)
    point = target_force([coil], ball)
    force, torque = _volume_integral(coil, ball, None)
    assert np.linalg.norm(force - point.force) < 1e-5 * np.linalg.norm(point.force)
    assert np.linalg.norm(torque - point.torque) < 1e-5 * ball.moment * np.linalg.norm(point.B)


def test_a_sphere_overlapping_a_winding_is_not_a_point_dipole():
    """Why no value is given there: with copper inside the sphere the field is not harmonic over it."""
    coil = bench_coil()
    ball = MagneticSphere("b", (0.0245, 0.0, 0.0), moment_direction=(0, 0, 1))
    assert target_force([coil], ball).touches_winding
