"""FluxLab EM engine: the field of circular air-core coils, its gradient,
the force on a magnetic sphere, and the currents that hold it.

All quantities are SI: metres, amperes, tesla. Unit conversion belongs to
the UI/API boundary, never inside this package. The package does no I/O and
never imports web or API code.
"""

from fluxlab_engine.analysis.axis_profile import AxisProfile, on_axis_profile
from fluxlab_engine.analysis.basis import BasisCache, CoilBasis, FieldSample, evaluate, geometry_key
from fluxlab_engine.analysis.copper import (
    COPPER_RESISTIVITY_20C,
    WindingCopper,
    has_winding_section,
    winding_copper,
    winding_resistance,
)
from fluxlab_engine.analysis.fieldlines import (
    FieldLines,
    LineEnd,
    SeedStatus,
    TraceSettings,
    bore_seeds,
    default_trace_bounds,
    field_lines,
    trace_field_lines,
)
from fluxlab_engine.analysis.force import (
    Actuation,
    TargetForce,
    actuation,
    dipole_force,
    dipole_torque,
    target_force,
)
from fluxlab_engine.analysis.grids import BoxGrid, PlaneGrid
from fluxlab_engine.analysis.hold import (
    DEFAULT_MAX_CURRENT,
    DEFAULT_MIN_FIELD,
    Authority,
    HoldLimits,
    HoldResult,
    Reserve,
    Stiffness,
    ball_stiffness,
    hold_solve,
    reserve_directions,
)
from fluxlab_engine.analysis.probe import ProbeResult, probe
from fluxlab_engine.analysis.sampling import Validity, validity
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import (
    field_B,
    field_B_per_coil,
    field_gradient,
    field_gradient_per_coil,
    reduced_accuracy,
    winding_clearance,
)
from fluxlab_engine.fields.hessian import field_hessian, field_hessian_per_coil
from fluxlab_engine.fields.tabulated import DirectField, SceneField, TableCache, TableSettings, TabulatedField
from fluxlab_engine.model.coil import DEFAULT_FILL_FACTOR, CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization, Discretization, filament_loops
from fluxlab_engine.model.pose import Pose
from fluxlab_engine.model.scene import Scene, Workspace
from fluxlab_engine.model.target import DEFAULT_GRAVITY, STANDARD_GRAVITY, MagneticSphere

__version__ = "0.1.0.dev0"

__all__ = [
    "COPPER_RESISTIVITY_20C",
    "DEFAULT_FILL_FACTOR",
    "DEFAULT_GRAVITY",
    "DEFAULT_MAX_CURRENT",
    "DEFAULT_MIN_FIELD",
    "STANDARD_GRAVITY",
    "Actuation",
    "AdaptiveDiscretization",
    "Authority",
    "AxisProfile",
    "BasisCache",
    "BoxGrid",
    "CircularCoil",
    "CoilBasis",
    "DirectField",
    "Discretization",
    "FieldBackend",
    "FieldLines",
    "FieldSample",
    "HoldLimits",
    "HoldResult",
    "LineEnd",
    "MagneticSphere",
    "PlaneGrid",
    "Pose",
    "ProbeResult",
    "Reserve",
    "Scene",
    "SceneField",
    "SeedStatus",
    "Stiffness",
    "TableCache",
    "TableSettings",
    "TabulatedField",
    "TargetForce",
    "TraceSettings",
    "Validity",
    "WindingCopper",
    "Workspace",
    "actuation",
    "ball_stiffness",
    "bore_seeds",
    "default_trace_bounds",
    "dipole_force",
    "dipole_torque",
    "evaluate",
    "field_B",
    "field_B_per_coil",
    "field_gradient",
    "field_gradient_per_coil",
    "field_hessian",
    "field_hessian_per_coil",
    "field_lines",
    "filament_loops",
    "geometry_key",
    "has_winding_section",
    "hold_solve",
    "on_axis_profile",
    "probe",
    "reduced_accuracy",
    "reserve_directions",
    "target_force",
    "trace_field_lines",
    "validity",
    "winding_clearance",
    "winding_copper",
    "winding_resistance",
]
