"""B sampled on a regular lattice over a box, interpolated between the nodes.

Following a particle takes thousands of field evaluations per particle. The
winding quadrature costs tens of microseconds per point and coil, so a
trajectory is not integrated on it directly. Instead the field is sampled
once at the nodes of a lattice (through the basis cache, so a change of
current re-weights cached arrays) and interpolated trilinearly.

The interpolated field positions a drawing. It is looser than the quadrature
behind probes, slices and arrows:

- its error is second order in the node pitch and is not bounded by the
  engine's accuracy target;
- it is continuous but not exactly divergence-free inside a cell;
- cells with a node inside a winding, or close enough to one to be of
  reduced accuracy, are reported by `unreliable`, because the values they
  are interpolated from are themselves not to be trusted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

from fluxlab_engine.analysis.basis import BasisCache, evaluate
from fluxlab_engine.analysis.grids import BoxGrid
from fluxlab_engine.fields.backend import FieldBackend
from fluxlab_engine.fields.magpylib_kernel import DEFAULT_BACKEND
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.discretize import AdaptiveDiscretization

#: Winding quadrature for lattice nodes. Looser than the default (1e-6, cap
#: 64) because interpolation between nodes, not the quadrature, limits the
#: accuracy; next to a winding it samples a lattice about three times faster.
LATTICE_DISCRETIZATION = AdaptiveDiscretization(tolerance=1e-4, max_order=32, inside_order=8)


#: Check points along each side of the box (see `FieldLattice.check`).
CHECK_POINTS_PER_SIDE = 7


@dataclass(frozen=True)
class LatticeCheck:
    """The interpolated field against the engine's own, at points between the nodes."""

    max_error: float  # largest |B_interpolated - B| over the checked points [T]
    n_points: int  # points checked: those in cells that are not flagged


def _box(lower, upper) -> tuple[np.ndarray, np.ndarray]:
    lo = np.asarray(lower, dtype=float).reshape(3)
    hi = np.asarray(upper, dtype=float).reshape(3)
    if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))):
        raise ValueError("box corners must be finite")
    if np.any(hi <= lo):
        raise ValueError("box upper corner must exceed its lower corner on every axis")
    return lo, hi


def _cells(cells) -> tuple[int, int, int]:
    counts = tuple(int(n) for n in cells)
    if len(counts) != 3 or min(counts) < 1:
        raise ValueError("lattice cell counts must be three integers >= 1")
    return counts[0], counts[1], counts[2]


def lattice_cells(lower, upper, cells_longest: int) -> tuple[int, int, int]:
    """Cells along x, y and z: `cells_longest` along the longest side of the
    box and as many along the others as keeps the cells closest to cubes."""
    lo, hi = _box(lower, upper)
    if cells_longest < 1:
        raise ValueError("a lattice needs at least one cell along its longest side")
    size = hi - lo
    pitch = float(size.max()) / cells_longest
    n_x, n_y, n_z = (max(1, int(round(float(s) / pitch))) for s in size)
    return n_x, n_y, n_z


@dataclass(frozen=True, eq=False)
class FieldLattice:
    """Field at the nodes of a regular lattice that spans a box corner to corner.

    Node (k, j, i) is at lower + (i, j, k) * pitch, as in `BoxGrid` with x
    running fastest.
    """

    lower: np.ndarray
    upper: np.ndarray
    cells: tuple[int, int, int]  # (n_x, n_y, n_z)
    B: np.ndarray  # (n_z + 1, n_y + 1, n_x + 1, 3) [T]
    inside_winding: np.ndarray  # (n_z + 1, n_y + 1, n_x + 1) bool
    reduced_accuracy: np.ndarray  # (n_z + 1, n_y + 1, n_x + 1) bool
    contributing: tuple[int, ...] = ()  # indices into the coil list that were summed
    _nodes: np.ndarray = field(init=False, repr=False)  # B as (n_nodes, 3)
    _cell_unreliable: np.ndarray = field(init=False, repr=False)  # (n_cells,) bool
    _counts: np.ndarray = field(init=False, repr=False)
    _per_metre: np.ndarray = field(init=False, repr=False)  # cells per metre along x, y, z

    def __post_init__(self) -> None:
        lower, upper = _box(self.lower, self.upper)
        n_x, n_y, n_z = cells = _cells(self.cells)
        nodes = (n_z + 1, n_y + 1, n_x + 1)
        b = np.asarray(self.B, dtype=float)
        inside = np.asarray(self.inside_winding, dtype=bool)
        reduced = np.asarray(self.reduced_accuracy, dtype=bool)
        if b.shape != (*nodes, 3) or inside.shape != nodes or reduced.shape != nodes:
            raise ValueError(f"lattice arrays must have one entry per node, shape {nodes}")
        doubtful = inside | reduced
        unreliable = np.zeros((n_z, n_y, n_x), dtype=bool)
        for dz in (0, 1):
            for dy in (0, 1):
                for dx in (0, 1):
                    unreliable |= doubtful[dz:dz + n_z, dy:dy + n_y, dx:dx + n_x]
        counts = np.array(cells, dtype=np.intp)
        for name, value in (("lower", lower), ("upper", upper), ("cells", cells), ("B", b),
                            ("inside_winding", inside), ("reduced_accuracy", reduced),
                            ("_nodes", np.ascontiguousarray(b.reshape(-1, 3))),
                            ("_cell_unreliable", unreliable.reshape(-1)), ("_counts", counts),
                            ("_per_metre", counts / (upper - lower))):
            object.__setattr__(self, name, value)

    @classmethod
    def sample(cls, coils: Sequence[CircularCoil], lower, upper, cells,
               cache: BasisCache | None = None, include: Sequence[int] | None = None,
               disc: AdaptiveDiscretization = LATTICE_DISCRETIZATION,
               backend: FieldBackend = DEFAULT_BACKEND) -> FieldLattice:
        """Sample the superposed field of the enabled coils at the lattice nodes.

        `include` restricts the sum to the given coil indices, as in `evaluate`.
        """
        lo, hi = _box(lower, upper)
        n_x, n_y, n_z = counts = _cells(cells)
        half = 0.5 * (hi - lo) / np.array(counts)
        # A cell-centred grid grown by half a cell has its centres on the nodes.
        grid = BoxGrid(lo - half, hi + half, (n_x + 1, n_y + 1, n_z + 1))
        s = evaluate(coils, grid.points(), cache, grid.key(), include, disc, backend)
        return cls(lo, hi, counts, s.B, s.inside_winding, s.reduced_accuracy, s.contributing)

    @property
    def pitch(self) -> float:
        """Largest distance between neighbouring nodes along an axis [m]."""
        return float(np.max((self.upper - self.lower) / self._counts))

    @property
    def magnitude(self) -> np.ndarray:
        """|B| at the nodes [T], shape (n_z + 1, n_y + 1, n_x + 1)."""
        return np.linalg.norm(self.B, axis=-1)

    def _locate(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Cell index (n, 3) and position within that cell, 0 to 1 (n, 3).
        A point outside the box is treated as the nearest point of its surface."""
        t = (points - self.lower) * self._per_metre
        np.clip(t, 0.0, self._counts, out=t)
        cell = np.minimum(t.astype(np.intp), self._counts - 1)
        return cell, t - cell

    def __call__(self, points) -> np.ndarray:
        """Interpolated B [T] at `points` (n, 3)."""
        cell, f = self._locate(np.asarray(points, dtype=float).reshape(-1, 3))
        n_x, n_y, _ = self.cells
        row = n_x + 1
        layer = row * (n_y + 1)
        base = cell[:, 0] + row * cell[:, 1] + layer * cell[:, 2]
        nodes = self._nodes
        fx, fy, fz = f[:, 0:1], f[:, 1:2], f[:, 2:3]

        def face(k: np.ndarray) -> np.ndarray:
            near = nodes[k] + fx * (nodes[k + 1] - nodes[k])
            far = nodes[k + row] + fx * (nodes[k + row + 1] - nodes[k + row])
            return near + fy * (far - near)

        below = face(base)
        return below + fz * (face(base + layer) - below)

    def check(self, coils: Sequence[CircularCoil], cache: BasisCache | None = None,
              include: Sequence[int] | None = None, per_side: int = CHECK_POINTS_PER_SIDE) -> LatticeCheck:
        """Measure the interpolation error against the default quadrature.

        The check points are the cell centres of a `per_side`^3 grid over the
        box, which fall between the nodes; those in flagged cells are left
        out. `coils` and `include` must be those the lattice was sampled
        from. The points do not depend on the currents, so with a cache a
        change of current costs no field computation.
        """
        grid = BoxGrid(self.lower, self.upper, (per_side, per_side, per_side))
        points = grid.points().reshape(-1, 3)
        keep = ~self.unreliable(points)
        exact = evaluate(coils, points, cache, grid.key(), include)
        keep &= ~exact.inside_winding
        if not keep.any():
            return LatticeCheck(0.0, 0)
        error = np.linalg.norm(self(points[keep]) - exact.B[keep], axis=1)
        return LatticeCheck(float(error.max()), int(keep.sum()))

    def unreliable(self, points) -> np.ndarray:
        """True where a point lies in a cell with a corner node inside a
        winding or of reduced accuracy. Shape `points.shape[:-1]`."""
        pts = np.asarray(points, dtype=float)
        cell, _ = self._locate(pts.reshape(-1, 3))
        n_x, n_y, _ = self.cells
        return self._cell_unreliable[cell[:, 0] + n_x * cell[:, 1] + n_x * n_y * cell[:, 2]].reshape(pts.shape[:-1])
