"""Gate G24: the scorecard of a layout the search returns is the scorecard of that layout.

A search ranks layouts on a quick bound and reports its winners with the
scorecard of Stage 3. Three things are checked on a short search (six
placeholder coils, two access openings, 3 x 3 x 3 nodes, started from the
six-coil cube):

- A returned layout, written down as a saved scene writes it (position,
  quaternion and winding of each coil, as decimal numbers) and built again
  from that, has the same scorecard from `hold_map` called directly: on the
  search's lattice with the reserve and the jumps, and on the finer lattice.
- The reference layout has the scorecard it has outside a search.
- The quick bound errs on one side. It never counts a position as held that
  the hold solve does not hold, and where both hold everywhere its worst-case
  power is not below the scorecard's.

The layouts come back best first by the design key (what is met, then
worst-case power), and a layout is said to beat the reference exactly when
its key is the lower.
"""

import json

import numpy as np
import pytest

from fluxlab_engine import (
    CircularCoil,
    Pose,
    design_key,
    hold_map,
    presets,
    region_grid,
    score_layout,
)
from fluxlab_engine.analysis.optimise import LEVEL


def _saved_and_opened(coils) -> list[CircularCoil]:
    saved = json.dumps([{
        "name": coil.name, "position_m": coil.pose.position.tolist(), "quat_xyzw": coil.pose.quat_xyzw.tolist(),
        "inner_radius_m": coil.inner_radius, "outer_radius_m": coil.outer_radius, "length_m": coil.length,
        "turns": coil.turns, "current_A": coil.current, "fill_factor": coil.fill_factor,
    } for coil in coils])
    return [CircularCoil(c["name"], Pose.from_quat(c["position_m"], c["quat_xyzw"]), c["inner_radius_m"],
                         c["outer_radius_m"], c["length_m"], c["turns"], c["current_A"], 1, True, c["fill_factor"])
            for c in json.loads(saved)]


def _same(a, b) -> None:
    assert (a.n_positions, a.n_feasible, a.n_limit_active, a.n_over_current, a.n_no_balance, a.n_touches_winding) \
        == (b.n_positions, b.n_feasible, b.n_limit_active, b.n_over_current, b.n_no_balance, b.n_touches_winding)
    assert (a.reserve_count, a.n_reserve_short, a.n_jump_pairs, a.n_pairs) \
        == (b.reserve_count, b.n_reserve_short, b.n_jump_pairs, b.n_pairs)
    for name in ("power", "peak_current", "time_constant", "field", "reserve"):
        for figure in ("worst", "median"):
            x, y = getattr(getattr(a, name), figure), getattr(getattr(b, name), figure)
            assert x == pytest.approx(y, rel=1e-9, nan_ok=True), (name, figure)
    assert a.objective == pytest.approx(b.objective, rel=1e-9)
    assert design_key(a) == pytest.approx(design_key(b), rel=1e-9)


def test_returned_scorecards_are_those_of_the_saved_layouts(small_layout_search):
    space, ball, settings, result, _ = small_layout_search
    grid = region_grid(space.workspace, ball.radius, settings.counts)
    fine = region_grid(space.workspace, ball.radius, settings.fine_counts)
    for layout in result.layouts:
        coils = _saved_and_opened(layout.coils)
        card = hold_map(coils, ball, grid, settings.limits, reserve=True, reserve_count=6,
                        reserve_stride=settings.reserve_stride).scorecard(settings.reserve_requirement)
        _same(layout.scorecard, card)
        assert layout.scorecard.reserve_requirement == 0.5 * layout.scorecard.weight
        assert layout.fine is not None
        _same(layout.fine, hold_map(coils, ball, fine, settings.limits, detect_jumps=False).scorecard(
            settings.reserve_requirement))
        assert layout.fine.n_positions == 64 and layout.fine.reserve_count == 0
    # `score_layout` is the same call, for a caller that has a layout and the settings of a search.
    best = result.layouts[0]
    _same(best.fine, score_layout(_saved_and_opened(best.coils), ball, space.workspace, settings, fine=True))


def test_the_reference_has_the_scorecard_it_has_outside_a_search(small_layout_search):
    space, ball, settings, result, _ = small_layout_search
    cube = presets.six_coil_cube().coils
    grid = region_grid(space.workspace, ball.radius, settings.counts)
    assert result.reference is not None and result.reference_fine is not None
    _same(result.reference, hold_map(cube, ball, grid, reserve=True, reserve_stride=2).scorecard(
        settings.reserve_requirement))
    assert result.reference.n_feasible == 23 and result.reference.objective == pytest.approx(76.85, rel=1e-3)


def test_the_quick_bound_errs_on_one_side(small_layout_search):
    _, _, _, result, reports = small_layout_search
    for layout in result.layouts:
        estimate, card = layout.estimate, layout.scorecard
        assert estimate.n_positions == card.n_positions
        assert estimate.n_held <= card.n_feasible
        assert estimate.n_no_balance >= card.n_no_balance
        if estimate.full_coverage:
            assert card.full_coverage
            assert estimate.worst_power >= card.objective * (1 - 1e-9)
            assert estimate.worst_power <= card.objective * 1.05
            assert estimate.worst_peak <= card.limits.max_current * (1 + 1e-9)
    # The search did what it reports: the best estimate never gets worse.
    scores = [report.best.score for report in reports if report.best is not None]
    assert scores == sorted(scores, reverse=True)
    assert reports[-1].evaluations == result.evaluations and reports[-1].fraction == 1.0


def test_layouts_are_ordered_and_compared_by_the_design_key(small_layout_search):
    _, _, _, result, _ = small_layout_search
    keys = [design_key(layout.scorecard) for layout in result.layouts]
    assert keys == sorted(keys)
    reference = design_key(result.reference)
    for layout, key in zip(result.layouts, keys, strict=True):
        beats = key[0] < reference[0] or (key[0] == reference[0] and key[1] < reference[1] * (1 - LEVEL))
        assert result.beats_reference(layout) == beats
    # Started from the reference, a search returns nothing worse than it.
    assert keys[0] <= (reference[0], reference[1] * (1 + 1e-9))
    assert np.isfinite(result.seconds) and result.evaluations > 100
