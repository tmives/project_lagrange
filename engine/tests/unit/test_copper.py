import math

import numpy as np
import pytest

from fluxlab_engine import (
    COPPER_RESISTIVITY_20C,
    DEFAULT_FILL_FACTOR,
    CircularCoil,
    has_winding_section,
    presets,
    winding_copper,
    winding_resistance,
)
from helpers import bench_coil


def test_fill_factor_defaults_and_is_validated():
    coil = bench_coil()
    assert DEFAULT_FILL_FACTOR == 0.6 and coil.fill_factor == 0.6
    assert bench_coil(fill_factor=1.0).fill_factor == 1.0
    assert presets.DEFAULT_TEMPLATE.fill_factor == 0.6
    for bad in (0.0, -0.1, 1.01, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="fill factor"):
            bench_coil(fill_factor=bad)


def test_fill_factor_survives_a_change_of_drive():
    coil = bench_coil(fill_factor=0.45)
    assert coil.with_drive(current=1.0).fill_factor == 0.45
    assert coil.unit_drive().fill_factor == 0.45


def test_section_area():
    assert bench_coil().section_area == pytest.approx(0.020 * 0.030, rel=1e-15)
    filament = CircularCoil.filament("f", (0, 0, 0), (0, 0, 1), 0.05)
    assert filament.section_area == 0 and not has_winding_section(filament)
    assert has_winding_section(bench_coil())


def test_figures_of_the_bench_coil_by_hand():
    # 200 turns, mean radius 40 mm, section 20 mm x 30 mm, fill 0.6.
    copper = winding_copper(bench_coil(current=3.0))
    area_per_turn = 0.6 * 0.020 * 0.030 / 200
    wire = 200 * 2 * math.pi * 0.040
    assert copper.copper_area == pytest.approx(area_per_turn, rel=1e-14)
    assert copper.mean_turn_length == pytest.approx(2 * math.pi * 0.040, rel=1e-14)
    assert copper.wire_length == pytest.approx(wire, rel=1e-14)
    assert copper.resistance == pytest.approx(1.7241e-8 * wire / area_per_turn, rel=1e-14)
    assert copper.resistance == pytest.approx(0.4815, abs=5e-5)  # ohm
    assert copper.current == 3.0
    assert copper.voltage == pytest.approx(3.0 * copper.resistance, rel=1e-14)
    assert copper.power == pytest.approx(9.0 * copper.resistance, rel=1e-14)
    assert copper.current_density == pytest.approx(3.0 / area_per_turn, rel=1e-14)
    assert copper.current_density == pytest.approx(1.667e6, rel=1e-3)  # A/m^2
    assert winding_resistance(bench_coil()) == copper.resistance
    assert COPPER_RESISTIVITY_20C == 1.7241e-8


def test_current_argument_overrides_the_command_current_and_keeps_its_sign():
    coil = bench_coil(current=3.0)
    reverse = winding_copper(coil, -2.0)
    assert reverse.current == -2.0 and reverse.voltage < 0 and reverse.current_density < 0
    assert reverse.power == pytest.approx(4.0 * reverse.resistance, rel=1e-14)
    assert winding_copper(coil, 0.0).power == 0.0


def test_resistance_scales_with_fill_resistivity_and_turns():
    base = winding_resistance(bench_coil())
    assert winding_resistance(bench_coil(fill_factor=0.3)) == pytest.approx(2 * base, rel=1e-14)
    assert winding_resistance(bench_coil(), 2 * COPPER_RESISTIVITY_20C) == pytest.approx(2 * base, rel=1e-14)
    double = CircularCoil.from_diameters("d", (0, 0, 0), (0, 0, 1), 0.06, 0.10, 0.03, 400, 1.0)
    assert winding_resistance(double) == pytest.approx(4 * base, rel=1e-14)


@pytest.mark.parametrize("turns", [50, 137, 200, 1000])
def test_power_and_current_density_depend_on_ampere_turns_only(turns):
    ampere_turns = 600.0
    base = winding_copper(bench_coil(current=3.0))
    coil = CircularCoil.from_diameters("c", (0, 0, 0), (0, 0, 1), 0.06, 0.10, 0.03, turns, ampere_turns / turns)
    copper = winding_copper(coil)
    assert copper.power == pytest.approx(base.power, rel=1e-13)
    assert copper.current_density == pytest.approx(base.current_density, rel=1e-13)
    assert copper.voltage * copper.current == pytest.approx(base.power, rel=1e-13)
    assert copper.voltage == pytest.approx(base.voltage * turns / 200, rel=1e-13)


def test_windings_without_a_section_have_no_copper_model():
    filament = CircularCoil.filament("f", (0, 0, 0), (0, 0, 1), 0.05)
    single_layer = CircularCoil.from_diameters("s", (0, 0, 0), (0, 0, 1), 0.08, 0.08, 0.06, 100, 1.0)
    spiral = CircularCoil.from_diameters("p", (0, 0, 0), (0, 0, 1), 0.02, 0.10, 0.0, 100, 1.0)
    for coil in (filament, single_layer, spiral):
        with pytest.raises(ValueError, match="no cross-section"):
            winding_resistance(coil)
        with pytest.raises(ValueError, match="no cross-section"):
            winding_copper(coil)


def test_resistivity_must_be_positive():
    for bad in (0.0, -1e-8, float("nan")):
        with pytest.raises(ValueError, match="resistivity"):
            winding_resistance(bench_coil(), bad)


def test_disabled_coils_still_have_figures():
    coil = bench_coil(current=2.0, enabled=False)
    assert np.isclose(winding_copper(coil).power, 4.0 * winding_resistance(coil))
