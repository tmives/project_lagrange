// Playback of particle paths computed by the server. Nothing here knows any
// physics: positions are read off the stored paths and interpolated between
// their vertices. No React, no three.js.
import { MASK_REDUCED_ACCURACY, type ParticlesResult } from "../api/client";
import type { ParticlesHeader } from "../api/types";

/** Seconds of animation in which a particle crosses the longest side of the region, at speed ×1. */
export const CROSSING_SECONDS = 4;

/** Diameter of a particle's dot, as a fraction of the longest side of the region. */
export const DOT_SIZE = 0.02;
/** A trail's last dot, relative to the particle's own. */
const TRAIL_TAPER = 0.3;
/** Distance between the dots of a trail, as a fraction of a dot's diameter: close enough to read as a streak. */
const TRAIL_SPACING = 0.3;
/** Path, as a fraction of the longest side, over which a particle grows in and one that is dropped shrinks away. */
const FADE_PATH = 0.02;

export type TrailName = "off" | "short" | "long";

/** Length of a trail as a fraction of the longest side of the region. */
export const TRAIL_LENGTH: Record<TrailName, number> = { off: 0, short: 0.05, long: 0.15 };

export function regionLongestSide(region: ParticlesHeader["region"]): number {
  return Math.max(...region.upper_m.map((upper, k) => upper - region.lower_m[k]!));
}

/** Path length a particle covers per second of animation [m/s]. */
export function playbackRate(header: ParticlesHeader, speed: number): number {
  return (speed * regionLongestSide(header.region)) / CROSSING_SECONDS;
}

/** Flight time shown per second of animation [s/s]: how much the animation slows the motion down. */
export function timeScale(header: ParticlesHeader, speed: number): number {
  return playbackRate(header, speed) / header.speed_m_per_s;
}

export interface TrailLayout {
  /** Dots behind each particle. */
  dots: number;
  /** Distance between them along the path, in vertices. */
  spacing: number;
}

export function trailLayout(header: ParticlesHeader, trail: TrailName): TrailLayout {
  const longest = regionLongestSide(header.region);
  const spacing_m = TRAIL_SPACING * DOT_SIZE * longest;
  return { dots: Math.round((TRAIL_LENGTH[trail] * longest) / spacing_m), spacing: spacing_m / header.step_m };
}

/**
 * The paths prepared for playback. Time along a path is counted in vertices:
 * consecutive vertices are one step of path apart, except that the last
 * vertex of a particle that was stopped is closer.
 */
export interface Playback {
  count: number;
  /** Index of each particle's first vertex. */
  first: Uint32Array;
  /** Vertices of each particle. */
  vertices: Uint32Array;
  /** Length of each path, in steps. 0: the particle never moved and is not drawn. */
  duration: Float32Array;
  /** Length of the last segment, in steps (0 to 1]. */
  lastSpan: Float32Array;
  /** Where in its cycle each particle is when the clock reads zero, 0 to 1. */
  phase: Float32Array;
  /** 1 for particles that were dropped in flight (path limit) rather than stopped by something. */
  dropped: Uint8Array;
  /** Path over which dots grow in and shrink away, in steps. */
  fade: number;
}

const GOLDEN = 0.6180339887498949;

export function preparePlayback(result: ParticlesResult): Playback {
  const { header, points, offsets, end } = result;
  const count = header.n_particles;
  const pathLimit = header.end_names.indexOf("path_limit");
  const playback: Playback = {
    count,
    first: new Uint32Array(count),
    vertices: new Uint32Array(count),
    duration: new Float32Array(count),
    lastSpan: new Float32Array(count).fill(1),
    phase: new Float32Array(count),
    dropped: new Uint8Array(count),
    fade: (FADE_PATH * regionLongestSide(header.region)) / header.step_m,
  };
  for (let k = 0; k < count; k++) {
    const first = offsets[k]!;
    const n = offsets[k + 1]! - first;
    playback.first[k] = first;
    playback.vertices[k] = n;
    // Spread evenly without any two particles in step.
    playback.phase[k] = (k * GOLDEN) % 1;
    playback.dropped[k] = end[k] === pathLimit ? 1 : 0;
    if (n < 2) continue;
    const a = 3 * (first + n - 2);
    const chord = Math.hypot(points[a + 3]! - points[a]!, points[a + 4]! - points[a + 1]!, points[a + 5]! - points[a + 2]!);
    // A full step subtends at most 0.4 rad, so chord and arc agree to better than 1 %.
    const span = Math.min(1, chord / header.step_m);
    playback.lastSpan[k] = span > 0 ? span : 1;
    playback.duration[k] = span > 0 ? n - 2 + span : n - 2;
  }
  return playback;
}

/**
 * Position of particle `k` after `u` steps of path (0 to its duration),
 * written to `out` at `at`. Returns the index of the vertex it last passed.
 */
export function pathPosition(
  result: ParticlesResult,
  playback: Playback,
  k: number,
  u: number,
  out: Float32Array,
  at: number,
): number {
  const first = playback.first[k]!;
  const lastSegment = playback.vertices[k]! - 2;
  let segment = Math.floor(u);
  let t = u - segment;
  if (segment >= lastSegment) {
    segment = Math.max(lastSegment, 0);
    t = lastSegment < 0 ? 0 : Math.min(1, (u - lastSegment) / playback.lastSpan[k]!);
  }
  const a = 3 * (first + segment);
  const b = lastSegment < 0 ? a : a + 3;
  const { points } = result;
  out[at] = points[a]! + t * (points[b]! - points[a]!);
  out[at + 1] = points[a + 1]! + t * (points[b + 1]! - points[a + 1]!);
  out[at + 2] = points[a + 2]! + t * (points[b + 2]! - points[a + 2]!);
  return first + segment;
}

/** Per dot: where it is, how large, how far down the trail, and whether its position is flagged. */
export interface Sprites {
  position: Float32Array;
  /** Diameter relative to a particle's dot; 0 hides the dot. */
  size: Float32Array;
  /** 0 for the particle itself, rising to 1 at the end of its trail. */
  shade: Float32Array;
  /** 1 where the position is of reduced accuracy. */
  flag: Float32Array;
}

export function spriteCapacity(playback: Playback, trail: TrailLayout): number {
  return playback.count * (1 + trail.dots);
}

export function createSprites(capacity: number): Sprites {
  return {
    position: new Float32Array(3 * capacity),
    size: new Float32Array(capacity),
    shade: new Float32Array(capacity),
    flag: new Float32Array(capacity),
  };
}

const smooth = (x: number) => (x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x));

/**
 * The dots to draw when the clock reads `clock` steps of path.
 *
 * Each particle flies its path again and again from its own start point,
 * each at its own point of that cycle, so that the picture is a steady
 * stream rather than a burst. A cycle lasts as long as the path plus the
 * trail, which drains into the place where the particle stopped. Returns the
 * number of particles in flight.
 */
export function fillSprites(
  result: ParticlesResult,
  playback: Playback,
  clock: number,
  trail: TrailLayout,
  sprites: Sprites,
): number {
  const slots = 1 + trail.dots;
  const trailSteps = trail.dots * trail.spacing;
  const { mask } = result;
  let flying = 0;
  for (let k = 0; k < playback.count; k++) {
    const base = k * slots;
    const duration = playback.duration[k]!;
    if (duration <= 0) {
      sprites.size.fill(0, base, base + slots);
      continue;
    }
    const period = duration + trailSteps;
    const head = (((clock + playback.phase[k]! * period) % period) + period) % period;
    if (head <= duration) flying++;
    for (let j = 0; j < slots; j++) {
      const u = head - j * trail.spacing;
      const slot = base + j;
      if (u < 0 || u > duration) {
        sprites.size[slot] = 0;
        continue;
      }
      const vertex = pathPosition(result, playback, k, u, sprites.position, 3 * slot);
      let size = 0.35 + 0.65 * smooth(u / playback.fade);
      if (playback.dropped[k]) size *= smooth((duration - u) / playback.fade);
      const along = j / slots;
      sprites.size[slot] = size * (j === 0 ? 1 : 0.8 - (0.8 - TRAIL_TAPER) * along);
      sprites.shade[slot] = along;
      sprites.flag[slot] = mask[vertex]! & MASK_REDUCED_ACCURACY ? 1 : 0;
    }
  }
  return flying;
}

/** How many particles ended in each way, in the words of the legend. */
export function endSummary(header: ParticlesHeader, pathLength: string): string[] {
  const { end_counts: ends } = header;
  const parts: string[] = [];
  if (ends.box) parts.push(`${ends.box} leave the workspace`);
  if (ends.winding) parts.push(`${ends.winding} hit a winding`);
  if (ends.path_limit) parts.push(`${ends.path_limit} still in flight after ${pathLength}`);
  return parts;
}
