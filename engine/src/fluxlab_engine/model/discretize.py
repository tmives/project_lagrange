from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from fluxlab_engine.model.coil import CircularCoil


@dataclass(frozen=True)
class Discretization:
    """Quadrature of the winding cross-section with coaxial filament loops.

    The winding's total ampere-turns are spread uniformly over the
    rectangular cross-section (homogenised current density) and the area
    integral is replaced by an n_radial x n_axial tensor quadrature: each node
    is a filament loop carrying the node's share of the ampere-turns.

    rule="gauss": Gauss–Legendre nodes/weights (default; converges far faster
    than midpoint for observers outside the winding).
    rule="midpoint": equal cells, equal currents, O(h^2).
    """

    n_radial: int = 4
    n_axial: int = 4
    rule: str = "gauss"

    def __post_init__(self) -> None:
        if self.n_radial < 1 or self.n_axial < 1:
            raise ValueError("filament counts must be >= 1")
        if self.rule not in ("gauss", "midpoint"):
            raise ValueError("rule must be 'gauss' or 'midpoint'")


SINGLE_FILAMENT = Discretization(1, 1)


_ORDERS = np.array([2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256])


@dataclass(frozen=True)
class AdaptiveDiscretization:
    """Per-point, per-dimension Gauss order from the point's winding clearance.

    For an observer at clearance d from the winding, the loop kernel seen as a
    function of the source coordinate along a winding dimension of extent s is
    analytic inside a Bernstein ellipse with parameter rho >= exp(asinh(2d/s)),
    so n-point Gauss-Legendre converges like rho**(-2n). The order used is the
    smallest tabulated n with

        n >= ln(1/tolerance) / (2 asinh(2 d / s)),

    chosen independently for the radial thickness and the axial length, and
    capped at `max_order`. `tolerance` is a quadrature-convergence parameter,
    not a guaranteed bound on the field error: measured accuracy is recorded
    in the validation report. Points whose required order exceeds the cap
    (very close to the winding) are reported by `is_capped`; points inside
    the winding use `inside_order` and must be treated as invalid.
    """

    tolerance: float = 1e-6
    max_order: int = 64
    inside_order: int = 16

    def __post_init__(self) -> None:
        if not (0 < self.tolerance < 1):
            raise ValueError("tolerance must be in (0, 1)")
        if self.max_order < 2 or self.inside_order < 1:
            raise ValueError("max_order must be >= 2 and inside_order >= 1")

    def for_gradient(self) -> AdaptiveDiscretization:
        """The rule used for the gradient of B.

        The derivative of the loop kernel is one power more singular at the
        winding than the kernel, so the same accuracy needs a higher order
        at the same clearance: a hundredth of the tolerance and the next
        order cap. Validity flags stay those of this rule, so B and its
        gradient are flagged at the same points.
        """
        higher = _ORDERS[_ORDERS > self.max_order]
        cap = int(higher[0]) if len(higher) else self.max_order
        return AdaptiveDiscretization(self.tolerance / 100.0, cap, self.inside_order)

    def _required(self, clearance: np.ndarray, size: float) -> np.ndarray:
        with np.errstate(divide="ignore"):
            return 0.5 * np.log(1.0 / self.tolerance) / np.arcsinh(2.0 * clearance / size)

    def orders(self, clearance: np.ndarray, size: float) -> np.ndarray:
        """Gauss order per point along a winding dimension of extent `size`."""
        clearance = np.asarray(clearance, dtype=float)
        if size == 0.0:
            return np.ones(clearance.shape, dtype=int)
        levels = _ORDERS[_ORDERS <= self.max_order]
        idx = np.searchsorted(levels, self._required(clearance, size), side="left")
        n = levels[np.minimum(idx, len(levels) - 1)]
        return np.where(clearance > 0, n, self.inside_order)

    @property
    def capped_fraction(self) -> float:
        """Clearance, as a fraction of a winding dimension, below which the cap binds."""
        levels = _ORDERS[_ORDERS <= self.max_order]
        return float(0.5 * np.sinh(np.log(1.0 / self.tolerance) / (2 * levels[-1])))

    def is_capped(self, clearance: np.ndarray, size: float) -> np.ndarray:
        """True where the cap prevents reaching `tolerance` (reduced accuracy)."""
        clearance = np.asarray(clearance, dtype=float)
        if size == 0.0:
            return np.zeros(clearance.shape, dtype=bool)
        levels = _ORDERS[_ORDERS <= self.max_order]
        return self._required(clearance, size) > levels[-1]


@lru_cache(maxsize=256)
def _nodes(n: int, rule: str) -> tuple[np.ndarray, np.ndarray]:
    """Nodes on [-1, 1] and weights summing to 1. Shared between calls: read-only."""
    if rule == "gauss":
        x, w = np.polynomial.legendre.leggauss(n)
        w = w / 2
    else:
        x, w = (np.arange(n) + 0.5) * 2 / n - 1, np.full(n, 1.0 / n)
    x.setflags(write=False)
    w.setflags(write=False)
    return x, w


def filament_loops(coil: CircularCoil, disc: Discretization) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (radius, z_local, current) arrays for the coil's filament loops.

    Degenerate dimensions (zero thickness or zero length) collapse to one
    filament along that dimension regardless of `disc`.
    """
    nr = 1 if coil.inner_radius == coil.outer_radius else disc.n_radial
    nz = 1 if coil.length == 0.0 else disc.n_axial
    xr, wr = _nodes(nr, disc.rule)
    xz, wz = _nodes(nz, disc.rule)
    r = coil.mean_radius + xr * (coil.outer_radius - coil.inner_radius) / 2
    z = xz * coil.length / 2
    rr, zz = np.meshgrid(r, z, indexing="ij")
    w = np.outer(wr, wz)
    return rr.ravel(), zz.ravel(), coil.ampere_turns * w.ravel()
