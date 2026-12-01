"""Magnetostatic B-field of circular air-core coils (Biot–Savart, superposition).

Each coil's winding section is replaced by coaxial filament loops at
Gauss–Legendre nodes (see `model.discretize`); each loop's field comes from a
`FieldBackend` in the coil's local cylindrical frame and is rotated to world.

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


def _loops_B(coil: CircularCoil, rho: np.ndarray, z: np.ndarray, disc: Discretization, backend: FieldBackend):
    radii, z_fil, currents = filament_loops(coil, disc)
    n_pts = len(rho)
    b_r = np.zeros(n_pts)
    b_z = np.zeros(n_pts)
    step = max(1, _CHUNK // max(n_pts, 1))
    for s in range(0, len(radii), step):
        r0, zk, ik = radii[s:s + step, None], z_fil[s:s + step, None], currents[s:s + step, None]
        k = len(r0)
        br, bz = backend.loop_B_cyl(
            np.broadcast_to(r0, (k, n_pts)).ravel(),
            np.broadcast_to(rho, (k, n_pts)).ravel(),
            (z - zk).ravel(),
            np.broadcast_to(ik, (k, n_pts)).ravel(),
        )
        b_r += br.reshape(k, n_pts).sum(axis=0)
        b_z += bz.reshape(k, n_pts).sum(axis=0)
    return b_r, b_z


def _coil_B(coil: CircularCoil, pts: np.ndarray, disc: DiscretizationLike, backend: FieldBackend) -> np.ndarray:
    local = coil.pose.to_local(pts)
    rho = np.hypot(local[:, 0], local[:, 1])
    z = local[:, 2]

    if isinstance(disc, AdaptiveDiscretization) and not coil.is_filament:
        clearance = winding_clearance(coil, pts)
        n_r = disc.orders(clearance, coil.outer_radius - coil.inner_radius)
        n_z = disc.orders(clearance, coil.length)
        key = n_r * 100_000 + n_z
        b_r = np.empty(len(pts))
        b_z = np.empty(len(pts))
        for k in np.unique(key):
            m = key == k
            b_r[m], b_z[m] = _loops_B(coil, rho[m], z[m], Discretization(int(k // 100_000), int(k % 100_000)),
                                      backend)
    else:
        if isinstance(disc, AdaptiveDiscretization):
            disc = Discretization(1, 1)
        b_r, b_z = _loops_B(coil, rho, z, disc, backend)

    with np.errstate(invalid="ignore", divide="ignore"):
        cos = np.where(rho > 0, local[:, 0] / rho, 0.0)
        sin = np.where(rho > 0, local[:, 1] / rho, 0.0)
    b_local = np.column_stack([b_r * cos, b_r * sin, b_z])
    return coil.pose.rotation.apply(b_local)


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
