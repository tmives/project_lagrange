// Layout of an arrow grid: which samples get an arrow, pointing where, and how
// long. The arrows and their legend are both made from these functions, so
// the picture and its description cannot disagree.
import {
  type ArrowsResult,
  type ForceArrowsResult,
  MASK_INSIDE_WINDING,
  MASK_ORIENTATION_UNDEFINED,
  MASK_OUTSIDE_WORKSPACE,
  MASK_REDUCED_ACCURACY,
  MASK_TOUCHES_WINDING,
} from "../api/client";
import { type ColorRange, colorRange, type ColorScale, normalizeValue } from "./colormaps";

export type ArrowScale = ColorScale;

/** Longest arrow as a fraction of the sample spacing, so that neighbours cannot overlap. */
export const ARROW_FILL = 0.9;
/**
 * Log scale: length of an arrow at or below the bottom of the range, as a
 * fraction of the longest. Above zero so that weak field still shows its direction.
 */
export const LOG_MIN_LENGTH = 0.2;
/**
 * A vector smaller than this fraction of the largest on the grid is the
 * rounding residue of a cancelled sum (a field null). Its direction is noise,
 * so no arrow is drawn.
 */
export const NULL_FRACTION = 1e-12;

/** True where the field is too small, against the largest on the grid, to have a direction. */
export function isFieldNull(magnitude: number, range: ColorRange): boolean {
  return !(magnitude > NULL_FRACTION * range.max);
}

/**
 * Arrow length for |B| = `magnitude`, as a fraction of the longest arrow.
 * Linear: proportional to |B|. Log: from LOG_MIN_LENGTH at the bottom of the
 * range (and below it) to 1 at the top.
 */
export function arrowLengthFraction(magnitude: number, range: ColorRange): number {
  const t = normalizeValue(magnitude, range);
  return range.scale === "linear" ? t : LOG_MIN_LENGTH + (1 - LOG_MIN_LENGTH) * t;
}

export interface ArrowSamples {
  /** Sample positions [m], [n, 3]. */
  points: Float32Array;
  /** B [T], [n, 3]. */
  vector: Float32Array;
  /** |B| [T], [n]. */
  magnitude: Float32Array;
  /** Bit 0: inside a winding. Bit 1: reduced accuracy. Bit 7: outside a spherical workspace. */
  mask: Uint8Array;
}

/**
 * The samples with those outside the sphere marked, so that they get no
 * arrow: arrows that fill a spherical workspace are the ones of the lattice
 * of the cube around it that are inside the sphere. A sample on the surface
 * is inside. Returns `samples` itself if none is outside.
 */
export function arrowsWithin<T extends ArrowSamples>(samples: T, center_m: readonly number[], radius_m: number): T {
  const { points } = samples;
  const reach = radius_m * radius_m * (1 + 1e-9);
  let mask: Uint8Array | null = null;
  for (let k = 0; k < samples.mask.length; k++) {
    const dx = points[3 * k]! - center_m[0]!;
    const dy = points[3 * k + 1]! - center_m[1]!;
    const dz = points[3 * k + 2]! - center_m[2]!;
    if (dx * dx + dy * dy + dz * dz > reach) {
      mask ??= samples.mask.slice();
      mask[k]! |= MASK_OUTSIDE_WORKSPACE;
    }
  }
  return mask ? { ...samples, mask } : samples;
}

/**
 * Smallest and largest magnitude over the samples inside the workspace that
 * have a value, if some samples are marked as outside it; null if none is
 * marked, when the frame's own statistics are over the same samples.
 */
function magnitudeWithin(samples: ArrowSamples): [number | null, number | null] | null {
  const { magnitude, mask } = samples;
  let marked = false;
  let min = Infinity;
  let max = -Infinity;
  for (let k = 0; k < mask.length; k++) {
    if (mask[k]! & MASK_OUTSIDE_WORKSPACE) {
      marked = true;
      continue;
    }
    const value = magnitude[k]!;
    if (!Number.isFinite(value)) continue;
    min = Math.min(min, value);
    max = Math.max(max, value);
  }
  if (!marked) return null;
  return min > max ? [null, null] : [min, max];
}

export interface ArrowGlyphs {
  count: number;
  /** Arrow centres [m], [count, 3]: each arrow is centred on its sample. */
  positions: Float32Array;
  /** Unit direction of B, [count, 3]. */
  directions: Float32Array;
  /** Arrow lengths [m], [count]. */
  lengths: Float32Array;
  /** 1 where the value is of reduced accuracy, [count]. */
  flagged: Uint8Array;
  /** Samples without an arrow because they are inside a winding. */
  nInsideWinding: number;
  /** Samples without an arrow because the field vanishes there. */
  nNull: number;
  /** Samples without an arrow because they are outside a spherical workspace. */
  nOutside: number;
  nFlagged: number;
}

/**
 * One arrow per sample that has a field direction to show. A sample inside a
 * winding never gets one, whatever its arrays contain; neither does a sample
 * at a field null, nor one marked as outside a spherical workspace.
 */
export function arrowGlyphs(samples: ArrowSamples, range: ColorRange | null, maxLength_m: number): ArrowGlyphs {
  const { points, vector, magnitude, mask } = samples;
  const n = mask.length;
  const positions = new Float32Array(3 * n);
  const directions = new Float32Array(3 * n);
  const lengths = new Float32Array(n);
  const flagged = new Uint8Array(n);
  let count = 0;
  let nInsideWinding = 0;
  let nNull = 0;
  let nOutside = 0;
  let nFlagged = 0;

  for (let k = 0; k < n; k++) {
    const flags = mask[k]!;
    if (flags & MASK_OUTSIDE_WORKSPACE) {
      nOutside++;
      continue;
    }
    if (flags & MASK_INSIDE_WINDING) {
      nInsideWinding++;
      continue;
    }
    const bx = vector[3 * k]!;
    const by = vector[3 * k + 1]!;
    const bz = vector[3 * k + 2]!;
    const norm = Math.hypot(bx, by, bz);
    const value = magnitude[k]!;
    if (range === null || !Number.isFinite(norm) || !Number.isFinite(value) || isFieldNull(value, range) || !(norm > 0)) {
      nNull++;
      continue;
    }
    positions.set(points.subarray(3 * k, 3 * k + 3), 3 * count);
    directions[3 * count] = bx / norm;
    directions[3 * count + 1] = by / norm;
    directions[3 * count + 2] = bz / norm;
    lengths[count] = maxLength_m * arrowLengthFraction(value, range);
    if (flags & MASK_REDUCED_ACCURACY) {
      flagged[count] = 1;
      nFlagged++;
    }
    count++;
  }

  return {
    count,
    positions: positions.subarray(0, 3 * count),
    directions: directions.subarray(0, 3 * count),
    lengths: lengths.subarray(0, count),
    flagged: flagged.subarray(0, count),
    nInsideWinding,
    nNull,
    nOutside,
    nFlagged,
  };
}

export interface ArrowLayout {
  /** The |B| range that arrow lengths span; null if there is no field to draw. */
  range: ColorRange | null;
  glyphs: ArrowGlyphs;
}

/** The arrows of a computed arrow grid on the given length scale. */
export function arrowLayout(result: ArrowsResult, scale: ArrowScale): ArrowLayout {
  const { stats, spacing_m } = result.header;
  const [min, max] = magnitudeWithin(result) ?? [stats.B_mag_min_T, stats.B_mag_max_T];
  const range = colorRange(min, max, scale);
  return { range, glyphs: arrowGlyphs(result, range, ARROW_FILL * spacing_m) };
}

export interface ForceArrowLayout extends ArrowLayout {
  /** Samples without an arrow because a ball that is free to turn has no direction there. */
  nUndefined: number;
  /** Samples without an arrow because the force vanishes there. */
  nZero: number;
}

/**
 * The arrows of a computed force map: the force on the ball with its centre
 * at each sample. Samples where the ball would touch a winding, or where it
 * has no direction, get no arrow (`glyphs.nInsideWinding` counts the former).
 */
export function forceArrowLayout(result: ForceArrowsResult, scale: ArrowScale): ForceArrowLayout {
  const { stats, spacing_m } = result.header;
  const [min, max] = magnitudeWithin(result) ?? [stats.F_mag_min_N, stats.F_mag_max_N];
  const range = colorRange(min, max, scale);
  const glyphs = arrowGlyphs(result, range, ARROW_FILL * spacing_m);
  // Samples with neither an arrow nor contact with a winding: no direction, or no force.
  let nUndefined = 0;
  for (let k = 0; k < result.mask.length; k++) {
    const flags = result.mask[k]!;
    if (flags & MASK_OUTSIDE_WORKSPACE) continue;
    if (!(flags & MASK_TOUCHES_WINDING) && flags & MASK_ORIENTATION_UNDEFINED) nUndefined++;
  }
  return { range, glyphs, nUndefined, nZero: glyphs.nNull - nUndefined };
}
