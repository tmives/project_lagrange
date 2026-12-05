"""Gate G27: the search over winding shapes finds answers that are known, and returns coils that can be wound.

One coil on the vertical above the ball, as in gate G22. Its section has a
fixed inner radius and radial build; its length and its standoff are the
variables, and each candidate is wound by the rule for 5 A with wire of any
diameter (so that the turn count follows the shape without the steps of a
wire table). The search starts from random designs.

Close ball: the least power, by scan. A longer coil has more copper for
the same ampere-turns but its far turns lift less. The least power is at a
length inside the range, found here by scanning the length with the hold
map at standoff 0, where the coil lifts most.

Far ball: the heat limit decides. With the ball 55 mm below the keep-out
the length of least power cannot hold the ball without overheating: the
turns that the heat allows at 5 A are too few. A longer coil carries more
ampere-turns, so the best design is the shortest that holds, and it holds
at the current limit and at the heat limit. That length is found here by
scanning for the first length whose hold map reports the ball held.

Last, a design that the search returns, written down as a scene saves it
(with its turns and fill factor), has the same scorecard from the hold map,
and its winding spec names a coil within the heat limit.
"""

import json

import numpy as np
import pytest

from fluxlab_engine import (
    CircularCoil,
    DesignSpace,
    LayoutSpace,
    MagneticSphere,
    Pose,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingRule,
    Workspace,
    continuous_ampere_turns,
    hold_map,
    optimise_layout,
    region_grid,
    winding_heat,
    winding_report,
)

RULE = WindingRule(5.0, wire="ideal")
SHAPES = ShapeRange((0.030, 0.030), (0.020, 0.020), (0.005, 0.080))


def _problem(half_height: float):
    workspace = Workspace.box(np.array([-0.1, -0.1, -half_height]), np.array([0.1, 0.1, half_height]))
    ball = MagneticSphere("Ball", workspace.center)
    space = DesignSpace(LayoutSpace(workspace, (Winding(),), "rot4", on_axis=1), RULE, SHAPES)
    assert space.size == 2 and space.shapes.varied == ("length",)
    grid = region_grid(workspace, ball.radius, (1, 1, 1))

    def card(length: float):
        coils = space.decode(np.array([0.0, length]), exact=True)
        return hold_map(coils, ball, grid, RULE.limits(), detect_jumps=False).scorecard()

    return space, ball, card


def _settings(seed: int) -> SearchSettings:
    return SearchSettings(counts=(1, 1, 1), limits=RULE.limits(), reserve_requirement=0.0, fine_counts=None,
                          detect_jumps=False, islands=1, population=10, generations=30, polish_evaluations=150,
                          results=1, seed=seed)


@pytest.mark.parametrize("seed", [0, 1])
def test_close_ball_gets_the_length_of_least_power(seed):
    space, ball, card = _problem(0.010)
    scan = np.arange(0.024, 0.0521, 0.002)
    powers = np.array([card(length).objective for length in scan])
    best = int(powers.argmin())
    assert 2 < best < len(scan) - 3  # an answer inside the range

    found = optimise_layout(space, ball, _settings(seed))
    design = found.layouts[0]
    standoff, length = design.x
    assert standoff <= 2e-4
    # The power is flat at its least, and steps by a fraction of a percent with every whole turn.
    assert abs(length - scan[best]) <= 4e-3
    assert design.scorecard.objective <= powers[best] * (1 + 1e-9)
    assert design.scorecard.objective == pytest.approx(powers[best], rel=3e-3)
    assert design.scorecard.full_coverage and design.check.ok
    # Far from the limits: the coil is lightly loaded.
    assert design.scorecard.peak_current.worst < 2.0 and design.scorecard.temperature_rise.worst < 5.0


@pytest.mark.parametrize("seed", [0, 1])
def test_far_ball_gets_the_shortest_coil_that_holds_within_the_heat_limit(seed):
    space, ball, card = _problem(0.050)
    coarse = np.arange(0.020, 0.0801, 0.005)
    cards = [card(length) for length in coarse]
    held = np.array([c.full_coverage for c in cards])
    k = int(np.argmax(held))
    assert held[k] and not held[:k].any() and held[k:].all() and k > 3
    # The length of least power, were heat no object, is shorter than that: it does not hold.
    assert coarse[int(np.argmin([c.objective for c in cards]))] <= coarse[k] - 0.010
    # The first length that holds, to half a millimetre.
    fine = np.arange(coarse[k - 1], coarse[k] + 1e-9, 0.0005)
    shortest = next(float(length) for length in fine if card(length).full_coverage)

    found = optimise_layout(space, ball, _settings(seed))
    design = found.layouts[0]
    standoff, length = design.x
    assert design.scorecard.full_coverage
    assert standoff <= 2e-4
    # Whole turns: the first that holds is the same for a range of lengths, and the power grows 0.7 % per mm.
    assert shortest - 1.0e-3 <= length <= shortest + 1.5e-3
    assert design.scorecard.objective == pytest.approx(card(shortest).objective, rel=0.012)
    # It holds at the current limit, and the coil at that current is at the heat limit, to within a turn.
    coil = design.coils[0]
    assert design.scorecard.peak_current.worst == pytest.approx(5.0, rel=0.01)
    assert 39.0 <= design.scorecard.temperature_rise.worst <= 40.0
    assert design.scorecard.n_over_temperature == 0 and design.scorecard.n_limit_active <= 1
    assert coil.turns == int(continuous_ampere_turns(0.030, 0.050, coil.length, 0.6) / 5.0 * (1 + 1e-9))
    assert 39.0 <= winding_heat(coil, 5.0).rise <= 40.0


def test_a_returned_design_is_wound_by_the_rule_and_scores_the_same_from_its_saved_scene():
    space, ball, _ = _problem(0.030)
    settings = SearchSettings(counts=(1, 1, 2), limits=RULE.limits(), reserve_requirement=0.25, fine_counts=(1, 1, 3),
                              detect_jumps=False, islands=1, population=8, generations=6, polish_evaluations=30,
                              results=1, seed=4)
    found = optimise_layout(space, ball, settings)
    design = found.layouts[0]
    saved = json.dumps([{
        "name": coil.name, "position_m": coil.pose.position.tolist(), "quat_xyzw": coil.pose.quat_xyzw.tolist(),
        "inner_radius_m": coil.inner_radius, "outer_radius_m": coil.outer_radius, "length_m": coil.length,
        "turns": coil.turns, "current_A": coil.current, "fill_factor": coil.fill_factor,
    } for coil in design.coils])
    coils = [CircularCoil(c["name"], Pose.from_quat(c["position_m"], c["quat_xyzw"]), c["inner_radius_m"],
                          c["outer_radius_m"], c["length_m"], c["turns"], c["current_A"], 1, True, c["fill_factor"])
             for c in json.loads(saved)]
    assert coils[0].length == pytest.approx(design.x[1], abs=1e-12) and coils[0].fill_factor == 0.6

    grid = region_grid(space.workspace, ball.radius, settings.counts)
    again = hold_map(coils, ball, grid, settings.limits, reserve=True, reserve_count=6,
                     reserve_stride=settings.reserve_stride, detect_jumps=False).scorecard(0.25)
    card = design.scorecard
    assert (again.n_positions, again.n_feasible, again.n_reserve_short) == \
        (card.n_positions, card.n_feasible, card.n_reserve_short)
    for name in ("power", "peak_current", "reserve", "temperature_rise"):
        for figure in ("worst", "median"):
            assert getattr(getattr(again, name), figure) == pytest.approx(getattr(getattr(card, name), figure),
                                                                          rel=1e-9, nan_ok=True)
    assert again.n_over_temperature == card.n_over_temperature == 0
    fine = hold_map(coils, ball, region_grid(space.workspace, ball.radius, settings.fine_counts), settings.limits,
                    detect_jumps=False).scorecard(0.25)
    assert design.fine is not None and fine.objective == pytest.approx(design.fine.objective, rel=1e-9)

    spec = winding_report(coils, settings.limits).coils[0]
    assert spec.within_heat_limit and spec.hold_rise <= 40.0
    assert spec.turns == coils[0].turns and spec.continuous_current >= 5.0
