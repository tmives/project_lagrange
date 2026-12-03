"""Model assumptions behind every field value and every force on a target
(see docs/em-model.md).

Kept as data so that any presentation layer can show them beside results
without restating physics of its own.
"""

from __future__ import annotations

from dataclasses import dataclass

from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION


@dataclass(frozen=True)
class Assumption:
    id: str
    statement: str
    breaks_when: str


ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("A1", "Magnetostatics: steady (DC) currents; B from the Biot–Savart law.",
               "AC drive or fast transients (eddy currents, inductive delays)."),
    Assumption("A2", "Vacuum permeability everywhere: air-core coils, non-magnetic formers and mounts.",
               "Iron cores, steel fixtures or soft-magnetic objects nearby."),
    Assumption("A3", "Currents are prescribed (ideal current source), so the field is linear in each "
                     "coil's current and superposition is exact.",
               "Not for statics; voltage-driven dynamics are outside V0.1."),
    Assumption("A4", "No background field: only the configured coils contribute.",
               "Coil fields comparable to Earth's field (about 25–65 µT)."),
    Assumption("A5", "Circular coils with a rectangular winding cross-section carrying uniform current "
                     "density. Discrete turns, helical pitch and lead wires are neglected.",
               "Non-circular coils; points within a wire diameter or two of the winding."),
)

#: What is assumed, on top of A1-A5, when a force or torque on a magnetic
#: sphere is shown.
TARGET_ASSUMPTIONS: tuple[Assumption, ...] = (
    Assumption("F1", "The target is a uniformly magnetised sphere. In the field of sources outside it, it feels "
                     "exactly the force and torque of a point dipole m at its centre: F = ∇(m·B) with m held "
                     "fixed, torque = m × B.",
               "Magnets of another shape; a sphere that would touch a winding (no value is given there)."),
    Assumption("F2", "The moment has a fixed magnitude, Br·V/μ0 or the measured value entered. The coil fields "
                     "(millitesla) do not change it.",
               "Fields approaching the magnet's coercivity (about 1 T); a hot magnet. Real balls differ by a "
               "few percent in Br."),
    Assumption("F3", "A sphere that is free to turn has its moment along B at its centre, where a free magnet "
                     "settles. How it turns there is not modelled.",
               "At a field null, where it has no preferred direction (no force is given). Where the coil field "
               "at the ball is weak enough for Earth's field to steer it (below about 0.5 mT)."),
    Assumption("F4", "The only other force is the weight, in uniform gravity of 9.80665 m/s² along −Z.",
               "Contact, friction and air drag; a device that is not level."),
    Assumption("F5", "The sphere does not disturb the coil currents (A3) and nothing else magnetic is near it (A2).",
               "Steel within about 10 cm of the ball adds a force that the vacuum model does not see."),
)

#: Relative accuracy target for values that are neither masked nor flagged.
#: It applies to B and to the gradient of B.
ACCURACY_TARGET = 1e-4

#: Relative accuracy target of the tabulated field that field lines are traced
#: on (`fields.tabulated`), where it is not flagged. Looser than
#: `ACCURACY_TARGET`: it positions a drawn line and colours it, and is never
#: the source of a probe, slice or arrow value.
FIELD_LINE_ACCURACY_TARGET = 1e-3

RESULT_STATEMENT = (
    "A displayed value is the magnetostatic field of the configured coils, modelled as uniform current "
    "density over their rectangular winding sections, in vacuum, with no background field, evaluated to "
    "better than 1e-4 relative accuracy except where flagged close to the copper. Points inside a winding "
    "have no value."
)


FORCE_STATEMENT = (
    "A displayed force is the magnetic force of the configured coils on the ball, modelled as a point dipole "
    "at its centre, and the net force adds the ball's weight. The gradient of the field meets the same 1e-4 "
    "target as the field, except where flagged close to the copper; no force is given where the ball would "
    "touch a winding. Zero net force is a balance point, not a stable hold: with steady currents the ball "
    "moves away from it in at least one direction (Earnshaw's theorem)."
)


def reduced_accuracy_fraction() -> float:
    """Clearance, as a fraction of a winding dimension, below which the default
    quadrature cap binds and values are flagged (about 0.054)."""
    return DEFAULT_DISCRETIZATION.capped_fraction
