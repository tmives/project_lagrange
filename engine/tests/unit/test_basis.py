import numpy as np
import pytest

from fluxlab_engine import (
    BasisCache,
    CircularCoil,
    PlaneGrid,
    Pose,
    evaluate,
    field_B,
    field_gradient,
    geometry_key,
    validity,
)
from fluxlab_engine import presets as P
from helpers import bench_coil


def _mixed_coils():
    return [
        bench_coil((0, 0, 0.05), current=1.5),
        bench_coil((0, 0, -0.05), current=2.0, polarity=-1),
        bench_coil((0.1, 0, 0), (1, 0, 0), current=-0.7),
        bench_coil((0, 0.1, 0), (0, 1, 0), current=2.0, enabled=False),
    ]


def test_reweighted_basis_reproduces_direct_field():
    """The cached-basis path equals direct computation (tolerance 1e-12: same
    arithmetic up to the order of a linear combination)."""
    coils = _mixed_coils()
    pts = np.random.default_rng(12).uniform(-0.2, 0.2, size=(300, 3))
    sample = evaluate(coils, pts, BasisCache())
    np.testing.assert_allclose(sample.B, field_B(coils, pts), rtol=1e-12, atol=1e-18)
    assert sample.contributing == (0, 1, 2)
    v = validity(coils, pts)
    np.testing.assert_array_equal(sample.inside_winding, v.inside_winding)
    np.testing.assert_array_equal(sample.reduced_accuracy, v.reduced_accuracy)


def test_six_coil_cube_slice_matches_direct_field():
    scene = P.six_coil_cube(drive_mode="uniform_x")
    grid = PlaneGrid.axis_aligned("xz", 0.0, 0.12, 24)
    sample = evaluate(scene.coils, grid.points(), BasisCache(), grid.key())
    assert sample.B.shape == (24, 24, 3)
    direct = field_B(scene.coils, grid.points())
    assert np.abs(sample.B - direct).max() <= 1e-12 * np.abs(direct).max()


def test_drive_edits_reuse_the_basis_and_geometry_edits_do_not():
    cache = BasisCache()
    grid = PlaneGrid.axis_aligned("xz", 0.0, 0.1, 16)
    pts, key = grid.points(), grid.key()
    coil = bench_coil()
    evaluate([coil], pts, cache, key)
    assert (cache.hits, cache.misses) == (0, 1)

    for edited in (coil.with_drive(current=-1.0), coil.with_drive(polarity=-1),
                   CircularCoil("renamed", coil.pose, coil.inner_radius, coil.outer_radius, coil.length, 50, 1.0)):
        sample = evaluate([edited], pts, cache, key)
        np.testing.assert_allclose(sample.B, field_B([edited], pts), rtol=1e-12, atol=1e-18)
    assert (cache.hits, cache.misses) == (3, 1)

    evaluate([bench_coil((0, 0, 0.001))], pts, cache, key)
    evaluate([coil], PlaneGrid.axis_aligned("xz", 0.0, 0.1, 8).points(), cache)
    assert (cache.hits, cache.misses) == (3, 3)


def test_disabled_and_excluded_coils_cost_nothing_and_mask_nothing():
    cache = BasisCache()
    coils = [bench_coil(), bench_coil((0, 0, 0.1), enabled=False)]
    inside_second = np.array([[0.04, 0, 0.1]])
    sample = evaluate(coils, inside_second, cache)
    assert sample.contributing == (0,) and cache.misses == 1
    assert not sample.inside_winding[0]

    both = [bench_coil(), bench_coil((0, 0, 0.1))]
    only_first = evaluate(both, inside_second, cache, include=[0])
    np.testing.assert_allclose(only_first.B, field_B(both[:1], inside_second), rtol=1e-12)
    assert not only_first.inside_winding[0]
    assert evaluate(both, inside_second, cache).inside_winding[0]


def test_no_active_coils_gives_zero_field_and_empty_contributors():
    sample = evaluate([bench_coil(enabled=False)], np.zeros((5, 3)), BasisCache())
    assert sample.contributing == () and not sample.B.any()
    assert evaluate([], np.zeros((2, 2, 3))).B.shape == (2, 2, 3)


def test_inside_and_reduced_masks_are_disjoint():
    grid = PlaneGrid.axis_aligned("xz", 0.0, 0.08, 96)
    sample = evaluate([bench_coil()], grid.points())
    assert sample.inside_winding.any() and sample.reduced_accuracy.any()
    assert not (sample.inside_winding & sample.reduced_accuracy).any()
    assert sample.magnitude.shape == (96, 96)


def test_geometry_key_ignores_drive_and_roll_only():
    coil = bench_coil(axis=(1, 2, 3))
    assert geometry_key(coil) == geometry_key(coil.with_drive(current=9.0, polarity=-1, enabled=False))
    assert geometry_key(coil) == geometry_key(
        CircularCoil("other", coil.pose, coil.inner_radius, coil.outer_radius, coil.length, 7, 1.0))
    from scipy.spatial.transform import Rotation
    rolled = Pose(coil.pose.position, Rotation.from_rotvec(0.7 * coil.axis) * coil.pose.rotation)
    np.testing.assert_allclose(rolled.axis, coil.axis, atol=1e-15)
    different = [
        bench_coil((0, 0, 1e-6), (1, 2, 3)),
        bench_coil(axis=(1, 2, 3.001)),
        CircularCoil("c", coil.pose, 0.031, coil.outer_radius, coil.length, 200, 3.0),
        CircularCoil("c", coil.pose, coil.inner_radius, 0.051, coil.length, 200, 3.0),
        CircularCoil("c", coil.pose, coil.inner_radius, coil.outer_radius, 0.031, 200, 3.0),
    ]
    assert len({geometry_key(c) for c in [coil, *different]}) == 6


def test_cache_evicts_least_recently_used_within_its_byte_budget():
    pts = np.zeros((100, 3)) + [0.2, 0, 0]
    one_entry = 100 * 3 * 8 + 200
    cache = BasisCache(max_bytes=2 * one_entry)
    coils = [bench_coil((0, 0, 0.01 * k)) for k in range(3)]
    for c in coils:
        cache.get(c, pts)
    assert len(cache) == 2 and cache.nbytes <= cache.max_bytes
    cache.get(coils[2], pts)
    cache.get(coils[1], pts)
    assert cache.hits == 2
    cache.get(coils[0], pts)
    assert cache.misses == 4
    cache.clear()
    assert len(cache) == 0 and cache.nbytes == 0


def test_points_key_must_match_points():
    """A caller-supplied key is trusted; the same key always returns the cached entry."""
    cache = BasisCache()
    coil = bench_coil()
    a = cache.get(coil, np.array([[0.0, 0, 0.1]]), "k")
    assert cache.get(coil, np.array([[0.0, 0, 0.2]]), "k") is a


@pytest.mark.parametrize("n", [1, 7])
def test_evaluate_accepts_flat_point_lists(n):
    pts = np.random.default_rng(n).uniform(0.1, 0.2, size=(n, 3))
    np.testing.assert_allclose(evaluate([bench_coil()], pts).B, field_B([bench_coil()], pts), rtol=1e-12)


def test_gradient_basis_reproduces_the_direct_gradient_and_serves_field_requests():
    coils = _mixed_coils()
    pts = np.random.default_rng(13).uniform(-0.2, 0.2, size=(200, 3))
    cache = BasisCache()
    with_gradient = evaluate(coils, pts, cache, gradient=True)
    assert with_gradient.gradient is not None and with_gradient.gradient.shape == (200, 3, 3)
    direct = field_gradient(coils, pts)
    np.testing.assert_allclose(with_gradient.gradient, direct, rtol=1e-12, atol=1e-15 * np.abs(direct).max())
    np.testing.assert_allclose(with_gradient.B, field_B(coils, pts), rtol=1e-12, atol=1e-18)
    assert (cache.hits, cache.misses) == (0, 3)

    # A later request for B alone is served by the entry that also holds the gradient.
    field_only = evaluate(coils, pts, cache)
    assert field_only.gradient is None
    assert (cache.hits, cache.misses) == (3, 3)
    np.testing.assert_array_equal(field_only.B, with_gradient.B)


def test_field_only_basis_is_not_mistaken_for_one_with_a_gradient():
    coil = bench_coil()
    pts = np.random.default_rng(14).uniform(-0.2, 0.2, size=(50, 3))
    cache = BasisCache()
    assert evaluate([coil], pts, cache).gradient is None
    sample = evaluate([coil], pts, cache, gradient=True)
    assert sample.gradient is not None
    assert (cache.hits, cache.misses) == (0, 2)
    assert evaluate([], pts, gradient=True).gradient.shape == (50, 3, 3)
