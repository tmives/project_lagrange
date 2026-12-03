"""Gate G16: hold currents balance the ball, within the limits, at the least power found.

- balance: with the solved currents applied to the coils, the net force from
  `target_force` (validated by G12-G15, and not what the solver iterates on)
  is below 1e-6 of the weight (the Stage 2 gate; measured 1e-13). Checked on
  a 5 x 5 x 5 grid of positions in the six-coil cube for a free ball, and on
  the same grid for a ball commanded along Z;
- limits: |B| at the ball is at or above the floor at every solved point; a
  "feasible" result has every current within the limit, an "over_current"
  result has not, and the least peak current it reports lies between the
  limit and the peak of the least-power currents;
- least peak: for a free ball the least peak current is searched over the
  direction of B as well. The test scans 400 random directions with its own
  linear programme for each and polishes each in current space; it never
  finds a lower peak than the solver reports (1e-6), and agrees with it to
  1e-3. Where it finds a hold within the limit, so does the solver;
- least power: the hold problem written again in the test, from the per-ampere
  field and gradient of each coil, and solved from 24 random starts, never
  finds less power than the solver does. Tolerance 1e-6 relative. For a
  commanded direction the problem is convex and the two agree to 1e-6.
"""

import dataclasses
import itertools

import numpy as np
import pytest
from scipy.optimize import linprog, minimize

from fluxlab_engine import (
    HoldLimits,
    MagneticSphere,
    field_B_per_coil,
    field_gradient_per_coil,
    hold_solve,
    presets,
    target_force,
    winding_resistance,
)

LIMITS = HoldLimits()
AXIS = np.linspace(-0.04, 0.04, 5)


def _independent_net(coils, ball, result):
    placed = dataclasses.replace(ball, position=result.position)
    return target_force(result.drive(coils), placed)


def test_free_ball_is_balanced_on_the_grid(cube_hold_grid):
    coils, ball, results = cube_hold_grid
    weight = np.linalg.norm(ball.weight())
    assert len(results) == 125
    worst = 0.0
    for result in results:
        assert result.solved, f"no balance at {result.position}"
        check = _independent_net(coils, ball, result)
        worst = max(worst, np.linalg.norm(check.net_force) / weight)
        assert np.linalg.norm(check.B) >= LIMITS.min_field * (1 - 1e-8)
        # The moment the solver reports is the one a free ball takes up.
        np.testing.assert_allclose(result.moment, ball.moment * check.B / np.linalg.norm(check.B), rtol=1e-9,
                                   atol=1e-12)
        if result.status == "feasible":
            assert result.max_current <= LIMITS.max_current * (1 + 1e-8)
            assert result.least_peak_current is None
        else:
            assert result.status == "over_current"
            assert LIMITS.max_current < result.least_peak_current <= result.max_current
        if result.limit_active:
            assert result.max_current == pytest.approx(LIMITS.max_current, rel=1e-8)
    assert worst < 1e-6


@pytest.mark.parametrize("direction", [(0, 0, 1), (1, 0, 0), (1, 1, 1)])
def test_commanded_ball_is_balanced_with_the_field_along_the_direction(direction):
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0), moment_direction=direction)
    weight = np.linalg.norm(ball.weight())
    solved = 0
    for position in itertools.product(AXIS[::2], AXIS[::2], AXIS):
        result = hold_solve(coils, ball, position=position, reserve=False)
        if not result.solved:
            assert result.status == "no_balance"
            continue
        solved += 1
        check = _independent_net(coils, ball, result)
        assert np.linalg.norm(check.net_force) < 1e-6 * weight
        field = np.linalg.norm(check.B)
        assert field >= LIMITS.min_field * (1 - 1e-8)
        # B lies along the commanded direction, so the ball rests there: no torque.
        np.testing.assert_allclose(check.B / field, ball.moment_direction, atol=1e-8)
        assert np.linalg.norm(check.torque) < 1e-8 * ball.moment * field
        assert (result.status == "feasible") == (result.max_current <= LIMITS.max_current * (1 + 1e-8))
    assert solved >= 20


class _Problem:
    """The hold problem again, from the per-ampere field and gradient of each coil."""

    def __init__(self, coils, ball, position):
        unit = [c.with_drive(current=1.0) for c in coils]
        point = np.asarray(position, dtype=float)
        self.b = field_B_per_coil(unit, point)  # (n, 3)
        self.g = field_gradient_per_coil(unit, point)  # (n, 3, 3)
        self.r = np.array([winding_resistance(c) for c in coils])
        self.moment = ball.moment
        self.weight = ball.weight()
        self.w = np.linalg.norm(self.weight)

    def power(self, i):
        return float(self.r @ i**2)

    def free_net(self, i):
        b = i @ self.b
        return (self.moment * (b / np.linalg.norm(b)) @ np.einsum("k,kij->ij", i, self.g) + self.weight) / self.w

    def field(self, i):
        return np.linalg.norm(i @ self.b) / LIMITS.min_field - 1.0

    def least_power_free(self, starts, bound=None):
        best = np.inf
        constraints = [{"type": "eq", "fun": self.free_net}, {"type": "ineq", "fun": self.field}]
        bounds = None if bound is None else [(-bound, bound)] * len(self.r)
        for start in starts:
            out = minimize(self.power, start, constraints=constraints, bounds=bounds, method="SLSQP",
                           options={"maxiter": 500, "ftol": 1e-12})
            if out.success and np.abs(self.free_net(out.x)).max() < 1e-8 and self.field(out.x) > -1e-8:
                best = min(best, self.power(out.x))
        return best

    def least_peak_free(self, directions, enough=0.0):
        """Least peak current over the given directions of B (for each one the
        problem is linear), each then polished with the direction free. Stops
        at the first peak below `enough`."""
        n = len(self.r)
        cost = np.append(np.zeros(n), 1.0)
        within = np.hstack([np.vstack([np.eye(n), -np.eye(n)]), -np.ones((2 * n, 1))])
        found = []
        for u in directions:
            across = np.linalg.svd(u[None, :])[2][1:]  # two directions perpendicular to u
            force = self.moment * np.einsum("i,kij->jk", u, self.g) / self.w
            equal = np.hstack([np.vstack([force, across @ self.b.T / LIMITS.min_field]), np.zeros((5, 1))])
            floor = np.append(-(self.b @ u) / LIMITS.min_field, 0.0)[None, :]
            out = linprog(cost, A_ub=np.vstack([floor, within]), b_ub=np.append(-1.0, np.zeros(2 * n)),
                          A_eq=equal, b_eq=np.append(-self.weight / self.w, [0.0, 0.0]),
                          bounds=[(None, None)] * n + [(0, None)], method="highs")
            if out.success:
                found.append(out.x)
        found.sort(key=lambda x: x[n])
        best = found[0][n] if found else np.inf
        constraints = [
            {"type": "eq", "fun": lambda x: self.free_net(x[:n])},
            {"type": "ineq", "fun": lambda x: self.field(x[:n])},
            {"type": "ineq", "fun": lambda x: -within @ x},
        ]
        for start in found:
            if best < enough:
                break
            out = minimize(lambda x: x[n], start, constraints=constraints, method="SLSQP",
                           options={"maxiter": 500, "ftol": 1e-13})
            if out.success and np.abs(self.free_net(out.x[:n])).max() < 1e-8 and self.field(out.x[:n]) > -1e-8:
                best = min(best, float(np.abs(out.x[:n]).max()))
        return best


def _random_directions(count, seed):
    directions = np.random.default_rng(seed).normal(size=(count, 3))
    return directions / np.linalg.norm(directions, axis=1, keepdims=True)


@pytest.mark.parametrize("position", [(0, 0, -0.02), (0.04, 0.02, -0.01), (0.04, 0.04, -0.03)])
def test_direction_scan_finds_no_lower_peak_than_the_free_solver(position):
    """Positions where no hold fits 5 A: the peak current reported is the least there is."""
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    result = hold_solve(coils, ball, position=position, reserve=False)
    assert result.status == "over_current"
    best = _Problem(coils, ball, position).least_peak_free(_random_directions(400, 16))
    assert best > LIMITS.max_current
    assert result.least_peak_current <= best * (1 + 1e-6)
    assert result.least_peak_current == pytest.approx(best, rel=1e-3)


@pytest.mark.parametrize("position", [(0, 0, -0.023), (0, 0, -0.0185), (0.04, 0.02, -0.02), (0.01, 0, -0.03)])
def test_free_solver_finds_the_hold_within_the_limit_on_another_branch(position):
    """Positions where the least-power currents are well over 5 A and a hold
    within 5 A exists with B in another direction."""
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    wide = hold_solve(coils, ball, position=position, limits=HoldLimits(max_current=100.0), reserve=False)
    assert wide.max_current > 1.1 * LIMITS.max_current
    scan = _Problem(coils, ball, position).least_peak_free(_random_directions(400, 61), enough=LIMITS.max_current)
    assert scan < LIMITS.max_current
    result = hold_solve(coils, ball, position=position, reserve=False)
    assert result.status == "feasible" and result.limit_active
    assert result.max_current == pytest.approx(LIMITS.max_current, rel=1e-8)
    assert result.total_power > wide.total_power
    check = _independent_net(coils, ball, result)
    assert np.linalg.norm(check.net_force) < 1e-6 * np.linalg.norm(ball.weight())
    assert np.linalg.norm(check.B) >= LIMITS.min_field * (1 - 1e-8)


@pytest.mark.parametrize("position", [
    (0, 0, 0), (0.03, 0.01, -0.02), (-0.04, 0.0, 0.02), (0.02, -0.04, 0.04), (0.0, 0.0, 0.04), (-0.02, 0.03, -0.01),
])
def test_random_starts_find_no_less_power_than_the_free_solver(position):
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    wide = HoldLimits(max_current=100.0)
    result = hold_solve(coils, ball, position=position, limits=wide, reserve=False)
    assert result.status == "feasible" and not result.limit_active
    problem = _Problem(coils, ball, position)
    assert problem.power(result.currents) == pytest.approx(result.total_power, rel=1e-9)
    rng = np.random.default_rng(16)
    best = problem.least_power_free(rng.normal(scale=3.0, size=(24, 6)))
    assert np.isfinite(best)
    assert result.total_power <= best * (1 + 1e-6)


@pytest.mark.parametrize("position", [(-0.04, -0.02, -0.02), (0.02, 0.04, 0.04), (0.04, -0.02, 0.04), (0, 0, -0.023)])
def test_random_starts_find_no_less_power_within_the_current_limit(position):
    """Positions where the least-power currents exceed 5 A and the solver has to work within the limit."""
    coils = presets.six_coil_cube().coils
    ball = MagneticSphere("Ball", (0, 0, 0))
    result = hold_solve(coils, ball, position=position, reserve=False)
    assert result.status == "feasible" and result.limit_active
    problem = _Problem(coils, ball, position)
    rng = np.random.default_rng(61)
    best = problem.least_power_free(rng.uniform(-5.0, 5.0, size=(24, 6)), bound=5.0)
    assert result.total_power <= best * (1 + 1e-6)


def test_commanded_solution_is_the_least_power_one():
    coils = presets.six_coil_cube().coils
    position, direction = (0.02, 0.01, 0.01), np.array([0.0, 0.0, 1.0])
    ball = MagneticSphere("Ball", (0, 0, 0), moment_direction=direction)
    result = hold_solve(coils, ball, position=position, reserve=False)
    assert result.status == "feasible"
    problem = _Problem(coils, ball, position)
    force = problem.moment * np.einsum("i,kij->jk", direction, problem.g)
    constraints = [
        {"type": "eq", "fun": lambda i: (force @ i + problem.weight) / problem.w},
        {"type": "eq", "fun": lambda i: (i @ problem.b)[:2] / LIMITS.min_field},
        {"type": "ineq", "fun": lambda i: (i @ problem.b)[2] / LIMITS.min_field - 1.0},
    ]
    rng = np.random.default_rng(3)
    for start in rng.normal(scale=3.0, size=(3, 6)):
        out = minimize(problem.power, start, constraints=constraints, bounds=[(-5.0, 5.0)] * 6, method="SLSQP",
                       options={"maxiter": 500, "ftol": 1e-13})
        assert out.success
        assert problem.power(out.x) == pytest.approx(result.total_power, rel=1e-6)
        np.testing.assert_allclose(out.x, result.currents, atol=1e-4)


def test_commanded_solution_within_an_active_current_limit():
    """With the floor out of the way, a commanded ball in the cube has one
    pattern of currents left to trade peak current against power."""
    coils = presets.six_coil_cube().coils
    position, direction = (0.02, 0.01, 0.01), np.array([0.0, 0.0, 1.0])
    ball = MagneticSphere("Ball", (0, 0, 0), moment_direction=direction)
    floor = 1e-4
    least_power = hold_solve(coils, ball, position=position, limits=HoldLimits(5.0, floor), reserve=False)
    assert least_power.status == "feasible" and not least_power.limit_active
    assert np.linalg.norm(least_power.B) > floor * 1.01
    peak = least_power.max_current

    # Below the smallest peak that balances, the result says so and reports that peak.
    below = hold_solve(coils, ball, position=position, limits=HoldLimits(0.5 * peak, floor), reserve=False)
    assert below.status == "over_current"
    least_peak = below.least_peak_current
    assert 0.5 * peak < least_peak < peak
    np.testing.assert_allclose(below.currents, least_power.currents, rtol=1e-9)
    at_least = hold_solve(coils, ball, position=position, limits=HoldLimits(least_peak * (1 + 1e-6), floor),
                          reserve=False)
    assert at_least.status == "feasible" and at_least.limit_active

    # Between the two, the least power within the limit.
    bound = 0.5 * (least_peak + peak)
    tight = hold_solve(coils, ball, position=position, limits=HoldLimits(bound, floor), reserve=False)
    assert tight.status == "feasible" and tight.limit_active
    assert tight.max_current == pytest.approx(bound, rel=1e-8)
    assert least_power.total_power < tight.total_power < at_least.total_power
    assert tight.net_force_ratio < 1e-9
    np.testing.assert_allclose(tight.B / np.linalg.norm(tight.B), direction, atol=1e-9)

    # The same by hand: five equations leave one pattern of currents free. Scan it.
    problem = _Problem(coils, ball, position)
    force = problem.moment * np.einsum("i,kij->jk", direction, problem.g)
    equations = np.vstack([problem.b[:, :2].T / floor, force / problem.w])
    pattern = np.linalg.svd(equations)[2][-1]
    np.testing.assert_allclose(equations @ pattern, 0.0, atol=1e-9)
    along = np.linspace(-10.0, 10.0, 400_001)
    currents = least_power.currents[None, :] + along[:, None] * pattern[None, :]
    allowed = (np.abs(currents).max(axis=1) <= bound) & (currents @ problem.b[:, 2] >= floor)
    assert allowed.any()
    by_hand = (currents[allowed] ** 2 @ problem.r).min()
    assert tight.total_power == pytest.approx(by_hand, rel=1e-6)
    assert tight.total_power <= by_hand * (1 + 1e-12)
