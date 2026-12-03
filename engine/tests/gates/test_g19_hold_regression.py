"""Gate G19: hold figures of the six-coil cube and of one coil, as a regression.

These are the numbers the plan was checked with (ADR 0003, "Evidence"),
recomputed by the engine: closed-form gradients instead of differences, and
a search that also works within the current limit. They are pinned so that a
change to the solver, the copper model or the presets shows up. Default ball
(12.7 mm N42), placeholder coils (200 turns, fill 0.6), 5 A, 0.5 mT.

Centre of the cube, free ball: B = 0.5 mT along +Z; the four side coils
0.945 A each, the top coil -2.533 A, the bottom coil -1.247 A; 5.56 W;
stiffness -2.452, -2.452, -0.704 N/m; time constant 57.3 ms. The earlier
finite-difference check gave 2.53 A, 5.5 W and 57 ms.

One coil above the ball: 5.6706 A (closed form, gate G15), 15.5 W, 2.20 mT,
stable sideways (+0.915 N/m) and unstable vertically (-3.103 N/m, 50.9 ms).

5 x 5 x 5 grid, +-40 mm: every position has a balance; 124 are within 5 A,
16 of those only with a coil at the limit; at (0, 0, -20 mm) the least peak
current is 5.23 A (6.46 A at least power). Power: median 9.2 W, 0.64 W to
32 W. Time constant: 9.7 ms to 68 ms.
"""

import numpy as np
import pytest

from fluxlab_engine import STANDARD_GRAVITY, MagneticSphere, hold_solve, presets
from fluxlab_engine.reference import analytic as ref


def test_cube_centre_free():
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    weight = np.linalg.norm(ball.weight())
    result = hold_solve(coils, ball)
    assert result.status == "feasible" and not result.limit_active
    np.testing.assert_allclose(result.currents, [0.9451, 0.9451, 0.9451, 0.9451, -2.5334, -1.2470], atol=2e-4)
    assert result.max_current == pytest.approx(2.5334, abs=2e-4)
    assert result.total_power == pytest.approx(5.559, abs=2e-3)
    np.testing.assert_allclose(result.B, [0, 0, 5e-4], atol=1e-9)
    np.testing.assert_allclose(result.power, [0.4300, 0.4300, 0.4300, 0.4300, 3.0901, 0.7486], atol=5e-4)
    np.testing.assert_allclose(result.stiffness.eigenvalues, [-2.4523, -2.4523, -0.7039], atol=5e-4)
    assert result.stiffness.trace == pytest.approx(-5.6084, abs=5e-4)
    assert result.stiffness.time_constant == pytest.approx(57.27e-3, abs=2e-5)
    assert abs(result.stiffness.unstable_direction[2]) < 1e-6  # it leaves sideways
    # Force per ampere: with the ball's direction frozen only along Z; all directions once it turns.
    direct, _ = result.authority.direct_principal
    turning, _ = result.authority.turning_principal
    np.testing.assert_allclose(direct / weight, [0.3054, 0, 0], atol=2e-4)
    np.testing.assert_allclose(turning / weight, [0.5496, 0.5496, 0.3054], atol=2e-4)
    # Reserve: the best found is 1.58 of the weight (edge diagonals in the horizontal plane).
    assert result.reserve.force / weight == pytest.approx(1.575, abs=0.03)
    np.testing.assert_allclose(result.reserve.forces[:6] / weight, [2.519, 2.519, 2.519, 2.519, 2.300, 4.300],
                               atol=0.03)
    np.testing.assert_allclose(result.reserve.frozen[:6] / weight, [0, 0, 0, 0, 2.527, 4.527], atol=2e-3)


def test_cube_centre_commanded_vertical_is_the_same_hold():
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0), moment_direction=(0, 0, 1))
    result = hold_solve(coils, ball)
    assert result.status == "feasible" and result.orientation == "commanded"
    np.testing.assert_allclose(result.currents, [0.9451, 0.9451, 0.9451, 0.9451, -2.5334, -1.2470], atol=2e-4)
    assert result.total_power == pytest.approx(5.559, abs=2e-3)
    sideways = hold_solve(coils, MagneticSphere("Ball", (0, 0, 0), moment_direction=(1, 0, 0)))
    assert sideways.status == "no_balance"  # a horizontal ball at the centre cannot be lifted


def test_single_coil_above_the_ball():
    scene = presets.coil_above_ball()
    result = hold_solve(scene.coils, scene.target, near=[c.current for c in scene.coils])
    assert result.status == "over_current"
    coil, ball = scene.coils[0], scene.target
    gradient_per_ampere = ref.thick_coil_on_axis_dBz_dz(
        float(np.dot(ball.position - coil.pose.position, coil.axis)), coil.inner_radius, coil.outer_radius,
        coil.length, coil.turns, 1.0)
    expected = ball.mass * STANDARD_GRAVITY / (ball.moment * abs(gradient_per_ampere))
    assert result.currents[0] == pytest.approx(expected, rel=1e-6)
    assert result.currents[0] == pytest.approx(5.6706, abs=1e-4)
    assert result.least_peak_current == pytest.approx(expected, rel=1e-6)
    assert result.total_power == pytest.approx(15.48, abs=0.01)
    assert np.linalg.norm(result.B) == pytest.approx(2.204e-3, abs=1e-6)
    np.testing.assert_allclose(result.stiffness.eigenvalues, [-3.1027, 0.9152, 0.9152], atol=5e-4)
    np.testing.assert_allclose(np.abs(result.stiffness.unstable_direction), [0, 0, 1], atol=1e-6)
    assert result.stiffness.time_constant == pytest.approx(50.92e-3, abs=2e-5)


def test_grid_of_the_exit_check(cube_hold_grid):
    _, _, results = cube_hold_grid
    status = [r.status for r in results]
    assert status.count("feasible") == 124 and status.count("over_current") == 1
    assert sum(r.limit_active for r in results) == 16
    (over,) = [r for r in results if r.status == "over_current"]
    np.testing.assert_allclose(over.position, [0, 0, -0.02], atol=1e-12)
    assert over.max_current == pytest.approx(6.462, abs=2e-3)
    assert over.least_peak_current == pytest.approx(5.2345, abs=5e-4)
    assert over.over_limit.tolist() == [False, False, False, False, True, False]
    power = np.array([r.total_power for r in results])
    assert np.median(power) == pytest.approx(9.22, abs=0.02)
    assert power.max() == pytest.approx(32.05, abs=0.02)
    assert power.min() == pytest.approx(0.644, abs=0.002)
    tau = np.array([r.stiffness.time_constant for r in results])
    assert tau.min() == pytest.approx(9.7e-3, abs=1e-4) and tau.max() == pytest.approx(68.4e-3, abs=1e-4)
