"""The guided design: the smallest coils that hold the ball, within a watt budget (ADR 0007).

What is asked for. The ball held at every sampled position of the
ball-centre region, with the force reserve, such that

- no coil settles above the heat limit at any hold (always: every coil is
  wound so that the current limit of the hold is its heat limit, ADR 0006);
- the worst-case power of the hold, in the warm copper, is within the watt
  budget, if one is given: what the supply must deliver without end;
- no driver gives more than the current limit, and no coil at its heat
  limit needs more than the voltage limit to carry the largest current, if
  they are given. Where one is left open the design says what it needs
  (`wire.DriveLimits`);

and among the designs that meet all of it, the one whose windings have the
least volume.

Two choices give four modes:

==============  ============================  ================================
                identical coils               a size per coil
==============  ============================  ================================
layout kept     "size": one shape for all     "size_each": a shape for each
                coils, where they stand       set of coils the layout's own
                                              symmetry maps onto each other
layout searched "layout_then_size": the       "joint": places and shapes as
                places first, for the least   one vector, for the least
                worst-case power in the       volume. The longest search. It
                starting shape, then one      starts from the layouts given,
                shape for each layout found   each sized where it stands
==============  ============================  ================================

A kept layout is not a set of frozen centres. A coil keeps the line from
the workspace centre it is on, its axis and its standoff from the keep-out
(`design.kept_layout`); as its section changes it moves along its line, so
that a smaller coil comes in as far as it stood clear before.

Everything else is the layout search (`analysis.optimise`): the same bound
to rank with, the same hold map for what is returned, the same jobs.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from fluxlab_engine.analysis.design import DesignSpace, ShapeRange, coils_volume, kept_design
from fluxlab_engine.analysis.hold import HoldLimits
from fluxlab_engine.analysis.layout import (
    DEFAULT_MAX_STANDOFF,
    DEFAULT_MAX_TILT,
    DEFAULT_MIN_GAP,
    LayoutSpace,
    Opening,
    Winding,
)
from fluxlab_engine.analysis.optimise import (
    Candidate,
    LayoutEstimate,
    Objective,
    OptimisedLayout,
    OptimiseResult,
    SearchProgress,
    SearchSettings,
    _CardJob,
    _Crew,
    result_key,
    scored_reference,
    search_designs,
)
from fluxlab_engine.analysis.wire import DriveLimits, WindingRule
from fluxlab_engine.model.coil import DEFAULT_FILL_FACTOR, CircularCoil
from fluxlab_engine.model.scene import Workspace
from fluxlab_engine.model.target import MagneticSphere

GUIDED_MODES = ("size", "size_each", "layout_then_size", "joint")
#: The parts of a guided design a progress report names.
PHASES = ("layout", "size", "joint", "score")
#: Ranges of a winding's section [m] that a guided design searches unless others are given.
DEFAULT_SHAPES = ShapeRange((0.010, 0.050), (0.008, 0.050), (0.010, 0.070))

_SCORE_SHARE = 0.1  # of the whole that is the scorecards


@dataclass(frozen=True)
class GuidedSettings:
    """What a guided design is asked for, besides the lattice and the effort (`SearchSettings`)."""

    search_poses: bool = True  # False: the layout of the scene's coils is kept
    identical: bool = True  # False: a size for each coil (each set of coils the symmetry maps onto each other)
    power_budget: float | None = None  # [W] worst-case power of the hold in the warm copper; None: none
    drive: DriveLimits = DriveLimits()
    shapes: ShapeRange = DEFAULT_SHAPES
    max_fill: float = DEFAULT_FILL_FACTOR
    wire: str = "awg"
    # Where the layout is searched (ADR 0005):
    count: int = 8
    symmetry: str = "rot4"
    on_axis: int = 0
    openings: tuple[Opening, ...] = ()
    min_gap: float = DEFAULT_MIN_GAP
    max_standoff: float = DEFAULT_MAX_STANDOFF
    max_tilt: float = DEFAULT_MAX_TILT

    def __post_init__(self) -> None:
        if self.power_budget is not None and not (math.isfinite(self.power_budget) and self.power_budget > 0):
            raise ValueError("the watt budget must be > 0, or left open")

    @property
    def mode(self) -> str:
        """One of `GUIDED_MODES`."""
        if self.search_poses:
            return "layout_then_size" if self.identical else "joint"
        return "size" if self.identical else "size_each"


@dataclass(frozen=True, eq=False)
class GuidedProgress:
    """Where a guided design is. `fraction` runs from 0 to 1 over the whole of it."""

    phase: int  # 1-based
    phases: int
    key: str  # one of `PHASES`: what this phase does
    fraction: float
    phase_fraction: float  # 0 to 1 over this phase
    stage: str  # of the search of this phase: "search", "polish" or "score"
    evaluations: int  # designs scored so far, all phases
    island: int
    islands: int
    generation: int
    generations: int
    best: LayoutEstimate | None  # of the best design so far
    coils: tuple[CircularCoil, ...] | None  # that design
    improved: bool  # True if `best` changed since the last report


@dataclass(frozen=True, eq=False)
class GuidedResult:
    """The designs found, smallest first among those that meet the same."""

    mode: str
    result: OptimiseResult
    settings: SearchSettings  # with the goal and the budget the designs were ranked by
    symmetry: str  # of the layouts: the one searched with, or the one a kept layout has
    shapes: int  # sizes a design has: 1 for identical coils


def _sizing(settings: SearchSettings, variables: int, results: int) -> SearchSettings:
    """`settings` with an effort that fits a search over a few shape variables."""
    return replace(
        settings,
        islands=1 if variables <= 9 else min(settings.islands, 2),
        population=min(settings.population, max(12, 6 * variables)),
        generations=min(settings.generations, 20 + 4 * variables),
        polish_evaluations=min(settings.polish_evaluations, 60 * variables),
        results=results,
    )


def _work(settings: SearchSettings) -> float:
    """Designs a search with `settings` scores, about: what its share of the progress goes by."""
    return settings.islands * settings.population * (settings.generations + 1) \
        + settings.results * settings.polish_evaluations


def guided_design(workspace: Workspace, target: MagneticSphere, coils: Sequence[CircularCoil],
                  guided: GuidedSettings, settings: SearchSettings | None = None, *,
                  seeds: Sequence[Sequence[CircularCoil]] = (), reference: Sequence[CircularCoil] | None = None,
                  reference_limits: HoldLimits | None = None,
                  progress: Callable[[GuidedProgress], None] | None = None,
                  should_stop: Callable[[], bool] | None = None) -> GuidedResult:
    """Design coils for `target` in `workspace` as the module docstring describes.

    `coils` are the scene's: the layout that is kept, where it is, and
    otherwise the first of them gives the shape the layout search starts
    in (the placeholder winding if there is none). `settings` gives the
    lattice, the field floor (`limits.min_field`; its currents are not
    used), the reserve, the heat model and the effort; its goal and budget
    are replaced by those of `guided`.

    `seeds` are layouts a search of the places starts from, as in
    `optimise_layout`. `reference` is a layout to compare with, scored as
    it is wound within `reference_limits`.

    Raises ValueError if the scene cannot be designed for as asked, and
    `OptimiseCancelled` if `should_stop` says so.
    """
    settings = replace(settings or SearchSettings(), goal="volume", power_budget=guided.power_budget)
    coils = tuple(coils)
    mode = guided.mode
    rule = WindingRule(max_fill=guided.max_fill, heat=settings.heat, wire=guided.wire)
    started = time.perf_counter()
    evaluations = 0

    # The phases before the scorecards, with the share of the progress each gets: set before the first search.
    plan: list[tuple[str, float]] = []
    best: tuple[LayoutEstimate, tuple[CircularCoil, ...]] | None = None
    best_goal = ""
    shown: LayoutEstimate | None = None

    def offer(at: SearchProgress, goal: str) -> None:
        """Keep the best design the searches have reported: of the latest goal, the lowest score."""
        nonlocal best, best_goal
        if at.best is None or at.coils is None:
            return
        if best is None or goal != best_goal or at.best.score < best[0].score:
            best, best_goal = (at.best, at.coils), goal

    def tell(phase: int, key: str, phase_fraction: float, at: SearchProgress | None, searched: SearchSettings,
             done_before: int) -> None:
        nonlocal shown
        if progress is None:
            return
        phases = len(plan) + 1
        if phase <= len(plan):
            before = sum(weight for _, weight in plan[:phase - 1])
            total = sum(weight for _, weight in plan)
            fraction = (1 - _SCORE_SHARE) * (before + plan[phase - 1][1] * phase_fraction) / total
        else:
            fraction = (1 - _SCORE_SHARE) + _SCORE_SHARE * phase_fraction
        estimate, layout = best if best is not None else (None, None)
        improved = estimate is not None and estimate is not shown
        shown = estimate
        progress(GuidedProgress(
            phase, phases, key, min(max(fraction, 0.0), 1.0), phase_fraction,
            at.stage if at is not None else "score", done_before + (at.evaluations if at is not None else 0),
            at.island if at is not None else 0, searched.islands, at.generation if at is not None else 0,
            searched.generations, estimate, layout, improved))

    def search(space: DesignSpace, searched: SearchSettings, starts: Sequence[Sequence[CircularCoil]], phase: int,
               key: str, part: tuple[int, int] = (0, 1)) -> tuple[_Crew, list[Candidate]]:
        """One search; the crew is left open for what follows."""
        nonlocal evaluations
        if space.size == 0:
            raise ValueError("nothing is left to vary: give at least one dimension of the winding a range")
        crew = _Crew(Objective(space, target, searched), should_stop)
        before = evaluations

        def report(at: SearchProgress) -> None:
            offer(at, searched.goal)
            tell(phase, key, (part[0] + at.fraction) / part[1], at, searched, before)

        try:
            kept, count = search_designs(crew, seeds=starts, progress=report)
        except BaseException:
            crew.close(abandon=True)
            raise
        evaluations += count
        return crew, kept

    found: list[tuple[Objective, Candidate]] = []
    crew: _Crew | None = None
    try:
        if not guided.search_poses:
            if not coils:
                raise ValueError("the scene has no coils whose layout could be kept; search the layout too")
            space = kept_design(workspace, coils, rule, guided.shapes, not guided.identical, guided.drive,
                                guided.min_gap)
            symmetry, shapes = space.layout.symmetry, space.groups
            plan.append(("size", 1.0))
            crew, kept = search(space, _sizing(settings, space.size, settings.results), [coils], 1, "size")
            found = [(crew.objective, candidate) for candidate in kept]
        else:
            windings = (Winding.of(coils[0]) if coils else Winding(),) * guided.count
            layout = LayoutSpace(workspace, windings, guided.symmetry, guided.on_axis, guided.openings,
                                 guided.min_gap, guided.max_standoff, guided.max_tilt)
            symmetry = guided.symmetry
            if mode == "joint":
                space = DesignSpace(layout, rule, guided.shapes, True, guided.drive)
                shapes = space.groups
                # The layouts given are sized where they stand first: the joint search then starts from
                # designs that hold, and what it returns is no worse than the best of them.
                starts = [(start, x) for start in seeds if (x := space.encode(start)) is not None]
                sizing = _sizing(settings, space.size - layout.size, 1)
                if starts:
                    plan.append(("size", len(starts) * _work(sizing)))
                plan.append(("joint", _work(settings)))
                sized = []
                for k, (start, x) in enumerate(starts):
                    held = DesignSpace(layout, rule, guided.shapes, True, guided.drive,
                                       tuple(x[:layout.size].tolist()))
                    try:
                        crew, kept = search(held, sizing, [start], 1, "size", (k, len(starts)))
                    except ValueError:
                        continue  # no size of its coils stands clear: the joint search starts without it
                    sized.append(kept[0].coils)
                    crew.close()
                    crew = None
                crew, kept = search(space, settings, [*sized, *(start for start, _ in starts)], len(plan), "joint")
                found = [(crew.objective, candidate) for candidate in kept]
            else:
                shapes = 1
                searching = replace(settings, goal="power", power_budget=None)
                sizing = _sizing(settings, len(guided.shapes.varied), 1)
                plan += [("layout", _work(searching)), ("size", settings.results * _work(sizing))]
                start = windings[0]
                inner, build, length = guided.shapes.clip(start.inner_radius, start.outer_radius - start.inner_radius,
                                                          start.length)
                placing = DesignSpace(layout, rule, ShapeRange((inner, inner), (build, build), (length, length)),
                                      False, guided.drive)
                crew, layouts = search(placing, searching, seeds, 1, "layout")
                crew.close()
                crew = None
                for k, placed in enumerate(layouts):
                    space = DesignSpace(layout, rule, guided.shapes, False, guided.drive,
                                        tuple(placed.x[:layout.size].tolist()))
                    crew, kept = search(space, sizing, [placed.coils], 2, "size", (k, len(layouts)))
                    found += [(crew.objective, candidate) for candidate in kept[:1]]
                    if k + 1 < len(layouts):
                        crew.close()
                        crew = None

        # The scorecards: of each design and of the reference, on the search's lattice and on the finer one.
        assert crew is not None
        limits = [objective.limits(candidate.x) for objective, candidate in found]
        jobs: list[_CardJob] = [(candidate.coils, False, at) for (_, candidate), at in zip(found, limits, strict=True)]
        if settings.fine_counts is not None:
            jobs += [(candidate.coils, True, at) for (_, candidate), at in zip(found, limits, strict=True)]
        ahead = len(jobs)
        if reference is not None:
            within = reference_limits or settings.limits
            jobs.append((tuple(reference), False, within))
            if settings.fine_counts is not None:
                jobs.append((tuple(reference), True, within))
        last = len(plan) + 1
        tell(last, "score", 0.0, None, settings, evaluations)
        cards = crew.cards(jobs, lambda done: tell(last, "score", done / len(jobs), None, settings, evaluations))
    except BaseException:
        if crew is not None:
            crew.close(abandon=True)
        raise
    crew.close()

    designs = []
    for k, ((objective, candidate), at) in enumerate(zip(found, limits, strict=True)):
        card, supply = cards[k]
        fine = cards[len(found) + k][0] if settings.fine_counts is not None else None
        volume = coils_volume(candidate.coils)
        designs.append(OptimisedLayout(
            candidate.coils, candidate.x, objective.estimate(candidate.coils, at), card, fine,
            objective.space.check(candidate.coils), at, volume, supply, result_key(card, volume, supply, settings)))
    designs.sort(key=lambda design: design.key)
    compared = None if reference is None else scored_reference(crew, reference, cards[ahead:])
    result = OptimiseResult(tuple(designs), None if compared is None else compared.scorecard,
                            None if compared is None else compared.fine, evaluations,
                            time.perf_counter() - started, compared)
    return GuidedResult(mode, result, settings, symmetry, shapes)
