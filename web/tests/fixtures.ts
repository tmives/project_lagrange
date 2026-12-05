// Scenes, scorecards, windings and jobs as the server sends them, for the tests of the state modules.
import type {
  CoilWinding,
  JobStatus,
  OptimisedLayout,
  OptimiseEstimate,
  OptimiseProgress,
  OptimiseResult,
  Scene,
  Scorecard,
  ScoreStatistic,
  WindingReport,
} from "../src/api/types";

export const WEIGHT = 0.0789;

export function scene(coils = 1): Scene {
  return {
    schema_version: 1,
    workspace: { shape: "box", bounds_m: [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
    coils: Array.from({ length: coils }, (_, k) => ({
      id: `c${k + 1}`,
      name: `Coil ${k + 1}`,
      geometry: {
        position_m: [0, 0, 0.07 + 0.1 * k] as [number, number, number],
        orientation_quat_xyzw: [0, 0, 0, 1] as [number, number, number, number],
        inner_radius_m: 0.03,
        outer_radius_m: 0.05,
        length_m: 0.03,
        turns: 200,
        fill_factor: 0.6,
      },
      drive: { current_A: 3, polarity: 1 as const, enabled: true },
    })),
    drive_mode: null,
    target: { name: "Ball", position_m: [0, 0, 0], diameter_m: 0.0127, remanence_T: 1.3, density_kg_m3: 7500, moment_A_m2: null, mass_kg: null, moment_direction: null },
  };
}

export function statistic(worst: number | null, count = 125): ScoreStatistic {
  return { worst, median: worst, best: worst, worst_position_m: worst === null ? null : [0, 0, 0], count };
}

export function scorecard(held: number, power: number, patch: Partial<Scorecard> = {}): Scorecard {
  return {
    n_positions: 125,
    n_feasible: held,
    n_limit_active: 0,
    n_over_current: 125 - held,
    n_no_balance: 0,
    n_touches_winding: 0,
    n_reduced_accuracy: 0,
    coverage: held / 125,
    full_coverage: held === 125,
    power_W: statistic(power),
    peak_current_A: statistic(held === 125 ? 5 : 11.43),
    time_constant_ms: statistic(9),
    B_mag_T: statistic(5e-4),
    reserve_N: statistic(0.696 * WEIGHT, 23),
    frozen_reserve_N: statistic(0, 23),
    reserve_count: 6,
    reserve_requirement_N: 0.5 * WEIGHT,
    n_reserve_short: 0,
    reserve_met: true,
    n_jump_positions: 0,
    n_jump_pairs: 136,
    n_pairs: 300,
    temperature_rise_K: statistic(held === 125 ? 39 : 48.26, held),
    max_rise_K: 40,
    n_over_temperature: held === 125 ? 0 : 12,
    objective_W: power,
    flags: held === 125 ? [] : ["over_current"],
    ...patch,
  };
}

export const HEAT = { film_coefficient_W_per_m2_K: 12, ambient_C: 25, max_rise_K: 40 };

/** The winding of a coil: the placeholder wound for 5 A, or what `patch` says. */
export function coilWinding(k: number, patch: Partial<CoilWinding> = {}): CoilWinding {
  return {
    coil_id: `c${k + 1}`,
    name: `Coil ${k + 1}`,
    inner_diameter_m: 0.06,
    outer_diameter_m: 0.1,
    length_m: 0.03,
    turns: 173,
    fill_factor: 0.59999,
    wire_diameter_m: 1.628e-3,
    wire_area_m2: 2.081e-6,
    awg: 14,
    awg_exact: true,
    layers: 10.9,
    turns_per_layer: 15.9,
    wire_length_m: 43.48,
    copper_mass_kg: 0.811,
    resistance_ohm: 0.3602,
    resistance_hot_ohm: 0.4239,
    inductance_H: 2.71e-3,
    time_constant_ms: 7.52,
    continuous_current_A: 5.33,
    continuous_ampere_turns_A: 922.8,
    continuous_power_W: 12.06,
    hold_rise_K: 34.5,
    within_heat_limit: true,
    peak_ampere_turns_A: 865,
    peak_voltage_V: 2.12,
    peak_power_W: 10.6,
    ampere_turn_rate_A_per_s: 631e3,
    ...patch,
  };
}

export function report(coils: number, patch: Partial<CoilWinding> = {}): WindingReport {
  return {
    coils: Array.from({ length: coils }, (_, k) => coilWinding(k, patch)),
    driver: {
      channels: coils,
      bipolar: true,
      continuous_current_A: 5,
      peak_current_A: 5,
      resistive_voltage_V: 2.12,
      supply_voltage_V: 12,
      supply_suggested: true,
      peak_power_W: 10.6 * coils,
      ampere_turn_rate_A_per_s: 631e3,
    },
    limits: { max_current_A: 5, min_field_T: 5e-4, peak_current_A: null },
    heat: HEAT,
    copper_mass_kg: 0.811 * coils,
  };
}

export const ESTIMATE: OptimiseEstimate = {
  meets: "reserve_short",
  n_positions: 125,
  n_held: 125,
  n_no_balance: 0,
  worst_power_W: 50.43,
  mean_power_W: 24.1,
  worst_peak_A: 5,
  n_reserve_checked: 27,
  n_reserve_short: 21,
  violation_m: 0,
};

export function layout(patch: Partial<OptimisedLayout> = {}): OptimisedLayout {
  return {
    scene: scene(8),
    scorecard: scorecard(125, 50.43, {
      reserve_N: statistic(0.024 * WEIGHT, 27),
      n_reserve_short: 21,
      reserve_met: false,
      flags: ["reserve_short"],
      n_jump_pairs: 101,
    }),
    fine: scorecard(339, 51.22, { n_positions: 343, full_coverage: false }),
    estimate: ESTIMATE,
    clearance: { keepout_m: 0.0005, openings_m: null, gap_m: 0.0084, ok: true },
    meets: "reserve_short",
    beats_reference: true,
    winding: report(8, { turns: 429, awg: 13 }),
    ...patch,
  };
}

export function result(patch: Partial<OptimiseResult> = {}): OptimiseResult {
  return {
    layouts: [layout(), layout({ scorecard: scorecard(113, 55.09), fine: null, meets: "not_covered" })],
    reference: {
      name: "Six-coil cube",
      scene: scene(6),
      scorecard: scorecard(108, 127.84),
      fine: scorecard(295, 295.7, { n_positions: 343 }),
      meets: "not_covered",
      winding: report(6),
    },
    limits: { max_current_A: 5, min_field_T: 5e-4 },
    heat: HEAT,
    winding: null,
    reserve_requirement: 0.5,
    counts: [5, 5, 5],
    fine_counts: [7, 7, 7],
    reserve_stride: 2,
    reserve_count: 6,
    detect_jumps: true,
    evaluations: 14345,
    elapsed_ms: 566_000,
    ...patch,
  };
}

export function progress(patch: Partial<OptimiseProgress> = {}): OptimiseProgress {
  return {
    stage: "search",
    fraction: 0.25,
    evaluations: 1800,
    island: 2,
    islands: 3,
    generation: 41,
    generations: 80,
    best: ESTIMATE,
    best_scene: scene(8),
    ...patch,
  };
}

export function job(state: JobStatus["state"], patch: Partial<JobStatus> = {}): JobStatus {
  return { id: "j1", kind: "optimise", state, progress: null, result: null, error: null, elapsed_ms: 0, ...patch };
}
