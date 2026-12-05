"""Electrical load of a set of coils at steady currents (ADR 0009).

What each coil asks of its driver, and what the set asks of the supply, if
the currents are kept up until every winding has settled at its own
temperature:

    R_k = R20_k (c + a dT_k)      resistance of the warm winding (`analysis.thermal`)
    U_k = I_k R_k                 voltage across it, signed like the current
    P_k = I_k^2 R_k               power the driver delivers, all of it heat in the copper

and for the set

    total current = sum |I_k|,    total power = sum P_k,    largest voltage = max |U_k|.

The currents are steady, so no voltage goes into the inductance: the
figures say nothing about how fast a current can be changed.

The total current adds magnitudes, since the drivers are bipolar and a
channel takes its coil's current from the supply whichever way it flows. It
is what linear drivers draw together, and more than switching drivers draw,
whose share is the coil's power over the supply voltage.

A coil above the power at which the heat it makes can still leave has no
steady temperature (thermal runaway): its warm resistance, voltage and power
are infinite, and so are the totals that contain them.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, winding_resistance
from fluxlab_engine.analysis.thermal import HeatModel, winding_heat
from fluxlab_engine.model.coil import CircularCoil


@dataclass(frozen=True)
class CoilLoad:
    """One coil at a steady current. SI; "20c" is at the resistance of 20 degrees C,
    the other figures are in the winding at the temperature it settles at."""

    current: float  # [A] command current
    resistance_20c: float  # [ohm]
    voltage_20c: float  # [V], signed like the current
    power_20c: float  # [W]
    rise: float  # [K] above ambient; inf without a steady temperature
    resistance: float  # [ohm]; inf without a steady temperature
    voltage: float  # [V], signed like the current; +-inf without a steady temperature
    power: float  # [W]; inf without a steady temperature

    @property
    def runaway(self) -> bool:
        """True if the coil has no steady temperature at this current."""
        return not math.isfinite(self.rise)


@dataclass(frozen=True)
class DriveLoad:
    """What a set of coils draws at steady currents. `coils` follows the coil
    list; an entry is None for a coil that is not driven."""

    coils: tuple[CoilLoad | None, ...]

    @property
    def driven(self) -> tuple[CoilLoad, ...]:
        return tuple(load for load in self.coils if load is not None)

    @property
    def total_current(self) -> float:
        """Sum of the magnitudes of the currents [A]."""
        return math.fsum(abs(load.current) for load in self.driven)

    @property
    def total_power(self) -> float:
        """Power in the warm copper of all coils [W]; inf if a coil has no steady temperature."""
        return math.fsum(load.power for load in self.driven)

    @property
    def total_power_20c(self) -> float:
        """Power of all coils at the resistance of 20 degrees C [W]."""
        return math.fsum(load.power_20c for load in self.driven)

    @property
    def max_voltage(self) -> float:
        """Largest magnitude of the voltage across a warm coil [V]; 0 if no coil is driven."""
        return max((abs(load.voltage) for load in self.driven), default=0.0)

    @property
    def max_rise(self) -> float:
        """Steady rise of the hottest coil [K]; 0 if no coil is driven."""
        return max((load.rise for load in self.driven), default=0.0)


def drive_load(coils: Sequence[CircularCoil], currents: Sequence[float] | np.ndarray | None = None,
               heat: HeatModel | None = None, *, driven: Iterable[int] | None = None,
               resistivity: float = COPPER_RESISTIVITY_20C) -> DriveLoad:
    """The load of `coils` at `currents` (one per coil; default: each coil's own command current).

    `driven` names the coils that carry a current, by index (default: the
    enabled ones); the others draw nothing and get no entry. Each driven coil
    needs a winding cross-section, as for the copper model.
    """
    heat = heat or HeatModel()
    if currents is not None and len(currents) != len(coils):
        raise ValueError("one current per coil is needed")
    chosen = {k for k, coil in enumerate(coils) if coil.enabled} if driven is None else set(driven)
    loads: list[CoilLoad | None] = []
    for k, coil in enumerate(coils):
        if k not in chosen:
            loads.append(None)
            continue
        current = coil.current if currents is None else float(currents[k])
        warm = winding_heat(coil, current, heat, resistivity)
        cold = winding_resistance(coil, resistivity)
        loads.append(CoilLoad(
            current=current,
            resistance_20c=cold,
            voltage_20c=current * cold,
            power_20c=warm.power_20c,
            rise=warm.rise,
            resistance=warm.resistance,
            voltage=current * warm.resistance if current != 0.0 else 0.0,
            power=warm.power,
        ))
    return DriveLoad(tuple(loads))
