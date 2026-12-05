from __future__ import annotations

import math
import time

import numpy as np
from fastapi import APIRouter, Request

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, heat_to_engine, limits_to_engine, scene_to_engine
from fluxlab_api.routes.compute import _target_properties
from fluxlab_api.schema.results import Mat3
from fluxlab_engine import (
    COPPER_RESISTIVITY_20C,
    BasisCache,
    HoldResult,
    drive_load,
    has_winding_section,
    hold_solve,
    winding_copper,
    winding_heat,
)

router = APIRouter(prefix="/api", tags=["hold"])


def _vec(values: np.ndarray) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in values)
    return (x, y, z)


def _finite(value: float) -> float | None:
    """A figure as JSON carries it: null where a coil has no steady temperature and the figure is infinite."""
    return float(value) if math.isfinite(value) else None


def _mat(values: np.ndarray) -> Mat3:
    a, b, c = (_vec(row) for row in values)
    return (a, b, c)


@router.post("/copper")
def copper(request: S.CopperRequest) -> S.CopperResponse:
    """Resistance, voltage, power, current density and steady temperature of every coil at its command current.

    From the winding section, the turn count and the fill factor, for copper
    at 20 °C; the temperature is where that power, in the warm coil, leaves
    through the winding's surface (the heat model of the request). A winding
    without a cross-section area has no figures.
    """
    scene = scene_to_engine(request.scene)
    heat = heat_to_engine(request.heat)
    rows = []
    total = 0.0
    for doc, coil in zip(request.scene.coils, scene.coils, strict=True):
        if not has_winding_section(coil):
            rows.append(S.CoilCopper(coil_id=doc.id, enabled=coil.enabled, resistance_ohm=None, voltage_V=None,
                                     power_W=None, current_density_A_per_m2=None, copper_area_m2=None,
                                     wire_length_m=None, temperature_rise_K=None, continuous_current_A=None,
                                     over_temperature=False))
            continue
        figures = winding_copper(coil)
        warm = winding_heat(coil, heat=heat)
        if coil.enabled:
            total += figures.power
        rows.append(S.CoilCopper(
            coil_id=doc.id, enabled=coil.enabled, resistance_ohm=figures.resistance, voltage_V=figures.voltage,
            power_W=figures.power, current_density_A_per_m2=figures.current_density,
            copper_area_m2=figures.copper_area, wire_length_m=figures.wire_length,
            temperature_rise_K=None if warm.runaway else warm.rise,
            continuous_current_A=warm.continuous_current,
            over_temperature=warm.rise > heat.max_rise * (1 + 1e-9)))
    return S.CopperResponse(coils=rows, total_power_W=total, resistivity_ohm_m=COPPER_RESISTIVITY_20C,
                            heat=request.heat)


def _stiffness(result: HoldResult) -> S.HoldStiffness | None:
    stiffness = result.stiffness
    if stiffness is None:
        return None
    direction = stiffness.unstable_direction
    return S.HoldStiffness(
        matrix_N_per_m=_mat(stiffness.matrix),
        eigenvalues_N_per_m=_vec(stiffness.eigenvalues),
        eigenvectors=_mat(stiffness.eigenvectors),
        trace_N_per_m=stiffness.trace,
        unstable_count=stiffness.n_unstable,
        unstable_direction=None if direction is None else _vec(direction),
        time_constant_ms=1e3 * stiffness.time_constant if stiffness.n_unstable else None,
    )


def _authority(result: HoldResult, ids: list[str]) -> S.HoldAuthority | None:
    authority = result.authority
    if authority is None:
        return None
    direct, direct_directions = authority.direct_principal
    turning, turning_directions = authority.turning_principal
    return S.HoldAuthority(
        direct_N_per_A={i: _vec(authority.direct[:, k]) for k, i in enumerate(ids)},
        turning_N_per_A={i: _vec(authority.turning[:, k]) for k, i in enumerate(ids)},
        direct_principal_N_per_A=_vec(direct),
        direct_principal_directions=_mat(direct_directions),
        turning_principal_N_per_A=_vec(turning),
        turning_principal_directions=_mat(turning_directions),
    )


def _reserve(result: HoldResult) -> S.HoldReserve | None:
    reserve = result.reserve
    if reserve is None:
        return None
    return S.HoldReserve(
        directions=[_vec(d) for d in reserve.directions],
        force_N=reserve.forces.tolist(),
        frozen_force_N=reserve.frozen.tolist(),
        reserve_N=reserve.force,
        reserve_direction=_vec(reserve.direction),
        frozen_reserve_N=reserve.frozen_force,
        frozen_reserve_direction=_vec(reserve.frozen_direction),
    )


@router.post("/solve/hold")
def solve_hold(request: S.HoldRequest, http: Request) -> S.HoldResponse:
    """The coil currents that hold the scene's ball where it is.

    Zero net force (magnetic plus weight), |B| at the ball at or above the
    floor, every current within the limit, and the least total copper power
    found among such currents. A ball without a moment direction is free to
    turn and follows the field; with a direction, B at the ball is required
    to lie along it.

    With the currents come the stiffness of the hold (it is a balance point,
    not a stable one), the force each ampere buys, and the force the limits
    leave in reserve, which is taken within the peak current if one is
    given. Each coil also has the temperature it settles at if the hold is
    kept up, and what it then draws: the resistance, the voltage and the
    power of the warm winding beside those at 20 °C, with the total current
    and the total power of the set. The scene is not changed: apply
    `coils[].current_A` to it to see the field of the hold.

    Without the reserve (`reserve: false`) a solve takes tens of
    milliseconds, which is what following a ball that is being moved needs.
    """
    scene = scene_to_engine(request.scene)
    target = scene.target
    if target is None:
        raise SceneError("the scene has no ball to hold")
    used = [c for c in scene.coils if c.enabled]
    for coil in used:
        if not has_winding_section(coil):
            raise SceneError(
                f"{coil.name}: the winding has no cross-section area, so it has no resistance and the hold "
                "solve cannot weigh its power; give it an inner and outer diameter and a length, or disable it")
    limits, heat = limits_to_engine(request.limits), heat_to_engine(request.heat)
    cache: BasisCache = http.app.state.basis_cache
    near = [c.current for c in scene.coils] if request.near_scene_currents else None

    start = time.perf_counter()
    result = hold_solve(scene.coils, target, limits=limits, near=near, reserve=request.reserve, cache=cache)
    elapsed_ms = (time.perf_counter() - start) * 1e3

    ids = [c.id for c in request.scene.coils]
    solved = result.solved
    # What the coils draw if the hold is kept up: each winding at the temperature it settles at.
    load = drive_load(scene.coils, result.currents, heat, driven=result.contributing) if solved else None
    rows = []
    for k, coil_id in enumerate(ids):
        used = k in result.contributing
        drawn = None if load is None else load.coils[k]
        if drawn is None:
            rows.append(S.HoldCoil(
                coil_id=coil_id, used=used, current_A=None,
                resistance_ohm=float(result.resistance[k]) if used else None, voltage_V=None, power_W=None,
                current_density_A_per_m2=None, over_limit=False, temperature_rise_K=None, over_temperature=False,
                warm_resistance_ohm=None, warm_voltage_V=None, warm_power_W=None))
            continue
        rows.append(S.HoldCoil(
            coil_id=coil_id, used=True, current_A=drawn.current, resistance_ohm=drawn.resistance_20c,
            voltage_V=drawn.voltage_20c, power_W=drawn.power_20c,
            current_density_A_per_m2=float(result.current_density[k]), over_limit=bool(result.over_limit[k]),
            temperature_rise_K=_finite(drawn.rise), over_temperature=drawn.rise > heat.max_rise * (1 + 1e-9),
            warm_resistance_ohm=_finite(drawn.resistance), warm_voltage_V=_finite(drawn.voltage),
            warm_power_W=_finite(drawn.power)))
    # Without a driven coil there is no hottest one.
    hottest = load.max_rise if load is not None and load.driven else None

    return S.HoldResponse(
        status=result.status,
        solved=solved,
        orientation=result.orientation,
        position_m=_vec(result.position),
        limits=request.limits,
        properties=_target_properties(target),
        coils=rows,
        limit_active=result.limit_active,
        max_current_A=result.max_current if solved else None,
        least_peak_current_A=result.least_peak_current,
        total_power_W=result.total_power if solved else None,
        total_current_A=None if load is None else load.total_current,
        total_warm_power_W=None if load is None else _finite(load.total_power),
        max_warm_voltage_V=None if load is None else _finite(load.max_voltage),
        heat=request.heat,
        max_temperature_rise_K=None if hottest is None else _finite(hottest),
        over_temperature=hottest is not None and hottest > heat.max_rise * (1 + 1e-9),
        B_T=_vec(result.B) if solved else None,
        B_mag_T=float(np.linalg.norm(result.B)) if solved else None,
        moment_A_m2=_vec(result.moment) if solved else None,
        net_force_N=_vec(result.net_force) if solved else None,
        net_force_per_weight=result.net_force_ratio if solved else None,
        reduced_accuracy=result.reduced_accuracy,
        stiffness=_stiffness(result),
        authority=_authority(result, ids),
        reserve=_reserve(result),
        compute=S.HoldCompute(elapsed_ms=elapsed_ms, candidates=result.candidates),
    )
