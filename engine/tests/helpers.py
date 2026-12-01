"""Shared test helpers (not fixtures)."""

from __future__ import annotations

import numpy as np

from fluxlab_engine import AdaptiveDiscretization, CircularCoil, field_B, winding_clearance
from fluxlab_engine.reference import analytic as ref

# Bench coil: ID 60 mm, OD 100 mm, 30 mm long, 200 turns, 3 A.
R1, R2, L, N, I = 0.030, 0.050, 0.030, 200, 3.0

# Reference quadrature for self-convergence checks (agrees with a tol 1e-10 run to < 1e-8).
CONVERGED = AdaptiveDiscretization(tolerance=1e-12, max_order=256)

# (inner radius, outer radius, length) [m]: bench, pancake, long thin solenoid,
# large solid block, thin ring.
SHAPES = [
    (0.030, 0.050, 0.030),
    (0.010, 0.050, 0.005),
    (0.020, 0.022, 0.100),
    (0.005, 0.050, 0.100),
    (0.045, 0.050, 0.005),
]


def bench_coil(position=(0, 0, 0), axis=(0, 0, 1), current=I, **kw) -> CircularCoil:
    return CircularCoil.from_diameters("bench", position, axis, 2 * R1, 2 * R2, L, N, current, **kw)


def axis_points(z) -> np.ndarray:
    z = np.asarray(z, dtype=float)
    return np.column_stack([np.zeros_like(z), np.zeros_like(z), z])


def rel_err(b, b_ref) -> np.ndarray:
    """Local relative error |b - b_ref| / |b_ref| per point."""
    return np.linalg.norm(b - b_ref, axis=1) / np.linalg.norm(b_ref, axis=1)


def near_winding_sample(coil: CircularCoil, n: int, seed: int):
    """Random points in a box extending 1.5 winding sizes beyond the winding,
    so the near-winding region is densely sampled. Returns points outside the
    winding and their clearance in units of the largest winding dimension."""
    size = max(coil.outer_radius - coil.inner_radius, coil.length)
    rng = np.random.default_rng(seed)
    ext, zext = coil.outer_radius + 1.5 * size, coil.length / 2 + 1.5 * size
    pts = np.column_stack([rng.uniform(-ext, ext, n), rng.uniform(-ext, ext, n), rng.uniform(-zext, zext, n)])
    c = winding_clearance(coil, pts) / size
    return pts[c > 0.02], c[c > 0.02]


def numerical_jacobian(coils, pts, h=1e-5) -> np.ndarray:
    """Central-difference dB_i/dx_j, shape (n, 3, 3)."""
    jac = np.zeros((len(pts), 3, 3))
    for j in range(3):
        d = np.zeros(3)
        d[j] = h
        jac[:, :, j] = (field_B(coils, pts + d) - field_B(coils, pts - d)) / (2 * h)
    return jac


class EllipticBackend:
    """Loop kernel built on SciPy's complete elliptic integrals; shares no code
    with Magpylib. Singular on the loop itself."""

    name = "reference.elliptic"

    def loop_B_cyl(self, radius, rho, z, current):
        return ref.loop_B_cylindrical(rho, z, radius, current)
