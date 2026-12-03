from __future__ import annotations

from typing import Literal, cast

from fastapi import APIRouter, HTTPException

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, scene_from_engine, scene_to_engine
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import presets as P

router = APIRouter(prefix="/api", tags=["scene"])


@router.get("/presets")
def list_presets() -> list[S.PresetInfo]:
    return [S.PresetInfo(id=p.id, name=p.name, description=p.description,
                         drive_modes=[cast(S.DriveMode, m) for m in p.drive_modes],
                         default_drive_mode=cast(S.DriveMode | None, p.default_drive_mode))
            for p in P.PRESETS.values()]


@router.get("/presets/{preset_id}")
def get_preset(preset_id: str,
               drive_mode: Literal["gradient", "uniform_x", "uniform_y", "uniform_z"] | None = None) -> S.Scene:
    """A preset as an ordinary, fully editable scene document."""
    preset = P.PRESETS.get(preset_id)
    if preset is None:
        raise HTTPException(404, f"unknown preset {preset_id!r}")
    if drive_mode is not None and drive_mode not in preset.drive_modes:
        raise SceneError(f"preset {preset_id!r} has no drive mode {drive_mode!r}")
    mode = cast(S.DriveMode | None, drive_mode or preset.default_drive_mode)
    return scene_from_engine(P.build_preset(preset_id, drive_mode=mode), drive_mode=mode)


@router.post("/scene/validate")
def validate_scene(scene: S.Scene) -> S.Scene:
    """Check a scene against the schema and the engine's model constraints.

    Returns the scene unchanged apart from normalising orientation
    quaternions and the ball's moment direction. The server stores nothing.
    """
    engine_scene = scene_to_engine(scene)
    return scene_from_engine(engine_scene, scene.drive_mode, [c.id for c in scene.coils])


@router.post("/scene/drive-mode")
def set_drive_mode(request: S.DriveModeRequest) -> S.Scene:
    """Apply a drive mode: sets polarity and enabled from coil geometry; currents and geometry are untouched."""
    engine_scene = scene_to_engine(request.scene)
    try:
        workspace = engine_scene.workspace
        coils = P.apply_drive_mode(engine_scene.coils, request.mode, workspace.center)
    except ValueError as e:
        raise SceneError(str(e)) from e
    return scene_from_engine(EngineScene(coils, workspace, engine_scene.target), request.mode,
                             [c.id for c in request.scene.coils])
