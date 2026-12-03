"""The winding spec of a scene's coils: what to wind, and what the drivers must give."""

from __future__ import annotations

from fastapi import APIRouter

from fluxlab_api import schema as S
from fluxlab_api.convert import (
    SceneError,
    heat_to_engine,
    limits_to_engine,
    scene_from_engine,
    scene_to_engine,
    winding_report_fields,
)
from fluxlab_engine import Scene as EngineScene
from fluxlab_engine import WindingRule, has_winding_section, rewind, winding_report

router = APIRouter(prefix="/api", tags=["winding"])


@router.post("/winding/spec")
def winding_spec(request: S.WindingSpecRequest) -> S.WindingSpecResponse:
    """Turns, wire, resistance, mass, inductance, heat limit and driver requirements of every coil.

    The spec is of the coils as they are in the scene: from the section, the
    turn count and the fill factor of each, the copper model (20 °C), the
    heat model of the request and the current limits. A coil whose copper
    area per turn is not that of a wire gauge is given the nearest gauge and
    marked as not exact.

    With `rewind` the turns and the fill factor are chosen first: the most
    turns of one gauge that fit the section and keep the coil within the
    heat limit at the current limit of the hold. Each coil keeps its place,
    its section and its ampere-turns, so the field of the scene does not
    change; the scene so rewound comes back with the spec.

    The winding spec covers every coil, enabled or not.
    """
    scene = scene_to_engine(request.scene)
    limits, heat = limits_to_engine(request.limits), heat_to_engine(request.heat)
    for coil in scene.coils:
        if not has_winding_section(coil):
            raise SceneError(
                f"{coil.name}: the winding has no cross-section area, so it has no winding spec; "
                "give it an inner and outer diameter and a length")
    coils = scene.coils
    if request.rewind is not None:
        try:
            rule = WindingRule.for_limits(limits, max_fill=request.rewind.max_fill, heat=heat,
                                          wire=request.rewind.wire,
                                          max_ampere_turns=request.rewind.max_ampere_turns_A)
            coils = tuple(rewind(coil, rule) for coil in coils)
        except ValueError as e:
            raise SceneError(str(e)) from e
    report = winding_report(coils, limits, heat, request.supply_voltage_V)
    ids = [coil.id for coil in request.scene.coils]
    return S.WindingSpecResponse(
        **winding_report_fields(report, ids),
        scene=scene_from_engine(EngineScene(coils, scene.workspace, scene.target), request.scene.drive_mode, ids),
        rewound=request.rewind is not None,
    )
