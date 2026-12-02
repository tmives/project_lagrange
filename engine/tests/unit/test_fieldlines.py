"""Field-line tracer: on fields with known lines, then on coils."""

import math

import numpy as np
import pytest

from fluxlab_engine import (
    CircularCoil,
    DirectField,
    LineEnd,
    SeedStatus,
    TableCache,
    TabulatedField,
    TraceSettings,
    bore_seeds,
    default_trace_bounds,
    field_lines,
    presets,
    trace_field_lines,
)
from fluxlab_engine.fields.tabulated import PointSample
from helpers import bench_coil

BOX = (np.full(3, -0.1), np.full(3, 0.1))


class AnalyticField:
    """A field given by a formula, with no windings."""

    def __init__(self, formula):
        self._formula = formula

    def B(self, points):
        return self._formula(np.asarray(points, dtype=float))

    def sample(self, points):
        b = self.B(points)
        return PointSample(b, np.full(len(b), np.inf), np.zeros(len(b), dtype=bool))


def uniform(direction):
    return AnalyticField(lambda p: np.broadcast_to(np.asarray(direction, dtype=float), p.shape).copy())


def vortex(p):
    """Rigid rotation about z: lines are circles."""
    return np.column_stack([-p[:, 1], p[:, 0], np.zeros(len(p))])


def saddle(p):
    """B = (x, y, -2z): divergence-free, null at the origin."""
    return np.column_stack([p[:, 0], p[:, 1], -2 * p[:, 2]])


@pytest.fixture(scope="module")
def cache():
    return TableCache()


@pytest.fixture(scope="module")
def single(cache):
    scene = presets.build_preset("single")
    lower, upper = default_trace_bounds(scene)
    seeds = bore_seeds(scene.coils, 12)
    return scene, lower, upper, seeds, field_lines(scene.coils, seeds, lower, upper, cache=cache)


def test_uniform_field_gives_straight_lines_clipped_to_the_box():
    seeds = np.array([[0.0, 0.0, 0.0], [0.03, -0.05, 0.02]])
    lines = trace_field_lines(uniform([0.0, 0.0, 2.0]), seeds, *BOX)
    assert lines.n_lines == 2
    np.testing.assert_array_equal(lines.ends, LineEnd.BOUNDS)
    for k in range(2):
        line = lines.line(k)
        np.testing.assert_allclose(line[:, :2], np.broadcast_to(seeds[k, :2], line[:, :2].shape), atol=1e-9)
        np.testing.assert_allclose(line[[0, -1], 2], [-0.1, 0.1], atol=1e-7)
        assert np.all(np.diff(line[:, 2]) > 0)
    np.testing.assert_allclose(lines.magnitude, 2.0)
    assert not lines.reduced_accuracy.any()


def test_lines_run_along_plus_b_whatever_its_direction():
    lines = trace_field_lines(uniform([-1.0, 0.0, 0.0]), np.zeros((1, 3)), *BOX)
    np.testing.assert_allclose(lines.line(0)[[0, -1], 0], [0.1, -0.1], atol=1e-7)


def test_straight_runs_take_the_largest_step():
    settings = TraceSettings()
    lines = trace_field_lines(uniform([0.0, 1.0, 0.0]), np.zeros((1, 3)), *BOX, settings)
    # 0.2 m at up to 5 mm a step, after a start-up from a smaller first step.
    assert 41 <= len(lines.points) < 60
    assert np.diff(lines.line(0)[:, 1]).max() == pytest.approx(settings.max_step * 0.2)


def test_circular_lines_close_on_themselves_and_keep_their_radius():
    radii = np.array([0.01, 0.03, 0.06, 0.09])
    seeds = np.column_stack([radii, np.zeros(4), [0.0, 0.01, -0.02, 0.05]])
    lines = trace_field_lines(AnalyticField(vortex), seeds, *BOX)
    assert lines.n_lines == 4 and lines.closed.all()
    np.testing.assert_array_equal(lines.ends, LineEnd.CLOSED)
    for k, radius in enumerate(radii):
        line = lines.line(k)
        np.testing.assert_array_equal(line[0], line[-1])
        # The joining vertex lies on a chord of the last step, not on the curve.
        np.testing.assert_allclose(np.hypot(line[:, 0], line[:, 1])[1:-1], radius, rtol=2e-5)
        np.testing.assert_allclose(np.hypot(*line[0, :2]), radius, rtol=3e-3)
        np.testing.assert_allclose(line[:, 2], seeds[k, 2], atol=1e-9)
        length = np.linalg.norm(np.diff(line, axis=0), axis=1).sum()
        assert length == pytest.approx(2 * math.pi * radius, rel=2e-3)
        # About one vertex per `turn` of 3 degrees, whatever the radius.
        assert 100 <= len(line) <= 150
    np.testing.assert_allclose(lines.magnitude, np.hypot(lines.points[:, 0], lines.points[:, 1]), rtol=1e-4)


def test_a_circle_leaving_the_box_is_cut_at_the_faces():
    lines = trace_field_lines(AnalyticField(vortex), np.array([[0.12, 0.0, 0.0]]), [-0.2, -0.1, -0.1], [0.2, 0.1, 0.1])
    np.testing.assert_array_equal(lines.ends, [[LineEnd.BOUNDS, LineEnd.BOUNDS]])
    line = lines.line(0)
    np.testing.assert_allclose(line[[0, -1], 1], [-0.1, 0.1], atol=1e-7)
    assert np.all(np.abs(line) <= [0.2, 0.1, 0.1] + np.full(3, 1e-7))


def test_without_a_closure_tolerance_a_loop_runs_to_the_length_limit():
    settings = TraceSettings(closure=0.0, max_length=1.0)
    lines = trace_field_lines(AnalyticField(vortex), np.array([[0.05, 0.0, 0.0]]), *BOX, settings)
    np.testing.assert_array_equal(lines.ends, [[LineEnd.LENGTH_LIMIT, LineEnd.LENGTH_LIMIT]])
    assert lines.max_length == pytest.approx(0.2)
    length = np.linalg.norm(np.diff(lines.line(0), axis=0), axis=1).sum()
    assert 0.4 <= length < 0.4 + 2 * settings.max_step * 0.2


def test_a_line_into_a_null_stops_there():
    seeds = np.array([[0.0, 0.0, 0.08], [0.0, 0.0, -0.05]])
    lines = trace_field_lines(AnalyticField(saddle), seeds, *BOX)
    # B points along -z above the null and +z below it: both lines run from the box face into the null.
    np.testing.assert_array_equal(lines.ends, [[LineEnd.BOUNDS, LineEnd.FIELD_NULL]] * 2)
    assert abs(lines.line(0)[-1, 2]) < 2e-4 and abs(lines.line(1)[-1, 2]) < 2e-4
    np.testing.assert_allclose(lines.points[:, :2], 0.0, atol=1e-12)


def test_lines_beside_a_null_turn_away_from_it():
    lines = trace_field_lines(AnalyticField(saddle), np.array([[0.002, 0.0, 0.09]]), *BOX)
    np.testing.assert_array_equal(lines.ends, [[LineEnd.BOUNDS, LineEnd.BOUNDS]])
    line = lines.line(0)
    assert line[0, 2] == pytest.approx(0.1, abs=1e-7) and line[-1, 0] == pytest.approx(0.1, abs=1e-7)
    # x^2 z is constant along a line of this field.
    invariant = line[:, 0] ** 2 * line[:, 2]
    np.testing.assert_allclose(invariant, 0.002 ** 2 * 0.09, rtol=2e-3)


def test_seeds_that_cannot_be_traced_are_reported_not_dropped_silently(cache):
    coil = bench_coil()
    seeds = np.array([[0.0, 0.0, 0.0], [0.04, 0.0, 0.0], [0.0, 0.0, 0.5], [0.01, 0.0, 0.0]])
    lines = field_lines([coil], seeds, *BOX, cache=cache)
    np.testing.assert_array_equal(lines.seed_status, [SeedStatus.TRACED, SeedStatus.INSIDE_WINDING,
                                                      SeedStatus.OUTSIDE_BOUNDS, SeedStatus.TRACED])
    np.testing.assert_array_equal(lines.seed_index, [0, 3])


def test_no_field_means_no_lines(cache):
    seeds = np.zeros((2, 3))
    for coils in ([], [bench_coil(current=0.0)], [bench_coil(enabled=False)]):
        lines = field_lines(coils, seeds, *BOX, cache=cache)
        assert lines.n_lines == 0 and len(lines.points) == 0
        np.testing.assert_array_equal(lines.seed_status, SeedStatus.NO_FIELD)
        np.testing.assert_array_equal(lines.offsets, [0])
        assert lines.ends.shape == (0, 2)


def test_no_seeds_is_an_empty_result(cache):
    lines = field_lines([bench_coil()], np.zeros((0, 3)), *BOX, cache=cache)
    assert lines.n_lines == 0 and lines.seed_status.shape == (0,)


def test_bad_boxes_and_settings_are_rejected():
    with pytest.raises(ValueError, match="trace box"):
        trace_field_lines(uniform([0, 0, 1]), np.zeros((1, 3)), [0, 0, 0], [1, 1, 0])
    with pytest.raises(ValueError):
        TraceSettings(turn=0.0)
    with pytest.raises(ValueError):
        TraceSettings(min_step=0.1, max_step=0.01)
    with pytest.raises(ValueError):
        TraceSettings(max_length=0.0)


def test_single_coil_lines_thread_the_bore_along_the_axis(single):
    scene, lower, upper, seeds, lines = single
    assert lines.n_lines == 12
    np.testing.assert_array_equal(lines.seed_status, SeedStatus.TRACED)
    np.testing.assert_array_equal(lines.offsets[0], 0)
    assert lines.offsets[-1] == len(lines.points)
    for k in range(lines.n_lines):
        line = lines.line(k)
        # Positive current about +z: B runs along +z through the bore.
        nearest = np.linalg.norm(line - seeds[k], axis=1).argmin()
        assert np.linalg.norm(line[nearest] - seeds[k]) < 1e-7
        assert line[nearest + 1, 2] > line[nearest, 2] > line[nearest - 1, 2]
    assert np.all((lines.points >= lower - 1e-7) & (lines.points <= upper + 1e-7))


def test_vertices_carry_the_traced_field_and_stay_out_of_the_copper(single, cache):
    scene, lower, upper, _, lines = single
    sample = TabulatedField(scene.coils, lower, upper, cache=cache).sample(lines.points)
    np.testing.assert_allclose(lines.magnitude, np.linalg.norm(sample.B, axis=1), rtol=1e-6)
    assert np.all(sample.margin > -1e-7)
    interior = np.ones(len(lines.points), dtype=bool)
    interior[lines.offsets[:-1]] = interior[lines.offsets[1:] - 1] = False
    np.testing.assert_array_equal(lines.reduced_accuracy[interior], sample.reduced_accuracy[interior])


def test_segments_are_tangent_to_the_field(single, cache):
    scene, lower, upper, _, lines = single
    field = TabulatedField(scene.coils, lower, upper, cache=cache)
    inner, clipped = 0.0, 0.0
    for k in range(lines.n_lines):
        line = lines.line(k)
        chord = np.diff(line, axis=0)
        b = field.B(0.5 * (line[1:] + line[:-1]))
        cosine = np.einsum("ij,ij->i", chord, b) / (np.linalg.norm(chord, axis=1) * np.linalg.norm(b, axis=1))
        angle = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
        inner = max(inner, float(angle[1:-1].max()))
        clipped = max(clipped, float(angle[[0, -1]].max()))
    assert inner < 0.1
    # A segment cut short at the box keeps the chord direction of the whole
    # step, which differs from the tangent by up to half the step's turn.
    assert clipped < math.degrees(TraceSettings().turn)


def test_lines_of_one_coil_close_when_the_box_holds_them(cache):
    coil = bench_coil()
    seeds = np.array([[0.02, 0.0, 0.0], [0.0, 0.025, 0.0]])
    lines = field_lines([coil], seeds, [-0.5] * 3, [0.5] * 3, cache=cache)
    assert lines.closed.all()
    for k in range(2):
        line = lines.line(k)
        np.testing.assert_array_equal(line[0], line[-1])
        # A line of an axisymmetric field stays in its meridian plane.
        np.testing.assert_allclose(line[:, 1 - k], 0.0, atol=1e-9)
        # It goes up the bore and comes back down outside the winding.
        radius = np.hypot(line[:, 0], line[:, 1])
        assert radius.min() < coil.inner_radius and radius.max() > coil.outer_radius


def test_the_table_and_the_quadrature_trace_the_same_line(cache):
    coil = bench_coil()
    seeds = np.array([[0.015, 0.0, 0.0], [0.0, -0.024, 0.0]])
    box = ([-0.09] * 3, [0.09] * 3)
    fast = field_lines([coil], seeds, *box, cache=cache)
    reference = field_lines([coil], seeds, *box, field=DirectField([coil]))
    np.testing.assert_array_equal(fast.ends, reference.ends)
    np.testing.assert_array_equal(fast.offsets, reference.offsets)
    assert np.abs(fast.points - reference.points).max() < 2e-5
    np.testing.assert_allclose(fast.magnitude, reference.magnitude, rtol=2e-3)


def _blocked():
    """A coil whose axis line runs into the winding of an idle coil above it."""
    return [bench_coil(), bench_coil(position=(0.04, 0, 0.04), current=0.0)]


def test_a_line_that_meets_a_winding_ends_on_its_surface(cache):
    coils = _blocked()
    lines = field_lines(coils, np.array([[0.0, 0.0, 0.0], [0.004, 0.003, 0.0]]), *BOX, cache=cache)
    np.testing.assert_array_equal(lines.ends[:, 1], LineEnd.WINDING)
    # The idle coil's lower face is at z = 25 mm.
    np.testing.assert_allclose(lines.line(0)[-1], [0.0, 0.0, 0.025], atol=1e-7)
    margin = TabulatedField(coils, *BOX, cache=cache).sample(lines.points).margin
    assert np.all(margin > -1e-7)
    last = lines.offsets[1:] - 1
    np.testing.assert_allclose(margin[last], 0.0, atol=1e-6)
    assert lines.reduced_accuracy[last].all()
    assert np.all(np.diff(lines.line(1)[:, 2]) > 0)


def test_a_disabled_or_excluded_coil_does_not_stop_a_line(cache):
    source, blocker = _blocked()
    seeds = np.zeros((1, 3))
    alone = field_lines([source], seeds, *BOX, cache=cache)
    np.testing.assert_array_equal(alone.ends, [[LineEnd.BOUNDS, LineEnd.BOUNDS]])
    excluded = field_lines([source, blocker], seeds, *BOX, include=[0], cache=cache)
    np.testing.assert_array_equal(excluded.points, alone.points)
    disabled = bench_coil(position=(0.04, 0, 0.04), enabled=False)
    np.testing.assert_array_equal(field_lines([source, disabled], seeds, *BOX, cache=cache).points, alone.points)


def test_anti_helmholtz_axis_line_ends_at_the_central_null(cache):
    scene = presets.build_preset("anti-helmholtz")
    lower, upper = default_trace_bounds(scene)
    z_seed = scene.coils[1].pose.position[2]
    lines = field_lines(scene.coils, np.array([[0.0, 0.0, z_seed]]), lower, upper, cache=cache)
    assert LineEnd.FIELD_NULL in lines.ends
    line = lines.line(0)
    np.testing.assert_allclose(line[:, :2], 0.0, atol=1e-12)
    assert np.abs(line[:, 2]).min() < 1e-4


def test_six_coil_cube_traces_every_seed_within_budget(cache):
    scene = presets.build_preset("six-coil-cube")
    lower, upper = default_trace_bounds(scene)
    seeds = bore_seeds(scene.coils, 48)
    lines = field_lines(scene.coils, seeds, lower, upper, cache=cache)
    assert lines.n_lines == 48
    # The iteration count, not the wall time, is what a regression would move.
    assert lines.iterations < 600
    assert len(lines.points) < 12000


def test_bore_seeds_share_the_count_between_contributing_coils():
    scene = presets.build_preset("six-coil-cube")
    seeds = bore_seeds(scene.coils, 50)
    assert seeds.shape == (50, 3)
    counts = []
    for coil in scene.coils:
        local = coil.pose.to_local(seeds)
        in_bore = (np.abs(local[:, 2]) < 1e-12) & (np.hypot(local[:, 0], local[:, 1]) <= 0.9 * coil.inner_radius)
        counts.append(int(in_bore.sum()))
    assert counts == [9, 9, 8, 8, 8, 8]
    assert len(np.unique(seeds.round(12), axis=0)) == 50


def test_bore_seeds_skip_disabled_and_excluded_coils():
    on, off = bench_coil(position=(0, 0, -0.05)), bench_coil(position=(0, 0, 0.05), enabled=False)
    seeds = bore_seeds([on, off], 7)
    np.testing.assert_allclose(seeds[:, 2], -0.05)
    assert bore_seeds([on, bench_coil(position=(0, 0, 0.05))], 4, include=[1])[:, 2] == pytest.approx(0.05)
    assert bore_seeds([off], 5).shape == (0, 3)
    assert bore_seeds([on], 0).shape == (0, 3)
    with pytest.raises(ValueError):
        bore_seeds([on], -1)


def test_bore_seeds_cover_the_bore_evenly_and_avoid_the_axis():
    coil = CircularCoil.from_diameters("c", (0, 0, 0), (0, 0, 1), 0.06, 0.1, 0.03, 100, 1.0)
    radius = np.linalg.norm(bore_seeds([coil], 200)[:, :2], axis=1)
    assert radius.min() > 0 and radius.max() < 0.9 * 0.03
    # Equal area per seed: a quarter of the seeds within half the radius.
    assert (radius < 0.45 * 0.03).sum() == 50


def test_default_trace_bounds_match_the_fitted_slice():
    lower, upper = default_trace_bounds(presets.build_preset("single"))
    np.testing.assert_allclose(lower, -0.08)
    np.testing.assert_allclose(upper, 0.08)
    lower, upper = default_trace_bounds(presets.build_preset("six-coil-cube"))
    np.testing.assert_allclose([lower, upper], [[-0.19] * 3, [0.19] * 3])
