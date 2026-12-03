"""Gate G20: a map of the hold is the hold solve at its nodes, has the
symmetry of the layout, and flags the pairs of nodes between which the best
hold changes solution branch.

Six-coil cube, default ball (12.7 mm N42, free to turn), field floor 0.5 mT.

Jumps are checked against their definition with the current limit out of
the way (20 A), where following a hold is the solve's own local search in
0.5 mm steps. On the line y = 0, z = -20 mm the ball leans toward the nearer
side coil away from the middle and stands nearly upright in the middle.
Between x = -20.7 mm and x = -13.8 mm, and again on the other side, the best
hold goes from one to the other: the ball's direction turns by 67 degrees
between two nodes, against at most 6 degrees between any other two. The
hold followed from either node of such a pair costs 35 % and 49 % more than
the best at the other. For every other pair it arrives at the best hold.
A line along Z at x = -41.45 mm, y = 10 mm has two such pairs as well.

On the bottom face of the region the branches are closer together than the
nodes of a scorecard. On the line y = -20.7 mm, z = -41.45 mm, sampled every
20.7 mm, every pair of neighbours is a jump: the hold followed from a node
costs between 2 and 23 times the best at the next. Within 5 A the followed
branch ends at the limit on the way and a local solve drops from it onto
another, in places onto the best one; the pairs are flagged all the same,
because a step that cannot be retraced does not count as following.

With the 5 A limit the ball stands upright on the vertical axis except at
z = -27.6 mm, where the best hold within the limit has it lying down: a jump
on each side of that node.
"""

import numpy as np
import pytest

from fluxlab_engine import (
    STATUS_NAMES,
    HoldLimits,
    MagneticSphere,
    NodeGrid,
    hold_map,
    hold_solve,
    presets,
    region_slice,
)

SCENE = presets.six_coil_cube()
CUBE = SCENE.coils
BALL = MagneticSphere("Ball", (0, 0, 0))
REACH = 0.04145  # half-width of the ball-centre region [m]


@pytest.fixture(scope="module")
def plane():
    return hold_map(CUBE, BALL, region_slice(SCENE.workspace, BALL.radius, "y", 0.0, (7, 7)))


def test_map_equals_the_solve_at_each_node(plane):
    assert plane.status.shape == (7, 1, 7)
    for node in np.ndindex(plane.status.shape):
        one = hold_solve(CUBE, BALL, position=plane.points[node], reserve=False)
        assert STATUS_NAMES[plane.status[node]] == one.status
        assert plane.limit_active[node] == one.limit_active
        assert plane.power[node] == pytest.approx(one.total_power, rel=1e-6)
        if one.status == "over_current":
            assert plane.peak_current[node] == pytest.approx(one.least_peak_current, rel=1e-4)
        elif node[2] != 3:
            # On the vertical axis holds of equal power differ in their currents, and the map takes the one
            # nearest its neighbour's.
            assert plane.peak_current[node] == pytest.approx(one.max_current, rel=1e-4)
            assert plane.time_constant[node] == pytest.approx(one.stiffness.time_constant, rel=1e-5)


def test_map_has_the_mirror_symmetry_of_the_cube(plane):
    for name in ("power", "peak_current", "time_constant", "field"):
        values = getattr(plane, name)
        np.testing.assert_allclose(values, values[:, :, ::-1], rtol=1e-6, err_msg=name)
    np.testing.assert_array_equal(plane.status, plane.status[:, :, ::-1])
    np.testing.assert_array_equal(plane.jump, plane.jump[:, :, ::-1])
    # Not symmetric top to bottom: the weight is.
    assert plane.power[0, 0, 3] > 10 * plane.power[-1, 0, 3]


def _direction(m):
    b = m.B.reshape(-1, 3)
    return b / np.linalg.norm(b, axis=1)[:, None]


def _turn(m):
    """Angle [deg] between the ball's directions at neighbouring nodes of a line (a direction or its reverse)."""
    d = _direction(m)
    return np.degrees(np.arccos(np.clip(np.abs((d[1:] * d[:-1]).sum(axis=1)), 0, 1)))


def _followed(start, a, b, limits, step=0.0005):
    """The hold `start` at point a, followed to point b in short steps by the solve's local search."""
    n = int(np.ceil(np.linalg.norm(b - a) / step))
    near = start
    result = None
    for k in range(1, n + 1):
        result = hold_solve(CUBE, BALL, position=a + (b - a) * k / n, limits=limits, near=near, search="local",
                            reserve=False)
        assert result.status == "feasible" and not result.limit_active
        near = result.currents
    return result


@pytest.mark.parametrize("lower,upper,counts,jumps,turns", [
    ((-REACH, 0, -0.02), (REACH, 0, -0.02), (13, 1, 1), [3, 8], 66.85),
    ((-REACH, 0.01, -REACH), (-REACH, 0.01, REACH), (1, 1, 13), [5, 10], None),
    ((-REACH, -REACH / 2, -REACH), (REACH, -REACH / 2, -REACH), (5, 1, 1), [0, 1, 2, 3], None),
])
def test_jumps_are_where_a_followed_hold_is_not_the_best(lower, upper, counts, jumps, turns):
    limits = HoldLimits(20.0)
    m = hold_map(CUBE, BALL, NodeGrid(lower, upper, counts), limits=limits)
    assert m.feasible.all() and not m.limit_active.any()
    nodes = m.status.size
    flagged = np.zeros(nodes, dtype=bool)
    for first in jumps:
        flagged[[first, first + 1]] = True
    np.testing.assert_array_equal(m.jump.ravel(), flagged)
    assert (m.n_jump_pairs, m.n_pairs) == (len(jumps), nodes - 1)
    if turns is not None:
        turn = _turn(m)
        np.testing.assert_allclose(turn[jumps], turns, atol=0.05)
        assert np.delete(turn, jumps).max() < 6.0

    points = m.points.reshape(-1, 3)
    currents = m.currents.reshape(-1, 6)
    power = m.power.ravel()
    for first in range(nodes - 1):
        for a, b in ((first, first + 1), (first + 1, first)):
            arrived = _followed(currents[a], points[a], points[b], limits)
            if first in jumps:
                assert arrived.total_power > 1.04 * power[b]
            else:
                assert arrived.total_power == pytest.approx(power[b], rel=1e-6)


def test_jumps_on_the_vertical_axis_within_5_A():
    m = hold_map(CUBE, BALL, NodeGrid((0, 0, -REACH), (0, 0, REACH), (1, 1, 13)))
    assert m.status.ravel().tolist() == [0, 0, 0, 1] + [0] * 9
    assert m.jump.ravel().tolist() == [0, 1, 1, 1] + [0] * 9
    assert m.n_jump_pairs == 2
    upright = np.abs(_direction(m)[:, 2])
    np.testing.assert_allclose(np.delete(upright, 2), 1.0, atol=1e-6)
    assert upright[2] < 1e-6  # lying down at z = -27.6 mm
    np.testing.assert_allclose(_turn(m)[[1, 2]], 90.0, atol=1e-3)
    # With the limit out of the way the ball stands upright all the way, and nothing jumps.
    free = hold_map(CUBE, BALL, NodeGrid((0, 0, -REACH), (0, 0, REACH), (1, 1, 13)), limits=HoldLimits(20.0))
    np.testing.assert_allclose(np.abs(_direction(free)[:, 2]), 1.0, atol=1e-6)
    assert free.n_jump_pairs == 0


def test_a_branch_that_ends_at_the_limit_is_a_jump():
    # The bottom-face line of the test above, within 5 A. All five nodes are held with no coil at the limit,
    # at the same currents as with 20 A, so the jumps are the same four.
    line = NodeGrid((-REACH, -REACH / 2, -REACH), (REACH, -REACH / 2, -REACH), (5, 1, 1))
    m = hold_map(CUBE, BALL, line)
    loose = hold_map(CUBE, BALL, line, limits=HoldLimits(20.0))
    assert m.feasible.all() and not m.limit_active.any()
    np.testing.assert_allclose(m.power, loose.power, rtol=1e-6)
    assert m.jump.all() and (m.n_jump_pairs, m.n_pairs) == (4, 4)

    # The hold followed from the second node toward the third meets the limit on the way. In 0.26 mm steps
    # the local solve then either finds no hold or leaves the branch, by a change of the currents of more
    # than half their size in one step. Where it lands is not the hold that was followed, so landing on the
    # best hold of the third node would not make the pair connected.
    points, currents = m.points.reshape(-1, 3), m.currents.reshape(-1, 6)
    near, largest, step = currents[1], 0.0, None
    for k in range(1, 81):
        step = hold_solve(CUBE, BALL, position=points[1] + (points[2] - points[1]) * k / 80, near=near,
                          search="local", reserve=False)
        if step.status != "feasible":
            break
        largest = max(largest, float(np.abs(step.currents - near).max() / np.abs(near).max()))
        near = step.currents
    assert step is not None and (step.status != "feasible" or largest > 0.5)


def test_a_hold_at_the_limit_is_not_compared_with_one_over_it():
    # On this line the held nodes next to the middle are held only at 5 A, leaning, and the middle is over the
    # limit, upright: a turn of 70 degrees that is the limit's doing, not a change of branch.
    m = hold_map(CUBE, BALL, NodeGrid((-REACH, 0, -0.02), (REACH, 0, -0.02), (13, 1, 1)))
    assert m.status.ravel().tolist() == [0, 0, 0, 0, 0, 1, 1, 1, 0, 0, 0, 0, 0]
    assert m.limit_active.ravel().tolist() == [0, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0]
    np.testing.assert_allclose(_turn(m)[[4, 7]], 70.07, atol=0.05)
    assert m.n_jump_pairs == 0 and m.n_pairs == 12


def test_no_jump_without_a_choice_of_branch():
    import dataclasses

    upright = dataclasses.replace(BALL, moment_direction=np.array([0.0, 0.0, 1.0]))
    m = hold_map(CUBE, upright, NodeGrid((-REACH, 0, -0.02), (REACH, 0, -0.02), (13, 1, 1)))
    assert m.n_pairs == 12 and m.n_jump_pairs == 0 and not m.jump.any()
