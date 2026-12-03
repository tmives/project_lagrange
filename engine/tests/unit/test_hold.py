import dataclasses

import numpy as np
import pytest

from fluxlab_engine import (
    BasisCache,
    CircularCoil,
    HoldLimits,
    MagneticSphere,
    ball_stiffness,
    hold_solve,
    presets,
    reserve_directions,
    target_force,
    winding_resistance,
)

CUBE = presets.six_coil_cube().coils
BALL = MagneticSphere("Ball", (0, 0, 0))
WEIGHT = float(np.linalg.norm(BALL.weight()))


def _only(*enabled):
    return tuple(dataclasses.replace(c, enabled=k in enabled) for k, c in enumerate(CUBE))


def test_limits_default_to_the_adr_and_are_validated():
    limits = HoldLimits()
    assert limits.max_current == 5.0 and limits.min_field == 5e-4
    for kwargs in ({"max_current": 0.0}, {"max_current": -1.0}, {"min_field": 0.0},
                   {"min_field": float("nan")}, {"max_current": float("inf")}):
        with pytest.raises(ValueError):
            HoldLimits(**kwargs)
    # The peak current is the hold's own limit unless it is given, and never below it.
    assert limits.peak_current is None and limits.reserve_current == 5.0 and limits.for_reserve() is limits
    brief = HoldLimits(4.0, 1e-3, 6.0)
    assert brief.reserve_current == 6.0 and brief.for_reserve() == HoldLimits(6.0, 1e-3)
    assert HoldLimits(4.0, peak_current=4.0).reserve_current == 4.0
    for peak in (3.9, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="peak current"):
            HoldLimits(4.0, peak_current=peak)


def test_reserve_directions_are_unit_vectors_axes_first():
    for count in (6, 14, 26):
        d = reserve_directions(count)
        assert d.shape == (count, 3)
        np.testing.assert_allclose(np.linalg.norm(d, axis=1), 1.0, rtol=1e-15)
        np.testing.assert_allclose(d.sum(axis=0), 0.0, atol=1e-12)
        assert len({tuple(np.round(v, 9)) for v in d}) == count
    np.testing.assert_array_equal(reserve_directions(26)[:6],
                                  [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]])
    np.testing.assert_array_equal(reserve_directions(14)[:6], reserve_directions(6))
    np.testing.assert_array_equal(reserve_directions(14)[6:], reserve_directions(26)[18:])
    with pytest.raises(ValueError):
        reserve_directions(10)


def test_free_hold_at_the_cube_centre():
    result = hold_solve(CUBE, BALL)
    assert result.status == "feasible" and result.orientation == "free" and result.solved
    assert not result.limit_active and result.least_peak_current is None and not result.reduced_accuracy
    assert result.contributing == (0, 1, 2, 3, 4, 5)
    assert result.net_force_ratio < 1e-9
    assert np.linalg.norm(result.B) >= 5e-4 * (1 - 1e-9)
    assert result.max_current <= 5.0 and not result.over_limit.any()
    # The solver's own net force agrees with an independent evaluation at the solved currents.
    check = target_force(result.drive(CUBE), BALL)
    np.testing.assert_allclose(check.net_force, result.net_force, atol=1e-9 * WEIGHT)
    np.testing.assert_allclose(check.B, result.B, rtol=1e-12, atol=1e-15)
    np.testing.assert_allclose(check.moment, result.moment, rtol=1e-12, atol=1e-15)
    # Per-coil copper figures.
    resistance = np.array([winding_resistance(c) for c in CUBE])
    np.testing.assert_allclose(result.resistance, resistance, rtol=1e-14)
    np.testing.assert_allclose(result.power, resistance * result.currents**2, rtol=1e-13)
    assert result.total_power == pytest.approx(float((resistance * result.currents**2).sum()), rel=1e-13)
    np.testing.assert_allclose(result.current_density, result.currents * 200 / (0.6 * CUBE[0].section_area),
                               rtol=1e-13)


def test_position_argument_overrides_the_ball_position():
    moved = hold_solve(CUBE, BALL, position=(0.02, 0.01, -0.01), reserve=False)
    placed = hold_solve(CUBE, dataclasses.replace(BALL, position=(0.02, 0.01, -0.01)), reserve=False)
    np.testing.assert_allclose(moved.position, [0.02, 0.01, -0.01])
    np.testing.assert_allclose(moved.currents, placed.currents, rtol=1e-12)


@pytest.mark.parametrize("lean", [0.0, 1e-9, -1e-9])
def test_near_that_is_as_far_from_both_mirror_solutions_does_not_pick_one(lean):
    """The cube preset drives every coil with the same current, which at the
    centre is exactly orthogonal to the hold currents. The choice between the
    two mirror solutions must then not hang on rounding: north pole up."""
    up = hold_solve(CUBE, BALL, reserve=False)
    assert abs(float(up.currents @ np.full(6, 3.0))) < 1e-9 * 3.0 * float(np.linalg.norm(up.currents))
    result = hold_solve(CUBE, BALL, near=np.full(6, 3.0) + lean * up.currents, reserve=False)
    assert result.B[2] > 0
    np.testing.assert_allclose(result.currents, up.currents, atol=1e-9)


def test_free_solutions_come_in_mirror_pairs_and_near_picks_one():
    up = hold_solve(CUBE, BALL, reserve=False)
    assert up.B[2] > 0  # north pole up unless told otherwise
    down = hold_solve(CUBE, BALL, near=-up.currents, reserve=False)
    np.testing.assert_allclose(down.currents, -up.currents, rtol=1e-9)
    np.testing.assert_allclose(down.B, -up.B, rtol=1e-9, atol=1e-15)
    assert down.total_power == pytest.approx(up.total_power, rel=1e-9)
    assert down.net_force_ratio < 1e-9
    again = hold_solve(CUBE, BALL, near=up.currents, reserve=False)
    np.testing.assert_allclose(again.currents, up.currents, rtol=1e-9)


def test_local_search_follows_the_neighbouring_solution():
    start = hold_solve(CUBE, BALL, reserve=False)
    step = hold_solve(CUBE, BALL, position=(0.002, 0.001, 0.0), near=start.currents, search="local", reserve=False)
    assert step.status == "feasible" and step.candidates == 1
    assert np.abs(step.currents - start.currents).max() < 0.2
    globally = hold_solve(CUBE, BALL, position=(0.002, 0.001, 0.0), near=start.currents, reserve=False)
    assert globally.total_power <= step.total_power * (1 + 1e-9)


def test_commanded_hold_keeps_the_field_along_the_direction():
    ball = dataclasses.replace(BALL, moment_direction=(0, 0, 1))
    result = hold_solve(CUBE, ball, position=(0.02, 0.01, 0.01))
    assert result.status == "feasible" and result.orientation == "commanded"
    assert result.net_force_ratio < 1e-9
    np.testing.assert_allclose(result.B / np.linalg.norm(result.B), [0, 0, 1], atol=1e-9)
    np.testing.assert_allclose(result.moment, [0, 0, ball.moment], rtol=1e-12, atol=1e-15)
    assert np.linalg.norm(result.B) >= 5e-4 * (1 - 1e-9)
    check = target_force(result.drive(CUBE), dataclasses.replace(ball, position=(0.02, 0.01, 0.01)))
    assert np.linalg.norm(check.net_force) < 1e-9 * WEIGHT
    assert np.linalg.norm(check.torque) < 1e-9 * ball.moment * np.linalg.norm(result.B)
    # A free ball can do no worse than any commanded direction.
    free = hold_solve(CUBE, BALL, position=(0.02, 0.01, 0.01), reserve=False)
    assert free.total_power <= result.total_power * (1 + 1e-9)


def test_commanded_and_free_agree_where_the_free_field_is_the_commanded_one():
    free = hold_solve(CUBE, BALL, position=(0.01, -0.02, 0.015), reserve=False)
    direction = free.B / np.linalg.norm(free.B)
    commanded = hold_solve(CUBE, dataclasses.replace(BALL, moment_direction=direction),
                           position=(0.01, -0.02, 0.015), reserve=False)
    assert commanded.total_power == pytest.approx(free.total_power, rel=1e-7)
    np.testing.assert_allclose(commanded.currents, free.currents, atol=1e-5)


def test_statuses():
    # Over the limit: the least-power currents are returned and flagged.
    low = hold_solve(CUBE, BALL, position=(0, 0, -0.02))
    assert low.status == "over_current" and low.solved and low.reserve is None
    assert low.net_force_ratio < 1e-9 and low.max_current > 5.0
    assert low.over_limit.tolist() == [False, False, False, False, True, False]
    assert 5.0 < low.least_peak_current < low.max_current
    assert hold_solve(CUBE, BALL, position=(0, 0, -0.02), limits=HoldLimits(7.0)).status == "feasible"

    # A limit between the least peak and the least-power peak: feasible, with a coil at the limit.
    limited = hold_solve(CUBE, BALL, limits=HoldLimits(2.2))
    assert limited.status == "feasible" and limited.limit_active
    assert limited.max_current == pytest.approx(2.2, rel=1e-9)
    assert limited.net_force_ratio < 1e-9
    assert limited.total_power > hold_solve(CUBE, BALL, reserve=False).total_power

    # A raised floor costs power and is met.
    strong = hold_solve(CUBE, BALL, limits=HoldLimits(5.0, 2e-3), reserve=False)
    assert strong.status == "feasible"
    assert np.linalg.norm(strong.B) == pytest.approx(2e-3, rel=1e-8)

    # One coil off its axis cannot balance; a commanded direction it cannot make neither.
    one = _only(4)
    off_axis = hold_solve(one, BALL, position=(0.01, 0, 0))
    assert off_axis.status == "no_balance" and not off_axis.solved
    assert np.isnan(off_axis.currents).all() and np.isnan(off_axis.net_force).all()
    assert off_axis.stiffness is None and off_axis.authority is None and off_axis.reserve is None
    with pytest.raises(ValueError, match="no_balance"):
        off_axis.drive(one)
    assert hold_solve(one, dataclasses.replace(BALL, moment_direction=(1, 0, 0))).status == "no_balance"
    assert hold_solve(_only(), BALL).status == "no_balance"

    # The ball would touch the top coil.
    top = CUBE[4]
    touching = hold_solve(CUBE, BALL, position=(top.mean_radius, 0, top.pose.position[2] - top.length / 2 - 0.006))
    assert touching.status == "touches_winding" and not touching.solved


def test_disabled_coils_are_left_out_and_keep_their_current():
    coils = _only(0, 1, 2, 3, 4)
    result = hold_solve(coils, BALL, reserve=False)
    assert result.status == "feasible" and result.contributing == (0, 1, 2, 3, 4)
    assert result.currents[5] == 0.0 and np.isnan(result.resistance[5])
    assert result.power[5] == 0.0 and result.current_density[5] == 0.0
    assert result.authority.direct[:, 5].tolist() == [0, 0, 0]
    driven = result.drive(coils)
    assert driven[5] is coils[5] and driven[5].current == CUBE[5].current
    assert [c.current for c in driven[:5]] == pytest.approx(result.currents[:5].tolist())
    assert np.linalg.norm(target_force(driven, BALL).net_force) < 1e-9 * WEIGHT


def test_polarity_is_kept_and_the_command_current_absorbs_it():
    flipped = tuple(dataclasses.replace(c, polarity=-1) if k == 4 else c for k, c in enumerate(CUBE))
    base = hold_solve(CUBE, BALL, reserve=False)
    result = hold_solve(flipped, BALL, reserve=False)
    expected = base.currents.copy()
    expected[4] *= -1
    np.testing.assert_allclose(result.currents, expected, rtol=1e-9)
    assert result.drive(flipped)[4].polarity == -1
    assert np.linalg.norm(target_force(result.drive(flipped), BALL).net_force) < 1e-9 * WEIGHT


def test_single_coil_balance_follows_the_sign_of_near():
    scene = presets.coil_above_ball()
    plain = hold_solve(scene.coils, scene.target)
    assert plain.status == "over_current" and plain.B[2] > 0
    assert abs(plain.currents[0]) == pytest.approx(5.6706, abs=5e-4)
    assert plain.least_peak_current == pytest.approx(5.6706, abs=5e-4)
    kept = hold_solve(scene.coils, scene.target, near=[3.0])
    assert kept.currents[0] == pytest.approx(5.6706, abs=5e-4)
    allowed = hold_solve(scene.coils, scene.target, limits=HoldLimits(6.0))
    assert allowed.status == "feasible"
    assert allowed.reserve.force == 0.0  # one coil pushes along one line only


def test_cache_gives_the_same_answer():
    cache = BasisCache()
    first = hold_solve(CUBE, BALL, position=(0.01, 0.0, 0.02), cache=cache, reserve=False)
    second = hold_solve(CUBE, BALL, position=(0.01, 0.0, 0.02), cache=cache, reserve=False)
    plain = hold_solve(CUBE, BALL, position=(0.01, 0.0, 0.02), reserve=False)
    np.testing.assert_array_equal(first.currents, second.currents)
    np.testing.assert_array_equal(first.currents, plain.currents)


def test_solve_is_deterministic():
    a = hold_solve(CUBE, BALL, position=(0.03, 0.01, -0.02))
    b = hold_solve(CUBE, BALL, position=(0.03, 0.01, -0.02))
    np.testing.assert_array_equal(a.currents, b.currents)
    np.testing.assert_array_equal(a.reserve.forces, b.reserve.forces)


def test_coils_need_a_winding_section_and_the_ball_a_weight():
    filament = CircularCoil.filament("f", (0, 0, 0.07), (0, 0, -1), 0.04, 200, 3.0)
    with pytest.raises(ValueError, match="no cross-section"):
        hold_solve([filament], BALL)
    with pytest.raises(ValueError, match="gravity"):
        hold_solve(CUBE, BALL, gravity=(0, 0, 0))
    # A disabled filament is not used, so it does not matter.
    spare = dataclasses.replace(filament, enabled=False)
    assert hold_solve([*CUBE, spare], BALL, reserve=False).status == "feasible"


def test_gravity_direction_is_respected():
    sideways = hold_solve(CUBE, BALL, gravity=(-9.80665, 0, 0), reserve=False)
    assert sideways.status == "feasible"
    np.testing.assert_allclose(sideways.weight, [-WEIGHT, 0, 0], rtol=1e-12)
    assert sideways.net_force_ratio < 1e-9
    upright = hold_solve(CUBE, BALL, reserve=False)
    assert sideways.total_power == pytest.approx(upright.total_power, rel=1e-6)  # the cube is symmetric


def test_authority_matches_differences_of_the_force():
    position = (0.02, -0.01, 0.015)
    result = hold_solve(CUBE, BALL, position=position, reserve=False)
    held = dataclasses.replace(BALL, position=position, moment_direction=result.B)
    free = dataclasses.replace(BALL, position=position)
    step = 1e-4
    for k in range(6):
        up = [c.with_drive(current=c.current + (step if j == k else 0)) for j, c in enumerate(result.drive(CUBE))]
        down = [c.with_drive(current=c.current - (step if j == k else 0)) for j, c in enumerate(result.drive(CUBE))]
        direct = (target_force(up, held).force - target_force(down, held).force) / (2 * step)
        turning = (target_force(up, free).force - target_force(down, free).force) / (2 * step)
        np.testing.assert_allclose(result.authority.direct[:, k], direct, atol=1e-9 * WEIGHT, rtol=1e-9)
        np.testing.assert_allclose(result.authority.turning[:, k], turning, atol=1e-6 * WEIGHT, rtol=1e-6)
    values, directions = result.authority.turning_principal
    assert values.shape == (3,) and directions.shape == (3, 3) and (np.diff(values) <= 0).all()
    np.testing.assert_allclose(values, np.linalg.svd(result.authority.turning, compute_uv=False), rtol=1e-12)


def test_direct_authority_spans_one_direction_at_the_cube_centre():
    """With the ball's direction frozen at the centre of the cube, every coil
    pushes it along the same line: sideways force exists only once it turns (ADR 0003)."""
    result = hold_solve(CUBE, BALL)
    direct, _ = result.authority.direct_principal
    turning, _ = result.authority.turning_principal
    assert direct[0] > 0.1 * WEIGHT and direct[1] < 1e-9 * direct[0]
    assert turning[2] > 0.1 * WEIGHT
    assert result.reserve.frozen_force < 1e-9 * WEIGHT
    assert result.reserve.force > 0.5 * WEIGHT


def test_reserve_respects_the_limits_and_grows_with_them():
    result = hold_solve(CUBE, BALL, position=(0.02, 0.0, 0.01))
    reserve = result.reserve
    assert reserve.directions.shape == (26, 3) and reserve.forces.shape == (26,) and reserve.frozen.shape == (26,)
    assert (reserve.forces >= 0).all() and (reserve.frozen >= 0).all()
    assert reserve.force == reserve.forces.min()
    np.testing.assert_array_equal(reserve.direction, reserve.directions[np.argmin(reserve.forces)])
    np.testing.assert_array_equal(reserve.frozen_direction, reserve.directions[np.argmin(reserve.frozen)])
    wider = hold_solve(CUBE, BALL, position=(0.02, 0.0, 0.01), limits=HoldLimits(8.0)).reserve
    assert (wider.forces >= reserve.forces * (1 - 1e-6)).all()
    assert (wider.frozen >= reserve.frozen * (1 - 1e-9)).all()
    fewer = hold_solve(CUBE, BALL, position=(0.02, 0.0, 0.01), reserve_count=6).reserve
    np.testing.assert_allclose(fewer.forces, reserve.forces[:6], rtol=1e-6)
    np.testing.assert_array_equal(fewer.directions, reserve.directions[:6])
    assert hold_solve(CUBE, BALL, reserve=False).reserve is None


@pytest.mark.parametrize("direction", [None, (0, 0, 1)], ids=["free", "commanded"])
def test_the_reserve_is_taken_within_the_peak_current(direction):
    ball = dataclasses.replace(BALL, moment_direction=direction)
    position = (0.02, 0.0, 0.01)
    plain = hold_solve(CUBE, ball, position=position, limits=HoldLimits(5.0), reserve_count=6)
    brief = hold_solve(CUBE, ball, position=position, limits=HoldLimits(5.0, peak_current=8.0), reserve_count=6)
    wide = hold_solve(CUBE, ball, position=position, limits=HoldLimits(8.0), reserve_count=6)
    # The hold is that of the hold's limit ...
    np.testing.assert_array_equal(brief.currents, plain.currents)
    assert (brief.status, brief.limit_active, brief.total_power) == (plain.status, plain.limit_active,
                                                                     plain.total_power)
    assert brief.limits.max_current == 5.0 and brief.limits.peak_current == 8.0
    # ... and the reserve that of the peak.
    np.testing.assert_allclose(brief.reserve.frozen, wide.reserve.frozen, rtol=1e-9)
    np.testing.assert_allclose(brief.reserve.forces, wide.reserve.forces, rtol=1e-4)
    assert brief.reserve.frozen_force > plain.reserve.frozen_force and brief.reserve.force >= plain.reserve.force
    same = hold_solve(CUBE, ball, position=position, limits=HoldLimits(5.0, peak_current=5.0), reserve_count=6)
    np.testing.assert_array_equal(same.reserve.forces, plain.reserve.forces)


def test_commanded_reserve_keeps_the_field_direction():
    ball = dataclasses.replace(BALL, moment_direction=(0, 0, 1))
    result = hold_solve(CUBE, ball)
    # At the centre the cube pushes a ball held along Z only along Z.
    lateral = result.reserve.forces[:4]
    assert lateral.max() < 1e-9 * WEIGHT
    assert result.reserve.forces[4] > WEIGHT and result.reserve.forces[5] > WEIGHT


def test_stiffness_of_a_known_field():
    """B = (0, 0, b0 + g z) + transverse terms that keep it divergence-free:
    |B| on the axis is b0 + g z to first order and bends as (g/2)^2 r^2 / (2 b0)."""
    b0, g, moment, mass = 1e-3, 0.07, 1.1, 0.008
    gradient = np.diag([-g / 2, -g / 2, g])
    stiffness = ball_stiffness([0, 0, b0], gradient, np.zeros((3, 3, 3)), moment, mass)
    np.testing.assert_allclose(stiffness.matrix, -moment * np.diag([g * g / (4 * b0), g * g / (4 * b0), 0]),
                               atol=1e-15)
    assert stiffness.trace == pytest.approx(-moment * g * g / (2 * b0), rel=1e-12)
    assert stiffness.n_unstable == 2
    assert stiffness.time_constant == pytest.approx(np.sqrt(mass / (moment * g * g / (4 * b0))), rel=1e-12)
    assert abs(stiffness.unstable_direction[2]) < 1e-12
    np.testing.assert_allclose(stiffness.eigenvalues, np.sort(stiffness.eigenvalues))
    with pytest.raises(ValueError, match="null"):
        ball_stiffness([0, 0, 0], gradient, np.zeros((3, 3, 3)), moment, mass)

    # A field that only restores: no unstable direction, infinite time constant.
    stable = ball_stiffness([0, 0, b0], np.zeros((3, 3)), -np.einsum("i,jl->ijl", [0, 0, 1.0], np.eye(3)),
                            moment, mass)
    assert stable.n_unstable == 0 and stable.unstable_direction is None and stable.time_constant == np.inf
