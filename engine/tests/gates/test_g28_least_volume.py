"""Gate G28: the guided design finds the least winding volume where it is known, and keeps what it must.

One coil on the vertical above the ball, as in gates G22 and G27, kept
where it stands (`kept_design`). Its inner radius and radial build are
fixed and its length is the variable, so the least volume is the shortest
coil that meets everything, and a scan of the length with the hold map
gives the answer. The coil is wound by the rule with wire of any diameter.

1. Heat decides. With the ball 55 mm below the keep-out a short coil
   cannot hold it within the heat limit; the least volume is the shortest
   coil that holds. Drivers of 5 A.
2. The watt budget decides. With the ball 35 mm below, a coil of 10 mm
   holds, at 4.9 W in the warm copper. Under a budget of 3.5 W the least
   volume is the shortest coil within the budget, about 18 mm. Under a
   budget that no length meets (3.0 W; the least is 3.08 W) the design
   returned is the one of least power, and it says that it is over budget.
3. Current left open. The field and the power of a coil depend on its
   ampere-turns and its section, not on its turn count, so the least
   volume does not depend on what the drivers give: with the current free
   the answer is the length of case 1. The design is then wound to take
   the nominal coil voltage (or the voltage limit) at its largest current,
   and says what current that is.

Then the six-coil cube, sized as a kept layout by the guided design: every
coil stays on its line from the centre, with its axis and its standoff,
and what is returned meets the heat limit and the budget by the hold map
of the coils alone.
"""

import numpy as np
import pytest

from fluxlab_engine import (
    NOMINAL_COIL_VOLTAGE,
    DriveLimits,
    GuidedSettings,
    HeatModel,
    HoldLimits,
    LayoutSpace,
    MagneticSphere,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingRule,
    Workspace,
    guided_design,
    hold_map,
    keepout_clearance,
    kept_design,
    map_supply_power,
    presets,
    region_grid,
    winding_report,
    winding_volume,
)

HEAT = HeatModel()
SHAPES = ShapeRange((0.030, 0.030), (0.020, 0.020), (0.005, 0.080))
FIVE_AMPERES = DriveLimits(5.0)


def _problem(half_height: float, drive: DriveLimits):
    workspace = Workspace.box(np.array([-0.1, -0.1, -half_height]), np.array([0.1, 0.1, half_height]))
    ball = MagneticSphere("Ball", workspace.center)
    start = LayoutSpace(workspace, (Winding(0.030, 0.050, 0.040),), "rot4", on_axis=1).decode(np.array([0.0]))
    assert start is not None
    space = kept_design(workspace, start, WindingRule(wire="ideal"), SHAPES, False, drive)
    assert space.size == 1 and space.shapes.varied == ("length",)
    grid = region_grid(workspace, ball.radius, (1, 1, 1))

    def scored(length: float):
        """The scorecard and the worst-case warm power of the coil of this length, by the hold map."""
        x = np.array([length])
        coils = space.decode(x, exact=True)
        assert coils is not None
        found = hold_map(coils, ball, grid, space.limits_of(x), detect_jumps=False)
        return found.scorecard(), map_supply_power(coils, found, HEAT)

    return workspace, ball, start, scored


def _settings(seed: int) -> SearchSettings:
    return SearchSettings(counts=(1, 1, 1), reserve_requirement=0.0, fine_counts=None, detect_jumps=False,
                          islands=1, population=10, generations=30, polish_evaluations=150, results=1, seed=seed)


def _guided(drive: DriveLimits, budget: float | None = None) -> GuidedSettings:
    return GuidedSettings(search_poses=False, identical=True, power_budget=budget, drive=drive, shapes=SHAPES,
                          wire="ideal")


def _first(lengths, passes) -> float:
    return next(float(length) for length in lengths if passes(length))


@pytest.mark.parametrize("seed", [0, 1])
def test_the_least_volume_is_the_shortest_coil_that_holds_within_the_heat_limit(seed):
    workspace, ball, start, scored = _problem(0.050, FIVE_AMPERES)
    coarse = np.arange(0.020, 0.0801, 0.005)
    held = np.array([scored(length)[0].full_coverage for length in coarse])
    k = int(np.argmax(held))
    assert held[k] and not held[:k].any() and held[k:].all() and k > 3
    shortest = _first(np.arange(coarse[k - 1], coarse[k] + 1e-9, 0.0005),
                      lambda length: scored(length)[0].full_coverage)

    found = guided_design(workspace, ball, start, _guided(FIVE_AMPERES), _settings(seed))
    assert found.mode == "size" and found.symmetry == "rot4" and found.shapes == 1
    design = found.result.layouts[0]
    coil = design.coils[0]
    assert design.meets == "all" and design.scorecard.full_coverage
    assert shortest - 1.0e-3 <= coil.length <= shortest + 1.5e-3
    assert design.volume == pytest.approx(winding_volume(0.030, 0.050, coil.length), rel=1e-12)
    # It holds at the current limit, and the coil at that current is at the heat limit, to within a turn.
    assert design.limits == HoldLimits(5.0)
    assert design.scorecard.peak_current.worst == pytest.approx(5.0, rel=0.01)
    assert 39.0 <= design.scorecard.temperature_rise.worst <= 40.0
    assert design.scorecard.n_over_temperature == 0


@pytest.mark.parametrize("seed", [0, 1])
def test_the_least_volume_within_a_watt_budget_is_the_shortest_coil_that_keeps_it(seed):
    workspace, ball, start, scored = _problem(0.030, FIVE_AMPERES)
    budget = 3.5
    card, power = scored(0.010)
    assert card.full_coverage and power > 4.5  # heat alone would allow a coil this short
    fine = np.arange(0.010, 0.0301, 0.0005)
    shortest = _first(fine, lambda length: scored(length)[1] <= budget)
    assert 0.015 < shortest < 0.021

    found = guided_design(workspace, ball, start, _guided(FIVE_AMPERES, budget), _settings(seed))
    design = found.result.layouts[0]
    coil = design.coils[0]
    assert design.meets == "all"
    # Whole turns: the power steps by a fraction of a percent from one length to the next.
    assert shortest - 1.0e-3 <= coil.length <= shortest + 1.5e-3
    assert design.supply_power <= budget and design.supply_power == pytest.approx(budget, rel=0.02)
    # The figure is that of the hold map of the coils alone: the 20 degree power in the copper as warm as it gets.
    again = hold_map(design.coils, ball, region_grid(workspace, ball.radius, (1, 1, 1)), design.limits,
                     detect_jumps=False)
    assert map_supply_power(design.coils, again, HEAT) == pytest.approx(design.supply_power, rel=1e-9)
    rise = again.scorecard().temperature_rise.worst
    cold = again.scorecard().power.worst
    assert design.supply_power == pytest.approx(cold * HEAT.resistance_factor(rise), rel=1e-9)
    assert design.supply_power > cold * 1.02 and rise < 20.0


def test_a_budget_that_no_design_meets_gets_the_design_that_misses_it_by_least_and_says_so():
    workspace, ball, start, scored = _problem(0.030, FIVE_AMPERES)
    scan = np.arange(0.020, 0.0451, 0.001)
    powers = np.array([scored(length)[1] for length in scan])
    least = int(powers.argmin())
    assert 3.0 < powers[least] < 3.1 and 3 < least < len(scan) - 3

    found = guided_design(workspace, ball, start, _guided(FIVE_AMPERES, 3.0), _settings(0))
    design = found.result.layouts[0]
    assert design.meets == "over_budget" and design.scorecard.full_coverage
    # The power is flat at its least.
    assert abs(design.coils[0].length - scan[least]) <= 4e-3
    assert design.supply_power == pytest.approx(powers[least], rel=3e-3)
    assert design.supply_power > 3.0


@pytest.mark.parametrize("voltage", [None, 6.0])
def test_with_the_current_left_open_the_answer_is_the_same_and_the_design_says_what_it_needs(voltage):
    workspace, ball, start, scored = _problem(0.050, FIVE_AMPERES)
    shortest = _first(np.arange(0.050, 0.0651, 0.0005), lambda length: scored(length)[0].full_coverage)

    drive = DriveLimits(None, voltage, 1.5)
    found = guided_design(workspace, ball, start, _guided(drive), _settings(0))
    design = found.result.layouts[0]
    coil = design.coils[0]
    assert design.meets == "all"
    assert shortest - 1.0e-3 <= coil.length <= shortest + 1.5e-3
    # What it asks of a driver: the coil at its heat limit takes the voltage at the largest current.
    limits = design.limits
    assert limits.peak_current == pytest.approx(1.5 * limits.max_current, rel=1e-12)
    report = winding_report(design.coils, limits, HEAT)
    asked = NOMINAL_COIL_VOLTAGE if voltage is None else voltage
    assert report.driver.resistive_voltage <= asked * (1 + 1e-9)
    assert report.driver.resistive_voltage == pytest.approx(asked, rel=0.01)  # whole turns
    spec = report.coils[0]
    assert spec.within_heat_limit and spec.continuous_current == pytest.approx(limits.max_current, rel=0.01)
    # Fewer volts, more amperes: the current is the power the coil sheds at its heat limit over the voltage.
    assert limits.max_current == pytest.approx(1.5 * spec.continuous_power / asked, rel=0.01)
    assert design.scorecard.peak_current.worst <= limits.max_current * (1 + 1e-9)
    assert 39.0 <= design.scorecard.temperature_rise.worst <= 40.0


def test_a_kept_layout_keeps_its_lines_axes_and_standoffs_and_what_is_returned_meets_the_heat_and_the_budget():
    scene = presets.six_coil_cube()
    workspace = scene.workspace
    ball = MagneticSphere("Ball", workspace.center)
    budget = 80.0
    guided = GuidedSettings(search_poses=False, identical=False, power_budget=budget,
                            drive=DriveLimits(None, None, 1.5))
    settings = SearchSettings(counts=(3, 3, 3), fine_counts=None, detect_jumps=False, islands=1, population=12,
                              generations=10, polish_evaluations=60, results=2, seed=0)
    found = guided_design(workspace, ball, scene.coils, guided, settings, reference=scene.coils,
                          reference_limits=HoldLimits(5.0))
    # Four coils around the vertical are one set, the two on it are one each.
    assert found.mode == "size_each" and found.symmetry == "rot4" and found.shapes == 3
    centre = workspace.center
    designs = found.result.layouts
    assert designs and [design.key for design in designs] == sorted(design.key for design in designs)
    for design in designs:
        assert len(design.coils) == 6 and design.check.ok
        for coil, before in zip(design.coils, scene.coils, strict=True):
            assert coil.name == before.name
            line, line_before = coil.pose.position - centre, before.pose.position - centre
            assert line / np.linalg.norm(line) == pytest.approx(line_before / np.linalg.norm(line_before), abs=1e-9)
            assert coil.axis == pytest.approx(before.axis, abs=1e-9)
            assert keepout_clearance([coil], workspace) == pytest.approx(
                keepout_clearance([before], workspace), abs=1e-6)
        # The four around the vertical are wound alike.
        assert len({(coil.inner_radius, coil.outer_radius, coil.length, coil.turns)
                    for coil in design.coils if abs(coil.axis[2]) < 0.5}) == 1

        # By the hold map of the coils alone, within the currents the design names.
        grid = region_grid(workspace, ball.radius, settings.counts)
        again = hold_map(design.coils, ball, grid, design.limits, reserve=True, reserve_count=6,
                         reserve_stride=settings.reserve_stride, detect_jumps=False)
        card = again.scorecard(settings.reserve_requirement)
        assert card.n_over_temperature == 0
        assert (card.n_feasible, card.n_reserve_short) == (design.scorecard.n_feasible,
                                                           design.scorecard.n_reserve_short)
        assert map_supply_power(design.coils, again, HEAT) == pytest.approx(design.supply_power, rel=1e-9)
        report = winding_report(design.coils, design.limits, HEAT)
        assert all(spec.within_heat_limit for spec in report.coils)
        assert report.driver.resistive_voltage <= NOMINAL_COIL_VOLTAGE * (1 + 1e-9)
        if design.meets == "all":
            assert card.full_coverage and card.n_reserve_short == 0 and design.supply_power <= budget
    best = designs[0]
    assert best.meets == "all"
    compared = found.result.scored_reference
    assert compared is not None and compared.volume == pytest.approx(sum(
        winding_volume(coil.inner_radius, coil.outer_radius, coil.length) for coil in scene.coils))
    assert found.result.beats_reference(best) == (best.key < compared.key)
