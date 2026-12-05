// Geometry of dragging the ball in the 3D view. Plain vectors, no three.js:
// the viewport supplies the pointer's ray and writes the position back.
import type { Region, Vec3 } from "../api/types";

/**
 * Smallest |cos| of the angle between the view direction and the normal of
 * the slice plane at which the ball is still dragged parallel to that plane.
 * Nearer to edge-on (within about 15 degrees) a pointer movement on screen
 * would be a much longer movement in the plane.
 */
export const EDGE_ON_COSINE = 0.26;

/** Positions set by dragging are whole multiples of this [m]: 0.1 mm. */
export const DRAG_RESOLUTION_M = 1e-4;

function dot(a: readonly number[], b: readonly number[]): number {
  return a[0]! * b[0]! + a[1]! * b[1]! + a[2]! * b[2]!;
}

/**
 * Normal of the plane the ball is dragged in. The plane is parallel to the
 * slice plane, so the ball keeps its distance from the slice; seen nearly
 * edge-on it is the plane that faces the camera instead. Both are unit
 * vectors; `viewDirection` points from the camera into the scene.
 */
export function dragPlaneNormal(sliceNormal: Vec3, viewDirection: Vec3): Vec3 {
  return Math.abs(dot(sliceNormal, viewDirection)) < EDGE_ON_COSINE ? viewDirection : sliceNormal;
}

/** Where the ray from `origin` along `direction` meets the plane through `point` with `normal`; null if it does not. */
export function rayPlanePoint(origin: Vec3, direction: Vec3, point: Vec3, normal: Vec3): Vec3 | null {
  const along = dot(direction, normal);
  if (Math.abs(along) < 1e-9) return null;
  const t = (dot(point, normal) - dot(origin, normal)) / along;
  if (!(t > 0) || !Number.isFinite(t)) return null;
  return [origin[0] + t * direction[0], origin[1] + t * direction[1], origin[2] + t * direction[2]];
}

/** The point of `region` nearest to `position`; `position` itself where there is no region. */
export function clampToRegion(position: Vec3, region: Region | null | undefined): Vec3 {
  if (!region) return position;
  if (region.shape === "box") {
    const { lower_m: lo, upper_m: hi } = region;
    return [0, 1, 2].map((k) => Math.min(Math.max(position[k]!, lo[k]!), hi[k]!)) as Vec3;
  }
  const { center_m: c, radius_m } = region;
  const offset: Vec3 = [position[0] - c[0]!, position[1] - c[1]!, position[2] - c[2]!];
  const distance = Math.hypot(...offset);
  if (distance <= radius_m) return position;
  const scale = radius_m / distance;
  return [c[0]! + offset[0] * scale, c[1]! + offset[1] * scale, c[2]! + offset[2] * scale];
}

function inside(position: Vec3, region: Region): boolean {
  if (region.shape === "box") {
    return position.every((value, k) => value >= region.lower_m[k]! && value <= region.upper_m[k]!);
  }
  const c = region.center_m;
  return Math.hypot(position[0] - c[0]!, position[1] - c[1]!, position[2] - c[2]!) <= region.radius_m;
}

/** Drops the binary residue of a product (0.0123 m, not 0.012300000000000002). */
const tidy = (value: number) => Number(value.toPrecision(12));

/**
 * `position` on the lattice of drag positions, kept inside `region`: the
 * nearest lattice point, or where that is outside the region, the lattice
 * point next to the edge on the inside.
 */
export function dragPosition(position: Vec3, region: Region | null | undefined): Vec3 {
  const wanted = clampToRegion(position, region);
  const nearest = wanted.map((value) => tidy(Math.round(value / DRAG_RESOLUTION_M) * DRAG_RESOLUTION_M)) as Vec3;
  if (!region || inside(nearest, region)) return nearest;
  // Rounding every coordinate toward the middle of the region cannot leave a box or a sphere.
  const middle = region.shape === "box" ? region.lower_m.map((lo, k) => (lo + region.upper_m[k]!) / 2) : region.center_m;
  return wanted.map((value, k) => {
    const steps = value / DRAG_RESOLUTION_M;
    return tidy((value > middle[k]! ? Math.floor(steps) : Math.ceil(steps)) * DRAG_RESOLUTION_M);
  }) as Vec3;
}
