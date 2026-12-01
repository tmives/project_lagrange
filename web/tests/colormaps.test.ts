import { describe, expect, it } from "vitest";

import {
  colorRange,
  colorTicks,
  NO_DATA_COLORS,
  normalizeValue,
  REDUCED_ACCURACY_COLOR,
  sliceImage,
  valueAt,
  viridis,
} from "../src/viz/colormaps";

describe("viridis", () => {
  it("has the matplotlib end points and clamps", () => {
    expect(viridis(0)).toEqual([68, 1, 84]);
    expect(viridis(1)).toEqual([253, 231, 37]);
    expect(viridis(-3)).toEqual(viridis(0));
    expect(viridis(7)).toEqual(viridis(1));
    expect(viridis(Number.NaN)).toEqual(viridis(0));
  });

  it("gets brighter monotonically, so order is readable without the legend", () => {
    const luma = (t: number) => {
      const [r, g, b] = viridis(t);
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    for (let k = 0; k < 50; k++) expect(luma((k + 1) / 50)).toBeGreaterThan(luma(k / 50));
  });
});

describe("colour range", () => {
  it("linear runs from zero to the maximum", () => {
    expect(colorRange(0.002, 0.01, "linear")).toEqual({ scale: "linear", min: 0, max: 0.01, clampedBelow: false });
  });

  it("log uses the data minimum when it is within three decades", () => {
    expect(colorRange(0.002, 0.01, "log")).toEqual({ scale: "log", min: 0.002, max: 0.01, clampedBelow: false });
  });

  it("log stops three decades below the maximum when there is a field null", () => {
    const range = colorRange(1e-19, 0.01, "log")!;
    expect(range.min).toBeCloseTo(1e-5, 15);
    expect(range.clampedBelow).toBe(true);
  });

  it("has no range without data or without field", () => {
    expect(colorRange(null, null, "log")).toBeNull();
    expect(colorRange(0, 0, "linear")).toBeNull();
  });
});

describe("normalise and its inverse", () => {
  const log = colorRange(1e-4, 1e-2, "log")!;
  const linear = colorRange(1e-4, 1e-2, "linear")!;

  it("maps the ends to 0 and 1", () => {
    expect(normalizeValue(1e-4, log)).toBeCloseTo(0, 12);
    expect(normalizeValue(1e-2, log)).toBeCloseTo(1, 12);
    expect(normalizeValue(1e-3, log)).toBeCloseTo(0.5, 12);
    expect(normalizeValue(5e-3, linear)).toBeCloseTo(0.5, 12);
  });

  it("clamps out-of-range and non-positive values", () => {
    expect(normalizeValue(0, log)).toBe(0);
    expect(normalizeValue(1e-9, log)).toBe(0);
    expect(normalizeValue(1, log)).toBe(1);
    expect(normalizeValue(-1, linear)).toBe(0);
  });

  it("the legend's valueAt inverts the image's normalizeValue", () => {
    for (const range of [log, linear]) {
      for (const t of [0, 0.1, 0.37, 0.5, 0.99, 1]) {
        expect(normalizeValue(valueAt(t, range), range)).toBeCloseTo(t, 10);
      }
    }
  });

  it("handles a single-valued log range", () => {
    expect(normalizeValue(2, { scale: "log", min: 2, max: 2, clampedBelow: false })).toBe(1);
  });
});

describe("ticks", () => {
  const mT = (tesla: number) => tesla * 1e3;
  const fromMT = (v: number) => v / 1e3;

  it("log ticks sit on 1-2-5 values of the display unit, at their true positions", () => {
    const range = colorRange(1.75e-4, 1.28e-2, "log")!;
    const ticks = colorTicks(range, mT, fromMT);
    expect(ticks.map((t) => Number(mT(t.value).toPrecision(6)))).toEqual([0.2, 0.5, 1, 2, 5, 10]);
    for (const tick of ticks) expect(tick.t).toBeCloseTo(normalizeValue(tick.value, range), 12);
    expect(ticks[0]!.t).toBeGreaterThan(0);
    expect(ticks.at(-1)!.t).toBeLessThan(1);
  });

  it("linear ticks are evenly spaced round numbers", () => {
    const ticks = colorTicks(colorRange(0, 1.28e-2, "linear")!, mT, fromMT);
    expect(ticks.map((t) => Number(mT(t.value).toPrecision(6)))).toEqual([0, 5, 10]);
  });

  it("ticks follow the display unit", () => {
    const range = colorRange(1.75e-4, 1.28e-2, "log")!;
    const gauss = colorTicks(range, (t) => t * 1e4, (g) => g / 1e4);
    expect(gauss.map((t) => Number((t.value * 1e4).toPrecision(6)))).toEqual([2, 5, 10, 20, 50, 100]);
  });
});

describe("slice image", () => {
  const magnitude = new Float32Array([1e-3, 1e-2, 5e-3, 0]);
  const range = colorRange(1e-3, 1e-2, "linear");
  const pixel = (image: Uint8Array, k: number) => Array.from(image.subarray(4 * k, 4 * k + 4));

  it("colours valid cells by value, opaque", () => {
    const image = sliceImage(magnitude, new Uint8Array(4), 2, 2, { range, showFlags: true });
    expect(image.length).toBe(16);
    expect(pixel(image, 0)).toEqual([...viridis(0.1), 255]);
    expect(pixel(image, 1)).toEqual([...viridis(1), 255]);
    expect(pixel(image, 2)).toEqual([...viridis(0.5), 255]);
    expect(pixel(image, 3)).toEqual([...viridis(0), 255]);
  });

  it("draws cells inside a winding as no-data hatch, never as a value", () => {
    const mask = new Uint8Array([1, 1, 1, 1]);
    // The server sends NaN for these cells; the mask alone decides how they are drawn.
    const image = sliceImage(new Float32Array(4).fill(Number.NaN), mask, 2, 2, { range, showFlags: true });
    const hatch = NO_DATA_COLORS.map((c) => [...c, 255]);
    for (let k = 0; k < 4; k++) expect(hatch).toContainEqual(pixel(image, k));
    // The hatch is grey: it cannot be mistaken for any colour of the scale.
    for (const [r, g, b] of NO_DATA_COLORS) expect(Math.max(r, g, b) - Math.min(r, g, b)).toBeLessThan(20);
  });

  it("marks reduced-accuracy cells only when asked, and no-data wins over the flag", () => {
    const mask = new Uint8Array([2, 3, 0, 0]);
    const flagged = sliceImage(magnitude, mask, 2, 2, { range, showFlags: true });
    expect(pixel(flagged, 0)).toEqual([...REDUCED_ACCURACY_COLOR, 255]);
    expect(pixel(flagged, 1)).not.toEqual([...REDUCED_ACCURACY_COLOR, 255]);
    const plain = sliceImage(magnitude, mask, 2, 2, { range, showFlags: false });
    expect(pixel(plain, 0)).toEqual([...viridis(0.1), 255]);
  });

  it("uses a neutral colour, not the scale, when there is no field", () => {
    const image = sliceImage(new Float32Array(4), new Uint8Array(4), 2, 2, { range: null, showFlags: true });
    expect(pixel(image, 0)).not.toEqual([...viridis(0), 255]);
    expect(pixel(image, 0)).toEqual(pixel(image, 3));
  });
});
