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


def numerical_jacobian_4th(field, pts, h) -> np.ndarray:
    """Fourth-order central-difference d f_i/dx_j of `field(points)`, shape (n, 3, 3).

    `h` is the step [m], a scalar or one value per point.
    """
    h = np.broadcast_to(np.asarray(h, dtype=float), (len(pts),))
    jac = np.zeros((len(pts), 3, 3))
    for j in range(3):
        d = np.zeros((len(pts), 3))
        d[:, j] = h
        jac[:, :, j] = (-field(pts + 2 * d) + 8 * field(pts + d) - 8 * field(pts - d)
                        + field(pts - 2 * d)) / (12 * h[:, None])
    return jac


class EllipticBackend:
    """Loop kernel built on SciPy's complete elliptic integrals; shares no code
    with Magpylib. Singular on the loop itself."""

    name = "reference.elliptic"

    def loop_B_cyl(self, radius, rho, z, current):
        return ref.loop_B_cylindrical(rho, z, radius, current)

    def loop_jacobian_cyl(self, radius, rho, z, current):
        d_rr, d_rz, _, d_zz = ref.loop_jacobian_cylindrical(rho, z, radius, current)
        return d_rr, d_rz, d_zz


def loop_reaction(radius, current, position, moment, n=720):
    """Force [N] and torque about the origin [N m] that a point dipole exerts
    on a filament loop (radius `radius` in the z = 0 plane, centred on the
    origin), by integrating I dl x B_dipole around the loop.

    Periodic trapezoid rule: converges geometrically for a dipole off the wire.
    """
    phi = np.arange(n) * 2 * np.pi / n
    r = radius * np.column_stack([np.cos(phi), np.sin(phi), np.zeros(n)])
    dl = radius * np.column_stack([-np.sin(phi), np.cos(phi), np.zeros(n)]) * (2 * np.pi / n)
    b = ref.dipole_B(r - np.asarray(position, dtype=float), moment)
    df = current * np.cross(dl, b)
    return df.sum(axis=0), np.cross(r, df).sum(axis=0)


def sphere_quadrature(radius, n_r=12, n_theta=16, n_phi=32):
    """Nodes (offsets from the centre [m]) and weights [m^3] that integrate
    over a solid sphere: Gauss-Legendre in r and cos(theta), trapezoid in phi."""
    xr, wr = np.polynomial.legendre.leggauss(n_r)
    r = radius * (xr + 1) / 2
    w_r = wr * radius / 2 * r**2
    mu, w_mu = np.polynomial.legendre.leggauss(n_theta)
    phi = np.arange(n_phi) * 2 * np.pi / n_phi
    rr, mm, pp = np.meshgrid(r, mu, phi, indexing="ij")
    s = np.sqrt(1 - mm**2)
    nodes = np.stack([rr * s * np.cos(pp), rr * s * np.sin(pp), rr * mm], axis=-1).reshape(-1, 3)
    weights = (w_r[:, None, None] * w_mu[None, :, None] * np.full(n_phi, 2 * np.pi / n_phi)).reshape(-1)
    return nodes, weights
