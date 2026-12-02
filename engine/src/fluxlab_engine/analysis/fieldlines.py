"""Field lines: seeds, a batched tracer and its result.

A field line is the curve tangent to B through a seed point. It is traced
from the seed in both directions by classical fourth-order Runge–Kutta on
the unit vector B/|B|, so the step is an arc length. All lines advance
together: each field evaluation serves every line still running.

The step adapts to the line. It is chosen so that the line turns by about
`TraceSettings.turn` per step, which serves two purposes at once: the
integration error of RK4 falls with the fifth power of that angle, and the
steps are the vertices of the polyline that gets drawn, so a fixed angle per
step is a curve that looks equally smooth everywhere and spends no vertices
on straight runs. A step is also never longer than half the distance to the
nearest winding, so a line cannot jump over copper.

A line ends where it

- leaves the trace box (clipped to the box face),
- reaches a winding (clipped to the surface: the model has no field to
  follow inside the copper),
- meets its own other end, which makes it a closed loop. In three
  dimensions a line need not close exactly, and a numerical one never does,
  so "meets" has a tolerance, `TraceSettings.closure`,
- reaches a field null, where B has no direction: detected as a field
  below rounding level, or a reversal of direction within the smallest
  step, which a tracer cannot tell from a null, or
- has run its maximum length.

The tracer takes any `SceneField`. `field_lines` uses the tabulated field,
which is what makes tracing fast enough to be interactive; its accuracy
against the engine's quadrature is stated in `fields.tabulated`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

import numpy as np

from fluxlab_engine.fields.tabulated import SceneField, TableCache, TabulatedField
from fluxlab_engine.model.coil import CircularCoil
from fluxlab_engine.model.scene import Scene


class LineEnd(IntEnum):
    """Why a line stopped at one of its ends."""

    BOUNDS = 0
    WINDING = 1
    CLOSED = 2
    LENGTH_LIMIT = 3
    FIELD_NULL = 4


class SeedStatus(IntEnum):
    """What became of a seed."""

    TRACED = 0
    INSIDE_WINDING = 1
    OUTSIDE_BOUNDS = 2
    NO_FIELD = 3


#: A field weaker than this fraction of the strongest at the seeds is the
#: rounding residue of a cancelled sum; its direction is noise.
NULL_FRACTION = 1e-12
#: Margin of the default trace box over the scene's half-size, as for the fitted slice.
BOUNDS_MARGIN = 1.5
_BOUNDS_ROUNDING = 0.01
_GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))


@dataclass(frozen=True)
class TraceSettings:
    """Step control of the tracer. Lengths are fractions of the longest side of the trace box.

    `turn`: angle [rad] the line should turn through per step. A step that
    turns by more than twice this is retried at half the length.
    `max_step`, `min_step`: limits of the step. At `min_step` a step is taken
    whatever its turn.
    `max_length`: arc length after which a line that has not ended is cut
    off, per direction.
    `closure`: the two ends of a line count as meeting when they pass this
    close to each other.
    """

    turn: float = math.radians(3.0)
    max_step: float = 1.0 / 40.0
    min_step: float = 1.0 / 4000.0
    max_length: float = 2.0
    closure: float = 1.0 / 100.0

    def __post_init__(self) -> None:
        if not (0 < self.turn < math.pi / 4):
            raise ValueError("turn must be between 0 and 45 degrees")
        if not (0 < self.min_step <= self.max_step):
            raise ValueError("need 0 < min_step <= max_step")
        if not self.max_length > 0:
            raise ValueError("max_length must be > 0")
        if not self.closure >= 0:
            raise ValueError("closure must be >= 0")


DEFAULT_TRACE_SETTINGS = TraceSettings()
# The step grows by at most this factor from one step to the next.
_GROWTH = 1.5
# Two heads of one line can meet only after travelling this many times the
# distance at which they are tested, which rules out the first steps away
# from the seed.
_CLOSE_AFTER = 3.0


@dataclass(frozen=True, eq=False)
class FieldLines:
    """Traced lines as one vertex list.

    Line k is `points[offsets[k]:offsets[k + 1]]`, ordered along +B. A closed
    loop repeats its first vertex at the end. No vertex lies inside a
    winding. `magnitude` and `reduced_accuracy` are those of the traced
    field at each vertex.
    """

    points: np.ndarray  # (n_vertices, 3) [m]
    magnitude: np.ndarray  # (n_vertices,) [T]
    reduced_accuracy: np.ndarray  # (n_vertices,) bool
    offsets: np.ndarray  # (n_lines + 1,) int
    seed_index: np.ndarray  # (n_lines,) index into the seeds
    ends: np.ndarray  # (n_lines, 2) LineEnd at the upstream (against B) and downstream end
    seed_status: np.ndarray  # (n_seeds,) SeedStatus
    max_length: float  # [m], per direction
    closure: float  # [m]
    iterations: int  # batched steps taken, including retried ones

    @property
    def n_lines(self) -> int:
        return len(self.offsets) - 1

    def line(self, k: int) -> np.ndarray:
        return self.points[self.offsets[k]:self.offsets[k + 1]]

    @property
    def closed(self) -> np.ndarray:
        """True for each line that is a closed loop."""
        return self.ends[:, 0] == LineEnd.CLOSED


def bore_seeds(coils: Sequence[CircularCoil], count: int, include: Sequence[int] | None = None,
               fill: float = 0.9) -> np.ndarray:
    """`count` seeds spread over the bore mid-planes of the contributing coils.

    Flux through a coil threads its bore, so lines seeded there show what the
    coil does whatever the arrangement. Each coil gets an equal share (the
    first ones one more when `count` does not divide evenly), laid out as a
    sunflower spiral of radius `fill` times the inner radius: equal area per
    seed for any number of seeds, and no seed on the axis, whose line is the
    one most likely to run straight into a null.
    """
    if count < 0:
        raise ValueError("seed count must be >= 0")
    if not (0 < fill <= 1):
        raise ValueError("fill must be in (0, 1]")
    selected = range(len(coils)) if include is None else include
    contributing = [coils[k] for k in selected if coils[k].enabled]
    if not contributing or count == 0:
        return np.zeros((0, 3))
    share, extra = divmod(count, len(contributing))
    seeds = []
    for k, coil in enumerate(contributing):
        n = share + (1 if k < extra else 0)
        i = np.arange(n)
        radius = fill * coil.inner_radius * np.sqrt((i + 0.5) / max(n, 1))
        angle = i * _GOLDEN_ANGLE
        seeds.append(coil.pose.to_world(np.column_stack([radius * np.cos(angle), radius * np.sin(angle),
                                                         np.zeros(n)])))
    return np.concatenate(seeds)


def default_trace_bounds(scene: Scene) -> tuple[np.ndarray, np.ndarray]:
    """Cube around the scene in which lines are followed.

    Centred on the workspace centre, with half-size 1.5 times that of the
    smallest such cube holding the workspace and every coil, rounded up to
    10 mm: the same region as the UI's fitted slice.
    """
    centre = scene.workspace.center
    half = float(scene.workspace.size.max()) / 2
    for coil in scene.coils:
        reach = math.hypot(coil.outer_radius, coil.length / 2)
        half = max(half, float(np.abs(coil.pose.position - centre).max()) + reach)
    extent = math.ceil(BOUNDS_MARGIN * half / _BOUNDS_ROUNDING - 1e-9) * _BOUNDS_ROUNDING
    return centre - extent, centre + extent


def _unit(b: np.ndarray, sign: np.ndarray) -> np.ndarray:
    norm = np.sqrt(np.einsum("ij,ij->i", b, b))
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(norm[:, None] > 0, b * (sign / norm)[:, None], 0.0)


def _closest_on_segment(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ab = b - a
    length2 = np.einsum("ij,ij->i", ab, ab)
    with np.errstate(invalid="ignore", divide="ignore"):
        t = np.where(length2 > 0, np.einsum("ij,ij->i", p - a, ab) / length2, 0.0)
    return a + np.clip(t, 0.0, 1.0)[:, None] * ab


def _meeting(a0: np.ndarray, a1: np.ndarray, b0: np.ndarray, b1: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where segments a0-a1 and b0-b1 come closest, and how close.

    Tests each end against the other segment, which finds the closest
    approach of two segments that run along one curve.
    """
    ends = np.stack([a0, a1, b0, b1])
    feet = np.stack([_closest_on_segment(a0, b0, b1), _closest_on_segment(a1, b0, b1),
                     _closest_on_segment(b0, a0, a1), _closest_on_segment(b1, a0, a1)])
    distance = np.linalg.norm(ends - feet, axis=2)
    best = distance.argmin(axis=0)
    pick = np.arange(len(best))
    return 0.5 * (ends[best, pick] + feet[best, pick]), distance[best, pick]


def trace_field_lines(field: SceneField, seeds, lower, upper,
                      settings: TraceSettings = DEFAULT_TRACE_SETTINGS) -> FieldLines:
    """Trace the line through each seed, both ways, inside the box [lower, upper]."""
    seeds = np.asarray(seeds, dtype=float).reshape(-1, 3)
    lo = np.asarray(lower, dtype=float).reshape(3)
    hi = np.asarray(upper, dtype=float).reshape(3)
    if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)) and np.all(hi > lo)):
        raise ValueError("trace box upper corner must exceed its lower corner on every axis")
    side = float(np.max(hi - lo))
    h_min, h_max, max_length = settings.min_step * side, settings.max_step * side, settings.max_length * side
    closure = settings.closure * side
    cos_retry = math.cos(2.0 * settings.turn)

    status = np.full(len(seeds), SeedStatus.TRACED, dtype=np.uint8)
    start = field.sample(seeds)
    norm0 = np.linalg.norm(start.B, axis=1)
    null_level = 0.0
    if len(seeds):
        in_box = np.all((seeds >= lo) & (seeds <= hi), axis=1)
        inside = start.margin <= 0
        usable = in_box & ~inside
        null_level = NULL_FRACTION * (float(norm0[usable].max()) if usable.any() else 0.0)
        status[~(norm0 > null_level)] = SeedStatus.NO_FIELD
        status[inside] = SeedStatus.INSIDE_WINDING
        status[~in_box] = SeedStatus.OUTSIDE_BOUNDS
    traced = np.flatnonzero(status == SeedStatus.TRACED)

    # Two heads per traced seed: 2k runs against B, 2k + 1 along it.
    n_heads = 2 * len(traced)
    capacity = 256
    path = np.zeros((capacity, n_heads, 3), dtype=np.float32)
    path_mag = np.zeros((capacity, n_heads), dtype=np.float32)
    path_flag = np.zeros((capacity, n_heads), dtype=bool)
    count = np.ones(n_heads, dtype=np.intp)
    end = np.full(n_heads, LineEnd.LENGTH_LIMIT, dtype=np.uint8)
    alive = np.ones(n_heads, dtype=bool)
    iterations = 0

    if n_heads:
        x = np.repeat(seeds[traced], 2, axis=0)
        sign = np.tile([-1.0, 1.0], len(traced))
        tangent = _unit(np.repeat(start.B[traced], 2, axis=0), sign)
        margin = np.repeat(start.margin[traced], 2)
        travelled = np.zeros(n_heads)
        previous = x.copy()
        moved = np.zeros(n_heads)
        h = np.minimum(math.sqrt(h_min * h_max), 0.5 * margin + h_min)
        path[0] = x
        path_mag[0] = np.repeat(norm0[traced], 2)
        path_flag[0] = np.repeat(start.reduced_accuracy[traced], 2)
        active = np.arange(n_heads)
        # Clipped end vertices, whose field is looked up in one call at the end.
        clipped: list[np.ndarray] = []
        # Enough for every head to run its length at the smallest step, retries included.
        max_iterations = int(4 * max_length / h_min)

        while len(active) and iterations < max_iterations:
            iterations += 1
            xa, s, k1, ha = x[active], sign[active], tangent[active], h[active]
            step = ha[:, None]
            k2 = _unit(field.B(xa + 0.5 * step * k1), s)
            k3 = _unit(field.B(xa + 0.5 * step * k2), s)
            k4 = _unit(field.B(xa + step * k3), s)
            delta = (step / 6.0) * (k1 + 2.0 * k2 + 2.0 * k3 + k4)
            xn = xa + delta
            sample = field.sample(xn)
            norm = np.linalg.norm(sample.B, axis=1)
            tn = _unit(sample.B, s)
            # The turn within the step, taken over every direction the step
            # used: at a null the directions disagree although the step may
            # start and end on the same heading.
            cosine = np.minimum(np.minimum(np.einsum("ij,ij->i", k2, k1), np.einsum("ij,ij->i", k3, k1)),
                                np.minimum(np.einsum("ij,ij->i", k4, k1), np.einsum("ij,ij->i", tn, k1)))

            out = np.any((xn < lo) | (xn > hi), axis=1)
            entered = ~out & (sample.margin <= 0)
            smallest = ha <= h_min * (1 + 1e-9)
            accepted = out | entered | smallest | (cosine >= cos_retry)
            null = accepted & ~out & ~entered & (~(norm > null_level) | (cosine < 0))

            # Shorten the last segment to the box face or the winding surface.
            if out.any():
                with np.errstate(divide="ignore", invalid="ignore"):
                    reach = np.where(delta > 0, (hi - xa) / delta, np.where(delta < 0, (lo - xa) / delta, np.inf))
                fraction = np.clip(reach.min(axis=1), 0.0, 1.0)
                xn = np.where(out[:, None], xa + fraction[:, None] * delta, xn)
            if entered.any():
                before = margin[active]
                with np.errstate(divide="ignore", invalid="ignore"):
                    fraction = np.clip(before / (before - sample.margin), 0.0, 1.0)
                xn = np.where(entered[:, None], xa + fraction[:, None] * delta, xn)

            keep = accepted & ~null
            kept = active[keep]
            if kept.size and int(count[kept].max()) >= capacity:
                path = np.concatenate([path, np.zeros_like(path)])
                path_mag = np.concatenate([path_mag, np.zeros_like(path_mag)])
                path_flag = np.concatenate([path_flag, np.zeros_like(path_flag)])
                capacity *= 2
            path[count[kept], kept] = xn[keep]
            path_mag[count[kept], kept] = norm[keep]
            path_flag[count[kept], kept] = sample.reduced_accuracy[keep]
            count[kept] += 1
            previous[active] = xa
            moved[active] = np.where(keep, ha, 0.0)
            x[kept], tangent[kept], margin[kept] = xn[keep], tn[keep], sample.margin[keep]
            travelled[kept] += ha[keep]

            # Next step: towards the target turn, no more than half-way to the nearest winding.
            angle = np.arccos(np.clip(cosine, -1.0, 1.0))
            with np.errstate(divide="ignore"):
                factor = np.where(accepted, np.clip(settings.turn / angle, 1.0 / _GROWTH, _GROWTH), 0.5)
            ceiling = np.minimum(h_max, 0.5 * np.maximum(np.where(accepted, sample.margin, margin[active]), 0.0)
                                 + h_min)
            h[active] = np.clip(ha * factor, h_min, ceiling)

            end[active[out]] = LineEnd.BOUNDS
            end[active[entered]] = LineEnd.WINDING
            end[active[null]] = LineEnd.FIELD_NULL
            alive[active[out | entered | null]] = False
            alive[kept[travelled[kept] >= max_length]] = False
            if (out | entered).any():
                clipped.append(active[out | entered])

            # A line whose two heads meet has gone all the way round. The
            # heads may have passed each other within this step, so it is the
            # segments they have just covered that are compared.
            gap = x[0::2] - x[1::2]
            near = closure + moved[0::2] + moved[1::2]
            candidate = (alive[0::2] & alive[1::2] & (np.einsum("ij,ij->i", gap, gap) <= near * near)
                         & (travelled[0::2] + travelled[1::2] >= _CLOSE_AFTER * near)
                         & (np.einsum("ij,ij->i", tangent[0::2], tangent[1::2]) < 0))
            if candidate.any():
                back = 2 * np.flatnonzero(candidate)
                forth = back + 1
                meeting, distance = _meeting(previous[back], x[back], previous[forth], x[forth])
                met = distance <= closure
                for head in (back[met], forth[met]):
                    path[count[head] - 1, head] = meeting[met]
                    end[head] = LineEnd.CLOSED
                    alive[head] = False
                    clipped.append(head)
            active = active[alive[active]]

        if clipped:
            heads = np.concatenate(clipped)
            last = count[heads] - 1
            final = field.sample(path[last, heads].astype(float))
            path_mag[last, heads] = np.linalg.norm(final.B, axis=1)
            # The surface itself is the limit of the flagged zone.
            path_flag[last, heads] = final.reduced_accuracy | (end[heads] == LineEnd.WINDING)

    points, magnitudes, flags, lengths, line_seed, line_ends = [], [], [], [], [], []
    for k, seed in enumerate(traced):
        back, forth = 2 * k, 2 * k + 1
        n_back, n_forth = count[back], count[forth]
        if n_back + n_forth - 1 < 2:
            status[seed] = SeedStatus.NO_FIELD
            continue
        # The two heads of a closed line end on the same point.
        rows = np.concatenate([np.arange(n_back - 1, 0, -1), np.arange(n_forth)])
        heads = np.concatenate([np.full(n_back - 1, back), np.full(n_forth, forth)])
        points.append(path[rows, heads])
        magnitudes.append(path_mag[rows, heads])
        flags.append(path_flag[rows, heads])
        lengths.append(len(rows))
        line_seed.append(seed)
        line_ends.append((end[back], end[forth]))

    return FieldLines(
        points=np.concatenate(points).astype(float) if points else np.zeros((0, 3)),
        magnitude=np.concatenate(magnitudes).astype(float) if points else np.zeros(0),
        reduced_accuracy=np.concatenate(flags) if points else np.zeros(0, dtype=bool),
        offsets=np.concatenate([[0], np.cumsum(lengths)]).astype(np.intp),
        seed_index=np.array(line_seed, dtype=np.intp), ends=np.array(line_ends, dtype=np.uint8).reshape(-1, 2),
        seed_status=status, max_length=max_length, closure=closure, iterations=iterations,
    )


def field_lines(coils: Sequence[CircularCoil], seeds, lower, upper, include: Sequence[int] | None = None,
                settings: TraceSettings = DEFAULT_TRACE_SETTINGS, cache: TableCache | None = None,
                field: SceneField | None = None) -> FieldLines:
    """Field lines of the enabled coils (restricted to `include`) through `seeds`.

    Uses the tabulated field unless `field` is given; `cache` keeps the
    tables between calls.
    """
    if field is None:
        field = TabulatedField(coils, lower, upper, include, cache)
    return trace_field_lines(field, seeds, lower, upper, settings)
