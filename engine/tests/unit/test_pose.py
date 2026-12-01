import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from fluxlab_engine import Pose


@pytest.mark.parametrize("axis", [(0, 0, 1), (0, 0, -1), (1, 0, 0), (0, -1, 0), (1, 2, 3), (-1e-9, 0, -1),
                                  (0, 1e-12, 1), (3e-20, 0, -1)])
def test_from_axis_points_local_z_along_axis(axis):
    pose = Pose.from_axis((1, 2, 3), axis)
    a = np.asarray(axis, dtype=float)
    np.testing.assert_allclose(pose.axis, a / np.linalg.norm(a), rtol=0, atol=1e-15)


def test_from_axis_rejects_zero_and_non_finite():
    with pytest.raises(ValueError):
        Pose.from_axis((0, 0, 0), (0, 0, 0))
    with pytest.raises(ValueError):
        Pose.from_axis((0, 0, 0), (np.nan, 0, 1))
    with pytest.raises(ValueError):
        Pose((np.inf, 0, 0), Rotation.identity())


def test_local_world_round_trip():
    pose = Pose.from_axis((0.1, -0.2, 0.3), (1, 1, 1))
    pts = np.random.default_rng(0).normal(size=(20, 3))
    np.testing.assert_allclose(pose.to_world(pose.to_local(pts)), pts, atol=1e-14)
    np.testing.assert_allclose(pose.to_local(pose.position), 0.0, atol=1e-15)


def test_quaternion_round_trip_is_scalar_last_and_normalised():
    pose = Pose.from_quat((0, 0, 0), (0, 0, 2.0, 2.0))  # 90 deg about z, unnormalised
    np.testing.assert_allclose(pose.rotation.apply([1, 0, 0]), [0, 1, 0], atol=1e-15)
    np.testing.assert_allclose(pose.quat_xyzw, [0, 0, np.sqrt(0.5), np.sqrt(0.5)], atol=1e-15)
    again = Pose.from_quat(pose.position, pose.quat_xyzw)
    np.testing.assert_allclose(again.rotation.as_matrix(), pose.rotation.as_matrix(), atol=1e-15)


def test_quaternion_sign_is_canonical():
    q = Pose.from_quat((0, 0, 0), (0.5, 0.5, 0.5, -0.5)).quat_xyzw
    assert q[3] >= 0
    np.testing.assert_allclose(q, [-0.5, -0.5, -0.5, 0.5])


def test_from_quat_rejects_zero():
    with pytest.raises(ValueError):
        Pose.from_quat((0, 0, 0), (0, 0, 0, 0))
