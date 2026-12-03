from __future__ import annotations

import time

import numpy as np
from fastapi import APIRouter, Request, Response

from fluxlab_api import schema as S
from fluxlab_api.convert import (
    SceneError,
    box_from_engine,
    box_to_engine,
    coil_indices,
    coil_to_engine,
    plane_from_engine,
    plane_to_engine,
    scene_to_engine,
)
from fluxlab_api.encoding import MEDIA_TYPE, encode_frame, layout
from fluxlab_engine import (
    BasisCache,
    BoxGrid,
    FieldSample,
    LineEnd,
    MagneticSphere,
    PlaneGrid,
    SeedStatus,
    TabulatedField,
    TargetForce,
    bore_seeds,
    default_trace_bounds,
    evaluate,
    on_axis_profile,
    probe,
    target_force,
    trace_field_lines,
)
from fluxlab_engine.assumptions import ACCURACY_TARGET, FIELD_LINE_ACCURACY_TARGET

router = APIRouter(prefix="/api", tags=["compute"])

MASK_INSIDE_WINDING = 1
MASK_REDUCED_ACCURACY = 2
# Force frames: bit 0 means the ball would touch a winding there.
MASK_TOUCHES_WINDING = 1
MASK_ORIENTATION_UNDEFINED = 4

# Wire names of the engine's codes, in code order.
LINE_END_NAMES: dict[LineEnd, S.LineEndName] = {
    LineEnd.BOUNDS: "bounds", LineEnd.WINDING: "winding", LineEnd.CLOSED: "closed",
    LineEnd.LENGTH_LIMIT: "length_limit", LineEnd.FIELD_NULL: "field_null",
}
SEED_STATUS_NAMES: dict[SeedStatus, S.SeedStatusName] = {
    SeedStatus.TRACED: "traced", SeedStatus.INSIDE_WINDING: "inside_winding",
    SeedStatus.OUTSIDE_BOUNDS: "outside_bounds", SeedStatus.NO_FIELD: "no_field",
}


def _target_properties(target: MagneticSphere) -> S.TargetProperties:
    weight = target.weight()
    return S.TargetProperties(
        radius_m=target.radius,
        moment_A_m2=target.moment,
        mass_kg=target.mass,
        weight_N=tuple(weight.tolist()),
        weight_mag_N=float(np.linalg.norm(weight)),
        lift_gradient_T_per_m=target.lift_gradient(),
        orientation="free" if target.is_free else "fixed",
    )


def _rows(values: np.ndarray, hidden: np.ndarray) -> list:
    """Per-point values as JSON rows, with null where there is no value."""
    return [None if h else row for h, row in zip(hidden, values.tolist(), strict=True)]


def _target_forces(result: TargetForce, target: MagneticSphere, ids: list[str]) -> S.TargetForces:
    touches = result.touches_winding
    no_force = touches | result.orientation_undefined
    return S.TargetForces(
        properties=_target_properties(target),
        moment_A_m2=_rows(result.moment, no_force),
        force_N=_rows(result.force, no_force),
        net_force_N=_rows(result.net_force, no_force),
        torque_N_m=_rows(result.torque, touches),
        per_coil_force_N={i: _rows(result.per_coil_force[k], no_force) for k, i in enumerate(ids)},
        touches_winding=touches.tolist(),
        reduced_accuracy=result.reduced_accuracy.tolist(),
        orientation_undefined=result.orientation_undefined.tolist(),
    )


@router.post("/probe")
def probe_field(request: S.ProbeRequest) -> S.ProbeResponse:
    """B and its gradient at arbitrary points: combined, per coil, and validity flags. Float64, SI.

    A point inside a winding gets null instead of a number, for the total and
    for every coil: the model has no meaningful value there.

    If the scene has a ball, the response also gives the force and torque on
    it with its centre at each point.
    """
    scene = scene_to_engine(request.scene)
    points = np.array(request.points_m, dtype=float)
    result = probe(scene.coils, points)
    ids = [c.id for c in request.scene.coils]
    inside = result.inside_winding
    target = scene.target

    return S.ProbeResponse(
        units="T",
        points_m=request.points_m,
        B_T=_rows(result.B, inside),
        B_mag_T=_rows(result.magnitude, inside),
        grad_B_T_per_m=_rows(result.gradient, inside),
        target=None if target is None else _target_forces(target_force(scene.coils, target, points), target, ids),
        per_coil_T={i: _rows(result.per_coil[k], inside) for k, i in enumerate(ids)},
        active_coil_ids=[i for i, c in zip(ids, scene.coils, strict=True) if c.enabled],
        inside_winding=result.inside_winding.tolist(),
        reduced_accuracy=result.reduced_accuracy.tolist(),
    )


def _frame_response(description: str) -> dict:
    return {200: {
        "description": description,
        "content": {MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    }}


def _evaluate_timed(cache: BasisCache, coils, grid: PlaneGrid | BoxGrid,
                    include: list[int] | None) -> tuple[FieldSample, S.FieldCompute]:
    start = time.perf_counter()
    hits, misses = cache.hits, cache.misses
    sample = evaluate(coils, grid.points(), cache, grid.key(), include)
    elapsed_ms = (time.perf_counter() - start) * 1e3
    # Counter deltas; approximate if other requests run concurrently.
    return sample, S.FieldCompute(elapsed_ms=elapsed_ms, basis_hits=cache.hits - hits,
                                  basis_misses=cache.misses - misses)


def _wire_arrays(sample: FieldSample) -> tuple[np.ndarray, np.ndarray, np.ndarray, S.FieldStats]:
    """Field, magnitude and mask as sent, plus their statistics.

    No number is sent for samples inside a winding: NaN, plus bit 0 of the mask.
    """
    valid = ~sample.inside_winding
    field = np.where(valid[..., None], sample.B, np.nan)
    magnitude = np.where(valid, sample.magnitude, np.nan)
    mask = (sample.inside_winding * MASK_INSIDE_WINDING
            + sample.reduced_accuracy * MASK_REDUCED_ACCURACY).astype(np.uint8)
    stats = S.FieldStats(
        B_mag_min_T=float(magnitude[valid].min()) if valid.any() else None,
        B_mag_max_T=float(magnitude[valid].max()) if valid.any() else None,
        n_valid=int(valid.sum()),
        n_inside_winding=int(sample.inside_winding.sum()),
        n_reduced_accuracy=int(sample.reduced_accuracy.sum()),
    )
    return field.astype(np.float32), magnitude.astype(np.float32), mask, stats


@router.post(
    "/compute/slice",
    response_class=Response,
    responses=_frame_response(
        "Binary frame: JSON `SliceHeader` followed by float32/uint8 arrays (see fluxlab_api.encoding)"),
)
def compute_slice(request: S.SliceRequest, http: Request) -> Response:
    """B on a planar grid, as a binary frame.

    Each coil's unit-current field on the grid is cached, so requests that
    change only currents, polarity or enabled states are a weighted sum.
    """
    scene = scene_to_engine(request.scene)
    grid = plane_to_engine(request.plane)
    include = coil_indices(request.scene, request.coil_ids)
    sample, compute = _evaluate_timed(http.app.state.basis_cache, scene.coils, grid, include)

    field, magnitude, mask, stats = _wire_arrays(sample)
    arrays = [("B_T", field), ("B_mag_T", magnitude), ("mask", mask)]
    header = S.SliceHeader(
        kind="slice",
        units="T",
        plane=plane_from_engine(grid),
        shape=list(grid.shape),
        active_coil_ids=[request.scene.coils[k].id for k in sample.contributing],
        stats=stats,
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)


@router.post(
    "/compute/arrows",
    response_class=Response,
    responses=_frame_response(
        "Binary frame: JSON `ArrowsHeader` followed by float32/uint8 arrays (see fluxlab_api.encoding)"),
)
def compute_arrows(request: S.ArrowsRequest, http: Request) -> Response:
    """B vectors on a lattice of points (a plane or a box), as a binary frame.

    The frame lists the sample points themselves, so a client draws one arrow
    per sample without knowing how the lattice was laid out. The basis cache
    applies as for slices.
    """
    scene = scene_to_engine(request.scene)
    grid: PlaneGrid | BoxGrid
    if request.plane is not None:
        grid = plane_to_engine(request.plane)
    elif request.box is not None:
        grid = box_to_engine(request.box)
    else:
        raise SceneError("give exactly one of `plane` and `box`")
    include = coil_indices(request.scene, request.coil_ids)
    sample, compute = _evaluate_timed(http.app.state.basis_cache, scene.coils, grid, include)

    field, magnitude, mask, stats = _wire_arrays(sample)
    arrays = [
        ("points_m", grid.points().reshape(-1, 3).astype(np.float32)),
        ("B_T", field.reshape(-1, 3)),
        ("B_mag_T", magnitude.reshape(-1)),
        ("mask", mask.reshape(-1)),
    ]
    header = S.ArrowsHeader(
        kind="arrows",
        units="T",
        plane=plane_from_engine(grid) if isinstance(grid, PlaneGrid) else None,
        box=box_from_engine(grid) if isinstance(grid, BoxGrid) else None,
        shape=list(grid.shape),
        spacing_m=grid.spacing,
        active_coil_ids=[request.scene.coils[k].id for k in sample.contributing],
        stats=stats,
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)


@router.post(
    "/compute/force-arrows",
    response_class=Response,
    responses=_frame_response(
        "Binary frame: JSON `ForceArrowsHeader` followed by float32/uint8 arrays (see fluxlab_api.encoding)"),
)
def compute_force_arrows(request: S.ForceArrowsRequest, http: Request) -> Response:
    """Force on the scene's ball with its centre at each point of a lattice (a plane or a box), as a binary frame.

    Shows where the coils would push the ball if it were there. Each coil's
    unit-current field and gradient on the lattice are cached, so requests
    that change only currents, polarity, enabled states or the ball's
    magnetisation and mass are a weighted sum.
    """
    scene = scene_to_engine(request.scene)
    target = scene.target
    if target is None:
        raise SceneError("the scene has no ball: add a target to see the force on it")
    grid: PlaneGrid | BoxGrid
    if request.plane is not None:
        grid = plane_to_engine(request.plane)
    elif request.box is not None:
        grid = box_to_engine(request.box)
    else:
        raise SceneError("give exactly one of `plane` and `box`")
    include = coil_indices(request.scene, request.coil_ids)

    cache: BasisCache = http.app.state.basis_cache
    start = time.perf_counter()
    hits, misses = cache.hits, cache.misses
    result = target_force(scene.coils, target, grid.points().reshape(-1, 3), cache, grid.key(), include)
    compute = S.FieldCompute(elapsed_ms=(time.perf_counter() - start) * 1e3, basis_hits=cache.hits - hits,
                             basis_misses=cache.misses - misses)

    valid = ~(result.touches_winding | result.orientation_undefined)
    force = result.net_force if request.quantity == "net" else result.force
    force = np.where(valid[:, None], force, np.nan)
    magnitude = np.linalg.norm(force, axis=1)
    mask = (result.touches_winding * MASK_TOUCHES_WINDING + result.reduced_accuracy * MASK_REDUCED_ACCURACY
            + result.orientation_undefined * MASK_ORIENTATION_UNDEFINED).astype(np.uint8)
    arrays = [
        ("points_m", grid.points().reshape(-1, 3).astype(np.float32)),
        ("F_N", force.astype(np.float32)),
        ("F_mag_N", magnitude.astype(np.float32)),
        ("mask", mask),
    ]
    header = S.ForceArrowsHeader(
        kind="force_arrows",
        units="N",
        quantity=request.quantity,
        plane=plane_from_engine(grid) if isinstance(grid, PlaneGrid) else None,
        box=box_from_engine(grid) if isinstance(grid, BoxGrid) else None,
        shape=list(grid.shape),
        spacing_m=grid.spacing,
        active_coil_ids=[request.scene.coils[k].id for k in result.contributing],
        target=_target_properties(target),
        stats=S.ForceStats(
            F_mag_min_N=float(magnitude[valid].min()) if valid.any() else None,
            F_mag_max_N=float(magnitude[valid].max()) if valid.any() else None,
            n_valid=int(valid.sum()),
            n_touching_winding=int(result.touches_winding.sum()),
            n_reduced_accuracy=int(result.reduced_accuracy.sum()),
            n_orientation_undefined=int(result.orientation_undefined.sum()),
        ),
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)


@router.post(
    "/compute/fieldlines",
    response_class=Response,
    responses=_frame_response(
        "Binary frame: JSON `FieldLinesHeader` followed by float32/uint8/uint32 arrays (see fluxlab_api.encoding)"),
)
def compute_field_lines(request: S.FieldLinesRequest, http: Request) -> Response:
    """Field lines through a set of seeds, as a binary frame of polylines.

    Each line is followed from its seed in both directions until it leaves
    `bounds_m`, reaches a winding, closes on itself, runs into a field null
    or reaches the length limit; the frame says which, per end. Lines are
    traced on a table of each winding shape's field, cached between
    requests, so moving coils or changing currents recomputes no field.
    """
    start = time.perf_counter()
    scene = scene_to_engine(request.scene)
    include = coil_indices(request.scene, request.coil_ids)
    if request.bounds_m is None:
        lower, upper = default_trace_bounds(scene)
    else:
        lower, upper = (np.array(corner, dtype=float) for corner in (request.bounds_m.lower_m,
                                                                     request.bounds_m.upper_m))
        if not np.all(upper > lower):
            raise SceneError("bounds_m: upper_m must exceed lower_m on every axis")

    seeds = request.seeds
    if isinstance(seeds, S.BoreSeeds):
        points = bore_seeds(scene.coils, seeds.count, include)
    elif isinstance(seeds, S.PlaneSeeds):
        points = plane_to_engine(seeds.plane).points().reshape(-1, 3)
    elif isinstance(seeds, S.BoxSeeds):
        points = box_to_engine(seeds.box).points().reshape(-1, 3)
    else:
        points = np.array(seeds.points_m, dtype=float)

    field = TabulatedField(scene.coils, lower, upper, include, http.app.state.table_cache)
    lines = trace_field_lines(field, points, lower, upper)
    compute = S.FieldLinesCompute(elapsed_ms=(time.perf_counter() - start) * 1e3, table_hits=field.table_hits,
                                  table_misses=field.table_misses, iterations=lines.iterations)

    end_names: list[S.LineEndName] = [LINE_END_NAMES[code] for code in sorted(LineEnd)]
    status_names: list[S.SeedStatusName] = [SEED_STATUS_NAMES[code] for code in sorted(SeedStatus)]
    end_counts: dict[S.LineEndName, int] = {
        name: int((lines.ends == code).sum()) for code, name in enumerate(end_names)}
    status_counts: dict[S.SeedStatusName, int] = {
        name: int((lines.seed_status == code).sum()) for code, name in enumerate(status_names)}
    arrays = [
        ("points_m", lines.points.astype(np.float32)),
        ("B_mag_T", lines.magnitude.astype(np.float32)),
        ("mask", (lines.reduced_accuracy * MASK_REDUCED_ACCURACY).astype(np.uint8)),
        ("line_offsets", lines.offsets.astype(np.uint32)),
        ("line_ends", lines.ends.astype(np.uint8)),
        ("line_seed", lines.seed_index.astype(np.uint32)),
        ("seed_status", lines.seed_status.astype(np.uint8)),
    ]
    has_vertices = len(lines.points) > 0
    header = S.FieldLinesHeader(
        kind="fieldlines",
        units="T",
        seeds=seeds,
        bounds_m=S.Bounds(lower_m=tuple(lower.tolist()), upper_m=tuple(upper.tolist())),
        max_length_m=lines.max_length,
        closure_m=lines.closure,
        accuracy_target=FIELD_LINE_ACCURACY_TARGET,
        n_seeds=len(points),
        n_lines=lines.n_lines,
        n_vertices=len(lines.points),
        line_end_names=end_names,
        seed_status_names=status_names,
        line_end_counts=end_counts,
        seed_status_counts=status_counts,
        active_coil_ids=[request.scene.coils[k].id for k in field.contributing],
        stats=S.FieldLineStats(
            B_mag_min_T=float(lines.magnitude.min()) if has_vertices else None,
            B_mag_max_T=float(lines.magnitude.max()) if has_vertices else None,
            n_reduced_accuracy=int(lines.reduced_accuracy.sum()),
        ),
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)


@router.post("/profile/on-axis")
def axis_profile(request: S.AxisProfileRequest) -> S.AxisProfileResponse:
    """One coil's axial field along its own axis, next to the closed-form solution for its winding shape."""
    by_id = {c.id: c for c in request.scene.coils}
    if request.coil_id not in by_id:
        raise SceneError(f"unknown coil id: {request.coil_id}")
    profile = on_axis_profile(coil_to_engine(by_id[request.coil_id]), request.half_length_m, request.samples)
    return S.AxisProfileResponse(
        units="T",
        coil_id=request.coil_id,
        s_m=profile.s.tolist(),
        B_axial_T=profile.b_axial.tolist(),
        B_axial_closed_form_T=profile.b_axial_closed_form.tolist(),
        closed_form=profile.closed_form,
        max_rel_deviation=profile.max_rel_deviation,
        accuracy_target=ACCURACY_TARGET,
    )
