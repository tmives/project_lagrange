"""Validity of field values at sample points.

Two conditions are reported, and callers must not present either as an
ordinary value:

- `inside_winding`: the point lies inside the winding volume of a
  contributing coil (or exactly on a filament). The homogenised model has no
  meaningful local value there. Show "no data", never zero.
- `reduced_accuracy`: the point is so close to a contributing coil's winding
  that the quadrature order cap binds (within about 5.4 % of a winding
  dimension at default settings). The value is usable but does not meet the
  1e-4 target. Show it with a flag.

Only enabled coils are considered: a disabled coil contributes no field, and
under the vacuum-permeability assumption its copper does not disturb the
field of the others.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, reduced_accuracy, winding_clearance
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization


@dataclass(frozen=True, eq=False)
class Validity:
    inside_winding: np.ndarray
    reduced_accuracy: np.ndarray

    def __or__(self, other: Validity) -> Validity:
        return Validity(self.inside_winding | other.inside_winding, self.reduced_accuracy | other.reduced_accuracy)


def coil_validity(coil: CircularCoil, points, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION) -> Validity:
    """Validity masks for one coil, ignoring its `enabled` state. `reduced_accuracy` excludes inside points."""
    inside = winding_clearance(coil, points) <= 0.0
    return Validity(inside, reduced_accuracy(coil, points, disc) & ~inside)


def validity(coils: Sequence[CircularCoil], points,
             disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION) -> Validity:
    """Combined masks over the enabled coils, each of shape points.shape[:-1]."""
    shape = np.asarray(points).shape[:-1]
    inside = np.zeros(shape, dtype=bool)
    reduced = np.zeros(shape, dtype=bool)
    for coil in coils:
        if coil.enabled:
            v = coil_validity(coil, points, disc)
            inside |= v.inside_winding
            reduced |= v.reduced_accuracy
    return Validity(inside, reduced & ~inside)
