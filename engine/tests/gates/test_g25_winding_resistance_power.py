"""Gate G25: the resistance and the power of a wound coil are those of a hand calculation.

A winding spec says: so many turns of such a gauge in this section. Its
resistance is then the length of the wire times the wire table's ohms per
metre, which needs none of the engine's copper model (section, fill factor,
turn count squared). Three checks, each against numbers worked by hand in
the comments:

- The spec of the placeholder section wound for 5 A, and of a larger
  section wound for 3 A, against the wire table.
- The same winding laid out turn by turn in layers: the wire length is the
  sum over the layers of the turns in each times its circumference.
- The power of a hold in rewound coils is the sum of I^2 R with those hand
  resistances, and the driver voltage and power follow from them.
"""

import math
from dataclasses import replace

import numpy as np
import pytest

from fluxlab_engine import (
    HoldLimits,
    MagneticSphere,
    WindingRule,
    hold_solve,
    presets,
    rewind,
    winding_copper,
    winding_report,
    winding_resistance,
)

# The standard wire table at 20 degrees C (ASTM B258, annealed copper): bare diameter [mm], resistance [ohm/km].
AWG14 = (1.628, 8.286)
AWG18 = (1.024, 20.95)

CUBE = presets.six_coil_cube().coils


def test_placeholder_section_wound_for_five_amperes():
    """ID 60 mm, OD 100 mm, 30 mm long, wound for 5 A: 173 turns of AWG 14.

    Mean turn: pi x 80 mm = 251.33 mm. Wire: 173 x 0.25133 m = 43.48 m.
    Resistance: 43.48 m x 8.286 ohm/km = 0.3603 ohm.
    At 5 A: U = 1.801 V, P = 9.007 W.
    Copper: 43.48 m x pi/4 x (1.628 mm)^2 x 8960 kg/m^3 = 0.8109 kg.
    Fill: 173 x 2.0816 mm^2 / (20 mm x 30 mm) = 0.6002.
    """
    coil = rewind(CUBE[0], WindingRule(5.0))
    spec = winding_report([coil], HoldLimits(5.0)).coils[0]
    assert (spec.turns, spec.awg, spec.awg_exact) == (173, 14, True)
    assert spec.wire_diameter * 1e3 == pytest.approx(AWG14[0], rel=5e-4)
    assert spec.wire_length == pytest.approx(43.48, abs=0.005)
    assert spec.resistance == pytest.approx(0.3603, abs=2e-4)
    assert spec.resistance == pytest.approx(spec.wire_length * AWG14[1] * 1e-3, rel=1e-3)
    assert spec.copper_mass == pytest.approx(0.8109, abs=1e-3)
    assert spec.fill_factor == pytest.approx(0.6002, abs=3e-4)
    copper = winding_copper(coil, 5.0)
    assert copper.resistance == winding_resistance(coil) == pytest.approx(spec.resistance, rel=1e-13)
    assert copper.voltage == pytest.approx(1.801, abs=1e-3)
    assert copper.power == pytest.approx(9.007, abs=5e-3)


def test_larger_section_wound_for_three_amperes():
    """ID 40 mm, OD 120 mm, 50 mm long (section 40 mm x 50 mm), wound for 3 A.

    Room: 0.6 x 2000 mm^2 = 1200 mm^2 of copper. AWG 18 (0.8235 mm^2) fits
    1457 turns; the heat allows more of it than that, so the room decides.
    Mean turn: pi x 80 mm = 251.33 mm. Wire: 1457 x 0.25133 m = 366.2 m.
    Resistance: 366.2 m x 20.95 ohm/km = 7.672 ohm. At 3 A: 23.0 V, 69.0 W.
    """
    coil = replace(CUBE[0], inner_radius=0.020, outer_radius=0.060, length=0.050)
    # Too much for still air: the rule is asked for the room only, with a heat limit far away.
    rule = WindingRule(3.0, gauges=(18,), heat=replace(WindingRule().heat, film_coefficient=1000.0))
    wound = rewind(coil, rule)
    assert wound.turns == 1457
    spec = winding_report([wound], HoldLimits(3.0)).coils[0]
    assert spec.wire_diameter * 1e3 == pytest.approx(AWG18[0], rel=5e-4)
    assert spec.wire_length == pytest.approx(366.2, abs=0.05)
    assert spec.resistance == pytest.approx(7.672, abs=8e-3)
    assert winding_copper(wound, 3.0).voltage == pytest.approx(23.0, abs=0.03)
    assert winding_copper(wound, 3.0).power == pytest.approx(69.0, abs=0.1)


@pytest.mark.parametrize(("layers", "per_layer"), [(10, 17), (4, 40), (25, 3)])
def test_wire_length_is_the_sum_over_the_layers(layers, per_layer):
    """A winding of `layers` layers of `per_layer` turns, evenly spaced from the inner to the outer radius."""
    inner, outer, length = 0.030, 0.050, 0.030
    pitch = (outer - inner) / layers
    radii = inner + (np.arange(layers) + 0.5) * pitch
    by_layers = float((2 * math.pi * radii * per_layer).sum())
    turns = layers * per_layer
    area = math.pi / 4 * (1.0e-3) ** 2  # 1 mm wire
    coil = replace(CUBE[0], turns=turns, fill_factor=turns * area / ((outer - inner) * length))
    spec = winding_report([coil]).coils[0]
    assert spec.wire_length == pytest.approx(by_layers, rel=1e-13)
    # 1 mm copper wire: 1.7241e-8 ohm m / 0.7854 mm^2 = 21.95 ohm/km.
    assert spec.resistance == pytest.approx(by_layers * 21.95e-3, rel=2e-4)
    assert spec.wire_diameter == pytest.approx(1.0e-3, rel=1e-12)


def test_hold_power_is_the_sum_of_current_squared_times_the_hand_resistance():
    limits = HoldLimits(5.0, peak_current=7.5)
    coils = [rewind(coil, WindingRule.for_limits(limits)) for coil in CUBE]
    hold = hold_solve(coils, MagneticSphere("Ball", (0, 0, 0)), position=(0.02, 0.01, -0.01), limits=limits,
                      reserve=False)
    assert hold.status == "feasible"
    by_hand = 0.3603  # ohm, from the wire table: see above
    np.testing.assert_allclose(hold.resistance, by_hand, rtol=1e-3)
    np.testing.assert_allclose(hold.power, hold.currents**2 * by_hand, rtol=1e-3)
    assert hold.total_power == pytest.approx(float((hold.currents**2).sum()) * by_hand, rel=1e-3)
    # The drivers: the warm coil (65 C: 1 + 0.00393 x 45 = 1.177 times the resistance) at the peak current.
    report = winding_report(coils, limits)
    assert report.driver.resistive_voltage == pytest.approx(7.5 * by_hand * 1.177, rel=1e-3)  # 3.18 V
    assert report.driver.peak_power == pytest.approx(6 * 7.5**2 * by_hand * 1.177, rel=1e-3)  # 143 W
    assert report.driver.supply_voltage == 12.0
