"""Copper model of a winding: resistance, power and current density.

The winding is N turns of one conductor filling a share k (the fill factor)
of the rectangular cross-section of area A = (R2 - R1) L. Each turn then has
a copper cross-section k A / N, the mean turn is 2 pi R_mean long, and

    R = rho N^2 2 pi R_mean / (k A)
    P = I^2 R = (N I)^2 rho 2 pi R_mean / (k A)
    J = N I / (k A)                      (current density in the copper)

The power and the current density depend on the ampere-turns N I and on the
section, not on the turn count or the wire gauge: for a given section, more
turns of thinner wire need less current and more voltage for the same field
and the same heat.

The resistivity is that of annealed copper at 20 degrees C. A warm coil has
more resistance (about 0.39 % per kelvin); that belongs to a thermal model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fluxlab_engine.model.coil import CircularCoil

#: Resistivity of annealed copper at 20 degrees C [ohm m] (the International
#: Annealed Copper Standard, 100 % IACS).
COPPER_RESISTIVITY_20C = 1.7241e-8


def has_winding_section(coil: CircularCoil) -> bool:
    """True if the winding has a cross-section with an area. A filament, a
    single layer and a flat spiral have none, and so no copper model."""
    return coil.section_area > 0


@dataclass(frozen=True)
class WindingCopper:
    """Copper figures of one winding at one command current. SI."""

    resistance: float  # [ohm]
    mean_turn_length: float  # [m]
    wire_length: float  # [m], all turns
    copper_area: float  # [m^2], conductor cross-section of one turn
    current: float  # [A], the command current the figures below are for
    voltage: float  # [V], signed like the current
    power: float  # [W]
    current_density: float  # [A/m^2] in the copper, signed like the current


def winding_resistance(coil: CircularCoil, resistivity: float = COPPER_RESISTIVITY_20C) -> float:
    """DC resistance [ohm] of the winding, from its section, turns and fill factor."""
    if not has_winding_section(coil):
        raise ValueError(
            f"{coil.name}: the winding has no cross-section area, so it has no resistance in this model; "
            "give it an inner and outer diameter and a length")
    if not (math.isfinite(resistivity) and resistivity > 0):
        raise ValueError("resistivity must be > 0")
    return resistivity * coil.turns**2 * 2 * math.pi * coil.mean_radius / (coil.fill_factor * coil.section_area)


def winding_copper(coil: CircularCoil, current: float | None = None,
                   resistivity: float = COPPER_RESISTIVITY_20C) -> WindingCopper:
    """Copper figures of `coil` at `current` (default: its own command current).

    The coil's `enabled` state is ignored: the figures are for the current given.
    """
    i = coil.current if current is None else float(current)
    resistance = winding_resistance(coil, resistivity)
    mean_turn = 2 * math.pi * coil.mean_radius
    copper_area = coil.fill_factor * coil.section_area / coil.turns
    return WindingCopper(
        resistance=resistance,
        mean_turn_length=mean_turn,
        wire_length=coil.turns * mean_turn,
        copper_area=copper_area,
        current=i,
        voltage=i * resistance,
        power=i * i * resistance,
        current_density=i / copper_area,
    )
