"""The interpolated field that particles are followed on."""

import numpy as np
import pytest

from fluxlab_engine import BasisCache, field_B, presets, validity
from fluxlab_engine.analysis.lattice import LATTICE_DISCRETIZATION, FieldLattice, LatticeCheck, lattice_cells
from fluxlab_engine.analysis.sampling import coil_validity
from helpers import bench_coil

LOWER, UPPER = (-0.05, -0.04, -0.03), (0.05, 0.04, 0.03)


def _nodes(lower, upper, cells) -> np.ndarray:
    """Node positions, shape (n_z + 1, n_y + 1, n_x + 1, 3)."""
    axes = [np.linspace(lo, hi, n + 1) for lo, hi, n in zip(lower, upper, cells, strict=True)]
    z, y, x = np.meshgrid(axes[2], axes[1], axes[0], indexing="ij")
    return np.stack([x, y, z], axis=-1)


def _lattice(function, cells=(5, 4, 3), doubtful=None) -> FieldLattice:
    nodes = _nodes(LOWER, UPPER, cells)
    none = np.zeros(nodes.shape[:-1], dtype=bool)
    return FieldLattice(LOWER, UPPER, cells, function(nodes), none, none if doubtful is None else doubtful)


def test_cells_follow_the_longest_side():
    assert lattice_cells((0, 0, 0), (0.1, 0.1, 0.1), 32) == (32, 32, 32)
    assert lattice_cells((0, 0, 0), (0.2, 0.1, 0.05), 32) == (32, 16, 8)
    assert lattice_cells((0, 0, 0), (1.0, 0.001, 0.4), 10) == (10, 1, 4)
    with pytest.raises(ValueError):
        lattice_cells((0, 0, 0), (1, 1, 1), 0)
    with pytest.raises(ValueError):
        lattice_cells((0, 0, 0), (1, 0, 1), 4)


def test_a_field_linear_in_position_is_reproduced_exactly():
    matrix = np.array([[1.0, 2.0, -0.5], [0.3, -1.0, 4.0], [-2.0, 0.7, 0.0]])
    offset = np.array([0.01, -0.02, 0.03])
    lattice = _lattice(lambda p: p @ matrix.T + offset)
    rng = np.random.default_rng(0)
    points = rng.uniform(LOWER, UPPER, size=(500, 3))
    np.testing.assert_allclose(lattice(points), points @ matrix.T + offset, atol=1e-15)


def test_nodes_are_reproduced_and_the_layout_matches_box_grids():
    """Node (k, j, i) is at x_i, y_j, z_k: x runs fastest, as in BoxGrid."""
    cells = (5, 4, 3)
    lattice = _lattice(lambda p: np.sin(40 * p) + p[..., ::-1], cells)
    nodes = _nodes(LOWER, UPPER, cells)
    np.testing.assert_allclose(lattice(nodes.reshape(-1, 3)), lattice.B.reshape(-1, 3), atol=1e-15)
    np.testing.assert_allclose(nodes[2, 1, 4], [LOWER[0] + 4 * 0.02, LOWER[1] + 0.02, LOWER[2] + 2 * 0.02])
    assert lattice.pitch == pytest.approx(0.02)
    assert lattice.magnitude.shape == (4, 5, 6)


def test_outside_the_box_the_field_is_that_of_the_nearest_surface_point():
    lattice = _lattice(lambda p: p * 2.0)
    outside = np.array([[0.2, 0.0, 0.0], [0.0, -0.5, 0.01], [0.3, 0.3, 0.3]])
    np.testing.assert_allclose(lattice(outside), np.clip(outside, LOWER, UPPER) * 2.0, atol=1e-15)


def test_a_cell_with_a_doubtful_corner_is_unreliable():
    cells = (5, 4, 3)
    doubtful = np.zeros((4, 5, 6), dtype=bool)
    doubtful[1, 2, 3] = True  # the node at x_3, y_2, z_1
    lattice = _lattice(lambda p: p, cells, doubtful)
    node = np.array([LOWER[0] + 3 * 0.02, LOWER[1] + 2 * 0.02, LOWER[2] + 0.02])
    for signs in np.ndindex(2, 2, 2):
        # The eight cells that share the node.
        offset = (np.array(signs) - 0.5) * 0.01
        assert lattice.unreliable(node + offset)
    assert not lattice.unreliable(node + [0.025, 0.0, 0.0])
    assert lattice.unreliable(np.zeros((2, 7, 3))).shape == (2, 7)
    assert not _lattice(lambda p: p).unreliable(node)


def test_arrays_must_match_the_node_layout():
    nodes = _nodes(LOWER, UPPER, (5, 4, 3))
    none = np.zeros(nodes.shape[:-1], dtype=bool)
    with pytest.raises(ValueError, match="per node"):
        FieldLattice(LOWER, UPPER, (4, 4, 3), nodes, none, none)
    with pytest.raises(ValueError, match="per node"):
        FieldLattice(LOWER, UPPER, (5, 4, 3), nodes, none[1:], none)
    with pytest.raises(ValueError):
        FieldLattice(UPPER, LOWER, (5, 4, 3), nodes, none, none)
    with pytest.raises(ValueError):
        FieldLattice(LOWER, UPPER, (5, 4, 0), nodes, none, none)


def test_sampling_puts_the_engine_field_on_the_nodes():
    coil = bench_coil()
    lower, upper, cells = (-0.02, -0.02, 0.03), (0.02, 0.02, 0.07), (4, 4, 4)
    lattice = FieldLattice.sample([coil], lower, upper, cells)
    nodes = _nodes(lower, upper, cells)
    np.testing.assert_allclose(lattice.B, field_B([coil], nodes, LATTICE_DISCRETIZATION), rtol=1e-12, atol=1e-18)
    # The lattice quadrature is looser than the default, but far tighter than the interpolation.
    exact = field_B([coil], nodes)
    assert (np.linalg.norm(lattice.B - exact, axis=-1) / np.linalg.norm(exact, axis=-1)).max() < 5e-4
    assert lattice.contributing == (0,)
    assert not lattice.inside_winding.any()


def test_sampling_uses_the_basis_cache_and_honours_the_coil_selection():
    pair = presets.build_preset("opposing-pair").coils
    cache = BasisCache()
    lower, upper, cells = (-0.02,) * 3, (0.02,) * 3, (4, 4, 4)
    both = FieldLattice.sample(pair, lower, upper, cells, cache)
    assert (cache.hits, cache.misses) == (0, 2)
    stronger = FieldLattice.sample([c.with_drive(current=2 * c.current) for c in pair], lower, upper, cells, cache)
    assert (cache.hits, cache.misses) == (2, 2)
    np.testing.assert_allclose(stronger.B, 2 * both.B, rtol=1e-12, atol=1e-18)

    first = FieldLattice.sample(pair, lower, upper, cells, cache, include=[0])
    second = FieldLattice.sample(pair, lower, upper, cells, cache, include=[1])
    assert first.contributing == (0,) and second.contributing == (1,)
    np.testing.assert_allclose(first.B + second.B, both.B, rtol=1e-12, atol=1e-18)
    off = FieldLattice.sample([c.with_drive(enabled=False) for c in pair], lower, upper, cells, cache)
    assert off.contributing == () and not off.B.any()


def test_node_flags_are_those_of_the_field_and_cover_the_copper():
    coil = bench_coil()
    ws = presets.single_coil().workspace
    cells = lattice_cells(ws.lower, ws.upper, 16)
    lattice = FieldLattice.sample([coil], ws.lower, ws.upper, cells)
    v = validity([coil], _nodes(ws.lower, ws.upper, cells), LATTICE_DISCRETIZATION)
    np.testing.assert_array_equal(lattice.inside_winding, v.inside_winding)
    np.testing.assert_array_equal(lattice.reduced_accuracy, v.reduced_accuracy)
    assert lattice.inside_winding.any() and lattice.reduced_accuracy.any()

    rng = np.random.default_rng(3)
    points = rng.uniform(ws.lower, ws.upper, size=(20_000, 3))
    reliable = ~lattice.unreliable(points)
    exact = validity([coil], points)
    # Wherever the interpolated field is not flagged, the field itself is neither masked nor flagged.
    assert not (exact.inside_winding & reliable).any()
    assert not (exact.reduced_accuracy & reliable).any()
    assert 0.5 < reliable.mean() < 0.9


@pytest.mark.parametrize("preset_id", sorted(presets.PRESETS))
def test_interpolation_error_on_the_presets(preset_id):
    """At the default 32 cells across the workspace, the interpolated field is
    within 1 % of the strongest field in the box wherever it is not flagged
    (measured 0.5 to 0.8 %), and typically within 0.2 % of the local field."""
    scene = presets.build_preset(preset_id)
    ws = scene.workspace
    lattice = FieldLattice.sample(scene.coils, ws.lower, ws.upper, lattice_cells(ws.lower, ws.upper, 32))
    rng = np.random.default_rng(11)
    points = rng.uniform(ws.lower, ws.upper, size=(4000, 3))
    points = points[~lattice.unreliable(points)]
    assert len(points) > 1500
    exact = field_B(scene.coils, points)
    error = np.linalg.norm(lattice(points) - exact, axis=1)
    strength = np.linalg.norm(exact, axis=1)
    assert error.max() < 1e-2 * strength.max()
    assert np.median(error / strength) < 2e-3


def test_interpolation_error_is_second_order_in_the_pitch():
    scene = presets.six_coil_cube()
    ws = scene.workspace
    rng = np.random.default_rng(5)
    points = rng.uniform(ws.lower, ws.upper, size=(3000, 3))
    exact = field_B(scene.coils, points)
    worst = []
    for n in (8, 16, 32):
        lattice = FieldLattice.sample(scene.coils, ws.lower, ws.upper, (n, n, n))
        worst.append(np.linalg.norm(lattice(points) - exact, axis=1).max())
    assert 3.0 < worst[0] / worst[1] < 5.0
    assert 3.0 < worst[1] / worst[2] < 5.0


def test_check_measures_the_error_between_the_nodes():
    scene = presets.single_coil()
    ws = scene.workspace
    cache = BasisCache()
    lattice = FieldLattice.sample(scene.coils, ws.lower, ws.upper, (32, 32, 32), cache)
    check = lattice.check(scene.coils, cache)

    centres = (np.arange(7) + 0.5) / 7 * (ws.upper[0] - ws.lower[0]) + ws.lower[0]
    z, y, x = np.meshgrid(centres, centres, centres, indexing="ij")
    points = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    points = points[~lattice.unreliable(points)]
    assert check.n_points == len(points) and 150 < check.n_points < 343
    assert not coil_validity(scene.coils[0], points).inside_winding.any()
    expected = np.linalg.norm(lattice(points) - field_B(scene.coils, points), axis=1).max()
    assert check.max_error == pytest.approx(expected, rel=1e-9)
    # About 0.5 % of the strongest field in the box.
    strongest = lattice.magnitude[~lattice.inside_winding].max()
    assert 1e-3 < check.max_error / strongest < 1e-2

    # A change of current re-weights cached arrays; a coarser lattice is further off.
    misses = cache.misses
    doubled = [c.with_drive(current=2 * c.current) for c in scene.coils]
    again = FieldLattice.sample(doubled, ws.lower, ws.upper, (32, 32, 32), cache).check(doubled, cache)
    assert cache.misses == misses and again.max_error == pytest.approx(2 * check.max_error)
    coarse = FieldLattice.sample(scene.coils, ws.lower, ws.upper, (12, 12, 12), cache)
    assert coarse.check(scene.coils, cache).max_error > 3 * check.max_error


def test_check_with_nothing_to_check():
    coil = bench_coil()
    # A box inside the copper: every cell is flagged.
    buried = FieldLattice.sample([coil], (0.035, -0.002, -0.002), (0.045, 0.002, 0.002), (2, 2, 2))
    assert buried.check([coil]) == LatticeCheck(0.0, 0)
    off = [coil.with_drive(enabled=False)]
    idle = FieldLattice.sample(off, (-0.02,) * 3, (0.02,) * 3, (4, 4, 4))
    assert idle.check(off).max_error == 0.0 and idle.check(off).n_points == 343
