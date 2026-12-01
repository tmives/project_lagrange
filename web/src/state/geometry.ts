// Small vector/quaternion helpers for editing and drawing coils. This is
// placement geometry, not field physics: the server validates and normalises
// whatever is sent.
import type { Quat, Vec3 } from "../api/types";

export function norm(v: Vec3): number {
  return Math.hypot(v[0], v[1], v[2]);
}

export function normalize(v: Vec3): Vec3 | null {
  const n = norm(v);
  if (!Number.isFinite(n) || n === 0) return null;
  return [v[0] / n, v[1] / n, v[2] / n];
}

/** World direction of a coil's axis: its orientation applied to local +z. */
export function axisFromQuat([x, y, z, w]: Quat): Vec3 {
  const n2 = x * x + y * y + z * z + w * w;
  const s = n2 > 0 ? 2 / n2 : 0;
  return [s * (x * z + w * y), s * (y * z - w * x), 1 - s * (x * x + y * y)];
}

/**
 * Scalar-last quaternion of the minimal rotation taking +z to `axis`
 * (the same convention as the engine's `Pose.from_axis`). Roll about the
 * axis is irrelevant for an axisymmetric coil.
 */
export function quatFromAxis(axis: Vec3): Quat | null {
  const a = normalize(axis);
  if (!a) return null;
  const s = Math.hypot(a[0], a[1]);
  if (s === 0) return a[2] > 0 ? [0, 0, 0, 1] : [1, 0, 0, 0];
  const half = Math.atan2(s, a[2]) / 2;
  const k = Math.sin(half) / s;
  return [-a[1] * k, a[0] * k, 0, Math.cos(half)];
}
