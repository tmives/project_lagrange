"""Gate G22: the layout search finds the answer of problems whose answer is known.

One coil on the vertical above the ball, its height the only variable. The
search is not told the answer; it starts from random heights.

Thin loop, closed form. A ball that is free to turn lines up with the field,
so on the axis of a loop of radius a with N turns the lift per ampere is
m * N * |dBz/dz|, with

    |dBz/dz| = 3/2 * mu0 * a^2 * h / (a^2 + h^2)^(5/2)   per ampere-turn

at the height h above the ball. It is largest at h = a / 2, which is where
the least current, and so the least power, holds the ball. A winding 2 mm
by 2 mm on a 60 mm radius stands in for the loop: its field differs from
the loop's by about (1 mm / 60 mm)^2.

Thick coil, three ball positions, by scan. With a real winding and the ball
at three heights the worst-case power is the larger of the power at the
lowest and at the highest position, which cross: the best height is at a
kink, not at a smooth minimum. The answer is found here by scanning the
height in 1 mm steps with the full hold map, which shares no code with the
search but the field.
"""

import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import (
    LayoutSpace,
    MagneticSphere,
    SearchSettings,
    Winding,
    Workspace,
    hold_map,
    optimise_layout,
    region_grid,
    winding_copper,
)


def _settings(counts, seed=0) -> SearchSettings:
    return SearchSettings(counts=counts, reserve_requirement=0.0, fine_counts=None, detect_jumps=False, islands=1,
                          population=10, generations=12, polish_evaluations=60, results=1, seed=seed)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_thin_loop_above_the_ball_is_put_at_half_its_radius(seed):
    radius, turns = 0.060, 200
    workspace = Workspace.box(np.array([-0.1, -0.1, -0.01]), np.array([0.1, 0.1, 0.01]))
    ball = MagneticSphere("Ball", workspace.center)
    winding = Winding(inner_radius=radius - 0.001, outer_radius=radius + 0.001, length=0.002, turns=turns)
    space = LayoutSpace(workspace, (winding,), "rot4", on_axis=1)
    assert space.size == 1
    # The answer is inside the range of the variable, not at an end of it.
    lowest, highest = (space.decode(np.array([s]), exact=True)[0].pose.position[2] for s in space.bounds)
    assert lowest < 0.6 * (radius / 2) and highest > 1.5 * (radius / 2)

    found = optimise_layout(space, ball, _settings((1, 1, 1), seed))
    layout = found.layouts[0]
    coil = layout.coils[0]

    height = radius / 2
    lift = ball.moment * turns * 1.5 * mu_0 * radius**2 * height / (radius**2 + height**2) ** 2.5
    current = float(np.linalg.norm(ball.weight())) / lift
    power = current**2 * winding_copper(coil, 0.0).resistance
    assert np.allclose(coil.pose.position[:2], 0.0, atol=1e-12) and abs(abs(coil.axis[2]) - 1.0) < 1e-12
    # The power is flat at its least: 1e-4 of it is 0.5 mm of height.
    assert coil.pose.position[2] == pytest.approx(height, abs=5e-4)
    assert layout.scorecard.objective == pytest.approx(power, rel=5e-4)
    assert layout.scorecard.peak_current.worst == pytest.approx(current, rel=5e-4)
    assert layout.scorecard.full_coverage and layout.check.ok
    assert layout.estimate.worst_power == pytest.approx(layout.scorecard.objective, rel=1e-6)
    assert found.evaluations < 400


def test_thick_coil_is_put_where_a_scan_of_the_height_finds_the_least_worst_case():
    workspace = Workspace.box(np.array([-0.1, -0.1, -0.03]), np.array([0.1, 0.1, 0.03]))
    ball = MagneticSphere("Ball", workspace.center)
    winding = Winding(inner_radius=0.14, outer_radius=0.18, length=0.02, turns=4000)
    space = LayoutSpace(workspace, (winding,), "rot4", on_axis=1)
    grid = region_grid(workspace, ball.radius, (1, 1, 3))

    def worst_power(standoff: float) -> float:
        coils = space.decode(np.array([standoff]), exact=True)
        card = hold_map(coils, ball, grid, detect_jumps=False).scorecard()
        assert card.full_coverage
        return card.objective

    scan = np.linspace(0.026, 0.046, 21)
    powers = np.array([worst_power(s) for s in scan])
    best = int(powers.argmin())
    assert 0 < best < len(scan) - 1  # the scan brackets the answer

    found = optimise_layout(space, ball, _settings((1, 1, 3)))
    layout = found.layouts[0]
    assert abs(layout.x[0] - scan[best]) <= 1.0e-3
    assert layout.scorecard.objective <= powers[best] * (1 + 1e-9)
    assert layout.scorecard.objective >= powers[best] * 0.98  # 1 mm from the kink costs about 1 %
    assert worst_power(float(layout.x[0])) == layout.scorecard.objective
