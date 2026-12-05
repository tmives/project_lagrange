"""The electrical load of a set of coils at steady currents."""

import math
from dataclasses import replace

import numpy as np
import pytest

from fluxlab_engine import (
    HeatModel,
    HoldLimits,
    MagneticSphere,
    drive_load,
    hold_solve,
    presets,
    surface_area,
    warm_power,
    winding_heat,
    winding_resistance,
)

CUBE = presets.six_coil_cube().coils
COIL = CUBE[0]


def test_placeholder_coil_at_five_amperes_by_hand():
    """The coil of gate G26: 0.48146 ohm at 20 C, settling 48.26 K above air of 25 C.

    Warm: 0.48146 x (1 + 0.00393 x 53.26) = 0.58224 ohm, so 2.911 V and 14.556 W at 5 A,
    against 2.407 V and 12.036 W at 20 C.
    """
    load = drive_load([COIL], [5.0]).coils[0]
    assert load is not None
    assert load.current == 5.0
    assert load.resistance_20c == pytest.approx(0.48146, abs=1e-5)
    assert load.voltage_20c == pytest.approx(2.407, abs=1e-3)
    assert load.power_20c == pytest.approx(12.036, abs=1e-3)
    assert load.rise == pytest.approx(48.26, abs=0.01)
    assert load.resistance == pytest.approx(0.58224, abs=1e-4)
    assert load.voltage == pytest.approx(2.911, abs=1e-3)
    assert load.power == pytest.approx(14.556, abs=2e-3)
    assert not load.runaway


@pytest.mark.parametrize("current", [-4.0, -0.3, 0.7, 3.0])
def test_voltage_times_current_is_the_power_and_the_power_is_the_heat_lost(current):
    heat = HeatModel(9.0, 30.0, 50.0)
    load = drive_load([COIL], [current], heat).coils[0]
    assert load is not None
    assert load.voltage * load.current == pytest.approx(load.power, rel=1e-13)
    assert load.voltage_20c * load.current == pytest.approx(load.power_20c, rel=1e-13)
    assert math.copysign(1.0, load.voltage) == math.copysign(1.0, current)
    assert load.power == pytest.approx(heat.film_coefficient * surface_area(COIL) * load.rise, rel=1e-12)
    assert load.power == pytest.approx(float(warm_power(load.power_20c, surface_area(COIL), heat)), rel=1e-12)


def test_totals_add_the_magnitudes_of_the_currents_and_the_powers():
    currents = [3.0, -2.0, 0.0, 1.5, -4.5, 0.25]
    load = drive_load(CUBE, currents)
    assert len(load.coils) == len(load.driven) == 6
    assert load.total_current == pytest.approx(11.25, rel=1e-15)
    each = [winding_heat(coil, i) for coil, i in zip(CUBE, currents, strict=True)]
    assert load.total_power == pytest.approx(sum(w.power for w in each), rel=1e-14)
    assert load.total_power_20c == pytest.approx(sum(w.power_20c for w in each), rel=1e-14)
    assert load.total_power > load.total_power_20c
    # Identical coils: the largest voltage is across the coil with the largest current, which is also the hottest.
    assert load.max_voltage == pytest.approx(4.5 * each[4].resistance, rel=1e-14)
    assert load.max_rise == each[4].rise


def test_a_coil_without_current_draws_nothing_and_keeps_its_resistance():
    idle = drive_load([COIL], [0.0]).coils[0]
    assert idle is not None
    assert (idle.voltage, idle.power, idle.voltage_20c, idle.power_20c, idle.rise) == (0.0, 0.0, 0.0, 0.0, 0.0)
    assert idle.resistance_20c == winding_resistance(COIL)
    # At ambient the copper is 5 K above 20 C.
    assert idle.resistance == pytest.approx(winding_resistance(COIL) * (1 + 0.00393 * 5), rel=1e-14)


def test_coils_not_driven_have_no_entry_and_add_nothing():
    coils = [CUBE[0], replace(CUBE[1], enabled=False), CUBE[2]]
    load = drive_load(coils, [2.0, 9.0, -1.0])
    assert load.coils[1] is None
    assert load.total_current == 3.0
    # The coils' own command currents by default, and the driven coils can be named.
    own = drive_load(coils)
    assert [c.current for c in own.driven] == [coils[0].current, coils[2].current]
    named = drive_load(coils, [2.0, 9.0, -1.0], driven=[1])
    assert [c is None for c in named.coils] == [True, False, True]
    assert named.total_current == 9.0
    nothing = drive_load(coils, driven=[])
    assert (nothing.total_current, nothing.total_power, nothing.max_voltage, nothing.max_rise) == (0.0, 0.0, 0.0, 0.0)


def test_a_coil_without_a_steady_temperature_takes_the_totals_with_it():
    """Above h S / a of 20 degree power the heat cannot leave: 0.30159 / 0.00393 = 76.7 W, 12.6 A here."""
    load = drive_load([COIL, CUBE[1]], [13.0, 1.0])
    hot, cool = load.driven
    assert hot.runaway and not cool.runaway
    assert (hot.rise, hot.resistance, hot.voltage, hot.power) == (math.inf,) * 4
    assert drive_load([COIL], [-13.0]).driven[0].voltage == -math.inf
    assert math.isfinite(hot.power_20c) and math.isfinite(hot.voltage_20c)
    assert load.total_power == math.inf and load.max_voltage == math.inf and load.max_rise == math.inf
    assert load.total_current == 14.0
    assert load.total_power_20c == pytest.approx(hot.power_20c + cool.power_20c)


def test_without_a_temperature_coefficient_warm_and_cold_agree():
    load = drive_load(CUBE, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], HeatModel(temperature_coefficient=0.0))
    for coil in load.driven:
        assert coil.resistance == coil.resistance_20c
        assert coil.voltage == coil.voltage_20c
        assert coil.power == coil.power_20c
    assert load.total_power == load.total_power_20c


def test_one_current_per_coil():
    with pytest.raises(ValueError, match="one current per coil"):
        drive_load(CUBE, [1.0, 2.0])


def test_the_load_of_a_hold_is_that_of_its_currents():
    heat = HeatModel()
    hold = hold_solve(CUBE, MagneticSphere("Ball", (0, 0, 0)), position=(0.01, -0.02, 0.015),
                      limits=HoldLimits(5.0), reserve=False)
    assert hold.status == "feasible"
    load = drive_load(CUBE, hold.currents, heat, driven=hold.contributing)
    np.testing.assert_allclose([c.power_20c for c in load.driven], hold.power, rtol=1e-13)
    np.testing.assert_allclose([c.resistance_20c for c in load.driven], hold.resistance, rtol=1e-13)
    assert load.total_power_20c == pytest.approx(hold.total_power, rel=1e-13)
    assert load.total_current == pytest.approx(float(np.abs(hold.currents).sum()), rel=1e-14)
    # Within the heat limit the warm copper takes 2 to 18 % more than the 20 degree figure.
    assert load.max_rise < heat.max_rise
    assert 1.02 < load.total_power / load.total_power_20c < 1.18
