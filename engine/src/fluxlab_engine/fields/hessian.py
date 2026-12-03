"""Second spatial derivatives of B: the gradient of the field gradient.

H[i, j, l] = d2 B_i / dx_j dx_l is what the stiffness of a magnetic ball at
a balance point needs (`analysis.hold`). It is a fourth-order central
difference of the closed-form gradient (`biot_savart.field_gradient`), not
of the field, so one difference is taken instead of two.

Two things keep the difference clean:

- every point of a stencil uses the same winding quadrature, the one the
  adaptive rule picks at the stencil's centre for a tolerance tightened
  once more than for the gradient. The adaptive rule changes order from
  point to point, and a difference across such a change would be noise;
- the step is a small fraction of the distance to the copper, where the
  field varies on the scale of that distance.

In current-free space H is symmetric in all three indices and every
contraction of two of them vanishes (curl B = 0, div B = 0, so each B_i is
harmonic). The result is projected onto tensors of that form, as the
gradient is built symmetric and trace-free.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, field_gradient, winding_clearance
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization, Discretization

#: Largest difference step [m] and the step as a fraction of the winding clearance.
MAX_STEP = 5e-4
STEP_FRACTION = 1.0 / 64.0
#: Clearance assumed for a point inside a winding, where the result is not meaningful anyway.
_MIN_CLEARANCE = 1e-5

_OFFSETS = np.array([-2.0, -1.0, 1.0, 2.0])
_WEIGHTS = np.array([1.0, -8.0, 8.0, -1.0]) / 12.0
_EYE = np.eye(3)
_PERMUTATIONS = ("ijl", "ilj", "jil", "jli", "lij", "lji")


def harmonic_part(h: np.ndarray) -> np.ndarray:
    """Project (..., 3, 3, 3) onto tensors symmetric in all three indices with zero traces."""
    s = sum(np.einsum(f"...ijl->...{order}", h) for order in _PERMUTATIONS) / 6.0
    t = np.einsum("...iil->...l", s)
    correction = (np.einsum("ij,...l->...ijl", _EYE, t) + np.einsum("il,...j->...ijl", _EYE, t)
                  + np.einsum("jl,...i->...ijl", _EYE, t)) / 5.0
    return s - correction


def _coil_hessian(coil: CircularCoil, pts: np.ndarray, disc: AdaptiveDiscretization,
                  backend: FieldBackend) -> np.ndarray:
    clearance = winding_clearance(coil, pts)
    step = np.minimum(MAX_STEP, STEP_FRACTION * np.maximum(clearance, _MIN_CLEARANCE))
    rule = disc.for_gradient().for_gradient()
    n_r = rule.orders(clearance, coil.outer_radius - coil.inner_radius)
    n_z = rule.orders(clearance, coil.length)
    key = n_r * 100_000 + n_z
    out = np.empty((len(pts), 3, 3, 3))
    for k in np.unique(key):
        m = key == k
        fixed = Discretization(int(k // 100_000), int(k % 100_000))
        p, h = pts[m], step[m]
        # (points, axis, stencil offset, 3)
        stencil = p[:, None, None, :] + (h[:, None, None, None] * _OFFSETS[None, None, :, None]
                                         * _EYE[None, :, None, :])
        g = field_gradient([coil], stencil.reshape(-1, 3), fixed, backend).reshape(len(p), 3, 4, 3, 3)
        # d/dx_l of G_ij, then indices ordered (i, j, l).
        d = np.einsum("nlsij,s->nijl", g, _WEIGHTS) / h[:, None, None, None]
        out[m] = d
    return harmonic_part(out)


def field_hessian_per_coil(coils: Sequence[CircularCoil], points,
                           disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                           backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """Second derivatives of B [T/m^2] from each coil separately, shape (n_coils, *points.shape[:-1], 3, 3, 3).

    Entry [..., i, j, l] is d2 B_i / dx_j dx_l in world axes. Disabled coils
    contribute zeros. Values at points inside a winding are not meaningful.
    """
    p = np.asarray(points, dtype=float)
    if p.shape[-1] != 3:
        raise ValueError("points must have trailing dimension 3")
    shape = p.shape[:-1]
    flat = p.reshape(-1, 3)
    out = np.zeros((len(coils), len(flat), 3, 3, 3))
    for k, coil in enumerate(coils):
        if coil.enabled:
            out[k] = _coil_hessian(coil, flat, disc, backend)
    return out.reshape((len(coils), *shape, 3, 3, 3))


def field_hessian(coils: Sequence[CircularCoil], points, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                  backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """Superposed second derivatives of B [T/m^2] of all enabled coils, shape (*points.shape[:-1], 3, 3, 3)."""
    return field_hessian_per_coil(coils, points, disc, backend).sum(axis=0)
