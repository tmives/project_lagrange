from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.sampling import validity
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, field_B_per_coil
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization


@dataclass(frozen=True, eq=False)
class ProbeResult:
    """Field at probe points [T], combined and per coil, with validity masks."""

    B: np.ndarray  # (n, 3)
    per_coil: np.ndarray  # (n_coils, n, 3); zeros for disabled coils
    inside_winding: np.ndarray  # (n,) bool
    reduced_accuracy: np.ndarray  # (n,) bool

    @property
    def magnitude(self) -> np.ndarray:
        return np.linalg.norm(self.B, axis=-1)


def probe(coils: Sequence[CircularCoil], points, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
          backend: FieldBackend = DEFAULT_BACKEND) -> ProbeResult:
    """Evaluate B at arbitrary points with a per-coil breakdown."""
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    per = field_B_per_coil(coils, pts, disc, backend)
    v = validity(coils, pts, disc)
    return ProbeResult(per.sum(axis=0), per, v.inside_winding, v.reduced_accuracy)
