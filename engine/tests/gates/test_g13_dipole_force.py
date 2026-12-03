"""Gate G13: force and torque on a point dipole.

References:

- closed form: a dipole on the axis of a filament loop, moment along the
  axis, F_z = m dB_z/dz = -3 mu0 m I R^2 z / (2 (R^2 + z^2)^(5/2)).
  Tolerance 1e-12 (closed forms both sides);
- Newton's third law, for a dipole anywhere near a loop and pointing
  anywhere: the force on the dipole is minus the force its own field exerts
  on the loop, I dl x B_dipole integrated around the wire, and the torques
  of the pair about a common point cancel. That integral uses the dipole
  field and the Lorentz force only: no loop field, no gradient. Tolerance
  1e-10 (720-point periodic trapezoid rule; measured 1e-13);
- for a sphere that is free to turn, F = |m| grad|B|, against fourth-order
  differences of |B| of the validated field. Tolerance 1e-7 of |m| |grad B|
  (the stencil; measured 2e-9).

Linearity in the currents, the per-coil breakdown and the actuation matrix
are exact identities (tolerance 1e-12).
"""

import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import (
    CircularCoil,
    MagneticSphere,
    actuation,
    dipole_force,
    dipole_torque,
    field_B,
    field_gradient,
    presets,
    target_force,
    winding_clearance,
)
from fluxlab_engine.reference import analytic as ref
from helpers import CONVERGED, bench_coil, loop_reaction, numerical_jacobian_4th

R, CURRENT = 0.05, 40.0
MOMENT = 1.11


def _loop():
    return CircularCoil.filament("L", (0, 0, 0), (0, 0, 1), R, current=CURRENT)


def test_coaxial_dipole_on_the_loop_axis_matches_closed_form():
    z = np.linspace(-0.2, 0.2, 201)
    pts = np.column_stack([np.zeros_like(z), np.zeros_like(z), z])
    ball = MagneticSphere("b", (0, 0, 0), measured_moment=MOMENT, moment_direction=(0, 0, 1))
    result = target_force([_loop()], ball, pts)
    expected = ref.loop_dipole_axial_force(z, R, CURRENT, MOMENT)
    assert expected[np.argmax(np.abs(expected))] == pytest.approx(
        -3 * mu_0 * MOMENT * CURRENT * R**2 * z[np.argmax(np.abs(expected))]
        / (2 * (R**2 + z[np.argmax(np.abs(expected))] ** 2) ** 2.5), rel=1e-14)
    scale = np.abs(expected).max()
    assert np.abs(result.force[:, 2] - expected).max() / scale < 1e-12
    assert np.abs(result.force[:, :2]).max() / scale < 1e-15
    # Moment along B on the axis: no torque.
    assert np.abs(result.torque).max() < 1e-15 * MOMENT * np.abs(result.B).max()


def test_force_and_torque_on_the_dipole_balance_those_on_the_loop():
    rng = np.random.default_rng(41)
    worst_force = worst_torque = 0.0
    for _ in range(60):
        position = rng.uniform(-2 * R, 2 * R, 3)
        rho = np.hypot(position[0], position[1])
        if np.hypot(rho - R, position[2]) < 0.3 * R:
            continue
        direction = rng.normal(size=3)
        moment = MOMENT * direction / np.linalg.norm(direction)
        b = field_B([_loop()], position)
        force = dipole_force(moment, field_gradient([_loop()], position))
        torque = dipole_torque(moment, b)
        loop_force, loop_torque = loop_reaction(R, CURRENT, position, moment)

        worst_force = max(worst_force, np.linalg.norm(force + loop_force) / np.linalg.norm(force))
        # Torques about the origin: on the dipole, its own plus that of the force on it.
        total = torque + np.cross(position, force) + loop_torque
        worst_torque = max(worst_torque, np.linalg.norm(total) / (np.linalg.norm(torque) + np.linalg.norm(loop_torque)))
    assert worst_force < 1e-10
    assert worst_torque < 1e-10


def test_free_sphere_force_is_moment_times_gradient_of_field_magnitude():
    coils = [bench_coil((0, 0, 0.07), (0, 0, -1)), bench_coil((0.08, 0.01, 0), (1, 0.3, 0), current=-2.0)]
    rng = np.random.default_rng(42)
    pts = rng.uniform(-0.04, 0.04, size=(200, 3))
    ball = MagneticSphere("b", (0, 0, 0))
    result = target_force(coils, ball, pts, disc=CONVERGED)

    def magnitude(p):
        return np.linalg.norm(field_B(coils, p, CONVERGED), axis=-1, keepdims=True)

    # A small step: |B| varies quickly near a weak-field point of the sample.
    grad_magnitude = numerical_jacobian_4th(magnitude, pts, 3e-5)[:, 0, :]
    expected = ball.moment * grad_magnitude
    # Scale: the largest force that gradient could give, |m| |grad B|. (The
    # force itself passes through zero where |B| is stationary.)
    scale = ball.moment * np.linalg.norm(result.gradient, axis=(1, 2))
    assert np.max(np.linalg.norm(result.force - expected, axis=1) / scale) < 1e-7

    # The moment lies along B, so there is no torque.
    b_hat = result.B / np.linalg.norm(result.B, axis=1, keepdims=True)
    np.testing.assert_allclose(result.moment, ball.moment * b_hat, rtol=1e-14)
    assert np.abs(result.torque).max() < 1e-12 * ball.moment * np.linalg.norm(result.B, axis=1).max()
    assert not result.orientation_undefined.any()


def test_fixed_moment_torque_is_m_cross_B():
    coil = bench_coil((0, 0, 0.07), (0, 0, -1))
    ball = MagneticSphere("b", (0.01, 0.02, 0.0), moment_direction=(1, 0, 0))
    result = target_force([coil], ball)
    b = field_B([coil], ball.position)
    np.testing.assert_allclose(result.torque, np.cross(ball.moment * np.array([1.0, 0, 0]), b), rtol=1e-12)
    assert np.linalg.norm(result.torque) > 0


def test_fixed_moment_force_is_linear_in_the_currents_and_matches_the_actuation_matrix():
    scene = presets.six_coil_cube()
    coils = [c.with_drive(enabled=k != 3) for k, c in enumerate(scene.coils)]
    currents = np.array([1.5, -2.0, 0.7, 9.9, -3.2, 2.4])
    driven = [c.with_drive(current=i) for c, i in zip(coils, currents, strict=True)]
    point = np.array([0.012, -0.02, 0.015])
    direction = np.array([0.3, -0.5, 0.8]) / np.linalg.norm([0.3, -0.5, 0.8])
    ball = MagneticSphere("b", point, moment_direction=direction)

    result = target_force(driven, ball)
    a = actuation(coils, point, ball.moment * direction)
    assert a.field.shape == a.force.shape == (3, 6)
    assert np.all(a.field[:, 3] == 0) and np.all(a.force[:, 3] == 0)
    b, force = a.at(currents)
    np.testing.assert_allclose(b, result.B, rtol=1e-12)
    np.testing.assert_allclose(force, result.force, rtol=1e-12, atol=1e-15 * np.abs(result.force).max())

    np.testing.assert_allclose(result.per_coil_force.sum(axis=0), result.force, rtol=1e-12,
                               atol=1e-15 * np.abs(result.force).max())
    assert np.all(result.per_coil_force[3] == 0)
    doubled = target_force([c.with_drive(current=2 * c.current) for c in driven], ball)
    np.testing.assert_allclose(doubled.force, 2 * result.force, rtol=1e-12)


def test_free_sphere_force_scales_with_the_size_of_the_current_not_its_sign():
    """|B| does not change when every current is reversed: the ball turns over and is pulled the same way."""
    scene = presets.coil_above_ball()
    ball = scene.target
    forward = target_force(scene.coils, ball)
    reversed_ = target_force([c.with_drive(current=-c.current) for c in scene.coils], ball)
    np.testing.assert_allclose(reversed_.force, forward.force, rtol=1e-12, atol=1e-18)
    np.testing.assert_allclose(reversed_.moment, -forward.moment, rtol=1e-12, atol=1e-18)
    assert forward.force[2] > 0  # toward the coil above


def test_per_coil_forces_of_a_free_sphere_add_up_to_the_total():
    scene = presets.six_coil_cube()
    ball = MagneticSphere("b", (0.01, 0.02, -0.015))
    result = target_force(scene.coils, ball)
    np.testing.assert_allclose(result.per_coil_force.sum(axis=0), result.force, rtol=1e-12,
                               atol=1e-15 * np.abs(result.per_coil_force).max())


def test_free_sphere_at_a_field_null_has_no_direction_and_no_force_value():
    scene = presets.opposing_pair()
    ball = MagneticSphere("b", (0, 0, 0))
    result = target_force(scene.coils, ball)
    assert result.orientation_undefined
    assert np.all(np.isnan(result.force)) and np.all(np.isnan(result.net_force))
    assert np.all(result.moment == 0) and np.all(result.torque == 0)
    # With a set direction the same point has a force: the gradient is not zero there.
    fixed = target_force(scene.coils, MagneticSphere("b", (0, 0, 0), moment_direction=(0, 0, 1)))
    assert not fixed.orientation_undefined and abs(fixed.force[2]) > 1e-3


def test_no_active_source_means_zero_force_not_an_unknown_one():
    coil = bench_coil((0, 0, 0.07))
    ball = MagneticSphere("b", (0, 0, 0))
    for coils in ([coil.with_drive(enabled=False)], [coil.with_drive(current=0.0)], []):
        result = target_force(coils, ball)
        assert not result.orientation_undefined
        assert np.all(result.force == 0)
        np.testing.assert_allclose(result.net_force, ball.weight())


def test_sphere_touching_a_winding_is_reported():
    coil = bench_coil()
    ball = MagneticSphere("b", (0, 0, 0))  # radius 6.35 mm
    pts = np.array([[0, 0, 0], [0.03 - 0.007, 0, 0], [0.03 - 0.006, 0, 0], [0.04, 0, 0], [0, 0, 0.015 + 0.0064]])
    result = target_force([coil], ball, pts)
    np.testing.assert_array_equal(result.touches_winding, [False, False, True, True, False])
    np.testing.assert_array_equal(result.touches_winding, winding_clearance(coil, pts) < ball.radius)
    assert not (result.reduced_accuracy & result.touches_winding).any()
    # A disabled coil is not a source and is not checked.
    assert not target_force([coil.with_drive(enabled=False)], ball, pts).touches_winding.any()


def test_include_restricts_the_sources_and_cache_gives_the_same_numbers():
    from fluxlab_engine import BasisCache

    scene = presets.six_coil_cube()
    ball = MagneticSphere("b", (0.01, 0.0, 0.02))
    pts = np.random.default_rng(43).uniform(-0.04, 0.04, size=(20, 3))
    only = target_force(scene.coils, ball, pts, include=[4])
    np.testing.assert_allclose(only.force, target_force([scene.coils[4]], ball, pts).force, rtol=1e-13)
    assert only.contributing == (4,)

    cache = BasisCache()
    first = target_force(scene.coils, ball, pts, cache=cache)
    assert cache.misses == 6 and cache.hits == 0
    again = target_force([c.with_drive(current=1.0) for c in scene.coils], ball, pts, cache=cache)
    assert cache.misses == 6 and cache.hits == 6
    np.testing.assert_allclose(first.force, target_force(scene.coils, ball, pts).force, rtol=1e-13)
    assert again.force.shape == (20, 3)
