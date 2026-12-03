import numpy as np
import pytest
from scipy.constants import mu_0

from fluxlab_engine import DEFAULT_GRAVITY, STANDARD_GRAVITY, MagneticSphere, Scene, presets


def test_moment_and_mass_follow_from_size_or_are_given():
    ball = MagneticSphere("b", (0.01, 0.02, 0.03), diameter=0.02, remanence=1.2, density=7400.0)
    volume = np.pi * 0.02**3 / 6
    assert ball.radius == 0.01
    assert ball.volume == pytest.approx(volume, rel=1e-15)
    assert ball.moment == pytest.approx(1.2 * volume / mu_0, rel=1e-15)
    assert ball.mass == pytest.approx(7400.0 * volume, rel=1e-15)

    measured = MagneticSphere("b", (0, 0, 0), measured_moment=0.9, measured_mass=0.0075)
    assert measured.moment == 0.9 and measured.mass == 0.0075
    assert measured.lift_gradient() == pytest.approx(0.0075 * STANDARD_GRAVITY / 0.9, rel=1e-15)


def test_weight_follows_the_gravity_vector():
    ball = MagneticSphere("b", (0, 0, 0), measured_mass=0.01)
    assert DEFAULT_GRAVITY == (0.0, 0.0, -9.80665)
    np.testing.assert_allclose(ball.weight(), [0, 0, -0.0980665], rtol=1e-15)
    np.testing.assert_allclose(ball.weight((0, -9.81, 0)), [0, -0.0981, 0], rtol=1e-15)


def test_direction_is_normalised_and_none_means_free():
    assert MagneticSphere("b", (0, 0, 0)).is_free
    fixed = MagneticSphere("b", (0, 0, 0), moment_direction=(0, 3, 4))
    assert not fixed.is_free
    np.testing.assert_allclose(fixed.moment_direction, [0, 0.6, 0.8], rtol=1e-15)


@pytest.mark.parametrize("kwargs", [
    {"diameter": 0.0}, {"diameter": -0.01}, {"remanence": 0.0}, {"density": float("nan")},
    {"measured_moment": 0.0}, {"measured_mass": -1.0}, {"moment_direction": (0, 0, 0)},
    {"moment_direction": (0, float("inf"), 0)}, {"position": (0, float("nan"), 0)},
])
def test_invalid_spheres_are_rejected(kwargs):
    with pytest.raises(ValueError):
        MagneticSphere("b", **{"position": (0, 0, 0), **kwargs})


def test_scene_carries_an_optional_target():
    assert Scene(()).target is None
    scene = presets.coil_above_ball()
    assert isinstance(scene.target, MagneticSphere)
    assert presets.PRESETS["coil-above-ball"].name == "Coil above a ball"
