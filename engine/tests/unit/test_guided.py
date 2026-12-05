"""The parts of the guided design: drive limits, kept layouts, the volume goal and its phases."""

import math
from dataclasses import replace

import numpy as np
import pytest

from fluxlab_engine import (
    GUIDED_MODES,
    NOMINAL_COIL_VOLTAGE,
    CircularCoil,
    DesignSpace,
    DriveLimits,
    GuidedSettings,
    HeatModel,
    HoldLimits,
    LayoutSpace,
    MagneticSphere,
    OptimiseCancelled,
    Pose,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingRule,
    Workspace,
    coils_volume,
    continuous_power,
    guided_design,
    hold_map,
    keepout_clearance,
    kept_design,
    kept_layout,
    map_supply_power,
    presets,
    region_grid,
    result_key,
    steady_rise,
    surface_area,
    warm_power,
    wind,
    winding_report,
    winding_surface,
    winding_volume,
)
from fluxlab_engine.analysis.optimise import (
    MEETS,
    SCORE_COLLIDES,
    SCORE_OVER_BUDGET,
    SCORE_OVER_CURRENT,
    SCORE_SHORT_OF_RESERVE,
    Objective,
)

WORKSPACE = Workspace.cube()
BALL = MagneticSphere("Ball", (0, 0, 0))
CUBE = presets.six_coil_cube().coils
CORNERS = presets.eight_coil_corners().coils
HEAT = HeatModel()
RANGE = ShapeRange((0.015, 0.045), (0.010, 0.045), (0.015, 0.060))
SECTION = (0.030, 0.050, 0.040)


def test_warm_power_is_the_power_in_copper_at_its_own_steady_temperature():
    surface = winding_surface(*SECTION)
    power = np.array([0.0, 2.0, 9.0])
    warm = warm_power(power, surface, HEAT)
    rise = steady_rise(power, surface, HEAT)
    assert warm == pytest.approx(power * HEAT.resistance_factor(rise), rel=1e-12)
    # At the steady temperature the heat made is the heat lost.
    assert warm == pytest.approx(HEAT.film_coefficient * surface * rise, rel=1e-12)
    assert warm[0] == 0.0 and np.all(warm[1:] > power[1:])
    # At the heat limit it is what the surface sheds there.
    allowed = continuous_power(surface, HEAT)
    assert warm_power(allowed, surface, HEAT) == pytest.approx(
        HEAT.film_coefficient * surface * HEAT.max_rise, rel=1e-12)
    # A coil driven so hard that it has no steady temperature takes no finite power.
    assert warm_power(1e4, surface, HEAT) == math.inf
    # Coil by coil, with a surface each.
    both = warm_power(np.array([[1.0, 2.0], [3.0, 4.0]]), np.array([surface, 2 * surface]), HEAT)
    assert both.shape == (2, 2) and both[0, 1] == pytest.approx(float(warm_power(2.0, 2 * surface, HEAT)))


@pytest.mark.parametrize("wire", ["ideal", "awg"])
def test_a_voltage_limit_caps_the_turns(wire):
    free = WindingRule(2.0, 3.0, wire=wire)
    plain = wind(*SECTION, free)
    assert plain is not None and (plain.heat_limited or wire == "awg")
    hot = HEAT.resistance_factor(HEAT.max_rise)

    def volts(wound) -> float:
        turn_length = math.pi * (SECTION[0] + SECTION[1])
        return 3.0 * hot * free.resistivity * wound.turns * turn_length / wound.wire_area

    asked = 0.5 * volts(plain)
    capped = wind(*SECTION, WindingRule(2.0, 3.0, wire=wire, max_voltage=asked))
    assert capped is not None and capped.turns < plain.turns and not capped.heat_limited
    assert volts(capped) <= asked * (1 + 1e-9)
    if wire == "ideal":
        # One turn more, with the wire that then fills the section, would take more than the limit.
        more = capped.turns + 1
        assert 3.0 * hot * free.resistivity * more * math.pi * (SECTION[0] + SECTION[1]) \
            / (free.max_fill * (SECTION[1] - SECTION[0]) * SECTION[2] / more) > asked
    # A limit above what the heat allows changes nothing.
    assert wind(*SECTION, WindingRule(2.0, 3.0, wire=wire, max_voltage=2 * volts(plain))) == plain
    with pytest.raises(ValueError):
        WindingRule(max_voltage=0.0)


def test_drive_limits_give_the_current_the_coils_are_wound_for():
    small, large = (0.020, 0.030, 0.020), (0.030, 0.060, 0.050)
    assert DriveLimits(6.0, None, 1.5).continuous_current([small, large], HEAT) == pytest.approx(4.0)
    assert DriveLimits(6.0, 3.0, 1.5).continuous_current([small], HEAT) == pytest.approx(4.0)
    # Current free: the coil that sheds the most heat takes the voltage at the largest current.
    hot = HEAT.resistance_factor(HEAT.max_rise)
    for voltage, asked in ((None, NOMINAL_COIL_VOLTAGE), (8.0, 8.0)):
        drive = DriveLimits(None, voltage, 1.5)
        current = drive.continuous_current([small, large], HEAT)
        assert current == pytest.approx(1.5 * hot * continuous_power(winding_surface(*large), HEAT) / asked)
        rule = drive.rule(WindingRule(wire="ideal"), [small, large])
        assert rule.continuous_current == current and rule.peak_current == pytest.approx(1.5 * current)
        assert rule.max_voltage == voltage
        coils = [CircularCoil(f"C{k}", Pose.from_axis((0.3 * k, 0, 0), (0, 0, 1)), *section, wound.turns, 1.0, 1, True,
                              wound.fill_factor)
                 for k, section in enumerate((small, large)) if (wound := wind(*section, rule)) is not None]
        report = winding_report(coils, rule.limits(), HEAT)
        assert [spec.within_heat_limit for spec in report.coils] == [True, True]
        assert report.coils[1].peak_voltage == pytest.approx(asked, rel=0.01)
        assert report.coils[0].peak_voltage < report.coils[1].peak_voltage
        assert report.driver.resistive_voltage <= asked * (1 + 1e-9)
    assert DriveLimits(None, None, 1.0).rule(WindingRule(), [small]).peak_current is None
    for bad in ({"max_current": 0.0}, {"max_voltage": -1.0}, {"peak_ratio": 0.9}, {"max_current": math.inf}):
        with pytest.raises(ValueError):
            DriveLimits(**bad)


@pytest.mark.parametrize("coils, symmetry, on_axis, sets", [(CUBE, "rot4", 2, 3), (CORNERS, "rot4", 0, 2)])
def test_a_kept_layout_has_the_symmetry_of_the_coils_and_gives_them_back(coils, symmetry, on_axis, sets):
    layout, x, order = kept_layout(WORKSPACE, coils)
    assert (layout.symmetry, layout.on_axis, len(layout.orbits)) == (symmetry, on_axis, sets)
    assert sorted(order) == list(range(len(coils)))
    decoded = layout.decode(x)
    assert decoded is not None
    for k, image in enumerate(order):
        assert decoded[image].pose.position == pytest.approx(coils[k].pose.position, abs=1e-6)
        assert abs(float(decoded[image].axis @ coils[k].axis)) == pytest.approx(1.0, abs=1e-9)


def test_a_layout_without_symmetry_is_kept_coil_by_coil():
    lopsided = (
        CircularCoil("A", Pose.from_axis((0.13, 0.02, 0.01), (-1, 0, 0)), 0.02, 0.04, 0.03, 200, 1.0),
        CircularCoil("B", Pose.from_axis((-0.02, 0.15, 0.03), (0, -1, 0.2)), 0.03, 0.05, 0.02, 150, 1.0),
        CircularCoil("C", Pose.from_axis((0.01, -0.02, -0.14), (0, 0, 1)), 0.025, 0.045, 0.04, 300, 1.0),
    )
    layout, x, order = kept_layout(WORKSPACE, lopsided)
    assert layout.symmetry == "none" and order == (0, 1, 2)
    decoded = layout.decode(x)
    assert decoded is not None
    for coil, before in zip(decoded, lopsided, strict=True):
        assert coil.pose.position == pytest.approx(before.pose.position, abs=1e-6)
    # The same four coils with one of them of another size are not images of each other any more.
    ring = list(CUBE[:4])
    assert kept_layout(WORKSPACE, ring)[0].symmetry == "rot4"
    first = ring[0]
    ring[0] = CircularCoil(first.name, first.pose, first.inner_radius, first.outer_radius, first.length * 0.8,
                           first.turns, first.current)
    assert kept_layout(WORKSPACE, ring)[0].symmetry != "rot4"
    with pytest.raises(ValueError, match="centre of the workspace"):
        kept_layout(WORKSPACE, (CircularCoil("Mid", Pose.from_axis((0, 0, 0), (0, 0, 1)), 0.02, 0.04, 0.03, 100, 1.0),))
    with pytest.raises(ValueError):
        kept_layout(WORKSPACE, ())


def test_a_kept_design_varies_the_shapes_only_and_a_coil_follows_its_line():
    one = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE)
    each = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE, per_set=True)
    assert (one.size, one.groups, each.size, each.groups) == (3, 1, 9, 3)
    lower, upper = each.bounds
    assert lower == pytest.approx(np.tile([0.015, 0.010, 0.015], 3))
    assert upper[:3] == pytest.approx([0.045, 0.045, 0.060])
    # The scene's own shapes are the variables of the scene.
    start = one.encode(CUBE)
    assert start == pytest.approx([0.030, 0.020, 0.030])

    small = one.decode(np.array([0.020, 0.012, 0.020]), exact=True)
    large = one.decode(np.array([0.030, 0.030, 0.050]), exact=True)
    assert small is not None and large is not None
    centre = WORKSPACE.center
    for a, b, before in zip(small, large, CUBE, strict=True):
        assert a.name == b.name == before.name
        for coil in (a, b):
            line = coil.pose.position - centre
            assert np.cross(line, before.pose.position - centre) == pytest.approx(np.zeros(3), abs=1e-12)
            assert coil.axis == pytest.approx(before.axis, abs=1e-12)
            assert keepout_clearance([coil], WORKSPACE) == pytest.approx(
                keepout_clearance([before], WORKSPACE), abs=1e-6)
        # The longer coil has its centre further out.
        assert np.linalg.norm(b.pose.position - centre) > np.linalg.norm(a.pose.position - centre) + 0.01
    assert coils_volume(small) == pytest.approx(6 * winding_volume(0.020, 0.032, 0.020))
    assert one.volume_of(np.array([0.020, 0.012, 0.020])) == pytest.approx(coils_volume(small))
    # A size for each set: the four around the vertical share theirs, in the order of the scene.
    mixed = each.decode(np.array([0.020, 0.012, 0.020, 0.030, 0.020, 0.030, 0.025, 0.015, 0.040]), exact=True)
    assert mixed is not None
    lengths = [round(coil.length, 6) for coil in mixed]
    around = [length for coil, length in zip(mixed, lengths, strict=True) if abs(coil.axis[2]) < 0.5]
    assert len(set(around)) == 1 and sorted(set(lengths)) == [0.020, 0.030, 0.040]


def test_designs_with_the_current_left_open_carry_their_own_limits():
    drive = DriveLimits(None, None, 1.5)
    space = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE, drive=drive)
    hot = HEAT.resistance_factor(HEAT.max_rise)
    for x in (np.array([0.020, 0.012, 0.020]), np.array([0.030, 0.030, 0.050])):
        limits = space.limits_of(x, 7e-4)
        section = (x[0], x[0] + x[1], x[2])
        current = 1.5 * hot * continuous_power(winding_surface(*section), HEAT) / NOMINAL_COIL_VOLTAGE
        assert (limits.max_current, limits.min_field, limits.peak_current) == pytest.approx(
            (current, 7e-4, 1.5 * current))
        coils = space.decode(x, exact=True)
        assert coils is not None
        report = winding_report(coils, limits, HEAT)
        assert all(spec.within_heat_limit for spec in report.coils)
        assert report.driver.resistive_voltage <= NOMINAL_COIL_VOLTAGE * (1 + 1e-9)
    objective = Objective(space, BALL, SearchSettings(counts=(3, 3, 3), goal="volume"))
    assert objective.limits(np.array([0.030, 0.030, 0.050])).max_current > \
        objective.limits(np.array([0.020, 0.012, 0.020])).max_current
    # With a current limit every design has the same.
    fixed = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE, drive=DriveLimits(6.0, None, 1.5))
    assert fixed.limits_of(np.array([0.020, 0.012, 0.020])) == fixed.limits_of(np.array([0.030, 0.030, 0.050])) \
        == HoldLimits(4.0, peak_current=6.0)


def test_the_volume_score_is_in_tiers_and_a_design_that_meets_everything_scores_its_volume():
    space = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE, drive=DriveLimits(None, None, 1.5))
    x = np.array([0.035, 0.015, 0.045])

    def score(**settings):
        return Objective(space, BALL, SearchSettings(counts=(3, 3, 3), goal="volume", **settings)).evaluate(x)

    met = score(reserve_requirement=0.0)
    assert met.score == pytest.approx(1e5 * space.volume_of(x)) and met.score < SCORE_SHORT_OF_RESERVE
    assert met.volume == pytest.approx(space.volume_of(x)) and met.n_held == met.n_positions
    assert 0 < met.supply_power < 100 and met.max_current == pytest.approx(space.limits_of(x).max_current)
    # The power is that of the warm copper: above the 20 degree figure, by no more than the factor at the heat limit.
    assert met.worst_power < met.supply_power <= met.worst_power * HEAT.resistance_factor(HEAT.max_rise)
    assert score(reserve_requirement=0.0, power_budget=met.supply_power * 1.001).score == met.score
    over = score(reserve_requirement=0.0, power_budget=met.supply_power * 0.8)
    assert SCORE_OVER_BUDGET <= over.score < SCORE_OVER_CURRENT
    further = score(reserve_requirement=0.0, power_budget=met.supply_power * 0.5)
    assert over.score < further.score < SCORE_OVER_CURRENT
    short = score(reserve_requirement=50.0)
    assert SCORE_SHORT_OF_RESERVE <= short.score < SCORE_OVER_BUDGET and short.n_reserve_short > 0
    # Too small to hold everywhere; so large that the coils run into each other.
    weak = Objective(space, BALL, SearchSettings(counts=(3, 3, 3), goal="volume"))
    assert SCORE_OVER_CURRENT <= weak.evaluate(np.array([0.015, 0.010, 0.015])).score < SCORE_COLLIDES
    assert weak.evaluate(np.array([0.045, 0.045, 0.060])).score >= SCORE_COLLIDES
    # Among designs that miss the same, the smaller scores lower.
    a, b = weak.evaluate(np.array([0.015, 0.010, 0.015])), weak.evaluate(np.array([0.015, 0.010, 0.016]))
    assert a.volume < b.volume
    for bad in ({"goal": "mass"}, {"power_budget": 10.0}, {"goal": "volume", "power_budget": 0.0}):
        with pytest.raises(ValueError):
            SearchSettings(**bad)


def test_results_are_ranked_on_what_they_meet_then_on_volume():
    settings = SearchSettings(counts=(3, 3, 3), goal="volume", power_budget=60.0, reserve_requirement=0.5)
    grid = region_grid(WORKSPACE, BALL.radius, (3, 3, 3))
    space = kept_design(WORKSPACE, CUBE, WindingRule(), RANGE, drive=DriveLimits(None, None, 1.5))
    x = np.array([0.035, 0.015, 0.045])
    coils = space.decode(x, exact=True)
    assert coils is not None
    found = hold_map(coils, BALL, grid, space.limits_of(x), reserve=True, reserve_count=6, reserve_stride=2,
                     detect_jumps=False)
    card = found.scorecard(0.5)
    supply = map_supply_power(coils, found, HEAT)
    assert card.full_coverage and card.n_reserve_short == 0
    # By hand: at every held position the copper power of each coil, warmed to its own steady temperature.
    surface = np.array([surface_area(coil) for coil in coils])
    resistance = np.array([winding_report(coils, space.limits_of(x), HEAT).coils[k].resistance for k in range(6)])
    held = found.feasible.reshape(-1)
    powers = found.currents.reshape(-1, 6)[held] ** 2 * resistance
    assert supply == pytest.approx(float(warm_power(powers, surface, HEAT).sum(axis=1).max()), rel=1e-9)

    assert MEETS == ("all", "reserve_short", "over_budget", "check_short", "not_covered")
    assert result_key(card, 2e-3, 50.0, settings) == (0.0, 2e-3)
    assert result_key(card, 1e-3, 61.0, settings) == (2.0, 1e-3)
    assert result_key(card, 1e-3, math.nan, settings)[0] == 2.0
    # Too weak to hold everywhere: not covered, whatever its power.
    weak = space.decode(np.array([0.015, 0.010, 0.015]), exact=True)
    assert weak is not None
    weak_map = hold_map(weak, BALL, grid, space.limits_of(np.array([0.015, 0.010, 0.015])), detect_jumps=False)
    weak_card = weak_map.scorecard(0.5)
    assert result_key(weak_card, 1e-4, 1.0, settings)[0] == 4.0
    # A design that holds on the search's lattice and not on the finer one of the check ranks after every
    # design that holds on both, whatever else it meets, and before one that does not hold on its own lattice.
    assert result_key(card, 2e-3, 50.0, settings, card) == (0.0, 2e-3)
    assert result_key(card, 2e-3, 50.0, settings, weak_card) == (3.0, 2e-3)
    assert result_key(card, 1e-3, 61.0, settings, weak_card) == (3.0, 1e-3)
    assert result_key(weak_card, 1e-4, 1.0, settings, card)[0] == 4.0
    # The layout search's own ranking does not look at the check.
    assert result_key(card, 2e-3, 50.0, replace(settings, goal="power", power_budget=None), weak_card)[0] == 0.0
    keys = [(4.0, 1e-4), (0.0, 2e-3), (2.0, 1e-3), (0.0, 1.5e-3), (3.0, 5e-4), (1.0, 1e-3)]
    assert sorted(keys) == [(0.0, 1.5e-3), (0.0, 2e-3), (1.0, 1e-3), (2.0, 1e-3), (3.0, 5e-4), (4.0, 1e-4)]


def test_the_two_switches_name_the_four_modes():
    assert GUIDED_MODES == ("size", "size_each", "layout_then_size", "joint")
    modes = {(poses, same): GuidedSettings(search_poses=poses, identical=same).mode
             for poses in (False, True) for same in (False, True)}
    assert modes == {(False, True): "size", (False, False): "size_each", (True, True): "layout_then_size",
                     (True, False): "joint"}
    with pytest.raises(ValueError):
        GuidedSettings(power_budget=0.0)


SMALL = SearchSettings(counts=(3, 3, 3), fine_counts=None, detect_jumps=False, islands=1, population=8,
                       generations=3, polish_evaluations=16, results=2, seed=0)
SIX = {"count": 6, "symmetry": "rot4", "on_axis": 2}


@pytest.mark.parametrize("poses, same, mode, keys", [
    (False, True, "size", ["size", "score"]),
    (False, False, "size_each", ["size", "score"]),
    (True, True, "layout_then_size", ["layout", "size", "score"]),
    (True, False, "joint", ["layout", "size", "joint", "score"]),
])
def test_every_mode_runs_its_phases_in_order_and_reports_progress_that_only_grows(poses, same, mode, keys):
    guided = GuidedSettings(search_poses=poses, identical=same, power_budget=100.0, drive=DriveLimits(None, None, 1.5),
                            shapes=RANGE, **SIX)
    seen = []
    found = guided_design(WORKSPACE, BALL, CUBE, guided, SMALL, seeds=[CUBE], reference=CUBE,
                          reference_limits=HoldLimits(5.0), progress=seen.append)
    assert found.mode == mode and found.symmetry == "rot4" and found.shapes == (1 if same else 3)
    assert found.settings.goal == "volume" and found.settings.power_budget == 100.0
    order = []
    for at in seen:
        if not order or order[-1] != at.key:
            order.append(at.key)
    assert order == keys
    assert {at.phases for at in seen} == {len(keys)}
    assert [at.phase for at in seen] == sorted(at.phase for at in seen) and seen[-1].phase == len(keys)
    fractions = [at.fraction for at in seen]
    assert fractions == sorted(fractions) and fractions[0] >= 0 and fractions[-1] == 1.0
    assert all(0.0 <= at.phase_fraction <= 1.0 for at in seen)
    evaluations = [at.evaluations for at in seen]
    assert evaluations == sorted(evaluations) and evaluations[-1] == found.result.evaluations > 0
    best = [at for at in seen if at.best is not None]
    assert best and all(at.coils is not None and len(at.coils) == 6 for at in best)
    assert sum(at.improved for at in seen) >= 1

    designs = found.result.layouts
    assert 1 <= len(designs) <= 2 and [d.key for d in designs] == sorted(d.key for d in designs)
    for design in designs:
        assert design.limits is not None
        assert design.limits.peak_current == pytest.approx(1.5 * design.limits.max_current)
        assert design.volume == pytest.approx(coils_volume(design.coils)) and design.check.ok
        assert design.meets in MEETS and design.scorecard.limits == design.limits
        shapes = {(round(coil.inner_radius, 9), round(coil.outer_radius, 9), round(coil.length, 9))
                  for coil in design.coils}
        assert len(shapes) == 1 if same else len(shapes) <= 3
    compared = found.result.scored_reference
    assert compared is not None and compared.scorecard.limits == HoldLimits(5.0)
    assert compared.volume == pytest.approx(coils_volume(CUBE))


def test_a_guided_design_is_reproducible_stops_when_asked_and_refuses_what_it_cannot_do():
    guided = GuidedSettings(search_poses=False, identical=True, drive=DriveLimits(6.0, None, 1.5), shapes=RANGE)
    first = guided_design(WORKSPACE, BALL, CUBE, guided, SMALL)
    again = guided_design(WORKSPACE, BALL, CUBE, guided, SMALL)
    assert [d.x.tolist() for d in first.result.layouts] == [d.x.tolist() for d in again.result.layouts]
    assert first.result.scored_reference is None and first.result.reference is None
    assert all(d.limits == HoldLimits(4.0, peak_current=6.0) for d in first.result.layouts)

    calls = []

    def stop() -> bool:
        calls.append(1)
        return len(calls) > 3

    with pytest.raises(OptimiseCancelled):
        guided_design(WORKSPACE, BALL, CUBE, guided, SMALL, should_stop=stop)
    with pytest.raises(ValueError, match="no coils"):
        guided_design(WORKSPACE, BALL, (), guided, SMALL)
    fixed = GuidedSettings(search_poses=False, shapes=ShapeRange((0.03, 0.03), (0.02, 0.02), (0.03, 0.03)))
    with pytest.raises(ValueError, match="nothing is left to vary"):
        guided_design(WORKSPACE, BALL, CUBE, fixed, SMALL)


def test_the_joint_search_returns_nothing_worse_than_the_two_steps_it_starts_from():
    # With the same seed the first two phases of "joint" are those of "layout_then_size", and their designs
    # are scored beside what the joint search finds.
    def run(same: bool):
        guided = GuidedSettings(search_poses=True, identical=same, power_budget=100.0,
                                drive=DriveLimits(None, None, 1.5), shapes=RANGE, **SIX)
        return guided_design(WORKSPACE, BALL, CUBE, guided, SMALL, seeds=[CUBE]).result

    stepped, joint = run(True), run(False)
    assert joint.layouts[0].key <= stepped.layouts[0].key
    assert joint.evaluations > stepped.evaluations
    assert len(joint.layouts) <= SMALL.results and len(stepped.layouts) <= SMALL.results


def test_searching_the_places_sizes_the_scene_s_own_layout_too():
    # One layout is asked for; the cube is sized beside it, and a scene of another count is not.
    one = replace(SMALL, results=1)
    guided = GuidedSettings(search_poses=True, identical=True, drive=DriveLimits(6.0, None, 1.5), shapes=RANGE, **SIX)
    seen: list = []
    guided_design(WORKSPACE, BALL, CUBE, guided, one, progress=seen.append)
    with_cube = max(at.evaluations for at in seen if at.key == "size") \
        - max(at.evaluations for at in seen if at.key == "layout")
    seen.clear()
    guided_design(WORKSPACE, BALL, CUBE[:4], guided, one, progress=seen.append)
    without = max(at.evaluations for at in seen if at.key == "size") \
        - max(at.evaluations for at in seen if at.key == "layout")
    assert with_cube > 1.5 * without


def test_a_layout_search_keeps_its_shape_while_the_places_are_searched():
    # The first phase of "layout_then_size" is a layout search with the scene's shape, in the ranges.
    layout = LayoutSpace(WORKSPACE, (Winding.of(CUBE[0]),) * 6, "rot4", 2)
    start = Winding.of(CUBE[0])
    inner, build, length = RANGE.clip(start.inner_radius, start.outer_radius - start.inner_radius, start.length)
    placing = DesignSpace(layout, WindingRule(), ShapeRange((inner, inner), (build, build), (length, length)), False,
                          DriveLimits(None, None, 1.5))
    assert placing.size == layout.size and placing.shapes.varied == ()
    sizing = DesignSpace(layout, WindingRule(), RANGE, False, DriveLimits(None, None, 1.5),
                         tuple(placing.encode(CUBE).tolist()))
    assert sizing.size == 3
    coils = sizing.decode(np.array([inner, build, length]), exact=True)
    assert coils is not None
    # The layout's own order of the coils, not the scene's: every coil of the cube has one at its place.
    placed = np.array([coil.pose.position for coil in coils])
    for before in CUBE:
        assert np.abs(placed - before.pose.position).max(axis=1).min() < 1e-6
