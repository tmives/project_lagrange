"""Gate G17: second derivatives of B, and the stiffness of a held ball.

- second derivatives: closed form on the axis of a filament loop,
  d2B_z/dz2 = (3 mu0 I R^2 / 2) (4 z^2 - R^2) / (R^2 + z^2)^(7/2), tolerance
  1e-6 of the peak (measured 1.5e-7); off axis, fourth-order differences of
  the converged gradient (validated by G12) with a different step, tolerance
  1e-5 of the largest entry (measured 4e-7); the symmetry in all three indices
  and the zero traces that a field without sources has, tolerance 1e-12;
- stiffness: K against fourth-order second differences of the energy
  U = -|m| |B| built from the converged field alone (validated by G1-G8; no
  gradient, no second derivative), at solved hold points in the six-coil
  cube. Tolerance 1e-5 of the largest entry (measured 7e-7);
- Earnshaw: trace K <= 0 at every solved point of the grid, and equal to
  -|m| (|G|^2 - |G^T u|^2) / |B|, which is what is left of the Laplacian of
  |B| when every component of B is harmonic. Tolerance 1e-9;
- the unstable direction and time constant are those of the most negative
  eigenvalue, and the ball does leave along it: the net force a small step
  away from the hold point is -K times the step, tolerance 1e-3.
"""

import dataclasses

import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import (
    CircularCoil,
    MagneticSphere,
    field_B,
    field_gradient,
    field_hessian,
    field_hessian_per_coil,
    hold_solve,
    presets,
    target_force,
    winding_clearance,
)
from helpers import CONVERGED, bench_coil


def test_on_the_axis_of_a_loop_matches_closed_form():
    radius, current = 0.05, 40.0
    loop = CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), radius, current=current)
    z = np.linspace(-0.15, 0.15, 61)
    pts = np.column_stack([np.zeros_like(z), np.zeros_like(z), z])
    h = field_hessian([loop], pts)
    expected = 1.5 * mu_0 * current * radius**2 * (4 * z**2 - radius**2) / (radius**2 + z**2) ** 3.5
    scale = np.abs(expected).max()
    assert np.abs(h[:, 2, 2, 2] - expected).max() / scale < 1e-6
    # Axial symmetry and zero traces fix the rest on the axis.
    assert np.abs(h[:, 0, 0, 2] + expected / 2).max() / scale < 1e-6
    assert np.abs(h[:, 1, 1, 2] + expected / 2).max() / scale < 1e-6
    assert np.abs(h[:, 0, 1, 2]).max() / scale < 1e-10


def test_matches_differences_of_the_converged_gradient():
    coil = bench_coil(position=(0.01, -0.02, 0.005), axis=(1, 2, 2))
    rng = np.random.default_rng(17)
    pts = coil.pose.position + rng.uniform(-0.12, 0.12, size=(60, 3))
    clearance = winding_clearance(coil, pts)
    keep = clearance > 0.008
    pts, clearance = pts[keep], clearance[keep]
    assert len(pts) > 30
    h = field_hessian([coil], pts)
    step = clearance / 80
    reference = np.empty_like(h)
    for axis in range(3):
        d = np.zeros((len(pts), 3))
        d[:, axis] = step

        def g(p):
            return field_gradient([coil], p, CONVERGED)

        reference[..., axis] = (-g(pts + 2 * d) + 8 * g(pts + d) - 8 * g(pts - d) + g(pts - 2 * d)) / (
            12 * step[:, None, None])
    scale = np.abs(reference).reshape(len(pts), -1).max(axis=1)
    error = np.abs(h - reference).reshape(len(pts), -1).max(axis=1) / scale
    assert error.max() < 1e-5


def test_is_symmetric_trace_free_and_superposes():
    coils = presets.six_coil_cube(drive_mode="gradient").coils
    rng = np.random.default_rng(71)
    pts = rng.uniform(-0.04, 0.04, size=(20, 3))
    h = field_hessian(coils, pts)
    scale = np.abs(h).max()
    for order in ("ilj", "jil", "lji"):
        assert np.abs(h - np.einsum(f"nijl->n{order}", h)).max() < 1e-12 * scale
    assert np.abs(np.einsum("niil->nl", h)).max() < 1e-12 * scale
    per_coil = field_hessian_per_coil(coils, pts)
    assert per_coil.shape == (6, 20, 3, 3, 3)
    np.testing.assert_allclose(per_coil.sum(axis=0), h, atol=1e-12 * scale)
    # Linear in the current, zero for a disabled coil, any leading shape.
    double = [c.with_drive(current=2 * c.current) for c in coils]
    np.testing.assert_allclose(field_hessian(double, pts), 2 * h, atol=1e-12 * scale)
    off = [dataclasses.replace(c, enabled=False) for c in coils]
    assert not field_hessian(off, pts).any()
    assert field_hessian(coils, pts.reshape(4, 5, 3)).shape == (4, 5, 3, 3, 3)
    assert field_hessian(coils, pts[0]).shape == (3, 3, 3)


def _energy_second_differences(coils, point, moment, step):
    """d2/dx2 of U = -|m| |B| by fourth-order central differences of the converged field."""
    def energy(p):
        return -moment * np.linalg.norm(field_B(coils, p, CONVERGED), axis=-1)

    def cross(a, u, v):
        return (energy(point + a * (u + v)) - energy(point + a * (u - v))
                - energy(point - a * (u - v)) + energy(point - a * (u + v)))

    k = np.zeros((3, 3))
    e = np.eye(3) * step
    for i in range(3):
        k[i, i] = (-energy(point + 2 * e[i]) + 16 * energy(point + e[i]) - 30 * energy(point)
                   + 16 * energy(point - e[i]) - energy(point - 2 * e[i])) / (12 * step**2)
        for j in range(i + 1, 3):
            k[i, j] = k[j, i] = (16 * cross(1, e[i], e[j]) - cross(2, e[i], e[j])) / (48 * step**2)
    return k


@pytest.mark.parametrize("position", [
    (0, 0, 0), (0.03, 0.01, -0.02), (0.02, -0.03, 0.035), (-0.04, 0.0, 0.02), (0.0, 0.0, 0.04), (-0.01, 0.04, -0.04),
])
def test_stiffness_matches_second_differences_of_the_energy(position):
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    result = hold_solve(coils, ball, position=position, reserve=False)
    assert result.solved
    reference = _energy_second_differences(result.drive(coils), np.array(position, dtype=float), ball.moment, 1.25e-4)
    scale = np.abs(reference).max()
    assert np.abs(result.stiffness.matrix - reference).max() / scale < 1e-5
    np.testing.assert_allclose(result.stiffness.eigenvalues, np.linalg.eigvalsh(reference), atol=1e-5 * scale)


def test_trace_is_never_positive(cube_hold_grid):
    coils, ball, results = cube_hold_grid
    for result in results:
        stiffness = result.stiffness
        assert stiffness.trace <= 0
        assert stiffness.eigenvalues[0] < 0 and stiffness.n_unstable >= 1
        np.testing.assert_allclose(stiffness.matrix, stiffness.matrix.T, atol=1e-15)
        # The Laplacian of |B| where each component of B is harmonic.
        gradient = field_gradient(result.drive(coils), result.position)
        field = np.linalg.norm(result.B)
        unit = result.B / field
        expected = -ball.moment * (np.sum(gradient**2) - np.sum((unit @ gradient) ** 2)) / field
        assert stiffness.trace == pytest.approx(expected, rel=1e-9)
        assert stiffness.time_constant == pytest.approx(np.sqrt(ball.mass / -stiffness.eigenvalues[0]), rel=1e-12)
        np.testing.assert_allclose(stiffness.matrix @ stiffness.unstable_direction,
                                   stiffness.eigenvalues[0] * stiffness.unstable_direction,
                                   atol=1e-9 * abs(stiffness.eigenvalues[0]))


def test_commanded_and_free_report_the_same_stiffness_at_the_same_currents():
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    position = (0.01, -0.02, 0.015)
    free = hold_solve(coils, ball, position=position, reserve=False)
    commanded = hold_solve(coils, dataclasses.replace(ball, moment_direction=free.B), position=position,
                           reserve=False)
    np.testing.assert_allclose(commanded.stiffness.matrix, free.stiffness.matrix,
                               atol=1e-4 * np.abs(free.stiffness.matrix).max())


@pytest.mark.parametrize("position", [(0, 0, 0), (0.02, -0.03, 0.035)])
def test_the_ball_leaves_along_the_unstable_direction(position):
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    result = hold_solve(coils, ball, position=position, reserve=False)
    driven = result.drive(coils)
    stiffness = result.stiffness
    step = 5e-6
    for direction in (stiffness.unstable_direction, stiffness.eigenvectors[2], np.array([0.6, 0.0, 0.8])):
        moved = dataclasses.replace(ball, position=np.asarray(position) + step * direction)
        net = target_force(driven, moved).net_force
        np.testing.assert_allclose(net, -stiffness.matrix @ direction * step,
                                   atol=1e-3 * np.abs(stiffness.eigenvalues).max() * step)
    # Along the unstable direction the force points the way the ball moved.
    moved = dataclasses.replace(ball, position=np.asarray(position) + step * stiffness.unstable_direction)
    assert target_force(driven, moved).net_force @ stiffness.unstable_direction > 0
