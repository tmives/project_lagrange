import { describe, expect, it } from "vitest";

import type { ArrowsResult } from "../src/api/client";
import type { ArrowsHeader } from "../src/api/types";
import {
  ARROW_FILL,
  arrowGlyphs,
  arrowLayout,
  arrowLengthFraction,
  type ArrowSamples,
  isFieldNull,
  LOG_MIN_LENGTH,
} from "../src/viz/arrows";
import { colorRange, LOG_DECADES } from "../src/viz/colormaps";

/** Samples on the x axis, 10 mm apart, from field vectors and mask bits. */
function samples(vectors: [number, number, number][], mask: number[] = vectors.map(() => 0)): ArrowSamples {
  return {
    points: new Float32Array(vectors.flatMap((_, k) => [0.01 * k, 0, 0])),
    vector: new Float32Array(vectors.flat()),
    magnitude: new Float32Array(vectors.map((v) => Math.hypot(...v))),
    mask: new Uint8Array(mask),
  };
}

const NAN3: [number, number, number] = [Number.NaN, Number.NaN, Number.NaN];

describe("arrow length", () => {
  it("is proportional to |B| on the linear scale", () => {
    const range = colorRange(0.5, 4, "linear")!;
    expect(arrowLengthFraction(4, range)).toBe(1);
    expect(arrowLengthFraction(1, range)).toBeCloseTo(0.25, 12);
    expect(arrowLengthFraction(0, range)).toBe(0);
  });

  it("is linear in log |B| on the log scale, between the shortest and the full length", () => {
    const range = colorRange(1e-3, 1e-1, "log")!;
    expect(arrowLengthFraction(1e-1, range)).toBe(1);
    expect(arrowLengthFraction(1e-3, range)).toBe(LOG_MIN_LENGTH);
    expect(arrowLengthFraction(1e-2, range)).toBeCloseTo((1 + LOG_MIN_LENGTH) / 2, 12);
  });

  it("keeps field below the log range at the shortest length, so its direction still shows", () => {
    const range = colorRange(1e-9, 1, "log")!;
    expect(range.min).toBe(10 ** -LOG_DECADES);
    expect(range.clampedBelow).toBe(true);
    expect(arrowLengthFraction(1e-7, range)).toBe(LOG_MIN_LENGTH);
    expect(arrowLengthFraction(5, range)).toBe(1);
  });

  it("tells a field null from weak field", () => {
    const range = colorRange(0, 1e-2, "log")!;
    expect(isFieldNull(0, range)).toBe(true);
    expect(isFieldNull(1e-19, range)).toBe(true);
    expect(isFieldNull(Number.NaN, range)).toBe(true);
    expect(isFieldNull(1e-9, range)).toBe(false);
  });
});

describe("arrow glyphs", () => {
  it("gives every sample with a field one arrow: at its point, along B, sized by |B|", () => {
    const data = samples([
      [0, 0, 2e-3],
      [3e-4, 0, 4e-4],
      [-1e-3, 0, 0],
    ]);
    const glyphs = arrowGlyphs(data, colorRange(5e-4, 2e-3, "linear"), 0.008);
    expect(glyphs.count).toBe(3);
    expect([...glyphs.positions]).toEqual([...data.points]);
    expect([...glyphs.directions.subarray(0, 3)]).toEqual([0, 0, 1]);
    expect(glyphs.directions[3]).toBeCloseTo(0.6, 6);
    expect(glyphs.directions[5]).toBeCloseTo(0.8, 6);
    expect([...glyphs.directions.subarray(6, 9)]).toEqual([-1, 0, 0]);
    expect(glyphs.lengths[0]).toBeCloseTo(0.008, 9);
    expect(glyphs.lengths[1]).toBeCloseTo(0.002, 9);
    expect(glyphs.lengths[2]).toBeCloseTo(0.004, 9);
    expect([glyphs.nInsideWinding, glyphs.nNull, glyphs.nFlagged]).toEqual([0, 0, 0]);
  });

  it("never draws an arrow inside a winding, whatever the arrays hold there", () => {
    // The server sends NaN inside a winding; a stray number must not become an arrow either.
    const data = samples([[0, 0, 1e-3], NAN3, [0, 0, 5e-3], [1e-3, 0, 0]], [0, 1, 1, 0]);
    const glyphs = arrowGlyphs(data, colorRange(1e-3, 1e-3, "linear"), 0.01);
    expect(glyphs.count).toBe(2);
    expect(glyphs.nInsideWinding).toBe(2);
    expect([...glyphs.positions]).toEqual([...data.points.subarray(0, 3), ...data.points.subarray(9, 12)]);
    expect(glyphs.lengths.every((length) => Number.isFinite(length) && length > 0)).toBe(true);
    expect(glyphs.directions.every(Number.isFinite)).toBe(true);
  });

  it("flags reduced-accuracy values and still draws them", () => {
    const glyphs = arrowGlyphs(samples([[0, 1e-3, 0], [0, 2e-3, 0], NAN3], [0, 2, 3]), colorRange(1e-3, 2e-3, "log"), 0.01);
    expect(glyphs.count).toBe(2);
    expect([...glyphs.flagged]).toEqual([0, 1]);
    expect([glyphs.nFlagged, glyphs.nInsideWinding]).toEqual([1, 1]);
  });

  it("draws no arrow at a field null: rounding residue has no direction", () => {
    const data = samples([[0, 0, 5e-3], [1e-19, -2e-19, 0], [0, 0, 0], [0, 0, -5e-3]]);
    for (const scale of ["linear", "log"] as const) {
      const glyphs = arrowGlyphs(data, colorRange(0, 5e-3, scale), 0.01);
      expect(glyphs.count).toBe(2);
      expect(glyphs.nNull).toBe(2);
      expect([...glyphs.directions]).toEqual([0, 0, 1, 0, 0, -1]);
    }
  });

  it("draws nothing when there is no field at all", () => {
    const off = arrowGlyphs(samples([[0, 0, 0], [0, 0, 0]]), colorRange(0, 0, "log"), 0.01);
    expect([off.count, off.nNull]).toEqual([0, 2]);
    const allInside = arrowGlyphs(samples([NAN3, NAN3], [1, 1]), colorRange(null, null, "linear"), 0.01);
    expect([allInside.count, allInside.nInsideWinding, allInside.nNull]).toEqual([0, 2, 0]);
  });
});

describe("arrow layout of a computed grid", () => {
  function result(vectors: [number, number, number][], mask: number[], spacing_m: number): ArrowsResult {
    const data = samples(vectors, mask);
    const valid = [...data.magnitude].filter((_, k) => !(mask[k]! & 1));
    const header = {
      spacing_m,
      stats: { B_mag_min_T: Math.min(...valid), B_mag_max_T: Math.max(...valid) },
    } as ArrowsHeader;
    return { header, ...data };
  }

  it("makes the strongest sample the longest arrow, just short of the sample spacing", () => {
    const data = result([[0, 0, 8e-3], [0, 4e-3, 0], NAN3, [8e-6, 0, 0]], [0, 0, 1, 0], 0.02);
    const linear = arrowLayout(data, "linear");
    expect(linear.range).toEqual({ scale: "linear", min: 0, max: data.header.stats.B_mag_max_T, clampedBelow: false });
    expect(linear.glyphs.lengths[0]).toBeCloseTo(ARROW_FILL * 0.02, 7);
    expect(linear.glyphs.lengths[1]).toBeCloseTo((ARROW_FILL * 0.02) / 2, 7);
    expect(linear.glyphs.lengths[2]).toBeCloseTo((ARROW_FILL * 0.02) / 1000, 7);
    expect(Math.max(...linear.glyphs.lengths)).toBeLessThan(0.02);

    const log = arrowLayout(data, "log");
    expect(log.glyphs.lengths[0]).toBeCloseTo(ARROW_FILL * 0.02, 7);
    expect(log.glyphs.lengths[2]).toBeCloseTo(ARROW_FILL * 0.02 * LOG_MIN_LENGTH, 7);
    expect(log.glyphs.lengths[1]!).toBeGreaterThan(linear.glyphs.lengths[1]!);
  });
});
