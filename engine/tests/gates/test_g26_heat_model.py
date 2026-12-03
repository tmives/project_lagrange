"""Gate G26: the heat model is the one that is documented, and a coil wound by the rule keeps within it.

The model (docs/em-model.md, section 10; ADR 0006) is one balance per coil:
copper power in the warm coil = film coefficient x surface x temperature
rise. No coil has been wound yet, so the coefficient is not measured; what
is gated is that the engine computes what the document says, by numbers
worked by hand, and that the limits built on it hold:

- the placeholder coil at 5 A, by hand;
- its continuous power is the "about 10 W" of ADR 0003 (T8);
- over a map of the hold, the temperature of each coil is that balance at
  the map's currents;
- in coils wound by the rule, every hold within the current limit stays
  within the heat limit, whatever the position; in the placeholder winding
  of Stages 2 to 4 it does not.

When a coil is wound, this gate gains a measured case: the rise of that
coil at a known current, against `winding_heat` with the film coefficient
fitted to it.
"""

import math

import numpy as np
import pytest

from fluxlab_engine import (
    HeatModel,
    HoldLimits,
    MagneticSphere,
    WindingRule,
    continuous_power,
    hold_map,
    presets,
    region_grid,
    rewind,
    surface_area,
    winding_heat,
    winding_resistance,
)

SCENE = presets.eight_coil_corners()
BALL = MagneticSphere("Ball", (0, 0, 0))


def test_placeholder_coil_at_five_amperes_by_hand():
    """ID 60, OD 100, 30 mm long, 200 turns, fill 0.6, in still air at 25 C.

    Surface: 2 pi [(0.05 + 0.03) x 0.03 + 0.05^2 - 0.03^2] = 2 pi x 0.0040 = 0.025133 m^2.
    Heat lost per kelvin: 12 x 0.025133 = 0.30159 W/K.
    Resistance at 20 C: 0.48146 ohm; at 5 A: 12.036 W.
    Warm copper: R = R20 (1 + 0.00393 (25 + dT - 20)), so
      dT = 12.036 x 1.01965 / (0.30159 - 0.00393 x 12.036) = 12.273 / 0.25429 = 48.26 K.
    The coil settles at 73.3 C, where it takes 12.036 x (1 + 0.00393 x 53.26) = 14.556 W.
    """
    coil = presets.six_coil_cube().coils[0]
    found = winding_heat(coil, 5.0)
    assert found.surface_area == pytest.approx(0.025133, abs=1e-6)
    assert winding_resistance(coil) == pytest.approx(0.48146, abs=1e-5)
    assert found.power_20c == pytest.approx(12.036, abs=1e-3)
    assert found.rise == pytest.approx(48.26, abs=0.01)
    assert found.temperature == pytest.approx(73.26, abs=0.01)
    assert found.power == pytest.approx(14.556, abs=2e-3)
    assert found.power == pytest.approx(0.30159 * found.rise, rel=1e-4)


def test_continuous_power_of_the_placeholder_coil_is_about_ten_watts():
    """At the heat limit (+40 K, 65 C) the coil loses 0.30159 x 40 = 12.06 W, which the warm copper makes at
    12.06 / (1 + 0.00393 x 45) = 10.25 W of 20 degree power: 4.61 A in 200 turns, 923 ampere-turns."""
    coil = presets.six_coil_cube().coils[0]
    allowed = continuous_power(surface_area(coil))
    assert allowed == pytest.approx(10.25, abs=0.01)
    assert math.sqrt(allowed / winding_resistance(coil)) == pytest.approx(4.614, abs=1e-3)
    assert 200 * math.sqrt(allowed / winding_resistance(coil)) == pytest.approx(922.8, abs=0.2)


@pytest.fixture(scope="module")
def maps():
    """The eight corner coils on 3 x 3 x 3 positions: as drawn at 5 A, and wound by the rule for 5 A."""
    grid = region_grid(SCENE.workspace, BALL.radius, (3, 3, 3))
    limits = HoldLimits(5.0)
    drawn = hold_map(SCENE.coils, BALL, grid, limits, detect_jumps=False)
    wound_coils = [rewind(coil, WindingRule.for_limits(limits)) for coil in SCENE.coils]
    wound = hold_map(wound_coils, BALL, grid, limits, detect_jumps=False)
    return drawn, wound, wound_coils


def test_map_temperature_is_the_documented_balance(maps):
    drawn, _, _ = maps
    heat = HeatModel()
    resistance = np.array([winding_resistance(coil) for coil in SCENE.coils])
    surface = np.array([surface_area(coil) for coil in SCENE.coils])
    assert drawn.solved.sum() == 27
    for node in np.ndindex(drawn.status.shape):
        power = drawn.currents[node] ** 2 * resistance
        rise = power * 1.01965 / (12.0 * surface - 0.00393 * power)  # the formula of the docstring above
        assert drawn.temperature_rise[node] == pytest.approx(rise.max(), rel=1e-4)
        # In the warm coil the heat made is the heat lost.
        warm = power * (1 + heat.temperature_coefficient * (heat.ambient + rise - 20.0))
        np.testing.assert_allclose(warm, heat.film_coefficient * surface * rise, rtol=1e-12)


def test_coils_wound_by_the_rule_hold_within_the_heat_limit_and_the_placeholder_winding_does_not(maps):
    drawn, wound, wound_coils = maps
    # As drawn (200 turns, heat limit 4.61 A) a hold within 5 A can overheat a coil.
    card = drawn.scorecard()
    assert card.n_feasible >= 20
    assert card.n_over_temperature >= 1 and "over_temperature" in card.flags
    assert card.temperature_rise.worst > 40.0
    # Wound for 5 A (173 turns of AWG 14, heat limit 5.33 A) no hold within 5 A does, at any position.
    assert {coil.turns for coil in wound_coils} == {173}
    card = wound.scorecard()
    assert card.n_feasible >= 1
    assert card.n_over_temperature == 0 and "over_temperature" not in card.flags
    assert card.temperature_rise.worst <= 40.0
    held = wound.feasible
    assert (wound.max_current[held] <= 5.0 * (1 + 1e-6)).all()
    # The bound that makes it so: a coil at the full current limit settles below the heat limit.
    for coil in wound_coils:
        assert winding_heat(coil, 5.0).rise == pytest.approx(34.50, abs=0.01)
    assert (wound.temperature_rise[held] <= 34.50 + 1e-6).all()
