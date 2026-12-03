"""The scene document: the single source of truth for a coil arrangement.

Saved, loaded and sent in this form. Geometry (what a coil is and where) is
kept apart from drive (how it is energised): only geometry edits require a
new field computation.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1
MAX_COILS = 32

Finite = Annotated[float, Field(allow_inf_nan=False)]
Vec3 = tuple[Finite, Finite, Finite]
Quat = tuple[Finite, Finite, Finite, Finite]

#: How the coils' polarity/enabled states were last set. "custom" means edited by hand.
DriveMode = Literal["gradient", "uniform_x", "uniform_y", "uniform_z", "custom"]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Workspace(WireModel):
    """Axis-aligned control volume in the world frame (Z up)."""

    bounds_m: tuple[Vec3, Vec3] = Field(description="[lower corner, upper corner]")
    grid_spacing_m: Annotated[Finite, Field(gt=0)]
    ball_clearance_m: Annotated[Finite, Field(ge=0)] = Field(
        default=0.003, description="Gap kept between the ball's surface and the faces of the workspace: the "
                                   "ball's centre stays this plus its radius inside every face")
    coil_keepout_m: Annotated[Finite, Field(ge=0)] = Field(
        default=0.005, description="Margin around the workspace that no winding should enter")


class CoilGeometry(WireModel):
    position_m: Vec3 = Field(description="Centre of the winding")
    orientation_quat_xyzw: Quat = Field(
        description="Rotation from the coil frame (+z = coil axis) to the world frame; scalar-last quaternion")
    inner_radius_m: Annotated[Finite, Field(gt=0)]
    outer_radius_m: Annotated[Finite, Field(gt=0)]
    length_m: Annotated[Finite, Field(ge=0)] = Field(description="Axial length of the winding")
    turns: Annotated[int, Field(ge=1)]
    fill_factor: Annotated[Finite, Field(gt=0, le=1)] = Field(
        default=0.6, description="Share of the winding cross-section that is copper; sets resistance, power "
                                 "and current density, not the field")


class CoilDrive(WireModel):
    current_A: Finite = Field(description="Signed command current per turn")
    polarity: Literal[1, -1] = Field(description="Wiring sense; effective ampere-turns = turns x current x polarity")
    enabled: bool


class Coil(WireModel):
    id: Annotated[str, Field(min_length=1, max_length=64)]
    name: Annotated[str, Field(max_length=120)]
    geometry: CoilGeometry
    drive: CoilDrive


Positive = Annotated[Finite, Field(gt=0)]


class Target(WireModel):
    """The magnetic ball the coils act on: a uniformly magnetised sphere.

    Its dipole moment is `remanence_T` x volume / mu0 and its mass is
    `density_kg_m3` x volume, unless a measured value is given.
    """

    name: Annotated[str, Field(max_length=120)] = "Ball"
    position_m: Vec3 = Field(description="Centre of the sphere")
    diameter_m: Positive
    remanence_T: Positive = Field(description="Remanence Br of the magnet material")
    density_kg_m3: Positive
    moment_A_m2: Positive | None = Field(
        default=None, description="Measured dipole moment; replaces the value from remanence and volume")
    mass_kg: Positive | None = Field(
        default=None, description="Measured mass; replaces the value from density and volume")
    moment_direction: Vec3 | None = Field(
        default=None,
        description="Direction of the moment (south to north pole) in the world frame, any length; "
                    "null: the sphere is free to turn and its moment lies along B")


class Scene(WireModel):
    schema_version: Literal[1]
    workspace: Workspace
    coils: Annotated[list[Coil], Field(max_length=MAX_COILS)]
    drive_mode: DriveMode | None = Field(
        default=None, description="Set for arrangements that offer drive modes (the six-coil cube)")
    target: Target | None = Field(
        default=None, description="The magnetic ball the coils act on; null: the scene has none")

    @model_validator(mode="after")
    def _unique_coil_ids(self) -> Scene:
        ids = [c.id for c in self.coils]
        if len(set(ids)) != len(ids):
            raise ValueError("coil ids must be unique")
        return self
