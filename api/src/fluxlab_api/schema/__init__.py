"""Wire-format schema (Pydantic). SI only.

Every key that carries a physical quantity ends in its unit (`_m`, `_A`,
`_T`, `_ms`), so a unit mistake at the API boundary is visible in review.
"""

from fluxlab_api.schema.results import (
    ArraySpec,
    ArrowsHeader,
    AssumptionInfo,
    AxisProfileResponse,
    FieldCompute,
    FieldStats,
    Health,
    ModelInfo,
    PresetInfo,
    ProbeResponse,
    QuadratureInfo,
    SliceHeader,
)
from fluxlab_api.schema.scene import SCHEMA_VERSION, Coil, CoilDrive, CoilGeometry, DriveMode, Scene, Workspace
from fluxlab_api.schema.views import (
    ArrowsRequest,
    AxisProfileRequest,
    Box,
    DriveModeRequest,
    Plane,
    ProbeRequest,
    SliceRequest,
)

__all__ = [
    "SCHEMA_VERSION",
    "ArraySpec",
    "ArrowsHeader",
    "ArrowsRequest",
    "AssumptionInfo",
    "AxisProfileRequest",
    "AxisProfileResponse",
    "Box",
    "Coil",
    "CoilDrive",
    "CoilGeometry",
    "DriveMode",
    "DriveModeRequest",
    "FieldCompute",
    "FieldStats",
    "Health",
    "ModelInfo",
    "Plane",
    "PresetInfo",
    "ProbeRequest",
    "ProbeResponse",
    "QuadratureInfo",
    "Scene",
    "SliceHeader",
    "SliceRequest",
    "Workspace",
]
