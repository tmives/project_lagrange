"""Closed-form spatial derivatives of a filament loop's field.

For a loop of radius a in the z = 0 plane, with

    alpha^2 = (a - rho)^2 + z^2,   beta^2 = (a + rho)^2 + z^2,   m = 4 a rho / beta^2,

the field is written with two functions that stay finite and well
conditioned on the axis, in the loop's plane and far away:

    g   = B_rho / (rho z) = 12 mu0 I a^2 S(m) / (pi beta^5)
    B_z = mu0 I a^2 E(m) / (pi beta alpha^2) - rho^2 g

where E is the complete elliptic integral of the second kind and

    S(m) = integral_0^(pi/2) sin^2 cos^2 / (1 - m sin^2)^(5/2) d(theta)
         = [(2 - m) E - 2 (1 - m) K] / (3 m^2 (1 - m))
         = (pi / 16) 2F1(5/2, 3/2; 3; m).

The closed form of S cancels like 1/m^2 toward the axis and far from the
loop (m -> 0 in both), so its power series is used there.

K and E obey a closed system of first-order differential equations, so every
derivative of the field is an algebraic combination of B_z and g:

    dB_z/dz     = -z [3 (a^2 + z^2 - rho^2) B_z + (4 a^2 + 2 z^2 - 4 rho^2) rho^2 g] / (alpha^2 beta^2)
    dB_rho/dz   = rho {[(a^2 - rho^2)^2 + (a^2 + rho^2) z^2 - 6 rho^2 z^2] g - 6 z^2 B_z} / (alpha^2 beta^2)
    dB_rho/drho = -dB_z/dz - z g                    (div B = 0)
    dB_z/drho   = dB_rho/dz                         (curl B = 0 off the wire)

No expression divides by rho or z. Everything is singular on the wire
itself (alpha = 0), where 0 is returned, as the field kernel does.

The elliptic-integral form of the loop field is in Jackson, Classical
Electrodynamics 3e §5.5; the derivative formulas were reduced from that form
and are checked in gate G12 against finite differences of the field and
against the explicit derivative expressions of Simpson et al., which the
tests implement separately.
"""

from __future__ import annotations

import numpy as np
from scipy.constants import mu_0
from scipy.special import ellipe, ellipkm1

# Below this parameter the power series of S is used. At the switch the
# closed form has lost about 1/m^2 ~ 100 rounding errors and the series,
# whose terms fall like m^n, has converged to rounding in _SERIES_TERMS terms.
_SERIES_BELOW = 0.1
_SERIES_TERMS = 18


def _series_coefficients(n_terms: int) -> np.ndarray:
    """Coefficients of 2F1(5/2, 3/2; 3; m), lowest order first."""
    c = np.empty(n_terms)
    c[0] = 1.0
    for n in range(n_terms - 1):
        c[n + 1] = c[n] * (2.5 + n) * (1.5 + n) / ((3.0 + n) * (1.0 + n))
    return c


_S_COEFFICIENTS = _series_coefficients(_SERIES_TERMS)[::-1].copy()


def elliptic_S(m: np.ndarray, kc2: np.ndarray) -> np.ndarray:
    """S(m) for 0 <= m < 1. `kc2` = 1 - m, passed in because the caller knows
    it without cancellation close to the wire."""
    m = np.asarray(m, dtype=float)
    kc2 = np.asarray(kc2, dtype=float)
    series = m < _SERIES_BELOW
    out = np.empty(m.shape)
    out[series] = np.pi / 16 * np.polyval(_S_COEFFICIENTS, m[series])
    mc, kc = m[~series], kc2[~series]
    out[~series] = ((2.0 - mc) * ellipe(mc) - 2.0 * kc * ellipkm1(kc)) / (3.0 * mc * mc * kc)
    return out


def loop_field_and_jacobian(radius: np.ndarray, rho: np.ndarray, z: np.ndarray, current: np.ndarray):
    """Field and its independent derivatives for filament loops in the z = 0 plane.

    Arguments are 1-D arrays of equal length, as for `FieldBackend.loop_B_cyl`.
    Returns (B_rho, B_z) [T] and (dB_rho/drho, dB_rho/dz, dB_z/dz) [T/m].
    """
    a = np.asarray(radius, dtype=float)
    rho = np.abs(np.asarray(rho, dtype=float))
    z = np.asarray(z, dtype=float)
    alpha2 = (a - rho) ** 2 + z**2
    beta2 = (a + rho) ** 2 + z**2
    on_wire = alpha2 == 0.0
    alpha2 = np.where(on_wire, 1.0, alpha2)
    beta = np.sqrt(beta2)

    m = 4.0 * a * rho / beta2
    kc2 = alpha2 / beta2
    scale = mu_0 * np.asarray(current, dtype=float) * a * a / (np.pi * beta)
    g = 12.0 * scale * elliptic_S(m, kc2) / (beta2 * beta2)
    rho2, z2, a2 = rho * rho, z * z, a * a
    b_z = scale * ellipe(m) / alpha2 - rho2 * g
    b_rho = rho * z * g

    q = alpha2 * beta2
    d_zz = -z * (3.0 * (a2 + z2 - rho2) * b_z + (4.0 * a2 + 2.0 * z2 - 4.0 * rho2) * rho2 * g) / q
    d_rz = rho * (((a2 - rho2) ** 2 + (a2 + rho2) * z2 - 6.0 * rho2 * z2) * g - 6.0 * z2 * b_z) / q
    d_rr = -d_zz - z * g

    if on_wire.any():
        b_rho, b_z, d_rr, d_rz, d_zz = (np.where(on_wire, 0.0, v) for v in (b_rho, b_z, d_rr, d_rz, d_zz))
    return (b_rho, b_z), (d_rr, d_rz, d_zz)


def loop_jacobian_cyl(radius: np.ndarray, rho: np.ndarray, z: np.ndarray,
                      current: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(dB_rho/drho, dB_rho/dz, dB_z/dz) [T/m]; see `FieldBackend.loop_jacobian_cyl`."""
    return loop_field_and_jacobian(radius, rho, z, current)[1]
