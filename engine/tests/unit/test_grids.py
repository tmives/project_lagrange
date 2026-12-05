import numpy as np
import pytest

from fluxlab_engine import BoxGrid, NodeGrid, PlaneGrid, SphereGrid, cube_to_ball, evaluate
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


# --- the lattice of a sphere ---------------------------------------------------------------------------------


def test_the_cube_is_drawn_in_onto_the_ball():
    # The centre, the axes and the diagonals stay where they are; the surface goes to the sphere.
    np.testing.assert_allclose(cube_to_ball(np.zeros(3)), 0.0)
    np.testing.assert_allclose(cube_to_ball(np.array([[0.5, 0, 0], [0, -1, 0], [0, 0, 0.25]])),
                               [[0.5, 0, 0], [0, -1, 0], [0, 0, 0.25]], atol=1e-15)
    np.testing.assert_allclose(cube_to_ball(np.array([1.0, 1.0, 1.0])), np.ones(3) / np.sqrt(3), atol=1e-15)
    np.testing.assert_allclose(cube_to_ball(np.array([-0.5, 0.5, 0.0])), np.array([-0.5, 0.5, 0]) / np.sqrt(2),
                               atol=1e-15)
    rng = np.random.default_rng(5)
    q = rng.uniform(-1, 1, (200, 3))
    share = np.abs(q).max(axis=1)
    np.testing.assert_allclose(np.linalg.norm(cube_to_ball(q), axis=1), share, atol=1e-14)
    # Equal steps along an edge of a face are equal angles seen from the centre.
    edge = cube_to_ball(np.stack([np.ones(9), np.linspace(-1, 1, 9), np.zeros(9)], axis=1))
    angle = np.degrees(np.arctan2(edge[:, 1], edge[:, 0]))
    np.testing.assert_allclose(angle, np.linspace(-45, 45, 9), atol=1e-12)
    # One to one: points apart in the cube stay apart in the ball.
    grid = cube_to_ball(np.stack(np.meshgrid(*[np.linspace(-1, 1, 9)] * 3, indexing="ij"), axis=-1)).reshape(-1, 3)
    gap = np.linalg.norm(grid[:, None] - grid[None], axis=2) + np.eye(len(grid))
    assert gap.min() > 0.5 * 0.25


@pytest.mark.parametrize("n", [3, 5, 7, 9])
def test_sphere_lattice_fills_the_sphere_and_reaches_its_surface(n):
    centre, radius = np.array([0.01, -0.02, 0.03]), 0.04
    grid = SphereGrid(centre, radius, (n, n, n))
    assert grid.shape == (n, n, n) and grid.size == n**3
    points = grid.points()
    assert points.shape == (n, n, n, 3)
    r = np.linalg.norm(points - centre, axis=-1)
    assert r.max() <= radius * (1 + 1e-12)
    # Every node of the outside of the lattice is on the sphere: 6 n^2 - 12 n + 8 of them.
    outer = np.ones((n, n, n), dtype=bool)
    outer[1:-1, 1:-1, 1:-1] = False
    assert outer.sum() == 6 * n * n - 12 * n + 8
    np.testing.assert_allclose(r[outer], radius, rtol=1e-12)
    # The others are on spheres whose radii are evenly spaced.
    shells = np.unique(np.round(r / radius * (n - 1) / 2, 9))
    np.testing.assert_allclose(shells, np.arange((n - 1) // 2 + 1), atol=1e-9)
    # Along the axes the nodes are those of a box lattice.
    middle = n // 2
    np.testing.assert_allclose(points[middle, middle, :, 0], centre[0] + np.linspace(-radius, radius, n), atol=1e-15)
    np.testing.assert_allclose(points[:, middle, middle, 2], centre[2] + np.linspace(-radius, radius, n), atol=1e-15)
    np.testing.assert_allclose(grid.steps, 2 * radius / (n - 1))
    np.testing.assert_allclose(grid.lower, centre - radius)
    np.testing.assert_allclose(grid.upper, centre + radius)
    # Neighbours in index are neighbours in space, nowhere crowded or left far apart.
    step = 2 * radius / (n - 1)
    for axis in range(3):
        spacing = np.linalg.norm(np.diff(points, axis=axis), axis=-1) / step
        assert 0.5 < spacing.min() and spacing.max() < 1.3


def test_sphere_lattice_has_the_symmetry_of_the_cube():
    grid = SphereGrid((0, 0, 0), 0.04, (5, 5, 5))
    p = grid.points()
    np.testing.assert_allclose(p[:, :, ::-1], p * [-1, 1, 1], atol=1e-17)
    np.testing.assert_allclose(p[::-1], p * [1, 1, -1], atol=1e-17)
    # A quarter turn about z.
    np.testing.assert_allclose(np.swapaxes(p, 1, 2)[:, :, ::-1], p[..., [1, 0, 2]] * [1, -1, 1], atol=1e-17)
    # A third of a turn about the diagonal.
    np.testing.assert_allclose(np.transpose(p, (2, 0, 1, 3)), p[..., [2, 0, 1]], atol=1e-17)


def test_a_slice_of_a_sphere_lattice_is_a_lattice_of_a_disc():
    disc = SphereGrid((0, 0, 0.01), 0.03, (7, 5, 1))
    assert disc.shape == (1, 5, 7) and disc.size == 35
    p = disc.points()
    np.testing.assert_allclose(p[..., 2], 0.01)
    r = np.hypot(p[..., 0], p[..., 1])
    rim = np.ones((5, 7), dtype=bool)
    rim[1:-1, 1:-1] = False
    np.testing.assert_allclose(r[0][rim], 0.03, rtol=1e-12)
    assert r[0][~rim].max() < 0.03
    np.testing.assert_allclose(disc.lower, [-0.03, -0.03, 0.01])
    np.testing.assert_allclose(disc.steps, [0.01, 0.015, 0.0])
    # The cut through the centre is the middle layer of the lattice of the sphere.
    full = SphereGrid((0, 0, 0.01), 0.03, (7, 5, 3)).points()
    np.testing.assert_array_equal(p[0], full[1])
    # A line of nodes is a diameter.
    line = SphereGrid((0, 0, 0), 0.03, (1, 4, 1)).points()
    np.testing.assert_allclose(line[0, :, 0], np.stack([np.zeros(4), np.linspace(-0.03, 0.03, 4), np.zeros(4)], 1),
                               atol=1e-17)


def test_sphere_lattice_keys_and_validation():
    a = SphereGrid((0, 0, 0), 0.04, (5, 5, 5))
    assert a.key() == SphereGrid((0, 0, 0), 0.04, (5, 5, 5)).key()
    others = [SphereGrid((0, 0, 0.001), 0.04, (5, 5, 5)), SphereGrid((0, 0, 0), 0.041, (5, 5, 5)),
              SphereGrid((0, 0, 0), 0.04, (5, 5, 7)), NodeGrid((-0.04,) * 3, (0.04,) * 3, (5, 5, 5))]
    assert len({a.key(), *(other.key() for other in others)}) == 5
    assert SphereGrid((0, 0, 0), 0.0, (1, 1, 1)).points().shape == (1, 1, 1, 3)
    for bad in (dict(radius=-0.01), dict(radius=0.0), dict(counts=(5, 0, 5)), dict(counts=(5, 5)),
                dict(center=(0, np.inf, 0)), dict(radius=np.nan)):
        with pytest.raises(ValueError):
            SphereGrid(**{**dict(center=(0, 0, 0), radius=0.04, counts=(5, 5, 5)), **bad})
