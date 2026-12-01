"""Per-coil unit-current field basis and its cache.

B is linear in each coil's effective ampere-turns, so for a fixed set of
points

    B = sum_k (N_k I_k p_k) * b_k,      b_k = B of coil k at one ampere-turn.

`b_k` depends only on coil geometry and the points. Current, polarity and
enable edits are therefore a weighted sum over cached arrays; only geometry
or grid changes need a field computation.

Cache keys are content hashes (geometry, points, quadrature settings,
backend name), so the cache holds nothing that cannot be rebuilt and could be
moved to a shared store.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from fluxlab_engine.analysis.grids import points_key as hash_points
from fluxlab_engine.analysis.sampling import coil_validity
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, field_B
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization


def geometry_key(coil: CircularCoil) -> str:
    """Hash of everything about a coil that shapes its unit-current field.

    Uses the axis rather than the full orientation: roll about the axis does
    not change the field of an axisymmetric coil. Turns, current, polarity and
    `enabled` are excluded on purpose.
    """
    data = np.concatenate([coil.pose.position, coil.axis, [coil.inner_radius, coil.outer_radius, coil.length]])
    return hashlib.sha1(np.ascontiguousarray(data, dtype=float).tobytes()).hexdigest()


@dataclass(frozen=True, eq=False)
class CoilBasis:
    """Field of one coil at one effective ampere-turn, on a fixed point set."""

    b_unit: np.ndarray  # (n, 3) [T per ampere-turn]
    inside_winding: np.ndarray  # (n,) bool
    reduced_accuracy: np.ndarray  # (n,) bool

    @property
    def nbytes(self) -> int:
        return self.b_unit.nbytes + self.inside_winding.nbytes + self.reduced_accuracy.nbytes


def compute_basis(coil: CircularCoil, points: np.ndarray, disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                  backend: FieldBackend = DEFAULT_BACKEND) -> CoilBasis:
    pts = np.asarray(points, dtype=float).reshape(-1, 3)
    v = coil_validity(coil, pts, disc)
    return CoilBasis(field_B([coil.unit_drive()], pts, disc, backend), v.inside_winding, v.reduced_accuracy)


class BasisCache:
    """Thread-safe least-recently-used cache of `CoilBasis`, bounded by bytes."""

    def __init__(self, max_bytes: int = 256 * 1024 * 1024) -> None:
        self.max_bytes = max_bytes
        self._entries: OrderedDict[tuple, CoilBasis] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def nbytes(self) -> int:
        return self._bytes

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._bytes = 0

    def get(self, coil: CircularCoil, points: np.ndarray, points_key: str | None = None,
            disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
            backend: FieldBackend = DEFAULT_BACKEND) -> CoilBasis:
        """Basis of `coil` on `points`, computed on a miss.

        Pass `points_key` when the caller already has a content hash of the
        points (e.g. `PlaneGrid.key()`), to avoid hashing them again.
        """
        key = (geometry_key(coil), points_key or hash_points(points), disc, backend.name)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                self._entries.move_to_end(key)
                self.hits += 1
                return entry
            self.misses += 1
        # Computed outside the lock: concurrent misses on one key may compute
        # twice, which is wasteful but correct.
        entry = compute_basis(coil, points, disc, backend)
        with self._lock:
            if key not in self._entries:
                self._entries[key] = entry
                self._bytes += entry.nbytes
                while self._bytes > self.max_bytes and len(self._entries) > 1:
                    _, old = self._entries.popitem(last=False)
                    self._bytes -= old.nbytes
        return entry


@dataclass(frozen=True, eq=False)
class FieldSample:
    """Combined field on a point set, with validity masks."""

    B: np.ndarray  # (..., 3) [T]
    inside_winding: np.ndarray  # (...) bool
    reduced_accuracy: np.ndarray  # (...) bool
    contributing: tuple[int, ...]  # indices into the coil list that were summed

    @property
    def magnitude(self) -> np.ndarray:
        return np.linalg.norm(self.B, axis=-1)


def evaluate(coils: Sequence[CircularCoil], points, cache: BasisCache | None = None,
             points_key: str | None = None, include: Sequence[int] | None = None,
             disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
             backend: FieldBackend = DEFAULT_BACKEND) -> FieldSample:
    """Superposed B of the enabled coils on `points` via the unit-current basis.

    `include` restricts the sum to the given coil indices (for per-coil
    views); disabled coils never contribute. Masks cover contributing coils
    only. With `cache=None` every basis is computed afresh.
    """
    pts = np.asarray(points, dtype=float)
    shape = pts.shape[:-1]
    flat = pts.reshape(-1, 3)
    selected = range(len(coils)) if include is None else include
    contributing = tuple(k for k in selected if coils[k].enabled)

    b = np.zeros((len(flat), 3))
    inside = np.zeros(len(flat), dtype=bool)
    reduced = np.zeros(len(flat), dtype=bool)
    if contributing and cache is not None and points_key is None:
        points_key = hash_points(flat)
    for k in contributing:
        coil = coils[k]
        basis = cache.get(coil, flat, points_key, disc, backend) if cache is not None \
            else compute_basis(coil, flat, disc, backend)
        b += coil.ampere_turns * basis.b_unit
        inside |= basis.inside_winding
        reduced |= basis.reduced_accuracy
    reduced &= ~inside
    return FieldSample(b.reshape((*shape, 3)), inside.reshape(shape), reduced.reshape(shape), contributing)
