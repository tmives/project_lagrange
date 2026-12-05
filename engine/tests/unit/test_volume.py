import numpy as np
import pytest

from fluxlab_engine import Box, Sphere, Workspace


def test_a_box_and_a_sphere_answer_the_same_questions():
    box = Box((-0.03, -0.02, 0.0), (0.03, 0.02, 0.05))
    np.testing.assert_allclose(box.center, [0, 0, 0.025])
    np.testing.assert_allclose(box.size, [0.06, 0.04, 0.05])
    assert box.reach == pytest.approx(np.linalg.norm([0.03, 0.02, 0.025]))
    sphere = Sphere((0.01, 0, -0.02), 0.04)
    np.testing.assert_allclose(sphere.lower, [-0.03, -0.04, -0.06])
    np.testing.assert_allclose(sphere.upper, [0.05, 0.04, 0.02])
    np.testing.assert_allclose(sphere.size, 0.08)
    assert sphere.reach == 0.04

    # Signed distance: negative inside, by the depth below the surface.
    points = np.array([[0, 0, 0.025], [0.04, 0, 0.025], [0.04, 0.03, 0.06], [0.029, 0, 0.025]])
    np.testing.assert_allclose(box.distance(points), [-0.02, 0.01, np.sqrt(3) * 0.01, -0.001], atol=1e-15)
    points = np.array([[0.01, 0, -0.02], [0.01, 0.05, -0.02], [0.01, 0, 0.01]])
    np.testing.assert_allclose(sphere.distance(points), [-0.04, 0.01, -0.01], atol=1e-15)


def test_growing_keeps_the_shape_and_the_centre():
    box = Box((-0.03, -0.02, 0.0), (0.03, 0.02, 0.05)).grown(0.005)
    np.testing.assert_allclose(box.lower, [-0.035, -0.025, -0.005])
    np.testing.assert_allclose(box.upper, [0.035, 0.025, 0.055])
    sphere = Sphere((0.01, 0, -0.02), 0.04).grown(-0.015)
    np.testing.assert_allclose(sphere.center, [0.01, 0, -0.02])
    assert sphere.radius == pytest.approx(0.025)
    # Shrunk to nothing is allowed; past it is not.
    assert Sphere((0, 0, 0), 0.04).grown(-0.04).radius == 0.0
    with pytest.raises(ValueError):
        Sphere((0, 0, 0), 0.04).grown(-0.041)
    with pytest.raises(ValueError):
        Box((0, 0, 0), (0.02, 0.02, 0.02)).grown(-0.011)


@pytest.mark.parametrize("make", [
    lambda: Box((0, 0, 0), (1, np.inf, 1)), lambda: Box((0, 0, 1), (1, 1, 0)),
    lambda: Sphere((0, np.nan, 0), 1.0), lambda: Sphere((0, 0, 0), -1.0), lambda: Sphere((0, 0, 0), np.inf),
])
def test_volumes_that_are_not_volumes_are_refused(make):
    with pytest.raises(ValueError):
        make()


def test_a_workspace_is_a_box_or_a_sphere():
    box = Workspace.cube()
    assert box.shape == "box" and isinstance(box.volume, Box)
    np.testing.assert_allclose(box.size, 0.1016)

    sphere = Workspace.sphere()
    assert sphere.shape == "sphere" and isinstance(sphere.volume, Sphere)
    # The default sphere is the one inside the default cube, with the same margins and grid.
    assert sphere.volume.radius == pytest.approx(0.0508)
    np.testing.assert_allclose(sphere.center, box.center)
    np.testing.assert_allclose(sphere.lower, box.lower)
    np.testing.assert_allclose(sphere.upper, box.upper)
    assert (sphere.grid_spacing, sphere.ball_clearance, sphere.coil_keepout) == (
        box.grid_spacing, box.ball_clearance, box.coil_keepout)

    off = Workspace.sphere((0.01, -0.02, 0.03), 0.04, coil_keepout=0.002)
    np.testing.assert_allclose(off.center, [0.01, -0.02, 0.03])
    np.testing.assert_allclose(off.size, 0.08)

    with pytest.raises(ValueError, match="radius"):
        Workspace.sphere(radius=0.0)
    with pytest.raises(ValueError, match="exceed"):
        Workspace.box((0, 0, 0), (0.1, 0.1, 0.0))
    with pytest.raises(ValueError, match="grid spacing"):
        Workspace.sphere(grid_spacing=0.0)
    with pytest.raises(ValueError, match="keep-out"):
        Workspace.sphere(coil_keepout=-0.001)
