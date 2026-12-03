"""Wire gauges, the winding rule, the inductance of a section and the winding spec."""

import math
from dataclasses import replace

import pytest
from scipy.constants import mu_0
from scipy.special import ellipe, ellipk

from fluxlab_engine import (
    AWG_GAUGES,
    COPPER_DENSITY,
    COPPER_RESISTIVITY_20C,
    HeatModel,
    HoldLimits,
    WindingRule,
    awg_area,
    awg_diameter,
    coil_inductance,
    continuous_ampere_turns,
    nearest_awg,
    presets,
    rewind,
    section_inductance,
    suggested_supply,
    wind,
    winding_heat,
    winding_report,
    winding_resistance,
    wound_winding,
)
from helpers import SHAPES

COIL = presets.six_coil_cube().coils[0]

# Bare diameter [mm] and resistance [ohm/km] at 20 degrees C of the standard wire table (ASTM B258, 100 % IACS).
TABLE = {10: (2.588, 3.277), 14: (1.628, 8.286), 18: (1.024, 20.95), 22: (0.6438, 52.96), 26: (0.4049, 133.9),
         30: (0.2546, 338.6), 36: (0.1270, 1361.0), 40: (0.07987, 3441.0)}


@pytest.mark.parametrize("gauge", sorted(TABLE))
def test_gauges_are_those_of_the_wire_table(gauge):
    diameter, per_km = TABLE[gauge]
    assert awg_diameter(gauge) * 1e3 == pytest.approx(diameter, rel=5e-4)
    assert COPPER_RESISTIVITY_20C / awg_area(gauge) * 1e3 == pytest.approx(per_km, rel=1.5e-3)
    assert nearest_awg(diameter * 1e-3) == gauge
    assert nearest_awg(diameter * 1.05e-3) == gauge  # a neighbouring gauge is 12 % away


def test_six_gauges_double_the_diameter():
    assert AWG_GAUGES[0] == 10 and AWG_GAUGES[-1] == 40
    for gauge in (10, 20, 30):
        assert awg_diameter(gauge) / awg_diameter(gauge + 6) == pytest.approx(2.0, rel=5e-3)
        assert awg_area(gauge) / awg_area(gauge + 1) == pytest.approx(1.261, rel=1e-3)


def test_rule_validation():
    for bad in ({"continuous_current": 0.0}, {"peak_current": 4.0}, {"max_fill": 0.0}, {"max_fill": 1.2},
                {"wire": "square"}, {"max_ampere_turns": -5.0}, {"gauges": ()}):
        with pytest.raises(ValueError):
            WindingRule(**bad)
    rule = WindingRule(4.0, 6.0)
    assert rule.peak == 6.0 and WindingRule(4.0).peak == 4.0
    assert rule.limits() == HoldLimits(4.0, peak_current=6.0)
    assert rule.limits(1e-3) == HoldLimits(4.0, 1e-3, 6.0)
    assert WindingRule.for_limits(HoldLimits(3.0, peak_current=4.5), max_fill=0.5) == WindingRule(3.0, 4.5, 0.5)


@pytest.mark.parametrize("shape", [*SHAPES[:2], SHAPES[3], (0.02, 0.06, 0.05), (0.035, 0.0497, 0.0412)])
@pytest.mark.parametrize("current", [1.0, 5.0, 8.0])
def test_a_wound_coil_fits_its_section_and_keeps_the_heat_limit_and_one_turn_more_would_not(shape, current):
    rule = WindingRule(current)
    found = wind(*shape, rule)
    assert found is not None and found.awg in AWG_GAUGES
    r1, r2, length = shape
    section = (r2 - r1) * length
    assert found.wire_area == awg_area(found.awg)
    assert found.fill_factor == pytest.approx(found.turns * found.wire_area / section, rel=1e-13)
    assert found.fill_factor <= rule.max_fill * (1 + 1e-9)
    coil = replace(COIL, inner_radius=r1, outer_radius=r2, length=length, turns=found.turns,
                   fill_factor=found.fill_factor)
    assert winding_heat(coil, current).rise <= rule.heat.max_rise * (1 + 1e-9)

    def allowed(gauge: int, turns: int) -> bool:
        fill = turns * awg_area(gauge) / section
        if fill > rule.max_fill * (1 + 1e-9):
            return False
        return winding_heat(replace(coil, turns=turns, fill_factor=fill), current).rise <= 40.0 * (1 + 1e-9)

    # No gauge of the table takes more turns within both limits.
    assert allowed(found.awg, found.turns)
    assert not any(allowed(gauge, found.turns + 1) for gauge in AWG_GAUGES)
    # Wire of any diameter takes the turns the heat allows in a full section, and a gauge at most 12 % fewer.
    ideal = wind(*shape, replace(rule, wire="ideal"))
    assert ideal is not None and ideal.awg is None and ideal.fill_factor == rule.max_fill and ideal.heat_limited
    assert ideal.turns == math.floor(continuous_ampere_turns(r1, r2, length, 0.6) / current * (1 + 1e-9))
    assert ideal.turns / 1.13 - 1 <= found.turns <= ideal.turns


def test_the_placeholder_section_at_five_amperes():
    found = wind(0.030, 0.050, 0.030, WindingRule(5.0))
    assert found is not None
    assert (found.turns, found.awg) == (173, 14)
    assert found.fill_factor == pytest.approx(0.6000, abs=1e-4) and not found.heat_limited
    assert wind(0.030, 0.050, 0.030, WindingRule(5.0, wire="ideal")).turns == 184  # 922.8 A turns / 5 A


def test_budget_caps_the_turns_at_the_peak_current():
    free = wind(0.030, 0.050, 0.030, WindingRule(5.0, 7.5))
    capped = wind(0.030, 0.050, 0.030, WindingRule(5.0, 7.5, max_ampere_turns=900.0))
    assert free is not None and capped is not None
    assert capped.turns == 120 and capped.turns * 7.5 <= 900.0 < (capped.turns + 1) * 7.5
    assert not capped.heat_limited
    # With the turns set by the budget, the thickest wire that fits is taken: least resistance.
    assert capped.awg is not None and free.awg is not None and capped.awg < free.awg
    assert capped.fill_factor <= 0.6 and 121 * awg_area(capped.awg - 1) > 0.6 * 0.02 * 0.03
    ideal = wind(0.030, 0.050, 0.030, WindingRule(5.0, 7.5, wire="ideal", max_ampere_turns=900.0))
    assert ideal is not None and ideal.turns == 120 and ideal.fill_factor == 0.6 and not ideal.heat_limited


def test_sections_that_cannot_be_wound():
    assert wind(0.03, 0.03, 0.03) is None  # no area
    assert wind(0.03, 0.0301, 0.0001, WindingRule(5.0)) is None  # not one turn of any wire at 5 A
    assert wound_winding(0.03, 0.0301, 0.0001, WindingRule(5.0)) is None
    with pytest.raises(ValueError, match="takes no turn"):
        rewind(replace(COIL, outer_radius=0.0301, length=0.0001), WindingRule(5.0))


def test_rewinding_keeps_the_place_the_shape_and_the_ampere_turns():
    rule = WindingRule(4.0, 6.0)
    again = rewind(COIL, rule)
    assert (again.pose, again.inner_radius, again.outer_radius, again.length) == \
        (COIL.pose, COIL.inner_radius, COIL.outer_radius, COIL.length)
    assert again.turns * again.current == pytest.approx(COIL.turns * COIL.current, rel=1e-13)
    found = wind(COIL.inner_radius, COIL.outer_radius, COIL.length, rule)
    assert (again.turns, again.fill_factor) == (found.turns, found.fill_factor)
    winding = wound_winding(COIL.inner_radius, COIL.outer_radius, COIL.length, rule)
    assert (winding.turns, winding.fill_factor) == (found.turns, found.fill_factor)
    assert winding.current == min(600.0 / found.turns, 4.0)


def _nagaoka(radius: float, length: float) -> float:
    """Lorenz's closed form for the inductance of a cylindrical current sheet, over that of a long solenoid."""
    m = 4 * radius**2 / (4 * radius**2 + length**2)
    k, kp2 = math.sqrt(m), 1 - m
    return 4 / (3 * math.pi * math.sqrt(kp2)) * (kp2 / m * (ellipk(m) - ellipe(m)) + ellipe(m) - k)


def test_inductance_of_a_brooks_coil():
    """Square section of side c on a mean radius of 1.5 c: L = 1.6994e-6 H/m x mean radius x N^2 (Grover)."""
    for c in (0.005, 0.02, 0.1):
        assert section_inductance(c, 2 * c, c) == pytest.approx(1.6994e-6 * 1.5 * c, rel=5e-4)


@pytest.mark.parametrize(("radius", "length"), [(0.021, 0.1), (0.03, 0.3), (0.05, 0.02)])
def test_inductance_of_a_thin_solenoid_is_that_of_a_current_sheet(radius, length):
    sheet = mu_0 * math.pi * radius**2 / length * _nagaoka(radius, length)
    thickness = radius / 100
    assert section_inductance(radius - thickness / 2, radius + thickness / 2, length) == pytest.approx(sheet, rel=0.012)


@pytest.mark.parametrize("shape", [(0.03, 0.05, 0.03), (0.02, 0.06, 0.05), (0.04, 0.05, 0.08)])
def test_inductance_agrees_with_wheelers_formula(shape):
    """L [uH] = 0.8 a^2 N^2 / (6 a + 9 b + 10 c), in inches: good to a few percent for compact coils."""
    r1, r2, length = shape
    a, b, c = (r1 + r2) / 2 / 0.0254, length / 0.0254, (r2 - r1) / 0.0254
    assert section_inductance(*shape) == pytest.approx(0.8e-6 * a**2 / (6 * a + 9 * b + 10 * c), rel=0.03)


def test_inductance_scales_with_the_square_of_the_turns_and_settles_with_the_filaments():
    assert coil_inductance(COIL) == pytest.approx(200**2 * section_inductance(0.03, 0.05, 0.03), rel=1e-13)
    assert coil_inductance(replace(COIL, turns=50)) == pytest.approx(coil_inductance(COIL) / 16, rel=1e-13)
    assert section_inductance(0.03, 0.05, 0.03, 12) == pytest.approx(section_inductance(0.03, 0.05, 0.03, 30), rel=3e-4)
    with pytest.raises(ValueError):
        section_inductance(0.03, 0.03, 0.03)
    with pytest.raises(ValueError):
        section_inductance(0.03, 0.05, 0.03, 0)


def test_suggested_supply():
    assert suggested_supply(3.2) == 12.0
    assert suggested_supply(6.0) == 12.0
    assert suggested_supply(6.1) == 24.0
    assert suggested_supply(20.0) == 48.0
    assert suggested_supply(30.0) == 60.0  # beyond the standard supplies: twice the resistive voltage


def test_report_of_a_wound_coil():
    limits = HoldLimits(5.0, peak_current=7.5)
    heat = HeatModel()
    coil = rewind(COIL, WindingRule.for_limits(limits))
    report = winding_report([coil, replace(coil, name="other")], limits, heat)
    spec = report.coils[0]
    assert (spec.name, spec.turns, spec.awg, spec.awg_exact) == (coil.name, 173, 14, True)
    assert spec.wire_area == pytest.approx(awg_area(14), rel=1e-12)
    assert spec.wire_diameter == pytest.approx(awg_diameter(14), rel=1e-12)
    # Copper: length, mass and resistance of 173 mean turns of AWG 14.
    turn = 2 * math.pi * 0.040
    assert spec.wire_length == pytest.approx(173 * turn)
    assert spec.copper_mass == pytest.approx(COPPER_DENSITY * awg_area(14) * 173 * turn)
    assert spec.resistance == pytest.approx(winding_resistance(coil), rel=1e-13)
    assert spec.resistance_hot == pytest.approx(spec.resistance * (1 + 0.00393 * 45), rel=1e-13)
    # The winding as layers: the turns take the section at this fill.
    assert spec.pitch**2 * spec.turns == pytest.approx(0.02 * 0.03, rel=1e-12)
    assert spec.layers * spec.turns_per_layer == pytest.approx(spec.turns, rel=1e-12)
    # Heat: the continuous current is the heat limit; the coil is wound to carry the hold limit within it.
    assert winding_heat(coil, spec.continuous_current, heat).rise == pytest.approx(40.0, rel=1e-12)
    assert spec.continuous_ampere_turns == pytest.approx(173 * spec.continuous_current)
    assert spec.continuous_power == pytest.approx(12.0 * spec.surface_area * 40.0, rel=1e-12)
    assert spec.hold_current == 5.0 and spec.within_heat_limit
    assert spec.hold_rise == pytest.approx(winding_heat(coil, 5.0, heat).rise) and spec.hold_rise < 40.0
    # Driver: voltage and power in the warm coil at the peak, and what is left of the supply to change the current.
    assert (spec.peak_current, spec.peak_ampere_turns) == (7.5, 173 * 7.5)
    assert spec.peak_voltage == pytest.approx(7.5 * spec.resistance_hot)
    assert spec.peak_power == pytest.approx(7.5**2 * spec.resistance_hot)
    assert spec.inductance == pytest.approx(coil_inductance(coil))
    assert spec.inductance == pytest.approx(2.126e-3, rel=1e-3)
    assert spec.time_constant == pytest.approx(spec.inductance / spec.resistance)
    assert spec.supply_voltage == 12.0
    assert spec.ampere_turn_rate == pytest.approx(173 * (12.0 - spec.peak_voltage) / spec.inductance)
    assert spec.ampere_turn_rate_per_volt == pytest.approx(173 / spec.inductance)

    driver = report.driver
    assert (driver.channels, driver.bipolar, driver.continuous_current, driver.peak_current) == (2, True, 5.0, 7.5)
    assert driver.resistive_voltage == pytest.approx(spec.peak_voltage)
    assert (driver.supply_voltage, driver.supply_suggested) == (12.0, True)
    assert driver.peak_power == pytest.approx(2 * spec.peak_power)
    assert driver.ampere_turn_rate == pytest.approx(spec.ampere_turn_rate)
    assert report.copper_mass == pytest.approx(2 * spec.copper_mass)
    assert report.limits == limits and report.heat == heat


def test_report_of_coils_as_drawn_and_with_a_given_supply():
    report = winding_report([COIL], supply_voltage=24.0)
    spec = report.coils[0]
    # 200 turns in the placeholder section at fill 0.6: 1.8 mm^2 a turn, between AWG 14 and 15.
    assert spec.wire_area == pytest.approx(0.6 * 6e-4 / 200)
    assert spec.awg == 15 and not spec.awg_exact
    assert spec.hold_current == 5.0 and spec.peak_current == 5.0
    assert not spec.within_heat_limit and spec.hold_rise == pytest.approx(48.26, abs=0.01)
    assert (report.driver.supply_voltage, report.driver.supply_suggested) == (24.0, False)
    assert spec.ampere_turn_rate == pytest.approx(200 * (24.0 - spec.peak_voltage) / spec.inductance)
    # A wire far outside the table has no gauge.
    assert winding_report([replace(COIL, turns=1)]).coils[0].awg is None
    with pytest.raises(ValueError, match="supply voltage"):
        winding_report([COIL], supply_voltage=0.0)
    with pytest.raises(ValueError, match="cross-section"):
        winding_report([replace(COIL, outer_radius=COIL.inner_radius)])
    empty = winding_report([])
    assert empty.coils == () and empty.driver.channels == 0 and empty.copper_mass == 0
