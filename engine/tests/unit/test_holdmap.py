import dataclasses

import numpy as np
import pytest

from fluxlab_engine import (
    STATUS_NAMES,
    BasisCache,
    HeatModel,
    HoldLimits,
    HoldMap,
    MagneticSphere,
    MapCancelled,
    NodeGrid,
    hold_map,
    hold_solve,
    presets,
    region_slice,
    steady_rise,
    surface_area,
    winding_resistance,
)
from fluxlab_engine.analysis.holdmap import FEASIBLE, NO_BALANCE, OVER_CURRENT, TOUCHES_WINDING

SCENE = presets.six_coil_cube()
CUBE = SCENE.coils
BALL = MagneticSphere("Ball", (0, 0, 0))
WEIGHT = float(np.linalg.norm(BALL.weight()))


@pytest.fixture(scope="module")
def slice_map():
    """3 x 3 map of the plane y = 0 of the ball-centre region, with the reserve."""
    grid = region_slice(SCENE.workspace, BALL.radius, "y", 0.0, (3, 3))
    return hold_map(CUBE, BALL, grid, reserve=True)


def test_map_is_the_hold_solve_at_every_node(slice_map):
    m = slice_map
    assert m.status.shape == (3, 1, 3) and m.currents.shape == (3, 1, 3, 6) and m.B.shape == (3, 1, 3, 3)
    assert m.orientation == "free" and m.contributing == (0, 1, 2, 3, 4, 5) and m.weight == pytest.approx(WEIGHT)
    for node in np.ndindex(m.status.shape):
        one = hold_solve(CUBE, BALL, position=m.points[node], reserve_count=6)
        assert STATUS_NAMES[m.status[node]] == one.status
        assert m.limit_active[node] == one.limit_active
        assert m.power[node] == pytest.approx(one.total_power, rel=1e-6)
        assert m.max_current[node] == pytest.approx(one.max_current, rel=1e-5)
        assert m.time_constant[node] == pytest.approx(one.stiffness.time_constant, rel=1e-5)
        assert m.field[node] == pytest.approx(float(np.linalg.norm(one.B)), rel=1e-6)
        if one.status == "feasible":
            assert m.peak_current[node] == m.max_current[node]
            assert m.reserve[node] == pytest.approx(one.reserve.force, rel=0.02)
            assert m.frozen_reserve[node] == pytest.approx(one.reserve.frozen_force, abs=1e-6 * WEIGHT)
        else:
            assert m.peak_current[node] == pytest.approx(one.least_peak_current, rel=1e-4)
            assert m.peak_current[node] < m.max_current[node]
            assert np.isnan(m.reserve[node])


def test_the_ball_position_is_not_used(slice_map):
    elsewhere = dataclasses.replace(BALL, position=np.array([0.01, -0.02, 0.03]))
    m = hold_map(CUBE, elsewhere, slice_map.grid)
    np.testing.assert_allclose(m.power, slice_map.power, rtol=1e-9)


def test_neighbouring_holds_keep_the_sign_of_the_currents(slice_map):
    # Of the two mirror solutions, each node has the one on the side of the node it was continued from.
    centre = slice_map.currents[1, 0, 1]
    for node in ((1, 0, 0), (1, 0, 2), (0, 0, 1), (2, 0, 1)):
        assert float(slice_map.currents[node] @ centre) > 0


def test_cache_and_determinism(slice_map):
    cache = BasisCache()
    first = hold_map(CUBE, BALL, slice_map.grid, cache=cache, reserve=True)
    again = hold_map(CUBE, BALL, slice_map.grid, cache=cache, reserve=True)
    for name in ("status", "power", "peak_current", "time_constant", "reserve", "jump", "currents"):
        np.testing.assert_array_equal(getattr(first, name), getattr(again, name))
        np.testing.assert_allclose(getattr(first, name), getattr(slice_map, name), rtol=1e-9, atol=0)


def test_reserve_only_where_asked_and_held():
    grid = NodeGrid((-0.02, 0, -0.01), (0.02, 0, 0.01), (5, 1, 3))
    m = hold_map(CUBE, BALL, grid, reserve=True, reserve_stride=2, detect_jumps=False)
    assert m.reserve_count == 6
    evaluated = np.isfinite(m.reserve)
    expected = np.zeros(m.status.shape, dtype=bool)
    expected[::2, :, ::2] = True
    np.testing.assert_array_equal(evaluated, expected & m.feasible)
    assert evaluated.sum() == 6
    without = hold_map(CUBE, BALL, grid, detect_jumps=False)
    assert without.reserve_count == 0 and np.isnan(without.reserve).all()
    np.testing.assert_allclose(without.power, m.power, rtol=1e-12)
    with pytest.raises(ValueError, match="stride"):
        hold_map(CUBE, BALL, grid, reserve=True, reserve_stride=0)


def test_statuses_and_empty_values():
    top = CUBE[4]
    z_touch = top.pose.position[2] - top.length / 2 - 0.004
    grid = NodeGrid((top.mean_radius, 0, -0.02), (top.mean_radius, 0, z_touch), (1, 1, 2))
    m = hold_map(CUBE, BALL, grid)
    assert m.status.ravel().tolist() == [FEASIBLE, TOUCHES_WINDING]
    assert np.isnan(m.power[1, 0, 0]) and np.isnan(m.currents[1, 0, 0]).all() and np.isnan(m.field[1, 0, 0])
    assert not m.reduced_accuracy[1, 0, 0]
    assert m.n_pairs == 0 and not m.jump.any()

    # Over the limit: the least-power currents, and the least peak current that balances.
    m = hold_map(CUBE, BALL, NodeGrid((0, 0, -0.02), (0, 0, 0), (1, 1, 2)))
    assert m.status.ravel().tolist() == [OVER_CURRENT, FEASIBLE]
    assert 5.0 < m.peak_current[0, 0, 0] < m.max_current[0, 0, 0]
    assert m.solved.all() and m.feasible.sum() == 1
    card = m.scorecard()
    assert card.flags == ("over_current",) and card.objective == m.power[0, 0, 0]
    assert card.peak_current.worst == m.peak_current[0, 0, 0]

    # One coil balances the ball only on its axis.
    one = tuple(dataclasses.replace(c, enabled=k == 4) for k, c in enumerate(CUBE))
    m = hold_map(one, BALL, NodeGrid((0, 0, 0), (0.01, 0, 0), (2, 1, 1)), limits=HoldLimits(8.0))
    assert m.status.ravel().tolist() == [FEASIBLE, NO_BALANCE]
    np.testing.assert_array_equal(m.currents[0, 0, 0, [0, 1, 2, 3, 5]], 0.0)
    assert m.contributing == (4,)

    no_coils = hold_map(tuple(dataclasses.replace(c, enabled=False) for c in CUBE), BALL,
                        NodeGrid((0, 0, 0), (0.01, 0, 0), (2, 1, 1)))
    assert (no_coils.status == NO_BALANCE).all()
    card = no_coils.scorecard()
    assert card.objective == np.inf and card.flags == ("no_balance",) and card.power.count == 0
    assert np.isnan(card.power.worst) and card.coverage == 0.0 and card.reserve_met is None


def test_a_commanded_ball_has_no_jumps():
    ball = dataclasses.replace(BALL, moment_direction=np.array([0.0, 0.0, 1.0]))
    grid = NodeGrid((0, 0, -0.04), (0, 0, 0.04), (1, 1, 5))
    m = hold_map(CUBE, ball, grid)
    assert m.orientation == "commanded"
    assert m.n_pairs == 4 and m.n_jump_pairs == 0 and not m.jump.any()
    for node in np.ndindex(m.status.shape):
        one = hold_solve(CUBE, ball, position=m.points[node], reserve=False)
        assert STATUS_NAMES[m.status[node]] == one.status
        assert m.power[node] == pytest.approx(one.total_power, rel=1e-9)


def test_cancelling_and_bad_input():
    grid = NodeGrid((-0.02, 0, 0), (0.02, 0, 0), (3, 1, 1))
    calls = []

    def stop():
        calls.append(1)
        return len(calls) > 9

    with pytest.raises(MapCancelled):
        hold_map(CUBE, BALL, grid, should_stop=stop)
    assert len(calls) == 10

    filament = (dataclasses.replace(CUBE[4], inner_radius=0.04, outer_radius=0.04, length=0.0),)
    with pytest.raises(ValueError, match="cross-section"):
        hold_map(filament, BALL, grid)
    with pytest.raises(ValueError, match="no weight"):
        hold_map(CUBE, BALL, grid, gravity=(0, 0, 0))


def _map(status, power, peak, tau, field, reserve, jump=None, limit_active=None, n_jump_pairs=0, n_pairs=0,
         rise=None):
    status = np.asarray(status, dtype=np.uint8).reshape(1, 1, -1)
    n = status.size
    grid = NodeGrid((0, 0, 0), (0.01 * (n - 1), 0, 0), (n, 1, 1))

    def arr(values):
        return np.asarray(values, dtype=float).reshape(1, 1, n)

    b = np.zeros((1, 1, n, 3))
    b[..., 2] = arr(field)
    return HoldMap(
        grid=grid, points=grid.points(), limits=HoldLimits(), orientation="free", weight=2.0, contributing=(0,),
        status=status,
        limit_active=np.zeros((1, 1, n), bool) if limit_active is None else np.asarray(limit_active).reshape(1, 1, n),
        reduced_accuracy=np.zeros((1, 1, n), bool),
        jump=np.zeros((1, 1, n), bool) if jump is None else np.asarray(jump).reshape(1, 1, n),
        currents=np.zeros((1, 1, n, 1)), peak_current=arr(peak), max_current=arr(peak), power=arr(power),
        time_constant=arr(tau), B=b, reserve=arr(reserve), frozen_reserve=arr(reserve) / 2,
        reserve_count=6, n_jump_pairs=n_jump_pairs, n_pairs=n_pairs, heat=HeatModel(),
        temperature_rise=arr(np.zeros(n) if rise is None else rise), hottest=np.zeros((1, 1, n), np.int16))


def test_scorecard_figures():
    nan = np.nan
    m = _map(status=[FEASIBLE, FEASIBLE, OVER_CURRENT, FEASIBLE, FEASIBLE],
             power=[4.0, 9.0, 30.0, 1.0, 2.0], peak=[2.0, 5.0, 7.5, 1.0, 1.5],
             tau=[0.05, 0.02, 0.01, 0.06, 0.04], field=[5e-4, 8e-4, 6e-4, 2e-3, 1e-3],
             reserve=[1.5, 0.8, nan, 3.0, nan], jump=[0, 1, 1, 0, 0], limit_active=[0, 1, 0, 0, 0],
             n_jump_pairs=1, n_pairs=4)
    card = m.scorecard()
    assert (card.n_positions, card.n_feasible, card.n_limit_active, card.n_over_current) == (5, 4, 1, 1)
    assert (card.n_no_balance, card.n_touches_winding, card.n_solved) == (0, 0, 5)
    assert card.coverage == 0.8 and not card.full_coverage
    # Power and peak current over every position with a balance, the one over the limit included.
    assert (card.power.worst, card.power.median, card.power.best, card.power.count) == (30.0, 4.0, 1.0, 5)
    np.testing.assert_allclose(card.power.position, [0.02, 0, 0])
    assert (card.peak_current.worst, card.peak_current.median) == (7.5, 2.0)
    assert (card.time_constant.worst, card.time_constant.median, card.time_constant.best) == (0.01, 0.04, 0.06)
    assert (card.field.worst, card.field.median) == (5e-4, 8e-4)
    # Reserve over the held positions where it was evaluated; the requirement is half the weight.
    assert (card.reserve.worst, card.reserve.median, card.reserve.count) == (0.8, 1.5, 3)
    np.testing.assert_allclose(card.reserve.position, [0.01, 0, 0])
    assert card.reserve_requirement == 1.0 and card.n_reserve_short == 1 and card.reserve_met is False
    assert (card.n_jump_positions, card.n_jump_pairs, card.n_pairs) == (2, 1, 4)
    assert card.objective == 30.0 and card.flags == ("over_current", "reserve_short")
    assert m.scorecard(reserve_requirement=0.4).flags == ("over_current",)
    assert m.scorecard(reserve_requirement=0.4).reserve_met is True
    assert card.n_over_temperature == 0 and card.temperature_rise.worst == 0.0 and card.temperature_rise.count == 4


def test_scorecard_temperature_is_over_the_held_positions():
    nan, inf = np.nan, np.inf
    m = _map(status=[FEASIBLE, FEASIBLE, OVER_CURRENT, FEASIBLE, NO_BALANCE],
             power=[4.0, 9.0, 30.0, 1.0, nan], peak=[2.0, 5.0, 7.5, 1.0, nan], tau=[0.05, 0.02, 0.01, 0.06, nan],
             field=[5e-4, 8e-4, 6e-4, 2e-3, nan], reserve=[nan] * 5, rise=[12.0, 40.0, 300.0, 55.0, nan])
    card = m.scorecard()
    # The position over the current limit is not a hold the layout makes: its temperature does not count.
    rise = card.temperature_rise
    assert (rise.worst, rise.median, rise.best, rise.count) == (55.0, 40.0, 12.0, 3)
    np.testing.assert_allclose(rise.position, [0.03, 0, 0])
    # A rise at the limit meets it; above it the hold cannot be kept up.
    assert card.n_over_temperature == 1 and card.heat == HeatModel()
    assert card.flags == ("no_balance", "over_current", "over_temperature")
    # A coil without a steady temperature is the worst there is.
    runaway = _map([FEASIBLE] * 2, [1.0, 2.0], [1, 2], [0.02] * 2, [1e-3] * 2, [nan] * 2, rise=[inf, 20.0]).scorecard()
    assert runaway.temperature_rise.worst == inf and runaway.temperature_rise.median == inf
    assert runaway.n_over_temperature == 1 and runaway.flags == ("over_temperature",)
    none = _map([NO_BALANCE], [nan], [nan], [nan], [nan], [nan], rise=[nan]).scorecard()
    assert none.temperature_rise.count == 0 and np.isnan(none.temperature_rise.worst)


def test_map_temperature_is_that_of_the_hottest_coil(slice_map):
    surface = np.array([surface_area(coil) for coil in CUBE])
    resistance = np.array([winding_resistance(coil) for coil in CUBE])
    for node in np.ndindex(slice_map.status.shape):
        if not slice_map.solved[node]:
            assert np.isnan(slice_map.temperature_rise[node]) and slice_map.hottest[node] == -1
            continue
        each = steady_rise(slice_map.currents[node] ** 2 * resistance, surface)
        assert slice_map.temperature_rise[node] == each.max()
        assert slice_map.hottest[node] == each.argmax()
    assert slice_map.heat == HeatModel()
    # Another heat model changes the temperatures and nothing else.
    grid = region_slice(SCENE.workspace, BALL.radius, "y", 0.0, (3, 3))
    cooled = hold_map(CUBE, BALL, grid, heat=HeatModel(film_coefficient=24.0), detect_jumps=False)
    np.testing.assert_array_equal(cooled.currents, slice_map.currents)
    solved = slice_map.solved
    assert (cooled.temperature_rise[solved] < 0.5 * slice_map.temperature_rise[solved]).all()
    card = slice_map.scorecard()
    assert card.n_over_temperature == int((slice_map.feasible & (slice_map.temperature_rise > 40.0)).sum())
    assert card.temperature_rise.worst == slice_map.temperature_rise[slice_map.feasible].max()
    # A heat limit below the warmest hold flags the layout.
    strict = hold_map(CUBE, BALL, grid, heat=HeatModel(max_rise=0.9 * card.temperature_rise.worst),
                      detect_jumps=False).scorecard()
    assert strict.n_over_temperature >= 1 and "over_temperature" in strict.flags


def test_ranking_keeps_flagged_layouts_and_can_prefer_coverage():
    nan = np.nan
    full = _map([FEASIBLE] * 3, [10.0, 40.0, 20.0], [1, 2, 3], [0.02] * 3, [1e-3] * 3, [2.0] * 3).scorecard()
    misses = _map([FEASIBLE, OVER_CURRENT, FEASIBLE], [10.0, 25.0, 20.0], [1, 6, 3], [0.02] * 3, [1e-3] * 3,
                  [2.0, nan, 2.0]).scorecard()
    hole = _map([FEASIBLE, NO_BALANCE, FEASIBLE], [1.0, nan, 2.0], [1, nan, 3], [0.02, nan, 0.02],
                [1e-3, nan, 1e-3], [2.0, nan, 2.0]).scorecard()
    assert full.full_coverage and full.flags == () and full.objective == 40.0
    assert misses.objective == 25.0 and misses.flags == ("over_current",)
    assert hole.objective == np.inf and hole.flags == ("no_balance",)
    # By the objective alone the layout that misses the limit somewhere is ahead; preferring coverage puts it behind.
    assert sorted([full, misses, hole], key=lambda c: c.rank_key()) == [misses, full, hole]
    assert sorted([full, misses, hole], key=lambda c: c.rank_key(prefer_coverage=True)) == [full, misses, hole]
