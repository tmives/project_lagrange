"""The variables of a design: a layout and the shapes of its windings."""

import numpy as np
import pytest

from fluxlab_engine import (
    DesignSpace,
    HoldLimits,
    LayoutSpace,
    MagneticSphere,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingRule,
    Workspace,
    optimise_layout,
    presets,
    wind,
    winding_gap,
)
from fluxlab_engine.analysis.optimise import SCORE_NOT_PLACED, Objective

WORKSPACE = Workspace.cube()
BALL = MagneticSphere("Ball", (0, 0, 0))
CORNERS = presets.eight_coil_corners().coils
CUBE = presets.six_coil_cube().coils
RULE = WindingRule(5.0, 7.5)
RANGE = ShapeRange((0.015, 0.045), (0.010, 0.045), (0.015, 0.060))


def test_shape_range():
    assert ShapeRange().varied == ()
    assert RANGE.varied == ("inner_radius", "build", "length")
    assert ShapeRange(build=(0.01, 0.03)).varied == ("build",)
    fixed = ShapeRange.fixed(Winding(0.02, 0.05, 0.04))
    assert fixed.varied == () and fixed.inner_radius == (0.02, 0.02) and fixed.length == (0.04, 0.04)
    assert fixed.build == pytest.approx((0.03, 0.03))
    assert RANGE.clip(0.1, 0.001, 0.03) == (0.045, 0.010, 0.03)
    for bad in ({"inner_radius": (0.03, 0.02)}, {"build": (0.0, 0.01)}, {"length": (-0.01, 0.01)},
                {"inner_radius": (-0.01, 0.01)}, {"length": (0.01, float("inf"))}):
        with pytest.raises(ValueError):
            ShapeRange(**bad)
    # A solid coil is allowed: an inner radius of nothing.
    assert ShapeRange(inner_radius=(0.0, 0.01)).inner_radius == (0.0, 0.01)


def test_variables_are_those_of_the_layout_and_then_the_shapes():
    layout = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4")
    one = DesignSpace(layout, RULE, RANGE)
    each = DesignSpace(layout, RULE, RANGE, per_set=True)
    assert (one.count, one.groups, one.size) == (8, 1, layout.size + 3)
    assert (each.groups, each.size) == (2, layout.size + 6)
    lower, upper = each.bounds
    np.testing.assert_array_equal(lower[:layout.size], layout.bounds[0])
    np.testing.assert_array_equal(lower[layout.size:], [0.015, 0.010, 0.015] * 2)
    np.testing.assert_array_equal(upper[layout.size:], [0.045, 0.045, 0.060] * 2)
    assert one.workspace is WORKSPACE and one.operations is layout.operations
    # A fixed dimension is not a variable.
    fixed = DesignSpace(layout, RULE, ShapeRange(build=(0.01, 0.03)))
    assert fixed.size == layout.size + 1
    assert fixed.shapes_of(np.r_[layout.bounds[0], 0.02]) == [(0.030, 0.050, 0.030)]
    with pytest.raises(ValueError, match="variables"):
        one.decode(np.zeros(3))


def test_decoded_coils_have_the_shapes_and_are_wound_by_the_rule():
    layout = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4")
    space = DesignSpace(layout, RULE, RANGE, per_set=True)
    x = np.r_[layout.encode(CORNERS), 0.020, 0.030, 0.040, 0.035, 0.012, 0.025]
    coils = space.decode(x)
    assert len(coils) == 8
    for coil, shape in zip(coils, [(0.020, 0.050, 0.040)] * 4 + [(0.035, 0.047, 0.025)] * 4, strict=True):
        assert (coil.inner_radius, coil.outer_radius, coil.length) == pytest.approx(shape)
        found = wind(*shape, RULE)
        assert (coil.turns, coil.fill_factor) == (found.turns, found.fill_factor)
    assert coils[0].turns != coils[4].turns
    # The places are those the layout space gives the same windings.
    windings = tuple(Winding.of(coil) for coil in coils)
    same = LayoutSpace(WORKSPACE, windings, "rot4").decode(x[:layout.size])
    for a, b in zip(coils, same, strict=True):
        np.testing.assert_array_equal(a.pose.position, b.pose.position)
        np.testing.assert_array_equal(a.axis, b.axis)
    assert space.violation(x) == LayoutSpace(WORKSPACE, windings, "rot4").violation(x[:layout.size])
    assert space.check(coils).ok == (min(winding_gap(a, b) for i, a in enumerate(coils) for b in coils[i + 1:])
                                     >= layout.min_gap)
    # Values outside the ranges are brought back to them.
    wide = space.decode(np.r_[x[:layout.size], 1.0, 1.0, 1.0, 0.0, 0.0, 0.0])
    assert (wide[0].inner_radius, wide[0].length) == (0.045, 0.060)
    assert (wide[4].inner_radius, wide[4].length) == (0.015, 0.015)
    # One shape for all.
    one = DesignSpace(layout, RULE, RANGE)
    coils = one.decode(np.r_[layout.encode(CORNERS), 0.025, 0.020, 0.030])
    assert {(coil.inner_radius, coil.outer_radius, coil.length, coil.turns) for coil in coils} == \
        {(0.025, 0.045, 0.030, wind(0.025, 0.045, 0.030, RULE).turns)}


@pytest.mark.parametrize("per_set", [False, True])
def test_encode_gives_back_the_places_and_the_shapes(per_set):
    layout = LayoutSpace(WORKSPACE, (Winding(),) * 8, "rot4")
    space = DesignSpace(layout, RULE, RANGE, per_set=per_set)
    shapes = [0.020, 0.030, 0.040, 0.035, 0.012, 0.025] if per_set else [0.020, 0.030, 0.040]
    x = np.r_[layout.encode(CORNERS), shapes]
    x[4] = 0.004  # a standoff
    coils = space.decode(x, exact=True)
    again = space.encode(coils)
    np.testing.assert_allclose(again, x, atol=2e-4)
    back = space.decode(again, exact=True)
    for a, b in zip(coils, back, strict=True):
        np.testing.assert_allclose(a.pose.position, b.pose.position, atol=3e-4)
        assert (a.turns, a.inner_radius, a.outer_radius, a.length) == pytest.approx(
            (b.turns, b.inner_radius, b.outer_radius, b.length))
    # Coils of another shape start the search at the nearest shape of the ranges; other coil counts do not fit.
    small = DesignSpace(layout, RULE, ShapeRange((0.010, 0.020), (0.010, 0.015), (0.015, 0.020)), per_set)
    start = small.encode(CORNERS)
    assert start is not None
    np.testing.assert_allclose(start[layout.size:layout.size + 3], [0.020, 0.015, 0.020])
    assert space.encode(CUBE) is None


def test_a_shape_that_cannot_be_wound_is_not_a_design():
    layout = LayoutSpace(WORKSPACE, (Winding(),) * 6, "rot4", on_axis=2)
    tiny = ShapeRange((0.030, 0.030), (0.0001, 0.020), (0.0001, 0.030))
    space = DesignSpace(layout, WindingRule(5.0), tiny)
    x = np.r_[layout.encode(CUBE), 0.0001, 0.0001]
    assert space.decode(x) is None and space.violation(x) is None
    settings = SearchSettings(counts=(1, 1, 1), fine_counts=None)
    assert Objective(space, BALL, settings)(x) == SCORE_NOT_PLACED
    assert space.encode([coil.__class__(coil.name, coil.pose, 0.03, 0.0301, 0.0001, 1, 1.0) for coil in CUBE]) is None


def test_a_search_runs_on_a_design_space_and_checks_its_limits():
    layout = LayoutSpace(WORKSPACE, (Winding(),) * 6, "rot4", on_axis=2)
    space = DesignSpace(layout, RULE, ShapeRange(length=(0.020, 0.040)))
    settings = SearchSettings(counts=(1, 1, 1), limits=RULE.limits(), fine_counts=None, detect_jumps=False, islands=1,
                              population=6, generations=2, polish_evaluations=10, results=1)
    found = optimise_layout(space, BALL, settings, seeds=[CUBE])
    design = found.layouts[0]
    assert len(design.x) == space.size and design.check.ok
    length = design.coils[0].length
    assert 0.020 <= length <= 0.040
    assert {coil.turns for coil in design.coils} == {wind(0.030, 0.050, length, RULE).turns}
    assert design.scorecard.limits == HoldLimits(5.0, peak_current=7.5)
    assert design.scorecard.n_over_temperature == 0
    for limits in (HoldLimits(5.0), HoldLimits(4.0, peak_current=7.5)):
        with pytest.raises(ValueError, match="wound for"):
            optimise_layout(space, BALL, SearchSettings(counts=(1, 1, 1), limits=limits, fine_counts=None))
