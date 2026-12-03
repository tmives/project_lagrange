"""Maps of the hold over a region, and the scorecard of a coil layout.

A map is the hold solve (`analysis.hold`) at every node of a lattice of
ball-centre positions: whether the ball can be held there within the
limits, at what peak current and copper power, how fast it leaves the hold,
how much force is left, and how strong the field at the ball is. It is
computed on demand and stores nothing: positions do not share a solution.

Two things tie neighbouring nodes together.

- Continuation. Nodes are solved outward from the middle of the lattice,
  each starting from the hold of a neighbour already solved, on top of the
  search from scratch. A free ball has two mirror solutions (all currents
  reversed, the ball turned over); the one that continues the neighbour's
  is kept, so the sign of the currents does not flicker over the map, and
  among holds of equal power the one closest to the neighbour's is taken.
- Jumps. The least-power hold of a free ball is not continuous in position:
  where another solution branch becomes the cheaper one, or the only one
  within the current limit, the currents and the ball's direction change
  abruptly between two neighbouring positions, and a ball carried across
  would have to turn. For every pair of neighbouring nodes the hold of one
  is carried to the other in a few short steps without leaving its branch
  (`follow_hold`, a local solve started from the hold of the step before).
  A local solve whose branch ends does not always fail: it can land on
  another branch, so every step is also followed back, and a step that
  does not return to where it started counts as leaving the branch. If the
  hold arrives at one as good as the best found at the other node, the
  pair is connected. If neither node's hold is carried to the other this
  way, the pair is a jump and both nodes are flagged. A commanded ball has
  one solution and no jumps.

  The steps are a few millimetres long, not infinitesimal. A branch that
  ends and one that begins inside the same step are taken for one, so the
  flags are a lower bound: against the same test in 0.26 mm steps on the
  5 x 5 x 5 lattice of the six-coil cube, 136 of 152 jumps are flagged and
  no connected pair is. Where a branch ends close to a node the outcome of
  a step can depend on rounding, so the count is not exact to the pair.

  Holds are compared like with like. Between two held nodes the hold is
  followed within the current limit, and between two nodes over the limit
  with the limit ignored. A node held only with a coil at the limit and a
  neighbour over the limit are not compared: one hold is shaped by the
  limit and the other ignores it, and the edge of the held region is
  already visible in the status.

The scorecard reduces a map to the worst and the median of each quantity
(ADR 0004). A position where the ball balances only above the current limit
counts as not held: no hold was found within the limit. It still has a
power (the least found, ignoring the limit) and a peak current (the least
peak found that balances), so a layout that misses the limit somewhere can
still be compared with others, flagged as such.

Heat (ADR 0006). A hold is a steady state, so each coil settles at the
temperature its copper power gives it (`analysis.thermal`). A map carries
the rise of the hottest coil at every node, and the scorecard counts the
held positions where that rise is above the heat limit: the ball is held
there, but not for long.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.basis import BasisCache, compute_basis
from fluxlab_engine.analysis.copper import COPPER_RESISTIVITY_20C, has_winding_section, winding_copper
from fluxlab_engine.analysis.grids import NodeGrid
from fluxlab_engine.analysis.hold import (
    HoldLimits,
    HoldStatus,
    Orientation,
    follow_hold,
    hold_solve_from_basis,
)
from fluxlab_engine.analysis.thermal import HeatModel, steady_rise, surface_area
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, winding_clearance
from fluxlab_engine.fields.hessian import field_hessian_per_coil
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization
from fluxlab_engine.model.target import DEFAULT_GRAVITY, MagneticSphere

#: Status codes of a map, in the order of `STATUS_NAMES`.
STATUS_NAMES: tuple[HoldStatus, ...] = ("feasible", "over_current", "no_balance", "touches_winding")
FEASIBLE, OVER_CURRENT, NO_BALANCE, TOUCHES_WINDING = range(4)

#: Force reserve a hold must have in every direction, as a multiple of the ball's weight (ADR 0003, T6).
DEFAULT_RESERVE_REQUIREMENT = 0.5
#: Directions on which a map evaluates the force reserve (the hold panel uses 26).
DEFAULT_MAP_RESERVE_COUNT = 6

# Largest difference between two sets of currents, relative to their largest
# current, at which they still count as the same hold.
_SAME_HOLD = 1e-3
# Relative excess of power below which a hold counts as good as the best
# found. Where the layout is symmetric about a plane through the position,
# the best hold comes in mirrored pairs of equal power.
_AS_GOOD = 1e-5
# Steps in which a hold is carried from one node to the next.
_FOLLOW_STEPS = 4

#: Index of a node in a lattice: (k, j, i) along z, y and x.
Node = tuple[int, ...]


class MapCancelled(Exception):
    """Raised by `hold_map` when its `should_stop` callback asks it to stop."""


@dataclass(frozen=True, eq=False)
class Statistic:
    """Worst and median of one quantity over the positions that have it.

    Which end is the worst depends on the quantity: the largest power and
    peak current, the shortest time constant, the smallest reserve and
    field. All NaN, with `count` 0, if no position has a value.
    """

    worst: float
    median: float
    best: float
    position: np.ndarray  # (3,) [m]: where the worst value is
    count: int

    @classmethod
    def of(cls, values: np.ndarray, points: np.ndarray, mask: np.ndarray, largest_is_worst: bool) -> Statistic:
        index = np.flatnonzero(mask.ravel() & np.isfinite(values.ravel()))
        if len(index) == 0:
            return cls(math.nan, math.nan, math.nan, np.full(3, np.nan), 0)
        v = values.ravel()[index]
        k = int(np.argmax(v) if largest_is_worst else np.argmin(v))
        best = float(v.min() if largest_is_worst else v.max())
        return cls(float(v[k]), float(np.median(v)), best, points.reshape(-1, 3)[index[k]].copy(), len(index))


@dataclass(frozen=True, eq=False)
class Scorecard:
    """A layout's hold over a set of ball positions, reduced to a few figures.

    Counts are over all positions. `power`, `peak_current`, `time_constant`
    and `field` are over the positions with a balance, held or not: a
    position over the current limit enters with its least-power currents
    (the limit ignored) and with the least peak current found that
    balances there, so `peak_current.worst` is the current limit the layout
    would need to hold everywhere sampled. `reserve` and `frozen_reserve`
    are over the held positions where the reserve was evaluated, and
    `temperature_rise` is over the held positions: the holds the layout makes.
    """

    limits: HoldLimits
    orientation: Orientation
    weight: float  # [N]
    n_positions: int
    n_feasible: int  # held within the limits
    n_limit_active: int  # of those, held only with a coil at the current limit
    n_over_current: int  # balance exists, none found within the current limit
    n_no_balance: int
    n_touches_winding: int
    n_reduced_accuracy: int
    power: Statistic  # [W], worst = largest
    peak_current: Statistic  # [A], worst = largest
    time_constant: Statistic  # [s], worst = shortest
    field: Statistic  # [T], worst = smallest
    reserve: Statistic  # [N], worst = smallest
    frozen_reserve: Statistic  # [N], worst = smallest
    reserve_count: int  # directions the reserve was evaluated on; 0 if it was not
    reserve_requirement: float  # [N]
    n_reserve_short: int  # held positions with a reserve below the requirement
    n_jump_positions: int
    n_jump_pairs: int
    n_pairs: int  # pairs of neighbouring positions that both have a balance
    heat: HeatModel
    temperature_rise: Statistic  # [K] steady rise of the hottest coil above ambient, worst = largest; may be inf
    n_over_temperature: int  # held positions where a coil settles above the heat limit, or nowhere

    @property
    def n_solved(self) -> int:
        return self.n_feasible + self.n_over_current

    @property
    def coverage(self) -> float:
        """Share of the positions held within the limits."""
        return self.n_feasible / self.n_positions if self.n_positions else 0.0

    @property
    def full_coverage(self) -> bool:
        return self.n_positions > 0 and self.n_feasible == self.n_positions

    @property
    def reserve_met(self) -> bool | None:
        """True if every held position sampled has the required reserve; None if no reserve was evaluated."""
        return None if self.reserve.count == 0 else self.n_reserve_short == 0

    @property
    def objective(self) -> float:
        """The figure a layout is ranked on (ADR 0003, T6): the worst-case hold
        power [W]. Infinite if some position has no balance at all."""
        if self.n_positions == 0 or self.n_solved < self.n_positions:
            return math.inf
        return self.power.worst

    @property
    def flags(self) -> tuple[str, ...]:
        """What keeps the layout from meeting T6 on the positions sampled:
        "no_balance", "touches_winding", "over_current", "reserve_short";
        and "over_temperature" where a hold within the current limit would
        overheat a coil if it were kept up."""
        out = []
        if self.n_no_balance:
            out.append("no_balance")
        if self.n_touches_winding:
            out.append("touches_winding")
        if self.n_over_current:
            out.append("over_current")
        if self.n_reserve_short:
            out.append("reserve_short")
        if self.n_over_temperature:
            out.append("over_temperature")
        return tuple(out)

    def rank_key(self, prefer_coverage: bool = False) -> tuple[float, float]:
        """Sort key, smaller is better: the objective, so that a layout which
        misses the current limit somewhere is still ranked (and flagged).
        With `prefer_coverage`, layouts that hold everywhere come first."""
        return (0.0 if self.full_coverage or not prefer_coverage else 1.0, self.objective)


@dataclass(frozen=True, eq=False)
class HoldMap:
    """The hold at every node of a lattice. Arrays have the lattice's shape
    (n_z, n_y, n_x), plus a trailing axis where noted, and are NaN where a
    node has no value."""

    grid: NodeGrid
    points: np.ndarray  # (..., 3) [m]
    limits: HoldLimits
    orientation: Orientation
    weight: float  # [N]
    contributing: tuple[int, ...]
    status: np.ndarray  # uint8 codes, see STATUS_NAMES
    limit_active: np.ndarray  # bool: held only with at least one coil at the current limit
    reduced_accuracy: np.ndarray  # bool
    jump: np.ndarray  # bool: the best hold here is not carried to a neighbouring node, nor that node's to here
    currents: np.ndarray  # (..., n_coils) [A]; NaN without a balance, 0 for coils not used
    peak_current: np.ndarray  # [A]: largest |current|; over the limit, the least peak found that balances
    max_current: np.ndarray  # [A]: largest |current| of `currents`
    power: np.ndarray  # [W] total copper power of `currents`
    time_constant: np.ndarray  # [s]; inf where no direction is unstable
    B: np.ndarray  # (..., 3) [T] at the ball
    reserve: np.ndarray  # [N]; NaN where not evaluated or not held
    frozen_reserve: np.ndarray  # [N]
    reserve_count: int  # directions per reserve; 0 if none was evaluated
    n_jump_pairs: int
    n_pairs: int
    heat: HeatModel
    # [K] steady rise above ambient of the hottest coil at `currents`; inf where a coil has no steady temperature
    temperature_rise: np.ndarray
    hottest: np.ndarray  # index of that coil; -1 without a balance

    @property
    def field(self) -> np.ndarray:
        """|B| at the ball [T]."""
        return np.linalg.norm(self.B, axis=-1)

    @property
    def feasible(self) -> np.ndarray:
        return self.status == FEASIBLE

    @property
    def solved(self) -> np.ndarray:
        """True where the ball balances, within the current limit or not."""
        return (self.status == FEASIBLE) | (self.status == OVER_CURRENT)

    def scorecard(self, reserve_requirement: float = DEFAULT_RESERVE_REQUIREMENT) -> Scorecard:
        """Worst and median figures over the map. `reserve_requirement` is in multiples of the ball's weight."""
        solved, feasible = self.solved, self.feasible
        required = reserve_requirement * self.weight
        evaluated = feasible & np.isfinite(self.reserve)
        return Scorecard(
            limits=self.limits,
            orientation=self.orientation,
            weight=self.weight,
            n_positions=int(self.status.size),
            n_feasible=int(feasible.sum()),
            n_limit_active=int((feasible & self.limit_active).sum()),
            n_over_current=int((self.status == OVER_CURRENT).sum()),
            n_no_balance=int((self.status == NO_BALANCE).sum()),
            n_touches_winding=int((self.status == TOUCHES_WINDING).sum()),
            n_reduced_accuracy=int(self.reduced_accuracy.sum()),
            power=Statistic.of(self.power, self.points, solved, True),
            peak_current=Statistic.of(self.peak_current, self.points, solved, True),
            time_constant=Statistic.of(self.time_constant, self.points, solved, False),
            field=Statistic.of(self.field, self.points, solved, False),
            reserve=Statistic.of(self.reserve, self.points, evaluated, False),
            frozen_reserve=Statistic.of(self.frozen_reserve, self.points, evaluated, False),
            reserve_count=self.reserve_count,
            reserve_requirement=required,
            # A reserve within rounding of the requirement meets it.
            n_reserve_short=int((evaluated & (self.reserve < required * (1 - 1e-9))).sum()),
            n_jump_positions=int(self.jump.sum()),
            n_jump_pairs=self.n_jump_pairs,
            n_pairs=self.n_pairs,
            heat=self.heat,
            temperature_rise=_hottest(self.temperature_rise, self.points, feasible),
            # A rise within rounding of the limit meets it.
            n_over_temperature=int((feasible & (self.temperature_rise > self.heat.max_rise * (1 + 1e-9))).sum()),
        )


def _hottest(rise: np.ndarray, points: np.ndarray, mask: np.ndarray) -> Statistic:
    """The statistic of a temperature rise, in which a coil without a steady temperature (inf) is the worst."""
    index = np.flatnonzero(mask.ravel() & ~np.isnan(rise.ravel()))
    if len(index) == 0:
        return Statistic(math.nan, math.nan, math.nan, np.full(3, np.nan), 0)
    v = rise.ravel()[index]
    k = int(np.argmax(v))
    return Statistic(float(v[k]), float(np.median(v)), float(v.min()), points.reshape(-1, 3)[index[k]].copy(),
                     len(index))


def _solve_order(shape: Node) -> list[tuple[Node, Node | None]]:
    """Nodes in the order they are solved, each with the neighbour it
    continues from: breadth-first from the middle node, so every node but
    the first has a neighbour solved before it. Deterministic."""
    start = tuple(n // 2 for n in shape)
    order: list[tuple[Node, Node | None]] = [(start, None)]
    seen = {start}
    head = 0
    while head < len(order):
        node, _ = order[head]
        head += 1
        for axis in range(3):
            for step in (-1, 1):
                nxt = list(node)
                nxt[axis] += step
                neighbour = tuple(nxt)
                if 0 <= neighbour[axis] < shape[axis] and neighbour not in seen:
                    seen.add(neighbour)
                    order.append((neighbour, node))
    return order


def _same_hold(a: np.ndarray | None, b: np.ndarray) -> bool:
    """True if two sets of currents are one hold, or mirror images of each other."""
    if a is None:
        return False
    scale = max(float(np.abs(a).max()), float(np.abs(b).max()))
    return min(float(np.abs(a - b).max()), float(np.abs(a + b).max())) <= _SAME_HOLD * scale


def hold_map(coils: Sequence[CircularCoil], target: MagneticSphere, grid: NodeGrid,
             limits: HoldLimits | None = None, *, reserve: bool = False,
             reserve_count: int = DEFAULT_MAP_RESERVE_COUNT, reserve_stride: int = 1,
             detect_jumps: bool = True, gravity=DEFAULT_GRAVITY,
             resistivity: float = COPPER_RESISTIVITY_20C, cache: BasisCache | None = None,
             disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION, backend: FieldBackend = DEFAULT_BACKEND,
             should_stop: Callable[[], bool] | None = None, heat: HeatModel | None = None) -> HoldMap:
    """The hold of `target` with its centre at every node of `grid`.

    The ball's own position is not used. Each node is the best hold found
    there (`hold_solve`, global search), continued from a neighbour as the
    module docstring describes.

    The force reserve is the slowest part of a hold. With `reserve` it is
    evaluated on `reserve_count` directions (6, 14 or 26) at every
    `reserve_stride`-th node along each axis, counted from the first: a
    stride of 2 on a 5 x 5 x 5 lattice gives the 27 nodes of its corners,
    edge and face middles and centre. With fewer directions the figure is
    never lower than with more, since the reserve is the least over them.

    `detect_jumps` flags pairs of neighbouring nodes whose holds are on
    different solution branches (free ball only).

    `should_stop` is called before every node; if it returns True the map
    is abandoned with `MapCancelled`.

    `heat` is the model the steady temperature of the coils is taken from
    (default: `HeatModel()`); it does not change the hold.
    """
    limits = limits or HoldLimits()
    heat = heat or HeatModel()
    if reserve_stride < 1:
        raise ValueError("reserve stride must be >= 1")
    weight = target.weight(gravity)
    if not float(np.linalg.norm(weight)) > 0:
        raise ValueError("the ball has no weight to hold: gravity is zero")
    used = tuple(k for k, coil in enumerate(coils) if coil.enabled)
    for k in used:
        if not has_winding_section(coils[k]):
            raise ValueError(
                f"{coils[k].name}: the winding has no cross-section area, so it has no resistance in this model; "
                "give it an inner and outer diameter and a length")
    orientation: Orientation = "free" if target.is_free else "commanded"
    resistance = np.array([winding_copper(coils[k], 0.0, resistivity).resistance for k in used])
    n_coils = len(coils)
    shape = grid.shape
    points = grid.points()
    flat = points.reshape(-1, 3)
    n = len(flat)

    def stop() -> None:
        if should_stop is not None and should_stop():
            raise MapCancelled

    # What one ampere-turn in each used coil does at every node: one batch
    # per coil, cached under the coil's geometry and the lattice.
    key = grid.key() if cache is not None else None
    touching = np.zeros(n, dtype=bool)
    for k in used:
        touching |= winding_clearance(coils[k], flat) < target.radius
    b_unit = np.zeros((len(used), n, 3))
    g_unit = np.zeros((len(used), n, 3, 3))
    reduced = np.zeros(n, dtype=bool)
    for row, k in enumerate(used):
        stop()
        coil = coils[k]
        basis = cache.get(coil, flat, key, disc, backend, gradient=True) if cache is not None \
            else compute_basis(coil, flat, disc, backend, gradient=True)
        assert basis.g_unit is not None
        b_unit[row], g_unit[row] = basis.b_unit, basis.g_unit
        reduced |= basis.reduced_accuracy
    stop()
    h_unit = np.zeros((len(used), n, 3, 3, 3))
    clear = ~touching
    if used and clear.any():
        h_unit[:, clear] = field_hessian_per_coil([coils[k].unit_drive() for k in used], flat[clear], disc, backend)

    status = np.full(n, NO_BALANCE, dtype=np.uint8)
    limit_active = np.zeros(n, dtype=bool)
    currents = np.full((n, n_coils), np.nan)
    peak = np.full(n, np.nan)
    largest = np.full(n, np.nan)
    power = np.full(n, np.nan)
    time_constant = np.full(n, np.nan)
    field = np.full((n, 3), np.nan)
    margin = np.full(n, np.nan)
    frozen = np.full(n, np.nan)

    def index(node: Node) -> int:
        return int(np.ravel_multi_index(node, shape))

    def has_balance(i: int) -> bool:
        return status[i] in (FEASIBLE, OVER_CURRENT)

    def solved_neighbour(node: Node, first: Node | None) -> np.ndarray | None:
        if first is not None and has_balance(index(first)):
            return currents[index(first)]
        for axis in range(3):
            for step in (-1, 1):
                nxt = list(node)
                nxt[axis] += step
                if 0 <= nxt[axis] < shape[axis] and has_balance(index(tuple(nxt))):
                    return currents[index(tuple(nxt))]
        return None

    for node, parent in _solve_order(shape):
        stop()
        i = index(node)
        if touching[i]:
            status[i] = TOUCHES_WINDING
            continue
        wanted = reserve and all(node[axis] % reserve_stride == 0 for axis in range(3) if shape[axis] > 1)
        result = hold_solve_from_basis(
            coils, target, flat[i], limits, b_unit[:, i], g_unit[:, i], bool(reduced[i]), h_unit=h_unit[:, i],
            near=solved_neighbour(node, parent), reserve=wanted, reserve_count=reserve_count, gravity=gravity,
            resistivity=resistivity, disc=disc, backend=backend)
        status[i] = STATUS_NAMES.index(result.status)
        if not result.solved:
            continue
        assert result.stiffness is not None
        limit_active[i] = result.limit_active
        currents[i] = result.currents
        largest[i] = result.max_current
        peak[i] = result.least_peak_current if result.status == "over_current" \
            and result.least_peak_current is not None else result.max_current
        power[i] = result.total_power
        time_constant[i] = result.stiffness.time_constant
        field[i] = result.B
        if result.reserve is not None:
            margin[i], frozen[i] = result.reserve.force, result.reserve.frozen_force

    # Pairs of neighbouring nodes whose holds do not continue into each other.
    jump = np.zeros(n, dtype=bool)
    n_pairs = n_jump_pairs = 0
    pairs: list[tuple[int, int]] = []
    for axis in range(3):
        if shape[axis] < 2:
            continue
        for node in np.ndindex(shape):
            if node[axis] + 1 >= shape[axis]:
                continue
            nxt = list(node)
            nxt[axis] += 1
            p, q = index(node), index(tuple(nxt))
            if not (has_balance(p) and has_balance(q)):
                continue
            n_pairs += 1
            if not detect_jumps or orientation != "free" or _same_hold(currents[p], currents[q]):
                continue
            if any(status[a] == OVER_CURRENT and limit_active[b] for a, b in ((p, q), (q, p))):
                # A hold shaped by the current limit beside one that ignores it: not the same question.
                continue
            pairs.append((p, q))

    if pairs:
        fractions = np.arange(1, _FOLLOW_STEPS) / _FOLLOW_STEPS
        between = np.array([[flat[p] + f * (flat[q] - flat[p]) for f in fractions] for p, q in pairs])
        b_mid = np.zeros((len(used), *between.shape[:2], 3))
        g_mid = np.zeros((len(used), *between.shape[:2], 3, 3))
        for row, k in enumerate(used):
            stop()
            basis = compute_basis(coils[k], between.reshape(-1, 3), disc, backend, gradient=True)
            assert basis.g_unit is not None
            b_mid[row] = basis.b_unit.reshape(*between.shape[:2], 3)
            g_mid[row] = basis.g_unit.reshape(*between.shape[:2], 3, 3)

        def cost(hold: np.ndarray) -> float:
            return float(resistance @ hold[list(used)] ** 2)

        def carried(a: int, b: int, pair: int, mids, within: bool) -> bool:
            """Is the hold of node a carried to node b, step by step and back, onto a hold as good as the best there?"""
            stations = [(b_unit[:, a], g_unit[:, a], bool(status[a] == FEASIBLE))]
            stations += [(b_mid[:, pair, step], g_mid[:, pair, step], within) for step in mids]
            stations.append((b_unit[:, b], g_unit[:, b], bool(status[b] == FEASIBLE)))
            at = currents[a]
            for behind, ahead in zip(stations, stations[1:], strict=False):
                moved = follow_hold(coils, target, limits, ahead[0], ahead[1], at, within_limit=ahead[2],
                                    gravity=gravity, resistivity=resistivity)
                if moved is None:
                    return False
                back = follow_hold(coils, target, limits, behind[0], behind[1], moved, within_limit=behind[2],
                                   gravity=gravity, resistivity=resistivity)
                if back is None or not (_same_hold(back, at) or abs(cost(back) - cost(at)) <= _AS_GOOD * cost(at)):
                    # The step cannot be retraced: the solve left the branch it was following.
                    return False
                at = moved
            return _same_hold(at, currents[b]) or cost(at) <= power[b] * (1 + _AS_GOOD)

        mids = range(len(fractions))
        for pair, (p, q) in enumerate(pairs):
            stop()
            within = bool(status[p] == FEASIBLE and status[q] == FEASIBLE)
            if not (carried(p, q, pair, mids, within) or carried(q, p, pair, reversed(mids), within)):
                n_jump_pairs += 1
                jump[p] = jump[q] = True

    # The steady temperature of each coil at the currents of each node, and the hottest of them.
    rise = np.full(n, np.nan)
    hottest = np.full(n, -1, dtype=np.int16)
    balanced = np.flatnonzero((status == FEASIBLE) | (status == OVER_CURRENT))
    if len(balanced) and used:
        surface = np.array([surface_area(coils[k]) for k in used])
        each = steady_rise(currents[balanced][:, list(used)] ** 2 * resistance, surface, heat)
        rise[balanced] = each.max(axis=1)
        hottest[balanced] = np.array(used)[each.argmax(axis=1)]

    return HoldMap(
        grid=grid,
        points=points,
        limits=limits,
        orientation=orientation,
        weight=float(np.linalg.norm(weight)),
        contributing=used,
        status=status.reshape(shape),
        limit_active=limit_active.reshape(shape),
        reduced_accuracy=(reduced & ~touching).reshape(shape),
        jump=jump.reshape(shape),
        currents=currents.reshape((*shape, n_coils)),
        peak_current=peak.reshape(shape),
        max_current=largest.reshape(shape),
        power=power.reshape(shape),
        time_constant=time_constant.reshape(shape),
        B=field.reshape((*shape, 3)),
        reserve=margin.reshape(shape),
        frozen_reserve=frozen.reshape(shape),
        reserve_count=reserve_count if reserve else 0,
        n_jump_pairs=n_jump_pairs,
        n_pairs=n_pairs,
        heat=heat,
        temperature_rise=rise.reshape(shape),
        hottest=hottest.reshape(shape),
    )
