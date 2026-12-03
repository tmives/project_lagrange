"""A coil layout and the shape of its windings as one vector of design variables (ADR 0006).

`LayoutSpace` describes where coils of given windings sit. `DesignSpace`
adds the windings: the inner radius, the radial build (outer minus inner
radius) and the length of the section are variables beside the poses,
within ranges, and each candidate's coils are wound by the winding rule
(`analysis.wire`): the turns and the wire that the heat limit and the room
in the section allow at the driver's continuous current.

So the ampere-turns a coil may carry are not a number given to the search
but follow from its shape. A larger section carries more and wastes less
power for the same ampere-turns, but it sits further from the ball, since
it must stay clear of the workspace and of its neighbours: the search
trades the one against the other, and every layout it scores can be kept
up without end by construction.

Either all coils have one shape (ADR 0003, T7), or each set of coils that
the symmetry maps onto each other has its own. A dimension whose range is
a single value is not a variable.

The class has the interface of `LayoutSpace` that the search uses
(`analysis.optimise`), so the same search runs on either.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np

from fluxlab_engine.analysis.layout import LayoutCheck, LayoutSpace, Winding
from fluxlab_engine.analysis.wire import WindingRule, wound_winding
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.scene import Workspace

_DIMENSIONS = ("inner_radius", "build", "length")


@dataclass(frozen=True)
class ShapeRange:
    """Smallest and largest of each dimension [m] of a winding's section.
    A dimension with both the same is fixed."""

    inner_radius: tuple[float, float] = (0.030, 0.030)
    build: tuple[float, float] = (0.020, 0.020)  # outer radius - inner radius
    length: tuple[float, float] = (0.030, 0.030)

    def __post_init__(self) -> None:
        for name in _DIMENSIONS:
            low, high = (float(v) for v in getattr(self, name))
            object.__setattr__(self, name, (low, high))
            if not (math.isfinite(low) and math.isfinite(high) and low <= high):
                raise ValueError(f"the range of the {name.replace('_', ' ')} must run from a smaller to a larger value")
            if low < 0 or (name != "inner_radius" and low <= 0):
                raise ValueError(f"the {name.replace('_', ' ')} must be > 0")

    @classmethod
    def fixed(cls, winding: Winding) -> ShapeRange:
        """The range that holds only the shape of `winding`."""
        build = winding.outer_radius - winding.inner_radius
        return cls((winding.inner_radius, winding.inner_radius), (build, build), (winding.length, winding.length))

    @property
    def varied(self) -> tuple[str, ...]:
        """The dimensions that are variables."""
        return tuple(name for name in _DIMENSIONS if getattr(self, name)[1] > getattr(self, name)[0])

    def clip(self, inner_radius: float, build: float, length: float) -> tuple[float, float, float]:
        return (float(np.clip(inner_radius, *self.inner_radius)), float(np.clip(build, *self.build)),
                float(np.clip(length, *self.length)))


@dataclass(frozen=True, eq=False)
class DesignSpace:
    """The layouts of `layout`, with windings whose shapes are variables too.

    The variables are those of `layout` followed by the varied dimensions
    of each shape: one shape for all coils, or with `per_set` one for each
    set of coils the symmetry maps onto each other (and each coil on the
    axis). The windings of `layout` itself are not used.
    """

    layout: LayoutSpace
    rule: WindingRule
    shapes: ShapeRange = ShapeRange()
    per_set: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "_last", (None, None))

    @property
    def workspace(self) -> Workspace:
        return self.layout.workspace

    @property
    def count(self) -> int:
        return self.layout.count

    @property
    def operations(self) -> np.ndarray:
        return self.layout.operations

    @property
    def groups(self) -> int:
        """Number of shapes."""
        return len(self.layout.orbits) if self.per_set else 1

    @property
    def size(self) -> int:
        return self.layout.size + self.groups * len(self.shapes.varied)

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        lower, upper = self.layout.bounds
        varied = self.shapes.varied
        low = [getattr(self.shapes, name)[0] for name in varied] * self.groups
        high = [getattr(self.shapes, name)[1] for name in varied] * self.groups
        return np.concatenate([lower, low]), np.concatenate([upper, high])

    def shapes_of(self, x) -> list[tuple[float, float, float]]:
        """Inner radius, outer radius and length [m] of each shape of the design `x`."""
        x = np.asarray(x, dtype=float).reshape(-1)
        if len(x) != self.size:
            raise ValueError(f"a design of this space has {self.size} variables, got {len(x)}")
        lower, upper = self.bounds
        values = np.clip(x, lower, upper)[self.layout.size:]
        varied = self.shapes.varied
        out = []
        for group in range(self.groups):
            given = dict(zip(varied, values[group * len(varied):(group + 1) * len(varied)], strict=True))
            inner, build, length = (float(given.get(name, getattr(self.shapes, name)[0])) for name in _DIMENSIONS)
            out.append((inner, inner + build, length))
        return out

    def _space(self, x) -> LayoutSpace | None:
        """The layout space with the windings of the design `x`; None if a shape cannot be wound."""
        x = np.asarray(x, dtype=float).reshape(-1)
        key = x.tobytes()
        if self._last[0] == key:  # type: ignore[attr-defined]
            return self._last[1]  # type: ignore[attr-defined]
        space = self._wound(self.shapes_of(x))
        object.__setattr__(self, "_last", (key, space))
        return space

    def _wound(self, shapes: Sequence[tuple[float, float, float]]) -> LayoutSpace | None:
        """The layout space whose coils have `shapes`, wound by the rule; None if a shape cannot be wound."""
        windings: list[Winding] = []
        for k, orbit in enumerate(self.layout.orbits):
            inner, outer, length = shapes[k if self.per_set else 0]
            winding = wound_winding(inner, outer, length, self.rule)
            if winding is None:
                return None
            windings += [winding] * orbit.size
        return replace(self.layout, windings=tuple(windings))

    def decode(self, x, exact: bool = False) -> tuple[CircularCoil, ...] | None:
        """The coils of the design `x`, wound by the rule; None if a shape
        cannot be wound or a coil cannot be placed."""
        space = self._space(x)
        return None if space is None else space.decode(np.asarray(x, dtype=float).reshape(-1)[:self.layout.size], exact)

    def violation(self, x) -> float | None:
        space = self._space(x)
        return None if space is None else space.violation(np.asarray(x, dtype=float).reshape(-1)[:self.layout.size])

    def check(self, coils: Sequence[CircularCoil]) -> LayoutCheck:
        return self.layout.check(coils)

    def encode(self, coils: Sequence[CircularCoil]) -> np.ndarray | None:
        """The variables of a design made of `coils`: their places, and their
        shapes brought into the ranges of this space. With one shape for all
        coils it is that of the first coil. The turns of `coils` are not
        looked at. None if the coils are not a layout of this space."""
        if len(coils) != self.count:
            return None
        varied = self.shapes.varied
        first = self.layout.encode(coils)
        if first is None:
            return None
        # Which coil carries the shape of each set: the sets are matched as the layout space matches them.
        owners = self._owners(coils) if self.per_set else [0]
        if owners is None:
            return None
        values: list[float] = []
        shapes = []
        for k in owners:
            coil = coils[k]
            inner, build, length = self.shapes.clip(coil.inner_radius, coil.outer_radius - coil.inner_radius,
                                                    coil.length)
            shapes.append((inner, inner + build, length))
            given = {"inner_radius": inner, "build": build, "length": length}
            values += [given[name] for name in varied]
        space = self._wound(shapes)
        placed = None if space is None else space.encode(coils)
        if placed is None:
            return None
        return np.concatenate([placed, values])

    def _owners(self, coils: Sequence[CircularCoil]) -> list[int] | None:
        """For each set of the layout, the index in `coils` of a coil of that set."""
        x = self.layout.encode(coils)
        if x is None:
            return None
        placed = self.layout.decode(x)
        if placed is None:
            return None
        centre = self.workspace.center
        owners = []
        for orbit in self.layout.orbits:
            direction = placed[orbit.first].pose.position - centre
            direction = direction / max(float(np.linalg.norm(direction)), 1e-12)
            # The coil of `coils` that lies most nearly along the ray of the set's first coil.
            along = [float((coil.pose.position - centre) @ direction)
                     / max(float(np.linalg.norm(coil.pose.position - centre)), 1e-12) for coil in coils]
            owners.append(int(np.argmax(along)))
        return owners

    def representatives(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self.layout.representatives(points)
