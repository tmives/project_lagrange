import { beforeEach, describe, expect, it } from "vitest";

import type { HoldMapResult } from "../src/api/client";
import type {
  HoldMapHeader,
  MapLattice,
  ModelInfo,
  PresetInfo,
  Scene,
  Scorecard,
  ScoreStatistic,
  Target,
} from "../src/api/types";
import { layoutKey, regionsKey, sliceLattice, volumeLattice, withCoilCurrents } from "../src/state/scene";
import {
  compareScorecards,
  comparisonCaveat,
  flagText,
  formatScore,
  rankKey,
  scoreRows,
  verdict,
} from "../src/state/score";
import { DEFAULT_HOLD, DEFAULT_SCORE, DEFAULT_VIEW, useApp } from "../src/state/store";
import { NO_DATA_COLORS, viridis } from "../src/viz/colormaps";
import {
  CELL_TEXELS,
  classCounts,
  holdMapImage,
  MAP_CLASS_COLORS,
  mapCells,
  mapGridShape,
  mapRange,
  mapValues,
  nearestNode,
  nodeClass,
  nodePosition,
} from "../src/viz/holdmap";

const BALL: Target = {
  name: "Ball",
  position_m: [0, 0, 0],
  diameter_m: 0.0127,
  remanence_T: 1.3,
  density_kg_m3: 7500,
  moment_A_m2: null,
  mass_kg: null,
  moment_direction: null,
};
const LIMITS = { max_current_A: 5, min_field_T: 5e-4 };
const WEIGHT = 0.07888;

function scene(target: Target | null = BALL): Scene {
  const coil = (id: string, z: number) => ({
    id,
    name: id,
    geometry: {
      position_m: [0, 0, z] as [number, number, number],
      orientation_quat_xyzw: [0, 0, 0, 1] as [number, number, number, number],
      inner_radius_m: 0.03,
      outer_radius_m: 0.05,
      length_m: 0.03,
      turns: 200,
      fill_factor: 0.6,
    },
    drive: { current_A: 3, polarity: 1 as const, enabled: true },
  });
  return {
    schema_version: 1,
    workspace: {
      shape: "box",
      bounds_m: [[-0.05, -0.05, -0.05], [0.05, 0.05, 0.05]],
      grid_spacing_m: 0.0127,
      ball_clearance_m: 0.003,
      coil_keepout_m: 0.005,
    },
    coils: [coil("top", 0.09), coil("bottom", -0.09)],
    drive_mode: null,
    target,
  };
}

const statistic = (worst: number | null, median: number | null, count = 6): ScoreStatistic => ({
  worst,
  median,
  best: median,
  worst_position_m: worst === null ? null : [0.04, 0, -0.02],
  count: worst === null ? 0 : count,
});

function scorecard(patch: Partial<Scorecard> = {}): Scorecard {
  return {
    n_positions: 6,
    n_feasible: 3,
    n_limit_active: 1,
    n_over_current: 1,
    n_no_balance: 1,
    n_touches_winding: 1,
    n_reduced_accuracy: 0,
    coverage: 0.5,
    full_coverage: false,
    power_W: statistic(40, 10, 4),
    peak_current_A: statistic(8, 3, 4),
    time_constant_ms: statistic(9, 24, 4),
    B_mag_T: statistic(5e-4, 1.2e-3, 4),
    reserve_N: statistic(0.5 * WEIGHT, 1.25 * WEIGHT, 3),
    frozen_reserve_N: statistic(0, 0.4 * WEIGHT, 3),
    reserve_count: 6,
    reserve_requirement_N: 0.5 * WEIGHT,
    n_reserve_short: 0,
    reserve_met: true,
    n_jump_positions: 2,
    n_jump_pairs: 1,
    n_pairs: 3,
    temperature_rise_K: statistic(48.3, 12, 3),
    max_rise_K: 40,
    n_over_temperature: 1,
    objective_W: null,
    flags: ["no_balance", "touches_winding", "over_current"],
    ...patch,
  };
}

/**
 * A 3 x 2 map on the plane y = 0 (x across, z up), nodes 10 mm apart:
 *
 *   z = 0.01:  held at the limit | over current | touches a winding
 *   z = 0:     held              | held, jump   | no balance, jump
 */
function sliceMap(lattice: MapLattice = { kind: "slice", normal: "y", offset_m: 0, counts: [3, 2] }): HoldMapResult {
  const nan = Number.NaN;
  const header = {
    kind: "hold_map",
    lattice,
    region_m: { shape: "box", lower_m: [-0.04, -0.04, -0.04], upper_m: [0.04, 0.04, 0.04] },
    bounds_m: { lower_m: [-0.01, 0, 0], upper_m: [0.01, 0, 0.01] },
    shape: [2, 1, 3],
    spacing_m: [0.01, 0, 0.01],
    limits: LIMITS,
    heat: { film_coefficient_W_per_m2_K: 12, ambient_C: 25, max_rise_K: 40 },
    orientation: "free",
    target: { moment_A_m2: 1.1095, mass_kg: 0.008044, weight_N: [0, 0, -WEIGHT], weight_mag_N: WEIGHT },
    active_coil_ids: ["top", "bottom"],
    status_names: ["feasible", "over_current", "no_balance", "touches_winding"],
    reserve_stride: 1,
    scorecard: scorecard(),
    keepout: [],
    compute: { elapsed_ms: 4200, basis_hits: 2, basis_misses: 0 },
    arrays: [],
  } as unknown as HoldMapHeader;
  return {
    header,
    points: new Float32Array([-0.01, 0, 0, 0, 0, 0, 0.01, 0, 0, -0.01, 0, 0.01, 0, 0, 0.01, 0.01, 0, 0.01]),
    status: new Uint8Array([0, 0, 2, 0, 1, 3]),
    flags: new Uint8Array([0, 4, 4, 1, 2, 0]),
    peakCurrent: new Float32Array([2, 3, nan, 5, 8, nan]),
    power: new Float32Array([4, 10, nan, 20, 40, nan]),
    timeConstant: new Float32Array([30, Infinity, nan, 12, 9, nan]),
    field: new Float32Array([5e-4, 1e-3, nan, 2e-3, 3e-3, nan]),
    reserve: new Float32Array([1.5 * WEIGHT, WEIGHT, nan, 0.5 * WEIGHT, nan, nan]),
    frozenReserve: new Float32Array([0.5 * WEIGHT, 0, nan, 0.4 * WEIGHT, nan, nan]),
    temperatureRise: new Float32Array([6, 12, nan, 48.3, Infinity, nan]),
  };
}

function texel(image: { pixels: Uint8Array; width: number }, column: number, row: number, a: number, b: number) {
  const o = 4 * ((row * CELL_TEXELS + b) * image.width + column * CELL_TEXELS + a);
  return Array.from(image.pixels.subarray(o, o + 4));
}

describe("hold map: what a position is", () => {
  it("sorts the positions into held, held at the limit, over the limit, no balance, touching", () => {
    const map = sliceMap();
    expect([0, 1, 2, 3, 4, 5].map((k) => nodeClass(map, k))).toEqual([
      "held",
      "held",
      "no_balance",
      "held_at_limit",
      "over_current",
      "touches_winding",
    ]);
    expect(classCounts(map)).toEqual({ held: 2, held_at_limit: 1, over_current: 1, no_balance: 1, touches_winding: 1 });
  });

  it("reads the reserve in multiples of the ball's weight and leaves the rest in wire units", () => {
    const map = sliceMap();
    expect(mapValues(map, "held")).toBeNull();
    expect(mapValues(map, "power")).toBe(map.power);
    expect(mapValues(map, "peak_current")).toBe(map.peakCurrent);
    expect(mapValues(map, "time_constant")).toBe(map.timeConstant);
    expect(mapValues(map, "field")).toBe(map.field);
    const reserve = mapValues(map, "reserve")!;
    expect(reserve[0]).toBeCloseTo(1.5, 6);
    expect(reserve[3]).toBeCloseTo(0.5, 6);
    expect(reserve[4]).toBeNaN();
  });

  it("takes the colour range over the finite values only", () => {
    const map = sliceMap();
    expect(mapRange(map.power, "linear")).toEqual({ scale: "linear", min: 0, max: 40, clampedBelow: false });
    expect(mapRange(map.power, "log")).toEqual({ scale: "log", min: 4, max: 40, clampedBelow: false });
    // A stable hold has no fall-away time: infinity is left out of the range.
    expect(mapRange(map.timeConstant, "linear")?.max).toBe(30);
    expect(mapRange(new Float32Array([Number.NaN, Number.NaN]), "log")).toBeNull();
    // A reserve of nothing everywhere still gets a scale.
    expect(mapRange(new Float32Array([0, 0]), "log")).toEqual({ scale: "linear", min: 0, max: 1, clampedBelow: false });
  });
});

describe("hold map: the picture", () => {
  it("has one square cell per position, rows along the higher in-plane axis", () => {
    const map = sliceMap();
    expect(mapGridShape(map)).toEqual([2, 3]);
    const image = holdMapImage(map, { quantity: "held", range: null, showFlags: false });
    expect([image.width, image.height]).toEqual([3 * CELL_TEXELS, 2 * CELL_TEXELS]);
    expect(image.pixels.length).toBe(image.width * image.height * 4);
  });

  it("reads rows and columns off the plane's normal", () => {
    const shaped = (normal: "x" | "y" | "z", shape: number[]) => {
      const map = sliceMap({ kind: "slice", normal, offset_m: 0, counts: [2, 2] });
      return mapGridShape({ ...map, header: { ...map.header, shape } });
    };
    expect(shaped("z", [1, 4, 5])).toEqual([4, 5]);
    expect(shaped("y", [4, 1, 5])).toEqual([4, 5]);
    expect(shaped("x", [4, 5, 1])).toEqual([4, 5]);
    expect(() => mapGridShape(sliceMap({ kind: "volume", counts: [3, 1, 2] }))).toThrow("Not a slice map");
  });

  it("colours held-or-not by class and hatches a position where the ball would touch a winding", () => {
    const image = holdMapImage(sliceMap(), { quantity: "held", range: null, showFlags: false });
    expect(texel(image, 0, 0, 0, 0)).toEqual([...MAP_CLASS_COLORS.held, 255]);
    expect(texel(image, 0, 1, 0, 0)).toEqual([...MAP_CLASS_COLORS.held_at_limit, 255]);
    expect(texel(image, 1, 1, 0, 0)).toEqual([...MAP_CLASS_COLORS.over_current, 255]);
    expect(texel(image, 2, 0, 0, 0)).toEqual([...MAP_CLASS_COLORS.no_balance, 255]);
    const hatch = new Set([0, 4].map((a) => texel(image, 2, 1, a, 0).slice(0, 3).join()));
    expect(hatch).toEqual(new Set(NO_DATA_COLORS.map((c) => c.join())));
  });

  it("colours a quantity by value and hatches a position that is not held within the limit", () => {
    const map = sliceMap();
    const range = mapRange(map.power, "linear")!;
    const image = holdMapImage(map, { quantity: "power", range, showFlags: false });
    expect(texel(image, 0, 0, 0, 0)).toEqual([...viridis(4 / 40), 255]);
    expect(texel(image, 0, 1, 0, 0)).toEqual([...viridis(20 / 40), 255]);
    // Over the limit: the value's colour, with dark stripes.
    const top = viridis(1);
    expect(texel(image, 1, 1, 4, 0)).toEqual([...top, 255]);
    expect(texel(image, 1, 1, 0, 0)).toEqual([...top.map((c) => Math.floor(c * 0.3)), 255]);
    // No balance has no value: it keeps its own colour.
    expect(texel(image, 2, 0, 0, 0)).toEqual([...MAP_CLASS_COLORS.no_balance, 255]);
  });

  it("draws a stable hold in the top colour of the fall-away time and an unevaluated reserve as no value", () => {
    const map = sliceMap();
    const time = holdMapImage(map, { quantity: "time_constant", range: mapRange(map.timeConstant, "linear"), showFlags: false });
    expect(texel(time, 1, 0, 0, 0)).toEqual([...viridis(1), 255]);
    const reserve = mapValues(map, "reserve")!;
    const image = holdMapImage(map, { quantity: "reserve", range: mapRange(reserve, "linear"), showFlags: false });
    // Over the limit there is no reserve: hatched over the no-value colour, not a point on the scale.
    expect(texel(image, 1, 1, 4, 0)).toEqual([40, 44, 52, 255]);
  });

  it("marks a jump with a dot in the middle of the cell and reduced accuracy with a corner", () => {
    const map = sliceMap();
    const range = mapRange(map.power, "linear")!;
    const middle = CELL_TEXELS / 2;
    const plain = holdMapImage(map, { quantity: "power", range, showFlags: false });
    expect(texel(plain, 1, 0, middle, middle)).toEqual([255, 255, 255, 255]);
    expect(texel(plain, 2, 0, middle, middle)).toEqual([255, 255, 255, 255]);
    expect(texel(plain, 0, 0, middle, middle)).toEqual([...viridis(4 / 40), 255]);
    expect(texel(plain, 1, 1, 1, 1)).not.toEqual([255, 64, 160, 255]);
    const flagged = holdMapImage(map, { quantity: "power", range, showFlags: true });
    expect(texel(flagged, 1, 1, 1, 1)).toEqual([255, 64, 160, 255]);
    expect(texel(flagged, 0, 0, 1, 1)).toEqual([...viridis(4 / 40), 255]);
  });
});

describe("hold map: where the picture is", () => {
  it("puts every node in the middle of its cell, so the picture reaches half a cell past the lattice", () => {
    const map = sliceMap();
    const { positions, uvs, indices } = mapCells(map);
    expect(positions.length).toBe(6 * 4 * 3);
    expect(uvs.length).toBe(6 * 4 * 2);
    expect(Array.from(indices.subarray(0, 6))).toEqual([0, 1, 2, 0, 2, 3]);
    expect(Array.from(indices.subarray(30))).toEqual([20, 21, 22, 20, 22, 23]);
    const corner = (cell: number, k: number) => Array.from(positions.subarray(3 * (4 * cell + k), 3 * (4 * cell + k) + 3));
    const close = (a: number[], b: number[]) => a.forEach((v, c) => expect(v).toBeCloseTo(b[c]!, 9));
    // The first cell, around the node at (-10, 0, 0) mm: 10 mm square.
    close(corner(0, 0), [-0.015, 0, -0.005]);
    close(corner(0, 1), [-0.005, 0, -0.005]);
    close(corner(0, 2), [-0.005, 0, 0.005]);
    close(corner(0, 3), [-0.015, 0, 0.005]);
    // The last one, around (10, 0, 10) mm: the picture spans 30 mm by 20 mm about (0, 0, 5) mm.
    close(corner(5, 2), [0.015, 0, 0.015]);
    // Neighbouring cells share their corners.
    close(corner(1, 0), corner(0, 1));
    close(corner(3, 1), corner(0, 2));
    // A cell is one tile of the picture: column over columns, row over rows.
    expect(Array.from(uvs.subarray(0, 8))).toEqual([0, 0, 1 / 3, 0, 1 / 3, 0.5, 0, 0.5].map(Math.fround));
    expect(Array.from(uvs.subarray(40))).toEqual([2 / 3, 0.5, 1, 0.5, 1, 1, 2 / 3, 1].map(Math.fround));
    // Every node is at the mean of its cell's corners.
    for (let k = 0; k < 6; k++) {
      const mean = [0, 1, 2].map((c) => (corner(k, 0)[c]! + corner(k, 1)[c]! + corner(k, 2)[c]! + corner(k, 3)[c]!) / 4);
      close(mean, Array.from(map.points.subarray(3 * k, 3 * k + 3)));
    }
  });

  it("bends the cells with the lattice of a sphere", () => {
    // The 3 x 3 nodes of the cut of a spherical region of radius 20 mm by the plane z = 0.
    const d = 0.02 / Math.SQRT2;
    const disc: HoldMapResult = {
      ...sliceMap({ kind: "slice", normal: "z", offset_m: 0, counts: [3, 3] }),
      points: new Float32Array([-d, -d, 0, 0, -0.02, 0, d, -d, 0, -0.02, 0, 0, 0, 0, 0, 0.02, 0, 0, -d, d, 0, 0, 0.02, 0, d, d, 0]),
      status: new Uint8Array(9),
      flags: new Uint8Array(9),
    };
    disc.header = {
      ...disc.header,
      shape: [1, 3, 3],
      region_m: { shape: "sphere", center_m: [0, 0, 0], radius_m: 0.02 },
    } as HoldMapHeader;
    expect(mapGridShape(disc)).toEqual([3, 3]);
    const { positions } = mapCells(disc);
    expect(positions.length).toBe(9 * 12);
    const corner = (cell: number, k: number) => Array.from(positions.subarray(3 * (4 * cell + k), 3 * (4 * cell + k) + 3));
    // The middle cell is the square between the four means of the nodes around each of its corners.
    const inner = (0.02 + d) / 4;
    [corner(4, 0), corner(4, 1), corner(4, 2), corner(4, 3)].forEach((at, k) => {
      expect(at[0]).toBeCloseTo([-inner, inner, inner, -inner][k]!, 9);
      expect(at[1]).toBeCloseTo([-inner, -inner, inner, inner][k]!, 9);
      expect(at[2]).toBe(0);
    });
    // The picture keeps the symmetry of the lattice, and its outer cells reach past the circle.
    for (let cell = 0; cell < 9; cell++) {
      for (let k = 0; k < 4; k++) {
        const [x, y] = corner(cell, k);
        const mirrored = corner(8 - cell, (k + 2) % 4);
        expect(mirrored[0]).toBeCloseTo(-x!, 9);
        expect(mirrored[1]).toBeCloseTo(-y!, 9);
      }
    }
    // The outer nodes are on the circle of the cut, and the picture ends on the circle half a ring outside it:
    // above the outer nodes, and above the middle of each pair of them.
    expect(corner(8, 2)[0]).toBeCloseTo(1.5 * d, 7);
    expect(corner(8, 2)[1]).toBeCloseTo(1.5 * d, 7);
    expect(corner(5, 1)[0]).toBeCloseTo(0.03 * Math.cos(Math.PI / 8), 7);
    expect(corner(5, 1)[1]).toBeCloseTo(-0.03 * Math.sin(Math.PI / 8), 7);
    for (const [cell, k] of [[0, 0], [0, 1], [1, 1], [2, 1], [5, 1], [5, 2], [8, 2], [7, 2], [7, 3], [6, 3], [3, 0]] as const) {
      expect(Math.hypot(...corner(cell, k))).toBeCloseTo(0.03, 7);
    }
    // A click lands on the node of the cell it is in.
    expect(nearestNode(disc, [0.012, 0.012, 0])).toBe(8);
    expect(nearestNode(disc, [0.017, 0.002, 0])).toBe(5);
  });

  it("has nothing to draw where the cut is a single point", () => {
    const point: HoldMapResult = {
      ...sliceMap({ kind: "slice", normal: "z", offset_m: 0.02, counts: [3, 3] }),
      points: new Float32Array([0, 0, 0.02]),
      status: new Uint8Array(1),
      flags: new Uint8Array(1),
    };
    point.header = { ...point.header, shape: [1, 1, 1] } as HoldMapHeader;
    const { positions } = mapCells(point);
    expect(Array.from(positions)).toEqual([0, 0, 0.02, 0, 0, 0.02, 0, 0, 0.02, 0, 0, 0.02].map(Math.fround));
  });

  it("finds the node under a point and gives its position without float32 residue", () => {
    const map = sliceMap();
    expect(nearestNode(map, [0.004, 0, 0.001])).toBe(1);
    expect(nearestNode(map, [0.006, 0.002, 0.009])).toBe(5);
    expect(nodePosition(map, 5)).toEqual([0.01, 0, 0.01]);
    expect(nodePosition(map, 0)).toEqual([-0.01, 0, 0]);
  });
});

describe("maps: what a request is and what it depends on", () => {
  it("cuts the region on the slice plane, at the slice's position", () => {
    expect(sliceLattice("xz", 0.01, 9)).toEqual({ kind: "slice", normal: "y", offset_m: 0.01, counts: [9, 9] });
    expect(sliceLattice("xy", -0.02, 5)).toEqual({ kind: "slice", normal: "z", offset_m: -0.02, counts: [5, 5] });
    expect(sliceLattice("yz", 0, 7)).toEqual({ kind: "slice", normal: "x", offset_m: 0, counts: [7, 7] });
    expect(volumeLattice(5)).toEqual({ kind: "volume", counts: [5, 5, 5] });
  });

  it("does not ask again when the ball is moved or the currents change", () => {
    const base = scene();
    const key = layoutKey(base, LIMITS);
    expect(layoutKey({ ...base, target: { ...BALL, position_m: [0.01, 0, -0.02] } }, LIMITS)).toBe(key);
    expect(layoutKey(withCoilCurrents(base, { top: -2.5, bottom: 1 }), LIMITS)).toBe(key);
    expect(layoutKey({ ...base, workspace: { ...base.workspace, grid_spacing_m: 0.02 } }, LIMITS)).toBe(key);
  });

  it("asks again when the layout, the ball, the region or the limits change", () => {
    const base = scene();
    const key = layoutKey(base, LIMITS);
    const moved = base.coils.map((c, k) =>
      k === 0 ? { ...c, geometry: { ...c.geometry, position_m: [0, 0, 0.1] as [number, number, number] } } : c,
    );
    expect(layoutKey({ ...base, coils: moved }, LIMITS)).not.toBe(key);
    const off = base.coils.map((c, k) => (k === 1 ? { ...c, drive: { ...c.drive, enabled: false } } : c));
    expect(layoutKey({ ...base, coils: off }, LIMITS)).not.toBe(key);
    expect(layoutKey({ ...base, target: { ...BALL, diameter_m: 0.01 } }, LIMITS)).not.toBe(key);
    expect(layoutKey({ ...base, target: { ...BALL, moment_direction: [0, 0, 1] } }, LIMITS)).not.toBe(key);
    expect(layoutKey({ ...base, workspace: { ...base.workspace, ball_clearance_m: 0.005 } }, LIMITS)).not.toBe(key);
    expect(layoutKey(base, { ...LIMITS, max_current_A: 8 })).not.toBe(key);
    expect(layoutKey(scene(null), LIMITS)).toBeNull();
  });

  it("asks for the regions again only when a coil, the ball's size or the workspace changes", () => {
    const base = scene();
    const key = regionsKey(base);
    expect(regionsKey(withCoilCurrents(base, { top: 1 }))).toBe(key);
    expect(regionsKey({ ...base, target: { ...BALL, position_m: [0.01, 0, 0] } })).toBe(key);
    expect(regionsKey({ ...base, target: { ...BALL, diameter_m: 0.02 } })).not.toBe(key);
    expect(regionsKey({ ...base, workspace: { ...base.workspace, coil_keepout_m: 0.01 } })).not.toBe(key);
    expect(regionsKey(scene(null))).not.toBe(key);
  });
});

describe("scorecard: rows and words", () => {
  it("lists worst and median in display units", () => {
    const rows = scoreRows(scorecard(), WEIGHT, "mT");
    expect(rows.map((r) => r.key)).toEqual(["power", "peak_current", "temperature", "time_constant", "reserve", "frozen_reserve", "field"]);
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect([by.power!.worst, by.power!.median, by.power!.unit]).toEqual([40, 10, "W"]);
    expect(by.reserve!.worst).toBeCloseTo(0.5, 12);
    expect(by.reserve!.median).toBeCloseTo(1.25, 12);
    expect(by.field!.worst).toBeCloseTo(0.5, 12);
    expect(scoreRows(scorecard(), WEIGHT, "G").at(-1)!.worst).toBeCloseTo(5, 12);
    expect(by.power!.worstIs).toBe("largest");
    expect(by.time_constant!.worstIs).toBe("smallest");
    expect(by.power!.worstPosition_m).toEqual([0.04, 0, -0.02]);
  });

  it("shows a missing figure as a dash and solver residue as zero", () => {
    const rows = scoreRows(scorecard({ reserve_N: statistic(null, null) }), WEIGHT, "mT");
    expect(rows[4]!.worst).toBeNull();
    expect(formatScore(null)).toBe("—");
    expect(formatScore(3.2e-13)).toBe("0");
    expect(formatScore(127.84)).toBe("127.8");
    expect(formatScore(0.01846)).toBe("0.01846");
  });

  it("says each flag in a sentence", () => {
    const card = scorecard({ n_reserve_short: 2 });
    expect(flagText("over_current", card, LIMITS, WEIGHT)).toBe(
      "Not held within 5 A at 1 of 6 positions: holding everywhere sampled takes 8.00 A.",
    );
    expect(flagText("no_balance", card, LIMITS, WEIGHT)).toBe("No currents balance the ball at 1 position.");
    expect(flagText("touches_winding", card, LIMITS, WEIGHT)).toBe("The ball would touch a winding at 1 position.");
    expect(flagText("reserve_short", card, LIMITS, WEIGHT)).toBe(
      "Force reserve below 0.50 × weight at 2 of 3 positions checked.",
    );
    expect(flagText("inside_keepout", card, LIMITS, WEIGHT)).toBe("A winding is inside the coil keep-out.");
  });
});

describe("scorecard: ranking", () => {
  const cube = scorecard({ objective_W: 127.84, n_positions: 125, n_feasible: 108, flags: ["over_current"] });
  const corners = scorecard({ objective_W: 84.6, n_positions: 125, n_feasible: 100, flags: ["over_current", "reserve_short"] });
  const everywhere = scorecard({ objective_W: 200, n_positions: 125, n_feasible: 125, full_coverage: true, flags: [] });
  const unbalanced = scorecard({ objective_W: null });

  it("ranks on worst-case power, flagged layouts included", () => {
    expect(rankKey(cube)).toEqual([0, 127.84]);
    expect(compareScorecards(corners, cube)).toBeLessThan(0);
    expect(compareScorecards(cube, corners)).toBeGreaterThan(0);
    expect(compareScorecards(cube, cube)).toBe(0);
    expect(compareScorecards(everywhere, cube)).toBeGreaterThan(0);
  });

  it("ranks a layout with a position that has no balance last", () => {
    expect(rankKey(unbalanced)).toEqual([0, Infinity]);
    expect(compareScorecards(unbalanced, cube)).toBeGreaterThan(0);
    expect(compareScorecards(unbalanced, unbalanced)).toBe(0);
  });

  it("can put layouts that hold everywhere first", () => {
    expect(compareScorecards(everywhere, corners, true)).toBeLessThan(0);
    expect(compareScorecards(corners, cube, true)).toBeLessThan(0);
  });

  it("states the comparison with the coverage of both", () => {
    expect(verdict(corners, cube)).toBe(
      "Ahead of the reference on worst-case power: 84.6 W against 128 W. " +
        "It holds 100 of 125 positions within the limit, the reference 108 of 125.",
    );
    expect(verdict(cube, corners)).toContain("Behind the reference");
    expect(verdict(cube, cube)).toContain("Level with the reference on worst-case power (128 W).");
    expect(verdict(scorecard({ objective_W: 127.9 }), cube)).toContain("Level with the reference on worst-case power (128 W).");
    expect(verdict(unbalanced, cube)).toContain("no balance somewhere against 128 W");
  });

  it("warns when the two were not scored alike", () => {
    expect(comparisonCaveat(LIMITS, 5, { limits: LIMITS, nodes: 5 })).toBeNull();
    expect(comparisonCaveat(LIMITS, 5, { limits: { ...LIMITS, max_current_A: 8 }, nodes: 5 })).toBe(
      "The reference was scored with other limits.",
    );
    expect(comparisonCaveat(LIMITS, 5, { limits: { ...LIMITS, max_current_A: 8 }, nodes: 3 })).toBe(
      "The reference was scored with other limits and another lattice.",
    );
  });
});

describe("store: score mode and the slice quantity", () => {
  const model = { default_target: BALL, default_hold_limits: LIMITS } as ModelInfo;
  const presets = [{ id: "cube", name: "Six-coil cube", description: "" }] as PresetInfo[];
  const scored = (card: Scorecard): HoldMapResult => {
    const map = sliceMap({ kind: "volume", counts: [3, 3, 3] });
    return { ...map, header: { ...map.header, scorecard: card } };
  };

  beforeEach(() => {
    useApp.setState({
      scene: null,
      presetId: null,
      presets,
      selection: null,
      view: DEFAULT_VIEW,
      hold: DEFAULT_HOLD,
      score: DEFAULT_SCORE,
      model,
    });
    useApp.getState().loadScene(scene(null), "cube");
  });

  it("starts off, on a 5 x 5 x 5 lattice, with the field on the slice", () => {
    expect(useApp.getState().score).toEqual({ active: false, nodes: 5, showPositions: true, reference: null });
    expect(useApp.getState().view.slice.quantity).toBe("B");
    expect(useApp.getState().view.slice.mapNodes).toBe(9);
  });

  it("adds the default ball when switched on without one, and keeps the selection", () => {
    const selection = useApp.getState().selection;
    useApp.getState().setScoreActive(true);
    expect(useApp.getState().score.active).toBe(true);
    expect(useApp.getState().scene?.target).toEqual(BALL);
    expect(useApp.getState().selection).toEqual(selection);
  });

  it("stays on, with its ball, when another arrangement is loaded: that is how two are compared", () => {
    useApp.getState().setScoreActive(true);
    useApp.getState().setSliceView({ quantity: "power" });
    useApp.getState().loadScene(scene(null), "cube");
    expect(useApp.getState().score.active).toBe(true);
    expect(useApp.getState().scene?.target).toEqual(BALL);
    expect(useApp.getState().view.slice.quantity).toBe("power");
    expect(useApp.getState().results.score.data).toBeNull();
  });

  it("switches off, and the slice goes back to the field, when the ball is removed", () => {
    useApp.getState().setScoreActive(true);
    useApp.getState().setSliceView({ quantity: "held" });
    useApp.getState().removeTarget();
    expect(useApp.getState().score.active).toBe(false);
    expect(useApp.getState().view.slice.quantity).toBe("B");
  });

  it("keeps a finished scorecard as the reference, named after the arrangement", () => {
    useApp.getState().setScoreActive(true);
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference).toBeNull();

    const card = scorecard({ objective_W: 127.84 });
    useApp.getState().setResult("score", { data: scored(card), status: "loading", error: null });
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference).toBeNull();

    useApp.getState().setResult("score", { status: "ready" });
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference).toEqual({ label: "Six-coil cube", card, limits: LIMITS, nodes: 5 });

    // The reference outlives a change of arrangement and of the lattice.
    useApp.getState().setScore({ nodes: 3 });
    useApp.getState().loadScene(scene(null), "cube");
    expect(useApp.getState().score.reference?.label).toBe("Six-coil cube");
    expect(useApp.getState().score.nodes).toBe(3);

    useApp.getState().clearScoreReference();
    expect(useApp.getState().score.reference).toBeNull();
  });

  it("says in the reference's name when the arrangement was edited by hand", () => {
    useApp.getState().setScoreActive(true);
    useApp.getState().updateGeometry("top", { position_m: [0, 0, 0.12] });
    useApp.getState().setResult("score", { data: scored(scorecard()), status: "ready", error: null });
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference?.label).toBe("Six-coil cube, edited");

    // Currents are not part of the arrangement.
    useApp.getState().loadScene(scene(null), "cube");
    useApp.getState().updateDrive("top", { current_A: 1 });
    useApp.getState().setResult("score", { data: scored(scorecard()), status: "ready", error: null });
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference?.label).toBe("Six-coil cube");

    useApp.setState({ presetId: null });
    useApp.getState().keepScoreReference();
    expect(useApp.getState().score.reference?.label).toBe("Custom layout, 2 coils");
  });
});
