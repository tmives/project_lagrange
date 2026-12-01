"""Wire-format schema (Pydantic). SI only.

Every key that carries a physical quantity ends in its unit (`_m`, `_A`,
`_T`, `_ms`), so a unit mistake at the API boundary is visible in review.
"""

from fluxlab_api.schema.results import (
    ArraySpec,
    AssumptionInfo,
    AxisProfileResponse,
    Health,
    ModelInfo,
    PresetInfo,
    ProbeResponse,
    QuadratureInfo,
    SliceCompute,
    SliceHeader,
    SliceStats,
)
from fluxlab_api.schema.scene import SCHEMA_VERSION, Coil, CoilDrive, CoilGeometry, DriveMode, Scene, Workspace
from fluxlab_api.schema.views import AxisProfileRequest, DriveModeRequest, Plane, ProbeRequest, SliceRequest

__all__ = [
    "SCHEMA_VERSION",
    "ArraySpec",
    "AssumptionInfo",
    "AxisProfileRequest",
    "AxisProfileResponse",
    "Coil",
    "CoilDrive",
    "CoilGeometry",
    "DriveMode",
    "DriveModeRequest",
    "Health",
    "ModelInfo",
    "Plane",
    "PresetInfo",
    "ProbeRequest",
    "ProbeResponse",
    "QuadratureInfo",
    "Scene",
    "SliceCompute",
    "SliceHeader",
    "SliceRequest",
    "SliceStats",
    "Workspace",
]
