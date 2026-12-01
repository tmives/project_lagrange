// Scalar -> colour mapping for field magnitude. The legend is drawn from the
// same functions, so the picture and its scale cannot disagree.

export type ColorScale = "log" | "linear";
export type RGB = [number, number, number];

// Viridis (matplotlib) at ten evenly spaced stops; linear interpolation between them.
const VIRIDIS: RGB[] = [
  [68, 1, 84],
  [72, 40, 120],
  [62, 73, 137],
  [49, 104, 142],
  [38, 130, 142],
  [31, 158, 137],
  [53, 183, 121],
  [110, 206, 88],
  [181, 222, 43],
  [253, 231, 37],
];

/** Viridis colour for t in [0, 1] (clamped), 8-bit sRGB. */
export function viridis(t: number): RGB {
  const x = Math.min(1, Math.max(0, Number.isFinite(t) ? t : 0)) * (VIRIDIS.length - 1);
  const i = Math.min(VIRIDIS.length - 2, Math.floor(x));
  const f = x - i;
  const a = VIRIDIS[i]!;
  const b = VIRIDIS[i + 1]!;
  return [
    Math.round(a[0] + (b[0] - a[0]) * f),
    Math.round(a[1] + (b[1] - a[1]) * f),
    Math.round(a[2] + (b[2] - a[2]) * f),
  ];
}

export function viridisCss(steps = 16): string {
  const stops = Array.from({ length: steps + 1 }, (_, k) => {
    const [r, g, b] = viridis(k / steps);
    return `rgb(${r},${g},${b}) ${((k / steps) * 100).toFixed(1)}%`;
  });
  return `linear-gradient(to top, ${stops.join(", ")})`;
}

export interface ColorRange {
  scale: ColorScale;
  /** Value mapped to the bottom of the colour bar. */
  min: number;
  /** Value mapped to the top of the colour bar. */
  max: number;
  /** True if values below `min` exist and are drawn in the bottom colour. */
  clampedBelow: boolean;
}

/** Decades shown on a log scale below the maximum. */
export const LOG_DECADES = 3;

/**
 * Colour range for data spanning [dataMin, dataMax] (both >= 0).
 * Linear: 0 to max. Log: at most LOG_DECADES decades below the maximum,
 * because a field null would otherwise stretch the scale without limit.
 * Returns null when there is nothing to scale (no valid data or zero field).
 */
export function colorRange(dataMin: number | null, dataMax: number | null, scale: ColorScale): ColorRange | null {
  if (dataMin === null || dataMax === null || !(dataMax > 0)) return null;
  if (scale === "linear") return { scale, min: 0, max: dataMax, clampedBelow: false };
  const floor = dataMax / 10 ** LOG_DECADES;
  return { scale, min: Math.max(dataMin, floor), max: dataMax, clampedBelow: dataMin < floor };
}

/** Position of `value` on the colour bar, 0 (bottom) to 1 (top), clamped. */
export function normalizeValue(value: number, range: ColorRange): number {
  let t: number;
  if (range.scale === "linear") {
    t = (value - range.min) / (range.max - range.min);
  } else {
    if (!(value > 0)) return 0;
    if (range.max === range.min) return 1;
    t = Math.log(value / range.min) / Math.log(range.max / range.min);
  }
  return Math.min(1, Math.max(0, t));
}

/** Inverse of `normalizeValue`: the value at colour-bar position t. */
export function valueAt(t: number, range: ColorRange): number {
  if (range.scale === "linear") return range.min + t * (range.max - range.min);
  return range.min * (range.max / range.min) ** t;
}

export interface Tick {
  /** Value in the same unit as the range. */
  value: number;
  /** Position on the colour bar, 0 to 1. */
  t: number;
}

/**
 * Tick marks for a colour bar. `toDisplay` converts range values to the
 * display unit so that ticks land on round numbers of that unit.
 */
export function colorTicks(range: ColorRange, toDisplay: (v: number) => number, fromDisplay: (v: number) => number): Tick[] {
  const lo = toDisplay(range.min);
  const hi = toDisplay(range.max);
  const ticks: number[] = [];
  if (range.scale === "log") {
    for (let e = Math.floor(Math.log10(lo) + 1e-9); e <= Math.floor(Math.log10(hi) + 1e-9); e++) {
      for (const m of [1, 2, 5]) {
        const v = m * 10 ** e;
        if (v >= lo * (1 - 1e-9) && v <= hi * (1 + 1e-9)) ticks.push(v);
      }
    }
  } else {
    const raw = (hi - lo) / 5;
    const power = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi * (1 + 1e-9); v += step) ticks.push(v);
  }
  return ticks.map((v) => ({ value: fromDisplay(v), t: normalizeValue(fromDisplay(v), range) }));
}

export const NO_DATA_COLORS: [RGB, RGB] = [
  [70, 74, 82],
  [128, 134, 144],
];
export const REDUCED_ACCURACY_COLOR: RGB = [255, 64, 160];
const NO_FIELD_COLOR: RGB = [40, 44, 52];

export interface SliceImageOptions {
  range: ColorRange | null;
  /** Draw reduced-accuracy cells in the flag colour instead of their value colour. */
  showFlags: boolean;
}

/**
 * RGBA image of a slice. Cells inside a winding are drawn as a grey hatch
 * ("no data"), never as a field value. Row 0 is the first data row.
 */
export function sliceImage(
  magnitude: Float32Array,
  mask: Uint8Array,
  width: number,
  height: number,
  { range, showFlags }: SliceImageOptions,
): Uint8Array {
  const out = new Uint8Array(width * height * 4);
  for (let j = 0; j < height; j++) {
    for (let i = 0; i < width; i++) {
      const k = j * width + i;
      const flags = mask[k]!;
      let color: RGB;
      if (flags & 1) {
        color = NO_DATA_COLORS[((i + j) >> 1) & 1]!;
      } else if (showFlags && flags & 2) {
        color = REDUCED_ACCURACY_COLOR;
      } else if (range === null) {
        color = NO_FIELD_COLOR;
      } else {
        color = viridis(normalizeValue(magnitude[k]!, range));
      }
      out[4 * k] = color[0];
      out[4 * k + 1] = color[1];
      out[4 * k + 2] = color[2];
      out[4 * k + 3] = 255;
    }
  }
  return out;
}
