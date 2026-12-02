"""Tabulated coil fields: a fast, approximate copy of the field for tracing.

A field-line tracer evaluates B thousands of times at a few points each,
which the adaptive quadrature in `biot_savart` is far too slow for. A
circular coil's field is axisymmetric, so per ampere-turn it is two functions
of two variables, b_rho(rho, z) and b_z(rho, z), in the coil's own frame.
`MeridianTable` samples them once with the quadrature and interpolates with a
cubic spline; `TabulatedField` sums the tables of a scene's coils.

The table depends only on the winding's shape (inner radius, outer radius,
length). It does not depend on where the coil is, how it is oriented, or on
turns and current, so identical coils share one table and moving a coil
needs no field computation at all.

What the table is not: it is not the value the engine stands behind. Its error
against `biot_savart.field_B` is measured in the tests and the validation
report (below 1e-3 where it is not flagged). Probes, slices and arrows never
use it.

Grid. The field varies on the scale of the distance to the winding, so the
nodes are uniform across the winding itself and their spacing grows in
proportion to the distance from it (see `GradedAxis`). The spline is taken in
node-index space, where such a grid is uniform.

Close to the copper. B has a kink at the winding surface (curl B jumps from
zero to mu0 J), which a smooth spline cannot follow: the error decays over a
few cells on either side. Values closer to the winding than
`TableSettings.flag_cells` cells are therefore reported as reduced accuracy,
in addition to the points the quadrature itself flags.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.biot_savart import DEFAULT_DISCRETIZATION, field_B
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization
from fluxlab_engine.model.pose import Pose


@dataclass(frozen=True)
class TableSettings:
    """Resolution of a `MeridianTable`.

    `cells_across`: the cell size at the winding surface is the winding's
    smaller dimension divided by this.
    `min_cell_fraction`: lower bound on that cell size as a fraction of the
    outer radius, so that a thin winding does not demand a huge table. A
    winding thinner than a few such cells is not resolved: to the table it is
    a current sheet.
    `growth`: away from the winding surfaces, the cell size grows by this
    fraction of the distance from the nearest one.
    `flag_cells`: values closer to the winding than this many cells are
    flagged as reduced accuracy (more for an unresolved winding, see
    `flag_clearance`).
    `headroom`: a table is built to reach this many times as far as asked,
    so that moving a coil or widening the view seldom needs a new one. Cheap:
    the grid is logarithmic far from the winding, and the far nodes need
    only a low quadrature order.
    `quadrature`: how the node values are computed: by default exactly as
    every other value in the engine.
    """

    cells_across: int = 40
    min_cell_fraction: float = 1.0 / 200.0
    growth: float = 0.03
    flag_cells: float = 4.0
    headroom: float = 4.0
    quadrature: AdaptiveDiscretization = DEFAULT_DISCRETIZATION

    def __post_init__(self) -> None:
        if self.cells_across < 4:
            raise ValueError("cells_across must be >= 4")
        if not (0 < self.min_cell_fraction < 1):
            raise ValueError("min_cell_fraction must be in (0, 1)")
        if not (0 < self.growth < 1):
            raise ValueError("growth must be in (0, 1)")
        if self.flag_cells < 0:
            raise ValueError("flag_cells must be >= 0")
        if self.headroom < 1:
            raise ValueError("headroom must be >= 1")

    def cell_size(self, inner_radius: float, outer_radius: float, length: float) -> float:
        """Node spacing [m] at the winding surfaces of the given shape."""
        return max(min(outer_radius - inner_radius, length) / self.cells_across,
                   outer_radius * self.min_cell_fraction)

    def flag_clearance(self, inner_radius: float, outer_radius: float, length: float) -> float:
        """Clearance [m] below which a table value is not trusted.

        The spline's error from the kink at the winding surface falls by
        `_SPLINE_DECAY` per cell and is proportional to the cell size over
        the winding's smaller dimension. Where the lower bound on the cell
        size makes that ratio larger than 1 / cells_across, the band is
        widened by as many cells as bring the error back down; a winding
        thinner than a cell counts as a sheet (ratio 1).
        """
        cell = self.cell_size(inner_radius, outer_radius, length)
        smaller = min(outer_radius - inner_radius, length)
        coarseness = self.cells_across * (min(cell / smaller, 1.0) if smaller > 0 else 1.0)
        return (self.flag_cells + np.log(coarseness) / np.log(1.0 / _SPLINE_DECAY)) * cell


DEFAULT_TABLE_SETTINGS = TableSettings()

# Nodes added beyond the requested reach, so that the spline's end condition
# and a tracer's overshoot by one step stay clear of the values in use.
_MARGIN_NODES = 4
# Node counts are rounded up to a multiple of this, so that small changes of
# the requested reach map to the same table.
_NODE_QUANTUM = 8
# Factor by which a cubic B-spline interpolant's response to a local
# disturbance falls per node: 2 - sqrt(3).
_SPLINE_DECAY = 2.0 - np.sqrt(3.0)


class GradedAxis:
    """Node positions along one coordinate, x >= 0, and their inverse.

    The node spacing is `h` at each of the `features` (the coordinates of the
    winding surfaces) and h + growth * (distance to the nearest feature)
    elsewhere. The node index is

        i(x) = integral from 0 to x of dx' / spacing(x'),

    a sum of logarithms with a continuous derivative. Node 0 sits at x = 0
    whatever the features, which is what allows the table to be mirrored
    about the axis and the mid-plane.
    """

    def __init__(self, features: Sequence[float], h: float, growth: float, reach: float) -> None:
        self.h, self.g = float(h), float(growth)
        f = np.unique(np.asarray(features, dtype=float))
        if len(f) == 0 or f[0] < 0:
            raise ValueError("an axis needs at least one feature at x >= 0")
        # Each feature governs the spacing from `lower` to `upper`: midway to its neighbours.
        mid = 0.5 * (f[1:] + f[:-1])
        self._feature = f
        self._lower = np.concatenate([[0.0], mid])
        self._upper = np.concatenate([mid, [np.inf]])
        rise = np.log1p(self.g * (f - self._lower) / self.h) / self.g
        fall = np.log1p(self.g * (self._upper[:-1] - f[:-1]) / self.h) / self.g
        #: Node index at each feature and at the start of each feature's interval.
        self._index_lower = np.concatenate([[0.0], np.cumsum(rise[:-1] + fall)])
        self._index_feature = self._index_lower + rise

        needed = int(np.ceil(float(self.index(np.array(max(reach, f[-1])))))) + 1 + _MARGIN_NODES
        self.n = -(-needed // _NODE_QUANTUM) * _NODE_QUANTUM
        self.nodes = self.position(np.arange(self.n, dtype=float))
        # Exactly on the symmetry line, where rounding would otherwise leave it a few ulp off.
        self.nodes[0] = 0.0
        #: Largest x at which the table may be used.
        self.reach = float(self.nodes[self.n - 1 - _MARGIN_NODES])

    def index(self, x: np.ndarray) -> np.ndarray:
        """Fractional node index of x >= 0."""
        k = np.searchsorted(self._lower, x, side="right") - 1
        offset = x - self._feature[k]
        return self._index_feature[k] + np.sign(offset) * np.log1p(self.g * np.abs(offset) / self.h) / self.g

    def position(self, index: np.ndarray) -> np.ndarray:
        """Inverse of `index`."""
        h, g = self.h, self.g
        i = np.asarray(index, dtype=float)
        k = np.clip(np.searchsorted(self._index_lower, i, side="right") - 1, 0, len(self._feature) - 1)
        f, at_feature = self._feature[k], self._index_feature[k]
        return f + np.sign(i - at_feature) * h * np.expm1(g * np.abs(i - at_feature)) / g


def _mirrored(quadrant: np.ndarray, parity_rho: int, parity_z: int) -> np.ndarray:
    """Extend samples on rho >= 0, z >= 0 to all four quadrants by symmetry."""
    a = np.concatenate([parity_rho * quadrant[:0:-1], quadrant], axis=0)
    return np.concatenate([parity_z * a[:, :0:-1], a], axis=1)


class MeridianTable:
    """Field of one winding shape at one ampere-turn, on a (rho, z) grid.

    b_rho is odd in rho and in z; b_z is even in both. The samples are taken
    on rho >= 0, z >= 0 and mirrored, so those symmetries hold exactly in the
    interpolant: the field is exactly axial on the axis and exactly radial-free
    on the mid-plane.
    """

    def __init__(self, inner_radius: float, outer_radius: float, length: float, reach_rho: float, reach_z: float,
                 settings: TableSettings = DEFAULT_TABLE_SETTINGS, backend: FieldBackend = DEFAULT_BACKEND) -> None:
        if inner_radius == outer_radius and length == 0.0:
            raise ValueError("a filament loop needs no table; evaluate it directly")
        self.inner_radius, self.outer_radius, self.length = inner_radius, outer_radius, length
        self.cell = settings.cell_size(inner_radius, outer_radius, length)
        self.axis_rho = GradedAxis([inner_radius, outer_radius], self.cell, settings.growth, reach_rho)
        self.axis_z = GradedAxis([length / 2], self.cell, settings.growth, reach_z)
        #: Clearance [m] below which a table value is not trusted.
        self.flag_clearance = settings.flag_clearance(inner_radius, outer_radius, length)

        rho, z = np.meshgrid(self.axis_rho.nodes, self.axis_z.nodes, indexing="ij")
        coil = CircularCoil("table", Pose.identity(), inner_radius, outer_radius, length, 1, 1.0)
        b = field_B([coil], np.stack([rho, np.zeros_like(rho), z], axis=-1), settings.quadrature, backend)
        self.n_nodes = rho.size
        self._coeff_rho = ndimage.spline_filter(_mirrored(b[..., 0], -1, -1), order=3, mode="mirror")
        self._coeff_z = ndimage.spline_filter(_mirrored(b[..., 2], 1, 1), order=3, mode="mirror")
        self._origin_rho = self.axis_rho.n - 1
        self._origin_z = self.axis_z.n - 1

    @property
    def nbytes(self) -> int:
        return self._coeff_rho.nbytes + self._coeff_z.nbytes

    def covers(self, reach_rho: float, reach_z: float) -> bool:
        return reach_rho <= self.axis_rho.reach and reach_z <= self.axis_z.reach

    def outside(self, rho: np.ndarray, z: np.ndarray) -> np.ndarray:
        """True where (rho, z) lies beyond the tabulated region."""
        return (rho > self.axis_rho.reach) | (np.abs(z) > self.axis_z.reach)

    def evaluate(self, rho: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(b_rho, b_z) [T per ampere-turn] at rho >= 0 and any z, both of the same shape.

        Meaningful only where `outside` is False.
        """
        coordinates = np.stack([
            self._origin_rho + self.axis_rho.index(rho),
            self._origin_z + np.sign(z) * self.axis_z.index(np.abs(z)),
        ])
        return (ndimage.map_coordinates(self._coeff_rho, coordinates, order=3, mode="nearest", prefilter=False),
                ndimage.map_coordinates(self._coeff_z, coordinates, order=3, mode="nearest", prefilter=False))


class TableCache:
    """Thread-safe least-recently-used cache of `MeridianTable`, bounded by bytes.

    One entry per winding shape (and settings and kernel). A request that
    needs a longer reach than the stored table replaces it with a larger one
    (built with `TableSettings.headroom` to spare), so tables only grow.
    """

    def __init__(self, max_bytes: int = 64 * 1024 * 1024) -> None:
        self.max_bytes = max_bytes
        self._entries: OrderedDict[tuple, MeridianTable] = OrderedDict()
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

    def get(self, inner_radius: float, outer_radius: float, length: float, reach_rho: float, reach_z: float,
            settings: TableSettings = DEFAULT_TABLE_SETTINGS, backend: FieldBackend = DEFAULT_BACKEND) -> MeridianTable:
        key = (inner_radius, outer_radius, length, settings, backend.name)
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and entry.covers(reach_rho, reach_z):
                self._entries.move_to_end(key)
                self.hits += 1
                return entry
            self.misses += 1
        reach_rho, reach_z = settings.headroom * reach_rho, settings.headroom * reach_z
        if entry is not None:
            reach_rho, reach_z = max(reach_rho, entry.axis_rho.reach), max(reach_z, entry.axis_z.reach)
        # Built outside the lock: concurrent misses on one shape may build
        # twice, which is wasteful but correct.
        table = MeridianTable(inner_radius, outer_radius, length, reach_rho, reach_z, settings, backend)
        with self._lock:
            old = self._entries.pop(key, None)
            if old is not None:
                self._bytes -= old.nbytes
            self._entries[key] = table
            self._bytes += table.nbytes
            while self._bytes > self.max_bytes and len(self._entries) > 1:
                _, evicted = self._entries.popitem(last=False)
                self._bytes -= evicted.nbytes
        return table


@dataclass(frozen=True, eq=False)
class PointSample:
    """Field and validity at points, as a tracer needs them."""

    B: np.ndarray  # (n, 3) [T]
    #: Distance [m] to the nearest contributing winding; zero or negative
    #: inside one (minus the depth below its surface).
    margin: np.ndarray  # (n,)
    reduced_accuracy: np.ndarray  # (n,) bool; False inside a winding


class SceneField:
    """Superposed field of a scene's contributing coils, with winding margins.

    Base of `TabulatedField` (fast, approximate) and `DirectField` (the
    engine's quadrature at every call: the yardstick, far too slow to trace
    many lines with). Only enabled coils contribute, restricted to `include`
    when given, exactly as in `analysis.basis.evaluate`.
    """

    def __init__(self, coils: Sequence[CircularCoil], include: Sequence[int] | None = None) -> None:
        selected = range(len(coils)) if include is None else include
        self.contributing: tuple[int, ...] = tuple(k for k in selected if coils[k].enabled)
        self.coils: tuple[CircularCoil, ...] = tuple(coils[k] for k in self.contributing)
        n = len(self.coils)
        self._position = np.array([c.pose.position for c in self.coils]).reshape(n, 3)
        # Local-to-world rotation matrices; a row vector times one maps world to local.
        self._rotation = np.array([c.pose.rotation.as_matrix() for c in self.coils]).reshape(n, 3, 3)
        self._inner = np.array([c.inner_radius for c in self.coils]).reshape(n, 1)
        self._outer = np.array([c.outer_radius for c in self.coils]).reshape(n, 1)
        self._half_length = np.array([c.length / 2 for c in self.coils]).reshape(n, 1)
        self._solid = np.array([not c.is_filament for c in self.coils], dtype=bool).reshape(n, 1)
        fraction = DEFAULT_DISCRETIZATION.capped_fraction
        self._flag_clearance = np.array(
            [fraction * max(c.outer_radius - c.inner_radius, c.length) for c in self.coils]).reshape(n, 1)

    def _local(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Coil-frame coordinates (local, rho, z) of the points for every coil, each (n_coils, n, ...)."""
        local = np.matmul(points[None, :, :] - self._position[:, None, :], self._rotation)
        return local, np.hypot(local[..., 0], local[..., 1]), local[..., 2]

    def _cylindrical(self, rho: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(B_rho, B_z) [T] of every coil in its own frame, each (n_coils, n)."""
        raise NotImplementedError

    def _world(self, points: np.ndarray, local: np.ndarray, rho: np.ndarray, z: np.ndarray) -> np.ndarray:
        if not self.coils:
            return np.zeros((len(points), 3))
        b_rho, b_z = self._cylindrical(rho, z)
        with np.errstate(invalid="ignore", divide="ignore"):
            radial = np.where(rho > 0, b_rho / rho, 0.0)
        b_local = np.stack([radial * local[..., 0], radial * local[..., 1], b_z], axis=-1)
        return np.matmul(b_local, self._rotation.transpose(0, 2, 1)).sum(axis=0)

    def B(self, points: np.ndarray) -> np.ndarray:
        """B [T] at points of shape (n, 3)."""
        pts = np.asarray(points, dtype=float)
        return self._world(pts, *self._local(pts))

    def sample(self, points: np.ndarray) -> PointSample:
        """B with the margin to the nearest winding and the reduced-accuracy flag."""
        pts = np.asarray(points, dtype=float)
        local, rho, z = self._local(pts)
        b = self._world(pts, local, rho, z)
        if not self.coils:
            return PointSample(b, np.full(len(pts), np.inf), np.zeros(len(pts), dtype=bool))
        d_r = np.maximum(self._inner - rho, rho - self._outer)
        d_z = np.abs(z) - self._half_length
        outside = np.hypot(np.maximum(d_r, 0.0), np.maximum(d_z, 0.0))
        # A filament has no interior: on the wire itself the margin is zero.
        within = (d_r <= 0) & (d_z <= 0)
        margin = np.where(within, np.where(self._solid, np.maximum(d_r, d_z), 0.0), outside)
        nearest = margin.min(axis=0)
        reduced = (margin < self._flag_clearance).any(axis=0) & (nearest > 0)
        return PointSample(b, nearest, reduced)


class DirectField(SceneField):
    """The engine's own quadrature at every call."""

    def __init__(self, coils: Sequence[CircularCoil], include: Sequence[int] | None = None,
                 disc: AdaptiveDiscretization = DEFAULT_DISCRETIZATION,
                 backend: FieldBackend = DEFAULT_BACKEND) -> None:
        super().__init__(coils, include)
        self._disc, self._backend = disc, backend

    def _world(self, points: np.ndarray, local: np.ndarray, rho: np.ndarray, z: np.ndarray) -> np.ndarray:
        return field_B(self.coils, points, self._disc, self._backend)


class TabulatedField(SceneField):
    """Sum of `MeridianTable` lookups: the field a line tracer integrates.

    `lower`, `upper` bound the region in which the field will be evaluated;
    each table is built to reach its far corners. Points beyond a table (a
    caller straying outside the region) are evaluated by the quadrature, so
    the result is always a field value, never a clamped table edge. Filament
    loops are a single kernel call and need no table.
    """

    def __init__(self, coils: Sequence[CircularCoil], lower, upper, include: Sequence[int] | None = None,
                 cache: TableCache | None = None, settings: TableSettings = DEFAULT_TABLE_SETTINGS,
                 backend: FieldBackend = DEFAULT_BACKEND) -> None:
        super().__init__(coils, include)
        self._backend = backend
        self._settings = settings
        lo, hi = np.asarray(lower, dtype=float).reshape(3), np.asarray(upper, dtype=float).reshape(3)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        _, corner_rho, corner_z = self._local(corners)
        reach_rho, reach_z = corner_rho.max(axis=1), np.abs(corner_z).max(axis=1)

        self._ampere_turns = np.array([c.ampere_turns for c in self.coils]).reshape(-1, 1)
        shapes: dict[tuple[float, float, float], list[int]] = {}
        self._filaments: list[int] = []
        for k, coil in enumerate(self.coils):
            if coil.ampere_turns == 0.0:
                continue
            if coil.is_filament:
                self._filaments.append(k)
            else:
                shapes.setdefault((coil.inner_radius, coil.outer_radius, coil.length), []).append(k)

        cache = cache if cache is not None else TableCache()
        hits, misses = cache.hits, cache.misses
        self._groups: list[tuple[np.ndarray, MeridianTable]] = []
        for (r_in, r_out, length), members in shapes.items():
            index = np.array(members)
            table = cache.get(r_in, r_out, length, float(reach_rho[index].max()), float(reach_z[index].max()),
                              settings, backend)
            self._groups.append((index, table))
            self._flag_clearance[index] = np.maximum(self._flag_clearance[index], table.flag_clearance)
        #: Tables reused from, and built into, the cache by this field. Counter
        #: deltas, so approximate if other threads use the cache meanwhile.
        self.table_hits, self.table_misses = cache.hits - hits, cache.misses - misses

    def _cylindrical(self, rho: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        b_rho, b_z = np.zeros_like(rho), np.zeros_like(z)
        for index, table in self._groups:
            r, zz = rho[index], z[index]
            br, bz = table.evaluate(r, zz)
            beyond = table.outside(r, zz)
            if beyond.any():
                br[beyond], bz[beyond] = self._quadrature(table, r[beyond], zz[beyond])
            b_rho[index], b_z[index] = br, bz
        for k in self._filaments:
            ones = np.ones_like(rho[k])
            b_rho[k], b_z[k] = self._backend.loop_B_cyl(self.coils[k].inner_radius * ones, rho[k], z[k], ones)
        return b_rho * self._ampere_turns, b_z * self._ampere_turns

    def _quadrature(self, table: MeridianTable, rho: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        coil = CircularCoil("table", Pose.identity(), table.inner_radius, table.outer_radius, table.length, 1, 1.0)
        b = field_B([coil], np.column_stack([rho, np.zeros_like(rho), z]), self._settings.quadrature, self._backend)
        return b[:, 0], b[:, 2]
