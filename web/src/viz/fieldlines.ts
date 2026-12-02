// Layout of traced field lines: the segments and arrowheads that are drawn,
// their colours, and the counts the legend states. The layer and the legend
// are both made from these functions, so the picture and its description
// cannot disagree.
import { type FieldLinesResult, MASK_REDUCED_ACCURACY } from "../api/client";
import type { FieldLinesHeader, LineEndName, SeedStatusName, SliceHeader } from "../api/types";
import {
  type ColorRange,
  colorRange,
  type ColorScale,
  normalizeValue,
  REDUCED_ACCURACY_COLOR,
  type RGB,
  viridis,
} from "./colormaps";

export type LineColoring = "magnitude" | "plain";

export const PLAIN_LINE_COLOR: RGB = [244, 246, 248];
/** Arrowhead length as a fraction of the longest side of the traced region. */
export const HEAD_LENGTH_FRACTION = 0.016;
/** Distance along a line between arrowheads, as the same kind of fraction. */
export const HEAD_SPACING_FRACTION = 0.2;
/** A line shorter than this many arrowhead lengths gets no arrowhead: it would hide the line. */
export const MIN_LENGTH_IN_HEADS = 3;

export interface LineColorRange {
  /** The |B| range the line colours span; null if there is nothing to colour. */
  range: ColorRange | null;
  /** True if this is the range of the slice heatmap, so one colour bar serves both. */
  shared: boolean;
}

/**
 * Colour range of the lines. While a slice is shown the lines use its range:
 * one colour means one field strength everywhere in the picture. Without a
 * slice the range is that of the line vertices.
 */
export function lineColorRange(
  lines: FieldLinesHeader,
  slice: SliceHeader | null,
  scale: ColorScale,
): LineColorRange {
  const fromSlice = slice ? colorRange(slice.stats.B_mag_min_T, slice.stats.B_mag_max_T, scale) : null;
  if (fromSlice) return { range: fromSlice, shared: true };
  return { range: colorRange(lines.stats.B_mag_min_T, lines.stats.B_mag_max_T, scale), shared: false };
}

export interface LineHeads {
  count: number;
  /** Arrowhead centres [m], [count, 3]. */
  positions: Float32Array;
  /** Unit direction of B at each arrowhead, [count, 3]. */
  directions: Float32Array;
  /** 8-bit sRGB colour of each arrowhead, [count, 3]. */
  colors: Uint8Array;
  length_m: number;
}

export interface LineGeometry {
  nLines: number;
  nSegments: number;
  /** End points of each segment [m], [nSegments, 6]. */
  segments: Float32Array;
  /** 8-bit sRGB colour at each segment end, [nSegments, 6]. */
  colors: Uint8Array;
  /** Vertices drawn in the reduced-accuracy colour. */
  nFlagged: number;
  heads: LineHeads;
}

/**
 * The polylines as independent segments, coloured per vertex, with arrowheads
 * pointing along B at regular distances along each line. A reduced-accuracy
 * vertex is drawn in the flag colour whatever the colouring.
 */
export function lineGeometry(result: FieldLinesResult, range: ColorRange | null, coloring: LineColoring): LineGeometry {
  const { points, magnitude, mask, lineOffsets, header } = result;
  const nLines = Math.max(0, lineOffsets.length - 1);
  const nVertices = mask.length;
  const nSegments = Math.max(0, nVertices - nLines);

  const vertexColors = new Uint8Array(3 * nVertices);
  let nFlagged = 0;
  for (let k = 0; k < nVertices; k++) {
    let color: RGB;
    if (mask[k]! & MASK_REDUCED_ACCURACY) {
      color = REDUCED_ACCURACY_COLOR;
      nFlagged++;
    } else if (coloring === "plain" || range === null) {
      color = PLAIN_LINE_COLOR;
    } else {
      color = viridis(normalizeValue(magnitude[k]!, range));
    }
    vertexColors.set(color, 3 * k);
  }

  const { lower_m, upper_m } = header.bounds_m;
  const side = Math.max(upper_m[0] - lower_m[0], upper_m[1] - lower_m[1], upper_m[2] - lower_m[2]);
  const headLength = HEAD_LENGTH_FRACTION * side;
  const spacing = HEAD_SPACING_FRACTION * side;

  const segments = new Float32Array(6 * nSegments);
  const colors = new Uint8Array(6 * nSegments);
  const headPositions: number[] = [];
  const headDirections: number[] = [];
  const headColors: number[] = [];
  let s = 0;

  for (let line = 0; line < nLines; line++) {
    const first = lineOffsets[line]!;
    const last = lineOffsets[line + 1]! - 1;
    let length = 0;
    for (let k = first; k < last; k++) {
      length += Math.hypot(
        points[3 * k + 3]! - points[3 * k]!,
        points[3 * k + 4]! - points[3 * k + 1]!,
        points[3 * k + 5]! - points[3 * k + 2]!,
      );
    }
    // Arrowheads at spacing/2, 3 spacing/2, ...; a short line gets one at its middle.
    const fits = length >= MIN_LENGTH_IN_HEADS * headLength;
    const step = length < spacing ? length : spacing;
    let nextHead = fits ? step / 2 : Number.POSITIVE_INFINITY;

    let travelled = 0;
    for (let k = first; k < last; k++) {
      segments.set(points.subarray(3 * k, 3 * k + 6), 6 * s);
      colors.set(vertexColors.subarray(3 * k, 3 * k + 6), 6 * s);
      s++;

      const dx = points[3 * k + 3]! - points[3 * k]!;
      const dy = points[3 * k + 4]! - points[3 * k + 1]!;
      const dz = points[3 * k + 5]! - points[3 * k + 2]!;
      const segment = Math.hypot(dx, dy, dz);
      while (segment > 0 && nextHead <= travelled + segment) {
        const t = (nextHead - travelled) / segment;
        headPositions.push(points[3 * k]! + t * dx, points[3 * k + 1]! + t * dy, points[3 * k + 2]! + t * dz);
        headDirections.push(dx / segment, dy / segment, dz / segment);
        const nearest = t < 0.5 ? k : k + 1;
        headColors.push(vertexColors[3 * nearest]!, vertexColors[3 * nearest + 1]!, vertexColors[3 * nearest + 2]!);
        nextHead += step;
      }
      travelled += segment;
    }
  }

  return {
    nLines,
    nSegments,
    segments,
    colors,
    nFlagged,
    heads: {
      count: headPositions.length / 3,
      positions: new Float32Array(headPositions),
      directions: new Float32Array(headDirections),
      colors: new Uint8Array(headColors),
      length_m: headLength,
    },
  };
}

export interface LineCounts {
  lines: number;
  /** Lines that return to their start: both ends "closed". */
  closedLoops: number;
  /** Line ends, two per line, by why the line stopped there. */
  ends: Record<LineEndName, number>;
  /** Seeds that gave no line, by reason. */
  skippedSeeds: Record<Exclude<SeedStatusName, "traced">, number>;
}

/** What became of the seeds and where the lines end, as the legend states it. */
export function lineCounts(header: FieldLinesHeader): LineCounts {
  const ends = header.line_end_counts as Partial<Record<LineEndName, number>>;
  const seeds = header.seed_status_counts as Partial<Record<SeedStatusName, number>>;
  return {
    lines: header.n_lines,
    closedLoops: (ends.closed ?? 0) / 2,
    ends: {
      bounds: ends.bounds ?? 0,
      winding: ends.winding ?? 0,
      closed: ends.closed ?? 0,
      length_limit: ends.length_limit ?? 0,
      field_null: ends.field_null ?? 0,
    },
    skippedSeeds: {
      inside_winding: seeds.inside_winding ?? 0,
      outside_bounds: seeds.outside_bounds ?? 0,
      no_field: seeds.no_field ?? 0,
    },
  };
}
