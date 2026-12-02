"""Model assumptions behind every V0.1 field value (see docs/em-model.md).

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

#: Relative accuracy target for values that are neither masked nor flagged.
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


def reduced_accuracy_fraction() -> float:
    """Clearance, as a fraction of a winding dimension, below which the default
    quadrature cap binds and values are flagged (about 0.054)."""
    return DEFAULT_DISCRETIZATION.capped_fraction
