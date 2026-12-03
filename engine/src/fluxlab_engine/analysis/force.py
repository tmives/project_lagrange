"""Force and torque on a magnetic sphere in the field of the coils.

A uniformly magnetised sphere in the field of sources outside it feels
exactly the force and torque of a point dipole m at its centre:

    F = grad(m . B)  with m held fixed,  i.e.  F_j = m_i dB_i/dx_j
    T = m x B

(each Cartesian component of B is harmonic there, so its average over the
sphere is its value at the centre). The moment of a sphere that is free to
turn settles along B, and then F = |m| grad|B| and T = 0.

For a moment held fixed the force is linear in the coil currents, like B:
`actuation` gives the field and the force per ampere of each coil, which is
what a current solve works with. For a free sphere the force is quadratic
in the currents through the direction of B.

Zero net force is a balance point, not a stable hold: with steady currents
the sphere moves away from it in at least one direction (Earnshaw's theorem).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.basis import BasisCache, compute_basis
from fluxlab_engine.analysis.grids import points_key as hash_points
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, winding_clearance
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization
from fluxlab_engine.model.target import DEFAULT_GRAVITY, MagneticSphere

#: A field smaller than this fraction of what the coils contribute one by one
#: is the rounding residue of a cancelled sum (a field null): it has no direction.
NULL_FRACTION = 1e-12


def dipole_force(moment, gradient) -> np.ndarray:
    """Force [N] on a dipole of fixed moment [A m^2] in a field of gradient
    [T/m], `gradient[..., i, j]` = dB_i/dx_j."""
    return np.einsum("...i,...ij->...j", np.asarray(moment, dtype=float), np.asarray(gradient, dtype=float))


def dipole_torque(moment, B) -> np.ndarray:
    """Torque [N m] on a dipole of moment [A m^2] in a field B [T]."""
    return np.cross(np.asarray(moment, dtype=float), np.asarray(B, dtype=float))


@dataclass(frozen=True, eq=False)
class TargetForce:
    """Force and torque on a sphere whose centre is at each of a set of points.

    Values at points where the sphere would touch a winding are not
    meaningful, and the force of a free sphere at a field null is NaN (its
    direction is undefined there). Callers must not present either as a value.
    """

    B: np.ndarray  # (..., 3) [T] at the centre
    gradient: np.ndarray  # (..., 3, 3) [T/m] at the centre
    moment: np.ndarray  # (..., 3) [A m^2]; zero where the direction is undefined
    force: np.ndarray  # (..., 3) [N] magnetic force
    torque: np.ndarray  # (..., 3) [N m]
    per_coil_force: np.ndarray  # (n_coils, ..., 3) [N]: each coil's share of `force`, at the moment shown
    weight: np.ndarray  # (3,) [N]
    touches_winding: np.ndarray  # (...) bool: the sphere would intersect a winding
    reduced_accuracy: np.ndarray  # (...) bool: the centre is too close to the copper for the accuracy target
    orientation_undefined: np.ndarray  # (...) bool: free sphere at a field null
    contributing: tuple[int, ...]  # indices into the coil list that were summed

    @property
    def net_force(self) -> np.ndarray:
        """Magnetic force plus weight [N]."""
        return self.force + self.weight


def target_force(coils: Sequence[CircularCoil], target: MagneticSphere, points=None,
                 cache: BasisCache | None = None, points_key: str | None = None,
                 include: Sequence[int] | None = None, gravity=DEFAULT_GRAVITY,
                 disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                 backend: FieldBackend = DEFAULT_BACKEND) -> TargetForce:
    """Force and torque on `target` with its centre at `points` (default: where it is).

    `include` restricts the sources to the given coil indices; disabled coils
    never contribute. The per-coil forces are each coil's gradient acting on
    the moment the sphere has in the combined field, so they add up to the
    total in both orientation modes.
    """
    pts = target.position if points is None else np.asarray(points, dtype=float)
    shape = pts.shape[:-1]
    flat = pts.reshape(-1, 3)
    n = len(flat)
    selected = range(len(coils)) if include is None else include
    contributing = tuple(k for k in selected if coils[k].enabled)
    if contributing and cache is not None and points_key is None:
        points_key = hash_points(flat)

    b = np.zeros((n, 3))
    g = np.zeros((n, 3, 3))
    per_coil_g = np.zeros((len(coils), n, 3, 3))
    b_scale = np.zeros(n)
    g_scale = np.zeros(n)
    touches = np.zeros(n, dtype=bool)
    reduced = np.zeros(n, dtype=bool)
    for k in contributing:
        coil = coils[k]
        basis = cache.get(coil, flat, points_key, disc, backend, gradient=True) if cache is not None \
            else compute_basis(coil, flat, disc, backend, gradient=True)
        assert basis.g_unit is not None
        b_k = coil.ampere_turns * basis.b_unit
        per_coil_g[k] = coil.ampere_turns * basis.g_unit
        b += b_k
        g += per_coil_g[k]
        b_scale += np.linalg.norm(b_k, axis=1)
        g_scale += np.linalg.norm(per_coil_g[k], axis=(1, 2))
        touches |= winding_clearance(coil, flat) < target.radius
        reduced |= basis.reduced_accuracy
    reduced &= ~touches

    undefined = np.zeros(n, dtype=bool)
    if target.moment_direction is None:
        magnitude = np.linalg.norm(b, axis=1)
        null = ~(magnitude > NULL_FRACTION * b_scale)
        with np.errstate(invalid="ignore", divide="ignore"):
            direction = np.where(null[:, None], 0.0, b / magnitude[:, None])
        # With no gradient either (no current anywhere) the force is zero
        # whatever the direction, so nothing is unknown.
        undefined = null & (g_scale > 0)
    else:
        direction = np.broadcast_to(target.moment_direction, (n, 3))
    moment = target.moment * direction

    force = dipole_force(moment, g)
    per_coil_force = dipole_force(moment[None], per_coil_g)
    force[undefined] = np.nan
    per_coil_force[:, undefined] = np.nan
    return TargetForce(
        B=b.reshape((*shape, 3)),
        gradient=g.reshape((*shape, 3, 3)),
        moment=moment.reshape((*shape, 3)),
        force=force.reshape((*shape, 3)),
        torque=dipole_torque(moment, b).reshape((*shape, 3)),
        per_coil_force=per_coil_force.reshape((len(coils), *shape, 3)),
        weight=target.weight(gravity),
        touches_winding=touches.reshape(shape),
        reduced_accuracy=reduced.reshape(shape),
        orientation_undefined=undefined.reshape(shape),
        contributing=contributing,
    )


@dataclass(frozen=True, eq=False)
class Actuation:
    """What one ampere of command current in each coil does at a point, for
    a dipole whose moment is held fixed. Columns follow the coil list;
    disabled coils have zero columns."""

    field: np.ndarray  # (3, n_coils) [T/A]
    force: np.ndarray  # (3, n_coils) [N/A]

    def at(self, currents) -> tuple[np.ndarray, np.ndarray]:
        """(B [T], magnetic force [N]) for command currents [A], one per coil."""
        i = np.asarray(currents, dtype=float)
        return self.field @ i, self.force @ i


def actuation(coils: Sequence[CircularCoil], point, moment, cache: BasisCache | None = None,
              disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
              backend: FieldBackend = DEFAULT_BACKEND) -> Actuation:
    """Field and force per ampere of each coil at `point`, on a dipole of fixed `moment` [A m^2].

    B and, for a fixed moment, the force are linear in the currents: with
    command currents I (one per coil), B = field @ I and F = force @ I. A
    coil's column accounts for its turns and polarity.
    """
    p = np.asarray(point, dtype=float).reshape(1, 3)
    m = np.asarray(moment, dtype=float).reshape(3)
    field = np.zeros((3, len(coils)))
    force = np.zeros((3, len(coils)))
    key = hash_points(p) if cache is not None else None
    for k, coil in enumerate(coils):
        if not coil.enabled:
            continue
        basis = cache.get(coil, p, key, disc, backend, gradient=True) if cache is not None \
            else compute_basis(coil, p, disc, backend, gradient=True)
        assert basis.g_unit is not None
        per_ampere = coil.turns * coil.polarity
        field[:, k] = per_ampere * basis.b_unit[0]
        force[:, k] = per_ampere * dipole_force(m, basis.g_unit[0])
    return Actuation(field, force)
