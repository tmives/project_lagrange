import { beforeEach, describe, expect, it } from "vitest";

import { type EventStream, followJob, isFinished } from "../src/api/jobs";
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
import {
  comparisonRows,
  conditionsText,
  DEFAULT_OPTIMISE,
  estimateText,
  fitShape,
  formatDuration,
  jobToResume,
  layoutLabel,
  layoutShapeError,
  layoutVerdict,
  optimiseRequest,
  stageText,
} from "../src/state/optimise";
import { openBestSoFar, openLayout, openReference } from "../src/state/optimiseJob";
import {
  labelFromFileName,
  parseSceneFile,
  SCENE_SCHEMA_VERSION,
  sceneFileName,
  sceneFileText,
} from "../src/state/sceneFile";
import { DEFAULT_HOLD, DEFAULT_OPTIMISE_MODE, DEFAULT_SCORE, DEFAULT_VIEW, useApp } from "../src/state/store";

const WEIGHT = 0.0789;

function scene(coils = 1): Scene {
  return {
    schema_version: 1,
    workspace: { bounds_m: [[-0.0508, -0.0508, -0.0508], [0.0508, 0.0508, 0.0508]], grid_spacing_m: 0.0127, ball_clearance_m: 0.003, coil_keepout_m: 0.005 },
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

function statistic(worst: number | null, count = 125): ScoreStatistic {
  return { worst, median: worst, best: worst, worst_position_m: worst === null ? null : [0, 0, 0], count };
}

function scorecard(held: number, power: number, patch: Partial<Scorecard> = {}): Scorecard {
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

const HEAT = { film_coefficient_W_per_m2_K: 12, ambient_C: 25, max_rise_K: 40 };

/** The winding of a coil: the placeholder wound for 5 A, or what `patch` says. */
function coilWinding(k: number, patch: Partial<CoilWinding> = {}): CoilWinding {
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

function report(coils: number, patch: Partial<CoilWinding> = {}): WindingReport {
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

const ESTIMATE: OptimiseEstimate = {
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

function layout(patch: Partial<OptimisedLayout> = {}): OptimisedLayout {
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

function result(patch: Partial<OptimiseResult> = {}): OptimiseResult {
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

function progress(patch: Partial<OptimiseProgress> = {}): OptimiseProgress {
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

function job(state: JobStatus["state"], patch: Partial<JobStatus> = {}): JobStatus {
  return { id: "j1", kind: "optimise", state, progress: null, result: null, error: null, elapsed_ms: 0, ...patch };
}

describe("the shape of a layout", () => {
  it("follows the engine's rule for coil counts, symmetries and coils on the axis", () => {
    expect(layoutShapeError(8, "rot4", 0)).toBeNull();
    expect(layoutShapeError(6, "rot4", 2)).toBeNull();
    expect(layoutShapeError(6, "rot3", 0)).toBeNull();
    expect(layoutShapeError(7, "mirror", 0)).toBeNull();
    expect(layoutShapeError(5, "none", 0)).toBeNull();
    expect(layoutShapeError(2, "rot2", 2)).toBeNull();
    expect(layoutShapeError(6, "rot4", 0)).toContain("do not divide into sets of 4");
    expect(layoutShapeError(7, "rot3", 2)).toContain("7 coils with 2 on the axis");
    expect(layoutShapeError(6, "mirror", 1)).toContain("need two mirrors or turns");
    expect(layoutShapeError(6, "none", 2)).toContain("need two mirrors or turns");
    expect(layoutShapeError(1, "rot4", 2)).toContain("do not divide");
    expect(layoutShapeError(0, "none", 0)).toContain("between 1 and 16");
    expect(layoutShapeError(17, "none", 0)).toContain("between 1 and 16");
  });

  it("fits the symmetry to a new coil count, keeping what was chosen where it can", () => {
    expect(fitShape(8, "rot4", 0)).toEqual({ symmetry: "rot4", onAxis: 0 });
    expect(fitShape(6, "rot4", 0)).toEqual({ symmetry: "rot4", onAxis: 2 });
    expect(fitShape(5, "rot4", 2)).toEqual({ symmetry: "rot4", onAxis: 1 });
    expect(fitShape(7, "mirror2", 0)).toEqual({ symmetry: "none", onAxis: 0 });
    expect(fitShape(6, "mirror", 2)).toEqual({ symmetry: "mirror", onAxis: 0 });
    expect(fitShape(9, "rot3", 1)).toEqual({ symmetry: "rot3", onAxis: 0 });
  });

  it("the store keeps the settings a searchable shape", () => {
    useApp.setState({ optimise: DEFAULT_OPTIMISE_MODE });
    const { setOptimiseSettings } = useApp.getState();
    setOptimiseSettings({ coilCount: 6 });
    expect(useApp.getState().optimise.settings).toMatchObject({ coilCount: 6, symmetry: "rot4", onAxis: 2 });
    setOptimiseSettings({ symmetry: "rot3" });
    expect(useApp.getState().optimise.settings).toMatchObject({ symmetry: "rot3", onAxis: 0 });
    setOptimiseSettings({ symmetry: "none", effort: "quick" });
    expect(useApp.getState().optimise.settings).toMatchObject({ symmetry: "none", onAxis: 0, effort: "quick" });
    setOptimiseSettings({ reserve: 0 });
    expect(useApp.getState().optimise.settings).toMatchObject({ symmetry: "none", reserve: 0, coilCount: 6 });
  });
});

describe("the request of a search", () => {
  it("carries the scene, the limits and the settings in SI", () => {
    const request = optimiseRequest(scene(6), DEFAULT_OPTIMISE, { max_current_A: 5, min_field_T: 5e-4 });
    expect(request).toMatchObject({
      coil_count: 8,
      symmetry: "rot4",
      on_axis: 0,
      identical_coils: true,
      openings: [],
      min_gap_m: 0.002,
      max_standoff_m: 0.06,
      limits: { max_current_A: 5, min_field_T: 5e-4 },
      reserve_requirement: 0.5,
      counts: [5, 5, 5],
      fine_counts: [7, 7, 7],
      detect_jumps: true,
      reference: "cube",
      effort: "standard",
      results: 3,
      seed: 0,
    });
    expect(request.max_tilt_rad).toBeCloseTo(Math.PI / 3, 12);
    expect(request.scene.coils).toHaveLength(6);
  });

  it("turns openings, the finer check and the reference into the wire's terms", () => {
    const settings = {
      ...DEFAULT_OPTIMISE,
      openings: ["+z" as const, "-x" as const],
      openingWidth_m: 0.03,
      nodes: 3,
      fineCheck: false,
      reference: "scene" as const,
    };
    const request = optimiseRequest(scene(2), settings, DEFAULT_HOLD.limits);
    expect(request.openings).toEqual([{ face: "+z", width_m: 0.03 }, { face: "-x", width_m: 0.03 }]);
    expect(request.counts).toEqual([3, 3, 3]);
    expect(request.fine_counts).toBeNull();
    expect(request.reference).toBe("scene");
    // A scene without coils has nothing to be compared with: the cube is.
    expect(optimiseRequest(scene(0), settings, DEFAULT_HOLD.limits).reference).toBe("cube");
    expect(optimiseRequest(scene(2), { ...settings, fineCheck: true }, DEFAULT_HOLD.limits).fine_counts).toEqual([5, 5, 5]);
  });
});

describe("reading a search", () => {
  it("says where a running search is", () => {
    expect(stageText(null)).toBe("Starting the search…");
    expect(stageText(progress())).toBe("Searching: start 2 of 3, generation 41 of 80");
    expect(stageText(progress({ stage: "polish" }))).toBe("Refining the best layouts");
    expect(stageText(progress({ stage: "score" }))).toBe("Scoring the layouts found");
    expect(formatDuration(41_400)).toBe("41 s");
    expect(formatDuration(185_000)).toBe("3 min 05 s");
    expect(formatDuration(-5)).toBe("0 s");
  });

  it("says what the best layout so far meets", () => {
    expect(estimateText(ESTIMATE)).toBe("Holds at every position; short of the force reserve");
    expect(estimateText({ ...ESTIMATE, meets: "all" })).toContain("with the force reserve");
    expect(estimateText({ ...ESTIMATE, meets: "over_current" })).toContain("within the current limit");
    expect(estimateText({ ...ESTIMATE, meets: "collides" })).toContain("too close");
  });

  it("lays the reference and the layouts out side by side in one table", () => {
    const rows = comparisonRows(result());
    expect(rows.map((row) => row.key)).toEqual(["reference", 0, 1]);
    expect(rows[0]).toMatchObject({
      label: "Six-coil cube",
      meets: "not_covered",
      held: "108/125",
      fullCoverage: false,
      power: "128",
      peak: "11.4",
      reserve: "0.70",
      reserveShortOf: "0/23",
      reserveShort: false,
      jumps: "136/300",
      fineHeld: "295/343",
      fineFullCoverage: false,
      finePower: "296",
      beatsReference: null,
    });
    expect(rows[1]).toMatchObject({
      label: "Layout 1",
      held: "125/125",
      fullCoverage: true,
      power: "50.4",
      peak: "5.00",
      reserve: "0.02",
      reserveShortOf: "21/27",
      reserveShort: true,
      fineHeld: "339/343",
      finePower: "51.2",
      beatsReference: true,
    });
    expect(rows[2]).toMatchObject({ fineHeld: null, finePower: null, meets: "not_covered" });
    // Without a reserve asked for there is no weight to read it in, and nothing to show.
    const unasked = result({ reserve_requirement: 0, reference: null });
    expect(comparisonRows(unasked).map((row) => row.reserve)).toEqual(["—", "—"]);
    expect(rows.map((row) => typeof row.medianPower)).toEqual(["string", "string", "string"]);
    expect(comparisonRows(result({ layouts: [layout({ scorecard: scorecard(100, 0, { objective_W: null }) })] }))[1]!.power).toBe("—");
  });

  it("says how a layout stands against the reference, and under which conditions", () => {
    const found = result();
    expect(layoutVerdict(found.layouts[0]!, found.reference)).toBe(
      "Ahead of the six-coil cube: this layout holds everywhere, short of the reserve (125 of 125), worst-case power " +
        "50.4 W; the six-coil cube does not hold everywhere (108 of 125), worst-case power 128 W.",
    );
    expect(layoutVerdict(layout({ beats_reference: false }), found.reference)).toMatch(/^Not ahead of the six-coil cube/);
    expect(layoutVerdict(layout({ beats_reference: null }), null)).toBe(
      "This layout holds everywhere, short of the reserve (125 of 125), worst-case power 50.4 W.",
    );
    expect(conditionsText(found, 0.003)).toBe(
      "Scored on 5 × 5 × 5 positions of the ball-centre region (ball clearance 3 mm) at 5 A and 0.5 mT, force reserve " +
        "of 0.5 × weight asked for on 6 directions at every second position; checked on 7 × 7 × 7.",
    );
    expect(conditionsText(result({ reserve_requirement: 0, fine_counts: null }), 0.003)).toContain(
      "0.5 mT, no force reserve asked for.",
    );
    expect(layoutLabel(1, found.layouts[1]!)).toBe("Optimised layout 2, 8 coils");
  });

  it("picks the search to show after a reload", () => {
    expect(jobToResume([])).toBeNull();
    expect(jobToResume([job("cancelled"), job("failed")])).toBeNull();
    expect(jobToResume([job("done", { id: "a" }), job("done", { id: "b" })])?.id).toBe("b");
    expect(jobToResume([job("done", { id: "a" }), job("running", { id: "b" }), job("queued", { id: "c" })])?.id).toBe("b");
  });
});

describe("reading the windings of a search", () => {
  it("lists the hottest coil, the winding, the size, the copper and the voltage of each layout", () => {
    const [cube, first, second] = comparisonRows(result());
    expect([cube!.temperature, cube!.overTemperature]).toEqual(["+48.3", true]);
    expect([first!.temperature, first!.overTemperature]).toEqual(["+39.0", false]);
    expect(second!.overTemperature).toBe(true);
    expect([cube!.winding, first!.winding]).toEqual(["173 × AWG 14", "429 × AWG 13"]);
    expect(first!.size).toBe("60 / 100 / 30");
    expect([cube!.copper, first!.copper]).toEqual(["4.87", "6.49"]);
    expect(first!.voltage).toBe("2.12 (12)");

    // Coils wound alike are given once; a layout that holds nowhere has no temperature.
    const mixed = report(6);
    mixed.coils[4] = coilWinding(4, { turns: 300, awg: 15, outer_diameter_m: 0.12 });
    mixed.coils[5] = coilWinding(5, { turns: 300, awg: 15, outer_diameter_m: 0.12 });
    const none = scorecard(0, 80, { temperature_rise_K: statistic(null, 0) });
    const row = comparisonRows(result({ layouts: [layout({ winding: mixed, scorecard: none })] }))[1]!;
    expect(row.winding).toBe("173 × AWG 14; 300 × AWG 15");
    expect(row.size).toBe("60 / 100 / 30; 60 / 120 / 30");
    expect(row.temperature).toBe("—");
    const runaway = scorecard(125, 80, { temperature_rise_K: statistic(null, 125), n_over_temperature: 3 });
    expect(comparisonRows(result({ layouts: [layout({ scorecard: runaway })] }))[1]!.temperature).toBe("∞");
  });

  it("says how the coils were wound and within which peak current the reserve was taken", () => {
    const wound = result({
      limits: { max_current_A: 5, min_field_T: 5e-4, peak_current_A: 7.5 },
      winding: { shapes: "identical", inner_radius_m: [0.01, 0.05], build_m: null, length_m: null, max_fill: 0.6, wire: "awg", max_ampere_turns_A: null },
    });
    const text = conditionsText(wound, 0.003);
    expect(text).toContain("at every second position within 7.5 A; checked on 7 × 7 × 7.");
    expect(text).toContain("Every coil was wound for the drivers: the most turns of one wire gauge that keep it within +40 K at 5 A.");
    expect(conditionsText(result(), 0.003)).not.toContain("wound for the drivers");
  });
});

describe("following a job", () => {
  class Stream implements EventStream {
    listeners: Record<string, (event: { data: string }) => void> = {};
    onerror: ((event: unknown) => void) | null = null;
    closed = false;
    addEventListener(type: string, listener: (event: { data: string }) => void) {
      this.listeners[type] = listener;
    }
    close() {
      this.closed = true;
    }
    send(status: JobStatus) {
      this.listeners["status"]?.({ data: JSON.stringify(status) });
    }
  }

  const never = () => new Promise<JobStatus>(() => undefined);

  it("passes on every status of the stream and stops at the job's end", () => {
    const stream = new Stream();
    const seen: string[] = [];
    let url = "";
    followJob("a b", (status) => seen.push(status.state), {
      open: (opened) => {
        url = opened;
        return stream;
      },
      fetchStatus: never,
    });
    expect(url).toBe("/api/jobs/a%20b/events");
    stream.send(job("queued"));
    stream.send(job("running"));
    stream.listeners["status"]?.({ data: "not json" });
    expect(stream.closed).toBe(false);
    stream.send(job("done"));
    expect(stream.closed).toBe(true);
    stream.send(job("running"));
    expect(seen).toEqual(["queued", "running", "done"]);
    expect([isFinished("queued"), isFinished("running"), isFinished("done"), isFinished("failed"), isFinished("cancelled")]).toEqual(
      [false, false, true, true, true],
    );
  });

  it("stops when asked to, and the job goes on", () => {
    const stream = new Stream();
    const seen: string[] = [];
    const stop = followJob("j1", (status) => seen.push(status.state), { open: () => stream, fetchStatus: never });
    stream.send(job("running"));
    stop();
    stream.send(job("done"));
    expect(seen).toEqual(["running"]);
    expect(stream.closed).toBe(true);
  });

  it("polls when there is no stream, or when the stream breaks", async () => {
    const states: JobStatus["state"][] = ["running", "running", "done"];
    let fetched = 0;
    const fetchStatus = () => Promise.resolve(job(states[Math.min(fetched++, states.length - 1)]!));
    const seen: string[] = [];
    await new Promise<void>((resolve) => {
      followJob(
        "j1",
        (status) => {
          seen.push(status.state);
          if (status.state === "done") resolve();
        },
        { open: () => null, fetchStatus, pollMs: 1 },
      );
    });
    expect(seen).toEqual(["running", "running", "done"]);

    const stream = new Stream();
    fetched = 0;
    const after: string[] = [];
    await new Promise<void>((resolve) => {
      followJob(
        "j1",
        (status) => {
          after.push(status.state);
          if (status.state === "done") resolve();
        },
        { open: () => stream, fetchStatus, pollMs: 1 },
      );
      stream.send(job("queued"));
      stream.onerror?.(new Error("connection lost"));
    });
    expect(stream.closed).toBe(true);
    expect(after).toEqual(["queued", "running", "running", "done"]);
  });

  it("says so when the job can no longer be followed", async () => {
    const lost = await new Promise<string>((resolve) => {
      followJob("j1", () => undefined, {
        open: () => null,
        fetchStatus: () => Promise.reject(new Error("no job 'j1'")),
        onLost: resolve,
      });
    });
    expect(lost).toBe("no job 'j1'");
  });
});

describe("opening what a search found", () => {
  beforeEach(() => {
    useApp.setState({
      scene: null,
      presetId: null,
      sceneLabel: null,
      presets: [],
      selection: null,
      view: DEFAULT_VIEW,
      hold: { ...DEFAULT_HOLD, limits: { max_current_A: 8, min_field_T: 1e-3 } },
      score: { ...DEFAULT_SCORE, nodes: 3 },
      optimise: { ...DEFAULT_OPTIMISE_MODE, job: job("done", { result: result(), progress: progress() }) },
    });
    useApp.getState().loadScene(scene(1), "single");
  });

  it("opens a layout as the scene, scored beside the search's reference under the search's conditions", () => {
    openLayout(0);
    const state = useApp.getState();
    expect(state.scene?.coils).toHaveLength(8);
    expect(state.presetId).toBeNull();
    expect(state.sceneLabel).toBe("Optimised layout 1, 8 coils");
    expect(state.hold.limits).toEqual({ max_current_A: 5, min_field_T: 5e-4 });
    expect(state.score).toMatchObject({ active: true, nodes: 5 });
    expect(state.score.reference).toMatchObject({ label: "Six-coil cube", nodes: 5, limits: { max_current_A: 5 } });
    expect(state.score.reference?.card.objective_W).toBe(127.84);
    // The search goes on being shown; the scene is an ordinary one and can be edited.
    expect(state.optimise.job?.state).toBe("done");
    state.updateGeometry("c1", { position_m: [0, 0, 0.2] });
    expect(useApp.getState().scene?.coils[0]?.geometry.position_m).toEqual([0, 0, 0.2]);

    openLayout(7);
    expect(useApp.getState().sceneLabel).toBe("Optimised layout 1, 8 coils");
  });

  it("opens the reference and the best layout so far", () => {
    openReference();
    expect(useApp.getState().scene?.coils).toHaveLength(6);
    expect(useApp.getState().sceneLabel).toBe("Six-coil cube");
    openBestSoFar();
    expect(useApp.getState().scene?.coils).toHaveLength(8);
    expect(useApp.getState().sceneLabel).toBe("Best so far, 8 coils");
    // A kept scorecard is labelled with what the scene is.
    useApp.setState({ optimise: DEFAULT_OPTIMISE_MODE });
    openBestSoFar();
    expect(useApp.getState().sceneLabel).toBe("Best so far, 8 coils");
  });
});

describe("scene files", () => {
  it("writes the scene document itself, and reads it back", () => {
    const text = sceneFileText(scene(2));
    expect(text.endsWith("\n")).toBe(true);
    const parsed = parseSceneFile(text);
    expect(parsed).toEqual({ ok: true, document: scene(2) });
    expect(SCENE_SCHEMA_VERSION).toBe(scene().schema_version);
  });

  it("names the file after what the scene is", () => {
    expect(sceneFileName(scene(6), "Six-coil cube")).toBe("fluxlab-six-coil-cube.json");
    expect(sceneFileName(scene(8), "Optimised layout 1, 8 coils")).toBe("fluxlab-optimised-layout-1-8-coils.json");
    expect(sceneFileName(scene(3), null)).toBe("fluxlab-3-coils.json");
    expect(sceneFileName(scene(1), null)).toBe("fluxlab-1-coil.json");
    expect(sceneFileName(scene(1), "—")).toBe("fluxlab-scene.json");
    expect(labelFromFileName("fluxlab-six-coil-cube.json")).toBe("six-coil-cube");
    expect(labelFromFileName("My layout.JSON")).toBe("My layout");
    expect(labelFromFileName(".json")).toBe(".json");
  });

  it("says why a file is not a scene it can open", () => {
    const error = (text: string) => {
      const parsed = parseSceneFile(text);
      return parsed.ok ? null : parsed.error;
    };
    expect(error("{not json")).toContain("not JSON");
    expect(error("[1, 2]")).toContain("does not hold a FluxLab scene");
    expect(error("null")).toContain("does not hold a FluxLab scene");
    expect(error('{"layouts": []}')).toContain("no schema version, workspace and coils");
    expect(error(JSON.stringify({ ...scene(), schema_version: "1" }))).toContain("not a whole number");
    expect(error(JSON.stringify({ ...scene(), schema_version: 2 }))).toContain(
      "saved with scene schema 2; this FluxLab reads up to schema 1",
    );
    expect(error(sceneFileText(scene()))).toBeNull();
  });
});
