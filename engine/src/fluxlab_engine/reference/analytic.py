"""Closed-form magnetostatic references (SI). Coil axis = +z, centre at origin.

Sources:
- Single loop, on and off axis: Jackson, Classical Electrodynamics 3e §5.5;
  elliptic-integral form as in Simpson et al., NASA/TM-2001-210935.
- Thin solenoid / thick (uniform-J) coil / flat spiral on axis: standard
  integrations of the loop on-axis field over the winding (e.g. Montgomery,
  Solenoid Magnet Design, 1969).
- Derivatives of the loop field off axis: the explicit cylindrical
  expressions of Simpson et al. (same report). They divide by rho and rho^2
  and cancel near the axis, so they are a check away from it only.
"""

from __future__ import annotations

import numpy as np
from scipy.constants import mu_0
from scipy.special import ellipe, ellipk


def loop_on_axis_Bz(z, radius, current):
    """B_z on the axis of a filament loop: mu0 I R^2 / (2 (R^2 + z^2)^(3/2))."""
    z = np.asarray(z, dtype=float)
    return mu_0 * current * radius**2 / (2.0 * (radius**2 + z**2) ** 1.5)


def loop_B_cylindrical(rho, z, radius, current):
    """(B_rho, B_z) of a filament loop via complete elliptic integrals.

    Uses SciPy's parameter convention m = k^2. Singular on the wire.
    """
    rho = np.asarray(rho, dtype=float)
    z = np.asarray(z, dtype=float)
    a = radius
    s = a**2 + rho**2 + z**2
    alpha2 = s - 2 * a * rho
    beta2 = s + 2 * a * rho
    beta = np.sqrt(beta2)
    m = 1.0 - alpha2 / beta2
    K = ellipk(m)
    E = ellipe(m)
    c = mu_0 * current / np.pi
    bz = c / (2 * alpha2 * beta) * ((a**2 - rho**2 - z**2) * E + alpha2 * K)
    with np.errstate(invalid="ignore", divide="ignore"):
        br = np.where(rho > 0, c * z / (2 * alpha2 * beta * rho) * (s * E - alpha2 * K), 0.0)
    return br, bz


def loop_B_cartesian(points, radius, current):
    p = np.asarray(points, dtype=float)
    rho = np.hypot(p[..., 0], p[..., 1])
    br, bz = loop_B_cylindrical(rho, p[..., 2], radius, current)
    with np.errstate(invalid="ignore", divide="ignore"):
        cos = np.where(rho > 0, p[..., 0] / rho, 0.0)
        sin = np.where(rho > 0, p[..., 1] / rho, 0.0)
    return np.stack([br * cos, br * sin, bz], axis=-1)


def loop_on_axis_dBz_dz(z, radius, current):
    """dB_z/dz on the axis of a filament loop: -3 mu0 I R^2 z / (2 (R^2 + z^2)^(5/2))."""
    z = np.asarray(z, dtype=float)
    return -3.0 * mu_0 * current * radius**2 * z / (2.0 * (radius**2 + z**2) ** 2.5)


def loop_jacobian_cylindrical(rho, z, radius, current):
    """(dB_rho/drho, dB_rho/dz, dB_z/drho, dB_z/dz) of a filament loop, each
    from its own explicit expression in K and E. Needs rho > 0; singular on the wire."""
    rho = np.asarray(rho, dtype=float)
    z = np.asarray(z, dtype=float)
    a2, r2, z2 = radius**2, rho**2, z**2
    alpha2 = a2 + r2 + z2 - 2 * radius * rho
    beta2 = a2 + r2 + z2 + 2 * radius * rho
    beta = np.sqrt(beta2)
    m = 1.0 - alpha2 / beta2
    K = ellipk(m)
    E = ellipe(m)
    c = mu_0 * current / np.pi
    common = 2 * alpha2**2 * beta**3
    d_rr = -c * z / (r2 * common) * (
        (a2**3 + (r2 + z2) ** 2 * (2 * r2 + z2) + a2**2 * (3 * z2 - 8 * r2)
         + a2 * (5 * r2**2 - 4 * r2 * z2 + 3 * z2**2)) * E
        - alpha2 * (a2**2 - 3 * a2 * r2 + 2 * r2**2 + (2 * a2 + 3 * r2) * z2 + z2**2) * K)
    d_rz = c / (rho * common) * (
        ((a2 + r2) * (z2**2 + (a2 - r2) ** 2) + 2 * z2 * (a2**2 - 6 * a2 * r2 + r2**2)) * E
        - alpha2 * ((a2 - r2) ** 2 + (a2 + r2) * z2) * K)
    d_zz = c * z / common * ((6 * a2 * (r2 - z2) - 7 * a2**2 + (r2 + z2) ** 2) * E + alpha2 * (a2 - r2 - z2) * K)
    return d_rr, d_rz, d_rz, d_zz


def thin_solenoid_on_axis_Bz(z, radius, length, turns, current):
    """Single-layer solenoid (current sheet) of given length, on axis."""
    z = np.asarray(z, dtype=float)
    n = turns / length
    u1, u2 = z + length / 2, z - length / 2
    return 0.5 * mu_0 * n * current * (u1 / np.hypot(radius, u1) - u2 / np.hypot(radius, u2))


def flat_spiral_on_axis_Bz(z, r1, r2, turns, current):
    """Zero-length coil with uniform radial current density between r1 and r2."""
    z = np.asarray(z, dtype=float)
    q1, q2 = np.hypot(r1, z), np.hypot(r2, z)
    return mu_0 * turns * current / (2 * (r2 - r1)) * (np.log((r2 + q2) / (r1 + q1)) - r2 / q2 + r1 / q1)


def thick_coil_on_axis_Bz(z, r1, r2, length, turns, current):
    """Rectangular-section coil with uniform current density, on axis."""
    z = np.asarray(z, dtype=float)
    j = turns * current / (length * (r2 - r1))

    def f(u):
        return u * np.log((r2 + np.hypot(r2, u)) / (r1 + np.hypot(r1, u)))

    return 0.5 * mu_0 * j * (f(z + length / 2) - f(z - length / 2))


def thick_coil_on_axis_dBz_dz(z, r1, r2, length, turns, current):
    """dB_z/dz on the axis of a rectangular-section coil with uniform current density.

    The axial derivative of the winding's field is the difference of the
    fields of two flat spirals at its end faces.
    """
    z = np.asarray(z, dtype=float)
    j = turns * current / (length * (r2 - r1))

    def df(u):
        q1, q2 = np.hypot(r1, u), np.hypot(r2, u)
        return np.log((r2 + q2) / (r1 + q1)) - r2 / q2 + r1 / q1

    return 0.5 * mu_0 * j * (df(z + length / 2) - df(z - length / 2))


def coil_on_axis_Bz(z, r1, r2, length, ampere_turns):
    """On-axis B_z of a uniform-current-density coil, choosing the closed form
    that matches the winding shape. Returns (values, name of the closed form)."""
    if r1 == r2 and length == 0.0:
        return loop_on_axis_Bz(z, r1, ampere_turns), "filament loop"
    if r1 == r2:
        return thin_solenoid_on_axis_Bz(z, r1, length, 1.0, ampere_turns), "thin solenoid (current sheet)"
    if length == 0.0:
        return flat_spiral_on_axis_Bz(z, r1, r2, 1.0, ampere_turns), "flat spiral"
    return thick_coil_on_axis_Bz(z, r1, r2, length, 1.0, ampere_turns), "thick coil (uniform current density)"


def helmholtz_center_B(radius, turns, current):
    """Field at the midpoint of an ideal Helmholtz pair (spacing = radius)."""
    return (4.0 / 5.0) ** 1.5 * mu_0 * turns * current / radius


def opposed_pair_center_gradient(radius, spacing, turns, current):
    """dB_z/dz at the midpoint of two coaxial loops with opposite currents.

    The loop at +spacing/2 carries +I, the one at -spacing/2 carries -I.
    """
    return 3 * mu_0 * turns * current * radius**2 * spacing / (2 * (radius**2 + spacing**2 / 4) ** 2.5)


def loop_dipole_axial_force(z, radius, current, moment):
    """Axial force [N] on a point dipole of moment `moment` [A m^2] along +z,
    on the axis of a filament loop at height z above its plane: m dB_z/dz."""
    return moment * loop_on_axis_dBz_dz(z, radius, current)


def dipole_B(points, moment):
    """Point-dipole field mu0/(4 pi r^3) [3 (m.r_hat) r_hat - m]."""
    p = np.asarray(points, dtype=float)
    m = np.asarray(moment, dtype=float)
    r = np.linalg.norm(p, axis=-1, keepdims=True)
    rh = p / r
    return mu_0 / (4 * np.pi * r**3) * (3 * np.sum(m * rh, axis=-1, keepdims=True) * rh - m)
