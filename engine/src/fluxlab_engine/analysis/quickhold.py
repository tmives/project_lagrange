"""A quick bound on the hold at many ball positions at once.

The hold solve (`analysis.hold`) takes tens of milliseconds per position,
most of it in a general-purpose optimiser. A search over coil layouts asks
for the hold at a hundred positions of thousands of layouts. This module
answers the same question many times faster by solving all positions
together with array arithmetic, and it answers it as a bound: every hold it
reports is an explicit set of currents that balances the ball within the
limits, so the least power of an exact solve can only be lower, and a
position reported as held is held. In the other direction it can miss: a
position it calls over the limit may have a hold that it did not find. The
layout search (`analysis.optimise`) ranks candidates with it and scores the
layouts it returns with the hold solve itself.

How, for a ball that is free to turn:

1. Starting points. For a given direction u of the field at the ball the
   hold is a convex problem in the currents: five linear equations (B along
   u, and the force on a ball held along u equal and opposite to its
   weight), the field floor and the current limit as linear inequalities,
   least copper power. It is solved for a fixed set of directions at every
   position, and the best few, well separated, are kept.
2. Polish. The force on a ball that follows the field is homogeneous of
   degree one in the currents, F(I) = J(I) I with J its derivative. So the
   least-power hold satisfies: I has the least power among the currents
   with J(I) I' = -weight. Iterating that (solve for I' with J frozen,
   refreeze J) converges in a few steps onto a local least-power hold, the
   ball turning as it goes. Unlike a search over the direction of B, this
   finds the holds that lie in a mirror plane of the coil layout, where the
   five equations lose rank and the power as a function of the direction
   has an isolated low value.
3. A position whose least-power hold keeps every coil within the limit is
   done. For the others the polish is run with a limit on the currents in
   the inner problem (a small active-set solve), starting from the holds
   found and from the holds of least peak current of step 1. The limit
   starts at the peak current of the start and is lowered step by step to
   the current limit, the hold following it. Where a step overshoots, which
   it does when the force curves strongly in the currents, it is shortened.
4. Where no start reaches the current limit, the lowest limit that one of
   them reached is an estimate of the least peak current that balances. It
   tells a search how far a layout is from holding there.

A result is accepted only if it meets the balance to the tolerance of the
hold solve, the floor and the limit. A commanded ball has one direction and
one convex problem: step 1 with that direction, without polish.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.basis import BasisCache, compute_basis
from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, winding_copper
from fluxlab_engine.analysis.hold import (
    _SEARCH_DIRECTIONS,
    _SEPARATION,
    _SPREAD_DIRECTIONS,
    BALANCE_TOLERANCE,
    HoldLimits,
    Orientation,
    _perpendicular,
)
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, winding_clearance
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization
from fluxlab_engine.model.target import DEFAULT_GRAVITY, MagneticSphere

#: Status codes, those of `analysis.holdmap`.
FEASIBLE, OVER_CURRENT, NO_BALANCE, TOUCHES_WINDING = range(4)

_SLACK = 1e-9  # relative slack on the current limit and the field floor
_REGULAR = 1e-13  # relative Tikhonov term of the small linear solves
_ACTIVE = 12  # most changes of the set of coils at the limit in one solve
_STARTS = 4  # best directions of the scan that are polished, besides the fixed spread
_POLISH = 60  # most iterations of the polish
_POLISH_TOLERANCE = 1e-6  # relative change of the currents at which the polish stops
_SHRINK = 0.8  # factor by which a step of the polish lowers the limit towards the current limit
_SHRINK_STOP = 0.97  # the polish gives up lowering the limit when it cannot lower it by this factor
_DAMPING = 31.0  # most weight of the term that keeps a step of the polish short
_NEARLY = 1e-6  # net force, in units of the weight, below which a step of the polish counts as balanced


@dataclass(frozen=True, eq=False)
class QuickHold:
    """A bound on the hold at each of `n` positions. Per-coil arrays cover
    the coils the solve used (the enabled ones), in the order of the list."""

    limits: HoldLimits
    orientation: Orientation
    weight: float  # [N]
    status: np.ndarray  # (n,) uint8: FEASIBLE, OVER_CURRENT, NO_BALANCE or TOUCHES_WINDING
    limit_active: np.ndarray  # (n,) bool: held with at least one coil at the current limit
    currents: np.ndarray  # (n, n_used) [A]; NaN without a balance
    power: np.ndarray  # (n,) [W] of `currents`: within the limit where held, the least found ignoring it elsewhere
    peak_current: np.ndarray  # (n,) [A]: largest |current|; over the limit, an estimate of the least that balances

    @property
    def feasible(self) -> np.ndarray:
        return self.status == FEASIBLE

    @property
    def solved(self) -> np.ndarray:
        return (self.status == FEASIBLE) | (self.status == OVER_CURRENT)


class _Ball:
    """What the solver needs to know of the ball, the coils' copper and the limits."""

    def __init__(self, resistance: np.ndarray, moment: float, weight: np.ndarray, limits: HoldLimits) -> None:
        self.r = resistance
        self.moment = moment
        self.weight = weight
        self.w = float(np.linalg.norm(weight))
        self.target = -weight / self.w
        self.bmin = limits.min_field
        self.imax = limits.max_current


class _Batch:
    """A batch of convex problems, one per row: least copper power, or the
    least distance from `centre` in the same measure, subject to
    `e I = rhs`, `c.I >= 1` and, if asked for, a limit on |I|."""

    def __init__(self, e: np.ndarray, rhs: np.ndarray, c: np.ndarray, ball: _Ball,
                 centre: np.ndarray | None = None) -> None:
        k, m, n = e.shape
        self.k, self.m, self.n = k, m, n
        self.e, self.rhs, self.c, self.ball = e, rhs, c, ball
        self.centre = np.zeros((k, n)) if centre is None else centre
        # The nearest point on the equations, and the step along them that
        # raises the field: with D = 1/R, I = centre + D E^T (E D E^T)^-1 (rhs - E centre)
        # and q = P c with the projector P = D - D E^T (E D E^T)^-1 E D.
        d = 1.0 / ball.r
        ed = e * d
        matrix = _regular(np.einsum("kin,kjn->kij", ed, e))
        gap = rhs - np.einsum("kin,kn->ki", e, self.centre)
        solved = np.linalg.solve(matrix, np.stack([gap, np.einsum("kin,kn->ki", ed, c)], axis=2))
        least = self.centre + np.einsum("kin,ki->kn", ed, solved[:, :, 0])
        q = c * d - np.einsum("kin,ki->kn", ed, solved[:, :, 1])
        # Where the field floor is missed it binds: one step along q reaches it.
        cq = np.einsum("kn,kn->k", c, q)
        reach = cq > 1e-12 * np.einsum("kn,kn->k", c * d, c) + 1e-300
        along = np.einsum("kn,kn->k", c, least)
        with np.errstate(divide="ignore", invalid="ignore"):
            self.floor = np.where((along < 1.0) & reach, (1.0 - along) / np.where(reach, cq, 1.0), 0.0)
        self.free = least + q * self.floor[:, None]
        self.exact = self.meets(np.arange(k), self.free)
        self.free_power = np.where(self.exact, np.einsum("n,kn->k", ball.r, self.free**2), np.inf)
        self.free_peak = np.where(self.exact, np.abs(self.free).max(axis=1), np.inf)

    def meets(self, rows: np.ndarray, current: np.ndarray, limit: np.ndarray | float | None = None) -> np.ndarray:
        """Do `current` (len(rows), n) solve the problems `rows`, within `limit` if given?"""
        with np.errstate(invalid="ignore"):
            residual = np.abs(np.einsum("kin,kn->ki", self.e[rows], current) - self.rhs).max(axis=1)
            ok = (np.all(np.isfinite(current), axis=1) & (residual < BALANCE_TOLERANCE)
                  & (np.einsum("kn,kn->k", self.c[rows], current) >= 1.0 - _SLACK))
            if limit is not None:
                ok &= np.abs(current).max(axis=1) <= limit * (1 + _SLACK)
        return ok

    def within_limit(self, rows: np.ndarray, limit: np.ndarray,
                     warm: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The problems `rows` with |I| <= `limit` (len(rows),).

        An active-set iteration: with a guess of which coils sit at the
        limit, and whether the field sits on its floor, the rest is a small
        linear solve. Coils that come out over the limit join the set, coils
        that the solve would pull back inside leave it, until nothing changes.

        Returns the currents (len(rows), n), whether they solve the problem
        (False: no solution was found), and the set, +1 or -1 for a coil at
        the upper or the lower limit, to start the next solve of a similar
        problem from as `warm`.
        """
        n, m, r = self.n, self.m, self.ball.r
        current = self.free[rows].copy()
        found = self.exact[rows] & (self.free_peak[rows] <= limit * (1 + _SLACK))
        side = np.zeros((len(rows), n))
        todo = np.flatnonzero(~found & np.all(np.isfinite(current), axis=1))
        if warm is not None:
            side[todo] = warm[todo]
        on_floor = self.floor[rows] > 0.0
        for _ in range(_ACTIVE):
            if len(todo) == 0:
                break
            index = rows[todo]
            top = limit[todo]
            sign = side[todo]
            clamped = sign != 0.0
            floor = on_floor[todo].astype(float)
            c = self.c[index]
            base = np.where(clamped, sign * top[:, None], self.centre[index])
            d = np.where(clamped, 0.0, 1.0 / r)
            extended = np.concatenate([self.e[index], (c * floor[:, None])[:, None, :]], axis=1)
            rhs = np.concatenate([np.broadcast_to(self.rhs, (len(index), m)), floor[:, None]], axis=1)
            rhs = rhs - np.einsum("kin,kn->ki", extended, base)
            ed = extended * d[:, None, :]
            matrix = np.einsum("kin,kjn->kij", ed, extended)
            matrix[:, m, m] += 1.0 - floor
            with np.errstate(all="ignore"):
                multiplier = np.linalg.solve(_regular(matrix), rhs[:, :, None])[:, :, 0]
                pull = np.einsum("kin,ki->kn", extended, multiplier)
                x = base + d * pull
                # A coil at the limit stays there while the cost falls beyond it.
                outward = sign * (pull - r * (x - self.centre[index]))
                over = ~clamped & (np.abs(x) > top[:, None] * (1 + _SLACK))
                new_side = np.where(clamped, np.where(outward >= 0.0, sign, 0.0), np.where(over, np.sign(x), 0.0))
                field = np.einsum("kn,kn->k", c, x)
                new_floor = np.where(floor > 0, multiplier[:, m] >= 0.0, field < 1.0 - _SLACK)
            settled = np.all(new_side == sign, axis=1) & (new_floor == (floor > 0))
            ok = self.meets(index, x, top)
            current[todo[ok]] = x[ok]
            found[todo[ok]] = True
            side[todo] = np.where(settled[:, None], sign, new_side)
            on_floor[todo] = new_floor
            todo = todo[~settled & np.all(np.isfinite(x), axis=1)]
        return current, found, side


def _regular(matrix: np.ndarray) -> np.ndarray:
    """`matrix` (k, m, m) with a term on its diagonal that keeps the solve defined."""
    m = matrix.shape[1]
    trace = np.einsum("kii->k", matrix)
    return matrix + np.where(trace > 0, _REGULAR * trace / m, 1.0)[:, None, None] * np.eye(m)


def _directed(b: np.ndarray, g: np.ndarray, directions: np.ndarray, ball: _Ball) -> _Batch:
    """The hold problems of a ball held along `directions` (k, 3), with B
    along them, at positions where one ampere in each coil makes the field
    `b` (k, n, 3) and its gradient `g` (k, n, 3, 3)."""
    e1, e2 = _perpendicular(directions)
    k, n = b.shape[:2]
    e = np.empty((k, 5, n))
    e[:, 0] = np.einsum("ki,kni->kn", e1, b) / ball.bmin
    e[:, 1] = np.einsum("ki,kni->kn", e2, b) / ball.bmin
    e[:, 2:] = (ball.moment / ball.w) * np.einsum("ki,knij->kjn", directions, g)
    c = np.einsum("ki,kni->kn", directions, b) / ball.bmin
    return _Batch(e, np.concatenate([[0.0, 0.0], ball.target]), c, ball)


def _following(b: np.ndarray, g: np.ndarray, current: np.ndarray, ball: _Ball) -> tuple[np.ndarray, np.ndarray,
                                                                                       np.ndarray]:
    """A ball that follows the field, at `current` (k, n): the derivative of
    the force on it in units of its weight (k, 3, n), the derivative of |B|
    in units of the floor (k, n), and the net force in units of the weight
    (k,), which says how far `current` is from a balance."""
    field = np.einsum("kn,kni->ki", current, b)
    magnitude = np.linalg.norm(field, axis=1)
    safe = np.maximum(magnitude, 1e-300)
    u = field / safe[:, None]
    gradient = np.einsum("kn,knij->kij", current, g)
    turned = (b - np.einsum("kni,ki->kn", b, u)[:, :, None] * u[:, None, :]) / safe[:, None, None]
    jacobian = (ball.moment / ball.w) * (np.einsum("ki,knij->kjn", u, g) + np.einsum("kni,kij->kjn", turned, gradient))
    c = np.einsum("kni,ki->kn", b, u) / ball.bmin
    net = (ball.moment / ball.w) * np.einsum("ki,kij->kj", u, gradient) - ball.target
    return jacobian, c, np.abs(net).max(axis=1)


def _polish(b: np.ndarray, g: np.ndarray, start: np.ndarray, ball: _Ball,
            limited: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Iterate from the holds `start` (k, n) onto local least-power holds of
    a ball that follows the field; with `limited`, holds within the current
    limit, which the starts need not be.

    Each step solves the hold with the derivative of the force frozen at the
    present currents. Where the steps overshoot (they do when the force
    curves strongly, and usually when the limit is active) a term that keeps
    the next currents near the present ones is added, and removed again
    where it only slows the steps down. With `limited`, the limit starts at
    the peak current of the start and is lowered step by step.

    Returns the best hold met on the way (k, n), its power (inf: none), and
    for `limited` the lowest peak current at which the iteration still
    balanced (an estimate of the least peak current that holds).
    """
    k, n = start.shape
    imax = ball.imax
    x = start.copy()
    running = np.all(np.isfinite(start), axis=1)
    closing = np.zeros(k, dtype=bool)
    level = np.full(k, np.inf)
    if limited:
        level[running] = np.maximum(np.abs(x[running]).max(axis=1), imax)
    shrink = np.full(k, _SHRINK)
    damping = np.zeros(k)
    previous = np.zeros((k, n))
    warm = np.zeros((k, n))
    best = np.full((k, n), np.nan)
    best_power = np.full(k, np.inf)
    lowest = np.full(k, np.inf)
    for iteration in range(_POLISH + 1):
        rows = np.flatnonzero(running)
        if len(rows) == 0:
            break
        jacobian, c, net = _following(b[rows], g[rows], x[rows], ball)
        here = x[rows]
        peak = np.abs(here).max(axis=1)
        on_floor = np.einsum("kn,kn->k", c, here) >= 1.0 - _SLACK
        power = np.einsum("n,kn->k", ball.r, here**2)
        valid = (net <= BALANCE_TOLERANCE) & on_floor
        if limited:
            near = (net <= _NEARLY) & on_floor
            lowest[rows[near]] = np.minimum(lowest[rows[near]], peak[near])
            valid &= peak <= imax * (1 + _SLACK)
        better = valid & (power < best_power[rows])
        best[rows[better]] = here[better]
        best_power[rows[better]] = power[better]
        running[rows[closing[rows]]] = False
        if iteration == _POLISH:
            break
        keep = ~closing[rows]
        rows, jacobian, c, here = rows[keep], jacobian[keep], c[keep], here[keep]
        if len(rows) == 0:
            break
        share = damping[rows] / (1.0 + damping[rows])
        batch = _Batch(jacobian, ball.target, c, ball, centre=here * share[:, None])
        if limited:
            aim = np.maximum(imax, shrink[rows] * level[rows])
            new, ok, warm[rows] = batch.within_limit(np.arange(len(rows)), aim, warm[rows])
            # No hold at the lowered limit: lower it by less, and give up when that no longer helps.
            failed = rows[~ok]
            lowering = (level[failed] > imax) & (shrink[failed] < _SHRINK_STOP)
            shrink[failed] = np.sqrt(shrink[failed])
            running[failed[~lowering]] = False
            level[rows[ok]] = aim[ok]
        else:
            new, ok = batch.free, batch.exact
            running[rows[~ok]] = False
        rows, new, here = rows[ok], new[ok], here[ok]
        step = new - here
        change = np.abs(step).max(axis=1)
        before = np.abs(previous[rows]).max(axis=1)
        turned_back = np.einsum("kn,kn->k", step, previous[rows]) < 0
        slow = change > 0.5 * before
        damping[rows] = np.where(slow & turned_back, 2 * damping[rows] + 1,
                                 np.where(slow & ~turned_back & (before > 0), (damping[rows] - 1) / 2, damping[rows]))
        damping[rows] = np.clip(damping[rows], 0.0, _DAMPING)
        previous[rows] = step
        x[rows] = new
        settled = change <= _POLISH_TOLERANCE * np.abs(here).max(axis=1)
        if limited:
            settled &= level[rows] <= imax
        closing[rows[settled]] = True
    return best, best_power, lowest


def _separated(value: np.ndarray, directions: np.ndarray, count: int) -> np.ndarray:
    """For each row of `value` (p, d), the indices of the `count` smallest
    finite entries whose `directions` (p, d, 3) are well separated; -1 where
    there are fewer. Shape (p, count)."""
    value = value.copy()
    p = len(value)
    out = np.full((p, count), -1)
    rows = np.arange(p)
    for j in range(count):
        pick = value.argmin(axis=1)
        found = np.isfinite(value[rows, pick])
        out[found, j] = pick[found]
        chosen = directions[rows, pick]
        near = np.abs(np.einsum("pdi,pi->pd", directions, chosen)) >= _SEPARATION
        value[near & found[:, None]] = np.inf
    return out


def quick_hold_from_basis(b: np.ndarray, g: np.ndarray, resistance: np.ndarray, moment: float, weight,
                          limits: HoldLimits | None = None, moment_direction=None) -> QuickHold:
    """`quick_hold` at positions where the field of the coils is already known.

    `b` (n_coils, n_positions, 3) [T] and `g` (n_coils, n_positions, 3, 3)
    [T/m] are the field and its gradient for one ampere of command current in
    each coil; `resistance` (n_coils,) [ohm]; `moment` [A m^2] and `weight`
    (3,) [N] describe the ball. With `moment_direction` the ball is commanded
    along it; without, it is free to turn.
    """
    limits = limits or HoldLimits()
    b = np.moveaxis(np.asarray(b, dtype=float), 0, 1)  # (p, n, 3)
    g = np.moveaxis(np.asarray(g, dtype=float), 0, 1)
    weight = np.asarray(weight, dtype=float).reshape(3)
    count, n = b.shape[:2]
    if not float(np.linalg.norm(weight)) > 0:
        raise ValueError("the ball has no weight to hold: gravity is zero")
    ball = _Ball(np.asarray(resistance, dtype=float), moment, weight, limits)
    imax = limits.max_current
    orientation: Orientation = "free" if moment_direction is None else "commanded"

    status = np.full(count, NO_BALANCE, dtype=np.uint8)
    limit_active = np.zeros(count, dtype=bool)
    currents = np.full((count, n), np.nan)
    power = np.full(count, np.nan)
    peak = np.full(count, np.nan)

    def result() -> QuickHold:
        return QuickHold(limits, orientation, ball.w, status, limit_active, currents, power, peak)

    if n == 0 or count == 0:
        return result()

    if moment_direction is not None:
        fixed = np.asarray(moment_direction, dtype=float).reshape(3)
        batch = _directed(b, g, np.broadcast_to(fixed / np.linalg.norm(fixed), (count, 3)), ball)
        limited, held, _ = batch.within_limit(np.arange(count), np.full(count, imax))
        over = batch.exact & ~held
        status[held], status[over] = FEASIBLE, OVER_CURRENT
        currents[held] = limited[held]
        currents[over] = batch.free[over]
    else:
        # 1. The scan: the search directions of the hold solve, and for every
        # position the direction of each coil's own field there (with one or
        # two coils a balance exists only along one of those).
        own = b / np.maximum(np.linalg.norm(b, axis=2, keepdims=True), 1e-300)
        own = np.where(own[:, :, 2:3] < 0, -own, own)
        spread = np.arange(len(_SEARCH_DIRECTIONS), len(_SEARCH_DIRECTIONS) + len(_SPREAD_DIRECTIONS))
        # And the direction of the force asked for. Where the layout's
        # symmetry leaves every coil's gradient diagonal in the same axes
        # (the centre of a cube of coils), a ball held along a direction
        # can be pushed only along it or within a mirror plane, so that a
        # force off the vertical has no balance along any fixed direction
        # but this one and those of its plane.
        along = ball.target if ball.target[2] >= 0 else -ball.target
        scan = np.concatenate([
            np.broadcast_to(_SEARCH_DIRECTIONS, (count, *_SEARCH_DIRECTIONS.shape)),
            np.broadcast_to(_SPREAD_DIRECTIONS, (count, *_SPREAD_DIRECTIONS.shape)),
            np.broadcast_to(along, (count, 1, 3)), own], axis=1)
        per_node = scan.shape[1]
        nodes = np.repeat(np.arange(count), per_node)
        batch = _directed(b[nodes], g[nodes], scan.reshape(-1, 3), ball)

        # 2. Least power ignoring the current limit, polished from the best
        # directions of the scan and from the fixed spread.
        picks = _separated(batch.free_power.reshape(count, per_node), scan, _STARTS)
        picks = np.concatenate([picks, np.broadcast_to(spread, (count, len(spread)))], axis=1)
        width = picks.shape[1]
        rows = (np.arange(count)[:, None] * per_node + np.maximum(picks, 0)).ravel()
        usable = (picks >= 0).ravel() & batch.exact[rows]
        start = np.where(usable[:, None], batch.free[rows], np.nan)
        member = np.repeat(np.arange(count), width)
        polished, polished_power, _ = _polish(b[member], g[member], start, ball, limited=False)
        table = polished_power.reshape(count, width)
        pick = table.argmin(axis=1)
        balanced = np.isfinite(table[np.arange(count), pick])
        free_current = polished[np.arange(count) * width + pick]
        with np.errstate(invalid="ignore"):
            free_peak = np.abs(free_current).max(axis=1)
            easy = balanced & (free_peak <= imax * (1 + _SLACK))
        status[easy] = FEASIBLE
        status[balanced & ~easy] = OVER_CURRENT
        currents[balanced] = free_current[balanced]

        # 3. The other positions: lower the limit onto the holds found and
        # onto the holds of least peak current of the scan, each in turn, and
        # keep the hold of least power that gets there.
        hard = np.flatnonzero(balanced & ~easy)
        if len(hard):
            flat = batch.free_peak.reshape(count, per_node)[hard]
            low = _separated(flat, scan[hard], _STARTS)
            rows = (hard[:, None] * per_node + np.maximum(low, 0)).ravel()
            calm = np.where((low >= 0).ravel()[:, None], batch.free[rows], np.nan).reshape(len(hard), _STARTS, n)
            start = np.concatenate([polished.reshape(count, width, n)[hard], calm], axis=1)
            each = start.shape[1]
            member = np.repeat(hard, each)
            limited, limited_power, lowest = _polish(b[member], g[member], start.reshape(-1, n), ball, limited=True)
            table = limited_power.reshape(len(hard), each)
            pick = table.argmin(axis=1)
            held = np.isfinite(table[np.arange(len(hard)), pick])
            index = hard[held]
            status[index] = FEASIBLE
            currents[index] = limited[np.arange(len(hard)) * each + pick][held]
            estimate = np.clip(lowest.reshape(len(hard), each).min(axis=1), imax * (1 + 2 * _SLACK), free_peak[hard])
            peak[hard[~held]] = estimate[~held]

    solved = status != NO_BALANCE
    power[solved] = np.einsum("n,kn->k", ball.r, currents[solved] ** 2)
    held = status == FEASIBLE
    peak[held] = np.abs(currents[held]).max(axis=1)
    over = solved & ~held & np.isnan(peak)
    peak[over] = np.abs(currents[over]).max(axis=1)
    limit_active[:] = held & (np.nan_to_num(peak) >= imax * (1 - 1e-6))
    return result()


def quick_hold(coils: Sequence[CircularCoil], target: MagneticSphere, points, limits: HoldLimits | None = None, *,
               gravity=DEFAULT_GRAVITY, resistivity: float = COPPER_RESISTIVITY_20C,
               cache: BasisCache | None = None, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
               backend: FieldBackend = DEFAULT_BACKEND) -> QuickHold:
    """A bound on the hold of `target` with its centre at each of `points` (n, 3).

    Only enabled coils are used, and each needs a winding cross-section. See
    the module docstring for what the result is a bound on. Positions where
    the ball would touch a winding are not solved.
    """
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    used = [coil for coil in coils if coil.enabled]
    touching = np.zeros(len(pts), dtype=bool)
    b = np.zeros((len(used), len(pts), 3))
    g = np.zeros((len(used), len(pts), 3, 3))
    for row, coil in enumerate(used):
        touching |= winding_clearance(coil, pts) < target.radius
        basis = cache.get(coil, pts, None, disc, backend, gradient=True) if cache is not None \
            else compute_basis(coil, pts, disc, backend, gradient=True)
        assert basis.g_unit is not None
        per_ampere = coil.turns * coil.polarity
        b[row], g[row] = per_ampere * basis.b_unit, per_ampere * basis.g_unit
    resistance = np.array([winding_copper(coil, 0.0, resistivity).resistance for coil in used])
    clear = ~touching
    found = quick_hold_from_basis(b[:, clear], g[:, clear], resistance, target.moment, target.weight(gravity),
                                  limits, target.moment_direction)
    if not touching.any():
        return found

    def spread_out(values: np.ndarray, fill) -> np.ndarray:
        out = np.full((len(pts), *values.shape[1:]), fill, dtype=values.dtype)
        out[clear] = values
        return out

    return QuickHold(found.limits, found.orientation, found.weight, spread_out(found.status, TOUCHES_WINDING),
                     spread_out(found.limit_active, False), spread_out(found.currents, math.nan),
                     spread_out(found.power, math.nan), spread_out(found.peak_current, math.nan))
