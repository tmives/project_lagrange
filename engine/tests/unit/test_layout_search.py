"""The quick bound on the hold, the variables of a layout, and the search over them."""

import math
from dataclasses import replace

import numpy as np
import pytest

from fluxlab_engine import (
    HoldLimits,
    LayoutSpace,
    MagneticSphere,
    Opening,
    OptimiseCancelled,
    SearchSettings,
    Winding,
    Workspace,
    design_key,
    hold_map,
    hold_solve,
    keepout_clearance,
    layout_distance,
    optimise_layout,
    presets,
    quick_hold,
    region_grid,
    target_force,
    winding_clearance_to,
    winding_gap,
)
from fluxlab_engine.analysis.optimise import (
    SCORE_COLLIDES,
    SCORE_NO_BALANCE,
    SCORE_OVER_CURRENT,
    SCORE_SHORT_OF_RESERVE,
    Objective,
)
from fluxlab_engine.analysis.quickhold import FEASIBLE, NO_BALANCE, OVER_CURRENT

BALL = MagneticSphere("Ball", (0, 0, 0))
WORKSPACE = Workspace.cube()
CUBE = presets.six_coil_cube().coils
CORNERS = presets.eight_coil_corners().coils
QUICK = SearchSettings(counts=(3, 3, 3), fine_counts=None, detect_jumps=False, islands=1, population=6,
                       generations=2, polish_evaluations=10, results=1)


def _points(counts=(3, 3, 3)) -> np.ndarray:
    return region_grid(WORKSPACE, BALL.radius, counts).points().reshape(-1, 3)


# --- the quick bound ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("coils", [CUBE, CORNERS], ids=["cube", "corners"])
def test_the_bound_reports_only_holds_that_are_holds(coils):
    points = _points()
    limits = HoldLimits()
    found = quick_hold(coils, BALL, points, limits)
    weight = float(np.linalg.norm(BALL.weight()))
    resistance = found.power[found.solved] / np.einsum("pc,pc->p", found.currents, found.currents)[found.solved]
    assert np.all(resistance > 0)
    for k in np.flatnonzero(found.status == FEASIBLE):
        exact = hold_solve(coils, BALL, position=points[k], limits=limits, reserve=False)
        # The currents the bound reports balance the ball within the limits ...
        driven = [coil.__class__(coil.name, coil.pose, coil.inner_radius, coil.outer_radius, coil.length, coil.turns,
                                 float(current), 1, True, coil.fill_factor)
                  for coil, current in zip(coils, found.currents[k], strict=True)]
        force = target_force(driven, BALL, points[k][None, :])
        assert np.linalg.norm(force.net_force[0]) <= 1e-6 * weight
        assert np.abs(found.currents[k]).max() <= limits.max_current * (1 + 1e-9)
        # ... so the least-power hold exists there and takes no more power.
        assert exact.status == "feasible"
        assert exact.total_power <= found.power[k] * (1 + 1e-9)
        assert found.power[k] <= exact.total_power * 1.02


@pytest.mark.parametrize(("coils", "held"), [(CUBE, 23), (CORNERS, 23)], ids=["cube", "corners"])
def test_the_bound_is_tight_on_the_reference_layouts(coils, held):
    grid = region_grid(WORKSPACE, BALL.radius, (3, 3, 3))
    exact = hold_map(coils, BALL, grid, detect_jumps=False)
    found = quick_hold(coils, BALL, grid.points().reshape(-1, 3))
    assert int((found.status == FEASIBLE).sum()) == held == exact.scorecard().n_feasible
    assert set(np.unique(found.status)) <= {FEASIBLE, OVER_CURRENT}
    worst = float(found.power[found.solved].max())
    assert worst == pytest.approx(exact.scorecard().objective, rel=0.01)
    # Over the limit the peak current is an estimate from above of the least that balances.
    over = found.status == OVER_CURRENT
    assert np.all(found.peak_current[over] > HoldLimits().max_current)


def test_the_bound_says_where_nothing_balances_and_takes_a_commanded_ball():
    points = _points()
    pair = CUBE[4:]  # the two coils on the vertical cannot push sideways
    found = quick_hold(pair, BALL, points)
    assert np.any(found.status == NO_BALANCE)
    assert np.all(np.isnan(found.power[found.status == NO_BALANCE]))

    commanded = MagneticSphere("Ball", (0, 0, 0), moment_direction=(0, 0, 1))
    fixed = quick_hold(CORNERS, commanded, points)
    for k in np.flatnonzero(fixed.status == FEASIBLE)[:6]:
        exact = hold_solve(CORNERS, commanded, position=points[k], reserve=False)
        assert exact.status == "feasible"
        assert fixed.power[k] == pytest.approx(exact.total_power, rel=1e-6)


# --- the variables of a layout -----------------------------------------------------------------------------


def test_reference_layouts_are_layouts_of_the_spaces_with_their_symmetry():
    winding = Winding()
    fits = {
        ("none", 0, 6): CUBE, ("rot4", 2, 6): CUBE, ("rot2", 2, 6): CUBE,
        ("none", 0, 8): CORNERS, ("rot4", 0, 8): CORNERS, ("mirror2", 0, 8): CORNERS, ("mirror", 0, 8): CORNERS,
        ("rot2", 0, 8): CORNERS,
    }
    for (symmetry, on_axis, count), coils in fits.items():
        space = LayoutSpace(WORKSPACE, (winding,) * count, symmetry, on_axis)
        x = space.encode(coils)
        assert x is not None, (symmetry, on_axis)
        lower, upper = space.bounds
        assert np.all(x >= lower) and np.all(x <= upper)
        decoded = space.decode(x, exact=symmetry == "rot4")
        assert decoded is not None
        assert layout_distance(decoded, coils, WORKSPACE) < (1e-6 if symmetry == "rot4" else 1e-5), (symmetry, on_axis)
        assert space.violation(x) == 0.0
    # The cube has coils in the mirror planes, which a mirrored set of coils cannot have.
    assert LayoutSpace(WORKSPACE, (winding,) * 6, "mirror2", 2).encode(CUBE) is None
    assert LayoutSpace(WORKSPACE, (winding,) * 6, "mirror").encode(CUBE) is None
    assert LayoutSpace(WORKSPACE, (winding,) * 6, "rot3").encode(CUBE) is None
    assert LayoutSpace(WORKSPACE, (winding,) * 8).encode(CUBE) is None


def test_the_number_of_variables_follows_the_symmetry():
    winding = (Winding(),)
    sizes = {("none", 0, 8): 40, ("mirror", 0, 8): 20, ("mirror", 0, 7): 18, ("mirror2", 0, 8): 10,
             ("rot2", 0, 6): 15, ("rot3", 0, 6): 10, ("rot4", 0, 8): 10, ("rot4", 2, 6): 7, ("rot3", 1, 7): 11,
             ("rot4", 1, 1): 1}
    for (symmetry, on_axis, count), size in sizes.items():
        space = LayoutSpace(WORKSPACE, winding * count, symmetry, on_axis)
        assert (space.size, space.count) == (size, count)
        assert len(space.bounds[0]) == size
    for symmetry, on_axis, count in (("rot4", 0, 6), ("rot3", 2, 6), ("mirror", 1, 6), ("none", 2, 6), ("rot4", 3, 7),
                                     ("spiral", 0, 6)):
        with pytest.raises(ValueError):
            LayoutSpace(WORKSPACE, winding * count, symmetry, on_axis)
    with pytest.raises(ValueError):
        LayoutSpace(WORKSPACE, ())
    with pytest.raises(ValueError):
        LayoutSpace(WORKSPACE, winding, max_tilt=2.0)
    with pytest.raises(ValueError):
        Opening("top", 0.02)


@pytest.mark.parametrize("symmetry", ["none", "mirror", "mirror2", "rot2", "rot3", "rot4"])
def test_decoded_layouts_have_the_symmetry_and_keep_the_rules(symmetry):
    count = 6 if symmetry in ("rot3", "none") else 8
    space = LayoutSpace(WORKSPACE, (Winding(),) * count, symmetry)
    rng = np.random.default_rng(7)
    lower, upper = space.bounds
    centre = WORKSPACE.center
    for _ in range(3):
        x = rng.uniform(lower, upper)
        coils = space.decode(x, exact=True)
        assert coils is not None
        # Constraint by construction: no winding inside the keep-out, whatever the variables.
        assert keepout_clearance(coils, WORKSPACE).min() >= -1e-6
        for operation in space.operations:
            image = [((c.pose.position - centre) @ operation.T + centre, c.axis @ operation.T) for c in coils]
            for position, axis in image:
                assert any(np.allclose(position, c.pose.position, atol=1e-9)
                           and abs(abs(float(axis @ c.axis)) - 1) < 1e-9 for c in coils)
        # The fast measure of the gaps agrees with the engine's.
        violation = space.violation(x)
        gap = min(winding_gap(a, b) for i, a in enumerate(coils) for b in coils[i + 1:])
        assert (violation == 0.0) == (gap >= space.min_gap - 1e-4), (violation, gap)
        assert space.check(coils).gap == pytest.approx(gap, abs=1e-12)


def test_openings_are_kept_clear_and_a_coil_may_surround_one():
    winding = Winding()
    narrow = LayoutSpace(WORKSPACE, (winding,) * 6, "rot4", 2, openings=(Opening("+z", 0.04),))
    x = narrow.encode(CUBE)
    assert x is not None  # the passage runs through the bore of the top coil
    wide = LayoutSpace(WORKSPACE, (winding,) * 6, "rot4", 2, openings=(Opening("+z", 0.05),))
    # ... and no place along the vertical clears a passage that is wider than the bore.
    assert wide.decode(wide.encode(CUBE)) is None and narrow.decode(x) is not None
    assert not wide.check(CUBE).ok and narrow.check(CUBE).ok
    assert narrow.check(CUBE).openings == pytest.approx(0.030 - 0.02 * math.sqrt(2), abs=1e-6)

    side = LayoutSpace(WORKSPACE, (winding,) * 8, openings=(Opening("-x", 0.03), Opening("+z", 0.03)))
    rng = np.random.default_rng(3)
    placed = 0
    for _ in range(10):
        x = rng.uniform(*side.bounds)
        exact = placed < 2
        coils = side.decode(x, exact=exact)
        if coils is None:
            continue
        placed += 1
        tolerance = 1e-7 if exact else 2e-4  # the sampled clearances of a search are good to about 0.1 mm
        for opening in side.openings:
            passage = opening.box(WORKSPACE)
            assert min(winding_clearance_to(c, passage) for c in coils) >= -tolerance
        assert side.check(coils).openings >= -tolerance
        assert keepout_clearance(coils, WORKSPACE).min() >= -tolerance
    assert placed >= 4


def test_positions_the_symmetry_maps_onto_each_other_are_solved_once():
    points = region_grid(WORKSPACE, BALL.radius, (5, 5, 5)).points().reshape(-1, 3)
    counts = {"none": 125, "mirror": 75, "mirror2": 45, "rot2": 65, "rot3": 125, "rot4": 35}
    for symmetry, expected in counts.items():
        count = 6 if symmetry == "rot3" else 8
        index, weight = LayoutSpace(WORKSPACE, (Winding(),) * count, symmetry).representatives(points)
        assert (len(index), int(weight.sum())) == (expected, 125), symmetry
    empty = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4").representatives(np.zeros((0, 3)))
    assert len(empty[0]) == len(empty[1]) == 0


# --- around a sphere ---------------------------------------------------------------------------------------


def test_layouts_around_a_spherical_workspace():
    sphere = Workspace.sphere()
    winding = Winding()
    cube, corners = (build(workspace=sphere).coils for build in (presets.six_coil_cube, presets.eight_coil_corners))
    # The reference layouts stand off the keep-out sphere, and are layouts of the spaces with their symmetry.
    for (symmetry, on_axis, count), coils in {("none", 0, 6): cube, ("rot4", 2, 6): cube, ("rot4", 0, 8): corners,
                                              ("mirror2", 0, 8): corners}.items():
        space = LayoutSpace(sphere, (winding,) * count, symmetry, on_axis)
        x = space.encode(coils)
        assert x is not None, (symmetry, on_axis)
        assert np.all(x >= space.bounds[0]) and np.all(x <= space.bounds[1])
        decoded = space.decode(x, exact=True)
        assert decoded is not None and layout_distance(decoded, coils, sphere) < 1e-6
        assert space.check(coils).ok
    # A sphere is the same seen from every side: a layout that is clear of it is clear turned any way,
    # so the same variables place the same layout whatever the symmetry is taken about.
    turned = LayoutSpace(sphere, (winding,) * 6, "rot3")
    x = np.random.default_rng(2).uniform(*turned.bounds)
    coils = turned.decode(x, exact=True)
    assert coils is not None
    np.testing.assert_allclose(keepout_clearance(coils, sphere).reshape(2, 3).std(axis=1), 0.0, atol=1e-9)
    # An opening breaks that for the turns it is not carried onto itself by.
    opened = LayoutSpace(sphere, (winding,) * 6, "rot3", openings=(Opening("+x", 0.03),))
    again = opened.decode(x, exact=True)
    assert again is None or keepout_clearance(again, sphere).min() >= -1e-7

    # The lattice of the region has the symmetry of the cube's: positions are solved once, as in a box.
    points = region_grid(sphere, BALL.radius, (5, 5, 5)).points().reshape(-1, 3)
    for symmetry, expected in {"none": 125, "mirror": 75, "mirror2": 45, "rot2": 65, "rot3": 125, "rot4": 35}.items():
        count = 6 if symmetry == "rot3" else 8
        index, weight = LayoutSpace(sphere, (winding,) * count, symmetry).representatives(points)
        assert (len(index), int(weight.sum())) == (expected, 125), symmetry


# --- the search --------------------------------------------------------------------------------------------


def test_the_score_is_in_tiers_that_follow_the_ranking():
    winding = Winding()
    space = LayoutSpace(WORKSPACE, (winding,) * 6, "rot4", 2)
    objective = Objective(space, BALL, SearchSettings(counts=(3, 3, 3)))
    cube = objective.evaluate(space.encode(CUBE))
    # The cube misses the limit at 4 of the 27 positions: it is scored on its worst-case power, in that tier.
    assert (cube.n_positions, cube.n_held, cube.n_no_balance) == (27, 23, 0)
    assert SCORE_OVER_CURRENT < cube.score < SCORE_NO_BALANCE
    assert cube.score - SCORE_OVER_CURRENT == pytest.approx(cube.worst_power, rel=0.15)
    assert not cube.full_coverage and not cube.meets and cube.n_reserve_checked == 0
    assert objective(space.encode(CUBE)) == cube.score

    # At a limit the cube holds everywhere within, it is asked for the reserve as well.
    roomy = Objective(space, BALL, SearchSettings(counts=(3, 3, 3), limits=HoldLimits(max_current=20.0)))
    free = roomy.evaluate(space.encode(CUBE))
    assert free.full_coverage and free.n_reserve_checked == 8 and free.n_reserve_short == 0 and free.meets
    assert free.score == pytest.approx(1.02 * free.worst_power, rel=0.05)
    tight = Objective(space, BALL, SearchSettings(counts=(3, 3, 3), limits=HoldLimits(max_current=20.0),
                                                 reserve_requirement=30.0))
    short = tight.evaluate(space.encode(CUBE))
    assert short.full_coverage and short.n_reserve_short > 0 and not short.meets
    assert SCORE_SHORT_OF_RESERVE < short.score < SCORE_OVER_CURRENT

    # Windings closer than the least gap: a tier of its own, without any solve.
    crowded = LayoutSpace(WORKSPACE, (winding,) * 6, "rot4", 2, min_gap=0.02)
    collides = Objective(crowded, BALL, QUICK).evaluate(crowded.encode(CUBE))
    assert collides.score > SCORE_COLLIDES and collides.violation > 0 and collides.n_held == 0


def test_layouts_are_ranked_on_what_they_meet_then_on_power():
    grid = region_grid(WORKSPACE, BALL.radius, (3, 3, 3))
    cube = hold_map(CUBE, BALL, grid, reserve=True, reserve_stride=2, detect_jumps=False)
    roomy = hold_map(CUBE, BALL, grid, HoldLimits(max_current=20.0), reserve=True, reserve_stride=2,
                     detect_jumps=False)
    missing = design_key(cube.scorecard())
    covered = design_key(roomy.scorecard())
    short = design_key(roomy.scorecard(30.0))
    assert missing[0] == 2.0 and covered[0] == 0.0 and short[0] == 1.0
    assert covered < short < missing
    assert missing[1] == pytest.approx(cube.scorecard().objective)
    # Among layouts that do not hold everywhere, this is the scorecard's own ranking with coverage first.
    assert (missing[0] > 0, missing[1]) == cube.scorecard().rank_key(prefer_coverage=True)


def test_layout_distance_ignores_which_coil_is_which_and_how_the_layout_is_turned():
    assert layout_distance(CUBE, CUBE[::-1], WORKSPACE) == pytest.approx(0.0, abs=1e-12)
    turned = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4")
    x = turned.encode(CORNERS)
    assert x is not None
    moved = x.copy()
    moved[4] += 0.02  # the standoff of the first set of four
    apart = layout_distance(CORNERS, turned.decode(moved), WORKSPACE)
    assert 0.008 < apart < 0.015  # four of the eight coils, 20 mm further from the keep-out
    mirrored = [c.__class__(c.name, c.pose.__class__.from_axis(c.pose.position * [-1, 1, 1], c.axis * [-1, 1, 1]),
                            c.inner_radius, c.outer_radius, c.length, c.turns, c.current) for c in turned.decode(moved)]
    assert layout_distance(turned.decode(moved), mirrored, WORKSPACE) < 1e-9
    assert layout_distance(CUBE, CORNERS, WORKSPACE) == math.inf
    assert layout_distance((), (), WORKSPACE) == 0.0


def test_a_search_is_reproducible_reports_its_progress_and_improves_on_its_start():
    space = LayoutSpace(WORKSPACE, (Winding(),) * 6, "rot4", 2)
    seen = []
    first = optimise_layout(space, BALL, QUICK, seeds=[CUBE], reference=CUBE, progress=seen.append)
    again = optimise_layout(space, BALL, QUICK, seeds=[CUBE], reference=CUBE)
    assert len(first.layouts) == 1 and first.evaluations == again.evaluations >= 18
    assert np.array_equal(first.layouts[0].x, again.layouts[0].x)
    assert first.layouts[0].scorecard.objective == again.layouts[0].scorecard.objective

    fractions = [at.fraction for at in seen]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0
    assert [at.stage for at in seen if at.stage != "search"][0] == "polish" and seen[-1].stage == "score"
    assert {at.island for at in seen if at.stage == "search"} == {1}
    assert [at.generation for at in seen if at.stage == "search"] == [0, 1, 2]
    assert seen[0].improved and seen[0].best is not None and seen[0].coils is not None
    assert seen[-1].evaluations == first.evaluations

    # The cube is among the layouts the search starts from, so the result is at least as good, and
    # the reference is scored like the result.
    layout = first.layouts[0]
    assert first.reference is not None and first.reference.objective == pytest.approx(76.85, rel=1e-3)
    assert design_key(layout.scorecard) <= design_key(first.reference)
    assert first.beats_reference(layout) == (
        layout.scorecard.objective < first.reference.objective * (1 - 1e-3) or layout.scorecard.full_coverage)
    assert layout.check.ok and layout.fine is None and first.reference_fine is None
    assert optimise_layout(space, BALL, QUICK).reference is None


def test_worker_processes_give_the_same_layouts():
    space = LayoutSpace(WORKSPACE, (Winding(),) * 6, "rot4", 2)
    settings = SearchSettings(counts=(3, 3, 3), fine_counts=None, detect_jumps=False, islands=1, population=6,
                              generations=1, polish_evaluations=0, results=1)
    here = optimise_layout(space, BALL, settings, seeds=[CUBE])
    there = optimise_layout(space, BALL, replace(settings, workers=2), seeds=[CUBE])
    assert np.array_equal(here.layouts[0].x, there.layouts[0].x)
    assert here.layouts[0].scorecard.objective == there.layouts[0].scorecard.objective
    assert here.evaluations == there.evaluations


def test_a_search_stops_when_asked_and_refuses_what_it_cannot_search():
    space = LayoutSpace(WORKSPACE, (Winding(),) * 6, "rot4", 2)
    calls = []

    def after_a_while() -> bool:
        calls.append(1)
        return len(calls) > 20

    with pytest.raises(OptimiseCancelled):
        optimise_layout(space, BALL, SearchSettings(counts=(3, 3, 3), generations=1000), should_stop=after_a_while)
    assert len(calls) == 21

    for bad in ({"counts": (3, 3)}, {"population": 4}, {"islands": 0}, {"reserve_requirement": -1.0},
                {"results": 0}, {"fine_counts": (0, 3, 3)}, {"workers": -1}):
        with pytest.raises(ValueError):
            SearchSettings(**bad)
    # Coils that cannot be clear of each other: every layout collides, and the search says so.
    crowded = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4", min_gap=0.5, max_standoff=0.0)
    with pytest.raises(ValueError, match="no layout whose coils are clear"):
        optimise_layout(crowded, BALL, QUICK)
