"""Scene document <-> engine dataclasses. The only place the two meet."""

from __future__ import annotations

from typing import Literal, cast

import numpy as np

from fluxlab_api import schema as S
from fluxlab_engine import BoxGrid, CircularCoil, MagneticSphere, PlaneGrid, Pose
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import Workspace as EngineWorkspace


class SceneError(ValueError):
    """The request is well-formed but describes something the model rejects."""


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


def scene_to_engine(doc: S.Scene) -> EngineScene:
    try:
        lower, upper = (np.array(corner, dtype=float) for corner in doc.workspace.bounds_m)
        workspace = EngineWorkspace(lower, upper, doc.workspace.grid_spacing_m, doc.workspace.ball_clearance_m,
                                    doc.workspace.coil_keepout_m)
    except ValueError as e:
        raise SceneError(str(e)) from e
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
        workspace=S.Workspace(
            bounds_m=(tuple(scene.workspace.lower.tolist()), tuple(scene.workspace.upper.tolist())),
            grid_spacing_m=scene.workspace.grid_spacing,
            ball_clearance_m=scene.workspace.ball_clearance,
            coil_keepout_m=scene.workspace.coil_keepout,
        ),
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


def coil_indices(doc: S.Scene, coil_ids: list[str] | None) -> list[int] | None:
    """Indices of `coil_ids` in the scene's coil list; None passes through."""
    if coil_ids is None:
        return None
    index = {c.id: k for k, c in enumerate(doc.coils)}
    missing = [i for i in coil_ids if i not in index]
    if missing:
        raise SceneError(f"unknown coil id(s): {', '.join(missing)}")
    return sorted({index[i] for i in coil_ids})
