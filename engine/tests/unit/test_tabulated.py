"""Tabulated field: the grid, the table's symmetries, the cache and the scene sum.

Accuracy against the quadrature is gate G11.
"""

import numpy as np
import pytest

from fluxlab_engine import (
    CircularCoil,
    DirectField,
    TableCache,
    TableSettings,
    TabulatedField,
    field_B,
    presets,
    reduced_accuracy,
    winding_clearance,
)
from fluxlab_engine.fields.tabulated import GradedAxis, MeridianTable
from helpers import bench_coil

BOX = ([-0.1, -0.1, -0.1], [0.1, 0.1, 0.1])


@pytest.fixture(scope="module")
def cache():
    return TableCache()


@pytest.fixture(scope="module")
def table():
    coil = bench_coil()
    return MeridianTable(coil.inner_radius, coil.outer_radius, coil.length, 0.15, 0.15)


def test_graded_axis_index_and_position_are_inverses():
    axis = GradedAxis([0.03, 0.05], 5e-4, 0.03, reach=0.4)
    x = np.linspace(0.0, 0.4, 4001)
    np.testing.assert_allclose(axis.position(axis.index(x)), x, rtol=0, atol=1e-13)
    assert axis.index(np.array(0.0)) == 0.0
    assert axis.nodes[0] == 0.0
    assert np.all(np.diff(axis.nodes) > 0)
    assert axis.reach >= 0.4


def test_graded_axis_spacing_is_h_at_the_features_and_grows_with_distance():
    h, growth = 5e-4, 0.03
    axis = GradedAxis([0.03, 0.05], h, growth, reach=0.4)
    spacing = np.diff(axis.nodes)
    centre = 0.5 * (axis.nodes[1:] + axis.nodes[:-1])
    distance = np.minimum(np.abs(centre - 0.03), np.abs(centre - 0.05))
    np.testing.assert_allclose(spacing, h + growth * distance, rtol=0.02)
    # Far fewer nodes than a uniform grid of the same resolution.
    assert axis.n < 0.4 / h / 3


def test_graded_axis_node_count_is_stable_under_small_changes_of_reach():
    counts = {GradedAxis([0.015], 5e-4, 0.03, reach=r).n for r in (0.200, 0.201, 0.202)}
    assert len(counts) == 1


def test_table_has_the_symmetries_of_an_axisymmetric_coil(table):
    rng = np.random.default_rng(1)
    rho, z = rng.uniform(0, 0.15, 500), rng.uniform(0, 0.15, 500)
    b_rho, b_z = table.evaluate(rho, z)
    mirrored_rho, mirrored_z = table.evaluate(rho, -z)
    np.testing.assert_allclose(mirrored_rho, -b_rho, rtol=0, atol=1e-18)
    np.testing.assert_allclose(mirrored_z, b_z, rtol=0, atol=1e-18)
    on_axis, _ = table.evaluate(np.zeros(50), np.linspace(-0.1, 0.1, 50))
    np.testing.assert_allclose(on_axis, 0.0, atol=1e-18)
    mid_plane, _ = table.evaluate(np.linspace(0, 0.1, 50), np.zeros(50))
    np.testing.assert_allclose(mid_plane, 0.0, atol=1e-18)


def test_table_reproduces_its_own_nodes(table):
    rho, z = np.meshgrid(table.axis_rho.nodes[::7], table.axis_z.nodes[::7], indexing="ij")
    coil = bench_coil(current=1.0 / bench_coil().turns)
    expected = field_B([coil], np.stack([rho, np.zeros_like(rho), z], axis=-1))
    b_rho, b_z = table.evaluate(rho.ravel(), z.ravel())
    np.testing.assert_allclose(b_rho, expected[..., 0].ravel(), rtol=0, atol=1e-12 * np.abs(expected).max())
    np.testing.assert_allclose(b_z, expected[..., 2].ravel(), rtol=0, atol=1e-12 * np.abs(expected).max())


def test_a_filament_has_no_table():
    with pytest.raises(ValueError, match="filament"):
        MeridianTable(0.05, 0.05, 0.0, 0.1, 0.1)


def test_settings_reject_nonsense():
    with pytest.raises(ValueError):
        TableSettings(cells_across=2)
    with pytest.raises(ValueError):
        TableSettings(growth=0.0)


def test_a_thin_winding_gets_a_bounded_table_and_a_wider_flag_band():
    settings = TableSettings()
    thick = (0.030, 0.050, 0.030)
    thin = (0.0495, 0.050, 0.030)
    assert settings.cell_size(*thin) == pytest.approx(0.050 * settings.min_cell_fraction)
    assert settings.flag_clearance(*thick) == pytest.approx(settings.flag_cells * settings.cell_size(*thick))
    assert settings.flag_clearance(*thin) > settings.flag_cells * settings.cell_size(*thin)


def test_identical_coils_share_one_table_wherever_they_are(cache):
    scene = presets.build_preset("six-coil-cube")
    before = len(cache)
    field = TabulatedField(scene.coils, *BOX, cache=cache)
    assert (field.table_misses, field.table_hits) == (1, 0)
    assert len(cache) == before + 1
    again = TabulatedField(scene.coils, *BOX, cache=cache)
    assert (again.table_misses, again.table_hits) == (0, 1)


def test_the_table_does_not_depend_on_pose_turns_or_current(cache):
    TabulatedField([bench_coil()], *BOX, cache=cache)
    moved = bench_coil(position=(0.01, -0.02, 0.0), axis=(1, 1, 0), current=-0.7)
    field = TabulatedField([moved], [-0.05] * 3, [0.05] * 3, cache=cache)
    assert (field.table_misses, field.table_hits) == (0, 1)


def test_a_larger_region_grows_the_table_and_a_smaller_one_reuses_it():
    cache = TableCache()
    coil = bench_coil()
    TabulatedField([coil], [-0.06] * 3, [0.06] * 3, cache=cache)
    small = cache.nbytes
    headroom = TableSettings().headroom
    within = 0.06 * 0.5 * (1.0 + headroom)
    moved = TabulatedField([coil], [-within] * 3, [within] * 3, cache=cache)
    assert moved.table_hits == 1 and cache.nbytes == small
    beyond = 0.06 * 3.0 * headroom
    grown = TabulatedField([coil], [-beyond] * 3, [beyond] * 3, cache=cache)
    assert grown.table_misses == 1 and len(cache) == 1 and cache.nbytes > small
    reused = TabulatedField([coil], [-0.06] * 3, [0.06] * 3, cache=cache)
    assert reused.table_hits == 1 and len(cache) == 1


def test_cache_evicts_least_recently_used_by_bytes():
    cache = TableCache(max_bytes=1)
    first = cache.get(0.03, 0.05, 0.03, 0.06, 0.06)
    second = cache.get(0.02, 0.05, 0.03, 0.06, 0.06)
    assert len(cache) == 1 and cache.nbytes == second.nbytes
    assert cache.get(0.02, 0.05, 0.03, 0.06, 0.06) is second
    assert cache.get(0.03, 0.05, 0.03, 0.06, 0.06) is not first
    cache.clear()
    assert len(cache) == 0 and cache.nbytes == 0


def test_points_beyond_the_table_are_evaluated_not_clamped(cache):
    coil = bench_coil()
    field = TabulatedField([coil], [-0.06] * 3, [0.06] * 3, cache=TableCache())
    far = np.array([[0.5, 0.2, -0.4], [0.0, 0.0, 1.0], [0.02, 0.0, 0.01]])
    np.testing.assert_allclose(field.B(far)[:2], field_B([coil], far[:2]), rtol=1e-12)


def test_margin_is_the_winding_clearance_outside_and_minus_the_depth_inside():
    coil = bench_coil()
    pts = np.random.default_rng(3).uniform(-0.08, 0.08, (2000, 3))
    sample = DirectField([coil]).sample(pts)
    clearance = winding_clearance(coil, pts)
    outside = clearance > 0
    np.testing.assert_allclose(sample.margin[outside], clearance[outside], rtol=1e-12)
    assert np.all(sample.margin[~outside] <= 0)
    # Winding mid-section: 10 mm from either cylinder, 15 mm from either end.
    deep = DirectField([coil]).sample(np.array([[0.040, 0.0, 0.0], [0.045, 0.0, 0.0], [0.040, 0.0, 0.012]]))
    np.testing.assert_allclose(deep.margin, [-0.010, -0.005, -0.003], atol=1e-15)
    assert not deep.reduced_accuracy.any()


def test_direct_field_is_the_engine_field_with_the_engine_flag():
    scene = presets.build_preset("anti-helmholtz")
    pts = np.random.default_rng(4).uniform(-0.09, 0.09, (1500, 3))
    sample = DirectField(scene.coils).sample(pts)
    outside = sample.margin > 0
    np.testing.assert_array_equal(sample.B[outside], field_B(scene.coils, pts[outside]))
    flagged = np.any([reduced_accuracy(c, pts) for c in scene.coils], axis=0)
    np.testing.assert_array_equal(sample.reduced_accuracy[outside], flagged[outside])


def test_only_contributing_coils_give_field_and_margins(cache):
    on = bench_coil(position=(0, 0, -0.05))
    off = bench_coil(position=(0, 0, 0.05), enabled=False)
    inside_off = np.array([[0.04, 0.0, 0.05]])
    field = TabulatedField([on, off], *BOX, cache=cache)
    assert field.contributing == (0,)
    sample = field.sample(inside_off)
    assert sample.margin[0] > 0
    np.testing.assert_allclose(sample.B, field_B([on], inside_off), rtol=1e-3)

    both = [on, bench_coil(position=(0, 0, 0.05))]
    only_first = TabulatedField(both, *BOX, include=[0], cache=cache)
    assert only_first.contributing == (0,)
    assert only_first.sample(inside_off).margin[0] > 0
    assert TabulatedField(both, *BOX, cache=cache).sample(inside_off).margin[0] < 0


def test_a_coil_without_current_still_has_a_winding(cache):
    idle = bench_coil(current=0.0)
    field = TabulatedField([idle], *BOX, cache=cache)
    assert field.table_misses == 0 and field.table_hits == 0
    sample = field.sample(np.array([[0.04, 0.0, 0.0], [0.0, 0.0, 0.0]]))
    np.testing.assert_array_equal(sample.B, 0.0)
    assert sample.margin[0] < 0 < sample.margin[1]


def test_filaments_are_evaluated_exactly_and_need_no_table():
    loop = CircularCoil.filament("L", (0.01, 0, 0), (0, 1, 0), 0.05, turns=10, current=2.0)
    pts = np.random.default_rng(5).uniform(-0.09, 0.09, (300, 3))
    cache = TableCache()
    field = TabulatedField([loop], *BOX, cache=cache)
    assert len(cache) == 0
    np.testing.assert_allclose(field.B(pts), field_B([loop], pts), rtol=1e-12, atol=1e-18)
    assert not field.sample(pts).reduced_accuracy.any()


def test_no_coils_is_zero_field_and_infinite_margin():
    sample = TabulatedField([], *BOX).sample(np.zeros((3, 3)))
    np.testing.assert_array_equal(sample.B, 0.0)
    assert np.all(np.isinf(sample.margin)) and not sample.reduced_accuracy.any()
