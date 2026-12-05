"""Scene document <-> engine dataclasses. The only place the two meet."""

from __future__ import annotations

from typing import Literal, cast

import numpy as np

from fluxlab_api import schema as S
from fluxlab_engine import BoxGrid, CircularCoil, MagneticSphere, PlaneGrid, Pose, Sphere, Volume
from fluxlab_engine import HeatModel as EngineHeat
from fluxlab_engine import HoldLimits as EngineLimits
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import WindingReport as EngineReport
from fluxlab_engine import Workspace as EngineWorkspace


class SceneError(ValueError):
    """The request is well-formed but describes something the model rejects."""


def _vec(values: np.ndarray) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in values)
    return (x, y, z)


def coil_to_engine(doc: S.Coil) -> CircularCoil:
    g, d = doc.geometry, doc.drive
    label = doc.name or doc.id
    try:
        return CircularCoil(label, Pose.from_quat(g.position_m, g.orientation_quat_xyzw), g.inner_radius_m,
                            g.outer_radius_m, g.length_m, g.turns, d.current_A, d.polarity, d.enabled,
                            g.fill_factor)
    except ValueError as e:
        message = str(e)
        raise SceneError(message if message.startswith(label) else f"{label}: {message}") from e


def target_to_engine(doc: S.Target) -> MagneticSphere:
    try:
        return MagneticSphere(doc.name or "Ball", np.array(doc.position_m, dtype=float), doc.diameter_m,
                              doc.remanence_T, doc.density_kg_m3, doc.moment_A_m2, doc.mass_kg,
                              None if doc.moment_direction is None else np.array(doc.moment_direction, dtype=float))
    except ValueError as e:
        raise SceneError(str(e)) from e


def target_from_engine(target: MagneticSphere) -> S.Target:
    direction = target.moment_direction
    return S.Target(
        name=target.name,
        position_m=tuple(target.position.tolist()),
        diameter_m=target.diameter,
        remanence_T=target.remanence,
        density_kg_m3=target.density,
        moment_A_m2=target.measured_moment,
        mass_kg=target.measured_mass,
        moment_direction=None if direction is None else tuple(direction.tolist()),
    )


def workspace_to_engine(doc: S.Workspace) -> EngineWorkspace:
    settings = (doc.grid_spacing_m, doc.ball_clearance_m, doc.coil_keepout_m)
    try:
        if isinstance(doc, S.SphereWorkspace):
            return EngineWorkspace.sphere(np.array(doc.center_m, dtype=float), doc.radius_m, *settings)
        lower, upper = (np.array(corner, dtype=float) for corner in doc.bounds_m)
        return EngineWorkspace.box(lower, upper, *settings)
    except ValueError as e:
        raise SceneError(str(e)) from e


def workspace_from_engine(workspace: EngineWorkspace) -> S.Workspace:
    settings = {"grid_spacing_m": workspace.grid_spacing, "ball_clearance_m": workspace.ball_clearance,
                "coil_keepout_m": workspace.coil_keepout}
    volume = workspace.volume
    if isinstance(volume, Sphere):
        return S.SphereWorkspace(shape="sphere", center_m=_vec(volume.center), radius_m=volume.radius, **settings)
    return S.BoxWorkspace(shape="box", bounds_m=(_vec(volume.lower), _vec(volume.upper)), **settings)


def region_from_engine(volume: Volume) -> S.Region:
    """A region derived from the workspace on the wire."""
    if isinstance(volume, Sphere):
        return S.SphereRegion(shape="sphere", center_m=_vec(volume.center), radius_m=volume.radius)
    return S.BoxRegion(shape="box", lower_m=_vec(volume.lower), upper_m=_vec(volume.upper))


def scene_to_engine(doc: S.Scene) -> EngineScene:
    workspace = workspace_to_engine(doc.workspace)
    target = None if doc.target is None else target_to_engine(doc.target)
    return EngineScene(tuple(coil_to_engine(c) for c in doc.coils), workspace, target)


def coil_from_engine(coil: CircularCoil, coil_id: str) -> S.Coil:
    return S.Coil(
        id=coil_id,
        name=coil.name,
        geometry=S.CoilGeometry(
            position_m=tuple(coil.pose.position.tolist()),
            orientation_quat_xyzw=tuple(coil.pose.quat_xyzw.tolist()),
            inner_radius_m=coil.inner_radius,
            outer_radius_m=coil.outer_radius,
            length_m=coil.length,
            turns=coil.turns,
            fill_factor=coil.fill_factor,
        ),
        drive=S.CoilDrive(current_A=coil.current, polarity=cast(Literal[1, -1], coil.polarity),
                          enabled=coil.enabled),
    )


def scene_from_engine(scene: EngineScene, drive_mode: S.DriveMode | None = None,
                      coil_ids: list[str] | None = None) -> S.Scene:
    ids = coil_ids or [f"c{k + 1}" for k in range(len(scene.coils))]
    return S.Scene(
        schema_version=S.SCHEMA_VERSION,
        workspace=workspace_from_engine(scene.workspace),
        coils=[coil_from_engine(c, i) for c, i in zip(scene.coils, ids, strict=True)],
        drive_mode=drive_mode,
        target=None if scene.target is None else target_from_engine(scene.target),
    )


def plane_to_engine(doc: S.Plane) -> PlaneGrid:
    try:
        origin, u, v = (np.array(vec, dtype=float) for vec in (doc.origin_m, doc.u, doc.v))
        return PlaneGrid(origin, u, v, doc.half_extent_u_m, doc.half_extent_v_m, doc.resolution_u, doc.resolution_v)
    except ValueError as e:
        raise SceneError(str(e)) from e


def plane_from_engine(grid: PlaneGrid) -> S.Plane:
    return S.Plane(
        origin_m=tuple(grid.origin.tolist()), u=tuple(grid.u.tolist()), v=tuple(grid.v.tolist()),
        half_extent_u_m=grid.half_extent_u, half_extent_v_m=grid.half_extent_v,
        resolution_u=grid.n_u, resolution_v=grid.n_v,
    )


def box_to_engine(doc: S.Box) -> BoxGrid:
    try:
        return BoxGrid(np.array(doc.lower_m, dtype=float), np.array(doc.upper_m, dtype=float), doc.counts)
    except ValueError as e:
        raise SceneError(str(e)) from e


def box_from_engine(grid: BoxGrid) -> S.Box:
    n_x, n_y, n_z = grid.counts
    return S.Box(lower_m=tuple(grid.lower.tolist()), upper_m=tuple(grid.upper.tolist()), counts=(n_x, n_y, n_z))


def limits_to_engine(doc: S.HoldLimits) -> EngineLimits:
    return EngineLimits(doc.max_current_A, doc.min_field_T, doc.peak_current_A)


def limits_from_engine(limits: EngineLimits) -> S.HoldLimits:
    return S.HoldLimits(max_current_A=limits.max_current, min_field_T=limits.min_field,
                        peak_current_A=limits.peak_current)


def heat_to_engine(doc: S.HeatModel) -> EngineHeat:
    return EngineHeat(doc.film_coefficient_W_per_m2_K, doc.ambient_C, doc.max_rise_K)


def heat_from_engine(heat: EngineHeat) -> S.HeatModel:
    return S.HeatModel(film_coefficient_W_per_m2_K=heat.film_coefficient, ambient_C=heat.ambient,
                       max_rise_K=heat.max_rise)


def winding_report_fields(report: EngineReport, coil_ids: list[str]) -> dict:
    """The fields of a `WindingReport` on the wire."""
    driver = report.driver
    return {
        "coils": [S.CoilWinding(
            coil_id=coil_id,
            name=spec.name,
            inner_diameter_m=2 * spec.inner_radius,
            outer_diameter_m=2 * spec.outer_radius,
            length_m=spec.length,
            turns=spec.turns,
            fill_factor=spec.fill_factor,
            wire_diameter_m=spec.wire_diameter,
            wire_area_m2=spec.wire_area,
            awg=spec.awg,
            awg_exact=spec.awg_exact,
            layers=spec.layers,
            turns_per_layer=spec.turns_per_layer,
            wire_length_m=spec.wire_length,
            copper_mass_kg=spec.copper_mass,
            resistance_ohm=spec.resistance,
            resistance_hot_ohm=spec.resistance_hot,
            inductance_H=spec.inductance,
            time_constant_ms=1e3 * spec.time_constant,
            continuous_current_A=spec.continuous_current,
            continuous_ampere_turns_A=spec.continuous_ampere_turns,
            continuous_power_W=spec.continuous_power,
            hold_rise_K=spec.hold_rise if np.isfinite(spec.hold_rise) else None,
            within_heat_limit=spec.within_heat_limit,
            peak_ampere_turns_A=spec.peak_ampere_turns,
            peak_voltage_V=spec.peak_voltage,
            peak_power_W=spec.peak_power,
            ampere_turn_rate_A_per_s=spec.ampere_turn_rate,
        ) for coil_id, spec in zip(coil_ids, report.coils, strict=True)],
        "driver": S.DriverRequirements(
            channels=driver.channels,
            bipolar=driver.bipolar,
            continuous_current_A=driver.continuous_current,
            peak_current_A=driver.peak_current,
            resistive_voltage_V=driver.resistive_voltage,
            supply_voltage_V=driver.supply_voltage,
            supply_suggested=driver.supply_suggested,
            peak_power_W=driver.peak_power,
            ampere_turn_rate_A_per_s=driver.ampere_turn_rate if np.isfinite(driver.ampere_turn_rate) else 0.0,
        ),
        "limits": limits_from_engine(report.limits),
        "heat": heat_from_engine(report.heat),
        "copper_mass_kg": report.copper_mass,
    }


def winding_report_from_engine(report: EngineReport, coil_ids: list[str]) -> S.WindingReport:
    return S.WindingReport(**winding_report_fields(report, coil_ids))


def coil_indices(doc: S.Scene, coil_ids: list[str] | None) -> list[int] | None:
    """Indices of `coil_ids` in the scene's coil list; None passes through."""
    if coil_ids is None:
        return None
    index = {c.id: k for k, c in enumerate(doc.coils)}
    missing = [i for i in coil_ids if i not in index]
    if missing:
        raise SceneError(f"unknown coil id(s): {', '.join(missing)}")
    return sorted({index[i] for i in coil_ids})
