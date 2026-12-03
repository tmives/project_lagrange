// Reading a winding spec: coils wound alike as one column, the figures as
// rows, and the spec as files to build from. Pure functions; the numbers
// come from the engine.
import type { CoilWinding, HeatModel, HoldLimits, Scene, Scorecard, WindingReport } from "../api/types";
import { formatLength, formatSignificant, type LengthUnit, trimNumber } from "../units/units";
import { axisFromQuat } from "./geometry";

export const DEFAULT_HEAT: HeatModel = { film_coefficient_W_per_m2_K: 12, ambient_C: 25, max_rise_K: 40 };

/** Coils with the same winding spec. */
export interface WindingGroup {
  ids: string[];
  names: string[];
  spec: CoilWinding;
}

function specKey(spec: CoilWinding): string {
  return JSON.stringify({ ...spec, coil_id: "", name: "" });
}

/** The coils of a report, those wound alike together, in the order of their first coil. */
export function windingGroups(coils: readonly CoilWinding[]): WindingGroup[] {
  const groups = new Map<string, WindingGroup>();
  for (const spec of coils) {
    const key = specKey(spec);
    const group = groups.get(key);
    if (group) {
      group.ids.push(spec.coil_id);
      group.names.push(spec.name);
    } else {
      groups.set(key, { ids: [spec.coil_id], names: [spec.name], spec });
    }
  }
  return [...groups.values()];
}

/** "All 8 coils", "Coils 1–4", "Coil 5", or the names as they are. */
export function groupLabel(group: WindingGroup, total: number): string {
  if (group.names.length === total && total > 1) return `All ${total} coils`;
  const numbers = group.names.map((name) => /^Coil (\d+)$/.exec(name)?.[1]);
  if (numbers.some((n) => n === undefined)) return group.names.join(", ");
  const values = numbers.map(Number);
  if (values.length === 1) return `Coil ${values[0]}`;
  const runs: string[] = [];
  let start = values[0]!;
  let last = start;
  for (const value of [...values.slice(1), NaN]) {
    if (value === last + 1) {
      last = value;
      continue;
    }
    runs.push(start === last ? `${start}` : `${start}–${last}`);
    start = last = value;
  }
  return `Coils ${runs.join(", ")}`;
}

/** The wire of a coil: its gauge if it is one, else its diameter and the nearest gauge. */
export function wireText(spec: CoilWinding): string {
  const diameter = `${formatSignificant(spec.wire_diameter_m * 1000, 3)} mm`;
  if (spec.awg_exact && spec.awg !== null) return `AWG ${spec.awg} (${diameter})`;
  return spec.awg === null ? diameter : `${diameter} (near AWG ${spec.awg})`;
}

/** Turns and wire in a few characters: "429 × AWG 13". */
export function windingShort(spec: CoilWinding): string {
  const wire = spec.awg_exact && spec.awg !== null ? `AWG ${spec.awg}` : `${formatSignificant(spec.wire_diameter_m * 1000, 3)} mm`;
  return `${spec.turns} × ${wire}`;
}

/** A steady rise above ambient: "+39.0 K"; null is a coil that has no steady temperature. */
export function formatRise(rise_K: number | null): string {
  return rise_K === null ? "no steady temperature" : `+${rise_K.toFixed(1)} K`;
}

/** Copper mass: grams below a kilogram, else kilograms. */
export function formatMass(kilograms: number): string {
  return kilograms < 1 ? `${formatSignificant(kilograms * 1000, 3)} g` : `${formatSignificant(kilograms, 3)} kg`;
}

export interface WindingRow {
  key: string;
  label: string;
  /** What the figure is, for a tooltip. */
  title: string;
  value: (spec: CoilWinding) => string;
  over?: (spec: CoilWinding) => boolean;
}

/** The rows of the winding-spec table, in the order a coil is wound and then driven. */
export function windingRows(unit: LengthUnit, limits: HoldLimits): WindingRow[] {
  const length = (metres: number) => `${formatLength(metres, unit)} ${unit}`;
  const limit = trimNumber(limits.max_current_A, 3);
  return [
    { key: "inner", label: "Bore diameter", title: "Inner diameter of the winding", value: (s) => length(s.inner_diameter_m) },
    { key: "outer", label: "Outer diameter", title: "Outer diameter of the winding", value: (s) => length(s.outer_diameter_m) },
    { key: "length", label: "Length", title: "Length of the winding along its axis", value: (s) => length(s.length_m) },
    { key: "turns", label: "Turns", title: "Number of turns", value: (s) => String(s.turns) },
    { key: "wire", label: "Wire", title: "Gauge and bare diameter of the wire", value: wireText },
    {
      key: "fill",
      label: "Fill factor",
      title: "Share of the winding section that is copper, with this wire",
      value: (s) => s.fill_factor.toFixed(3),
    },
    {
      key: "layers",
      label: "Layers × turns",
      title: "About how many layers, and how many turns side by side in a layer",
      value: (s) => `${s.layers.toFixed(1)} × ${s.turns_per_layer.toFixed(1)}`,
    },
    { key: "wire-length", label: "Wire length", title: "Of all turns", value: (s) => `${formatSignificant(s.wire_length_m, 3)} m` },
    { key: "mass", label: "Copper mass", title: "Of the wire", value: (s) => formatMass(s.copper_mass_kg) },
    {
      key: "resistance",
      label: "Resistance",
      title: "At 20 °C, and warm: at the heat limit",
      value: (s) => `${formatSignificant(s.resistance_ohm, 3)} Ω (${formatSignificant(s.resistance_hot_ohm, 3)} Ω warm)`,
    },
    {
      key: "inductance",
      label: "Inductance",
      title: "Of the coil alone, in air; with it, inductance over resistance at 20 °C",
      value: (s) => `${formatSignificant(s.inductance_H * 1000, 3)} mH (L/R ${formatSignificant(s.time_constant_ms, 3)} ms)`,
    },
    {
      key: "continuous",
      label: "Heat limit",
      title: "The current the coil carries without end: kept up, it takes the winding to the largest rise allowed",
      value: (s) =>
        `${formatSignificant(s.continuous_current_A, 3)} A = ${formatSignificant(s.continuous_ampere_turns_A, 4)} A·t, ` +
        `${formatSignificant(s.continuous_power_W, 3)} W`,
    },
    {
      key: "hold-rise",
      label: `Kept at ${limit} A`,
      title: "Steady rise above ambient at the current limit of the hold",
      value: (s) => formatRise(s.hold_rise_K),
      over: (s) => !s.within_heat_limit,
    },
    {
      key: "peak",
      label: "At the peak current",
      title: "Ampere-turns, voltage across the warm coil and copper power at the peak current",
      value: (s) =>
        `${formatSignificant(s.peak_ampere_turns_A, 4)} A·t, ${formatSignificant(s.peak_voltage_V, 3)} V, ` +
        `${formatSignificant(s.peak_power_W, 3)} W`,
    },
    {
      key: "rate",
      label: "Ampere-turn rate",
      title: "How fast the ampere-turns change at the peak current: what the supply leaves after the resistive voltage, over the inductance per turn",
      value: (s) => `${formatSignificant(s.ampere_turn_rate_A_per_s / 1000, 3)} kA·t/s`,
      over: (s) => s.ampere_turn_rate_A_per_s <= 0,
    },
  ];
}

/** What the drivers must give, in a sentence. */
export function driverText(report: WindingReport): string {
  const d = report.driver;
  const peak =
    d.peak_current_A > d.continuous_current_A
      ? `${trimNumber(d.continuous_current_A, 3)} A continuous, ${trimNumber(d.peak_current_A, 3)} A peak`
      : `${trimNumber(d.continuous_current_A, 3)} A`;
  return (
    `${d.channels} ${d.bipolar ? "bipolar " : ""}channel${d.channels === 1 ? "" : "s"}, ${peak} each; ` +
    `${trimNumber(d.supply_voltage_V, 3)} V supply${d.supply_suggested ? " (suggested)" : ""} for a resistive voltage of ` +
    `${formatSignificant(d.resistive_voltage_V, 3)} V; at most ${formatSignificant(d.peak_power_W, 3)} W.`
  );
}

const CSV_COLUMNS: [string, (spec: CoilWinding) => string | number][] = [
  ["inner_diameter_mm", (s) => s.inner_diameter_m * 1000],
  ["outer_diameter_mm", (s) => s.outer_diameter_m * 1000],
  ["length_mm", (s) => s.length_m * 1000],
  ["turns", (s) => s.turns],
  ["awg", (s) => (s.awg === null ? "" : s.awg)],
  ["awg_exact", (s) => (s.awg_exact ? "yes" : "no")],
  ["wire_diameter_mm", (s) => s.wire_diameter_m * 1000],
  ["fill_factor", (s) => s.fill_factor],
  ["layers", (s) => s.layers],
  ["turns_per_layer", (s) => s.turns_per_layer],
  ["wire_length_m", (s) => s.wire_length_m],
  ["copper_mass_g", (s) => s.copper_mass_kg * 1000],
  ["resistance_20C_ohm", (s) => s.resistance_ohm],
  ["resistance_warm_ohm", (s) => s.resistance_hot_ohm],
  ["inductance_mH", (s) => s.inductance_H * 1000],
  ["heat_limit_A", (s) => s.continuous_current_A],
  ["heat_limit_ampere_turns", (s) => s.continuous_ampere_turns_A],
  ["heat_limit_power_W", (s) => s.continuous_power_W],
  ["rise_at_current_limit_K", (s) => (s.hold_rise_K === null ? "" : s.hold_rise_K)],
  ["peak_ampere_turns", (s) => s.peak_ampere_turns_A],
  ["peak_voltage_V", (s) => s.peak_voltage_V],
  ["peak_power_W", (s) => s.peak_power_W],
  ["ampere_turn_rate_A_per_s", (s) => s.ampere_turn_rate_A_per_s],
];

function cell(value: string | number): string {
  if (typeof value === "number") return Number.isFinite(value) ? String(Number(value.toPrecision(6))) : "";
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

/**
 * The spec as a table to build from: one line per coil with where it sits
 * (centre and axis in the world frame), what to wind and what it then is.
 */
export function windingCsv(report: WindingReport, scene: Scene): string {
  const poses = new Map(scene.coils.map((coil) => [coil.id, coil.geometry]));
  const header = ["coil", "x_mm", "y_mm", "z_mm", "axis_x", "axis_y", "axis_z", ...CSV_COLUMNS.map(([name]) => name)];
  const lines = report.coils.map((spec) => {
    const geometry = poses.get(spec.coil_id);
    const position = geometry ? geometry.position_m.map((v) => v * 1000) : ["", "", ""];
    const axis = geometry ? axisFromQuat(geometry.orientation_quat_xyzw) : ["", "", ""];
    return [spec.name, ...position, ...axis, ...CSV_COLUMNS.map(([, value]) => value(spec))].map(cell).join(",");
  });
  return `${[header.join(","), ...lines].join("\n")}\n`;
}

/**
 * A design as one file: the scene (poses and windings), the winding spec with
 * the driver requirements, the limits and the heat model it was taken under,
 * and the layout's scorecard if it has been scored.
 */
export function designFileText(scene: Scene, report: WindingReport, scorecard: Scorecard | null): string {
  const { coils, driver, limits, heat, copper_mass_kg } = report;
  const design = { fluxlab_design: 1, scene, winding: { coils, driver, limits, heat, copper_mass_kg }, scorecard };
  return `${JSON.stringify(design, null, 2)}\n`;
}
