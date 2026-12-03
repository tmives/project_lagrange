import numpy as np
import pytest

from fluxlab_engine import BoxGrid, PlaneGrid, evaluate
from fluxlab_engine.analysis.grids import points_key
from helpers import bench_coil


def test_points_are_cell_centred_rows_along_v():
    g = PlaneGrid((1, 2, 3), (1, 0, 0), (0, 0, 1), 0.2, 0.1, 4, 2)
    p = g.points()
    assert p.shape == (2, 4, 3) and g.shape == (2, 4)
    np.testing.assert_allclose(p[0, :, 0], 1 + np.array([-0.15, -0.05, 0.05, 0.15]))
    np.testing.assert_allclose(p[:, 0, 2], 3 + np.array([-0.05, 0.05]))
    np.testing.assert_allclose(p[..., 1], 2.0)
    np.testing.assert_allclose(g.normal, [0, -1, 0])


@pytest.mark.parametrize("plane,normal_axis", [("xy", 2), ("xz", 1), ("yz", 0)])
def test_axis_aligned(plane, normal_axis):
    g = PlaneGrid.axis_aligned(plane, 0.02, 0.1, 8, center=(0.01, 0.01, 0.01))
    p = g.points()
    np.testing.assert_allclose(p[..., normal_axis], 0.02)
    in_plane = [k for k in range(3) if k != normal_axis]
    for k in in_plane:
        assert p[..., k].min() == pytest.approx(0.01 - 0.1 + 0.0125)
        assert p[..., k].max() == pytest.approx(0.01 + 0.1 - 0.0125)
    assert abs(g.normal[normal_axis]) == 1.0


def test_axes_are_normalised_and_must_be_perpendicular():
    g = PlaneGrid((0, 0, 0), (2, 0, 0), (0, 3, 0), 1, 1, 2, 2)
    np.testing.assert_allclose(g.u, [1, 0, 0])
    np.testing.assert_allclose(g.v, [0, 1, 0])
    for bad in (
        dict(u=(1, 0, 0), v=(1, 1, 0)),
        dict(u=(0, 0, 0), v=(0, 1, 0)),
        dict(u=(1, 0, 0), v=(0, 1, 0), half_extent_u=0.0),
        dict(u=(1, 0, 0), v=(0, 1, 0), n_u=0),
        dict(u=(1, 0, 0), v=(0, np.nan, 0)),
    ):
        args = dict(origin=(0, 0, 0), half_extent_u=1.0, half_extent_v=1.0, n_u=2, n_v=2)
        with pytest.raises(ValueError):
            PlaneGrid(**{**args, **bad})
    with pytest.raises(ValueError):
        PlaneGrid.axis_aligned("zx", 0, 1, 2)


def test_keys_identify_content():
    a = PlaneGrid.axis_aligned("xz", 0.0, 0.1, 16)
    assert a.key() == PlaneGrid.axis_aligned("xz", 0.0, 0.1, 16).key()
    assert len({a.key(), PlaneGrid.axis_aligned("xz", 0.001, 0.1, 16).key(),
                PlaneGrid.axis_aligned("xy", 0.0, 0.1, 16).key(),
                PlaneGrid.axis_aligned("xz", 0.0, 0.1, 32).key()}) == 4
    p = np.arange(12.0).reshape(4, 3)
    assert points_key(p) == points_key(p.copy())
    assert points_key(p) != points_key(p.reshape(2, 2, 3))


def test_plane_spacing_is_the_smaller_cell_pitch():
    assert PlaneGrid((0, 0, 0), (1, 0, 0), (0, 0, 1), 0.2, 0.1, 4, 4).spacing == pytest.approx(0.05)
    assert PlaneGrid.axis_aligned("xy", 0.0, 0.08, 16).spacing == pytest.approx(0.01)


def test_box_points_are_cell_centred_with_x_fastest():
    g = BoxGrid((0, 0, 0), (0.4, 0.2, 0.3), (4, 2, 3))
    p = g.points()
    assert p.shape == (3, 2, 4, 3) and g.shape == (3, 2, 4)
    np.testing.assert_allclose(p[0, 0, :, 0], [0.05, 0.15, 0.25, 0.35])
    np.testing.assert_allclose(p[0, :, 0, 1], [0.05, 0.15])
    np.testing.assert_allclose(p[:, 0, 0, 2], [0.05, 0.15, 0.25])
    np.testing.assert_allclose(p.reshape(-1, 3)[1], [0.15, 0.05, 0.05])
    assert g.spacing == pytest.approx(0.1)
    # Cell-centred: no sample on a face, and one cell along an axis samples the mid-plane.
    assert (p > g.lower).all() and (p < g.upper).all()
    np.testing.assert_allclose(BoxGrid((-1, -1, 2), (1, 1, 4), (2, 2, 1)).points()[..., 2], 3.0)


def test_box_rejects_empty_or_unsampled_boxes():
    for lower, upper, counts in [
        ((0, 0, 0), (1, 1, 0), (2, 2, 2)),
        ((0, 0, 0), (1, -1, 1), (2, 2, 2)),
        ((0, 0, 0), (1, 1, np.inf), (2, 2, 2)),
        ((0, 0, 0), (1, 1, 1), (2, 0, 2)),
        ((0, 0, 0), (1, 1, 1), (2, 2)),
    ]:
        with pytest.raises(ValueError):
            BoxGrid(lower, upper, counts)


def test_box_keys_identify_content():
    a = BoxGrid((0, 0, 0), (1, 1, 1), (4, 4, 4))
    assert a.key() == BoxGrid((0, 0, 0), (1, 1, 1), (4, 4, 4)).key()
    assert len({a.key(), BoxGrid((0, 0, 0), (1, 1, 1), (4, 4, 5)).key(),
                BoxGrid((0, 0, 0), (1, 1, 1.001), (4, 4, 4)).key(),
                BoxGrid((0, 0, 1e-9), (1, 1, 1), (4, 4, 4)).key()}) == 4


def test_lattice_samples_in_the_copper_are_masked_and_the_rim_is_flagged():
    """What an arrow grid relies on: every lattice sample carries its validity."""
    grid = BoxGrid((-0.06, -0.06, -0.03), (0.06, 0.06, 0.03), (48, 48, 9))
    sample = evaluate([bench_coil()], grid.points())
    x, y, z = np.moveaxis(grid.points(), -1, 0)
    rho = np.hypot(x, y)
    np.testing.assert_array_equal(sample.inside_winding, (rho >= 0.03) & (rho <= 0.05) & (np.abs(z) <= 0.015))
    assert sample.inside_winding.any() and sample.reduced_accuracy.any()
    assert not (sample.inside_winding & sample.reduced_accuracy).any()
    assert np.isfinite(sample.B[~sample.inside_winding]).all()


def test_node_grid_includes_the_faces():
    from fluxlab_engine import NodeGrid

    grid = NodeGrid((-0.02, 0.0, 0.01), (0.02, 0.03, 0.01), (5, 4, 1))
    assert grid.shape == (1, 4, 5) and grid.size == 20
    x, y, z = grid.coordinates()
    np.testing.assert_allclose(x, [-0.02, -0.01, 0.0, 0.01, 0.02], atol=1e-15)
    np.testing.assert_allclose(y, [0.0, 0.01, 0.02, 0.03], atol=1e-15)
    np.testing.assert_allclose(z, [0.01])
    points = grid.points()
    assert points.shape == (1, 4, 5, 3)
    np.testing.assert_allclose(points[0, 3, 1], [-0.01, 0.03, 0.01], atol=1e-15)
    np.testing.assert_allclose(grid.steps, [0.01, 0.01, 0.0], atol=1e-15)
    assert grid.key() == NodeGrid((-0.02, 0.0, 0.01), (0.02, 0.03, 0.01), (5, 4, 1)).key()
    assert grid.key() != NodeGrid((-0.02, 0.0, 0.01), (0.02, 0.03, 0.01), (5, 5, 1)).key()


def test_node_grid_rejects_bad_input():
    from fluxlab_engine import NodeGrid

    with pytest.raises(ValueError):
        NodeGrid((0, 0, 0), (1, 1, 1), (0, 2, 2))
    with pytest.raises(ValueError):
        NodeGrid((0, 0, 0), (1, 1, 0), (2, 2, 2))  # no extent on Z needs a single node there
    with pytest.raises(ValueError):
        NodeGrid((0, 0, 0), (-1, 1, 1), (2, 2, 2))
