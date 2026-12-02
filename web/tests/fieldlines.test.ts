import { describe, expect, it } from "vitest";

import type { FieldLinesResult } from "../src/api/client";
import type { FieldLinesHeader, SliceHeader } from "../src/api/types";
import { colorRange, REDUCED_ACCURACY_COLOR, viridis } from "../src/viz/colormaps";
import {
  HEAD_LENGTH_FRACTION,
  HEAD_SPACING_FRACTION,
  lineColorRange,
  lineCounts,
  lineGeometry,
  MIN_LENGTH_IN_HEADS,
  PLAIN_LINE_COLOR,
} from "../src/viz/fieldlines";

type Vertex = [number, number, number];

/** A result holding the given polylines in a traced region 1 m on a side. */
function result(lines: Vertex[][], magnitude?: number[], mask?: number[]): FieldLinesResult {
  const vertices = lines.flat();
  const offsets = [0];
  for (const line of lines) offsets.push(offsets[offsets.length - 1]! + line.length);
  const values = magnitude ?? vertices.map(() => 1e-3);
  const header = {
    bounds_m: { lower_m: [-0.5, -0.5, -0.5], upper_m: [0.5, 0.5, 0.5] },
    n_lines: lines.length,
    n_vertices: vertices.length,
    stats: { B_mag_min_T: Math.min(...values), B_mag_max_T: Math.max(...values), n_reduced_accuracy: 0 },
  } as unknown as FieldLinesHeader;
  return {
    header,
    points: new Float32Array(vertices.flat()),
    magnitude: new Float32Array(values),
    mask: new Uint8Array(mask ?? vertices.map(() => 0)),
    lineOffsets: new Uint32Array(offsets),
    lineEnds: new Uint8Array(2 * lines.length),
  };
}

/** A straight line along +x from x = 0, with vertices `step` apart. */
function straight(length: number, step: number): Vertex[] {
  const n = Math.round(length / step);
  return Array.from({ length: n + 1 }, (_, k): Vertex => [k * step, 0, 0]);
}

const HEAD = HEAD_LENGTH_FRACTION * 1;
const SPACING = HEAD_SPACING_FRACTION * 1;

describe("line colour range", () => {
  const lines = { stats: { B_mag_min_T: 2e-4, B_mag_max_T: 5e-3 } } as FieldLinesHeader;
  const slice = { stats: { B_mag_min_T: 1e-5, B_mag_max_T: 2e-2 } } as SliceHeader;

  it("is the heatmap's range while a slice is shown, so one colour is one field strength", () => {
    const { range, shared } = lineColorRange(lines, slice, "linear");
    expect(shared).toBe(true);
    expect(range).toEqual(colorRange(1e-5, 2e-2, "linear"));
  });

  it("is the range of the line vertices without a slice", () => {
    const { range, shared } = lineColorRange(lines, null, "log");
    expect(shared).toBe(false);
    expect(range).toEqual({ scale: "log", min: 2e-4, max: 5e-3, clampedBelow: false });
  });

  it("falls back to the lines when the slice has no field to scale by", () => {
    const empty = { stats: { B_mag_min_T: null, B_mag_max_T: null } } as SliceHeader;
    expect(lineColorRange(lines, empty, "log").shared).toBe(false);
    const nothing = { stats: { B_mag_min_T: null, B_mag_max_T: null } } as FieldLinesHeader;
    expect(lineColorRange(nothing, null, "log")).toEqual({ range: null, shared: false });
  });
});

describe("line geometry", () => {
  it("turns each polyline into its own segments, never joining two lines", () => {
    const data = result([
      [[0, 0, 0], [0.1, 0, 0], [0.2, 0.1, 0]],
      [[0, 0, 0.3], [0, 0.1, 0.3]],
    ]);
    const geometry = lineGeometry(data, null, "plain");
    expect([geometry.nLines, geometry.nSegments]).toEqual([2, 3]);
    const expected = [0, 0, 0, 0.1, 0, 0, 0.1, 0, 0, 0.2, 0.1, 0, 0, 0, 0.3, 0, 0.1, 0.3];
    expect([...geometry.segments]).toEqual([...new Float32Array(expected)]);
  });

  it("colours each vertex by |B| on the given range", () => {
    const data = result([[[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0]]], [1e-3, 1e-2, 1e-1]);
    const range = colorRange(1e-3, 1e-1, "log")!;
    const { colors } = lineGeometry(data, range, "magnitude");
    expect([...colors.subarray(0, 3)]).toEqual(viridis(0));
    expect([...colors.subarray(3, 6)]).toEqual(viridis(0.5));
    // The shared vertex has the same colour at the end of one segment and the start of the next.
    expect([...colors.subarray(6, 9)]).toEqual(viridis(0.5));
    expect([...colors.subarray(9, 12)]).toEqual(viridis(1));
  });

  it("draws reduced-accuracy vertices in the flag colour, whatever the colouring", () => {
    const data = result([[[0, 0, 0], [0.1, 0, 0], [0.2, 0, 0]]], [1e-3, 2e-3, 3e-3], [0, 2, 0]);
    for (const coloring of ["magnitude", "plain"] as const) {
      const geometry = lineGeometry(data, colorRange(1e-3, 3e-3, "linear"), coloring);
      expect(geometry.nFlagged).toBe(1);
      expect([...geometry.colors.subarray(3, 6)]).toEqual(REDUCED_ACCURACY_COLOR);
      expect([...geometry.colors.subarray(6, 9)]).toEqual(REDUCED_ACCURACY_COLOR);
      expect([...geometry.colors.subarray(0, 3)]).not.toEqual(REDUCED_ACCURACY_COLOR);
    }
  });

  it("uses one colour for plain lines and for lines without a range", () => {
    const data = result([[[0, 0, 0], [0.1, 0, 0]]], [1e-3, 5e-3]);
    for (const geometry of [
      lineGeometry(data, colorRange(1e-3, 5e-3, "log"), "plain"),
      lineGeometry(data, null, "magnitude"),
    ]) {
      expect([...geometry.colors]).toEqual([...PLAIN_LINE_COLOR, ...PLAIN_LINE_COLOR]);
    }
  });

  it("puts arrowheads along B at regular distances, the first half a spacing in", () => {
    const { heads } = lineGeometry(result([straight(0.55, 0.01)]), null, "plain");
    expect(heads.length_m).toBeCloseTo(HEAD, 12);
    expect(heads.count).toBe(3);
    const x = [...heads.positions].filter((_, k) => k % 3 === 0);
    x.forEach((value, k) => expect(value).toBeCloseTo((k + 0.5) * SPACING, 6));
    for (let k = 0; k < heads.count; k++) {
      expect([...heads.directions.subarray(3 * k, 3 * k + 3)]).toEqual([1, 0, 0]);
    }
  });

  it("points arrowheads along the line's vertex order, which is the direction of B", () => {
    const backwards = straight(0.3, 0.01).reverse();
    const { heads } = lineGeometry(result([backwards]), null, "plain");
    expect(heads.count).toBeGreaterThan(0);
    expect(heads.directions[0]).toBeCloseTo(-1, 6);
  });

  it("gives a line shorter than the spacing one arrowhead at its middle", () => {
    const { heads } = lineGeometry(result([straight(0.1, 0.01)]), null, "plain");
    expect(heads.count).toBe(1);
    expect(heads.positions[0]).toBeCloseTo(0.05, 6);
  });

  it("gives no arrowhead to a line it would hide, and none to an empty result", () => {
    const tiny = MIN_LENGTH_IN_HEADS * HEAD * 0.9;
    expect(lineGeometry(result([[[0, 0, 0], [tiny, 0, 0]]]), null, "plain").heads.count).toBe(0);
    const empty = lineGeometry(result([]), null, "magnitude");
    expect([empty.nLines, empty.nSegments, empty.heads.count]).toEqual([0, 0, 0]);
  });

  it("colours an arrowhead like the line where it sits", () => {
    const line = straight(0.1, 0.05);
    const { heads } = lineGeometry(result([line], [1e-3, 2e-3, 3e-3], [0, 2, 0]), null, "plain");
    expect([...heads.colors]).toEqual(REDUCED_ACCURACY_COLOR);
  });
});

describe("line counts", () => {
  it("restates the header: loops, ends by reason, start points without a line", () => {
    const header = {
      n_lines: 10,
      line_end_counts: { bounds: 6, winding: 3, closed: 8, length_limit: 2, field_null: 1 },
      seed_status_counts: { traced: 10, inside_winding: 2, outside_bounds: 0, no_field: 1 },
    } as unknown as FieldLinesHeader;
    expect(lineCounts(header)).toEqual({
      lines: 10,
      closedLoops: 4,
      ends: { bounds: 6, winding: 3, closed: 8, length_limit: 2, field_null: 1 },
      skippedSeeds: { inside_winding: 2, outside_bounds: 0, no_field: 1 },
    });
  });

  it("reads missing counts as zero", () => {
    const header = { n_lines: 0, line_end_counts: {}, seed_status_counts: {} } as unknown as FieldLinesHeader;
    const counts = lineCounts(header);
    expect(counts.closedLoops).toBe(0);
    expect(Object.values(counts.ends).concat(Object.values(counts.skippedSeeds))).toEqual([0, 0, 0, 0, 0, 0, 0, 0]);
  });
});
