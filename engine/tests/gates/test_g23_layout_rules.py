"""Gate G23: no layout a search shows or returns breaks the rules.

The rules: no winding inside the coil keep-out, no winding in an access
opening, no two windings through each other. The first two hold for every
vector of variables by the way a layout is built from them; the third is
the search's to keep. All three are checked here with the engine's own
measures of clearance (`analysis.region`), which the search does not use
while it runs: it places coils with sampled clearances, good to about
0.1 mm, and the layouts it returns with the exact ones.

    layouts of random variables, as the search sees them   keep-out and openings within 0.2 mm
    the same, placed exactly                               keep-out and openings within 1e-7 m
    layouts the search scores below the collision tier     windings apart
    best-so-far layouts reported while searching           all rules, within 0.2 mm
    layouts returned                                       all rules; the gap asked for within 0.2 mm
"""

import numpy as np
import pytest

from fluxlab_engine import (
    LayoutSpace,
    Opening,
    Winding,
    Workspace,
    keepout_clearance,
    winding_box_clearance,
    winding_gap,
)
from fluxlab_engine.analysis.optimise import SCORE_COLLIDES, Objective

SAMPLED = 2e-4  # [m] what the sampled clearances of the search may be off by
EXACT = 1e-7  # [m] KEEPOUT_TOLERANCE

WORKSPACE = Workspace.cube()
OPENINGS = (Opening("+z", 0.04), Opening("-x", 0.03))


def _least_gap(coils) -> float:
    return min(winding_gap(a, b) for i, a in enumerate(coils) for b in coils[i + 1:])


def _opening_clearance(space, coils) -> float:
    return min((winding_box_clearance(coil, *opening.box(space.workspace)) for coil in coils
                for opening in space.openings), default=np.inf)


@pytest.mark.parametrize(("symmetry", "count", "on_axis"), [
    ("none", 6, 0), ("mirror", 7, 0), ("mirror2", 8, 0), ("rot2", 6, 2), ("rot3", 7, 1), ("rot4", 8, 0),
])
def test_layouts_of_any_variables_are_outside_the_keepout_and_the_openings(symmetry, count, on_axis):
    windings = (Winding(), Winding(0.02, 0.045, 0.04, 300)) * 4
    space = LayoutSpace(WORKSPACE, windings[:count], symmetry, on_axis, openings=OPENINGS)
    rng = np.random.default_rng(11)
    lower, upper = space.bounds
    placed = 0
    for k in range(12):
        # Every other vector on the limits of some of its variables, where a search spends its time.
        x = rng.uniform(lower, upper)
        if k % 2:
            at_limit = rng.random(space.size) < 0.5
            x[at_limit] = np.where(rng.random(space.size) < 0.5, lower, upper)[at_limit]
        coils = space.decode(x)
        if coils is None:  # no place on a coil's ray is clear of an opening
            assert space.violation(x) is None
            continue
        placed += 1
        assert len(coils) == count
        assert keepout_clearance(coils, WORKSPACE).min() >= -SAMPLED
        assert _opening_clearance(space, coils) >= -SAMPLED
        if placed == 1:
            exact = space.decode(x, exact=True)
            assert exact is not None
            assert keepout_clearance(exact, WORKSPACE).min() >= -EXACT
            assert _opening_clearance(space, exact) >= -EXACT
            check = space.check(exact)
            assert check.keepout.min() >= -EXACT and check.openings >= -EXACT
    assert placed >= 4


def test_layouts_scored_below_the_collision_tier_have_their_windings_apart(small_layout_search):
    space, ball, settings, _, _ = small_layout_search
    objective = Objective(space, ball, settings)
    rng = np.random.default_rng(5)
    lower, upper = space.bounds
    clear = collide = 0
    for _ in range(40):
        x = rng.uniform(lower, upper)
        x[rng.random(space.size) < 0.3] = 0.0  # standoff zero and no tilt: where coils crowd
        x = np.clip(x, lower, upper)
        score = objective(x)
        coils = space.decode(x)
        if coils is None:
            assert score > SCORE_COLLIDES
            continue
        gap = _least_gap(coils)
        if score < SCORE_COLLIDES:
            clear += 1
            assert gap >= space.min_gap - SAMPLED
        else:
            collide += 1
            assert gap < space.min_gap + SAMPLED
    assert clear >= 5 and collide >= 5


def test_layouts_shown_while_searching_keep_the_rules(small_layout_search):
    space, _, _, _, reports = small_layout_search
    shown = [report.coils for report in reports if report.improved]
    assert len(shown) >= 2 and all(coils is not None for coils in shown)
    for coils in shown:
        assert keepout_clearance(coils, space.workspace).min() >= -SAMPLED
        assert _opening_clearance(space, coils) >= -SAMPLED
        assert _least_gap(coils) >= space.min_gap - SAMPLED


def test_layouts_returned_keep_the_rules(small_layout_search):
    space, _, settings, result, _ = small_layout_search
    assert 1 <= len(result.layouts) <= settings.results
    for layout in result.layouts:
        coils = layout.coils
        assert len(coils) == space.count
        clearance = keepout_clearance(coils, space.workspace)
        assert clearance.min() >= -EXACT
        assert _opening_clearance(space, coils) >= -EXACT
        gap = _least_gap(coils)
        assert gap > 0 and gap >= space.min_gap - SAMPLED
        # What the result says of itself is what the engine measures.
        assert layout.check.ok
        assert np.allclose(layout.check.keepout, clearance, atol=1e-12)
        assert layout.check.gap == pytest.approx(gap, abs=1e-12)
        assert layout.check.openings == pytest.approx(_opening_clearance(space, coils), abs=1e-12)
        # The layout is the one its variables give, with the symmetry asked for.
        again = space.decode(layout.x, exact=True)
        assert again is not None
        for a, b in zip(coils, again, strict=True):
            assert np.array_equal(a.pose.position, b.pose.position) and np.array_equal(a.axis, b.axis)
        centre = space.workspace.center
        for operation in space.operations:
            for coil in coils:
                position = (coil.pose.position - centre) @ operation.T + centre
                axis = coil.axis @ operation.T
                assert any(np.allclose(position, other.pose.position, atol=1e-9)
                           and abs(abs(float(axis @ other.axis)) - 1) < 1e-9 for other in coils)
