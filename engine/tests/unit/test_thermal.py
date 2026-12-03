"""The steady-state heat model of a winding."""

import math

import numpy as np
import pytest

from fluxlab_engine import (
    HeatModel,
    continuous_ampere_turns,
    continuous_current,
    continuous_power,
    presets,
    steady_rise,
    surface_area,
    winding_heat,
    winding_resistance,
    winding_surface,
)
from helpers import SHAPES, bench_coil

COIL = presets.six_coil_cube().coils[0]


def test_surface_is_the_outer_cylinder_the_bore_and_both_end_faces():
    r1, r2, length = 0.030, 0.050, 0.030
    by_parts = 2 * math.pi * r2 * length + 2 * math.pi * r1 * length + 2 * math.pi * (r2**2 - r1**2)
    assert winding_surface(r1, r2, length) == pytest.approx(by_parts, rel=1e-14)
    assert surface_area(COIL) == pytest.approx(0.0251327, rel=1e-5)  # 251 cm^2
    # A solid block has no bore; a thin ring is nearly all end face.
    assert winding_surface(0.0, 0.05, 0.1) == pytest.approx(2 * math.pi * 0.05 * 0.1 + 2 * math.pi * 0.05**2)


def test_defaults_and_validation():
    heat = HeatModel()
    assert (heat.film_coefficient, heat.ambient, heat.max_rise) == (12.0, 25.0, 40.0)
    assert heat.max_temperature == 65.0
    assert heat.ambient_factor == pytest.approx(1 + 0.00393 * 5)
    assert heat.resistance_factor(40.0) == pytest.approx(1 + 0.00393 * 45)
    for bad in ({"film_coefficient": 0.0}, {"max_rise": -1.0}, {"ambient": 500.0}, {"temperature_coefficient": -1e-3},
                {"film_coefficient": math.nan}):
        with pytest.raises(ValueError):
            HeatModel(**bad)


@pytest.mark.parametrize("current", [0.5, 2.0, 4.0, 5.0])
def test_at_the_steady_temperature_the_heat_made_is_the_heat_lost(current):
    heat = HeatModel()
    found = winding_heat(COIL, current, heat)
    assert not found.runaway
    # Made: I^2 R at the coil's own temperature. Lost: h S dT.
    resistance = winding_resistance(COIL) * (1 + heat.temperature_coefficient * (found.temperature - 20.0))
    assert found.resistance == pytest.approx(resistance, rel=1e-13)
    assert found.power == pytest.approx(current**2 * resistance, rel=1e-13)
    assert found.power == pytest.approx(heat.film_coefficient * found.surface_area * found.rise, rel=1e-12)
    assert found.power > found.power_20c == pytest.approx(current**2 * winding_resistance(COIL))


def test_the_continuous_current_settles_at_the_heat_limit():
    for heat in (HeatModel(), HeatModel(8.0, 30.0, 60.0), HeatModel(20.0, 20.0, 25.0, 0.0)):
        limit = continuous_current(COIL, heat)
        assert winding_heat(COIL, limit, heat).rise == pytest.approx(heat.max_rise, rel=1e-12)
        assert winding_heat(COIL, limit, heat).continuous_current == limit
        assert winding_heat(COIL, 1.01 * limit, heat).rise > heat.max_rise
        assert limit**2 * winding_resistance(COIL) == pytest.approx(continuous_power(surface_area(COIL), heat))
    # Without the copper warming, the limit is the plain balance P = h S dT.
    plain = HeatModel(12.0, 20.0, 40.0, 0.0)
    assert continuous_power(0.025, plain) == pytest.approx(12.0 * 0.025 * 40.0)


def test_placeholder_coil_takes_about_ten_watts():
    """The estimate of ADR 0003 (T8): about 10 W for the placeholder coil in still air."""
    assert continuous_power(surface_area(COIL)) == pytest.approx(10.25, abs=0.01)
    assert continuous_current(COIL) == pytest.approx(4.614, abs=1e-3)
    assert continuous_ampere_turns(0.030, 0.050, 0.030, 0.6) == pytest.approx(922.8, abs=0.1)
    # 5 A, the current limit of Stages 2 to 4, is above it.
    assert winding_heat(COIL, 5.0).rise == pytest.approx(48.26, abs=0.01)


def test_continuous_ampere_turns_do_not_depend_on_the_turn_count():
    for r1, r2, length in SHAPES:
        expected = continuous_ampere_turns(r1, r2, length, 0.6)
        for turns in (1, 37, 1000):
            coil = bench_coil().__class__.from_diameters("c", (0, 0, 0), (0, 0, 1), 2 * r1, 2 * r2, length, turns, 1.0)
            assert turns * continuous_current(coil) == pytest.approx(expected, rel=1e-12)
    with pytest.raises(ValueError, match="cross-section"):
        continuous_ampere_turns(0.03, 0.03, 0.03, 0.6)


def test_a_coil_driven_too_hard_has_no_steady_temperature():
    heat = HeatModel()
    surface = surface_area(COIL)
    runaway = heat.film_coefficient * surface / heat.temperature_coefficient  # [W] at 20 degree resistance
    assert math.isinf(float(steady_rise(runaway, surface, heat)))
    assert math.isinf(float(steady_rise(2 * runaway, surface, heat)))
    assert math.isfinite(float(steady_rise(0.99 * runaway, surface, heat)))
    hot = winding_heat(COIL, math.sqrt(1.1 * runaway / winding_resistance(COIL)), heat)
    assert hot.runaway and math.isinf(hot.power) and math.isinf(hot.temperature)


def test_rise_broadcasts_and_keeps_missing_values():
    surface = np.array([0.02, 0.03])
    power = np.array([[0.0, 5.0], [np.nan, 1e6]])
    rise = steady_rise(power, surface)
    assert rise.shape == (2, 2)
    assert rise[0, 0] == 0.0 and 0 < rise[0, 1] < 40.0
    assert np.isnan(rise[1, 0]) and np.isinf(rise[1, 1])
