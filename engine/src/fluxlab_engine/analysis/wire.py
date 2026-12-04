"""From a winding's section to something that can be wound: turns, wire gauge, and what the driver must give (ADR 0006).

The field, the force and the copper power of a coil depend on its
ampere-turns and its section, not on how many turns the section is divided
into (`analysis.copper`). The turn count is what matches the coil to its
driver: N turns carry N I ampere-turns at a current I and a voltage that
grows with N^2. This module makes that choice and writes down the result.

The winding rule. Every coil is driven by the same kind of driver, with a
current it gives without end (the continuous current, which is the current
limit of the hold) and a larger one it gives for a short time (the peak
current, within which the force reserve is taken). A coil is wound with as
many turns as two limits allow at the continuous current:

- heat: at the continuous current the coil settles no warmer than the heat
  limit (`analysis.thermal`), so that any hold within the current limit can
  be kept up without end;
- room: the copper of all turns fills no more than the largest fill factor
  of the section.

With wire of any diameter both limits are met at once, by the wire that
fills the section with exactly the turns the heat allows. Real wire comes
in gauges, each 26 % more copper than the next: the gauge is chosen that
gives the most turns, and with it either the section is not quite full or
the heat limit not quite reached. The fill factor of the coil is then the
one this wire gives, so its resistance is that of the wire.

Because every coil is wound for the same current, coils of different
sections get different turn counts and the current limit of the hold stays
one number in amperes for all of them.

The inductance is that of the section carrying a uniform current: the
mutual inductance of coaxial circular filaments (Maxwell's formula with
complete elliptic integrals), averaged over a lattice of filaments in the
section, the term of a filament with itself replaced by the self-inductance
of a ring whose section is one cell of the lattice. It gives how fast the
ampere-turns can change: d(N I)/dt = (U - I R) / (L / N).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from scipy.constants import mu_0 as MU0
from scipy.special import ellipe, ellipk

from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, has_winding_section
from fluxlab_engine.analysis.hold import HoldLimits
from fluxlab_engine.analysis.layout import Winding
from fluxlab_engine.analysis.thermal import HeatModel, continuous_power, steady_rise, winding_surface
from fluxlab_engine.model.coil import DEFAULT_FILL_FACTOR, CircularCoil

#: Density of copper [kg/m^3].
COPPER_DENSITY = 8960.0
#: American wire gauges a winding is chosen from: 2.6 mm down to 0.08 mm bare diameter.
AWG_GAUGES: tuple[int, ...] = tuple(range(10, 41))
#: Supply voltages [V] a driver is suggested from.
STANDARD_SUPPLIES = (12.0, 24.0, 36.0, 48.0)
#: A supply is suggested with this many times the largest resistive voltage of a coil.
SUPPLY_HEADROOM = 2.0
WIRES = ("awg", "ideal")

_GAUGE_MATCH = 0.01  # relative difference of diameters below which a wire is of a gauge
_CELLS = 12  # filaments along the longer side of the section, at least, for the inductance
_THIN_CELLS = 3  # filaments across the shorter side, at least
_MAX_FILAMENTS = 1600


def awg_diameter(gauge: int) -> float:
    """Bare copper diameter [m] of American wire gauge `gauge` (ASTM B258): 0.127 mm x 92^((36 - gauge) / 39)."""
    return 0.127e-3 * 92.0 ** ((36 - gauge) / 39.0)


def awg_area(gauge: int) -> float:
    """Copper cross-section [m^2] of American wire gauge `gauge`."""
    return math.pi / 4 * awg_diameter(gauge) ** 2


def nearest_awg(diameter: float, gauges: Sequence[int] = AWG_GAUGES) -> int:
    """The gauge of `gauges` whose bare diameter is closest to `diameter` [m], in ratio."""
    return min(gauges, key=lambda gauge: abs(math.log(awg_diameter(gauge) / diameter)))


@dataclass(frozen=True)
class WindingRule:
    """How a section is wound; see the module docstring."""

    continuous_current: float = 5.0  # [A] the current limit of the hold: a coil carries it without end
    peak_current: float | None = None  # [A] the current of the force reserve; None: the continuous current
    max_fill: float = DEFAULT_FILL_FACTOR  # largest share of the section that is copper
    heat: HeatModel = HeatModel()
    wire: str = "awg"  # "awg": a gauge of `gauges`; "ideal": wire of any diameter
    max_ampere_turns: float | None = None  # budget per coil at the peak current; None: what the heat allows
    gauges: tuple[int, ...] = AWG_GAUGES
    resistivity: float = COPPER_RESISTIVITY_20C
    # [V] largest steady voltage across a coil at the heat limit carrying the peak current (ADR 0007); None: any
    max_voltage: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "gauges", tuple(self.gauges))
        if not (math.isfinite(self.continuous_current) and self.continuous_current > 0):
            raise ValueError("the continuous current must be > 0")
        if self.peak_current is not None and not (
                math.isfinite(self.peak_current) and self.peak_current >= self.continuous_current):
            raise ValueError("the peak current must be at least the continuous current")
        if not (0 < self.max_fill <= 1):
            raise ValueError("the largest fill factor must be in (0, 1]")
        if self.wire not in WIRES:
            raise ValueError(f"unknown wire {self.wire!r}; expected one of {', '.join(WIRES)}")
        if self.wire == "awg" and not self.gauges:
            raise ValueError("a winding of gauged wire needs at least one gauge to choose from")
        if self.max_ampere_turns is not None and not (
                math.isfinite(self.max_ampere_turns) and self.max_ampere_turns > 0):
            raise ValueError("the ampere-turn budget must be > 0")
        if self.max_voltage is not None and not (math.isfinite(self.max_voltage) and self.max_voltage > 0):
            raise ValueError("the voltage limit must be > 0")

    @property
    def peak(self) -> float:
        """The peak current [A]."""
        return self.continuous_current if self.peak_current is None else self.peak_current

    @classmethod
    def for_limits(cls, limits: HoldLimits, **options) -> WindingRule:
        """The rule that winds coils for the current limits of a hold."""
        return cls(continuous_current=limits.max_current, peak_current=limits.peak_current, **options)

    def limits(self, min_field: float | None = None) -> HoldLimits:
        """The limits of a hold in coils wound by this rule."""
        if min_field is None:
            return HoldLimits(self.continuous_current, peak_current=self.peak_current)
        return HoldLimits(self.continuous_current, min_field, self.peak_current)


#: Steady voltage [V] across a warm coil at the peak current that coils are wound for when neither a
#: current nor a voltage limit is given (ADR 0007, V-5): half a 24 V supply, by `SUPPLY_HEADROOM`.
NOMINAL_COIL_VOLTAGE = 12.0


@dataclass(frozen=True)
class DriveLimits:
    """What a driver channel gives a coil (ADR 0007). Either limit may be
    left open; the design then says what it needs.

    `max_current` is the most a channel gives, for however short a time. A
    hold is kept within `max_current / peak_ratio`, the continuous current
    that the coils are wound to carry without end, and the rest is there
    for the force reserve. `max_voltage` is the steady voltage across a coil
    at the heat limit that carries the largest current.
    """

    max_current: float | None = None  # [A]; None: free, the design reports the current it needs
    max_voltage: float | None = None  # [V]; None: free, the design reports the voltage it needs
    peak_ratio: float = 1.0  # largest current / continuous current

    def __post_init__(self) -> None:
        for label, value in (("current limit", self.max_current), ("voltage limit", self.max_voltage)):
            if value is not None and not (math.isfinite(value) and value > 0):
                raise ValueError(f"the {label} must be > 0, or left open")
        if not (math.isfinite(self.peak_ratio) and self.peak_ratio >= 1):
            raise ValueError("the largest current is at least the continuous current: a ratio >= 1")

    def continuous_current(self, sections: Sequence[tuple[float, float, float]], heat: HeatModel) -> float:
        """The continuous current [A] that coils of `sections` (inner radius,
        outer radius, length [m] each) are wound for.

        With a current limit it is that limit over the peak ratio. Without,
        it is the smallest current at which no coil needs more than the
        voltage limit (`NOMINAL_COIL_VOLTAGE` if that is open too) to carry
        the largest current at its heat limit: a coil wound to reach the heat
        limit at a current I takes the voltage P_hot / I there, so the coil
        that sheds the most heat sets the current.
        """
        if self.max_current is not None:
            return self.max_current / self.peak_ratio
        voltage = NOMINAL_COIL_VOLTAGE if self.max_voltage is None else self.max_voltage
        hot = heat.resistance_factor(heat.max_rise)
        allowed = max(continuous_power(winding_surface(*section), heat) for section in sections)
        return self.peak_ratio * hot * allowed / voltage

    def rule(self, base: WindingRule, sections: Sequence[tuple[float, float, float]]) -> WindingRule:
        """`base` with the currents and the voltage limit of these drivers, for coils of `sections`."""
        current = self.continuous_current(sections, base.heat)
        return replace(base, continuous_current=current,
                       peak_current=None if self.peak_ratio == 1.0 else current * self.peak_ratio,
                       max_voltage=self.max_voltage)


@dataclass(frozen=True)
class Wound:
    """What the rule makes of a section."""

    turns: int
    fill_factor: float  # of the wire chosen: turns x copper area / section area
    wire_area: float  # [m^2] copper cross-section of one turn
    awg: int | None  # the gauge; None for wire of any diameter
    heat_limited: bool  # True if the heat set the turn count, False if the room or the budget did


def wind(inner_radius: float, outer_radius: float, length: float, rule: WindingRule | None = None) -> Wound | None:
    """The turns and the wire of a section, by the winding rule. None if the
    section has no area or takes no single turn within the limits."""
    rule = rule or WindingRule()
    section = (outer_radius - inner_radius) * length
    if not (section > 0 and inner_radius >= 0):
        return None
    turn_length = math.pi * (inner_radius + outer_radius)
    allowed = continuous_power(winding_surface(inner_radius, outer_radius, length), rule.heat)
    # Turns the heat allows per square metre of wire: I^2 rho (N l / a) <= P, at 20 degree resistance.
    heat_per_area = allowed / (rule.continuous_current**2 * rule.resistivity * turn_length)
    budget = math.inf if rule.max_ampere_turns is None else rule.max_ampere_turns / rule.peak
    # Turns the voltage limit allows per square metre of wire: I_peak rho_hot (N l / a) <= U.
    volts_per_area = math.inf if rule.max_voltage is None else rule.max_voltage / (
        rule.peak * rule.resistivity * rule.heat.resistance_factor(rule.heat.max_rise) * turn_length)
    slack = 1e-9  # a count within rounding of a whole number is that number

    if rule.wire == "ideal":
        # The wire that fills the section with exactly the turns the heat allows.
        by_heat = math.sqrt(heat_per_area * rule.max_fill * section)
        by_volts = math.sqrt(volts_per_area * rule.max_fill * section)
        turns = math.floor(min(by_heat, budget, by_volts) * (1 + slack))
        if turns < 1:
            return None
        return Wound(turns, rule.max_fill, rule.max_fill * section / turns, None, by_heat <= min(budget, by_volts))

    best: tuple[int, float, int, bool] | None = None
    for gauge in rule.gauges:
        area = awg_area(gauge)
        by_room, by_heat, by_volts = rule.max_fill * section / area, heat_per_area * area, volts_per_area * area
        turns = math.floor(min(by_room, by_heat, budget, by_volts) * (1 + slack))
        # The most turns; among equals the thickest wire, which wastes the least power.
        if turns >= 1 and (best is None or (turns, area) > (best[0], best[1])):
            best = (turns, area, gauge, by_heat <= min(by_room, budget, by_volts))
    if best is None:
        return None
    turns, area, gauge, heat_limited = best
    return Wound(turns, turns * area / section, area, gauge, heat_limited)


def wound_winding(inner_radius: float, outer_radius: float, length: float, rule: WindingRule | None = None,
                  ampere_turns: float = 600.0) -> Winding | None:
    """The `Winding` of a layout search for a section wound by the rule; its
    command current gives `ampere_turns`, or the continuous current if that
    is less. None where `wind` gives none."""
    rule = rule or WindingRule()
    found = wind(inner_radius, outer_radius, length, rule)
    if found is None:
        return None
    return Winding(inner_radius, outer_radius, length, found.turns, found.fill_factor,
                   min(ampere_turns / found.turns, rule.continuous_current))


def rewind(coil: CircularCoil, rule: WindingRule | None = None) -> CircularCoil:
    """`coil` with the turns and the fill factor the rule gives its section,
    and the command current that keeps its ampere-turns (and so its field)."""
    found = wind(coil.inner_radius, coil.outer_radius, coil.length, rule)
    if found is None:
        raise ValueError(
            f"{coil.name}: the section takes no turn of the wire within the heat limit at this current; "
            "give it a larger section or a smaller current")
    return replace(coil, turns=found.turns, fill_factor=found.fill_factor,
                   current=coil.current * coil.turns / found.turns)


def _mutual(r1: np.ndarray, r2: np.ndarray, distance: np.ndarray) -> np.ndarray:
    """Mutual inductance [H] of two coaxial circular filaments of radii r1, r2 [m], `distance` apart along the axis."""
    m = 4 * r1 * r2 / ((r1 + r2) ** 2 + distance**2)
    k = np.sqrt(m)
    return MU0 * np.sqrt(r1 * r2) * ((2 / k - k) * ellipk(m) - 2 / k * ellipe(m))


def section_inductance(inner_radius: float, outer_radius: float, length: float, cells: int = _CELLS) -> float:
    """Self-inductance [H] of one turn spread evenly over a rectangular
    section: the inductance of a winding of N turns is N^2 times this."""
    build = outer_radius - inner_radius
    if not (build > 0 and length > 0 and inner_radius >= 0):
        raise ValueError("a winding without a cross-section area has no inductance in this model")
    if cells < 1:
        raise ValueError("at least one filament")
    # Cells as square as the section allows: a filament stands for its cell best when the cell is compact.
    side = min(max(build, length) / cells, min(build, length) / _THIN_CELLS)
    side = max(side, math.sqrt(build * length / _MAX_FILAMENTS))
    n_r = max(1, round(build / side))
    n_z = max(1, round(length / side))
    width, height = build / n_r, length / n_z
    r = inner_radius + (np.arange(n_r) + 0.5) * width
    z = (np.arange(n_z) + 0.5) * height
    rr, zz = (grid.ravel() for grid in np.meshgrid(r, z, indexing="ij"))
    same = np.eye(len(rr), dtype=bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        mutual = _mutual(rr[:, None], rr[None, :], zz[:, None] - zz[None, :])
    # A filament with itself: a ring whose section is one cell, by the geometric
    # mean distance of a rectangle from itself, 0.2235 (a + b).
    own = MU0 * rr * (np.log(8 * rr / (0.2235 * (width + height))) - 2.0)
    mutual[same] = own
    return float(mutual.mean())


def coil_inductance(coil: CircularCoil) -> float:
    """Self-inductance [H] of the winding in air."""
    return coil.turns**2 * section_inductance(coil.inner_radius, coil.outer_radius, coil.length)


@dataclass(frozen=True)
class WindingSpec:
    """One coil as it is wound and driven. SI, temperatures in kelvin above ambient."""

    name: str
    inner_radius: float  # [m]
    outer_radius: float  # [m]
    length: float  # [m]
    turns: int
    fill_factor: float
    wire_area: float  # [m^2] copper cross-section of one turn
    wire_diameter: float  # [m] bare diameter of a round wire of that area
    awg: int | None  # the nearest gauge of the table; None for wire outside it
    awg_exact: bool  # True if the wire is that gauge
    pitch: float  # [m] side of the square a turn takes in the section at this fill
    layers: float  # radial build / pitch: about how many layers
    turns_per_layer: float  # length / pitch
    wire_length: float  # [m]
    copper_mass: float  # [kg]
    surface_area: float  # [m^2] through which the winding loses heat
    resistance: float  # [ohm] at 20 deg C
    resistance_hot: float  # [ohm] at the heat limit
    inductance: float  # [H]
    time_constant: float  # [s] L / R at 20 deg C
    continuous_current: float  # [A] the heat limit: the coil settles at the largest rise allowed
    continuous_ampere_turns: float
    continuous_power: float  # [W] at that current, in the warm coil
    hold_current: float  # [A] the current limit of the hold
    hold_rise: float  # [K] steady rise at that current; inf if the coil has no steady temperature there
    peak_current: float  # [A] of the force reserve
    peak_ampere_turns: float
    peak_voltage: float  # [V] across the warm coil at the peak current, steady
    peak_power: float  # [W] in the warm coil at the peak current
    supply_voltage: float  # [V] the supply the rate below is for
    ampere_turn_rate: float  # [A turns/s] at the peak current from that supply: the least the coil is driven with
    ampere_turn_rate_per_volt: float  # [A turns/(s V)] per volt the supply has over the resistive voltage

    @property
    def within_heat_limit(self) -> bool:
        """True if the coil may carry the current limit of the hold without end."""
        return self.hold_current <= self.continuous_current * (1 + 1e-9)


@dataclass(frozen=True)
class DriverRequirements:
    """What the coils of a layout ask of their drivers, one bipolar channel per coil."""

    channels: int
    bipolar: bool
    continuous_current: float  # [A] per channel, either sign
    peak_current: float  # [A] per channel
    resistive_voltage: float  # [V] the largest steady voltage of a coil at the peak current
    supply_voltage: float  # [V]
    supply_suggested: bool  # True if the supply was chosen here, False if it was given
    peak_power: float  # [W] with every coil at the peak current at once: an upper bound for the supply
    ampere_turn_rate: float  # [A turns/s] of the slowest coil at the peak current


@dataclass(frozen=True)
class WindingReport:
    """The winding spec of every coil of a layout and what they ask of the drivers."""

    coils: tuple[WindingSpec, ...]
    driver: DriverRequirements
    limits: HoldLimits
    heat: HeatModel

    @property
    def copper_mass(self) -> float:
        return sum(spec.copper_mass for spec in self.coils)


def suggested_supply(resistive_voltage: float) -> float:
    """The smallest standard supply [V] with `SUPPLY_HEADROOM` times the
    resistive voltage, so that at least as many volts as the resistance
    takes are left to change the current; above the standard supplies,
    that voltage itself."""
    needed = SUPPLY_HEADROOM * resistive_voltage
    return next((supply for supply in STANDARD_SUPPLIES if supply >= needed), needed)


def winding_report(coils: Sequence[CircularCoil], limits: HoldLimits | None = None, heat: HeatModel | None = None,
                   supply_voltage: float | None = None, resistivity: float = COPPER_RESISTIVITY_20C,
                   gauges: Sequence[int] = AWG_GAUGES) -> WindingReport:
    """The winding spec of `coils` as they are, driven within `limits`.

    The coils are not changed: use `rewind` first to choose their turns and
    wire. Without `supply_voltage` one is suggested (`suggested_supply`).
    """
    limits = limits or HoldLimits()
    heat = heat or HeatModel()
    if supply_voltage is not None and not (math.isfinite(supply_voltage) and supply_voltage > 0):
        raise ValueError("the supply voltage must be > 0")
    hot = heat.resistance_factor(heat.max_rise)
    peak = limits.reserve_current
    rows = []
    for coil in coils:
        if not has_winding_section(coil):
            raise ValueError(
                f"{coil.name}: the winding has no cross-section area, so it has no winding spec; "
                "give it an inner and outer diameter and a length")
        section = coil.section_area
        turn_length = 2 * math.pi * coil.mean_radius
        area = coil.fill_factor * section / coil.turns
        diameter = math.sqrt(4 * area / math.pi)
        gauge = nearest_awg(diameter, gauges) if gauges else None
        in_table = gauge is not None and abs(awg_diameter(gauge) / diameter - 1.0) <= 0.13
        resistance = resistivity * coil.turns * turn_length / area
        surface = winding_surface(coil.inner_radius, coil.outer_radius, coil.length)
        allowed = continuous_power(surface, heat)
        continuous = math.sqrt(allowed / resistance)
        per_turn = section_inductance(coil.inner_radius, coil.outer_radius, coil.length)
        pitch = math.sqrt(area / coil.fill_factor)
        rows.append((coil, area, diameter, gauge if in_table else None, resistance, surface, allowed, continuous,
                     per_turn, pitch, turn_length))

    resistive = max((peak * row[4] * hot for row in rows), default=0.0)
    supply = suggested_supply(resistive) if supply_voltage is None else float(supply_voltage)
    specs = []
    for coil, area, diameter, gauge, resistance, surface, allowed, continuous, per_turn, pitch, turn_length in rows:
        specs.append(WindingSpec(
            name=coil.name,
            inner_radius=coil.inner_radius,
            outer_radius=coil.outer_radius,
            length=coil.length,
            turns=coil.turns,
            fill_factor=coil.fill_factor,
            wire_area=area,
            wire_diameter=diameter,
            awg=gauge,
            awg_exact=gauge is not None and abs(awg_diameter(gauge) / diameter - 1.0) <= _GAUGE_MATCH,
            pitch=pitch,
            layers=(coil.outer_radius - coil.inner_radius) / pitch,
            turns_per_layer=coil.length / pitch,
            wire_length=coil.turns * turn_length,
            copper_mass=COPPER_DENSITY * area * coil.turns * turn_length,
            surface_area=surface,
            resistance=resistance,
            resistance_hot=resistance * hot,
            inductance=coil.turns**2 * per_turn,
            time_constant=coil.turns**2 * per_turn / resistance,
            continuous_current=continuous,
            continuous_ampere_turns=coil.turns * continuous,
            continuous_power=allowed * hot,
            hold_current=limits.max_current,
            hold_rise=float(steady_rise(limits.max_current**2 * resistance, surface, heat)),
            peak_current=peak,
            peak_ampere_turns=coil.turns * peak,
            peak_voltage=peak * resistance * hot,
            peak_power=peak**2 * resistance * hot,
            supply_voltage=supply,
            ampere_turn_rate=(supply - peak * resistance * hot) / (coil.turns * per_turn),
            ampere_turn_rate_per_volt=1.0 / (coil.turns * per_turn),
        ))
    driver = DriverRequirements(
        channels=len(specs),
        bipolar=True,
        continuous_current=limits.max_current,
        peak_current=peak,
        resistive_voltage=resistive,
        supply_voltage=supply,
        supply_suggested=supply_voltage is None,
        peak_power=sum(spec.peak_power for spec in specs),
        ampere_turn_rate=min((spec.ampere_turn_rate for spec in specs), default=math.nan),
    )
    return WindingReport(tuple(specs), driver, limits, heat)
