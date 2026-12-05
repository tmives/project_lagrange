import { beforeEach, describe, expect, it } from "vitest";

import type { HoldMapResult } from "../src/api/client";
import type { CoilWinding, HoldLimits, Scene, Scorecard, ScoreStatistic, WindingReport } from "../src/api/types";
import { coilTemperature } from "../src/panels/HoldPanel";
import {
  DEFAULT_OPTIMISE,
  DEFAULT_WINDING,
  optimiseRequest,
  windingError,
  windingRequest,
  type WindingSettings,
} from "../src/state/optimise";
import { holdKey, layoutKey, windingKey } from "../src/state/scene";
import { comparisonCaveat, flagText, scoreRows } from "../src/state/score";
import { DEFAULT_HOLD, DEFAULT_OPTIMISE_MODE, DEFAULT_WINDING_PANEL, useApp } from "../src/state/store";
import {
  DEFAULT_HEAT,
  designFileText,
  driverText,
  formatMass,
  formatRise,
  groupLabel,
  windingCsv,
  windingGroups,
  windingRows,
  windingShort,
  wireText,
} from "../src/state/winding";
import { MAP_QUANTITIES, MAP_QUANTITY_LABELS, mapRange, mapValues } from "../src/viz/holdmap";

const LIMITS: HoldLimits = { max_current_A: 5, min_field_T: 5e-4, peak_current_A: 7.5 };

function coil(k: number, patch: Partial<CoilWinding> = {}): CoilWinding {
  return {
    coil_id: `c${k}`,
    name: `Coil ${k}`,
    inner_diameter_m: 0.0696,
    outer_diameter_m: 0.1412,
    length_m: 0.0525,
    turns: 429,
    fill_factor: 0.599,
    wire_diameter_m: 1.828e-3,
    wire_area_m2: 2.6245e-6,
    awg: 13,
    awg_exact: true,
    layers: 19.6,
    turns_per_layer: 21.9,
    wire_length_m: 142.05,
    copper_mass_kg: 3.34,
    resistance_ohm: 0.9332,
    resistance_hot_ohm: 1.0982,
    inductance_H: 14.09e-3,
    time_constant_ms: 15.1,
    continuous_current_A: 5.054,
    continuous_ampere_turns_A: 2168,
    continuous_power_W: 28.05,
    hold_rise_K: 39.0,
    within_heat_limit: true,
    peak_ampere_turns_A: 3217.5,
    peak_voltage_V: 8.236,
    peak_power_W: 61.77,
    ampere_turn_rate_A_per_s: 479.9e3,
    ...patch,
  };
}

function report(coils: CoilWinding[]): WindingReport {
  return {
    coils,
    driver: {
      channels: coils.length,
      bipolar: true,
      continuous_current_A: 5,
      peak_current_A: 7.5,
      resistive_voltage_V: 8.236,
      supply_voltage_V: 24,
      supply_suggested: true,
      peak_power_W: 494.2,
      ampere_turn_rate_A_per_s: 479.9e3,
    },
    limits: LIMITS,
    heat: DEFAULT_HEAT,
    copper_mass_kg: coils.reduce((sum, c) => sum + c.copper_mass_kg, 0),
  };
}

function scene(count: number): Scene {
  return {
    schema_version: 1,
    workspace: { shape: "box", bounds_m: [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
    coils: Array.from({ length: count }, (_, k) => ({
      id: `c${k + 1}`,
      name: `Coil ${k + 1}`,
      geometry: {
        position_m: [0.01 * k, 0, 0.12] as [number, number, number],
        // A quarter turn about x: the axis points along −y.
        orientation_quat_xyzw: [Math.SQRT1_2, 0, 0, Math.SQRT1_2] as [number, number, number, number],
        inner_radius_m: 0.0348,
        outer_radius_m: 0.0706,
        length_m: 0.0525,
        turns: 429,
        fill_factor: 0.599,
      },
      drive: { current_A: 2 + k, polarity: 1 as const, enabled: true },
    })),
    drive_mode: null,
    target: { name: "Ball", position_m: [0, 0, 0], diameter_m: 0.0127, remanence_T: 1.3, density_kg_m3: 7500, moment_A_m2: null, mass_kg: null, moment_direction: null },
  };
}

describe("winding spec: coils wound alike are one column", () => {
  it("groups coils by their spec, whatever their name", () => {
    const eight = Array.from({ length: 8 }, (_, k) => coil(k + 1));
    const groups = windingGroups(eight);
    expect(groups).toHaveLength(1);
    expect(groups[0]!.ids).toEqual(["c1", "c2", "c3", "c4", "c5", "c6", "c7", "c8"]);
    expect(groupLabel(groups[0]!, 8)).toBe("All 8 coils");

    const sets = windingGroups([
      ...[1, 2, 3, 4].map((k) => coil(k)),
      coil(5, { turns: 380, awg: 14 }),
      coil(6, { turns: 380, awg: 14 }),
      coil(7, { turns: 300 }),
    ]);
    expect(sets.map((g) => g.ids.length)).toEqual([4, 2, 1]);
    expect(sets.map((g) => groupLabel(g, 7))).toEqual(["Coils 1–4", "Coils 5–6", "Coil 7"]);
    expect(groupLabel({ ids: ["a", "b", "c"], names: ["Coil 1", "Coil 3", "Coil 4"], spec: coil(1) }, 6)).toBe("Coils 1, 3–4");
    expect(groupLabel({ ids: ["a", "b"], names: ["Top", "Coil 2"], spec: coil(1) }, 6)).toBe("Top, Coil 2");
    expect(groupLabel({ ids: ["a"], names: ["Coil 1"], spec: coil(1) }, 1)).toBe("Coil 1");
  });

  it("names the wire by its gauge only if it is one", () => {
    expect(wireText(coil(1))).toBe("AWG 13 (1.83 mm)");
    expect(wireText(coil(1, { awg_exact: false, awg: 15, wire_diameter_m: 1.514e-3 }))).toBe("1.51 mm (near AWG 15)");
    expect(wireText(coil(1, { awg_exact: false, awg: null, wire_diameter_m: 4.2e-3 }))).toBe("4.20 mm");
    expect(windingShort(coil(1))).toBe("429 × AWG 13");
    expect(windingShort(coil(1, { awg_exact: false, awg: 15, wire_diameter_m: 1.514e-3, turns: 200 }))).toBe("200 × 1.51 mm");
  });

  it("gives the rows of the table in display units and flags a coil over its heat limit", () => {
    const rows = windingRows("mm", LIMITS);
    const by = Object.fromEntries(rows.map((row) => [row.key, row]));
    const spec = coil(1);
    expect(rows.map((row) => row.key)).toEqual([
      "inner", "outer", "length", "turns", "wire", "fill", "layers", "wire-length", "mass", "resistance", "inductance",
      "continuous", "hold-rise", "peak", "rate",
    ]);
    expect(by.inner!.value(spec)).toBe("69.6 mm");
    expect(by.turns!.value(spec)).toBe("429");
    expect(by.fill!.value(spec)).toBe("0.599");
    expect(by.layers!.value(spec)).toBe("19.6 × 21.9");
    expect(by.mass!.value(spec)).toBe("3.34 kg");
    expect(by.resistance!.value(spec)).toBe("0.933 Ω (1.10 Ω warm)");
    expect(by.inductance!.value(spec)).toBe("14.1 mH (L/R 15.1 ms)");
    expect(by.continuous!.value(spec)).toBe("5.05 A = 2168 A·t, 28.1 W");
    expect(by["hold-rise"]!.label).toBe("Kept at 5 A");
    expect(by["hold-rise"]!.value(spec)).toBe("+39.0 K");
    expect(by["hold-rise"]!.over!(spec)).toBe(false);
    expect(by.peak!.value(spec)).toBe("3218 A·t, 8.24 V, 61.8 W");
    expect(by.rate!.value(spec)).toBe("480 kA·t/s");

    const hot = coil(1, { hold_rise_K: null, within_heat_limit: false, ampere_turn_rate_A_per_s: -5 });
    expect(by["hold-rise"]!.value(hot)).toBe("no steady temperature");
    expect(by["hold-rise"]!.over!(hot)).toBe(true);
    expect(by.rate!.over!(hot)).toBe(true);
    expect(windingRows("in", LIMITS)[0]!.value(spec)).toBe("2.7402 in");
    expect(formatRise(48.26)).toBe("+48.3 K");
    expect(formatMass(0.811)).toBe("811 g");
  });

  it("says what the drivers must give", () => {
    expect(driverText(report([coil(1), coil(2)]))).toBe(
      "2 bipolar channels, 5 A continuous, 7.5 A peak each; 24 V supply (suggested) for a resistive voltage of 8.24 V; " +
        "at most 494 W.",
    );
    const plain = report([coil(1)]);
    plain.driver = { ...plain.driver, peak_current_A: 5, supply_suggested: false, supply_voltage_V: 48 };
    expect(driverText(plain)).toContain("1 bipolar channel, 5 A each; 48 V supply for");
  });
});

describe("winding spec: files to build from", () => {
  it("writes one line per coil with its place, its axis and its winding", () => {
    const text = windingCsv(report([coil(1), coil(2, { name: 'Coil "B", top', awg_exact: false, hold_rise_K: null })]), scene(2));
    const lines = text.trimEnd().split("\n");
    expect(lines).toHaveLength(3);
    const header = lines[0]!.split(",");
    expect(header.slice(0, 11)).toEqual([
      "coil", "x_mm", "y_mm", "z_mm", "axis_x", "axis_y", "axis_z", "inner_diameter_mm", "outer_diameter_mm", "length_mm",
      "turns",
    ]);
    const first = lines[1]!.split(",");
    expect(first).toHaveLength(header.length);
    const at = (name: string) => first[header.indexOf(name)];
    expect(at("coil")).toBe("Coil 1");
    expect([at("x_mm"), at("y_mm"), at("z_mm")]).toEqual(["0", "0", "120"]);
    expect([Number(at("axis_x")), Number(at("axis_y")), Number(at("axis_z"))].map((v) => Math.round(v * 1e6) / 1e6)).toEqual([0, -1, 0]);
    expect([at("inner_diameter_mm"), at("outer_diameter_mm"), at("length_mm"), at("turns")]).toEqual(["69.6", "141.2", "52.5", "429"]);
    expect([at("awg"), at("awg_exact"), at("wire_diameter_mm")]).toEqual(["13", "yes", "1.828"]);
    expect([at("resistance_20C_ohm"), at("inductance_mH"), at("copper_mass_g")]).toEqual(["0.9332", "14.09", "3340"]);
    expect([at("heat_limit_A"), at("rise_at_current_limit_K"), at("peak_voltage_V")]).toEqual(["5.054", "39", "8.236"]);
    // A name with a comma or a quote is quoted; a missing figure is an empty cell.
    expect(lines[2]!.startsWith('"Coil ""B"", top",10,0,120,')).toBe(true);
    expect(lines[2]!.split(",")[header.indexOf("rise_at_current_limit_K") + 1]).toBe("");
    expect(text.endsWith("\n")).toBe(true);
  });

  it("writes the design as the scene, the spec with the drivers, and the scorecard if there is one", () => {
    const spec = report([coil(1)]);
    const design = JSON.parse(designFileText(scene(1), spec, null));
    expect(Object.keys(design)).toEqual(["fluxlab_design", "scene", "winding", "scorecard"]);
    expect(design.fluxlab_design).toBe(1);
    expect(design.scene).toEqual(scene(1));
    expect(design.winding.coils[0].turns).toBe(429);
    expect(design.winding.driver.supply_voltage_V).toBe(24);
    expect(design.winding.limits).toEqual(LIMITS);
    expect(design.winding.heat).toEqual(DEFAULT_HEAT);
    expect(design.scorecard).toBeNull();
    const card = { n_positions: 125, n_feasible: 125 } as Scorecard;
    expect(JSON.parse(designFileText(scene(1), spec, card)).scorecard).toEqual(card);
  });
});

describe("the search over winding shapes", () => {
  const wound: WindingSettings = { ...DEFAULT_WINDING, mode: "identical" };

  it("leaves the windings alone unless asked", () => {
    expect(DEFAULT_WINDING.mode).toBe("scene");
    expect(windingRequest(DEFAULT_WINDING)).toBeNull();
    const request = optimiseRequest(scene(2), DEFAULT_OPTIMISE, DEFAULT_HOLD.limits);
    expect(request.winding).toBeNull();
    expect(request.heat).toEqual(DEFAULT_HEAT);
  });

  it("asks for the ticked dimensions as ranges and keeps the others", () => {
    expect(windingRequest(wound)).toEqual({
      shapes: "identical",
      inner_radius_m: [0.01, 0.05],
      build_m: [0.008, 0.05],
      length_m: [0.01, 0.07],
      max_fill: 0.6,
      wire: "awg",
      max_ampere_turns_A: null,
    });
    const some = windingRequest({ ...wound, mode: "per_set", varyInner: false, varyLength: false, wire: "ideal", ampereTurnBudget_A: 1500, maxFill: 0.5 });
    expect(some).toEqual({
      shapes: "per_set",
      inner_radius_m: null,
      build_m: [0.008, 0.05],
      length_m: null,
      max_fill: 0.5,
      wire: "ideal",
      max_ampere_turns_A: 1500,
    });
    const heat = { ...DEFAULT_HEAT, max_rise_K: 60 };
    const request = optimiseRequest(scene(2), { ...DEFAULT_OPTIMISE, winding: wound }, LIMITS, heat);
    expect(request.winding?.shapes).toBe("identical");
    expect(request.heat).toEqual(heat);
    expect(request.limits).toEqual(LIMITS);
  });

  it("says what is wrong with a range before the search is asked for", () => {
    expect(windingError(DEFAULT_WINDING)).toBeNull();
    expect(windingError(wound)).toBeNull();
    expect(windingError({ ...wound, innerRadius_m: [0.05, 0.01] })).toBe("The smallest bore diameter is above the largest.");
    expect(windingError({ ...wound, build_m: [0, 0.02] })).toBe("The radial build must be greater than zero.");
    expect(windingError({ ...wound, length_m: [0.01, 1.5] })).toBe("The length is limited to 1 m.");
    expect(windingError({ ...wound, maxFill: 0 })).toBe("The fill factor is between 0 and 1.");
    // A range that is not searched is not checked, and nothing is when the windings are the scene's.
    expect(windingError({ ...wound, varyBuild: false, build_m: [0, 0] })).toBeNull();
    expect(windingError({ ...wound, mode: "scene", maxFill: 0 })).toBeNull();
  });
});

describe("coil temperature in the hold, the maps and the score", () => {
  const statistic = (worst: number | null, count = 100): ScoreStatistic => ({
    worst,
    median: worst === null ? null : worst / 2,
    best: 1,
    worst_position_m: [0, 0, 0],
    count,
  });
  const card = {
    n_positions: 125,
    n_feasible: 100,
    n_over_temperature: 12,
    max_rise_K: 40,
    temperature_rise_K: statistic(48.26),
    power_W: statistic(60),
    peak_current_A: statistic(5),
    time_constant_ms: statistic(9),
    B_mag_T: statistic(5e-4),
    reserve_N: statistic(0.05),
    frozen_reserve_N: statistic(0.01),
  } as Scorecard;

  it("is a coil's ambient plus its rise, and has no value where the coil runs away", () => {
    expect(coilTemperature({ temperature_rise_K: 34.5, over_temperature: false }, DEFAULT_HEAT)).toBe("59.5");
    expect(coilTemperature({ temperature_rise_K: null, over_temperature: true }, DEFAULT_HEAT)).toBe("∞");
    expect(coilTemperature({ temperature_rise_K: null, over_temperature: false }, DEFAULT_HEAT)).toBe("—");
  });

  it("is a row of the scorecard over the held positions, and a flag in words", () => {
    const row = scoreRows(card, 0.0789, "mT").find((r) => r.key === "temperature")!;
    expect([row.label, row.unit, row.worstIs, row.over]).toEqual(["Hottest coil, rise", "K", "largest", "held positions"]);
    expect([row.worst, row.median, row.count]).toEqual([48.26, 24.13, 100]);
    expect(flagText("over_temperature", card, LIMITS, 0.0789)).toBe(
      "Held, but not for long, at 12 of 100 positions held: kept up, the hold takes a coil above the heat limit of " +
        "+40 K, to +48.3 K at the worst.",
    );
    const runaway = { ...card, temperature_rise_K: statistic(null) } as Scorecard;
    expect(flagText("over_temperature", runaway, LIMITS, 0.0789)).toContain("with no steady temperature at the worst.");
  });

  it("is a quantity a map can show", () => {
    expect(MAP_QUANTITIES).toContain("temperature");
    expect(MAP_QUANTITY_LABELS.temperature).toBe("Coil temperature rise");
    const map = { temperatureRise: new Float32Array([6, 48.3, Infinity, Number.NaN]) } as unknown as HoldMapResult;
    const values = mapValues(map, "temperature")!;
    expect(Array.from(values.slice(0, 3))).toEqual([6, expect.closeTo(48.3, 4), Infinity]);
    // A coil that runs away does not stretch the scale.
    expect(mapRange(values, "linear")).toEqual({ scale: "linear", min: 0, max: expect.closeTo(48.3, 4), clampedBelow: false });
  });

  it("is asked for again when the heat model changes, and a comparison notes another peak current", () => {
    const base = scene(2);
    expect(holdKey(base, LIMITS, DEFAULT_HEAT)).not.toBe(holdKey(base, LIMITS, { ...DEFAULT_HEAT, max_rise_K: 60 }));
    expect(layoutKey(base, LIMITS, DEFAULT_HEAT)).not.toBe(layoutKey(base, LIMITS, { ...DEFAULT_HEAT, ambient_C: 30 }));
    expect(comparisonCaveat(LIMITS, 5, { limits: { ...LIMITS, peak_current_A: null }, nodes: 5 })).toBe(
      "The reference was scored with other limits.",
    );
    expect(comparisonCaveat({ max_current_A: 5, min_field_T: 5e-4 }, 5, { limits: { ...LIMITS, peak_current_A: null }, nodes: 5 })).toBeNull();
  });

  it("the winding spec does not depend on the currents or on the ball", () => {
    const base = scene(2);
    const driven = { ...base, coils: base.coils.map((c) => ({ ...c, drive: { ...c.drive, current_A: -4 } })), target: null };
    expect(windingKey(driven)).toBe(windingKey(base));
    const rewound = { ...base, coils: base.coils.map((c) => ({ ...c, geometry: { ...c.geometry, turns: 380 } })) };
    expect(windingKey(rewound)).not.toBe(windingKey(base));
    expect(windingKey({ ...base, coils: [] })).toBeNull();
  });
});

describe("store: limits, heat model and the winding panel", () => {
  beforeEach(() => {
    useApp.setState({ hold: DEFAULT_HOLD, heat: DEFAULT_HEAT, winding: DEFAULT_WINDING_PANEL, optimise: DEFAULT_OPTIMISE_MODE });
  });

  it("keeps a peak current only while it is above the current limit", () => {
    const { setHoldLimits } = useApp.getState();
    setHoldLimits({ peak_current_A: 7.5 });
    expect(useApp.getState().hold.limits).toEqual({ max_current_A: 5, min_field_T: 5e-4, peak_current_A: 7.5 });
    setHoldLimits({ max_current_A: 6 });
    expect(useApp.getState().hold.limits.peak_current_A).toBe(7.5);
    setHoldLimits({ max_current_A: 8 });
    expect(useApp.getState().hold.limits.peak_current_A).toBeNull();
    setHoldLimits({ peak_current_A: 8 });
    expect(useApp.getState().hold.limits.peak_current_A).toBeNull();
  });

  it("starts from the engine's heat model and keeps what is entered", () => {
    expect(useApp.getState().heat).toEqual(DEFAULT_HEAT);
    useApp.getState().setHeat({ max_rise_K: 60 });
    expect(useApp.getState().heat).toEqual({ ...DEFAULT_HEAT, max_rise_K: 60 });
  });

  it("opens the winding panel and changes how the search winds the coils", () => {
    const { setWindingPanel, setOptimiseWinding } = useApp.getState();
    expect(useApp.getState().winding).toEqual({ open: false, supply_V: null, rewinding: false, error: null });
    setWindingPanel({ open: true, supply_V: 24 });
    expect(useApp.getState().winding).toEqual({ open: true, supply_V: 24, rewinding: false, error: null });
    setOptimiseWinding({ mode: "per_set", varyLength: false });
    const { winding, coilCount } = useApp.getState().optimise.settings;
    expect([winding.mode, winding.varyLength, winding.varyInner, coilCount]).toEqual(["per_set", false, true, 8]);
  });
});
