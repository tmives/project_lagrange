"""Schema rules: SI with unit-suffixed keys, strict fields, round trips."""

import math
import types
import typing

import pytest
from pydantic import BaseModel, ValidationError

from fluxlab_api import schema as S
from fluxlab_api.convert import SceneError, scene_from_engine, scene_to_engine
from fluxlab_engine import presets as P

UNIT_SUFFIXES = ("_m", "_A", "_T", "_ms")
# Float-valued fields that are genuinely dimensionless.
DIMENSIONLESS = {"u", "v", "orientation_quat_xyzw", "max_rel_deviation", "accuracy_target",
                 "reduced_accuracy_fraction", "tolerance", "field_line_accuracy_target"}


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
            if _mentions_float(field.annotation) and name not in DIMENSIONLESS:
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
