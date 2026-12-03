import numpy as np
import pytest

from fluxlab_engine import (
    KEEPOUT_TOLERANCE,
    CircularCoil,
    MagneticSphere,
    Pose,
    Workspace,
    ball_centre_region,
    keepout_box,
    keepout_clearance,
    presets,
    region_grid,
    region_slice,
    winding_box_clearance,
    winding_gap,
)

BALL = MagneticSphere("Ball", (0, 0, 0))


def _coil(position, axis=(0, 0, 1), inner=0.03, outer=0.05, length=0.03):
    return CircularCoil("c", Pose.from_axis(position, axis), inner, outer, length, 200, 1.0)


def test_default_regions_of_the_4_inch_workspace():
    ws = Workspace.cube()
    assert (ws.ball_clearance, ws.coil_keepout) == (0.003, 0.005)
    lower, upper = ball_centre_region(ws, BALL.radius)
    # 50.8 mm less the ball's 6.35 mm radius and 3 mm of clearance.
    np.testing.assert_allclose(upper, 0.04145, atol=1e-15)
    np.testing.assert_allclose(lower, -0.04145, atol=1e-15)
    lower, upper = keepout_box(ws)
    np.testing.assert_allclose(upper, 0.0558, atol=1e-15)
    np.testing.assert_allclose(lower, -0.0558, atol=1e-15)


def test_margins_are_part_of_the_workspace_and_validated():
    ws = Workspace((-0.05, -0.04, 0.0), (0.05, 0.04, 0.06), ball_clearance=0.001, coil_keepout=0.01)
    lower, upper = ball_centre_region(ws, 0.005)
    np.testing.assert_allclose(lower, [-0.044, -0.034, 0.006])
    np.testing.assert_allclose(upper, [0.044, 0.034, 0.054])
    np.testing.assert_allclose(keepout_box(ws)[0], [-0.06, -0.05, -0.01])
    with pytest.raises(ValueError, match="ball clearance"):
        Workspace.cube().__class__((-1, -1, -1), (1, 1, 1), ball_clearance=-0.001)
    with pytest.raises(ValueError, match="keep-out"):
        Workspace((-1, -1, -1), (1, 1, 1), coil_keepout=float("nan"))


def test_a_workspace_too_small_for_the_ball_has_no_region():
    ws = Workspace.cube(0.018)
    with pytest.raises(ValueError, match="no room"):
        ball_centre_region(ws, BALL.radius)
    # Exactly the ball's diameter plus the clearances: a single point.
    ws = Workspace.cube(2 * (BALL.radius + 0.003))
    lower, upper = ball_centre_region(ws, BALL.radius)
    np.testing.assert_allclose(lower, upper, atol=1e-15)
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
    wide = Workspace(cube.workspace.lower, cube.workspace.upper, coil_keepout=0.008)
    np.testing.assert_allclose(keepout_clearance(cube.coils, wide), -0.003, atol=1e-9)


def test_winding_gap():
    a, b = _coil((0, 0, 0)), _coil((0, 0, 0.042))
    assert winding_gap(a, b) == pytest.approx(0.012, abs=1e-12)
    assert winding_gap(a, _coil((0, 0, 0.02))) == 0.0
    # Coils on adjacent faces of the cube: their inner rims are 5.8 mm apart along both axes.
    cube = presets.six_coil_cube().coils
    assert winding_gap(cube[0], cube[2]) == pytest.approx(0.0058 * np.sqrt(2), abs=2e-5)
    assert winding_gap(cube[0], cube[1]) == pytest.approx(0.1116, abs=1e-12)
