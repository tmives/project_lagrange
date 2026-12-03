"""Gate G15: one coil above the ball carries its weight at the closed-form current.

The Stage 1 exit check. The ball (12.7 mm N42, free to turn) sits on the
axis of the coil above it, so its moment lies along the axis and the lift is
|m| |dB_z/dz|. With the closed-form on-axis gradient of a thick coil per
ampere, the balance current is

    I = M g / (|m| N |d b_z/dz|),    b_z = on-axis field per ampere-turn,

which is 5.67 A for the placeholder coil with its near face 5 mm above the
4 in workspace. At that current the engine's net force must vanish:
tolerance 1e-6 of the weight (adaptive default against a closed form;
measured 1e-8).
"""

import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import STANDARD_GRAVITY, MagneticSphere, presets, target_force
from fluxlab_engine.reference import analytic as ref


def closed_form_balance_current(coil, ball) -> float:
    z = float(np.dot(ball.position - coil.pose.position, coil.axis))
    gradient_per_ampere = ref.thick_coil_on_axis_dBz_dz(z, coil.inner_radius, coil.outer_radius, coil.length,
                                                        coil.turns, 1.0)
    return ball.mass * STANDARD_GRAVITY / (ball.moment * abs(gradient_per_ampere))


def test_default_ball_figures():
    ball = MagneticSphere("Ball", (0, 0, 0))
    assert ball.diameter == 0.0127 and ball.remanence == 1.30 and ball.density == 7500.0
    assert ball.volume == pytest.approx(np.pi * 0.0127**3 / 6, rel=1e-14)
    assert ball.moment == pytest.approx(1.30 * ball.volume / mu_0, rel=1e-14)
    assert ball.moment == pytest.approx(1.110, abs=5e-4)  # A m^2
    assert ball.mass == pytest.approx(8.04e-3, abs=5e-6)  # kg
    np.testing.assert_allclose(ball.weight(), [0, 0, -78.9e-3], atol=5e-5)  # N
    # The gradient that carries the weight does not depend on the ball's size.
    assert ball.lift_gradient() == pytest.approx(7500.0 * STANDARD_GRAVITY * mu_0 / 1.30, rel=1e-14)
    assert ball.lift_gradient() == pytest.approx(0.0711, abs=5e-5)  # T/m
    assert MagneticSphere("big", (0, 0, 0), diameter=0.03).lift_gradient() == pytest.approx(ball.lift_gradient())


def test_preset_places_the_cube_top_coil_above_the_default_ball():
    scene = presets.coil_above_ball()
    (coil,) = scene.coils
    np.testing.assert_allclose(coil.pose.position, [0, 0, 0.0708], atol=1e-12)
    np.testing.assert_allclose(coil.axis, [0, 0, -1], atol=1e-15)
    top = presets.six_coil_cube().coils[4]
    np.testing.assert_allclose(coil.pose.position, top.pose.position)
    assert scene.target is not None and scene.target.is_free
    np.testing.assert_allclose(scene.target.position, 0.0)
    for other in ("single", "opposing-pair", "helmholtz", "anti-helmholtz", "six-coil-cube"):
        assert presets.build_preset(other).target is None


def test_net_force_vanishes_at_the_closed_form_current():
    scene = presets.coil_above_ball()
    (coil,) = scene.coils
    ball = scene.target
    current = closed_form_balance_current(coil, ball)
    assert current == pytest.approx(5.67, abs=0.005)

    weight = np.linalg.norm(ball.weight())
    balanced = target_force([coil.with_drive(current=current)], ball)
    assert np.linalg.norm(balanced.net_force) < 1e-6 * weight
    assert balanced.force[2] == pytest.approx(weight, rel=1e-6)
    assert np.linalg.norm(balanced.B) == pytest.approx(2.20e-3, abs=5e-6)  # T at the ball

    # Either sign of the current balances a ball that is free to turn.
    assert np.linalg.norm(target_force([coil.with_drive(current=-current)], ball).net_force) < 1e-6 * weight

    # At the preset's 3 A the coil carries 3 / 5.67 of the weight and the ball falls.
    preset = target_force(scene.coils, ball)
    assert preset.force[2] / weight == pytest.approx(3.0 / current, rel=1e-6)
    assert preset.net_force[2] < 0

    # One percent more current and the ball rises.
    assert target_force([coil.with_drive(current=1.01 * current)], ball).net_force[2] == pytest.approx(
        0.01 * weight, rel=1e-4)


@pytest.mark.parametrize("height_mm,expected_A", [(0, 5.67), (20, 2.54), (40, 1.29)])
def test_balance_currents_of_the_feasibility_check(height_mm, expected_A):
    """The single-coil figures the plan was checked with (finite differences then, closed form now)."""
    scene = presets.coil_above_ball()
    (coil,) = scene.coils
    ball = MagneticSphere("Ball", (0, 0, height_mm * 1e-3))
    current = closed_form_balance_current(coil, ball)
    assert current == pytest.approx(expected_A, abs=0.006)
    assert np.linalg.norm(target_force([coil.with_drive(current=current)], ball).net_force) < 1e-6 * ball.mass * 9.80665
