"""Requests for computed views. Each carries the scene it applies to, so the
server keeps no session state."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from fluxlab_api.schema.scene import Finite, Scene, Vec3, WireModel

MAX_RESOLUTION = 512
MAX_PROBE_POINTS = 1000


class Plane(WireModel):
    """Rectangular slice: centred on `origin_m`, spanning +-half extents along
    the unit vectors `u` and `v` (perpendicular), sampled at cell centres."""

    origin_m: Vec3
    u: Vec3 = Field(description="In-plane direction of image columns (dimensionless)")
    v: Vec3 = Field(description="In-plane direction of image rows (dimensionless)")
    half_extent_u_m: Annotated[Finite, Field(gt=0)]
    half_extent_v_m: Annotated[Finite, Field(gt=0)]
    resolution_u: Annotated[int, Field(ge=2, le=MAX_RESOLUTION)]
    resolution_v: Annotated[int, Field(ge=2, le=MAX_RESOLUTION)]


class SliceRequest(WireModel):
    scene: Scene
    plane: Plane
    coil_ids: list[str] | None = Field(
        default=None, description="Restrict the field to these coils (per-coil view); null means all enabled coils")


class ProbeRequest(WireModel):
    scene: Scene
    points_m: Annotated[list[Vec3], Field(min_length=1, max_length=MAX_PROBE_POINTS)]


class AxisProfileRequest(WireModel):
    scene: Scene
    coil_id: str
    half_length_m: Annotated[Finite, Field(gt=0)] | None = Field(
        default=None, description="Half length of the sampled segment; null picks 4x the coil's largest dimension")
    samples: Annotated[int, Field(ge=2, le=2001)] = 201


class DriveModeRequest(WireModel):
    scene: Scene
    mode: Literal["gradient", "uniform_x", "uniform_y", "uniform_z"]
