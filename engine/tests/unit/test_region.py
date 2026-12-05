import numpy as np
import pytest

from fluxlab_engine import (
    KEEPOUT_TOLERANCE,
    Box,
    CircularCoil,
    MagneticSphere,
    Pose,
    Sphere,
    SphereGrid,
    Workspace,
    ball_centre_region,
    keepout_clearance,
    keepout_region,
    presets,
    region_grid,
    region_slice,
    winding_box_clearance,
    winding_clearance_to,
    winding_gap,
    winding_sphere_clearance,
)

BALL = MagneticSphere("Ball", (0, 0, 0))


def _coil(position, axis=(0, 0, 1), inner=0.03, outer=0.05, length=0.03):
    return CircularCoil("c", Pose.from_axis(position, axis), inner, outer, length, 200, 1.0)


def test_default_regions_of_the_4_inch_workspace():
    ws = Workspace.cube()
    assert (ws.ball_clearance, ws.coil_keepout) == (0.003, 0.005)
    region = ball_centre_region(ws, BALL.radius)
    assert isinstance(region, Box)
    # 50.8 mm less the ball's 6.35 mm radius and 3 mm of clearance.
    np.testing.assert_allclose(region.upper, 0.04145, atol=1e-15)
    np.testing.assert_allclose(region.lower, -0.04145, atol=1e-15)
    keepout = keepout_region(ws)
    assert isinstance(keepout, Box)
    np.testing.assert_allclose(keepout.upper, 0.0558, atol=1e-15)
    np.testing.assert_allclose(keepout.lower, -0.0558, atol=1e-15)


def test_margins_are_part_of_the_workspace_and_validated():
    ws = Workspace.box((-0.05, -0.04, 0.0), (0.05, 0.04, 0.06), ball_clearance=0.001, coil_keepout=0.01)
    region = ball_centre_region(ws, 0.005)
    np.testing.assert_allclose(region.lower, [-0.044, -0.034, 0.006])
    np.testing.assert_allclose(region.upper, [0.044, 0.034, 0.054])
    np.testing.assert_allclose(keepout_region(ws).lower, [-0.06, -0.05, -0.01])
    with pytest.raises(ValueError, match="ball clearance"):
        Workspace.box((-1, -1, -1), (1, 1, 1), ball_clearance=-0.001)
    with pytest.raises(ValueError, match="keep-out"):
        Workspace.box((-1, -1, -1), (1, 1, 1), coil_keepout=float("nan"))


def test_a_workspace_too_small_for_the_ball_has_no_region():
    ws = Workspace.cube(0.018)
    with pytest.raises(ValueError, match="no room"):
        ball_centre_region(ws, BALL.radius)
    # Exactly the ball's diameter plus the clearances: a single point.
    ws = Workspace.cube(2 * (BALL.radius + 0.003))
    region = ball_centre_region(ws, BALL.radius)
    np.testing.assert_allclose(region.lower, region.upper, atol=1e-15)
    assert region_grid(ws, BALL.radius, (5, 5, 5)).size == 1


def test_region_grid_and_slice():
    ws = Workspace.cube()
    grid = region_grid(ws, BALL.radius, (5, 3, 2))
    assert grid.shape == (2, 3, 5)
    points = grid.points()
    np.testing.assert_allclose(points[0, 0, 0], [-0.04145] * 3, atol=1e-15)
    np.testing.assert_allclose(points[-1, -1, -1], [0.04145] * 3, atol=1e-15)

    cut = region_slice(ws, BALL.radius, "y", 0.01, (7, 5))
    assert cut.shape == (5, 1, 7)
    points = cut.points()
    np.testing.assert_allclose(points[..., 1], 0.01)
    np.testing.assert_allclose(points[0, 0, :, 0], np.linspace(-0.04145, 0.04145, 7), atol=1e-15)
    np.testing.assert_allclose(points[:, 0, 0, 2], np.linspace(-0.04145, 0.04145, 5), atol=1e-15)
    assert region_slice(ws, BALL.radius, "x", 0.0, (4, 6)).shape == (6, 4, 1)
    assert region_slice(ws, BALL.radius, "z", 0.04145, (4, 6)).shape == (1, 6, 4)

    with pytest.raises(ValueError, match="does not cut"):
        region_slice(ws, BALL.radius, "z", 0.045, (5, 5))
    with pytest.raises(ValueError, match="normal"):
        region_slice(ws, BALL.radius, "w", 0.0, (5, 5))


@pytest.mark.parametrize("gap", [0.004, 0.0, -0.0025])
def test_clearance_of_a_coil_facing_a_box(gap):
    # Coil above a box wider than it is, its near face `gap` from the box's top.
    coil = _coil((0.002, -0.003, 0.05 + gap + 0.015), axis=(0, 0, -1))
    clearance = winding_box_clearance(coil, (-0.08, -0.08, -0.05), (0.08, 0.08, 0.05))
    assert clearance == pytest.approx(gap, abs=1e-12)


def test_clearance_of_a_box_through_the_bore():
    # A bar of 20 mm x 20 mm through a 30 mm bore: the corners come within 30 - 10 sqrt(2) of the copper.
    coil = _coil((0, 0, 0))
    clearance = winding_box_clearance(coil, (-0.01, -0.01, -0.2), (0.01, 0.01, 0.2))
    assert clearance == pytest.approx(0.03 - 0.01 * np.sqrt(2), abs=1e-9)
    # Turned by any angle about its axis the coil is the same solid.
    turned = CircularCoil("c", Pose.from_quat((0, 0, 0), (0, 0, np.sin(0.2), np.cos(0.2))), 0.03, 0.05, 0.03, 200, 1.0)
    assert winding_box_clearance(turned, (-0.01, -0.01, -0.2), (0.01, 0.01, 0.2)) == pytest.approx(clearance, abs=1e-9)


def test_clearance_beside_and_inside_the_copper():
    coil = _coil((0, 0, 0))
    # A box beside the coil: 7 mm from the outer cylinder.
    assert winding_box_clearance(coil, (0.057, -0.01, -0.01), (0.09, 0.01, 0.01)) == pytest.approx(0.007, abs=1e-9)
    # A small box wholly inside the copper touches no surface of the winding: still not clear.
    assert winding_box_clearance(coil, (0.038, -0.002, -0.002), (0.042, 0.002, 0.002)) < 0
    # A box at an edge of a tilted coil: the distance is to the rim.
    tilted = _coil((0, 0, 0), axis=(1, 0, 1))
    rim = np.array([0.05, 0.0, 0.015])  # a point of the outer rim in the coil's frame, on its local x axis
    world = tilted.pose.to_world(rim)
    corner = world + 0.004 * np.array([1.0, 0.0, 1.0]) / np.sqrt(2) * np.sign(world @ [1.0, 0.0, 1.0])
    box_lower = np.minimum(corner, corner + [0.05, 0.0, 0.05]) - [0.0, 0.05, 0.0]
    box_upper = np.maximum(corner, corner + [0.05, 0.0, 0.05]) + [0.0, 0.05, 0.0]
    assert 0 < winding_box_clearance(tilted, box_lower, box_upper) <= 0.004 + 1e-9


def test_presets_stand_at_the_keepout():
    for scene in (presets.six_coil_cube(), presets.eight_coil_corners()):
        clearance = keepout_clearance(scene.coils, scene.workspace)
        assert clearance.shape == (len(scene.coils),)
        # They touch it: neither inside nor with room to spare.
        assert np.all(np.abs(clearance) < KEEPOUT_TOLERANCE)
    # A larger margin puts every coil of the cube inside the keep-out by the difference.
    cube = presets.six_coil_cube()
    wide = Workspace.box(cube.workspace.lower, cube.workspace.upper, coil_keepout=0.008)
    np.testing.assert_allclose(keepout_clearance(cube.coils, wide), -0.003, atol=1e-9)


def test_winding_gap():
    a, b = _coil((0, 0, 0)), _coil((0, 0, 0.042))
    assert winding_gap(a, b) == pytest.approx(0.012, abs=1e-12)
    assert winding_gap(a, _coil((0, 0, 0.02))) == 0.0
    # Coils on adjacent faces of the cube: their inner rims are 5.8 mm apart along both axes.
    cube = presets.six_coil_cube().coils
    assert winding_gap(cube[0], cube[2]) == pytest.approx(0.0058 * np.sqrt(2), abs=2e-5)
    assert winding_gap(cube[0], cube[1]) == pytest.approx(0.1116, abs=1e-12)


# --- a spherical workspace -----------------------------------------------------------------------------------


def test_regions_of_a_sphere_are_spheres_about_its_centre():
    ws = Workspace.sphere((0.01, 0, -0.02))
    region = ball_centre_region(ws, BALL.radius)
    assert isinstance(region, Sphere)
    np.testing.assert_allclose(region.center, [0.01, 0, -0.02])
    # 50.8 mm less the ball's 6.35 mm radius and 3 mm of clearance.
    assert region.radius == pytest.approx(0.04145, abs=1e-15)
    keepout = keepout_region(ws)
    assert isinstance(keepout, Sphere) and keepout.radius == pytest.approx(0.0558, abs=1e-15)
    np.testing.assert_allclose(keepout.center, ws.center)

    with pytest.raises(ValueError, match="no room.*diameter"):
        ball_centre_region(Workspace.sphere(radius=0.009), BALL.radius)
    # Exactly the ball's radius plus the clearance: a single point.
    point = Workspace.sphere(radius=BALL.radius + 0.003)
    assert ball_centre_region(point, BALL.radius).radius == pytest.approx(0.0, abs=1e-18)
    assert region_grid(point, BALL.radius, (5, 5, 5)).size == 1
    assert region_slice(point, BALL.radius, "z", 0.0, (5, 5)).size == 1


def test_region_grid_and_slice_of_a_sphere():
    ws = Workspace.sphere()
    grid = region_grid(ws, BALL.radius, (5, 3, 7))
    assert isinstance(grid, SphereGrid) and grid.shape == (7, 3, 5)
    points = grid.points()
    assert np.linalg.norm(points, axis=-1).max() <= 0.04145 * (1 + 1e-12)
    np.testing.assert_allclose(points[3, 1, [0, -1]], [[-0.04145, 0, 0], [0.04145, 0, 0]], atol=1e-15)

    # A cut off the centre is a smaller disc, its outer nodes on the circle where the plane meets the sphere.
    cut = region_slice(ws, BALL.radius, "y", 0.02, (7, 5))
    assert isinstance(cut, SphereGrid) and cut.shape == (5, 1, 7)
    points = cut.points()
    np.testing.assert_allclose(points[..., 1], 0.02)
    rim = np.sqrt(0.04145**2 - 0.02**2)
    np.testing.assert_allclose(np.linalg.norm(points[0, 0], axis=-1), 0.04145, rtol=1e-12)
    np.testing.assert_allclose(points[2, 0, [0, -1]], [[-rim, 0.02, 0], [rim, 0.02, 0]], atol=1e-15)
    assert np.linalg.norm(points, axis=-1).max() <= 0.04145 * (1 + 1e-12)
    assert region_slice(ws, BALL.radius, "x", 0.0, (4, 6)).shape == (6, 4, 1)
    # The cut through the centre is the middle layer of the lattice of the region.
    np.testing.assert_array_equal(region_slice(ws, BALL.radius, "z", 0.0, (7, 7)).points()[0],
                                  region_grid(ws, BALL.radius, (7, 7, 7)).points()[3])
    # At the pole the cut is a point.
    assert region_slice(ws, BALL.radius, "z", 0.04145, (4, 6)).size == 1
    with pytest.raises(ValueError, match="does not cut"):
        region_slice(ws, BALL.radius, "z", 0.045, (5, 5))


def _surface(coil, n=40000, seed=0):
    """Random points on the surface of a coil's winding."""
    rng = np.random.default_rng(seed)
    a, b, h = coil.inner_radius, coil.outer_radius, coil.length / 2
    phi = rng.uniform(0, 2 * np.pi, n)
    t = rng.uniform(0, 1, n)
    part = rng.integers(0, 4, n)
    rho = np.select([part == 0, part == 1], [a, b], default=a + (b - a) * t)
    z = np.select([part == 0, part == 1, part == 2], [h * (2 * t - 1), h * (2 * t - 1), h], default=-h)
    return coil.pose.to_world(np.stack([rho * np.cos(phi), rho * np.sin(phi), z], axis=1))


@pytest.mark.parametrize("position,axis", [
    ((0, 0, 0.09), (0, 0, -1)),  # facing the sphere
    ((0.07, 0.05, 0.02), (1, 0.3, -0.5)),  # tilted, to one side
    ((0, 0, 0.01), (0, 0, 1)),  # the sphere in the bore
    ((0.02, 0.01, 0.0), (0.2, 1, 0)),  # a small sphere through the bore, off its axis
])
def test_clearance_of_a_coil_to_a_sphere_is_the_distance_of_its_surface(position, axis):
    coil = _coil(position, axis)
    centre, radius = np.array([0.004, -0.003, 0.002]), 0.012
    clearance = winding_sphere_clearance(coil, centre, radius)
    sampled = (np.linalg.norm(_surface(coil) - centre, axis=1) - radius).min()
    assert clearance <= sampled + 1e-12 and clearance == pytest.approx(sampled, abs=5e-4)
    assert winding_clearance_to(coil, Sphere(centre, radius)) == clearance
    # A larger sphere about the same centre is that much closer.
    assert winding_sphere_clearance(coil, centre, radius + 0.003) == pytest.approx(clearance - 0.003, abs=1e-15)


def test_clearance_to_a_sphere_in_closed_form():
    # A coil facing the sphere on its own axis: the sphere bulges toward the bore, and the inner rim is nearest.
    coil = _coil((0, 0, 0.09), axis=(0, 0, -1))
    assert winding_sphere_clearance(coil, (0, 0, 0), 0.0558) == pytest.approx(np.hypot(0.03, 0.075) - 0.0558,
                                                                               abs=1e-15)
    # A sphere under the copper: the flat face is nearest.
    assert winding_sphere_clearance(coil, (0.04, 0, 0), 0.0558) == pytest.approx(0.075 - 0.0558, abs=1e-15)
    # The sphere in the bore, wider than it: the inner rim is nearest, and the sphere reaches into the copper.
    ring = _coil((0, 0, 0), inner=0.03, length=0.02)
    assert winding_sphere_clearance(ring, (0, 0, 0), 0.02) == pytest.approx(0.01, abs=1e-15)
    assert winding_sphere_clearance(ring, (0, 0, 0), 0.034) == pytest.approx(-0.004, abs=1e-15)
    # A sphere whose centre is in the copper: deeper inside than its radius.
    assert winding_sphere_clearance(ring, (0.04, 0, 0), 0.002) == pytest.approx(-0.012, abs=1e-15)


def test_presets_around_a_sphere_stand_around_its_bounding_cube():
    sphere = Workspace.sphere()
    for build in (presets.six_coil_cube, presets.eight_coil_corners):
        around_sphere, around_cube = build(workspace=sphere).coils, build().coils
        for a, b in zip(around_sphere, around_cube, strict=True):
            np.testing.assert_array_equal(a.pose.position, b.pose.position)
            np.testing.assert_array_equal(a.axis, b.axis)
        # Clear of the sphere's keep-out, with room to spare: the cube's corners are not there.
        assert np.all(keepout_clearance(around_sphere, sphere) > 0.005)
    # A coil of the cube faces the sphere on its own axis, where the sphere bulges toward the bore.
    cube = presets.six_coil_cube(workspace=sphere).coils
    near_face = 0.0508 + 0.005
    np.testing.assert_allclose(keepout_clearance(cube, sphere), np.hypot(cube[0].inner_radius, near_face) - 0.0558,
                               atol=1e-12)
