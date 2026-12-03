"""Hold solve: the coil currents that balance a magnetic ball at one position.

For a ball position, find the command currents with

    magnetic force + weight = 0,
    |B| at the ball >= a floor,
    |current| <= a limit in every coil,

and, among those, the least total copper power sum_k R_k I_k^2
(ADR 0003, "Hold solve"). Two orientation modes:

- free (the ball's `moment_direction` is None): the ball turns with the
  field, m = |m| B/|B|, and the force |m| grad|B| is quadratic in the
  currents. A small nonlinear problem with several local solutions. Every
  solution has a mirror image, all currents reversed, with the ball turned
  over and the same force and power.
- commanded (a `moment_direction` is given): B at the ball is required to
  lie along that direction, where the ball then rests, and the force is
  linear in the currents: a convex problem with one solution.

How the free problem is searched. For a given direction of B it is the
commanded problem, which is linear algebra, so the least power over the
currents is the least over all directions of B of the commanded least
power. That is evaluated without the current limit on a few hundred
directions at once; the best few, well separated, are refined on the full
problem (SLSQP on the currents). If the best refined solution is inside
the current limit it is the answer. If not, the smallest peak current that
balances is sought from the refined solutions, and if that is inside the
limit the power is minimised within it. The search is deterministic, and
it is a search: the result is the best solution found, not a proven
minimum.

A hold is a balance point, not a stable one (Earnshaw's theorem). With
every solution come the stiffness there (the unstable direction and its
time constant), the force each ampere buys (with the ball's direction
frozen, and with the ball turning to follow the field), and the force
reserve: how much net force the limits leave in the least favourable of a
set of directions.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
from scipy import sparse
from scipy.optimize import least_squares, linprog, minimize

from fluxlab_engine.analysis.basis import BasisCache, compute_basis
from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, winding_copper
from fluxlab_engine.analysis.grids import points_key as hash_points
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, winding_clearance
from fluxlab_engine.fields.hessian import field_hessian
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization
from fluxlab_engine.model.target import DEFAULT_GRAVITY, MagneticSphere

HoldStatus = Literal["feasible", "over_current", "no_balance", "touches_winding"]
Orientation = Literal["free", "commanded"]
Search = Literal["global", "local"]

#: Defaults of ADR 0003: 5 A peak per coil, either sign (T4); 0.5 mT at the ball (T3).
DEFAULT_MAX_CURRENT = 5.0
DEFAULT_MIN_FIELD = 5e-4

#: Net force, as a fraction of the weight, below which currents count as a balance.
BALANCE_TOLERANCE = 1e-9
_SLACK = 1e-9  # relative slack on the field floor and the current limit
_RANK = 1e-9  # relative singular value below which a direction of the linear problem is dropped
_SLACK_PRICE = 1e7  # cost, in amperes of peak current, of missing the field floor by one floor in a stacked programme
_CANDIDATES = 5  # best field directions of the coarse search that the free search refines
_SEPARATION = math.cos(math.radians(25.0))  # refined directions are at least this far apart
_RESERVE_STARTS = 2  # field directions each reserve direction is searched from, besides the hold currents
_RESERVE_FTOL = 1e-10


@dataclass(frozen=True)
class HoldLimits:
    """What a hold must respect besides the force balance. SI."""

    max_current: float = DEFAULT_MAX_CURRENT  # [A] per coil, either sign: what a hold may take without end
    min_field: float = DEFAULT_MIN_FIELD  # [T] at the ball
    # [A] per coil, either sign: what a driver gives for a short time. The force reserve is
    # taken within it (ADR 0006). None: the same as `max_current`.
    peak_current: float | None = None

    def __post_init__(self) -> None:
        for label, value in (("current limit", self.max_current), ("minimum field", self.min_field)):
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{label} must be > 0")
        if self.peak_current is not None and not (
                math.isfinite(self.peak_current) and self.peak_current >= self.max_current):
            raise ValueError("the peak current must be at least the current limit of the hold")

    @property
    def reserve_current(self) -> float:
        """Current limit [A] within which the force reserve is taken."""
        return self.max_current if self.peak_current is None else self.peak_current

    def for_reserve(self) -> HoldLimits:
        """These limits with the peak current as the current limit."""
        return self if self.peak_current is None else HoldLimits(self.peak_current, self.min_field)


@dataclass(frozen=True, eq=False)
class Stiffness:
    """Second derivative of the ball's potential energy with respect to its
    position, at fixed currents, the ball staying aligned with the field:
    K = d2/dx2 of U = -|m| |B| + M g z. A positive eigenvalue restores, a
    negative one pushes the ball away. In current-free space the trace is
    never positive, so at least one eigenvalue is not positive."""

    matrix: np.ndarray  # (3, 3) [N/m]
    eigenvalues: np.ndarray  # (3,) [N/m], ascending
    eigenvectors: np.ndarray  # (3, 3), row k is the unit vector of eigenvalue k
    mass: float  # [kg]

    @property
    def trace(self) -> float:
        return float(np.trace(self.matrix))

    @property
    def n_unstable(self) -> int:
        scale = float(np.abs(self.eigenvalues).max())
        return int((self.eigenvalues < -1e-9 * scale).sum()) if scale > 0 else 0

    @property
    def unstable_direction(self) -> np.ndarray | None:
        """Unit vector along which the ball falls away fastest (its sign is arbitrary), or None."""
        return self.eigenvectors[0] if self.n_unstable else None

    @property
    def time_constant(self) -> float:
        """Fall-away time constant sqrt(M / |most negative eigenvalue|) [s]; inf if nothing is unstable."""
        return math.sqrt(self.mass / -float(self.eigenvalues[0])) if self.n_unstable else math.inf


def ball_stiffness(B, gradient, hessian, moment: float, mass: float) -> Stiffness:
    """Stiffness of a ball that stays aligned with the field, from B [T], its
    gradient [T/m] (entry [i, j] = dB_i/dx_j) and its second derivatives
    [T/m^2] (entry [i, j, l] = d2B_i/dx_j dx_l) at the ball.

    d|B|/dx_j = u_i G_ij with u = B/|B|, and
    d2|B|/dx_j dx_l = (G_ij G_il - (u_i G_ij)(u_k G_kl)) / |B| + u_i H_ijl.
    """
    b = np.asarray(B, dtype=float).reshape(3)
    g = np.asarray(gradient, dtype=float).reshape(3, 3)
    h = np.asarray(hessian, dtype=float).reshape(3, 3, 3)
    magnitude = float(np.linalg.norm(b))
    if not magnitude > 0:
        raise ValueError("the stiffness of a ball that follows the field is undefined at a field null")
    u = b / magnitude
    slope = u @ g
    second = (g.T @ g - np.outer(slope, slope)) / magnitude + np.einsum("i,ijl->jl", u, h)
    k = -moment * 0.5 * (second + second.T)
    values, vectors = np.linalg.eigh(k)
    return Stiffness(k, values, vectors.T.copy(), mass)


@dataclass(frozen=True, eq=False)
class Authority:
    """Net force per ampere of command current in each coil, at the solved
    currents. Columns follow the coil list; disabled coils have zero columns.

    `direct` holds the ball's direction where it is: what the coils do faster
    than the ball can turn. `turning` lets the ball follow the field as the
    current changes, which adds the force that comes from tilting B.
    """

    direct: np.ndarray  # (3, n_coils) [N/A]
    turning: np.ndarray  # (3, n_coils) [N/A]

    @staticmethod
    def _principal(matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        u, s, _ = np.linalg.svd(matrix, full_matrices=True)
        values = np.zeros(3)
        values[:len(s)] = s
        return values, u.T.copy()

    @property
    def direct_principal(self) -> tuple[np.ndarray, np.ndarray]:
        """Singular values [N/A], largest first, and their force directions (rows):
        the force a unit change of the current vector makes along each."""
        return self._principal(self.direct)

    @property
    def turning_principal(self) -> tuple[np.ndarray, np.ndarray]:
        return self._principal(self.turning)


@dataclass(frozen=True, eq=False)
class Reserve:
    """Largest net force the limits allow along each of a set of directions.
    The reserve is the smallest of them.

    `forces` is in the solve's orientation mode: a free ball turns with the
    field, so force made by tilting B counts (for a free ball the figures are
    the best found, a lower bound); a commanded ball keeps B along its
    direction. `frozen` holds the ball's direction where the hold left it and
    asks only for currents within the limit: what is there before the ball
    has turned.
    """

    directions: np.ndarray  # (m, 3) unit vectors
    forces: np.ndarray  # (m,) [N]
    frozen: np.ndarray  # (m,) [N]

    @property
    def force(self) -> float:
        return float(self.forces.min())

    @property
    def direction(self) -> np.ndarray:
        """The direction with the least force available."""
        return self.directions[int(np.argmin(self.forces))]

    @property
    def frozen_force(self) -> float:
        return float(self.frozen.min())

    @property
    def frozen_direction(self) -> np.ndarray:
        return self.directions[int(np.argmin(self.frozen))]


@dataclass(frozen=True, eq=False)
class HoldResult:
    """Outcome of a hold solve. Per-coil arrays follow the coil list.

    `status`:

    - "feasible": the currents balance the ball within the current limit and
      above the field floor.
    - "over_current": currents that balance exist, but none found is within
      the current limit. `currents` are the least-power ones ignoring the
      limit, and `least_peak_current` is the smallest peak current found.
    - "no_balance": no currents were found that balance the ball with the
      field floor met (too few coils, or none that can lift here).
    - "touches_winding": the ball would touch a winding there; nothing is solved.

    Without a solution the per-coil figures and the fields below are NaN or None.
    """

    status: HoldStatus
    orientation: Orientation
    position: np.ndarray  # (3,) [m]
    limits: HoldLimits
    weight: np.ndarray  # (3,) [N]
    contributing: tuple[int, ...]  # indices into the coil list that the solve used
    currents: np.ndarray  # (n_coils,) [A] command currents; 0 for coils not used
    resistance: np.ndarray  # (n_coils,) [ohm]; NaN for coils not used
    power: np.ndarray  # (n_coils,) [W]
    current_density: np.ndarray  # (n_coils,) [A/m^2] in the copper, signed like the current
    limit_active: bool  # feasible only with at least one coil at the current limit
    least_peak_current: float | None  # [A], set when status is "over_current" and a value was found
    B: np.ndarray  # (3,) [T] at the ball
    moment: np.ndarray  # (3,) [A m^2]
    net_force: np.ndarray  # (3,) [N] magnetic force plus weight at `currents`
    reduced_accuracy: bool  # the ball's centre is too close to the copper for the accuracy target
    stiffness: Stiffness | None = None
    authority: Authority | None = None
    reserve: Reserve | None = None
    candidates: int = field(default=0)  # starting points refined by the free search

    @property
    def solved(self) -> bool:
        """True if `currents` balance the ball (whether or not within the current limit)."""
        return self.status in ("feasible", "over_current")

    @property
    def total_power(self) -> float:
        return float(self.power.sum())

    @property
    def max_current(self) -> float:
        """Largest |current| of the coils used [A]."""
        used = self.currents[list(self.contributing)]
        return float(np.abs(used).max()) if len(used) else 0.0

    @property
    def over_limit(self) -> np.ndarray:
        """(n_coils,) bool: the coil's current exceeds the limit."""
        return np.abs(self.currents) > self.limits.max_current * (1 + _SLACK)

    @property
    def net_force_ratio(self) -> float:
        """|net force| / weight."""
        return float(np.linalg.norm(self.net_force) / np.linalg.norm(self.weight))

    def drive(self, coils: Sequence[CircularCoil]) -> tuple[CircularCoil, ...]:
        """`coils` with the solved command currents; coils the solve did not use are returned as they are."""
        if not self.solved:
            raise ValueError(f"no currents to apply: the hold solve ended with status {self.status!r}")
        used = set(self.contributing)
        return tuple(c.with_drive(current=float(self.currents[k])) if k in used else c for k, c in enumerate(coils))


def reserve_directions(count: int = 26) -> np.ndarray:
    """Unit vectors along which the force reserve is evaluated: the 6 axis
    directions (+X, -X, +Y, -Y, +Z, -Z), then for 26 the 12 edge diagonals,
    then for 14 and 26 the 8 corner diagonals."""
    if count not in (6, 14, 26):
        raise ValueError("the reserve is evaluated on 6, 14 or 26 directions")
    signs = (1.0, -1.0)
    out = [tuple(s * e for e in axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1)) for s in signs]
    if count == 26:
        out += [(x, y, 0.0) for x in signs for y in signs]
        out += [(x, 0.0, z) for x in signs for z in signs]
        out += [(0.0, y, z) for y in signs for z in signs]
    if count >= 14:
        out += [(x, y, z) for x in signs for y in signs for z in signs]
    d = np.array(out, dtype=float)
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def _fibonacci_hemisphere(count: int) -> np.ndarray:
    k = np.arange(count) + 0.5
    z = k / count
    phi = k * math.pi * (3.0 - math.sqrt(5.0))
    s = np.sqrt(1.0 - z * z)
    return np.column_stack([s * np.cos(phi), s * np.sin(phi), z])


_SEARCH_DIRECTIONS = np.vstack([np.eye(3), _fibonacci_hemisphere(253)])
#: Field directions the free search always refines as well: up, and four tilted 60 degrees from it.
_SPREAD_DIRECTIONS = np.array([[0.0, 0.0, 1.0]] + [
    [math.sin(math.pi / 3) * math.cos(0.3 + k * math.pi / 2), math.sin(math.pi / 3) * math.sin(0.3 + k * math.pi / 2),
     math.cos(math.pi / 3)] for k in range(4)])


def _perpendicular(u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Two unit vectors that complete each row of `u` (n, 3) to a right-handed frame."""
    helper = np.where((np.abs(u[:, 0]) < 0.9)[:, None], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0])
    e1 = np.cross(u, helper)
    e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
    return e1, np.cross(u, e1)


class _Model:
    """What one ampere in each used coil does at the ball, and the scaled
    problem the solvers work on: forces in units of the weight, fields in
    units of the floor, power in units of the mean resistance times 1 A^2."""

    def __init__(self, b: np.ndarray, g: np.ndarray, resistance: np.ndarray, moment: float,
                 weight: np.ndarray, limits: HoldLimits) -> None:
        self.b = b  # (n, 3) [T/A]
        self.g = g  # (n, 3, 3) [T/m/A]
        self.r = resistance  # (n,) [ohm]
        self.n = len(b)
        self.moment = moment
        self.weight = weight
        self.w = float(np.linalg.norm(weight))
        self.bmin = limits.min_field
        self.imax = limits.max_current
        self.scale = np.sqrt(resistance / resistance.mean()) if self.n else np.zeros(0)
        self.target = -weight / self.w

    # Field and force.

    def field(self, i: np.ndarray) -> np.ndarray:
        return i @ self.b

    def gradient(self, i: np.ndarray) -> np.ndarray:
        return np.einsum("k,kij->ij", i, self.g)

    def _unit(self, i: np.ndarray) -> tuple[np.ndarray, float]:
        b = self.field(i)
        magnitude = float(np.linalg.norm(b))
        # At a null the direction is undefined; any unit vector keeps the solver's arithmetic finite.
        return (b / magnitude, magnitude) if magnitude > 1e-300 else (np.array([0.0, 0.0, 1.0]), 1e-300)

    def free_force(self, i: np.ndarray) -> np.ndarray:
        """Magnetic force [N] on a ball that follows the field."""
        u, _ = self._unit(i)
        return self.moment * (u @ self.gradient(i))

    def free_force_jacobian(self, i: np.ndarray) -> np.ndarray:
        """(3, n) [N/A]: derivative of `free_force` with respect to the currents."""
        u, magnitude = self._unit(i)
        turned = (self.b - np.outer(self.b @ u, u)) / magnitude  # (n, 3): change of u per ampere
        return self.moment * (np.einsum("i,kij->jk", u, self.g) + (turned @ self.gradient(i)).T)

    def fixed_force_matrix(self, direction: np.ndarray) -> np.ndarray:
        """(3, n) [N/A]: force per ampere on a ball held along `direction`."""
        return self.moment * np.einsum("i,kij->jk", direction, self.g)

    # The scaled free problem.

    def cost(self, i: np.ndarray) -> float:
        return float(np.sum((self.scale * i) ** 2))

    def cost_gradient(self, i: np.ndarray) -> np.ndarray:
        return 2.0 * self.scale**2 * i

    def balance(self, i: np.ndarray) -> np.ndarray:
        """Net force in units of the weight."""
        return (self.free_force(i) + self.weight) / self.w

    def balance_jacobian(self, i: np.ndarray) -> np.ndarray:
        return self.free_force_jacobian(i) / self.w

    def floor(self, i: np.ndarray) -> float:
        """|B| / floor - 1: not negative when the field floor is met."""
        return float(np.linalg.norm(self.field(i))) / self.bmin - 1.0

    def floor_gradient(self, i: np.ndarray) -> np.ndarray:
        u, _ = self._unit(i)
        return (self.b @ u) / self.bmin

    def balances(self, i: np.ndarray, bound: float | None = None) -> bool:
        if not np.all(np.isfinite(i)):
            return False
        if np.abs(self.balance(i)).max() > BALANCE_TOLERANCE or self.floor(i) < -_SLACK:
            return False
        return bound is None or float(np.abs(i).max()) <= bound * (1 + _SLACK)

    # The linear problem for a given direction of B.

    def linear(self, directions: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """For each direction u (d, 3): A (d, 5, n) and rhs (5,) with A I = rhs
        meaning "B is along +-u and the ball, held along u, is balanced", and
        c (d, n) with c I = u.B / floor."""
        e1, e2 = _perpendicular(directions)
        a = np.empty((len(directions), 5, self.n))
        a[:, 0, :] = e1 @ self.b.T / self.bmin
        a[:, 1, :] = e2 @ self.b.T / self.bmin
        a[:, 2:, :] = self.moment * np.einsum("di,kij->djk", directions, self.g) / self.w
        rhs = np.concatenate([[0.0, 0.0], self.target])
        return a, rhs, directions @ self.b.T / self.bmin


def _least_power_linear(model: _Model, a: np.ndarray, rhs: np.ndarray,
                        c: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Least-power currents of the linear problem, without the current limit, for a stack of directions.

    Returns the currents (d, n), their residual (d,) in the scaled units (0 for
    an exact solution) and their power in the scaled units (d,).
    """
    scaled = a / model.scale
    currents = np.einsum("dnk,k->dn", np.linalg.pinv(scaled, _RANK), rhs) / model.scale
    along = np.einsum("dn,dn->d", c, currents)
    low = along < 1.0
    if low.any():
        # The field floor binds: it joins the equations.
        with_floor = np.concatenate([scaled[low], (c[low] / model.scale)[:, None, :]], axis=1)
        currents[low] = np.einsum("dnk,k->dn", np.linalg.pinv(with_floor, _RANK), np.append(rhs, 1.0)) / model.scale
        along = np.einsum("dn,dn->d", c, currents)
    residual = np.abs(np.einsum("dkn,dn->dk", a, currents) - rhs).max(axis=1)
    residual = np.maximum(residual, np.maximum(1.0 - along, 0.0))
    return currents, residual, np.sum((model.scale * currents) ** 2, axis=1)


def _free_candidates(model: _Model) -> list[np.ndarray]:
    """Starting currents for the free search: the least-power currents of the
    linear problem for the best few directions of B on the coarse search,
    well separated, and for a fixed spread of directions.

    The least power as a function of B's direction has narrow valleys that
    the coarse search can miss, and its ranking then points at the wrong
    one; the fixed spread is there for that case. Refinement works on the
    currents, where the problem is much better behaved.
    """
    directions = _SEARCH_DIRECTIONS
    own = model.b / np.maximum(np.linalg.norm(model.b, axis=1, keepdims=True), 1e-300)
    directions = np.vstack([directions, own[np.all(np.isfinite(own), axis=1) & (np.abs(own).sum(axis=1) > 0)]])
    a, rhs, c = model.linear(directions)
    currents, residual, power = _least_power_linear(model, a, rhs, c)
    usable = np.all(np.isfinite(currents), axis=1)
    exact = usable & (residual < 1e-7)

    chosen: list[int] = []

    def take(order: np.ndarray) -> None:
        for k in order:
            if len(chosen) >= _CANDIDATES:
                return
            if all(abs(float(directions[k] @ directions[j])) < _SEPARATION for j in chosen):
                chosen.append(int(k))

    exact_index = np.flatnonzero(exact)
    take(exact_index[np.argsort(power[exact_index], kind="stable")])
    rest = np.flatnonzero(usable & ~exact)
    take(rest[np.argsort(residual[rest], kind="stable")])
    starts = [currents[k] for k in chosen]

    a, rhs, c = model.linear(_SPREAD_DIRECTIONS)
    spread, _, _ = _least_power_linear(model, a, rhs, c)
    starts.extend(x for x in spread if np.all(np.isfinite(x)))
    return starts


def _least_peak_linear(model: _Model, a: np.ndarray, rhs: np.ndarray, c: np.ndarray) -> np.ndarray | None:
    """Currents of the linear problem for one direction of B (a (5, n), c (n,))
    with the smallest peak: a linear programme in (currents, peak). None if
    the direction has no balance with the field floor kept."""
    n = model.n
    eye = np.eye(n)
    ones = np.ones((n, 1))
    result = linprog(
        np.append(np.zeros(n), 1.0),
        A_ub=np.vstack([np.append(-c, 0.0), np.hstack([eye, -ones]), np.hstack([-eye, -ones])]),
        b_ub=np.concatenate([[-1.0], np.zeros(2 * n)]),
        A_eq=np.hstack([a, np.zeros((5, 1))]), b_eq=rhs,
        bounds=[(None, None)] * n + [(0, None)], method="highs")
    return result.x[:n] if result.success else None


def _least_peak_linear_stack(model: _Model, a: np.ndarray, rhs: np.ndarray, c: np.ndarray) -> np.ndarray:
    """`_least_peak_linear` for a stack of directions (a (d, 5, n), c (d, n)):
    (d, n) currents, NaN where a direction has no balance with the floor kept.

    The directions are independent, so they are solved as one sparse linear
    programme whose cost is the sum of their peaks, which is several times
    faster than one programme each. Every direction gets a slack on its field
    floor at a prohibitive price, so that one direction without a solution
    does not make the whole programme infeasible; a slack that is used marks
    that direction as having none.
    """
    d, _, n = a.shape
    out = np.full((d, n), np.nan)
    if d == 0:
        return out
    width = n + 2  # currents, peak, slack on the floor
    block = np.zeros((2 * n + 1, width))
    block[1:n + 1, :n], block[n + 1:, :n] = np.eye(n), -np.eye(n)
    block[1:, n] = -1.0
    block[0, n + 1] = -1.0
    upper, equal = [], []
    for k in range(d):
        rows = block.copy()
        rows[0, :n] = -c[k]
        upper.append(sparse.csr_matrix(rows))
        equal.append(sparse.csr_matrix(np.hstack([a[k], np.zeros((5, 2))])))
    result = linprog(
        np.tile(np.concatenate([np.zeros(n), [1.0, _SLACK_PRICE]]), d),
        A_ub=sparse.block_diag(upper, format="csr"), b_ub=np.tile(np.concatenate([[-1.0], np.zeros(2 * n)]), d),
        A_eq=sparse.block_diag(equal, format="csr"), b_eq=np.tile(rhs, d),
        bounds=([(None, None)] * n + [(0, None), (0, None)]) * d, method="highs")
    if result.success:
        x = result.x.reshape(d, width)
        kept = x[:, n + 1] <= _SLACK
        out[kept] = x[kept, :n]
        return out
    for k in range(d):
        single = _least_peak_linear(model, a[k], rhs, c[k])
        if single is not None:
            out[k] = single
    return out


def _least_peak_candidates(model: _Model) -> list[np.ndarray]:
    """Starting currents for the least-peak search: the least-peak currents of
    the linear problem for the best few directions of B on the coarse search,
    well separated. The least-power solutions alone are poor starts for it:
    the least peak often lies on another branch."""
    directions = _SEARCH_DIRECTIONS
    a, rhs, c = model.linear(directions)
    currents, residual, _ = _least_power_linear(model, a, rhs, c)
    # A direction whose equations have no solution has none within any limit.
    exact = np.flatnonzero(np.all(np.isfinite(currents), axis=1) & (residual < 1e-7))
    lowest = _least_peak_linear_stack(model, a[exact], rhs, c[exact])
    solved = np.flatnonzero(np.all(np.isfinite(lowest), axis=1))
    peak = np.abs(lowest[solved]).max(axis=1)
    chosen: list[int] = []
    for j in solved[np.argsort(peak, kind="stable")]:
        if len(chosen) >= _CANDIDATES:
            break
        if all(abs(float(directions[exact[j]] @ directions[exact[k]])) < _SEPARATION for k in chosen):
            chosen.append(int(j))
    return [lowest[j] for j in chosen]


def _distinct(solutions: list[np.ndarray]) -> list[np.ndarray]:
    """Drop repeats and mirror images (all currents reversed) from a list of solutions."""
    out: list[np.ndarray] = []
    for x in solutions:
        scale = float(np.abs(x).max())
        if not any(min(float(np.abs(x - y).max()), float(np.abs(x + y).max())) < 1e-6 * scale for y in out):
            out.append(x)
    return out


def _refine_free(model: _Model, i: np.ndarray, bound: float | None) -> np.ndarray:
    """A few Newton steps onto the force balance, moving only coils that are
    not at the current limit and staying on the field floor if it binds."""
    x = i.copy()
    for _ in range(6):
        residual = model.balance(x)
        if np.abs(residual).max() < 1e-13:
            break
        rows, rhs = [model.balance_jacobian(x)], [-residual]
        floor = model.floor(x)
        if floor < _SLACK:
            rows.append(model.floor_gradient(x)[None, :])
            rhs.append(np.array([-floor]))
        free = np.ones(model.n, dtype=bool) if bound is None else np.abs(x) < bound * (1 - 1e-12)
        if not free.any():
            break
        step, *_ = np.linalg.lstsq(np.vstack(rows)[:, free] / model.scale[free], np.concatenate(rhs), rcond=1e-12)
        x[free] += step / model.scale[free]
        if bound is not None:
            x = np.clip(x, -bound, bound)
    return x


def _slsqp(fun, x0, jac, constraints, bounds=None, ftol: float = 1e-13):
    x = np.asarray(x0, dtype=float)
    for _ in range(2):
        result = minimize(fun, x, jac=jac, constraints=constraints, bounds=bounds, method="SLSQP",
                          options={"maxiter": 300, "ftol": ftol})
        x = result.x if np.all(np.isfinite(result.x)) else x
        if result.status == 0:
            break
    return x


def _polish_free(model: _Model, start: np.ndarray, bound: float | None) -> tuple[np.ndarray, bool]:
    """Least power from `start` on the free problem, optionally within the current limit."""
    constraints = [
        {"type": "eq", "fun": model.balance, "jac": model.balance_jacobian},
        {"type": "ineq", "fun": model.floor, "jac": model.floor_gradient},
    ]
    bounds = None if bound is None else [(-bound, bound)] * model.n
    x0 = start if bound is None else np.clip(start, -bound, bound)
    x = _refine_free(model, _slsqp(model.cost, x0, model.cost_gradient, constraints, bounds), bound)
    return x, model.balances(x, bound)


def _least_peak_free(model: _Model, start: np.ndarray) -> tuple[np.ndarray, bool]:
    """Smallest peak current that balances, from `start` (which balances)."""
    n = model.n
    last = np.zeros(n + 1)
    last[n] = 1.0
    stack = np.hstack([np.vstack([-np.eye(n), np.eye(n)]), np.ones((2 * n, 1))])
    constraints = [
        {"type": "eq", "fun": lambda x: model.balance(x[:n]),
         "jac": lambda x: np.hstack([model.balance_jacobian(x[:n]), np.zeros((3, 1))])},
        {"type": "ineq", "fun": lambda x: model.floor(x[:n]),
         "jac": lambda x: np.append(model.floor_gradient(x[:n]), 0.0)},
        {"type": "ineq", "fun": lambda x: stack @ x, "jac": lambda x: stack},
    ]
    x0 = np.append(start, np.abs(start).max())
    x = _slsqp(lambda x: x[n], x0, lambda x: last, constraints)
    i = _refine_free(model, x[:n], None)
    return i, model.balances(i)


def _isolated_free(model: _Model, starts: list[np.ndarray]) -> list[tuple[np.ndarray, bool]]:
    """With one or two coils the force balance has fewer unknowns than
    equations: it holds, if at all, at isolated currents. Find them as roots."""
    out = []
    for start in starts:
        if not np.linalg.norm(model.field(start)) > 0:
            continue
        root = least_squares(model.balance, start, jac=model.balance_jacobian,  # pyright: ignore[reportArgumentType]
                             xtol=1e-15, ftol=1e-15, gtol=1e-15)
        out.append((root.x, model.balances(root.x)))
    return out


def _solve_free(model: _Model, near: np.ndarray | None,
                search: Search) -> tuple[HoldStatus, np.ndarray | None, bool, float | None, int]:
    starts: list[np.ndarray] = []
    if near is not None and np.all(np.isfinite(near)) and float(np.linalg.norm(model.field(near))) > 0:
        starts.append(near)
    if search == "global" or not starts:
        starts.extend(_free_candidates(model))
    if model.n < 3:
        refined = _isolated_free(model, starts)
    else:
        refined = [_polish_free(model, start, None) for start in starts]
    good = _distinct([x for x, ok in refined if ok])
    if not good:
        return "no_balance", None, False, None, len(starts)
    limit = model.imax * (1 + _SLACK)
    best = _closest_of_the_best(model, good, near)
    if float(np.abs(best).max()) <= limit:
        return "feasible", best, False, None, len(starts)
    if model.n < 3:
        inside = [x for x in good if float(np.abs(x).max()) <= limit]
        if inside:
            return "feasible", _closest_of_the_best(model, inside, near), False, None, len(starts)
        return "over_current", best, False, min(float(np.abs(x).max()) for x in good), len(starts)

    # The least-power currents exceed the limit. Is there a balance within it?
    least_peak = float(np.abs(best).max())
    limited = [x for x in good if float(np.abs(x).max()) <= limit]
    for x in sorted(good + _least_peak_candidates(model), key=lambda x: float(np.abs(x).max())):
        lowest, ok = (x, True) if float(np.abs(x).max()) <= limit else _least_peak_free(model, x)
        if not ok:
            continue
        peak = float(np.abs(lowest).max())
        least_peak = min(least_peak, peak)
        if peak <= limit:
            inside, ok = _polish_free(model, lowest, model.imax)
            limited.append(inside if ok else np.clip(lowest, -model.imax, model.imax))
    if limited:
        chosen = _closest_of_the_best(model, _distinct(limited), near)
        at_limit = float(np.abs(chosen).max()) >= model.imax * (1 - 1e-6)
        return "feasible", chosen, at_limit, None, len(starts)
    return "over_current", best, False, least_peak, len(starts)


#: Cosine between a solution and `near` below which the two mirror solutions count as equally close.
_MIRROR_TIE = 1e-6


def _closest_of_the_best(model: _Model, solutions: list[np.ndarray], near: np.ndarray | None) -> np.ndarray:
    """The least-power solution; among solutions of equal power, the one closest to `near`."""
    costs = np.array([model.cost(x) for x in solutions])
    best = [x for x, cost in zip(solutions, costs, strict=True) if cost <= costs.min() * (1 + 1e-7)]
    if near is None or len(best) == 1:
        return best[0]
    return min(best, key=lambda x: min(float(np.linalg.norm(x - near)), float(np.linalg.norm(x + near))))


def _mirror(model: _Model, i: np.ndarray, near: np.ndarray | None) -> np.ndarray:
    """Pick one of the two mirror solutions of a free ball: the one closer to
    `near`, or else the one with the north pole up (then toward +X, then +Y).

    `near` decides only if it leans to one side by more than rounding. Equal
    currents in every coil of the cube are exactly as far from both solutions
    at its centre, and the choice must not depend on the last bit there."""
    if near is not None and np.all(np.isfinite(near)):
        along = float(i @ near)
        if abs(along) > _MIRROR_TIE * float(np.linalg.norm(i) * np.linalg.norm(near)):
            return i if along > 0 else -i
    b = model.field(i)
    for component in (b[2], b[0], b[1]):
        if abs(component) > 1e-9 * float(np.linalg.norm(b)):
            return i if component > 0 else -i
    return i


def _solve_commanded(model: _Model, direction: np.ndarray) -> tuple[HoldStatus, np.ndarray | None, bool, float | None]:
    a, rhs, c = model.linear(direction[None, :])
    a, c = a[0], c[0]
    currents, residual, _ = _least_power_linear(model, a[None], rhs, c[None])
    least = currents[0]
    if not (np.all(np.isfinite(least)) and residual[0] < 1e-8):
        return "no_balance", None, False, None
    if float(np.abs(least).max()) <= model.imax * (1 + _SLACK):
        return "feasible", least, False, None

    # Smallest peak current of any balance.
    lowest = _least_peak_linear(model, a, rhs, c)
    if lowest is None:
        return "over_current", least, False, float(np.abs(least).max())
    if float(np.abs(lowest).max()) > model.imax * (1 + _SLACK):
        return "over_current", least, False, float(np.abs(lowest).max())
    return "feasible", _least_power_in_box(model, a, rhs, c, lowest), True, None


def _least_power_in_box(model: _Model, a: np.ndarray, rhs: np.ndarray, c: np.ndarray,
                        start: np.ndarray) -> np.ndarray:
    """Least power of the linear problem within the current limit, from a
    point `start` that satisfies it: a convex problem, solved in the null
    space of the equations."""
    particular = np.linalg.pinv(a, _RANK) @ rhs
    _, s, vt = np.linalg.svd(a)
    rank = int((s > _RANK * s[0]).sum()) if len(s) and s[0] > 0 else 0
    null = vt[rank:].T  # (n, d)
    if null.shape[1] == 0:
        return start
    weight = model.scale**2

    def currents(z):
        return particular + null @ z

    stack = np.vstack([c @ null, -null, null])
    offset = np.concatenate([[c @ particular - 1.0], model.imax - particular, model.imax + particular])
    constraints = [{"type": "ineq", "fun": lambda z: stack @ z + offset, "jac": lambda z: stack}]
    z = _slsqp(lambda z: float(weight @ currents(z) ** 2), null.T @ (start - particular),
               lambda z: 2.0 * null.T @ (weight * currents(z)), constraints)
    out = currents(z)
    inside = float(c @ out) >= 1.0 - _SLACK and float(np.abs(out).max()) <= model.imax * (1 + _SLACK)
    return np.clip(out, -model.imax, model.imax) if inside else start


def _best_in_plane(i0: np.ndarray, i1: np.ndarray, i2: np.ndarray, c: np.ndarray,
                   limit: float) -> tuple[np.ndarray, np.ndarray]:
    """Largest t >= 0 with |i0 + t i1 + s i2| <= limit in every coil and
    c.(i0 + t i1 + s i2) >= 1, over t and s, for a stack of problems.

    i0, i1, i2 and c are (u, n). Returns t (u,), -inf where there is none, and
    the currents there (u, n). A two-variable linear programme has its
    optimum at a corner, where two of the conditions meet; all pairs are tried.
    """
    n = i0.shape[1]
    # Rows: a t + b s <= r.
    a = np.concatenate([i1, -i1, -(c * i1).sum(axis=1, keepdims=True), -np.ones((len(i0), 1))], axis=1)
    b = np.concatenate([i2, -i2, -(c * i2).sum(axis=1, keepdims=True), np.zeros((len(i0), 1))], axis=1)
    r = np.concatenate([limit - i0, limit + i0, (c * i0).sum(axis=1, keepdims=True) - 1.0,
                        np.zeros((len(i0), 1))], axis=1)
    first, second = np.triu_indices(2 * n + 2, 1)
    determinant = a[:, first] * b[:, second] - a[:, second] * b[:, first]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (r[:, first] * b[:, second] - r[:, second] * b[:, first]) / determinant
        s = (a[:, first] * r[:, second] - a[:, second] * r[:, first]) / determinant
        scale = np.abs(r).max(axis=1)[:, None, None] + limit
        met = np.all(a[:, None, :] * t[:, :, None] + b[:, None, :] * s[:, :, None] <= r[:, None, :] + 1e-9 * scale,
                     axis=2)
    t = np.where(met & np.isfinite(t) & np.isfinite(s), t, -np.inf)
    pick = np.argmax(t, axis=1)
    rows = np.arange(len(i0))
    best = t[rows, pick]
    found = np.isfinite(best)
    t_best = np.where(found, best, 0.0)[:, None]
    s_best = np.where(found, s[rows, pick], 0.0)[:, None]
    return best, i0 + t_best * i1 + s_best * i2


def _reserve_starts(model: _Model, directions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each reserve direction, currents (m, n) and the net force they give
    along it in units of the weight (m,), from the search directions of B.

    For a given direction of B, the currents that give a net force t along a
    reserve direction are linear in t: the least-power currents, plus any
    currents that change neither B's direction nor the force. With six coils
    there is one such pattern and the largest t within the limits is a
    two-variable linear programme, solved exactly; with more coils each
    pattern is tried on its own. The best over the search directions is a
    lower bound on the reserve and a starting point for `_reserve_free`.
    Entries are -inf where no search direction offers any.
    """
    a, rhs, c = model.linear(_SEARCH_DIRECTIONS)
    scaled = a / model.scale
    inverse = np.linalg.pinv(scaled, _RANK)  # (u, n, 5)
    i0 = np.einsum("unk,k->un", inverse, rhs) / model.scale
    exact = np.abs(np.einsum("ukn,un->uk", a, i0) - rhs).max(axis=1) < 1e-7
    if model.n > 5:
        _, _, vt = np.linalg.svd(scaled)
        spare = vt[:, 5:, :] / model.scale  # (u, n - 5, n): currents that leave the five equations alone
    else:
        spare = np.zeros((len(a), 1, model.n))
    best_t = np.full((len(directions), _RESERVE_STARTS), -np.inf)
    best_i = np.zeros((len(directions), _RESERVE_STARTS, model.n))
    for j, direction in enumerate(directions):
        i1 = np.einsum("unk,k->un", inverse[:, :, 2:], direction) / model.scale
        usable = exact & (np.abs(np.einsum("ukn,un->uk", a[:, 2:, :], i1) - direction).max(axis=1) < 1e-7)
        t = np.full(len(a), -np.inf)
        currents = np.zeros((len(a), model.n))
        for q in range(spare.shape[1]):
            t_q, currents_q = _best_in_plane(i0, i1, spare[:, q, :], c, model.imax)
            better = usable & (t_q > t)
            t = np.where(better, t_q, t)
            currents[better] = currents_q[better]
        chosen: list[int] = []
        for k in np.argsort(-t, kind="stable"):
            if len(chosen) >= _RESERVE_STARTS or not np.isfinite(t[k]):
                break
            if all(abs(float(_SEARCH_DIRECTIONS[k] @ _SEARCH_DIRECTIONS[i])) < _SEPARATION for i in chosen):
                best_t[j, len(chosen)], best_i[j, len(chosen)] = t[k], currents[k]
                chosen.append(int(k))
    return best_i, best_t


def _reserve_free(model: _Model, hold: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """Largest net force [N] found along each direction, the ball following the field.

    Each direction is searched from the hold currents and from the best
    currents of `_reserve_starts`; the larger result counts. A lower bound.
    """
    n = model.n
    out = np.zeros(len(directions))
    if n < 2:
        return out
    objective = np.zeros(n + 1)
    objective[n] = -1.0
    bounds = [(-model.imax, model.imax)] * n + [(0.0, None)]
    floor = {"type": "ineq", "fun": lambda x: model.floor(x[:n]),
             "jac": lambda x: np.append(model.floor_gradient(x[:n]), 0.0)}
    grid_i, grid_t = _reserve_starts(model, directions)
    for j, direction in enumerate(directions):
        column = -direction[:, None]
        along = {"type": "eq", "fun": lambda x, d=direction: model.balance(x[:n]) - x[n] * d,
                 "jac": lambda x, col=column: np.hstack([model.balance_jacobian(x[:n]), col])}
        starts = [np.append(np.clip(hold, -model.imax, model.imax), 0.0)]
        starts.extend(np.append(np.clip(i, -model.imax, model.imax), t)
                      for i, t in zip(grid_i[j], grid_t[j], strict=True) if np.isfinite(t))
        for x0 in starts:
            x = _slsqp(lambda x: -x[n], x0, lambda x: objective, [along, floor], bounds, ftol=_RESERVE_FTOL)
            ok = (np.abs(along["fun"](x)).max() < 1e-7 and model.floor(x[:n]) > -1e-7
                  and float(np.abs(x[:n]).max()) <= model.imax * (1 + 1e-7))
            if ok:
                out[j] = max(out[j], float(x[n]) * model.w)
    return out


def _reserve_commanded(model: _Model, direction: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """Largest net force [N] along each direction with B kept along the commanded direction: linear programmes."""
    n = model.n
    a, rhs, c = model.linear(direction[None, :])
    a, c = a[0], c[0]
    out = np.zeros(len(directions))
    cost = np.append(np.zeros(n), -1.0)
    bounds = [(-model.imax, model.imax)] * n + [(0.0, None)]
    for j, along in enumerate(directions):
        # Net force / weight = t along: the force rows gain -t along.
        column = np.concatenate([[0.0, 0.0], -along])[:, None]
        result = linprog(cost, A_ub=np.append(-c, 0.0)[None, :], b_ub=[-1.0], A_eq=np.hstack([a, column]), b_eq=rhs,
                         bounds=bounds, method="highs")
        out[j] = max(float(result.x[n]) * model.w, 0.0) + 0.0 if result.success else 0.0
    return out


def _reserve_frozen(model: _Model, direction: np.ndarray, directions: np.ndarray) -> np.ndarray:
    """Largest net force [N] along each direction with the ball's direction
    frozen along `direction` and currents within the limit: linear programmes."""
    n = model.n
    force = model.fixed_force_matrix(direction) / model.w
    out = np.zeros(len(directions))
    cost = np.append(np.zeros(n), -1.0)
    bounds = [(-model.imax, model.imax)] * n + [(0.0, None)]
    for j, along in enumerate(directions):
        result = linprog(cost, A_eq=np.hstack([force, -along[:, None]]), b_eq=model.target, bounds=bounds,
                         method="highs")
        out[j] = max(float(result.x[n]) * model.w, 0.0) + 0.0 if result.success else 0.0
    return out


def hold_solve(coils: Sequence[CircularCoil], target: MagneticSphere, position=None,
               limits: HoldLimits | None = None, *, near=None, search: Search = "global",
               reserve: bool = True, reserve_count: int = 26, gravity=DEFAULT_GRAVITY,
               resistivity: float = COPPER_RESISTIVITY_20C, cache: BasisCache | None = None,
               disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
               backend: FieldBackend = DEFAULT_BACKEND) -> HoldResult:
    """Currents that hold `target` with its centre at `position` (default: where it is).

    Only enabled coils are used; each needs a winding cross-section, because
    the objective is copper power. A coil's polarity is kept: the result is
    its command current.

    `near` (one current per coil) picks between solutions that are otherwise
    equivalent: of a free ball's two mirror solutions the one closer to it is
    returned, so a solve that follows a moving ball does not flip. With
    `search="local"` the free search starts from `near` only, which follows
    one solution branch from a neighbouring position; "global" also looks
    for the best branch from scratch. Both are ignored for a commanded
    direction, whose solution is unique.

    `reserve` evaluates the force reserve on `reserve_count` directions (6,
    14 or 26); it is the slowest part of the solve.
    """
    point = target.position if position is None else np.asarray(position, dtype=float).reshape(3)
    used = tuple(k for k, coil in enumerate(coils) if coil.enabled)
    p = point.reshape(1, 3)
    key = hash_points(p) if cache is not None else None
    b = np.empty((len(used), 3))
    g = np.empty((len(used), 3, 3))
    reduced = False
    if not any(winding_clearance(coils[k], point) < target.radius for k in used):
        for row, k in enumerate(used):
            coil = coils[k]
            basis = cache.get(coil, p, key, disc, backend, gradient=True) if cache is not None \
                else compute_basis(coil, p, disc, backend, gradient=True)
            assert basis.g_unit is not None
            b[row] = basis.b_unit[0]
            g[row] = basis.g_unit[0]
            reduced |= bool(basis.reduced_accuracy[0])
    return hold_solve_from_basis(coils, target, point, limits, b, g, reduced, near=near, search=search,
                                 reserve=reserve, reserve_count=reserve_count, gravity=gravity,
                                 resistivity=resistivity, disc=disc, backend=backend)


def hold_solve_from_basis(coils: Sequence[CircularCoil], target: MagneticSphere, position,
                          limits: HoldLimits | None, b_unit: np.ndarray, g_unit: np.ndarray,
                          reduced_accuracy: bool = False, *, h_unit: np.ndarray | None = None, near=None,
                          search: Search = "global", reserve: bool = True, reserve_count: int = 26,
                          gravity=DEFAULT_GRAVITY, resistivity: float = COPPER_RESISTIVITY_20C,
                          disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                          backend: FieldBackend = DEFAULT_BACKEND) -> HoldResult:
    """`hold_solve` at a position where the field of the coils is already known.

    `b_unit` (n, 3) [T], `g_unit` (n, 3, 3) [T/m] and, optionally, `h_unit`
    (n, 3, 3, 3) [T/m^2] are the field, its gradient and its second
    derivatives at `position` for one effective ampere-turn in each enabled
    coil, in the order of the coil list (a `CoilBasis` row). A map of the
    hold computes them for all its positions at once and solves each from
    them (`analysis.holdmap`). Without `h_unit` the second derivatives are
    computed here. The arrays are not read where the ball would touch a
    winding.
    """
    limits = limits or HoldLimits()
    point = np.asarray(position, dtype=float).reshape(3)
    weight = target.weight(gravity)
    if not float(np.linalg.norm(weight)) > 0:
        raise ValueError("the ball has no weight to hold: gravity is zero")
    orientation: Orientation = "free" if target.is_free else "commanded"
    used = tuple(k for k, coil in enumerate(coils) if coil.enabled)
    n_coils = len(coils)

    resistance = np.full(n_coils, np.nan)
    for k in used:
        resistance[k] = winding_copper(coils[k], 0.0, resistivity).resistance

    def unsolved(status: HoldStatus, reduced: bool = False) -> HoldResult:
        nan3 = np.full(3, np.nan)
        return HoldResult(status, orientation, point, limits, weight, used, np.full(n_coils, np.nan), resistance,
                          np.full(n_coils, np.nan), np.full(n_coils, np.nan), False, None, nan3, nan3, nan3, reduced)

    if any(winding_clearance(coils[k], point) < target.radius for k in used):
        return unsolved("touches_winding")
    if not used:
        return unsolved("no_balance")

    reduced = bool(reduced_accuracy)
    per_ampere = np.array([coils[k].turns * coils[k].polarity for k in used], dtype=float)
    b = per_ampere[:, None] * np.asarray(b_unit, dtype=float).reshape(len(used), 3)
    g = per_ampere[:, None, None] * np.asarray(g_unit, dtype=float).reshape(len(used), 3, 3)
    model = _Model(b, g, resistance[list(used)], target.moment, weight, limits)

    start = None
    if near is not None:
        start = np.asarray(near, dtype=float).reshape(n_coils)[list(used)]
    candidates = 0
    if target.moment_direction is None:
        status, solution, limit_active, least_peak, candidates = _solve_free(model, start, search)
        if solution is not None:
            solution = _mirror(model, solution, start)
    else:
        status, solution, limit_active, least_peak = _solve_commanded(model, target.moment_direction)
    if solution is None:
        return unsolved(status, reduced)

    currents = np.zeros(n_coils)
    currents[list(used)] = solution
    field_at_ball = model.field(solution)
    direction = field_at_ball / np.linalg.norm(field_at_ball) if target.moment_direction is None \
        else target.moment_direction
    net = target.moment * (direction @ model.gradient(solution)) + weight

    if h_unit is None:
        driven = [coils[k].with_drive(current=float(currents[k])) for k in used]
        hessian = field_hessian(driven, point, disc, backend)
    else:
        hessian = np.einsum("k,kijl->ijl", per_ampere * solution,
                            np.asarray(h_unit, dtype=float).reshape(len(used), 3, 3, 3))
    stiffness = ball_stiffness(field_at_ball, model.gradient(solution), hessian, target.moment, target.mass)

    def spread(columns: np.ndarray) -> np.ndarray:
        full = np.zeros((3, n_coils))
        full[:, list(used)] = columns
        return full

    authority = Authority(spread(model.fixed_force_matrix(direction)), spread(model.free_force_jacobian(solution)))

    margin = None
    if reserve and status == "feasible":
        directions = reserve_directions(reserve_count)
        # The reserve is a force for a short time: it is taken within the peak current.
        brief = model if limits.peak_current is None else \
            _Model(b, g, resistance[list(used)], target.moment, weight, limits.for_reserve())
        forces = _reserve_free(brief, solution, directions) if target.moment_direction is None \
            else _reserve_commanded(brief, target.moment_direction, directions)
        margin = Reserve(directions, forces, _reserve_frozen(brief, direction, directions))

    power = np.zeros(n_coils)
    density = np.zeros(n_coils)
    for k in used:
        copper = winding_copper(coils[k], float(currents[k]), resistivity)
        power[k], density[k] = copper.power, copper.current_density
    return HoldResult(status, orientation, point, limits, weight, used, currents, resistance, power, density,
                      limit_active, least_peak, field_at_ball, target.moment * direction, net, reduced,
                      stiffness, authority, margin, candidates)


def follow_hold(coils: Sequence[CircularCoil], target: MagneticSphere, limits: HoldLimits | None,
                b_unit: np.ndarray, g_unit: np.ndarray, start, *, within_limit: bool,
                gravity=DEFAULT_GRAVITY, resistivity: float = COPPER_RESISTIVITY_20C) -> np.ndarray | None:
    """The hold of a free ball reached from `start` without changing branch.

    `start` (one current per coil) is the hold at a nearby position; `b_unit`
    and `g_unit` describe this position as in `hold_solve_from_basis`. The
    currents are moved from `start` to the nearest local solution here: the
    least power on the same solution branch, within the current limit if
    `within_limit`, else ignoring it. Returns one current per coil, or None
    if that branch has no balance here.

    Comparing the result with the best hold at this position tells whether
    the best hold is the one the ball would stay on when it comes from the
    nearby position, or whether it would have to jump to another.
    """
    limits = limits or HoldLimits()
    used = [k for k, coil in enumerate(coils) if coil.enabled]
    if len(used) < 3:
        return None
    weight = target.weight(gravity)
    resistance = np.array([winding_copper(coils[k], 0.0, resistivity).resistance for k in used])
    per_ampere = np.array([coils[k].turns * coils[k].polarity for k in used], dtype=float)
    b = per_ampere[:, None] * np.asarray(b_unit, dtype=float).reshape(len(used), 3)
    g = per_ampere[:, None, None] * np.asarray(g_unit, dtype=float).reshape(len(used), 3, 3)
    model = _Model(b, g, resistance, target.moment, weight, limits)
    begin = np.asarray(start, dtype=float).reshape(len(coils))[used]
    if not (np.all(np.isfinite(begin)) and float(np.linalg.norm(model.field(begin))) > 0):
        return None
    solution, ok = _polish_free(model, begin, model.imax if within_limit else None)
    if not ok:
        return None
    currents = np.zeros(len(coils))
    currents[used] = solution
    return currents
