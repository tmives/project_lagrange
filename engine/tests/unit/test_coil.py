import numpy as np
import pytest

from fluxlab_engine import CircularCoil, Pose, Scene, Workspace


def _coil(**kw):
    base = dict(name="c", pose=Pose.identity(), inner_radius=0.03, outer_radius=0.05, length=0.03, turns=200,
                current=3.0)
    return CircularCoil(**{**base, **kw})


@pytest.mark.parametrize("bad", [
    dict(inner_radius=0.0),
    dict(inner_radius=-0.01),
    dict(inner_radius=0.06),
    dict(length=-0.001),
    dict(turns=0),
    dict(polarity=0),
    dict(polarity=2),
    dict(current=float("nan")),
    dict(outer_radius=float("inf")),
])
def test_invalid_coils_are_rejected(bad):
    with pytest.raises(ValueError):
        _coil(**bad)


def test_ampere_turns_and_drive():
    c = _coil(polarity=-1)
    assert c.ampere_turns == -600.0
    assert c.active_ampere_turns == -600.0
    off = c.with_drive(enabled=False)
    assert off.ampere_turns == -600.0 and off.active_ampere_turns == 0.0
    assert off.pose is c.pose and off.inner_radius == c.inner_radius
    assert c.with_drive(current=1.0, polarity=1).ampere_turns == 200.0


def test_unit_drive_carries_one_ampere_turn():
    u = _coil(polarity=-1, enabled=False).unit_drive()
    assert u.ampere_turns == 1.0 and u.enabled


def test_degenerate_shapes():
    assert CircularCoil.filament("f", (0, 0, 0), (0, 0, 1), 0.05).is_filament
    assert not _coil(inner_radius=0.05).is_filament  # sheet
    assert not _coil(length=0.0).is_filament  # pancake
    assert _coil().mean_radius == pytest.approx(0.04)


def test_from_diameters():
    c = CircularCoil.from_diameters("c", (0, 0, 0), (1, 0, 0), 0.06, 0.10, 0.03, 200, 3.0)
    assert (c.inner_radius, c.outer_radius) == (0.03, 0.05)
    np.testing.assert_allclose(c.axis, [1, 0, 0], atol=1e-15)


def test_default_workspace_is_a_4_inch_cube_at_the_origin():
    ws = Workspace.cube()
    np.testing.assert_allclose(ws.size, 0.1016)
    np.testing.assert_allclose(ws.center, 0.0, atol=1e-18)
    assert ws.grid_spacing == 0.0127
    assert Scene((_coil(),)).workspace.size[0] == pytest.approx(0.1016)


@pytest.mark.parametrize("lower,upper,spacing", [
    ((0, 0, 0), (1, 1, 0), 0.01),
    ((0, 0, 0), (1, 1, -1), 0.01),
    ((0, 0, 0), (1, 1, 1), 0.0),
    ((0, 0, 0), (1, np.nan, 1), 0.01),
])
def test_invalid_workspaces_are_rejected(lower, upper, spacing):
    with pytest.raises(ValueError):
        Workspace.box(lower, upper, spacing)
