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
from fluxlab_engine.analysis.grids import BoxGrid, NodeGrid, PlaneGrid
from fluxlab_engine.analysis.hold import (
    DEFAULT_MAX_CURRENT,
    DEFAULT_MIN_FIELD,
    Authority,
    HoldLimits,
    HoldResult,
    Reserve,
    Stiffness,
    ball_stiffness,
    follow_hold,
    hold_solve,
    hold_solve_from_basis,
    reserve_directions,
)
from fluxlab_engine.analysis.holdmap import (
    DEFAULT_MAP_RESERVE_COUNT,
    DEFAULT_RESERVE_REQUIREMENT,
    STATUS_NAMES,
    HoldMap,
    MapCancelled,
    Scorecard,
    Statistic,
    hold_map,
)
from fluxlab_engine.analysis.probe import ProbeResult, probe
from fluxlab_engine.analysis.region import (
    KEEPOUT_TOLERANCE,
    ball_centre_region,
    keepout_box,
    keepout_clearance,
    region_grid,
    region_slice,
    winding_box_clearance,
    winding_gap,
)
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
from fluxlab_engine.model.scene import DEFAULT_BALL_CLEARANCE, DEFAULT_COIL_KEEPOUT, Scene, Workspace
from fluxlab_engine.model.target import DEFAULT_GRAVITY, STANDARD_GRAVITY, MagneticSphere

__version__ = "0.1.0.dev0"

__all__ = [
    "COPPER_RESISTIVITY_20C",
    "DEFAULT_BALL_CLEARANCE",
    "DEFAULT_COIL_KEEPOUT",
    "DEFAULT_FILL_FACTOR",
    "DEFAULT_GRAVITY",
    "DEFAULT_MAP_RESERVE_COUNT",
    "DEFAULT_MAX_CURRENT",
    "DEFAULT_MIN_FIELD",
    "DEFAULT_RESERVE_REQUIREMENT",
    "KEEPOUT_TOLERANCE",
    "STANDARD_GRAVITY",
    "STATUS_NAMES",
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
    "HoldMap",
    "HoldResult",
    "LineEnd",
    "MagneticSphere",
    "MapCancelled",
    "NodeGrid",
    "PlaneGrid",
    "Pose",
    "ProbeResult",
    "Reserve",
    "Scene",
    "SceneField",
    "Scorecard",
    "SeedStatus",
    "Statistic",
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
    "ball_centre_region",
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
    "follow_hold",
    "geometry_key",
    "has_winding_section",
    "hold_map",
    "hold_solve",
    "hold_solve_from_basis",
    "keepout_box",
    "keepout_clearance",
    "on_axis_profile",
    "probe",
    "reduced_accuracy",
    "region_grid",
    "region_slice",
    "reserve_directions",
    "target_force",
    "trace_field_lines",
    "validity",
    "winding_box_clearance",
    "winding_clearance",
    "winding_copper",
    "winding_gap",
    "winding_resistance",
]
