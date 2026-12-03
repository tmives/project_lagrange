"""Gate G21: scorecards of the six-coil cube and of the eight corner coils, as a regression.

Default ball (12.7 mm N42, free to turn), placeholder coils, 5 A, 0.5 mT.
The ball-centre region of the 4 in workspace is +-41.45 mm; the scorecard
samples it on 5 x 5 x 5 nodes, faces included, with the force reserve on 6
directions at every second node (27 nodes).

                           six-coil cube    eight corner coils
    held within 5 A        108 of 125       100 of 125
    of those, at the limit 12               40
    power, worst           127.8 W          84.6 W
    power, median          10.2 W           33.8 W
    peak current, worst    11.43 A          5.98 A
    peak current, median   3.44 A           5.00 A
    time constant, worst   9.2 ms           12.1 ms
    reserve, worst         0.70 x weight    0.02 x weight
    reserve, median        1.25 x weight    0.70 x weight
    jump pairs, about      136 of 300       86 of 300
    held above +40 K       12               48
    hottest coil, worst    +48.3 K          +48.3 K

Neither holds everywhere within 5 A, so both are flagged; they are ranked all
the same. Both are also flagged for heat: the placeholder winding carries
4.61 A without end, so a hold with a coil near the limit of 5 A is held but
not for long (section 10 of the model document; gate G26). The corner coils
need less at their worst position and would cover the region at 6 A, where
the cube needs 11.4 A; the cube needs a third of the power at the median
position and has the reserve the corner coils lack.

Nearly half of the neighbouring pairs of the cube are jumps: 20.7 mm apart,
the least-power holds are often on different solution branches. The jump
count is not exact to the pair. Where a branch ends close to a node, whether
a step of the check arrives depends on rounding, and the count has differed
by one or two between Python versions and under a shift of the coils by
1e-13 m. It is checked within a band.

The worst positions of the cube are on the lower side edges of the region,
next to two windings, and the power there is steep: the same solve on the
+-40 mm lattice of gate G19 has a worst case of 32 W.
"""

import numpy as np
import pytest

from fluxlab_engine import MagneticSphere, hold_map, presets, region_grid

BALL = MagneticSphere("Ball", (0, 0, 0))


def _scorecard(scene):
    grid = region_grid(scene.workspace, BALL.radius, (5, 5, 5))
    return hold_map(scene.coils, BALL, grid, reserve=True, reserve_stride=2).scorecard()


@pytest.fixture(scope="module")
def cube():
    return _scorecard(presets.six_coil_cube())


@pytest.fixture(scope="module")
def corners():
    return _scorecard(presets.eight_coil_corners())


def test_cube_scorecard(cube):
    s = cube
    assert (s.n_positions, s.n_feasible, s.n_limit_active, s.n_over_current) == (125, 108, 12, 17)
    assert (s.n_no_balance, s.n_touches_winding, s.n_reduced_accuracy) == (0, 0, 0)
    assert s.coverage == pytest.approx(0.864)
    assert (s.power.worst, s.power.median) == pytest.approx((127.84, 10.177), rel=1e-3)
    assert (s.peak_current.worst, s.peak_current.median) == pytest.approx((11.433, 3.4389), rel=1e-3)
    assert (s.time_constant.worst, s.time_constant.median) == pytest.approx((9.206e-3, 23.99e-3), rel=1e-3)
    assert (s.field.worst, s.field.median) == pytest.approx((0.5e-3, 1.3554e-3), rel=1e-3)
    # The worst power is on a lower side edge of the region, half-way down.
    np.testing.assert_allclose(np.abs(s.power.position), [0.04145, 0.04145, 0.020725], atol=1e-9)
    assert s.power.position[2] < 0
    assert s.reserve.count == 23 and s.reserve_count == 6
    assert s.reserve.worst / s.weight == pytest.approx(0.696, abs=0.03)
    assert s.reserve.median / s.weight == pytest.approx(1.251, abs=0.03)
    assert s.frozen_reserve.worst == pytest.approx(0.0, abs=1e-6 * s.weight)
    assert s.n_reserve_short == 0 and s.reserve_met is True
    assert s.n_pairs == 300 and 128 <= s.n_jump_pairs <= 144 and 95 <= s.n_jump_positions <= 107
    assert s.flags == ("over_current", "over_temperature") and not s.full_coverage
    assert s.n_over_temperature == 12
    assert (s.temperature_rise.worst, s.temperature_rise.count) == (pytest.approx(48.26, abs=0.01), 108)
    assert s.objective == s.power.worst


def test_corner_coils_scorecard(corners):
    s = corners
    assert (s.n_positions, s.n_feasible, s.n_limit_active, s.n_over_current) == (125, 100, 40, 25)
    assert (s.n_no_balance, s.n_touches_winding, s.n_reduced_accuracy) == (0, 0, 0)
    assert (s.power.worst, s.power.median) == pytest.approx((84.60, 33.84), rel=1e-3)
    assert (s.peak_current.worst, s.peak_current.median) == pytest.approx((5.984, 5.0), rel=1e-3)
    assert (s.time_constant.worst, s.time_constant.median) == pytest.approx((12.06e-3, 27.85e-3), rel=1e-3)
    assert (s.field.worst, s.field.median) == pytest.approx((0.5e-3, 0.6056e-3), rel=1e-3)
    assert s.reserve.count == 23
    assert s.reserve.worst / s.weight == pytest.approx(0.018, abs=0.03)
    assert s.reserve.median / s.weight == pytest.approx(0.701, abs=0.03)
    assert s.n_reserve_short == 8 and s.reserve_met is False
    assert s.n_pairs == 300 and 78 <= s.n_jump_pairs <= 94 and 70 <= s.n_jump_positions <= 83
    assert s.flags == ("over_current", "reserve_short", "over_temperature")
    assert s.n_over_temperature == 48
    assert s.temperature_rise.worst == pytest.approx(48.26, abs=0.01)


def test_both_are_ranked_though_flagged(cube, corners):
    assert sorted([cube, corners], key=lambda s: s.rank_key()) == [corners, cube]
    # Neither covers the region, so preferring coverage leaves the order as it is.
    assert sorted([cube, corners], key=lambda s: s.rank_key(prefer_coverage=True)) == [corners, cube]
    assert cube.power.median < 0.4 * corners.power.median
    assert corners.peak_current.worst < 6.0 < cube.peak_current.worst
