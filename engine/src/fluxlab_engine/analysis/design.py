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

Two things were added for the guided design flow (ADR 0007). The layout
can be kept (`fixed`, `frozen_design`): the coils stay on their lines from
the workspace centre with their axes and their standoffs, and only the
shapes are variables, so a coil that shrinks moves in until it is as clear
of the keep-out as it was. And the currents the coils are wound for can
follow from the design instead of being given (`drive`): with no current
limit, a design is wound for the smallest current its largest coil can be
driven with inside the voltage limit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import linear_sum_assignment

from fluxlab_engine.analysis.hold import DEFAULT_MIN_FIELD, HoldLimits
from fluxlab_engine.analysis.layout import DEFAULT_MIN_GAP, LayoutCheck, LayoutSpace, Winding
from fluxlab_engine.analysis.wire import DriveLimits, WindingRule, wound_winding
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

    With `fixed`, the variables of `layout` are kept at those values and
    only the shapes are variables. With `drive`, the currents of `rule` are
    not used: every design is wound for the currents `drive` gives its
    shapes (`rule_of`). `order` and `names` put the coils of a decoded
    design in another order under other names: those of the scene a kept
    layout was taken from.
    """

    layout: LayoutSpace
    rule: WindingRule
    shapes: ShapeRange = ShapeRange()
    per_set: bool = False
    drive: DriveLimits | None = None
    fixed: tuple[float, ...] | None = None
    order: tuple[int, ...] | None = None
    names: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.fixed is not None:
            object.__setattr__(self, "fixed", tuple(float(v) for v in self.fixed))
            if len(self.fixed) != self.layout.size:  # type: ignore[arg-type]
                raise ValueError(f"a layout of this space has {self.layout.size} variables, "
                                 f"got {len(self.fixed)} to keep")  # type: ignore[arg-type]
        for label, given in (("order", self.order), ("names", self.names)):
            if given is not None and len(given) != self.layout.count:
                raise ValueError(f"the {label} of the coils must have one entry per coil")
        if self.order is not None and sorted(self.order) != list(range(self.layout.count)):
            raise ValueError("the order of the coils must name every coil once")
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
    def placed(self) -> int:
        """Number of variables that place the coils: none if the layout is kept."""
        return 0 if self.fixed is not None else self.layout.size

    @property
    def size(self) -> int:
        return self.placed + self.groups * len(self.shapes.varied)

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        varied = self.shapes.varied
        low = np.array([getattr(self.shapes, name)[0] for name in varied] * self.groups, dtype=float)
        high = np.array([getattr(self.shapes, name)[1] for name in varied] * self.groups, dtype=float)
        if self.fixed is not None:
            return low, high
        lower, upper = self.layout.bounds
        return np.concatenate([lower, low]), np.concatenate([upper, high])

    def _parts(self, x) -> tuple[np.ndarray, np.ndarray]:
        """The variables of the layout and the values of the varied dimensions of the design `x`."""
        x = np.asarray(x, dtype=float).reshape(-1)
        if len(x) != self.size:
            raise ValueError(f"a design of this space has {self.size} variables, got {len(x)}")
        lower, upper = self.bounds
        x = np.clip(x, lower, upper)
        if self.fixed is not None:
            return np.array(self.fixed), x
        return x[:self.layout.size], x[self.layout.size:]

    def shapes_of(self, x) -> list[tuple[float, float, float]]:
        """Inner radius, outer radius and length [m] of each shape of the design `x`."""
        values = self._parts(x)[1]
        varied = self.shapes.varied
        out = []
        for group in range(self.groups):
            given = dict(zip(varied, values[group * len(varied):(group + 1) * len(varied)], strict=True))
            inner, build, length = (float(given.get(name, getattr(self.shapes, name)[0])) for name in _DIMENSIONS)
            out.append((inner, inner + build, length))
        return out

    def rule_of(self, shapes: Sequence[tuple[float, float, float]]) -> WindingRule:
        """The rule that coils of `shapes` are wound by: `rule`, with the currents the drivers give them."""
        return self.rule if self.drive is None else self.drive.rule(self.rule, shapes)

    def limits_of(self, x, min_field: float = DEFAULT_MIN_FIELD) -> HoldLimits:
        """The limits of a hold in the coils of the design `x`: the currents they are wound for."""
        return self.rule_of(self.shapes_of(x)).limits(min_field)

    def volume_of(self, x) -> float:
        """Volume [m^3] of the windings of the design `x`: the sections, copper and the room between it."""
        shapes = self.shapes_of(x)
        return sum(orbit.size * winding_volume(*shapes[k if self.per_set else 0])
                   for k, orbit in enumerate(self.layout.orbits))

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
        rule = self.rule_of(shapes)
        windings: list[Winding] = []
        for k, orbit in enumerate(self.layout.orbits):
            inner, outer, length = shapes[k if self.per_set else 0]
            winding = wound_winding(inner, outer, length, rule)
            if winding is None:
                return None
            windings += [winding] * orbit.size
        return replace(self.layout, windings=tuple(windings))

    def _arranged(self, coils: tuple[CircularCoil, ...] | None) -> tuple[CircularCoil, ...] | None:
        """`coils` in the order and under the names asked for."""
        if coils is None or (self.order is None and self.names is None):
            return coils
        order = self.order or tuple(range(len(coils)))
        names = self.names or tuple(coil.name for coil in coils)
        return tuple(replace(coils[k], name=name) for k, name in zip(order, names, strict=True))

    def decode(self, x, exact: bool = False) -> tuple[CircularCoil, ...] | None:
        """The coils of the design `x`, wound by the rule; None if a shape
        cannot be wound or a coil cannot be placed."""
        space = self._space(x)
        return None if space is None else self._arranged(space.decode(self._parts(x)[0], exact))

    def violation(self, x) -> float | None:
        space = self._space(x)
        return None if space is None else space.violation(self._parts(x)[0])

    def check(self, coils: Sequence[CircularCoil]) -> LayoutCheck:
        return self.layout.check(coils)

    def encode(self, coils: Sequence[CircularCoil]) -> np.ndarray | None:
        """The variables of a design made of `coils`: their places, and their
        shapes brought into the ranges of this space. With one shape for all
        coils it is that of the first coil. The turns of `coils` are not
        looked at. None if the coils are not a layout of this space. Where
        the layout is kept, the places of `coils` are not looked at beyond
        that, and the variables are their shapes."""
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
        if self.fixed is not None:
            return np.array(values, dtype=float)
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


def winding_volume(inner_radius: float, outer_radius: float, length: float) -> float:
    """Volume [m^3] of a winding: its section turned about the axis."""
    return math.pi * (outer_radius**2 - inner_radius**2) * length


def coils_volume(coils: Sequence[CircularCoil]) -> float:
    """Volume [m^3] of the windings of `coils`."""
    return sum(winding_volume(coil.inner_radius, coil.outer_radius, coil.length) for coil in coils)


#: The symmetries a layout is looked at for, the ones that save the most first: (symmetry, coils on the axis).
_KEPT_SYMMETRIES = (("rot4", 2), ("rot4", 1), ("rot4", 0), ("mirror2", 2), ("mirror2", 1), ("mirror2", 0),
                    ("rot3", 2), ("rot3", 1), ("rot3", 0), ("rot2", 2), ("rot2", 1), ("rot2", 0), ("mirror", 0),
                    ("none", 0))
_KEPT_STANDOFF = 10.0  # [m] no coil of a scene stands further from the keep-out than this
_KEPT_PLACE = 5e-4  # [m] how closely a kept layout must give back the coils it was taken from
_SAME_SHAPE = 1e-9  # [m]


def _same_shape(a: Winding, b: Winding) -> bool:
    return all(abs(p - q) <= _SAME_SHAPE for p, q in ((a.inner_radius, b.inner_radius),
                                                      (a.outer_radius, b.outer_radius), (a.length, b.length)))


def kept_layout(workspace: Workspace, coils: Sequence[CircularCoil],
                min_gap: float = DEFAULT_MIN_GAP) -> tuple[LayoutSpace, np.ndarray, tuple[int, ...]]:
    """The layout of `coils` as variables that can be kept while the coils are resized (ADR 0007).

    Returns a layout space with the windings of `coils`, the variables of
    `coils` in it, and for each coil of `coils` the index of its image
    among the coils the space decodes. Each coil is described by the line
    from the workspace centre through its own centre, its axis and its
    standoff from the keep-out; a coil of another size on the same line
    with the same standoff is "the same layout".

    The space has the most symmetric of the search's symmetries that the
    coils have, shapes included, so that coils which are images of each
    other stay so and a search can use it. A coil inside the keep-out is
    taken at its surface. Raises ValueError if a coil has no line: its
    centre is the centre of the workspace.
    """
    coils = tuple(coils)
    if not coils:
        raise ValueError("a layout to keep has at least one coil")
    centre = workspace.center
    offsets = np.array([coil.pose.position - centre for coil in coils])
    reach = np.linalg.norm(offsets, axis=1)
    if np.any(reach < 1e-9):
        raise ValueError(f"{coils[int(np.argmin(reach))].name} sits at the centre of the workspace, so it has no "
                         "direction to keep; move it out or search the layout too")
    directions = offsets / reach[:, None]
    axes = np.array([coil.axis for coil in coils])
    for symmetry, on_axis in _KEPT_SYMMETRIES:
        try:
            plain = LayoutSpace(workspace, (Winding.of(coils[0]),) * len(coils), symmetry, on_axis, (), min_gap,
                                _KEPT_STANDOFF, math.pi / 2)
        except ValueError:
            continue  # this many coils do not divide into the sets of this symmetry
        if symmetry != "none" and not plain._invariant:  # type: ignore[attr-defined]
            continue
        first = plain.encode(coils)
        decoded = None if first is None else plain.decode(first)
        if decoded is None:
            continue
        # Which coil is which: by the line it is on and by its axis, whatever their sense.
        seen = np.array([coil.pose.position - centre for coil in decoded])
        seen /= np.maximum(np.linalg.norm(seen, axis=1, keepdims=True), 1e-12)
        apart = np.arccos(np.clip(directions @ seen.T, -1.0, 1.0))
        turned = np.arccos(np.clip(np.abs(axes @ np.array([coil.axis for coil in decoded]).T), 0.0, 1.0))
        rows, columns = linear_sum_assignment(apart + turned)
        order = tuple(int(columns[k]) for k in np.argsort(rows))
        source = {image: k for k, image in enumerate(order)}
        windings = tuple(Winding.of(coils[source[image]]) for image in range(len(coils)))
        alike = all(_same_shape(windings[image], windings[orbit.first])
                    for orbit in plain.orbits for image in range(orbit.first, orbit.first + orbit.size))
        if not alike:
            continue
        space = replace(plain, windings=windings)
        x = space.encode(coils)
        again = None if x is None else space.decode(x)
        if x is None or again is None:
            continue
        moved = max(float(np.linalg.norm(again[image].pose.position - coils[k].pose.position))
                    for k, image in enumerate(order))
        # Without a symmetry every layout is taken, a coil inside the keep-out at its surface.
        if symmetry == "none" or moved <= _KEPT_PLACE:
            return space, x, order
    raise ValueError("the coils of the scene could not be read as a layout to keep")


def kept_design(workspace: Workspace, coils: Sequence[CircularCoil], rule: WindingRule,
                shapes: ShapeRange | None = None, per_set: bool = False, drive: DriveLimits | None = None,
                min_gap: float = DEFAULT_MIN_GAP) -> DesignSpace:
    """The designs that keep the layout of `coils` and vary the shapes of
    their windings: one shape for all, or with `per_set` one for each set of
    coils that the layout's own symmetry maps onto each other (every coil
    its own where the layout has none). The coils of a decoded design are in
    the order of `coils` and carry their names."""
    layout, x, order = kept_layout(workspace, coils, min_gap)
    return DesignSpace(layout, rule, shapes or ShapeRange(), per_set, drive, tuple(x.tolist()), order,
                       tuple(coil.name for coil in coils))
