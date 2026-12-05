"""Search for coil layouts that hold the ball over the whole region at the least worst-case power (ADR 0005).

What is asked for (ADR 0003, T6): the ball held at every sampled position of
the ball-centre region within the current limit, with a force reserve of at
least half its weight in every direction, at the lowest worst-case copper
power. Layouts are ranked in that order: those that hold everywhere before
those that do not, those with the reserve before those without, then by
worst-case power (`design_key`).

How it is searched:

1. A layout is a vector of variables (`analysis.layout`). Every vector is a
   layout outside the keep-out and clear of the access openings; windings
   that run into each other are penalised.
2. The search does not use the hold solve, which takes several seconds per
   layout, but a bound on it that takes a fraction of a second
   (`analysis.quickhold`): every hold the bound reports is a real one, so a
   layout the search calls covered is covered, at no more than the power it
   reports. The force reserve is bounded the same way: a net force of the
   required size along a direction is a hold of a ball whose weight is
   shifted against that direction. Where the layout has a symmetry that
   maps the lattice onto itself, one position of each set of images is
   solved.
3. Global search: differential evolution (SciPy) from several independent
   starts ("islands"), so that the search returns layouts from different
   basins and not one layout several times.
4. Local polish: the best distinct layouts are refined with Powell's method
   (SciPy), which needs no derivatives.
5. The layouts that are returned are placed by the engine's own measure of
   the clearances and scored with the hold map itself (`analysis.holdmap`),
   the same call the layout score of a scene makes, with the force reserve
   and the jumps between solution branches. The scorecard of a returned
   layout is therefore the scorecard of its scene. A second map on a finer
   lattice shows what the search's lattice may have missed.

The score that the search minimises is one number, in tiers that never
overlap: a layout that cannot be placed, then one whose windings collide,
then one with a position without any balance, then one with a position
over the current limit, then one short of the reserve somewhere, and below
all of them the layouts that meet everything. Within the last three tiers
the score is the worst-case power in watts, as in the ranking, plus a
little of the mean power to break ties and, in the two tiers that miss a
limit, a term that grows with how far the peak currents are over it.

A second goal (ADR 0007): the least volume of the windings. The tiers are
the same with one more, a design whose worst-case power is over the watt
budget, between the one over the current limit and the one short of the
reserve. A design that meets everything scores its volume; one that does
not scores how far it is from the limit it misses, and nothing else, so
that the search first gets inside the limits and then shrinks the coils
along them. The power held against the budget is the power in the warm
copper, each coil at the temperature it settles at (`thermal.warm_power`).
Where the drivers' currents are not given but follow from the design
(`DesignSpace.drive`), every design is held against its own current limit.
"""

from __future__ import annotations

import math
import multiprocessing
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from scipy.optimize import differential_evolution, linear_sum_assignment, minimize

from fluxlab_engine.analysis.basis import compute_basis
from fluxlab_engine.analysis.copper import winding_copper
from fluxlab_engine.analysis.design import DesignSpace, coils_volume
from fluxlab_engine.analysis.hold import HoldLimits, reserve_directions
from fluxlab_engine.analysis.holdmap import (
    DEFAULT_MAP_RESERVE_COUNT,
    DEFAULT_RESERVE_REQUIREMENT,
    HoldMap,
    Scorecard,
    hold_map,
)
from fluxlab_engine.analysis.layout import LayoutCheck, LayoutSpace
from fluxlab_engine.analysis.quickhold import FEASIBLE, NO_BALANCE, quick_hold_from_basis
from fluxlab_engine.analysis.region import region_grid
from fluxlab_engine.analysis.thermal import HeatModel, surface_area, warm_power
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.scene import Workspace
from fluxlab_engine.model.target import MagneticSphere

#: Scores at and above these mark what keeps a layout from being a candidate.
SCORE_SHORT_OF_RESERVE = 1e5
SCORE_OVER_BUDGET = 5e5  # goal "volume" only
SCORE_OVER_CURRENT = 1e6
SCORE_NO_BALANCE = 2e6
SCORE_COLLIDES = 3e6
SCORE_NOT_PLACED = 4e6

_EXCESS_CAP = 10.0  # largest relative excess of a peak current over the limit that the score tells apart
_MEAN_SHARE = 0.02  # weight of the mean power beside the worst-case power, to break ties between layouts
_POWER_CAP = 5e4  # [W] the largest worst-case power the score tells apart
# Watts that one unit of mean relative excess of the peak current over the limit weighs in the
# score: of the hold, in a layout that does not hold everywhere, and of the force reserve, in one
# that holds everywhere without it. They draw the search towards the layouts that meet the limits.
_OVER_SHARE = 10.0
_SHORT_SHARE = 100.0
# Goal "volume": the score of a design that meets everything is its volume in units of 10 cm^3,
# and one unit of mean relative excess over a limit weighs this much in a tier that misses it.
_VOLUME_SCALE = 1e5
_MISS_SHARE = 1e3
_BUDGET_SLACK = 1e-9  # a power within rounding of the budget meets it
_TIE_SHARE = 0.01  # of the volume's score, added to the score of a design that misses something
GOALS = ("power", "volume")
#: What a result meets, best first: the names of the first part of `result_key`.
MEETS = ("all", "reserve_short", "over_budget", "check_short", "not_covered")
LEVEL = 1e-3  # two worst-case powers, or two volumes, closer than this, relatively, are level
#: Mean distance [m] between the matched coils of two layouts below which they count as one.
DISTINCT_DISTANCE = 0.010
_POLL_SECONDS = 0.1
# SciPy has no type stubs, and its defaults (a string, an integer) are not the types it accepts.
_evolve: Any = differential_evolution


class OptimiseCancelled(Exception):
    """Raised by `optimise_layout` when its `should_stop` callback asks it to stop."""


@dataclass(frozen=True)
class SearchSettings:
    """What the search asks of a layout, and how hard it looks.

    The work is about `islands` x `population` x (`generations` + 1) layouts
    in the global search and `results` x `polish_evaluations` in the polish.
    """

    counts: tuple[int, int, int] = (5, 5, 5)  # lattice over the ball-centre region
    limits: HoldLimits = HoldLimits()
    reserve_requirement: float = DEFAULT_RESERVE_REQUIREMENT  # multiples of the ball's weight; 0: not asked for
    reserve_stride: int = 2  # the reserve is checked at every such node along each axis
    detect_jumps: bool = True  # in the scorecards of the returned layouts
    fine_counts: tuple[int, int, int] | None = (7, 7, 7)  # lattice of the check of the returned layouts; None: none
    islands: int = 4
    population: int = 32
    generations: int = 40
    polish_evaluations: int = 200
    results: int = 3
    seed: int = 0
    workers: int = 0  # processes that evaluate layouts; 0: in this process
    # For the coil temperatures of the scorecards and the warm power of the watt budget. It does
    # not steer a search for the least power.
    heat: HeatModel = HeatModel()
    goal: str = "power"  # "power": least worst-case power; "volume": least volume of the windings (ADR 0007)
    # [W] goal "volume": the worst-case power of the hold in the warm copper stays within it; None: no budget
    power_budget: float | None = None

    def __post_init__(self) -> None:
        if self.goal not in GOALS:
            raise ValueError(f"unknown goal {self.goal!r}; expected one of {', '.join(GOALS)}")
        if self.power_budget is not None:
            if self.goal != "volume":
                raise ValueError("a watt budget goes with the goal of least volume")
            if not (math.isfinite(self.power_budget) and self.power_budget > 0):
                raise ValueError("the watt budget must be > 0")
        if len(self.counts) != 3 or min(self.counts) < 1:
            raise ValueError("the lattice has three counts >= 1")
        if self.fine_counts is not None and (len(self.fine_counts) != 3 or min(self.fine_counts) < 1):
            raise ValueError("the lattice of the check has three counts >= 1")
        if not (math.isfinite(self.reserve_requirement) and self.reserve_requirement >= 0):
            raise ValueError("the reserve requirement must be >= 0")
        for label, value, least in (("reserve stride", self.reserve_stride, 1), ("islands", self.islands, 1),
                                    ("population", self.population, 5), ("generations", self.generations, 0),
                                    ("polish evaluations", self.polish_evaluations, 0), ("results", self.results, 1),
                                    ("workers", self.workers, 0)):
            if value < least:
                raise ValueError(f"{label} must be >= {least}")


@dataclass(frozen=True)
class LayoutEstimate:
    """What the search knows of a layout: a bound on its hold (`analysis.quickhold`).

    Counts are over all positions of the lattice. A position counted as held
    is held; one counted as not held may be held all the same.
    """

    score: float  # what the search minimises; see the module docstring
    placed: bool  # False: an access opening leaves a coil no place
    violation: float  # [m] by how much windings miss the least gap between them, summed
    n_positions: int
    n_held: int
    n_no_balance: int
    worst_power: float  # [W] over the positions with a balance; NaN if none
    mean_power: float  # [W]
    worst_peak: float  # [A]; over the limit, an estimate of the current limit the layout would need
    n_reserve_checked: int  # positions at which the reserve was checked; 0 if the layout does not hold everywhere
    n_reserve_short: int  # of those, positions where the reserve was not found in some direction
    volume: float = math.nan  # [m^3] of the windings; NaN if the layout is not placed
    # [W] worst-case power of the hold in the warm copper, over the positions held; NaN if none is, inf
    # if a coil has no steady temperature at one
    supply_power: float = math.nan
    max_current: float = math.nan  # [A] the current limit its holds were held against

    @property
    def full_coverage(self) -> bool:
        return self.placed and self.violation == 0 and self.n_positions > 0 and self.n_held == self.n_positions

    @property
    def meets(self) -> bool:
        """True if the search found the layout to hold everywhere with the reserve."""
        return self.score < SCORE_SHORT_OF_RESERVE


class Objective:
    """The search's score of a layout of `space` for `target`."""

    def __init__(self, space: LayoutSpace | DesignSpace, target: MagneticSphere, settings: SearchSettings) -> None:
        self.space, self.target, self.settings = space, target, settings
        grid = region_grid(space.workspace, target.radius, settings.counts)
        points = grid.points().reshape(-1, 3)
        self.n_positions = len(points)
        shape = grid.shape
        index = np.indices(shape).reshape(3, -1)
        checked = np.all([(index[axis] % settings.reserve_stride == 0) | (shape[axis] == 1) for axis in range(3)],
                         axis=0)
        reserve_nodes = np.flatnonzero(checked) if settings.reserve_requirement > 0 else np.zeros(0, dtype=int)
        # A commanded ball does not turn with the layout's symmetry.
        if target.is_free:
            hold, self.hold_weight = space.representatives(points)
            reserve, self.reserve_weight = space.representatives(points[reserve_nodes])
        else:
            hold, self.hold_weight = np.arange(len(points)), np.ones(len(points), dtype=int)
            reserve, self.reserve_weight = np.arange(len(reserve_nodes)), np.ones(len(reserve_nodes), dtype=int)
        self.points = np.concatenate([points[hold], points[reserve_nodes[reserve]]])
        self.n_hold = len(hold)
        self.weight = target.weight()
        self.directions = reserve_directions(DEFAULT_MAP_RESERVE_COUNT)

    def __call__(self, x) -> float:
        return self.evaluate(x).score

    def limits(self, x=None) -> HoldLimits:
        """The limits the design `x` is held against: those of the settings,
        or where the drivers' currents follow from the design, its own."""
        space = self.space
        if x is not None and isinstance(space, DesignSpace) and space.drive is not None:
            return space.limits_of(x, self.settings.limits.min_field)
        return self.settings.limits

    def evaluate(self, x) -> LayoutEstimate:
        nan = math.nan
        n = self.n_positions
        coils = self.space.decode(x)
        if coils is None:
            return LayoutEstimate(SCORE_NOT_PLACED, False, 0.0, n, 0, 0, nan, nan, nan, 0, 0)
        violation = self.space.violation(x)
        assert violation is not None
        if violation > 0:
            return LayoutEstimate(SCORE_COLLIDES + 1e5 * violation, True, violation, n, 0, 0, nan, nan, nan, 0, 0,
                                  coils_volume(coils))
        return self.estimate(coils, self.limits(x))

    def estimate(self, coils: Sequence[CircularCoil], limits: HoldLimits | None = None) -> LayoutEstimate:
        """The bound for coils that are placed and do not collide, held against `limits` (default: the settings')."""
        limits = limits or self.settings.limits
        by_volume = self.settings.goal == "volume"
        b = np.zeros((len(coils), len(self.points), 3))
        g = np.zeros((len(coils), len(self.points), 3, 3))
        for row, coil in enumerate(coils):
            basis = compute_basis(coil, self.points, gradient=True)
            assert basis.g_unit is not None
            b[row], g[row] = coil.turns * basis.b_unit, coil.turns * basis.g_unit
        resistance = np.array([winding_copper(coil, 0.0).resistance for coil in coils])
        moment, direction = self.target.moment, self.target.moment_direction
        hold = quick_hold_from_basis(b[:, :self.n_hold], g[:, :self.n_hold], resistance, moment, self.weight,
                                     limits, direction)
        weight, n = self.hold_weight, self.n_positions
        held = hold.status == FEASIBLE
        n_held = int(weight[held].sum())
        n_none = int(weight[hold.status == NO_BALANCE].sum())
        solved = hold.solved
        worst_power = float(hold.power[solved].max()) if solved.any() else math.nan
        mean_power = float((hold.power[solved] * weight[solved]).sum() / weight[solved].sum()) if solved.any() \
            else math.nan
        worst_peak = float(hold.peak_current[solved].max()) if solved.any() else math.nan
        volume = coils_volume(coils)
        supply = math.nan
        if held.any():
            surface = np.array([surface_area(coil) for coil in coils])
            supply = float(warm_power(hold.currents[held] ** 2 * resistance, surface, self.settings.heat)
                           .sum(axis=1).max())

        def excess(peak: np.ndarray) -> np.ndarray:
            over = np.nan_to_num(peak / limits.max_current - 1.0, nan=_EXCESS_CAP)
            return np.clip(over, 0.0, _EXCESS_CAP)

        def scored(score: float, checked: int = 0, short: int = 0) -> LayoutEstimate:
            return LayoutEstimate(score, True, 0.0, n, n_held, n_none, worst_power, mean_power, worst_peak,
                                  checked, short, volume, supply, limits.max_current)

        if n_none:
            return scored(SCORE_NO_BALANCE + 1e5 * n_none / n)
        # Among designs that miss by the same, the smaller: a search on a plateau still has a slope.
        tie = _TIE_SHARE * _VOLUME_SCALE * volume
        ranked = min(worst_power + _MEAN_SHARE * mean_power, _POWER_CAP)
        if n_held < n:
            over = float((excess(hold.peak_current) * weight * ~held).sum()) / n
            return scored(SCORE_OVER_CURRENT + (_MISS_SHARE * over + tie if by_volume else ranked + _OVER_SHARE * over))
        budget = self.settings.power_budget
        if by_volume and budget is not None and not supply <= budget * (1 + _BUDGET_SLACK):
            return scored(SCORE_OVER_BUDGET + _MISS_SHARE * min(supply / budget - 1.0, _EXCESS_CAP) + tie)
        met = _VOLUME_SCALE * volume if by_volume else ranked
        if len(self.reserve_weight) == 0:
            return scored(met)
        # A net force of the required size along a direction is the hold of
        # a ball whose weight is shifted against that direction.
        w = float(np.linalg.norm(self.weight))
        brief = limits.for_reserve()  # the reserve is taken within the peak current
        short = np.zeros(len(self.reserve_weight), dtype=bool)
        missing = 0.0
        for along in self.directions:
            shifted = self.weight - self.settings.reserve_requirement * w * along
            pushed = quick_hold_from_basis(b[:, self.n_hold:], g[:, self.n_hold:], resistance, moment, shifted,
                                           brief, direction)
            lacking = pushed.status != FEASIBLE
            short |= lacking
            over = np.clip(np.nan_to_num(pushed.peak_current / brief.max_current - 1.0, nan=_EXCESS_CAP),
                           0.0, _EXCESS_CAP)
            missing += float((over * self.reserve_weight * lacking).sum())
        checked = int(self.reserve_weight.sum())
        n_short = int(self.reserve_weight[short].sum())
        if n_short:
            missing /= checked * len(self.directions)
            return scored(SCORE_SHORT_OF_RESERVE
                          + (_MISS_SHARE * missing + tie if by_volume else ranked + _SHORT_SHARE * missing),
                          checked, n_short)
        return scored(met, checked, 0)


def design_key(card: Scorecard) -> tuple[float, float]:
    """Sort key of a layout's scorecard for the search, smaller is better.

    First what the layout meets: 0 if it holds at every position and has the
    force reserve wherever that was evaluated, 1 if it holds everywhere but
    is short of the reserve somewhere, 2 if it does not hold everywhere.
    Then the worst-case power (`Scorecard.objective`). Among layouts that do
    not hold everywhere this is the ranking of `Scorecard.rank_key` with
    `prefer_coverage`: the worst-case power, counting a position over the
    current limit with its least power ignoring the limit.
    """
    met = 2.0 if not card.full_coverage else 1.0 if card.n_reserve_short else 0.0
    return (met, card.objective)


def layout_distance(a: Sequence[CircularCoil], b: Sequence[CircularCoil], workspace: Workspace) -> float:
    """How far apart two layouts are [m]: the coils of one are matched to
    those of the other, and the distance between matched centres plus the
    angle between their axes times the coil's outer radius is averaged.

    Which coil is which does not count, nor does the sense of an axis, nor
    a mirror image or quarter turn of the whole layout that maps the
    workspace onto itself and keeps the vertical. Infinite for layouts of
    different coil counts.
    """
    if len(a) != len(b):
        return math.inf
    if len(a) == 0:
        return 0.0
    centre = workspace.center
    maps = [np.diag([sx, sy, 1.0]) for sx in (1.0, -1.0) for sy in (1.0, -1.0)]
    if abs(workspace.size[0] - workspace.size[1]) <= 1e-9 * workspace.size[0]:
        quarter = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        maps += [m @ quarter for m in maps]
    pa = np.array([coil.pose.position - centre for coil in a])
    aa = np.array([coil.axis for coil in a])
    pb = np.array([coil.pose.position - centre for coil in b])
    ab = np.array([coil.axis for coil in b])
    radius = np.array([coil.outer_radius for coil in a])
    best = math.inf
    for m in maps:
        apart = np.linalg.norm(pa[:, None, :] - (pb @ m.T)[None, :, :], axis=2)
        angle = np.arccos(np.clip(np.abs(aa @ (ab @ m.T).T), 0.0, 1.0))
        cost = apart + radius[:, None] * angle
        rows, columns = linear_sum_assignment(cost)
        best = min(best, float(cost[rows, columns].mean()))
    return best


def result_key(card: Scorecard, volume: float, supply_power: float, settings: SearchSettings,
               fine: Scorecard | None = None) -> tuple[float, float]:
    """Sort key of a scored design for the goal of `settings`, smaller is better.

    Goal "power": `design_key`. Goal "volume": first what the design meets
    (an index into `MEETS`: everything; all but the force reserve; a hold
    everywhere, over the watt budget; a hold at every position of the
    search's lattice but not of the finer one of the check, `fine`; not a
    hold everywhere), then the volume of its windings.

    The check counts for the volume because the least volume is found by
    shrinking the coils until the positions sampled are only just held: a
    position between them that is harder to hold is then not held.
    """
    if settings.goal != "volume":
        met, power = design_key(card)
        return (0.0 if met == 0 else 1.0 if met == 1 else 4.0, power)
    budget = settings.power_budget
    if not card.full_coverage:
        met = 4.0
    elif fine is not None and not fine.full_coverage:
        met = 3.0
    elif budget is not None and not supply_power <= budget * (1 + _BUDGET_SLACK):
        met = 2.0
    else:
        met = 1.0 if card.n_reserve_short else 0.0
    return (met, volume)


def map_supply_power(coils: Sequence[CircularCoil], found: HoldMap, heat: HeatModel | None = None) -> float:
    """Worst-case power [W] of the holds of a map in the warm copper: at each
    held position every coil at the temperature it settles at with its
    current there, summed, and the largest over the positions. NaN if no
    position is held, infinite if a coil has no steady temperature at one."""
    held = found.feasible.ravel()
    used = list(found.contributing)
    if not held.any() or not used:
        return math.nan
    currents = found.currents.reshape(-1, len(coils))[held][:, used]
    resistance = np.array([winding_copper(coils[k], 0.0).resistance for k in used])
    surface = np.array([surface_area(coils[k]) for k in used])
    return float(warm_power(currents**2 * resistance, surface, heat or found.heat).sum(axis=1).max())


@dataclass(frozen=True, eq=False)
class OptimisedLayout:
    """A layout the search returns."""

    coils: tuple[CircularCoil, ...]
    x: np.ndarray  # its variables in the search's space
    estimate: LayoutEstimate  # what the search knew of it
    scorecard: Scorecard  # of the hold map of `coils` on the search's lattice
    fine: Scorecard | None  # of the map on the finer lattice (no reserve, no jumps); None if not asked for
    check: LayoutCheck
    limits: HoldLimits = HoldLimits()  # what its holds were held against: the settings', or its own (ADR 0007)
    volume: float = math.nan  # [m^3] of its windings
    supply_power: float = math.nan  # [W] `map_supply_power` of the map on the search's lattice
    key: tuple[float, float] = (math.inf, math.inf)  # `result_key`: what it is ranked on

    @property
    def meets(self) -> str:
        """What it meets: one of `MEETS`."""
        return MEETS[int(self.key[0])]


@dataclass(frozen=True, eq=False)
class ScoredReference:
    """The layout the results are compared with, scored like them."""

    scorecard: Scorecard
    fine: Scorecard | None
    volume: float
    supply_power: float
    key: tuple[float, float]

    @property
    def meets(self) -> str:
        return MEETS[int(self.key[0])]


@dataclass(frozen=True, eq=False)
class OptimiseResult:
    """Layouts found, best first by `result_key`."""

    layouts: tuple[OptimisedLayout, ...]
    reference: Scorecard | None  # of the layout to compare with, on the search's lattice
    reference_fine: Scorecard | None
    evaluations: int  # layouts the search scored
    seconds: float
    scored_reference: ScoredReference | None = None  # the reference with what it is ranked on

    def beats_reference(self, layout: OptimisedLayout) -> bool | None:
        """True if `layout` ranks before the reference: it meets more, or it
        meets the same at a worst-case power (goal "volume": a volume) lower
        by more than one part in a thousand (the reference found again by
        the search does not beat itself). None without a reference."""
        if self.reference is None:
            return None
        if self.scored_reference is not None:
            met, value = layout.key
            reference_met, reference_value = self.scored_reference.key
        else:
            met, value = design_key(layout.scorecard)
            reference_met, reference_value = design_key(self.reference)
        return met < reference_met or (met == reference_met and value < reference_value * (1 - LEVEL))


@dataclass(frozen=True, eq=False)
class SearchProgress:
    """Where a search is. `fraction` runs from 0 to 1 over the whole of it."""

    stage: str  # "search", "polish" or "score"
    fraction: float
    evaluations: int
    island: int  # 1-based, during "search"; 0 otherwise
    generation: int
    best: LayoutEstimate | None  # of the best layout so far
    coils: tuple[CircularCoil, ...] | None  # that layout
    improved: bool  # True if `best` changed since the last report


def score_design(coils: Sequence[CircularCoil], target: MagneticSphere, workspace: Workspace,
                 settings: SearchSettings, fine: bool = False,
                 limits: HoldLimits | None = None) -> tuple[Scorecard, float]:
    """The scorecard a returned layout is ranked on, and `map_supply_power`
    of the same map: the hold map of `coils` on the search's lattice with the
    reserve and, if the settings ask for them, the jumps. With `fine`, the
    map on the finer lattice of the check, without either. `limits` are
    those of the settings unless given."""
    limits = limits or settings.limits
    if fine:
        assert settings.fine_counts is not None
        grid = region_grid(workspace, target.radius, settings.fine_counts)
        found = hold_map(coils, target, grid, limits, detect_jumps=False, heat=settings.heat)
    else:
        grid = region_grid(workspace, target.radius, settings.counts)
        found = hold_map(coils, target, grid, limits, reserve=settings.reserve_requirement > 0,
                         reserve_count=DEFAULT_MAP_RESERVE_COUNT, reserve_stride=settings.reserve_stride,
                         detect_jumps=settings.detect_jumps, heat=settings.heat)
    return found.scorecard(settings.reserve_requirement), map_supply_power(coils, found, settings.heat)


def score_layout(coils: Sequence[CircularCoil], target: MagneticSphere, workspace: Workspace,
                 settings: SearchSettings, fine: bool = False) -> Scorecard:
    """The scorecard of `score_design`."""
    return score_design(coils, target, workspace, settings, fine)[0]


# What a worker process holds: the objective of the search it belongs to.
_objective: Objective | None = None


def _start_worker(space: LayoutSpace | DesignSpace, target: MagneticSphere, settings: SearchSettings) -> None:
    global _objective
    _objective = Objective(space, target, settings)


def _score_task(x: np.ndarray) -> float:
    assert _objective is not None
    return _objective(x)


def _polish(objective: Objective, x: np.ndarray, evaluations: int) -> tuple[np.ndarray, float, int]:
    lower, upper = objective.space.bounds
    start = float(objective(x))
    if evaluations <= 0:
        return x, start, 1
    found = minimize(objective, x, method="Powell", bounds=list(zip(lower, upper, strict=True)),
                     options={"maxfev": evaluations, "xtol": 1e-4, "ftol": 1e-6})
    polished = np.clip(np.asarray(found.x, dtype=float), lower, upper)
    value = float(objective(polished))
    count = int(found.nfev) + 2
    return (polished, value, count) if value < start else (x, start, count)


def _polish_task(args: tuple[np.ndarray, int]) -> tuple[np.ndarray, float, int]:
    assert _objective is not None
    return _polish(_objective, *args)


#: A layout to score: its coils, whether on the finer lattice, and the limits it is held against.
_CardJob = tuple[tuple[CircularCoil, ...], bool, HoldLimits]


def _card_task(args: _CardJob) -> tuple[Scorecard, float]:
    assert _objective is not None
    coils, fine, limits = args
    return score_design(coils, _objective.target, _objective.space.workspace, _objective.settings, fine, limits)


class _Crew:
    """The processes that do the work of one objective, or none: then the
    work is done here. Polls `should_stop` and abandons the work with
    `OptimiseCancelled`."""

    def __init__(self, objective: Objective, should_stop: Callable[[], bool] | None = None) -> None:
        self.objective, self.should_stop = objective, should_stop
        self.pool = None
        if objective.settings.workers > 0:
            # Fresh interpreters: the caller may be a server with threads, which a fork would copy half of.
            self.pool = multiprocessing.get_context("spawn").Pool(
                objective.settings.workers, _start_worker, (objective.space, objective.target, objective.settings))

    def stop(self) -> None:
        if self.should_stop is not None and self.should_stop():
            raise OptimiseCancelled

    def run(self, task: Callable, here: Callable, items: list, each: Callable[[int], None] | None = None) -> list:
        """`task` of every item in the workers, or `here` of it in this process, in order."""
        self.stop()
        if self.pool is None:
            out = []
            for k, item in enumerate(items):
                out.append(here(item))
                self.stop()
                if each is not None:
                    each(k + 1)
            return out
        pending = [self.pool.apply_async(task, (item,)) for item in items]
        reported = 0
        while True:
            done = sum(result.ready() for result in pending)
            if each is not None and done > reported:
                reported = done
                each(done)
            if done == len(pending):
                return [result.get() for result in pending]
            self.stop()
            time.sleep(_POLL_SECONDS)

    def cards(self, jobs: list[_CardJob], each: Callable[[int], None] | None = None) -> list[tuple[Scorecard, float]]:
        """`score_design` of every job."""
        objective = self.objective
        return self.run(_card_task, lambda job: score_design(job[0], objective.target, objective.space.workspace,
                                                              objective.settings, job[1], job[2]), jobs, each)

    def close(self, abandon: bool = False) -> None:
        if self.pool is None:
            return
        if abandon:
            self.pool.terminate()
        else:
            self.pool.close()
        self.pool.join()
        self.pool = None


@dataclass(frozen=True, eq=False)
class Candidate:
    """A design a search ends on, before it is scored with the hold map."""

    x: np.ndarray  # its variables in the search's space
    coils: tuple[CircularCoil, ...]  # placed by the engine's own measure of the clearances
    score: float  # the search's score of it


def search_designs(crew: _Crew, *, seeds: Sequence[Sequence[CircularCoil]] = (),
                   progress: Callable[[SearchProgress], None] | None = None) -> tuple[list[Candidate], int]:
    """The global search and the polish of `optimise_layout` for the
    objective of `crew`: the distinct designs it ends on, best first by the
    search's score, and the number of designs scored. `progress` gets
    fractions from 0 to 1 over this part alone."""
    objective = crew.objective
    space, settings = objective.space, objective.settings
    lower, upper = space.bounds
    evaluations = 0
    archive: list[tuple[float, np.ndarray]] = []
    best_score = math.inf
    best_x: np.ndarray | None = None
    best_estimate: LayoutEstimate | None = None
    best_coils: tuple[CircularCoil, ...] | None = None
    reported_score = math.inf
    reported_fraction = 0.0
    searching = 8 / 9 if settings.generations else 0.0
    total_generations = settings.islands * (settings.generations + 1)

    def report(stage: str, fraction: float, island: int = 0, generation: int = 0) -> None:
        nonlocal best_estimate, best_coils, reported_score, reported_fraction
        if progress is None:
            return
        reported_fraction = min(max(fraction, reported_fraction), 1.0)
        improved = best_x is not None and best_score < reported_score
        if improved:
            assert best_x is not None
            best_estimate, best_coils = objective.evaluate(best_x), space.decode(best_x)
            reported_score = best_score
        progress(SearchProgress(stage, reported_fraction, evaluations, island, generation,
                                best_estimate, best_coils, improved))

    def note(xs: list[np.ndarray], scores: list[float]) -> None:
        nonlocal evaluations, best_score, best_x
        evaluations += len(xs)
        for x, score in zip(xs, scores, strict=True):
            archive.append((score, x))
            if score < best_score:
                best_score, best_x = score, x

    encoded = [x for x in (space.encode(coils) for coils in seeds) if x is not None]

    def mapper(_, candidates) -> list[float]:
        xs = [np.array(x, dtype=float) for x in candidates]
        scores = [float(score) for score in crew.run(_score_task, objective, xs)]
        note(xs, scores)
        return scores

    def search(island: int) -> None:
        rng = np.random.default_rng([settings.seed, island])
        population = rng.uniform(lower, upper, size=(settings.population, space.size))
        if island == 0:
            for k, x in enumerate(encoded[:settings.population]):
                population[k] = x
        generation = 0

        # SciPy passes the state of the search only to a callback with exactly this parameter.
        def each_generation(intermediate_result=None) -> None:
            nonlocal generation
            done = island * (settings.generations + 1) + generation + 1
            report("search", searching * done / total_generations, island + 1, generation)
            generation += 1

        _evolve(objective, list(zip(lower, upper, strict=True)), maxiter=settings.generations, init=population,
                tol=0.0, atol=0.0, rng=rng, polish=False, updating="deferred", workers=mapper,
                callback=each_generation)
        if generation <= settings.generations:
            # The last generation, or the only one: SciPy does not call back after it.
            generation = settings.generations
            each_generation()

    for island in range(settings.islands):
        search(island)

    # The best layouts that are not each other, best first.
    archive.sort(key=lambda entry: entry[0])
    chosen: list[tuple[float, np.ndarray, tuple[CircularCoil, ...]]] = []
    for score, x in archive:
        if len(chosen) >= settings.results or score >= SCORE_COLLIDES:
            break
        coils = space.decode(x)
        assert coils is not None
        if all(layout_distance(coils, other, space.workspace) >= DISTINCT_DISTANCE for _, _, other in chosen):
            chosen.append((score, x, coils))
    if not chosen:
        raise ValueError(
            "the search found no layout whose coils are clear of each other and of the access openings; "
            "use fewer or smaller coils, a larger standoff, or smaller openings")

    def polishing(done: int) -> None:
        report("polish", searching + (1 - searching) * done / len(chosen))

    report("polish", searching)
    polished = crew.run(_polish_task, lambda args: _polish(objective, *args),
                        [(x, settings.polish_evaluations) for _, x, _ in chosen], polishing)
    kept: list[Candidate] = []
    for x, score, count in sorted(polished, key=lambda entry: entry[1]):
        note([x], [score])
        evaluations += count - 1
        coils = space.decode(x, exact=True)
        assert coils is not None
        if all(layout_distance(coils, other.coils, space.workspace) >= DISTINCT_DISTANCE for other in kept):
            kept.append(Candidate(x, coils, score))
    report("polish", 1.0)  # with what the polish improved
    return kept, evaluations


def scored_reference(crew: _Crew, reference: Sequence[CircularCoil], cards: list[tuple[Scorecard, float]],
                     ) -> ScoredReference:
    """The reference from its cards: on the search's lattice and, if there is one, on the finer."""
    settings = crew.objective.settings
    card, supply = cards[0]
    fine = cards[1][0] if len(cards) > 1 else None
    volume = coils_volume(reference)
    return ScoredReference(card, fine, volume, supply, result_key(card, volume, supply, settings, fine))


def optimise_layout(space: LayoutSpace | DesignSpace, target: MagneticSphere, settings: SearchSettings | None = None, *,
                    seeds: Sequence[Sequence[CircularCoil]] = (), reference: Sequence[CircularCoil] | None = None,
                    progress: Callable[[SearchProgress], None] | None = None,
                    should_stop: Callable[[], bool] | None = None) -> OptimiseResult:
    """Search `space` for layouts that hold `target` over the ball-centre
    region, as the module docstring describes.

    With a `DesignSpace` the shapes of the windings are searched together
    with the places of the coils, each candidate wound by the space's rule
    (`analysis.design`); the limits of `settings` are then those the coils
    are wound for.

    `seeds` are layouts the first island starts with among its random ones,
    where they are layouts of the space (`LayoutSpace.encode`); the others
    are ignored. `reference` is a layout to compare the results with: it is
    scored like them.

    `progress` is called after every generation of the search and every
    step after it. `should_stop` is polled about ten times a second; if it
    returns True the search is abandoned with `OptimiseCancelled`.

    The result is reproducible: the same arguments give the same layouts,
    whatever the number of workers.
    """
    settings = settings or SearchSettings()
    if isinstance(space, DesignSpace) and space.drive is None and (
            settings.limits.max_current != space.rule.continuous_current
            or settings.limits.reserve_current != space.rule.peak):
        raise ValueError("the current limits of the search are not those the coils are wound for")
    started = time.perf_counter()
    objective = Objective(space, target, settings)
    crew = _Crew(objective, should_stop)
    share = 0.9  # of the whole that is the search and the polish; the rest is the scorecards
    last: SearchProgress | None = None

    def searching(at: SearchProgress) -> None:
        nonlocal last
        last = replace(at, fraction=share * at.fraction)
        if progress is not None:
            progress(last)

    try:
        kept, evaluations = search_designs(crew, seeds=seeds, progress=searching)

        # The scorecards: of each layout and of the reference, on the search's lattice and on the finer one.
        limits = [objective.limits(candidate.x) for candidate in kept]
        jobs: list[_CardJob] = [(candidate.coils, False, at) for candidate, at in zip(kept, limits, strict=True)]
        if settings.fine_counts is not None:
            jobs += [(candidate.coils, True, at) for candidate, at in zip(kept, limits, strict=True)]
        ahead = len(jobs)
        if reference is not None:
            jobs.append((tuple(reference), False, settings.limits))
            if settings.fine_counts is not None:
                jobs.append((tuple(reference), True, settings.limits))

        def scoring(done: int) -> None:
            if progress is not None:
                best, coils = (last.best, last.coils) if last is not None else (None, None)
                progress(SearchProgress("score", share + (1 - share) * done / len(jobs), evaluations, 0, 0,
                                        best, coils, False))

        scoring(0)
        cards = crew.cards(jobs, scoring)
    except BaseException:
        crew.close(abandon=True)
        raise
    crew.close()

    layouts = []
    for k, (candidate, at) in enumerate(zip(kept, limits, strict=True)):
        card, supply = cards[k]
        fine = cards[len(kept) + k][0] if settings.fine_counts is not None else None
        volume = coils_volume(candidate.coils)
        layouts.append(OptimisedLayout(
            candidate.coils, candidate.x, objective.estimate(candidate.coils, at), card, fine,
            space.check(candidate.coils), at, volume, supply, result_key(card, volume, supply, settings, fine)))
    layouts.sort(key=lambda layout: layout.key)
    compared = None if reference is None else scored_reference(crew, reference, cards[ahead:])
    return OptimiseResult(tuple(layouts), None if compared is None else compared.scorecard,
                          None if compared is None else compared.fine, evaluations,
                          time.perf_counter() - started, compared)


def with_workers(settings: SearchSettings, workers: int) -> SearchSettings:
    """`settings` with another number of worker processes."""
    return replace(settings, workers=workers)
