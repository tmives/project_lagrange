"""Jobs: the layout search, started with one request, followed and cancelled with others."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from typing import Any, Literal, cast

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from fluxlab_api import schema as S
from fluxlab_api.convert import (
    SceneError,
    heat_from_engine,
    heat_to_engine,
    limits_from_engine,
    limits_to_engine,
    scene_from_engine,
    scene_to_engine,
    winding_report_from_engine,
)
from fluxlab_api.jobs import FINISHED, Job, JobCancelled, JobRegistry
from fluxlab_api.routes.maps import scorecard_to_wire
from fluxlab_engine import (
    DEFAULT_MAP_RESERVE_COUNT,
    KEEPOUT_TOLERANCE,
    CircularCoil,
    DesignSpace,
    LayoutEstimate,
    LayoutSpace,
    MagneticSphere,
    Opening,
    OptimiseCancelled,
    SearchProgress,
    SearchSettings,
    ShapeRange,
    Winding,
    WindingRule,
    design_key,
    has_winding_section,
    optimise_layout,
    region_grid,
    rewind,
    winding_report,
)
from fluxlab_engine import OptimisedLayout as EngineLayout
from fluxlab_engine import OptimiseResult as EngineResult
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import Scorecard as EngineScorecard
from fluxlab_engine.analysis.optimise import (
    SCORE_COLLIDES,
    SCORE_NO_BALANCE,
    SCORE_NOT_PLACED,
    SCORE_OVER_CURRENT,
    SCORE_SHORT_OF_RESERVE,
)
from fluxlab_engine.presets import CoilTemplate, eight_coil_corners, six_coil_cube

router = APIRouter(prefix="/api", tags=["jobs"])

#: islands, population, generations, polish evaluations.
EFFORT: dict[str, tuple[int, int, int, int]] = {
    "quick": (1, 24, 20, 150),
    "standard": (3, 40, 80, 600),
    "thorough": (6, 48, 160, 1200),
}

_POLL_SECONDS = 0.1
_KEEP_ALIVE_SECONDS = 10.0


def _registry(http: Request) -> JobRegistry:
    return http.app.state.jobs


def _finite(value: float) -> float | None:
    return float(value) if np.isfinite(value) else None


def _meets(card: EngineScorecard) -> Literal["all", "reserve_short", "not_covered"]:
    return cast(Any, ("all", "reserve_short", "not_covered")[int(design_key(card)[0])])


def _estimate(estimate: LayoutEstimate) -> S.OptimiseEstimate:
    tiers: tuple[tuple[float, S.Meets], ...] = (
        (SCORE_NOT_PLACED, "not_placed"), (SCORE_COLLIDES, "collides"), (SCORE_NO_BALANCE, "no_balance"),
        (SCORE_OVER_CURRENT, "over_current"), (SCORE_SHORT_OF_RESERVE, "reserve_short"))
    meets: S.Meets = "all"
    for least, name in tiers:
        if estimate.score >= least:
            meets = name
            break
    return S.OptimiseEstimate(
        meets=meets, n_positions=estimate.n_positions, n_held=estimate.n_held, n_no_balance=estimate.n_no_balance,
        worst_power_W=_finite(estimate.worst_power), mean_power_W=_finite(estimate.mean_power),
        worst_peak_A=_finite(estimate.worst_peak), n_reserve_checked=estimate.n_reserve_checked,
        n_reserve_short=estimate.n_reserve_short, violation_m=estimate.violation)


class _Search:
    """An optimise request turned into the engine's terms."""

    def __init__(self, request: S.OptimiseRequest, workers: int) -> None:
        scene = scene_to_engine(request.scene)
        self.workspace = scene.workspace
        self.target = scene.target or MagneticSphere("Ball", scene.workspace.center)
        given = [Winding.of(coil) for coil in scene.coils] or [Winding()]
        for winding in given:
            if not has_winding_section(winding.coil("Coil", (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))):
                raise SceneError(
                    "a winding has no cross-section area, so it has no resistance and the search cannot weigh "
                    "its power; give the scene's coils an inner and outer diameter and a length")
        count = request.coil_count
        first = given[0]
        wound = request.winding
        windings = [first if request.identical_coils or wound is not None else given[k % len(given)]
                    for k in range(count)]
        islands, population, generations, polish = EFFORT[request.effort]
        limits, self.heat = limits_to_engine(request.limits), heat_to_engine(request.heat)
        self.winding = wound
        rule: WindingRule | None = None
        try:
            layout = LayoutSpace(
                self.workspace, tuple(windings), request.symmetry, request.on_axis,
                tuple(Opening(o.face, o.width_m) for o in request.openings), request.min_gap_m,
                request.max_standoff_m, request.max_tilt_rad)
            self.space: LayoutSpace | DesignSpace = layout
            if wound is not None:
                rule = WindingRule.for_limits(limits, max_fill=wound.max_fill, heat=self.heat, wire=wound.wire,
                                              max_ampere_turns=wound.max_ampere_turns_A)
                kept = ShapeRange.fixed(first)
                shapes = ShapeRange(wound.inner_radius_m or kept.inner_radius, wound.build_m or kept.build,
                                    wound.length_m or kept.length)
                self.space = DesignSpace(layout, rule, shapes, wound.shapes == "per_set")
                # The winding the search starts from and the reference is built with: the scene's, in the ranges.
                inner, build, length = shapes.clip(first.inner_radius, first.outer_radius - first.inner_radius,
                                                   first.length)
                first = Winding(inner, inner + build, length, first.turns, first.fill_factor, first.current)
            self.settings = SearchSettings(
                counts=request.counts,
                limits=limits,
                heat=self.heat,
                reserve_requirement=request.reserve_requirement,
                detect_jumps=request.detect_jumps,
                fine_counts=request.fine_counts,
                islands=request.islands or islands,
                population=request.population or population,
                generations=generations if request.generations is None else request.generations,
                polish_evaluations=polish if request.polish_evaluations is None else request.polish_evaluations,
                results=request.results,
                seed=request.seed,
                workers=workers,
            )
            for counts in (request.counts, request.fine_counts):
                if counts is not None:
                    region_grid(self.workspace, self.target.radius, counts)
        except ValueError as e:
            raise SceneError(str(e)) from e
        if self.space.size == 0:
            raise SceneError("this symmetry and coil count leave nothing to vary")

        template = CoilTemplate(first.inner_radius, first.outer_radius, first.length, first.turns, first.current,
                                first.fill_factor)
        presets: dict[str, tuple[CircularCoil, ...]] = {}
        for name, build in (("Six-coil cube", six_coil_cube), ("Eight corner coils", eight_coil_corners)):
            try:
                coils = build(template, self.workspace).coils
                # With a winding rule the presets are wound for the same drivers as the layouts searched.
                presets[name] = coils if rule is None else tuple(rewind(coil, rule) for coil in coils)
            except ValueError:
                pass  # the winding does not fit around this workspace as that preset
        self.seeds = [coils for coils in (scene.coils, *presets.values()) if len(coils) == count]
        self.reference: tuple[str, tuple[CircularCoil, ...]] | None = None
        if request.reference == "cube":
            if "Six-coil cube" not in presets:
                raise SceneError("the six-coil cube does not fit around this workspace with this winding; "
                                 "compare with the scene or with nothing")
            self.reference = ("Six-coil cube", presets["Six-coil cube"])
        elif request.reference == "scene":
            if not scene.coils:
                raise SceneError("the scene has no coils to compare with")
            self.reference = ("Scene", scene.coils)

    def scene(self, coils: tuple[CircularCoil, ...]) -> S.Scene:
        return scene_from_engine(EngineScene(coils, self.workspace, self.target))

    def progress(self, at: SearchProgress, last: S.OptimiseProgress | None) -> S.OptimiseProgress:
        best, best_scene = (last.best, last.best_scene) if last is not None else (None, None)
        if at.improved and at.best is not None and at.coils is not None:
            best, best_scene = _estimate(at.best), self.scene(at.coils)
        return S.OptimiseProgress(
            stage=cast(S.SearchStage, at.stage), fraction=at.fraction, evaluations=at.evaluations, island=at.island,
            islands=self.settings.islands, generation=at.generation, generations=self.settings.generations,
            best=best, best_scene=best_scene)

    def layout(self, layout: EngineLayout, result: EngineResult) -> S.OptimisedLayout:
        check = layout.check
        inside = bool(np.any(check.keepout < -KEEPOUT_TOLERANCE))
        return S.OptimisedLayout(
            scene=self.scene(layout.coils),
            scorecard=scorecard_to_wire(layout.scorecard, inside),
            fine=None if layout.fine is None else scorecard_to_wire(layout.fine, inside),
            estimate=_estimate(layout.estimate),
            clearance=S.LayoutClearance(keepout_m=float(check.keepout.min()), openings_m=_finite(check.openings),
                                        gap_m=_finite(check.gap), ok=check.ok),
            meets=_meets(layout.scorecard),
            beats_reference=result.beats_reference(layout),
            winding=self.windings(layout.coils),
        )

    def windings(self, coils: tuple[CircularCoil, ...]) -> S.WindingReport:
        return winding_report_from_engine(winding_report(coils, self.settings.limits, self.heat),
                                          [f"c{k + 1}" for k in range(len(coils))])

    def result(self, result: EngineResult) -> S.OptimiseResult:
        reference = None
        if self.reference is not None and result.reference is not None:
            name, coils = self.reference
            reference = S.OptimiseReference(
                name=name, scene=self.scene(coils), scorecard=scorecard_to_wire(result.reference, False),
                fine=None if result.reference_fine is None else scorecard_to_wire(result.reference_fine, False),
                meets=_meets(result.reference), winding=self.windings(coils))
        settings = self.settings
        return S.OptimiseResult(
            layouts=[self.layout(layout, result) for layout in result.layouts],
            reference=reference,
            limits=limits_from_engine(settings.limits),
            heat=heat_from_engine(self.heat),
            winding=self.winding,
            reserve_requirement=settings.reserve_requirement,
            counts=settings.counts,
            fine_counts=settings.fine_counts,
            reserve_stride=settings.reserve_stride,
            reserve_count=DEFAULT_MAP_RESERVE_COUNT,
            detect_jumps=settings.detect_jumps,
            evaluations=result.evaluations,
            elapsed_ms=result.seconds * 1e3,
        )

    def run(self, job: Job, report: Callable[[Any], None]) -> S.OptimiseResult:
        last: S.OptimiseProgress | None = None

        def progress(at: SearchProgress) -> None:
            nonlocal last
            last = self.progress(at, last)
            report(last)

        try:
            found = optimise_layout(self.space, self.target, self.settings, seeds=self.seeds,
                                    reference=None if self.reference is None else self.reference[1],
                                    progress=progress, should_stop=job.should_stop)
        except OptimiseCancelled:
            raise JobCancelled from None
        return self.result(found)


def _status(registry: JobRegistry, job: Job) -> S.JobStatus:
    at = registry.snapshot(job)
    return S.JobStatus(id=at["id"], kind=at["kind"], state=at["state"], progress=at["progress"],
                       result=at["result"], error=at["error"], elapsed_ms=at["elapsed"] * 1e3)


def _job(registry: JobRegistry, job_id: str) -> Job:
    job = registry.get(job_id)
    if job is None:
        raise HTTPException(404, f"no job {job_id!r}: it never ran here, or the server has forgotten it")
    return job


@router.post("/jobs/optimise", status_code=202)
def start_optimise(request: S.OptimiseRequest, http: Request) -> S.JobStatus:
    """Start a search for coil layouts; returns at once with the job to follow.

    Design variables are the position and the axis of every coil and, with
    `winding`, the inner radius, the radial build and the length of the
    winding section, each candidate wound for the drivers: with the most
    turns of one wire gauge that fit the section and keep the coil within
    the heat limit at the current limit of the hold. A layout
    keeps every winding outside the coil keep-out and the access openings,
    with at least `min_gap_m` between windings. Layouts are ranked first on
    what they meet (a hold at every position of the lattice within the
    limits, then the force reserve), then on worst-case power. The search
    scores a layout with a bound on its hold; the layouts it returns are
    scored like a scene, by the hold map.

    The request is checked before the job starts: a scene or a combination
    of coil count and symmetry that cannot be searched is a 422, not a
    failed job. One search runs at a time; another waits as "queued".
    """
    search = _Search(request, http.app.state.optimise_workers)
    registry = _registry(http)
    return _status(registry, registry.submit("optimise", search.run))


@router.get("/jobs")
def list_jobs(http: Request) -> list[S.JobStatus]:
    """The jobs the server knows, oldest first: those waiting or running, and the last few that ended."""
    registry = _registry(http)
    return [_status(registry, job) for job in registry.jobs()]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, http: Request) -> S.JobStatus:
    """Where a job is: its state, its progress, and its result once it is done."""
    registry = _registry(http)
    return _status(registry, _job(registry, job_id))


@router.delete("/jobs/{job_id}")
def cancel_job(job_id: str, http: Request) -> S.JobStatus:
    """Cancel a job that is waiting or running; forget one that has ended.

    A running job stops within about a second: the state returned may still
    be "running", and turns "cancelled" when the work has stopped. What a
    cancelled search had found is kept in its last progress.
    """
    registry = _registry(http)
    job = _job(registry, job_id)
    status = _status(registry, job)
    if status.state in FINISHED:
        registry.remove(job_id)
        return status
    registry.cancel(job_id)
    return _status(registry, job)


@router.get(
    "/jobs/{job_id}/events",
    response_class=StreamingResponse,
    responses={200: {"description": "Server-sent events: `event: status` with a `JobStatus` as JSON in `data`",
                     "content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def job_events(job_id: str, http: Request) -> StreamingResponse:
    """Follow a job: a stream of server-sent events, one `status` event
    with the job's `JobStatus` now and one at every change, until the job
    has ended. The last event carries the result. A client that cannot
    read the stream can poll `GET /api/jobs/{id}` to the same effect.
    """
    registry = _registry(http)
    job = _job(registry, job_id)

    async def events() -> AsyncIterator[str]:
        seen = -1
        quiet = 0.0
        while True:
            version = registry.snapshot(job)["version"]
            if version != seen:
                seen, quiet = version, 0.0
                status = _status(registry, job)
                yield f"event: status\ndata: {status.model_dump_json()}\n\n"
                if status.state in FINISHED:
                    return
            elif quiet >= _KEEP_ALIVE_SECONDS:
                quiet = 0.0
                yield ": waiting\n\n"
            if await http.is_disconnected():
                return
            await asyncio.sleep(_POLL_SECONDS)
            quiet += _POLL_SECONDS

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
