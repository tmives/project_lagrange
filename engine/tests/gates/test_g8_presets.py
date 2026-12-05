"""Gate G8: each preset's characteristic quantity.

References are on-axis closed forms of the thick (uniform-J) coil, summed
over the coils of the preset, and symmetry (exact nulls). Tolerances: 1e-6
relative against closed forms (adaptive default measured 1e-7 on axis); nulls
at 1e-12 of a single coil's centre field (cancellation to rounding).
"""

import numpy as np
import pytest

from fluxlab_engine import field_B
from fluxlab_engine import presets as P
from fluxlab_engine.model.scene import DEFAULT_WORKSPACE_SIZE
from fluxlab_engine.reference import analytic as ref
from helpers import numerical_jacobian

T = P.DEFAULT_TEMPLATE
B_SINGLE = ref.thick_coil_on_axis_Bz(0.0, T.inner_radius, T.outer_radius, T.length, T.turns, T.current)


def _on_axis(distance, sign=1.0):
    """Closed-form axial field of one template coil at `distance` along its axis."""
    return sign * ref.thick_coil_on_axis_Bz(distance, T.inner_radius, T.outer_radius, T.length, T.turns, T.current)


def _closed_form_dBz_dz(z_coil, h=1e-5):
    """d/dz of the template coil's on-axis closed form, evaluated at the origin for a coil centred at z_coil."""
    return (_on_axis(h - z_coil) - _on_axis(-h - z_coil)) / (2 * h)


@pytest.mark.parametrize("preset_id", sorted(P.PRESETS))
def test_every_preset_uses_the_4_inch_workspace_and_placeholder_coils(preset_id):
    scene = P.build_preset(preset_id)
    np.testing.assert_allclose(scene.workspace.size, DEFAULT_WORKSPACE_SIZE)
    assert DEFAULT_WORKSPACE_SIZE == 4 * 0.0254
    np.testing.assert_allclose(scene.workspace.center, 0.0, atol=1e-15)
    for coil in scene.coils:
        assert (coil.inner_radius, coil.outer_radius, coil.length) == (0.03, 0.05, 0.03)
        assert abs(coil.current) <= 5.0


def test_preset_ids():
    assert set(P.PRESETS) == {
        "single", "opposing-pair", "helmholtz", "anti-helmholtz", "six-coil-cube", "eight-coil-corners",
        "coil-above-ball"
    }


def test_single_coil_centre_field():
    scene = P.single_coil()
    assert len(scene.coils) == 1
    b = field_B(scene.coils, [0, 0, 0])
    assert b[2] == pytest.approx(B_SINGLE, rel=1e-6)
    assert abs(b[0]) < 1e-18 and abs(b[1]) < 1e-18


def test_opposing_pair_null_and_gradient():
    scene = P.opposing_pair()
    a, b = scene.coils
    d = a.pose.position[2]
    assert d == pytest.approx(DEFAULT_WORKSPACE_SIZE / 2 + P.DEFAULT_GAP + T.length / 2)
    np.testing.assert_allclose(a.axis, [0, 0, -1], atol=1e-15)
    np.testing.assert_allclose(b.axis, [0, 0, 1], atol=1e-15)
    assert np.linalg.norm(field_B(scene.coils, [0, 0, 0])) < 1e-12 * B_SINGLE
    jac = numerical_jacobian(scene.coils, np.zeros((1, 3)))[0]
    # Upper coil (axis -z) contributes -Bz, lower coil +Bz.
    expected = -_closed_form_dBz_dz(d) + _closed_form_dBz_dz(-d)
    assert jac[2, 2] == pytest.approx(expected, rel=1e-6)
    assert jac[0, 0] == pytest.approx(-jac[2, 2] / 2, rel=1e-6)
    assert jac[1, 1] == pytest.approx(-jac[2, 2] / 2, rel=1e-6)


def test_helmholtz_centre_field_and_flatness():
    scene = P.helmholtz()
    a, b = scene.coils
    assert a.pose.position[2] - b.pose.position[2] == pytest.approx(T.mean_radius)
    half = T.mean_radius / 2
    b0 = field_B(scene.coils, [0, 0, 0])[2]
    assert b0 == pytest.approx(_on_axis(-half) + _on_axis(half), rel=1e-6)
    # Odd derivatives vanish by symmetry: the field is even in z about the centre.
    z = 0.004
    up, down = field_B(scene.coils, [[0, 0, z], [0, 0, -z]])[:, 2]
    assert up == pytest.approx(down, rel=1e-12)
    # The pair is flatter than a single coil of the same winding: the thick
    # winding only approximates the filament Helmholtz condition.
    single_drop = 1 - _on_axis(z) / _on_axis(0.0)
    assert 0 <= 1 - up / b0 < 0.5 * single_drop


def test_anti_helmholtz_null_and_gradient():
    scene = P.anti_helmholtz()
    half = T.mean_radius / 2
    assert [c.polarity for c in scene.coils] == [1, -1]
    assert np.linalg.norm(field_B(scene.coils, [0, 0, 0])) < 1e-12 * B_SINGLE
    jac = numerical_jacobian(scene.coils, np.zeros((1, 3)))[0]
    expected = _closed_form_dBz_dz(half) - _closed_form_dBz_dz(-half)
    assert expected > 0
    assert jac[2, 2] == pytest.approx(expected, rel=1e-6)
    assert jac[0, 0] == pytest.approx(-jac[2, 2] / 2, rel=1e-6)


def test_cube_geometry_axes_toward_centre():
    scene = P.six_coil_cube()
    assert [c.name for c in scene.coils] == ["X+", "X-", "Y+", "Y-", "Z+", "Z-"]
    d = DEFAULT_WORKSPACE_SIZE / 2 + P.DEFAULT_GAP + T.length / 2
    for coil in scene.coils:
        assert np.linalg.norm(coil.pose.position) == pytest.approx(d)
        np.testing.assert_allclose(coil.axis, -coil.pose.position / d, atol=1e-15)


def test_cube_gradient_mode_is_a_null_with_maxwell_gradient():
    scene = P.six_coil_cube(drive_mode="gradient")
    assert all(c.enabled and c.polarity == 1 for c in scene.coils)
    assert np.linalg.norm(field_B(scene.coils, [0, 0, 0])) < 1e-12 * B_SINGLE
    jac = numerical_jacobian(scene.coils, np.zeros((1, 3)))[0]
    # By cubic symmetry the three diagonal gradients are equal, and div B = 0 makes them all zero.
    scale = abs(_closed_form_dBz_dz(scene.coils[4].pose.position[2]))
    assert np.max(np.abs(jac)) < 1e-6 * scale


@pytest.mark.parametrize("axis,mode", [(0, "uniform_x"), (1, "uniform_y"), (2, "uniform_z")])
def test_cube_uniform_modes(axis, mode):
    scene = P.six_coil_cube(drive_mode=mode)
    enabled = [c.enabled for c in scene.coils]
    assert enabled == [k // 2 == axis for k in range(6)]
    d = scene.coils[2 * axis].pose.position[axis]
    b = field_B(scene.coils, [0, 0, 0])
    expected = np.zeros(3)
    expected[axis] = 2 * _on_axis(d)
    np.testing.assert_allclose(b, expected, rtol=1e-6, atol=1e-12 * B_SINGLE)
    assert b[axis] > 0


def test_cube_rejects_intersecting_windings():
    with pytest.raises(ValueError, match="intersect"):
        P.six_coil_cube(gap=-0.01)


def test_corner_coils_geometry():
    scene = P.eight_coil_corners()
    assert [c.name for c in scene.coils] == ["X+Y+Z+", "X-Y+Z+", "X-Y-Z+", "X+Y-Z+",
                                            "X+Y+Z-", "X-Y+Z-", "X-Y-Z-", "X+Y-Z-"]
    # The corner of the box that the windings keep clear reaches into the bore until its three edges meet the
    # inner rim: the near face is sqrt(3) (half + gap) - inner radius / sqrt(2) from the centre.
    half = DEFAULT_WORKSPACE_SIZE / 2 + P.DEFAULT_GAP
    d = np.sqrt(3) * half - T.inner_radius / np.sqrt(2) + T.length / 2
    for coil in scene.coils:
        assert np.linalg.norm(coil.pose.position) == pytest.approx(d, abs=1e-9)
        np.testing.assert_allclose(coil.axis, -coil.pose.position / d, atol=1e-9)
        assert np.all(np.sign(coil.pose.position) == [1 if s == "+" else -1 for s in coil.name[1::2]])
    assert all(c.enabled and c.polarity == 1 for c in scene.coils)
    assert scene.target is None
    # Equal currents toward the centre: a null there.
    assert np.linalg.norm(field_B(scene.coils, [0, 0, 0])) < 1e-12 * B_SINGLE


def test_corner_coils_follow_the_workspace_and_reject_intersecting_windings():
    from fluxlab_engine import Workspace, winding_box_clearance, winding_gap

    ws = Workspace.box((-0.07, -0.06, -0.05), (0.07, 0.06, 0.05))
    scene = P.eight_coil_corners(workspace=ws, gap=0.002)
    for coil in scene.coils:
        assert abs(winding_box_clearance(coil, ws.lower - 0.002, ws.upper + 0.002)) < 1e-7
    assert min(winding_gap(scene.coils[0], other) for other in scene.coils[1:]) > 0
    with pytest.raises(ValueError, match="intersect"):
        P.eight_coil_corners(workspace=Workspace.cube(0.04))
    with pytest.raises(ValueError, match="gap"):
        P.eight_coil_corners(gap=-0.001)


def test_unknown_preset_and_drive_mode():
    with pytest.raises(KeyError):
        P.build_preset("nope")
    with pytest.raises(ValueError):
        P.build_preset("single", drive_mode="gradient")
    with pytest.raises(ValueError):
        P.build_preset("six-coil-cube", drive_mode="nope")
