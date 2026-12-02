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
from fluxlab_engine import BasisCache, BoxGrid, FieldSample, PlaneGrid, evaluate, on_axis_profile, probe
from fluxlab_engine.assumptions import ACCURACY_TARGET

router = APIRouter(prefix="/api", tags=["compute"])

MASK_INSIDE_WINDING = 1
MASK_REDUCED_ACCURACY = 2


@router.post("/probe")
def probe_field(request: S.ProbeRequest) -> S.ProbeResponse:
    """B at arbitrary points: combined, per coil, and validity flags. Float64, SI.

    A point inside a winding gets null instead of a number, for the total and
    for every coil: the model has no meaningful value there.
    """
    scene = scene_to_engine(request.scene)
    result = probe(scene.coils, np.array(request.points_m, dtype=float))
    ids = [c.id for c in request.scene.coils]
    inside = result.inside_winding

    def rows(values: np.ndarray) -> list:
        return [None if hidden else row for hidden, row in zip(inside, values.tolist(), strict=True)]

    return S.ProbeResponse(
        units="T",
        points_m=request.points_m,
        B_T=rows(result.B),
        B_mag_T=rows(result.magnitude),
        per_coil_T={i: rows(result.per_coil[k]) for k, i in enumerate(ids)},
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
