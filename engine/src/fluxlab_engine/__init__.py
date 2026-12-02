"""FluxLab EM engine.

All quantities are SI: metres, amperes, tesla. Unit conversion belongs to
the UI/API boundary, never inside this package. The package does no I/O and
never imports web or API code.
"""

from fluxlab_engine.analysis.axis_profile import AxisProfile, on_axis_profile
from fluxlab_engine.analysis.basis import BasisCache, CoilBasis, FieldSample, evaluate, geometry_key
from fluxlab_engine.analysis.grids import BoxGrid, PlaneGrid
from fluxlab_engine.analysis.probe import ProbeResult, probe
from fluxlab_engine.analysis.sampling import Validity, validity
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import field_B, field_B_per_coil, reduced_accuracy, winding_clearance
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization, Discretization, filament_loops
from fluxlab_engine.model.pose import Pose
from fluxlab_engine.model.scene import Scene, Workspace

__version__ = "0.1.0.dev0"

__all__ = [
    "AdaptiveDiscretization",
    "AxisProfile",
    "BasisCache",
    "BoxGrid",
    "CircularCoil",
    "CoilBasis",
    "Discretization",
    "FieldBackend",
    "FieldSample",
    "PlaneGrid",
    "Pose",
    "ProbeResult",
    "Scene",
    "Validity",
    "Workspace",
    "evaluate",
    "field_B",
    "field_B_per_coil",
    "filament_loops",
    "geometry_key",
    "on_axis_profile",
    "probe",
    "reduced_accuracy",
    "validity",
    "winding_clearance",
]
