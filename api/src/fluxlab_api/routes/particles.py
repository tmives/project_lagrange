from __future__ import annotations

import time

import numpy as np
from fastapi import APIRouter, Request, Response

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, coil_indices, scene_to_engine
from fluxlab_api.encoding import MEDIA_TYPE, encode_frame, layout
from fluxlab_api.schema.particles import MAX_PARTICLE_FRAMES, MAX_PARTICLE_VERTICES, MAX_PARTICLES
from fluxlab_engine.analysis import particles as P

router = APIRouter(prefix="/api", tags=["particles"])

MASK_REDUCED_ACCURACY = 2


@router.get("/particles/model")
def particle_model() -> S.ParticleModelInfo:
    """Assumptions behind the particle view, and the particles the engine knows by name."""
    return S.ParticleModelInfo(
        assumptions=[S.AssumptionInfo(id=a.id, statement=a.statement, breaks_when=a.breaks_when)
                     for a in P.ASSUMPTIONS],
        result_statement=P.RESULT_STATEMENT,
        species=[S.SpeciesInfo(id=s.id, name=s.name, charge_C=s.charge, mass_kg=s.mass) for s in P.SPECIES],
        default_lattice_cells=P.DEFAULT_LATTICE_CELLS,
        max_particles=MAX_PARTICLES,
    )


def _sampler(starts: S.ParticleStarts, region: S.ParticleRegion) -> P.Sampler:
    if isinstance(starts, S.PlaneStarts):
        return P.PlaneSampler(np.array(starts.origin_m), np.array(starts.u), np.array(starts.v),
                              starts.half_extent_u_m, starts.half_extent_v_m)
    if isinstance(starts, S.PointStarts):
        return P.PointSampler(np.array(starts.point_m))
    return P.BoxSampler(np.array(region.lower_m), np.array(region.upper_m))


@router.post(
    "/compute/particles",
    response_class=Response,
    responses={200: {
        "description": "Binary frame: JSON `ParticlesHeader` followed by float32/uint8/uint32 arrays "
                       "(see fluxlab_api.encoding)",
        "content": {MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}}},
    }},
)
def compute_particles(request: S.ParticlesRequest, http: Request) -> Response:
    """Paths of charged test particles in the field of the coils, as a binary frame.

    The field is sampled on a lattice through the basis cache, so a request
    that changes only currents, polarity or enabled states computes no field.
    """
    scene = scene_to_engine(request.scene)
    include = coil_indices(request.scene, request.coil_ids)
    region = request.region or S.ParticleRegion(lower_m=request.scene.workspace.bounds_m[0],
                                                upper_m=request.scene.workspace.bounds_m[1])
    cache = http.app.state.basis_cache
    start = time.perf_counter()
    hits, misses = cache.hits, cache.misses
    try:
        particle = P.ChargedParticle(request.particle.charge_C, request.particle.mass_kg,
                                     request.particle.kinetic_energy_J)
        run = P.simulate(
            scene.coils, particle, np.array(region.lower_m), np.array(region.upper_m),
            _sampler(request.starts, region), request.count, request.path_length_m,
            seed=request.random_seed, cells_longest=request.lattice_cells,
            max_frames=min(MAX_PARTICLE_FRAMES, MAX_PARTICLE_VERTICES // request.count),
            cache=cache, include=include,
        )
    except ValueError as e:
        raise SceneError(str(e)) from e
    # Counter deltas; approximate if other requests run concurrently.
    compute = S.FieldCompute(elapsed_ms=(time.perf_counter() - start) * 1e3, basis_hits=cache.hits - hits,
                             basis_misses=cache.misses - misses)

    paths = run.trajectories
    valid = paths.valid
    offsets = np.concatenate([[0], np.cumsum(paths.frame_count)]).astype(np.uint32)
    arrays = [
        ("points_m", paths.points[valid].astype(np.float32)),
        ("mask", (run.reduced_accuracy[valid] * MASK_REDUCED_ACCURACY).astype(np.uint8)),
        ("particle_offsets", offsets),
        ("particle_end", paths.end.astype(np.uint8)),
    ]
    has_field = run.strongest_field > 0
    cells = run.lattice.cells
    header = S.ParticlesHeader(
        kind="particles",
        units="m",
        particle=request.particle,
        speed_m_per_s=particle.speed,
        rigidity_T_m=particle.rigidity,
        gyroradius_min_m=particle.gyroradius(run.strongest_field) if has_field else None,
        gyroperiod_min_s=particle.gyroperiod(run.strongest_field) if has_field else None,
        region=region,
        starts=request.starts,
        random_seed=request.random_seed,
        lattice=S.ParticleLattice(cells=cells, pitch_m=run.lattice.pitch),
        step_m=run.plan.step,
        frame_interval_s=run.frame_interval,
        substeps=run.plan.substeps,
        path_length_m=run.plan.path_length,
        path_length_requested_m=request.path_length_m,
        n_requested=request.count,
        n_particles=paths.n_particles,
        n_vertices=int(offsets[-1]),
        n_reduced_accuracy=int(run.reduced_accuracy.sum()),
        starts_rejected={"outside_region": run.starts.rejected_outside,
                         "inside_winding": run.starts.rejected_inside_winding},
        end_names=list(P.END_NAMES),
        end_counts=run.end_counts(),  # type: ignore[arg-type]
        active_coil_ids=[request.scene.coils[k].id for k in run.lattice.contributing],
        stats=S.ParticleFieldStats(
            B_mag_min_T=run.weakest_field if run.has_free_nodes else None,
            B_mag_max_T=run.strongest_field if run.has_free_nodes else None,
            interpolation_error_T=run.field_check.max_error,
            n_checked=run.field_check.n_points,
        ),
        compute=compute,
        arrays=[S.ArraySpec(**spec) for spec in layout(arrays)],
    )
    return Response(encode_frame(header.model_dump(), arrays), media_type=MEDIA_TYPE)
