"""Gate G18: copper power depends on ampere-turns, not on the turn count.

For a winding of a given section and fill factor, P = (N I)^2 rho l / (k A).
So the same hold, wound with a different number of turns, takes currents in
inverse proportion and the same power, coil by coil. The hold solve is run
on the six-coil cube wound with 50, 200 and 800 turns per coil, the current
limit scaled to the same 1000 ampere-turns. Tolerance 1e-8 (the solver's own
convergence; the copper formula itself is exact, 1e-13 in the unit tests).
"""

import dataclasses

import numpy as np
import pytest

from fluxlab_engine import HoldLimits, MagneticSphere, hold_solve, presets, winding_copper

BALL = MagneticSphere("Ball", (0, 0, 0))
POSITIONS = [(0, 0, 0), (0.02, 0.01, -0.01), (0.04, -0.02, 0.04), (0, 0, -0.02)]


def _cube(turns):
    return presets.six_coil_cube(dataclasses.replace(presets.DEFAULT_TEMPLATE, turns=turns)).coils


def test_placeholder_coil_resistance():
    """0.48 ohm at fill 0.6 and 20 C; 12 W at 5 A (ADR 0003)."""
    coil = presets.six_coil_cube().coils[0]
    copper = winding_copper(coil, 5.0)
    assert copper.resistance == pytest.approx(0.4815, abs=5e-5)
    assert copper.power == pytest.approx(12.04, abs=0.01)
    assert copper.voltage == pytest.approx(2.407, abs=1e-3)
    assert copper.current_density == pytest.approx(2.778e6, rel=1e-3)  # A/m^2: 2.8 A/mm^2


@pytest.mark.parametrize("position", POSITIONS)
@pytest.mark.parametrize("orientation", ["free", "commanded"])
def test_hold_power_is_the_same_for_any_turn_count(position, orientation):
    direction = None if orientation == "free" else (0, 0, 1)
    ball = dataclasses.replace(BALL, moment_direction=direction)
    base = hold_solve(_cube(200), ball, position=position, limits=HoldLimits(5.0))
    for turns in (50, 800):
        other = hold_solve(_cube(turns), ball, position=position, limits=HoldLimits(5.0 * 200 / turns))
        assert other.status == base.status
        assert other.limit_active == base.limit_active
        if not base.solved:
            continue
        np.testing.assert_allclose(other.currents * turns, base.currents * 200, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(other.power, base.power, rtol=1e-6, atol=1e-8)
        assert other.total_power == pytest.approx(base.total_power, rel=1e-8)
        np.testing.assert_allclose(other.current_density, base.current_density, rtol=1e-6, atol=1.0)
        np.testing.assert_allclose(other.resistance, base.resistance * (turns / 200) ** 2, rtol=1e-12)
        np.testing.assert_allclose(other.B, base.B, rtol=1e-6, atol=1e-10)
        np.testing.assert_allclose(other.stiffness.eigenvalues, base.stiffness.eigenvalues, rtol=1e-5, atol=1e-6)
        if base.least_peak_current is not None:
            assert other.least_peak_current * turns == pytest.approx(base.least_peak_current * 200, rel=1e-6)
        if base.reserve is not None:
            np.testing.assert_allclose(other.reserve.frozen, base.reserve.frozen, rtol=1e-6, atol=1e-9)
            assert other.reserve.force == pytest.approx(base.reserve.force, rel=1e-3, abs=1e-6)


def test_hold_power_scales_inversely_with_the_fill_factor():
    base = hold_solve(_cube(200), BALL, reserve=False)
    loose = presets.six_coil_cube(dataclasses.replace(presets.DEFAULT_TEMPLATE, fill_factor=0.3)).coils
    result = hold_solve(loose, BALL, reserve=False)
    np.testing.assert_allclose(result.currents, base.currents, rtol=1e-8)
    assert result.total_power == pytest.approx(2 * base.total_power, rel=1e-8)
    np.testing.assert_allclose(result.current_density, 2 * base.current_density, rtol=1e-8)
