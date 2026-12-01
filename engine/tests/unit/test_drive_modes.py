import numpy as np
import pytest

from fluxlab_engine import field_B
from fluxlab_engine import presets as P
from helpers import bench_coil


def test_drive_mode_changes_only_polarity_and_enabled():
    coils = P.six_coil_cube().coils
    for mode in P.DRIVE_MODES:
        driven = P.apply_drive_mode(coils, mode)
        for before, after in zip(coils, driven, strict=True):
            assert after.pose is before.pose and after.name == before.name
            assert (after.inner_radius, after.outer_radius, after.length) == \
                (before.inner_radius, before.outer_radius, before.length)
            assert (after.turns, after.current) == (before.turns, before.current)


def test_modes_can_be_switched_back_and_forth():
    coils = P.six_coil_cube().coils
    there = P.apply_drive_mode(coils, "uniform_y")
    back = P.apply_drive_mode(there, "gradient")
    assert [(c.polarity, c.enabled) for c in back] == [(c.polarity, c.enabled) for c in coils]


def test_gradient_mode_follows_geometry_not_names():
    """A coil whose axis points away from the centre gets polarity -1, so its field still points inward."""
    coils = list(P.six_coil_cube().coils)
    flipped = bench_coil(coils[0].pose.position, -coils[0].axis)
    coils[0] = flipped
    driven = P.apply_drive_mode(coils, "gradient")
    assert driven[0].polarity == -1 and all(c.polarity == 1 for c in driven[1:])
    assert np.linalg.norm(field_B(driven, [0, 0, 0])) < 1e-15


def test_uniform_mode_follows_geometry_on_an_edited_scene():
    pair = P.helmholtz().coils
    reversed_upper = bench_coil(pair[0].pose.position, (0, 0, -1))
    driven = P.apply_drive_mode([reversed_upper, pair[1]], "uniform_z")
    assert [c.polarity for c in driven] == [-1, 1]
    np.testing.assert_allclose(field_B(driven, [0, 0, 0]), field_B(pair, [0, 0, 0]), rtol=1e-12, atol=1e-16)


def test_undefined_modes_are_rejected():
    with pytest.raises(ValueError, match="gradient"):
        P.apply_drive_mode(P.single_coil().coils, "gradient")  # coil at the centre
    with pytest.raises(ValueError, match="gradient"):
        P.apply_drive_mode([bench_coil((0.1, 0, 0), (0, 0, 1))], "gradient")  # axis perpendicular
    with pytest.raises(ValueError, match="axis along X"):
        P.apply_drive_mode(P.helmholtz().coils, "uniform_x")
    with pytest.raises(ValueError, match="unknown drive mode"):
        P.apply_drive_mode(P.helmholtz().coils, "rotating")


def test_gradient_centre_can_be_moved():
    coils = [bench_coil((0, 0, 0.3)), bench_coil((0, 0, 0.1))]
    driven = P.apply_drive_mode(coils, "gradient", center=(0, 0, 0.2))
    assert [c.polarity for c in driven] == [-1, 1]
