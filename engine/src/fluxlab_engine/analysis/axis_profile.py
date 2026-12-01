"""On-axis field profile of one coil next to its closed-form solution.

This is a validation aid, not a field source: the closed form is shown beside
the engine result so that agreement is visible. Field values elsewhere never
come from `reference.analytic`.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, DiscretizationLike, field_B
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.reference import analytic as ref


@dataclass(frozen=True, eq=False)
class AxisProfile:
    s: np.ndarray  # (n,) signed distance along the coil axis from its centre [m]
    points: np.ndarray  # (n, 3) world points
    b_axial: np.ndarray  # (n,) engine B·axis [T], this coil only
    b_axial_closed_form: np.ndarray  # (n,) closed form [T]
    closed_form: str  # which closed form applies to this winding shape
    max_rel_deviation: float  # max |engine - closed form| / max |closed form|, drive-independent


def on_axis_profile(coil: CircularCoil, half_length: float | None = None, n: int = 201,
                    disc: DiscretizationLike = DEFAULT_DISCRETIZATION,
                    backend: FieldBackend = DEFAULT_BACKEND) -> AxisProfile:
    """Axial B of `coil` alone along its own axis, engine vs closed form.

    Values are scaled by the coil's active ampere-turns (zero if disabled).
    The deviation is evaluated at one ampere-turn so it stays defined when
    the coil carries no current.
    """
    if n < 2:
        raise ValueError("n must be >= 2")
    if half_length is None:
        half_length = 4.0 * max(coil.outer_radius, coil.length / 2)
    if not (np.isfinite(half_length) and half_length > 0):
        raise ValueError("half_length must be > 0")
    s = np.linspace(-half_length, half_length, n)
    axis = coil.axis
    points = coil.pose.position + s[:, None] * axis
    unit_engine = field_B([coil.unit_drive()], points, disc, backend) @ axis
    unit_closed, name = ref.coil_on_axis_Bz(s, coil.inner_radius, coil.outer_radius, coil.length, 1.0)
    deviation = float(np.max(np.abs(unit_engine - unit_closed)) / np.max(np.abs(unit_closed)))
    nI = coil.active_ampere_turns
    return AxisProfile(s, points, nI * unit_engine, nI * unit_closed, name, deviation)
