"""Maps of the hold over the ball-centre region, the layout scorecard and the workspace's regions."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar, cast

import numpy as np
from fastapi import APIRouter, Request, Response

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, heat_to_engine, limits_to_engine, region_from_engine, scene_to_engine
from fluxlab_api.encoding import MEDIA_TYPE, encode_frame, layout
from fluxlab_api.routes.compute import _frame_response, _target_properties
from fluxlab_engine import (
    KEEPOUT_TOLERANCE,
    STATUS_NAMES,
    BasisCache,
    HoldMap,
    MapCancelled,
    Statistic,
    ball_centre_region,
    has_winding_section,
    hold_map,
    keepout_clearance,
    keepout_region,
    region_grid,
    region_slice,
)
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import Scorecard as EngineScorecard

router = APIRouter(prefix="/api", tags=["maps"])

FLAG_LIMIT_ACTIVE = 1
FLAG_REDUCED_ACCURACY = 2
FLAG_JUMP = 4

#: Status of a response to a request whose client went away before the map was done (nginx's convention).
CLIENT_CLOSED_REQUEST = 499
_POLL_SECONDS = 0.1

T = TypeVar("T")


def _vec(values: np.ndarray) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in values)
    return (x, y, z)


def _bounds(lower: np.ndarray, upper: np.ndarray) -> S.Bounds:
    return S.Bounds(lower_m=_vec(lower), upper_m=_vec(upper))


def _clearances(doc: S.Scene, scene: EngineScene) -> list[S.CoilClearance]:
    clearance = keepout_clearance(scene.coils, scene.workspace)
    return [S.CoilClearance(coil_id=coil.id, clearance_m=float(c), inside_keepout=bool(c < -KEEPOUT_TOLERANCE))
            for coil, c in zip(doc.coils, clearance, strict=True)]


@router.post("/workspace/regions")
def workspace_regions(request: S.RegionsRequest) -> S.WorkspaceRegions:
    """The ball-centre region and the coil keep-out of the scene's workspace, and each coil's clearance to the keep-out.

    The ball-centre region is the workspace shrunk all round by the ball's
    radius plus the workspace's ball clearance; maps of the hold and the
    scorecard sample it. The keep-out is the workspace grown by its keep-out
    margin. Both have the workspace's shape: boxes for a box, concentric
    spheres for a sphere. A winding inside the keep-out is reported, not
    rejected.
    """
    scene = scene_to_engine(request.scene)
    region, missing = None, None
    if scene.target is None:
        missing = "the scene has no ball"
    else:
        try:
            region = region_from_engine(ball_centre_region(scene.workspace, scene.target.radius))
        except ValueError as e:
            missing = str(e)
    coils = _clearances(request.scene, scene)
    return S.WorkspaceRegions(
        ball_centre_region_m=region,
        ball_centre_region_missing=missing,
        keepout_m=region_from_engine(keepout_region(scene.workspace)),
        coils=coils,
        inside_keepout_coil_ids=[c.coil_id for c in coils if c.inside_keepout],
    )


def _statistic(statistic: Statistic, scale: float = 1.0) -> S.ScoreStatistic:
    if statistic.count == 0:
        return S.ScoreStatistic(worst=None, median=None, best=None, worst_position_m=None, count=0)

    def figure(value: float) -> float | None:
        # A coil without a steady temperature has an infinite rise, which JSON cannot carry.
        return scale * value if np.isfinite(value) else None

    return S.ScoreStatistic(worst=figure(statistic.worst), median=figure(statistic.median),
                            best=figure(statistic.best), worst_position_m=_vec(statistic.position),
                            count=statistic.count)


def scorecard_to_wire(card: EngineScorecard, inside_keepout: bool) -> S.Scorecard:
    flags: list[S.ScoreFlag] = [cast(S.ScoreFlag, flag) for flag in card.flags]
    if inside_keepout:
        flags.append("inside_keepout")
    objective = card.objective
    return S.Scorecard(
        n_positions=card.n_positions,
        n_feasible=card.n_feasible,
        n_limit_active=card.n_limit_active,
        n_over_current=card.n_over_current,
        n_no_balance=card.n_no_balance,
        n_touches_winding=card.n_touches_winding,
        n_reduced_accuracy=card.n_reduced_accuracy,
        coverage=card.coverage,
        full_coverage=card.full_coverage,
        power_W=_statistic(card.power),
        peak_current_A=_statistic(card.peak_current),
        time_constant_ms=_statistic(card.time_constant, 1e3),
        B_mag_T=_statistic(card.field),
        reserve_N=_statistic(card.reserve),
        frozen_reserve_N=_statistic(card.frozen_reserve),
        reserve_count=card.reserve_count,
        reserve_requirement_N=card.reserve_requirement,
        n_reserve_short=card.n_reserve_short,
        reserve_met=card.reserve_met,
        n_jump_positions=card.n_jump_positions,
        n_jump_pairs=card.n_jump_pairs,
        n_pairs=card.n_pairs,
        temperature_rise_K=_statistic(card.temperature_rise),
        max_rise_K=card.heat.max_rise,
        n_over_temperature=card.n_over_temperature,
        objective_W=objective if np.isfinite(objective) else None,
        flags=flags,
    )


async def run_cancellable(work: Callable[[Callable[[], bool]], T], disconnected: Callable[[], Awaitable[bool]]) -> T:
    """Run `work(should_stop)` in a thread; `should_stop` turns True once `disconnected()` does.

    A map takes seconds, and a client that edits the scene abandons the
    request it has in flight. Without this the server would finish every
    abandoned map before starting the one that is wanted.
    """
    stop = threading.Event()
    task = asyncio.ensure_future(asyncio.to_thread(work, stop.is_set))
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=_POLL_SECONDS)
            if not task.done() and not stop.is_set() and await disconnected():
                stop.set()
        return task.result()
    finally:
        stop.set()


@router.post(
    "/compute/hold-map",
    response_class=Response,
    responses=_frame_response(
        "Binary frame: JSON `HoldMapHeader` followed by float32/uint8 arrays (see fluxlab_api.encoding)"),
)
async def compute_hold_map(request: S.HoldMapRequest, http: Request) -> Response:
    """The hold solve with the ball's centre at every node of a lattice in the ball-centre region, as a binary frame.

    Per node: whether the ball is held within the limits, the peak current,
    the total copper power, the fall-away time constant, |B| at the ball, the
    steady temperature rise of the hottest coil and, if asked for, the force
    reserve. The header carries the scorecard: the
    worst and the median of each over the nodes, the counts, and the flags of
    a layout that does not hold everywhere. A slice lattice gives a map to
    draw; a volume lattice gives the scorecard of the layout. In a spherical
    workspace the lattice is bent to fill the sphere, with its outer nodes on
    the surface; `points_m` says where each node is.

    Each node is the best hold found there, continued from a neighbouring
    node so that the sign of the currents does not flicker, and neighbouring
    nodes between which the best hold changes solution branch are flagged.
    The scene's coil currents and the ball's position do not affect the
    result. If the client closes the connection, the computation stops.
    """
    scene = scene_to_engine(request.scene)
    target = scene.target
    if target is None:
        raise SceneError("the scene has no ball: add a target to map its hold")
    for coil in scene.coils:
        if coil.enabled and not has_winding_section(coil):
            raise SceneError(
                f"{coil.name}: the winding has no cross-section area, so it has no resistance and the hold "
                "solve cannot weigh its power; give it an inner and outer diameter and a length, or disable it")
    lattice = request.lattice
    try:
        region = ball_centre_region(scene.workspace, target.radius)
        if isinstance(lattice, S.RegionSlice):
            grid = region_slice(scene.workspace, target.radius, lattice.normal, lattice.offset_m, lattice.counts)
        else:
            grid = region_grid(scene.workspace, target.radius, lattice.counts)
    except ValueError as e:
        raise SceneError(str(e)) from e
    limits, heat = limits_to_engine(request.limits), heat_to_engine(request.heat)
    cache: BasisCache = http.app.state.basis_cache

    def work(should_stop: Callable[[], bool]) -> HoldMap:
        return hold_map(scene.coils, target, grid, limits, reserve=request.reserve,
                        reserve_count=request.reserve_count, reserve_stride=request.reserve_stride,
                        detect_jumps=request.detect_jumps, cache=cache, should_stop=should_stop, heat=heat)

    start = time.perf_counter()
    hits, misses = cache.hits, cache.misses
    try:
        result = await run_cancellable(work, http.is_disconnected)
    except MapCancelled:
        return Response(status_code=CLIENT_CLOSED_REQUEST)
    compute = S.FieldCompute(elapsed_ms=(time.perf_counter() - start) * 1e3, basis_hits=cache.hits - hits,
                             basis_misses=cache.misses - misses)

    keepout = _clearances(request.scene, scene)
    card = result.scorecard(request.reserve_requirement)
    flags = (result.limit_active * FLAG_LIMIT_ACTIVE + result.reduced_accuracy * FLAG_REDUCED_ACCURACY
             + result.jump * FLAG_JUMP).astype(np.uint8)

    def wire(values: np.ndarray, scale: float = 1.0) -> np.ndarray:
        return (scale * values).ravel().astype(np.float32)

    arrays = [
        ("points_m", result.points.reshape(-1, 3).astype(np.float32)),
        ("status", result.status.ravel()),
        ("flags", flags.ravel()),
        ("peak_current_A", wire(result.peak_current)),
        ("total_power_W", wire(result.power)),
        ("time_constant_ms", wire(result.time_constant, 1e3)),
        ("B_mag_T", wire(result.field)),
        ("reserve_N", wire(result.reserve)),
        ("frozen_reserve_N", wire(result.frozen_reserve)),
        ("temperature_rise_K", wire(result.temperature_rise)),
    ]
    header = S.HoldMapHeader(
        kind="hold_map",
        lattice=lattice,
        region_m=region_from_engine(region),
        bounds_m=_bounds(grid.lower, grid.upper),
        shape=list(grid.shape),
        spacing_m=_vec(grid.steps),
        limits=request.limits,
        heat=request.heat,
        orientation=result.orientation,
        target=_target_properties(target),
        active_coil_ids=[request.scene.coils[k].id for k in result.contributing],
        status_names=list(STATUS_NAMES),
        reserve_stride=request.reserve_stride,
        scorecard=scorecard_to_wire(card, any(c.inside_keepout for c in keepout)),
        keepout=keepout,
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)
