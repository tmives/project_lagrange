from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial.transform import Rotation

_Z = np.array([0.0, 0.0, 1.0])


@dataclass(frozen=True, eq=False)
class Pose:
    """Rigid placement of a local frame in the world frame (right-handed, Z up).

    `rotation` maps local vectors to world vectors. For a coil the local +z
    axis is the winding axis (right-hand rule with positive current).
    """

    position: np.ndarray
    rotation: Rotation

    def __post_init__(self) -> None:
        p = np.asarray(self.position, dtype=float).reshape(3)
        if not np.all(np.isfinite(p)):
            raise ValueError("position must be finite")
        object.__setattr__(self, "position", p)

    @classmethod
    def identity(cls) -> Pose:
        return cls(np.zeros(3), Rotation.identity())

    @classmethod
    def from_axis(cls, position, axis) -> Pose:
        """Pose whose local +z points along `axis`.

        Roll about the axis is fixed by the minimal rotation from +z; it is
        irrelevant to the field of an axisymmetric coil.
        """
        a = np.asarray(axis, dtype=float).reshape(3)
        n = np.linalg.norm(a)
        if not np.isfinite(n) or n == 0:
            raise ValueError("axis must be finite and non-zero")
        a = a / n
        # Minimal rotation taking +z to a: about (z x a) = (-a_y, a_x, 0) by
        # the angle between them. Only the exactly (anti)parallel case needs
        # a special branch.
        s = float(np.hypot(a[0], a[1]))
        if s == 0.0:
            rot = Rotation.identity() if a[2] > 0 else Rotation.from_rotvec([np.pi, 0.0, 0.0])
        else:
            rot = Rotation.from_rotvec(np.array([-a[1], a[0], 0.0]) / s * np.arctan2(s, a[2]))
        return cls(position, rot)

    @classmethod
    def from_quat(cls, position, quat_xyzw) -> Pose:
        """Pose from a scalar-last quaternion (x, y, z, w); normalised here."""
        q = np.asarray(quat_xyzw, dtype=float).reshape(4)
        n = np.linalg.norm(q)
        if not np.isfinite(n) or n < 1e-12:
            raise ValueError("orientation quaternion must be finite and non-zero")
        return cls(position, Rotation.from_quat(q / n))

    @property
    def quat_xyzw(self) -> np.ndarray:
        """Scalar-last unit quaternion with w >= 0 (canonical sign)."""
        q = self.rotation.as_quat()
        return -q if q[3] < 0 else q

    @property
    def axis(self) -> np.ndarray:
        return self.rotation.apply(_Z)

    def to_local(self, points: np.ndarray) -> np.ndarray:
        return self.rotation.inv().apply(np.asarray(points, dtype=float) - self.position)

    def to_world(self, points: np.ndarray) -> np.ndarray:
        return self.rotation.apply(np.asarray(points, dtype=float)) + self.position
