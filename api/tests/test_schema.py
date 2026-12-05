"""Schema rules: SI with unit-suffixed keys, strict fields, round trips."""

import math
import types
import typing

import pytest
from pydantic import BaseModel, ValidationError

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, scene_from_engine, scene_to_engine
from fluxlab_engine import presets as P

UNIT_SUFFIXES = ("_m", "_A", "_T", "_ms", "_kg", "_kg_m3", "_A_m2", "_N", "_N_m", "_T_per_m", "_m_s2",
                 "_ohm", "_ohm_m", "_V", "_W", "_m2", "_A_per_m2", "_N_per_m", "_N_per_A", "_rad", "_K", "_C", "_H",
                 "_W_per_m2_K", "_per_K", "_A_per_s", "_m3")
# Float-valued fields that are genuinely dimensionless.
DIMENSIONLESS = {"u", "v", "orientation_quat_xyzw", "max_rel_deviation", "accuracy_target",
                 "reduced_accuracy_fraction", "tolerance", "field_line_accuracy_target", "moment_direction",
                 "fill_factor", "eigenvectors", "unstable_direction", "directions", "reserve_direction",
                 "frozen_reserve_direction", "direct_principal_directions", "turning_principal_directions",
                 "net_force_per_weight", "coverage", "reserve_requirement", "default_reserve_requirement", "fraction",
                 "max_fill", "layers", "turns_per_layer", "phase_fraction", "peak_ratio"}
# Figures of a statistic: the key that holds the statistic carries the unit.
UNIT_IN_PARENT = {"worst", "median", "best"}


def _models() -> list[type[BaseModel]]:
    return [m for m in vars(S).values() if isinstance(m, type) and issubclass(m, BaseModel)]


def _mentions_float(annotation) -> bool:
    if annotation is float:
        return True
    return any(_mentions_float(a) for a in typing.get_args(annotation))


def test_every_float_field_names_its_unit():
    assert len(_models()) >= 15
    for model in _models():
        for name, field in model.model_fields.items():
            if model is S.ScoreStatistic and name in UNIT_IN_PARENT:
                continue
            if field.annotation is S.ScoreStatistic or (_mentions_float(field.annotation)
                                                        and name not in DIMENSIONLESS):
                assert name.endswith(UNIT_SUFFIXES), f"{model.__name__}.{name} carries a float but no unit suffix"


def test_every_model_forbids_unknown_fields():
    for model in _models():
        assert model.model_config.get("extra") == "forbid", model.__name__


@pytest.mark.parametrize("preset_id", sorted(P.PRESETS))
def test_scene_round_trip_is_lossless(preset_id):
    doc = scene_from_engine(P.build_preset(preset_id), drive_mode=None)
    again = scene_from_engine(scene_to_engine(doc), None, [c.id for c in doc.coils])
    assert again.model_dump_json() == doc.model_dump_json()
    assert S.Scene.model_validate_json(doc.model_dump_json()) == doc


def _scene_dict() -> dict:
    return scene_from_engine(P.single_coil()).model_dump()


def test_schema_version_is_required_and_checked():
    doc = _scene_dict()
    assert doc["schema_version"] == 1
    for bad in (2, 0, "1.0"):
        with pytest.raises(ValidationError):
            S.Scene.model_validate({**doc, "schema_version": bad})
    del doc["schema_version"]
    with pytest.raises(ValidationError):
        S.Scene.model_validate(doc)


def test_keys_without_unit_suffix_are_rejected():
    doc = _scene_dict()
    geometry = doc["coils"][0]["geometry"]
    geometry["inner_radius"] = geometry.pop("inner_radius_m")
    with pytest.raises(ValidationError):
        S.Scene.model_validate(doc)


@pytest.mark.parametrize("path,value", [
    (("geometry", "inner_radius_m"), 0.0),
    (("geometry", "inner_radius_m"), math.nan),
    (("geometry", "outer_radius_m"), math.inf),
    (("geometry", "length_m"), -0.001),
    (("geometry", "turns"), 0),
    (("geometry", "turns"), 2.5),
    (("geometry", "position_m"), [0, 0]),
    (("geometry", "orientation_quat_xyzw"), [0, 0, 1]),
    (("drive", "polarity"), 0),
    (("drive", "polarity"), 2),
    (("drive", "current_A"), math.inf),
    (("drive", "enabled"), "maybe"),
])
def test_invalid_coil_values_are_rejected_by_the_schema(path, value):
    doc = _scene_dict()
    doc["coils"][0][path[0]][path[1]] = value
    with pytest.raises(ValidationError):
        S.Scene.model_validate(doc)


def _ball() -> dict:
    return {"name": "Ball", "position_m": [0, 0, 0], "diameter_m": 0.0127, "remanence_T": 1.3,
            "density_kg_m3": 7500.0}


def test_target_is_optional_and_round_trips():
    doc = _scene_dict()
    assert doc["target"] is None
    del doc["target"]
    assert S.Scene.model_validate(doc).target is None  # documents saved before the ball existed

    full = {**_ball(), "moment_A_m2": 1.05, "mass_kg": 0.0079, "moment_direction": [0, 0, 2]}
    scene = S.Scene.model_validate({**doc, "target": full})
    engine = scene_to_engine(scene)
    assert engine.target is not None
    assert engine.target.moment == 1.05 and engine.target.mass == 0.0079 and not engine.target.is_free
    again = scene_from_engine(engine, None, [c.id for c in scene.coils])
    assert again.target is not None and again.target.moment_direction == (0.0, 0.0, 1.0)
    assert again.target.model_dump(exclude={"moment_direction"}) == scene.target.model_dump(
        exclude={"moment_direction"})


@pytest.mark.parametrize("field,value", [
    ("diameter_m", 0.0), ("diameter_m", -0.01), ("remanence_T", 0.0), ("density_kg_m3", math.nan),
    ("moment_A_m2", 0.0), ("mass_kg", -1.0), ("position_m", [0, 0]), ("moment_direction", [0, math.inf, 0]),
    ("diameter", 0.0127),
])
def test_invalid_target_values_are_rejected_by_the_schema(field, value):
    with pytest.raises(ValidationError):
        S.Scene.model_validate({**_scene_dict(), "target": {**_ball(), field: value}})


def test_a_target_without_a_direction_to_point_in_is_a_scene_error():
    doc = S.Scene.model_validate({**_scene_dict(), "target": {**_ball(), "moment_direction": [0, 0, 0]}})
    with pytest.raises(SceneError, match="direction"):
        scene_to_engine(doc)


def test_duplicate_coil_ids_are_rejected():
    doc = _scene_dict()
    doc["coils"].append(doc["coils"][0])
    with pytest.raises(ValidationError, match="unique"):
        S.Scene.model_validate(doc)


def test_model_constraints_beyond_the_schema_raise_scene_errors():
    doc = _scene_dict()
    doc["coils"][0]["geometry"]["inner_radius_m"] = 0.06  # larger than the outer radius
    with pytest.raises(SceneError, match="Coil 1"):
        scene_to_engine(S.Scene.model_validate(doc))

    doc = _scene_dict()
    doc["coils"][0]["geometry"]["orientation_quat_xyzw"] = [0, 0, 0, 0]
    with pytest.raises(SceneError, match="quaternion"):
        scene_to_engine(S.Scene.model_validate(doc))

    doc = _scene_dict()
    doc["workspace"]["bounds_m"] = [[0, 0, 0], [0.1, 0.1, 0.0]]
    with pytest.raises(SceneError, match="workspace"):
        scene_to_engine(S.Scene.model_validate(doc))


def test_union_annotations_are_inspected():
    assert _mentions_float(float | None)
    assert _mentions_float(list[tuple[float, float, float]])
    assert not _mentions_float(types.UnionType) and not _mentions_float(int | None)


# --- the shape of the workspace ------------------------------------------------------------------------------


def _sphere_workspace(**changes) -> dict:
    return {"shape": "sphere", "center_m": (0.01, 0.0, -0.02), "radius_m": 0.045, "grid_spacing_m": 0.0127,
            "ball_clearance_m": 0.002, "coil_keepout_m": 0.004, **changes}


def test_a_workspace_names_its_shape_and_a_document_without_one_holds_a_box():
    doc = _scene_dict()
    assert doc["workspace"]["shape"] == "box"
    scene = S.Scene.model_validate(doc)
    assert isinstance(scene.workspace, S.BoxWorkspace)
    # Documents saved before workspaces had a shape.
    old = _scene_dict()
    del old["workspace"]["shape"]
    assert S.Scene.model_validate(old) == scene
    assert "shape" not in old["workspace"]  # the document given is left as it was
    # A shape that is not one, and the fields of the other shape.
    for bad in ({"shape": "cylinder"}, {"shape": "sphere"}, {"center_m": (0, 0, 0)}, {"radius_m": 0.05}):
        with pytest.raises(ValidationError):
            S.Scene.model_validate({**doc, "workspace": {**doc["workspace"], **bad}})


def test_a_spherical_workspace_round_trips():
    doc = {**_scene_dict(), "workspace": _sphere_workspace()}
    scene = S.Scene.model_validate(doc)
    assert isinstance(scene.workspace, S.SphereWorkspace)
    engine = scene_to_engine(scene)
    assert engine.workspace.shape == "sphere"
    assert engine.workspace.volume.radius == 0.045 and tuple(engine.workspace.center) == (0.01, 0.0, -0.02)
    assert (engine.workspace.grid_spacing, engine.workspace.ball_clearance, engine.workspace.coil_keepout) == (
        0.0127, 0.002, 0.004)
    again = scene_from_engine(engine, None, [c.id for c in scene.coils])
    assert again.model_dump_json() == scene.model_dump_json()
    assert S.Scene.model_validate_json(scene.model_dump_json()) == scene
    # The margins have their defaults, as in a box.
    short = _sphere_workspace()
    del short["ball_clearance_m"], short["coil_keepout_m"]
    workspace = S.Scene.model_validate({**doc, "workspace": short}).workspace
    assert (workspace.ball_clearance_m, workspace.coil_keepout_m) == (0.003, 0.005)


@pytest.mark.parametrize("changes", [
    {"radius_m": 0.0}, {"radius_m": -0.01}, {"radius_m": math.inf}, {"center_m": (0, 0)},
    {"center_m": (0, math.nan, 0)}, {"bounds_m": ((-1, -1, -1), (1, 1, 1))}, {"coil_keepout_m": -0.001},
    {"grid_spacing_m": 0.0},
])
def test_invalid_spherical_workspaces_are_rejected_by_the_schema(changes):
    with pytest.raises(ValidationError):
        S.Scene.model_validate({**_scene_dict(), "workspace": _sphere_workspace(**changes)})
