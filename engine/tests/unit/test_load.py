"""The electrical load of a set of coils at steady currents. The hand calculations are in gate G30."""

import math
from dataclasses import replace

import pytest

from fluxlab_engine import (
    HeatModel,
    drive_load,
    presets,
    surface_area,
    warm_power,
    winding_heat,
    winding_resistance,
)

CUBE = presets.six_coil_cube().coils
COIL = CUBE[0]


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
