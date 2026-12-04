"""Steady-state temperature of a winding from its copper power and its surface (ADR 0006).

A coil that carries a current for long enough settles where the heat it
makes leaves through its surface. The model is one number per coil, the
temperature rise of the winding above the air around it:

    P = h S dT

with P the copper power, S the outer surface of the winding (the outer
cylinder, the bore and the two end faces) and h a film coefficient that
lumps natural convection and radiation in still air. The winding is taken
to be at one temperature: no gradient from its middle to its surface.

Copper gains resistance as it warms, about 0.39 % per kelvin, so the power
at a given current is higher in the warm coil than the 20 degree figure of
`analysis.copper`. With R(T) = R20 (1 + a (T - 20)) and T = T_air + dT the
balance has the closed solution

    dT = P20 c / (h S - a P20),        c = 1 + a (T_air - 20),

where P20 = I^2 R20 is the power the copper model gives. The denominator
reaches zero at P20 = h S / a: a current-driven coil above that power has no
steady temperature (thermal runaway). Inverting the same balance gives the
largest 20 degree power that keeps the rise within a limit dT_max,

    P20_max = h S dT_max / (c + a dT_max),

and from it the largest continuous current of a winding, and its largest
continuous ampere-turns, which depend on the section and not on the turn
count:

    (N I)_max = sqrt(P20_max k A / (rho 2 pi R_mean)).

The film coefficient is the weak number here. 12 W/(m^2 K) is the usual
figure for a small body in still air, about half of it convection and half
radiation from a surface that is not bare metal; with it the placeholder
coil (ID 60, OD 100, 30 mm long) may dissipate about 10 W at 20 degrees C
resistance for a rise of 40 K, the estimate of ADR 0003 (T8). It is to be
replaced by a measurement of a wound coil.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, winding_resistance
from fluxlab_engine.model.coil import CircularCoil

#: Temperature coefficient of the resistance of copper at 20 degrees C [1/K].
COPPER_TEMPERATURE_COEFFICIENT = 0.00393
#: Defaults of the heat limit (ADR 0003, T8; ADR 0006).
DEFAULT_FILM_COEFFICIENT = 12.0
DEFAULT_AMBIENT = 25.0
DEFAULT_MAX_RISE = 40.0


@dataclass(frozen=True)
class HeatModel:
    """How a winding loses heat, and how warm it may get."""

    film_coefficient: float = DEFAULT_FILM_COEFFICIENT  # [W/(m^2 K)] over the winding's surface, still air
    ambient: float = DEFAULT_AMBIENT  # [deg C] of the air around the coil
    max_rise: float = DEFAULT_MAX_RISE  # [K] the heat limit: largest steady rise of a winding above ambient
    temperature_coefficient: float = COPPER_TEMPERATURE_COEFFICIENT  # [1/K] of the copper's resistance, at 20 deg C

    def __post_init__(self) -> None:
        for label, value in (("film coefficient", self.film_coefficient), ("largest temperature rise", self.max_rise)):
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"the {label} must be > 0")
        if not (math.isfinite(self.ambient) and -50.0 <= self.ambient <= 150.0):
            raise ValueError("the ambient temperature must be between -50 and 150 degrees C")
        if not (math.isfinite(self.temperature_coefficient) and self.temperature_coefficient >= 0):
            raise ValueError("the temperature coefficient of the resistance must be >= 0")

    @property
    def ambient_factor(self) -> float:
        """Resistance at the ambient temperature over resistance at 20 degrees C."""
        return 1.0 + self.temperature_coefficient * (self.ambient - 20.0)

    def resistance_factor(self, rise: float) -> float:
        """Resistance of copper `rise` kelvin above ambient over its resistance at 20 degrees C."""
        return self.ambient_factor + self.temperature_coefficient * rise

    @property
    def max_temperature(self) -> float:
        """Temperature [deg C] of a winding at the heat limit."""
        return self.ambient + self.max_rise


def winding_surface(inner_radius: float, outer_radius: float, length: float) -> float:
    """Surface [m^2] through which a winding loses heat: its outer cylinder, its bore and its two end faces."""
    return 2 * math.pi * ((outer_radius + inner_radius) * length + outer_radius**2 - inner_radius**2)


def surface_area(coil: CircularCoil) -> float:
    """`winding_surface` of a coil [m^2]."""
    return winding_surface(coil.inner_radius, coil.outer_radius, coil.length)


def steady_rise(power_20c, surface, heat: HeatModel | None = None) -> np.ndarray:
    """Steady temperature rise [K] above ambient of a winding that makes
    `power_20c` [W] at 20 degree resistance and loses heat through `surface`
    [m^2]; infinite where the coil has no steady temperature. Arrays broadcast.
    """
    heat = heat or HeatModel()
    power = np.asarray(power_20c, dtype=float)
    removed = heat.film_coefficient * np.asarray(surface, dtype=float) - heat.temperature_coefficient * power
    with np.errstate(divide="ignore", invalid="ignore"):
        rise = np.where(removed > 0, power * heat.ambient_factor / np.where(removed > 0, removed, 1.0), np.inf)
    return np.where(np.isnan(power), np.nan, rise)


def warm_power(power_20c, surface, heat: HeatModel | None = None) -> np.ndarray:
    """Copper power [W] of a winding at its steady temperature: `power_20c`
    [W], the figure at 20 degree resistance, times the resistance factor at
    the rise it settles at. Infinite where the coil has no steady
    temperature. Arrays broadcast. This is what a supply delivers to a coil
    that is kept at a current: with the default air temperature and heat
    limit it is 2 to 18 % above the 20 degree figure.
    """
    heat = heat or HeatModel()
    power = np.asarray(power_20c, dtype=float)
    rise = steady_rise(power, surface, heat)
    with np.errstate(invalid="ignore"):
        warm = power * (heat.ambient_factor + heat.temperature_coefficient * np.where(np.isfinite(rise), rise, 0.0))
    return np.where(np.isinf(rise), np.inf, warm)


def continuous_power(surface: float, heat: HeatModel | None = None) -> float:
    """Largest copper power [W], at 20 degree resistance, that a winding of
    `surface` [m^2] may make without end within the heat limit."""
    heat = heat or HeatModel()
    return heat.film_coefficient * surface * heat.max_rise / heat.resistance_factor(heat.max_rise)


def continuous_ampere_turns(inner_radius: float, outer_radius: float, length: float, fill_factor: float,
                            heat: HeatModel | None = None, resistivity: float = COPPER_RESISTIVITY_20C) -> float:
    """Largest ampere-turns a winding of this section carries without end
    within the heat limit. It does not depend on the turn count."""
    section = (outer_radius - inner_radius) * length
    if not section > 0:
        raise ValueError("a winding without a cross-section area has no copper model and no heat limit")
    allowed = continuous_power(winding_surface(inner_radius, outer_radius, length), heat)
    return math.sqrt(allowed * fill_factor * section / (resistivity * math.pi * (inner_radius + outer_radius)))


def continuous_current(coil: CircularCoil, heat: HeatModel | None = None,
                       resistivity: float = COPPER_RESISTIVITY_20C) -> float:
    """Largest current [A] the winding carries without end within the heat limit."""
    return math.sqrt(continuous_power(surface_area(coil), heat) / winding_resistance(coil, resistivity))


@dataclass(frozen=True)
class WindingHeat:
    """A winding at one steady current. SI, temperatures in degrees C."""

    surface_area: float  # [m^2]
    current: float  # [A]
    power_20c: float  # [W] at the resistance of 20 deg C: the figure of `analysis.copper`
    power: float  # [W] at the steady temperature; inf without one
    resistance: float  # [ohm] at the steady temperature; inf without one
    rise: float  # [K] above ambient; inf without a steady temperature
    temperature: float  # [deg C]
    continuous_current: float  # [A] the largest within the heat limit
    continuous_power: float  # [W] at 20 degree resistance, at that current

    @property
    def runaway(self) -> bool:
        """True if the coil has no steady temperature at this current."""
        return not math.isfinite(self.rise)


def winding_heat(coil: CircularCoil, current: float | None = None, heat: HeatModel | None = None,
                 resistivity: float = COPPER_RESISTIVITY_20C) -> WindingHeat:
    """The steady temperature of `coil` at `current` (default: its own command current)."""
    heat = heat or HeatModel()
    i = coil.current if current is None else float(current)
    cold = winding_resistance(coil, resistivity)
    surface = surface_area(coil)
    rise = float(steady_rise(i * i * cold, surface, heat))
    warm = cold * heat.resistance_factor(rise) if math.isfinite(rise) else math.inf
    allowed = continuous_power(surface, heat)
    return WindingHeat(
        surface_area=surface,
        current=i,
        power_20c=i * i * cold,
        power=i * i * warm if i != 0.0 else 0.0,
        resistance=warm,
        rise=rise,
        temperature=heat.ambient + rise,
        continuous_current=math.sqrt(allowed / cold),
        continuous_power=allowed,
    )
