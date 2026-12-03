"""Magnetostatic B-field of circular air-core coils (Biot–Savart, superposition),
and its spatial gradient.

Each coil's winding section is replaced by coaxial filament loops at
Gauss–Legendre nodes (see `model.discretize`); each loop's field comes from a
`FieldBackend` in the coil's local cylindrical frame and is rotated to world.
The gradient is the same sum over the loops' closed-form derivatives, not a
finite difference of the field.

The filament model is singular on the filaments themselves (the default
backend returns 0 exactly on a loop). Inside the winding the
uniform-current-density model gives only a turn-averaged field, not the local
field between conductors, and the quadrature there is not converged. Callers
that render or report values must mask points using `winding_clearance` and
flag `reduced_accuracy` ones (`analysis.sampling` does both for a scene).
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization, Discretization, filament_loops

DiscretizationLike = Discretization | AdaptiveDiscretization
DEFAULT_DISCRETIZATION = AdaptiveDiscretization()


def _as_points(points) -> tuple[np.ndarray, tuple[int, ...]]:
    p = np.asarray(points, dtype=float)
    if p.shape[-1] != 3:
        raise ValueError("points must have trailing dimension 3")
    return p.reshape(-1, 3), p.shape[:-1]


# Upper bound on (loops x observers) evaluated per backend call, to bound memory.
_CHUNK = 1 << 16


def _loops_sum(kernel, n_out: int, coil: CircularCoil, rho: np.ndarray, z: np.ndarray,
               disc: Discretization) -> tuple[np.ndarray, ...]:
    """Sum of a backend loop kernel (returning `n_out` arrays) over the coil's filaments."""
    radii, z_fil, currents = filament_loops(coil, disc)
    n_pts = len(rho)
    out = tuple(np.zeros(n_pts) for _ in range(n_out))
    step = max(1, _CHUNK // max(n_pts, 1))
    for s in range(0, len(radii), step):
        r0, zk, ik = radii[s:s + step, None], z_fil[s:s + step, None], currents[s:s + step, None]
        k = len(r0)
        parts = kernel(
            np.broadcast_to(r0, (k, n_pts)).ravel(),
            np.broadcast_to(rho, (k, n_pts)).ravel(),
            (z - zk).ravel(),
            np.broadcast_to(ik, (k, n_pts)).ravel(),
        )
        for total, part in zip(out, parts, strict=True):
            total += part.reshape(k, n_pts).sum(axis=0)
    return out


def _coil_sum(kernel, n_out: int, coil: CircularCoil, pts: np.ndarray, rho: np.ndarray, z: np.ndarray,
              disc: DiscretizationLike) -> tuple[np.ndarray, ...]:
    """`_loops_sum` with the quadrature order chosen per point for an adaptive `disc`."""
    if isinstance(disc, AdaptiveDiscretization) and not coil.is_filament:
        clearance = winding_clearance(coil, pts)
        n_r = disc.orders(clearance, coil.outer_radius - coil.inner_radius)
        n_z = disc.orders(clearance, coil.length)
        key = n_r * 100_000 + n_z
        out = tuple(np.empty(len(pts)) for _ in range(n_out))
        for k in np.unique(key):
            m = key == k
            parts = _loops_sum(kernel, n_out, coil, rho[m], z[m],
                               Discretization(int(k // 100_000), int(k % 100_000)))
            for total, part in zip(out, parts, strict=True):
                total[m] = part
        return out
    if isinstance(disc, AdaptiveDiscretization):
        disc = Discretization(1, 1)
    return _loops_sum(kernel, n_out, coil, rho, z, disc)


def _local_cylindrical(coil: CircularCoil, pts: np.ndarray):
    """Local radius, axial position and the unit radial direction (cos, sin) of each point.

    On the coil axis the radial direction is undefined; (1, 0) is returned,
    which is harmless because every radial quantity vanishes or is isotropic there.
    """
    local = coil.pose.to_local(pts)
    rho = np.hypot(local[:, 0], local[:, 1])
    with np.errstate(invalid="ignore", divide="ignore"):
        cos = np.where(rho > 0, local[:, 0] / rho, 1.0)
        sin = np.where(rho > 0, local[:, 1] / rho, 0.0)
    return rho, local[:, 2], cos, sin


def _coil_B(coil: CircularCoil, pts: np.ndarray, disc: DiscretizationLike, backend: FieldBackend) -> np.ndarray:
    rho, z, cos, sin = _local_cylindrical(coil, pts)
    b_r, b_z = _coil_sum(backend.loop_B_cyl, 2, coil, pts, rho, z, disc)
    b_local = np.column_stack([b_r * cos, b_r * sin, b_z])
    return coil.pose.rotation.apply(b_local)


def _coil_gradient(coil: CircularCoil, pts: np.ndarray, disc: DiscretizationLike,
                   backend: FieldBackend) -> np.ndarray:
    """Gradient of one coil's field in world axes, shape (n, 3, 3), entry [i, j] = dB_i/dx_j."""
    rho, z, cos, sin = _local_cylindrical(coil, pts)
    if isinstance(disc, AdaptiveDiscretization):
        disc = disc.for_gradient()
    d_rr, d_rz, d_zz = _coil_sum(backend.loop_jacobian_cyl, 3, coil, pts, rho, z, disc)
    # The azimuthal stretch B_rho/rho from div B = 0: finite on the axis,
    # where it equals dB_rho/drho.
    d_tt = -(d_rr + d_zz)
    local = np.empty((len(pts), 3, 3))
    local[:, 0, 0] = d_rr * cos * cos + d_tt * sin * sin
    local[:, 1, 1] = d_rr * sin * sin + d_tt * cos * cos
    local[:, 2, 2] = d_zz
    local[:, 0, 1] = local[:, 1, 0] = (d_rr - d_tt) * sin * cos
    local[:, 0, 2] = local[:, 2, 0] = d_rz * cos
    local[:, 1, 2] = local[:, 2, 1] = d_rz * sin
    rot = coil.pose.rotation.as_matrix()
    return np.einsum("ia,nab,jb->nij", rot, local, rot)


def field_B_per_coil(coils: Sequence[CircularCoil], points, disc: DiscretizationLike = DEFAULT_DISCRETIZATION,
                     backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """B [T] from each coil separately, shape (n_coils, *points.shape).

    Disabled coils contribute zeros (they keep their slot so indices match
    the scene's coil list).
    """
    pts, shape = _as_points(points)
    out = np.zeros((len(coils), len(pts), 3))
    for k, coil in enumerate(coils):
        if coil.enabled:
            out[k] = _coil_B(coil, pts, disc, backend)
    return out.reshape((len(coils), *shape, 3))


def field_B(coils: Sequence[CircularCoil], points, disc: DiscretizationLike = DEFAULT_DISCRETIZATION,
            backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """Superposed B [T] of all enabled coils, shape points.shape."""
    return field_B_per_coil(coils, points, disc, backend).sum(axis=0)


def field_gradient_per_coil(coils: Sequence[CircularCoil], points,
                            disc: DiscretizationLike = DEFAULT_DISCRETIZATION,
                            backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """Gradient of B [T/m] from each coil separately, shape (n_coils, *points.shape[:-1], 3, 3).

    Entry [..., i, j] is dB_i/dx_j in world axes. Outside the windings the
    gradient is symmetric and trace-free (curl B = 0, div B = 0), and it is
    built that way: each loop contributes its three independent derivatives.
    Inside a winding the true gradient is not symmetric; points there must
    be masked, as for B. Disabled coils contribute zeros.

    An adaptive `disc` is refined for the gradient (`for_gradient`), so that
    it meets the accuracy target wherever B does.
    """
    pts, shape = _as_points(points)
    out = np.zeros((len(coils), len(pts), 3, 3))
    for k, coil in enumerate(coils):
        if coil.enabled:
            out[k] = _coil_gradient(coil, pts, disc, backend)
    return out.reshape((len(coils), *shape, 3, 3))


def field_gradient(coils: Sequence[CircularCoil], points, disc: DiscretizationLike = DEFAULT_DISCRETIZATION,
                   backend: FieldBackend = DEFAULT_BACKEND) -> np.ndarray:
    """Superposed gradient of B [T/m] of all enabled coils, shape (*points.shape[:-1], 3, 3)."""
    return field_gradient_per_coil(coils, points, disc, backend).sum(axis=0)


def winding_clearance(coil: CircularCoil, points) -> np.ndarray:
    """Distance [m] from each point to the coil's winding volume (0 inside).

    For a filament coil this is the distance to the loop wire.
    """
    pts, shape = _as_points(points)
    local = coil.pose.to_local(pts)
    rho = np.hypot(local[:, 0], local[:, 1])
    z = local[:, 2]
    d_r = np.maximum.reduce([coil.inner_radius - rho, rho - coil.outer_radius, np.zeros_like(rho)])
    d_z = np.maximum(np.abs(z) - coil.length / 2, 0.0)
    return np.hypot(d_r, d_z).reshape(shape)


def reduced_accuracy(coil: CircularCoil, points, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION) -> np.ndarray:
    """True where `disc` cannot reach its tolerance for this coil (too close to
    the winding for the order cap). Points inside the winding are also True."""
    c = winding_clearance(coil, points)
    capped = disc.is_capped(c, coil.outer_radius - coil.inner_radius) | disc.is_capped(c, coil.length)
    return capped | ((c == 0) & (not coil.is_filament))
