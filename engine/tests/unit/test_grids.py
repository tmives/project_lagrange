import numpy as np
import pytest

from fluxlab_engine import PlaneGrid
from fluxlab_engine.analysis.grids import points_key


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
