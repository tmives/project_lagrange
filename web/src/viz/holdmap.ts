// A map of the hold as a picture: one cell per position of the ball's centre.
// Pure functions, shared by the 3D layer and the legend so that the picture
// and its key cannot disagree.
import { type HoldMapResult, MAP_FLAG_JUMP, MAP_FLAG_LIMIT_ACTIVE, MAP_FLAG_REDUCED_ACCURACY } from "../api/client";
import type { HoldStatus, Vec3 } from "../api/types";
import {
  type ColorRange,
  type ColorScale,
  colorRange,
  NO_DATA_COLORS,
  normalizeValue,
  REDUCED_ACCURACY_COLOR,
  type RGB,
  viridis,
} from "./colormaps";

/** A quantity of the hold that a map can show. */
export type MapQuantity = "held" | "peak_current" | "power" | "temperature" | "time_constant" | "reserve" | "field";

export const MAP_QUANTITIES: readonly MapQuantity[] = [
  "held",
  "peak_current",
  "power",
  "temperature",
  "time_constant",
  "reserve",
  "field",
];

export const MAP_QUANTITY_LABELS: Record<MapQuantity, string> = {
  held: "Held or not",
  peak_current: "Peak current",
  power: "Total power",
  temperature: "Coil temperature rise",
  time_constant: "Fall-away time",
  reserve: "Force reserve",
  field: "|B| at the ball",
};

/** How a position is drawn on the "held or not" map and as a dot in the 3D view. */
export type MapClass = "held" | "held_at_limit" | "over_current" | "no_balance" | "touches_winding";

export const MAP_CLASSES: readonly MapClass[] = ["held", "held_at_limit", "over_current", "no_balance", "touches_winding"];

export const MAP_CLASS_COLORS: Record<MapClass, RGB> = {
  held: [46, 160, 67],
  held_at_limit: [201, 182, 44],
  over_current: [219, 109, 40],
  no_balance: [176, 46, 46],
  touches_winding: [128, 134, 144],
};

export const MAP_CLASS_LABELS: Record<MapClass, string> = {
  held: "held within the limit",
  held_at_limit: "held, a coil at the limit",
  over_current: "balance only above the limit",
  no_balance: "no balance",
  touches_winding: "ball would touch a winding",
};

const NOT_EVALUATED_COLOR: RGB = [40, 44, 52];
const JUMP_DOT: RGB = [255, 255, 255];
const JUMP_RING: RGB = [0, 0, 0];

/** Texels along each side of one cell. */
export const CELL_TEXELS = 16;

export function nodeStatus(result: HoldMapResult, k: number): HoldStatus {
  return result.header.status_names[result.status[k]!] ?? "no_balance";
}

export function nodeClass(result: HoldMapResult, k: number): MapClass {
  const status = nodeStatus(result, k);
  if (status !== "feasible") return status;
  return result.flags[k]! & MAP_FLAG_LIMIT_ACTIVE ? "held_at_limit" : "held";
}

/** Positions of each class, in the order of MAP_CLASSES. */
export function classCounts(result: HoldMapResult): Record<MapClass, number> {
  const counts: Record<MapClass, number> = { held: 0, held_at_limit: 0, over_current: 0, no_balance: 0, touches_winding: 0 };
  for (let k = 0; k < result.status.length; k++) counts[nodeClass(result, k)]++;
  return counts;
}

/**
 * The value of a quantity at every node, in the unit the map is read in:
 * A, W, K above ambient (the hottest coil, if the hold is kept up), ms,
 * multiples of the ball's weight, T. Null for "held", which is not a
 * number. NaN where there is no value.
 */
export function mapValues(result: HoldMapResult, quantity: MapQuantity): Float32Array | null {
  switch (quantity) {
    case "held":
      return null;
    case "peak_current":
      return result.peakCurrent;
    case "power":
      return result.power;
    case "temperature":
      return result.temperatureRise;
    case "time_constant":
      return result.timeConstant;
    case "field":
      return result.field;
    case "reserve": {
      const weight = result.header.target.weight_mag_N;
      return result.reserve.map((v) => v / weight);
    }
  }
}

/** Colour range over the finite values, or null if there are none. */
export function mapRange(values: Float32Array, scale: ColorScale): ColorRange | null {
  let min = Infinity;
  let max = -Infinity;
  for (const v of values) {
    if (!Number.isFinite(v)) continue;
    min = Math.min(min, v);
    max = Math.max(max, v);
  }
  if (min > max) return null;
  if (max > 0) return colorRange(Math.max(min, 0), max, scale);
  // All zero (a reserve of nothing everywhere): a flat scale, so the cells still take the lowest colour.
  return { scale: "linear", min: 0, max: 1, clampedBelow: false };
}

/** Rows and columns of a slice map: [n_v, n_u], with u the lower of the two in-plane axes. */
export function mapGridShape(result: HoldMapResult): [number, number] {
  const [nz, ny, nx] = result.header.shape as [number, number, number];
  const lattice = result.header.lattice;
  if (lattice.kind !== "slice") throw new Error("Not a slice map");
  if (lattice.normal === "z") return [ny, nx];
  if (lattice.normal === "y") return [nz, nx];
  return [nz, ny];
}

export interface MapImage {
  pixels: Uint8Array;
  width: number;
  height: number;
}

export interface MapImageOptions {
  quantity: MapQuantity;
  /** Colour range of the values; ignored for "held". */
  range: ColorRange | null;
  /** Mark reduced-accuracy positions with a corner in the flag colour. */
  showFlags: boolean;
}

/**
 * RGBA image of a slice map, CELL_TEXELS texels per cell. A position is
 * coloured by its value; one that balances only above the current limit is
 * hatched, since it is not held; one where the best hold changes abruptly
 * toward a neighbour carries a dot. Row 0 is the first row of nodes.
 */
export function holdMapImage(result: HoldMapResult, { quantity, range, showFlags }: MapImageOptions): MapImage {
  const [rows, columns] = mapGridShape(result);
  const values = mapValues(result, quantity);
  const cell = CELL_TEXELS;
  const width = columns * cell;
  const height = rows * cell;
  const pixels = new Uint8Array(width * height * 4);
  const middle = (cell - 1) / 2;

  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < columns; i++) {
      const k = j * columns + i;
      const kind = nodeClass(result, k);
      const flags = result.flags[k]!;
      const value = values ? values[k]! : NaN;
      let base: RGB | null;
      if (kind === "touches_winding") base = null;
      else if (values === null) base = MAP_CLASS_COLORS[kind];
      else if (kind === "no_balance") base = MAP_CLASS_COLORS.no_balance;
      else if (Number.isNaN(value) || range === null) base = NOT_EVALUATED_COLOR;
      // A stable hold has no fall-away time, a coil that runs away no steady temperature: the top colour.
      else base = viridis(value === Infinity ? 1 : normalizeValue(value, range));
      const hatched = values !== null && kind === "over_current";

      for (let b = 0; b < cell; b++) {
        for (let a = 0; a < cell; a++) {
          let color: RGB = base ?? NO_DATA_COLORS[((a + b) >> 2) & 1]!;
          if (hatched && (a + b) % 8 < 3) color = [color[0] * 0.3, color[1] * 0.3, color[2] * 0.3];
          if (showFlags && flags & MAP_FLAG_REDUCED_ACCURACY && a + b < cell / 2) color = REDUCED_ACCURACY_COLOR;
          if (flags & MAP_FLAG_JUMP) {
            const r = Math.hypot(a - middle, b - middle);
            if (r < cell * 0.14) color = JUMP_DOT;
            else if (r < cell * 0.22) color = JUMP_RING;
          }
          const o = 4 * ((j * cell + b) * width + i * cell + a);
          pixels[o] = color[0];
          pixels[o + 1] = color[1];
          pixels[o + 2] = color[2];
          pixels[o + 3] = 255;
        }
      }
    }
  }
  return { pixels, width, height };
}

export interface MapPlacement {
  /** Centre of the picture [m]. */
  center: Vec3;
  /** In-plane unit vectors: columns run along u, rows along v. */
  u: Vec3;
  v: Vec3;
  /** Size of the picture along u and v [m]: the cut of the region plus half a cell all round. */
  size: [number, number];
}

const IN_PLANE: Record<"x" | "y" | "z", [0 | 1 | 2, 0 | 1 | 2]> = { x: [1, 2], y: [0, 2], z: [0, 1] };
const UNIT: [Vec3, Vec3, Vec3] = [
  [1, 0, 0],
  [0, 1, 0],
  [0, 0, 1],
];

/** Where a slice map sits in space. Every cell is centred on its node, so the outer cells reach past the region. */
export function mapPlacement(result: HoldMapResult): MapPlacement {
  const { lattice, bounds_m, spacing_m } = result.header;
  if (lattice.kind !== "slice") throw new Error("Not a slice map");
  const [iu, iv] = IN_PLANE[lattice.normal];
  const lower = bounds_m.lower_m;
  const upper = bounds_m.upper_m;
  return {
    center: [(lower[0] + upper[0]) / 2, (lower[1] + upper[1]) / 2, (lower[2] + upper[2]) / 2],
    u: UNIT[iu],
    v: UNIT[iv],
    size: [upper[iu] - lower[iu] + spacing_m[iu], upper[iv] - lower[iv] + spacing_m[iv]],
  };
}

/** Index of the node closest to `point`. */
export function nearestNode(result: HoldMapResult, point: readonly number[]): number {
  let best = 0;
  let bestDistance = Infinity;
  for (let k = 0; k < result.status.length; k++) {
    const d = Math.hypot(
      result.points[3 * k]! - point[0]!,
      result.points[3 * k + 1]! - point[1]!,
      result.points[3 * k + 2]! - point[2]!,
    );
    if (d < bestDistance) {
      best = k;
      bestDistance = d;
    }
  }
  return best;
}

/** Position of node `k` [m], rounded to 1 µm (the arrays are float32). */
export function nodePosition(result: HoldMapResult, k: number): Vec3 {
  const at = (c: number) => Math.round(result.points[3 * k + c]! * 1e6) / 1e6;
  return [at(0), at(1), at(2)];
}
