import { beforeEach, describe, expect, it } from "vitest";

import type {
  GuidedEstimate,
  GuidedLayout,
  GuidedProgress,
  GuidedReference,
  GuidedResult,
  JobStatus,
} from "../src/api/types";
import {
  bannerView,
  bestText,
  DEFAULT_GUIDED,
  guidedConditions,
  guidedError,
  guidedMeetsText,
  guidedMode,
  guidedRequest,
  guidedRows,
  guidedSummary,
  MODE_LABELS,
  modeText,
  phaseDetail,
  phaseText,
} from "../src/state/guided";
import { DEFAULT_OPTIMISE, jobToResume } from "../src/state/optimise";
import { applyBestSoFar, applyDesign, restoreScene } from "../src/state/optimiseJob";
import { DEFAULT_HOLD, DEFAULT_OPTIMISE_MODE, DEFAULT_SCORE, DEFAULT_VIEW, useApp } from "../src/state/store";
import { HEAT, job, progress, report, result, scene, scorecard, statistic, WEIGHT } from "./fixtures";

const LIMITS = { max_current_A: 5, min_field_T: 5e-4 };

const ESTIMATE: GuidedEstimate = {
  meets: "all",
  volume_m3: 1.2936e-3,
  supply_power_W: 65.21,
  continuous_current_A: 1.853,
  n_positions: 125,
  n_held: 125,
  worst_peak_A: 1.85,
};

function design(patch: Partial<GuidedLayout> = {}): GuidedLayout {
  return {
    scene: scene(6),
    scorecard: scorecard(125, 52.1, { reserve_N: statistic(0.61 * WEIGHT, 27) }),
    fine: scorecard(343, 53.0, { n_positions: 343 }),
    limits: { max_current_A: 1.853, min_field_T: 5e-4, peak_current_A: 2.78 },
    meets: "all",
    volume_m3: 1.2936e-3,
    copper_mass_kg: 6.93,
    supply_power_W: 65.21,
    within_budget: true,
    hold_current_A: 1.85,
    peak_voltage_V: 11.9,
    winding: report(6, { turns: 911, awg: 19, inner_diameter_m: 0.052, outer_diameter_m: 0.094, length_m: 0.045 }),
    clearance: { keepout_m: 0, openings_m: null, gap_m: 0.012, ok: true },
    beats_reference: true,
    ...patch,
  };
}

function reference(patch: Partial<GuidedReference> = {}): GuidedReference {
  return {
    name: "Current scene",
    scene: scene(6),
    scorecard: scorecard(125, 40.2),
    fine: null,
    limits: LIMITS,
    meets: "all",
    volume_m3: 9.05e-4,
    copper_mass_kg: 4.87,
    supply_power_W: 47.0,
    within_budget: true,
    hold_current_A: 4.2,
    peak_voltage_V: 2.12,
    winding: report(6),
    ...patch,
  };
}

function guidedResult(patch: Partial<GuidedResult> = {}): GuidedResult {
  return {
    mode: "size",
    layouts: [design(), design({ volume_m3: 1.41e-3, meets: "over_budget", within_budget: false, supply_power_W: 112.4, beats_reference: false })],
    reference: reference(),
    symmetry: "rot4",
    shape_count: 3,
    power_budget_W: 100,
    max_current_A: null,
    max_voltage_V: null,
    peak_ratio: 1.5,
    min_field_T: 5e-4,
    heat: HEAT,
    reserve_requirement: 0.5,
    counts: [5, 5, 5],
    fine_counts: [7, 7, 7],
    reserve_stride: 2,
    reserve_count: 6,
    detect_jumps: true,
    evaluations: 812,
    elapsed_ms: 57_000,
    ...patch,
  };
}

function guidedProgress(patch: Partial<GuidedProgress> = {}): GuidedProgress {
  return {
    mode: "layout_then_size",
    phase: 2,
    phases: 3,
    phase_key: "size",
    phase_fraction: 0.5,
    stage: "search",
    fraction: 0.62,
    evaluations: 431,
    island: 1,
    islands: 1,
    generation: 9,
    generations: 26,
    best: ESTIMATE,
    best_scene: scene(6),
    ...patch,
  };
}

function guidedJob(state: JobStatus["state"], patch: Partial<JobStatus> = {}): JobStatus {
  return job(state, { kind: "guided", guided_progress: null, guided_result: null, ...patch });
}

describe("the modes of the guided design", () => {
  it("the two switches name the four modes, as the engine does", () => {
    expect(guidedMode({ searchPoses: false, identical: true })).toBe("size");
    expect(guidedMode({ searchPoses: false, identical: false })).toBe("size_each");
    expect(guidedMode({ searchPoses: true, identical: true })).toBe("layout_then_size");
    expect(guidedMode({ searchPoses: true, identical: false })).toBe("joint");
    expect(guidedMode(DEFAULT_GUIDED)).toBe("size");
  });

  it("names the joint search for what it is and says that it runs longer", () => {
    expect(MODE_LABELS.joint).toBe("Joint layout & coil sizing");
    expect(modeText("joint")).toContain("runs much longer");
    expect(new Set(Object.values(MODE_LABELS)).size).toBe(4);
  });
});

describe("the request of a guided design", () => {
  it("carries the scene, the limits and the settings in SI; an empty limit is null", () => {
    const request = guidedRequest(scene(6), DEFAULT_GUIDED, DEFAULT_OPTIMISE, LIMITS, HEAT);
    expect(request).toMatchObject({
      search_poses: false,
      identical_coils: true,
      power_budget_W: 100,
      max_current_A: null,
      max_voltage_V: null,
      peak_ratio: 1.5,
      min_field_T: 5e-4,
      heat: HEAT,
      inner_radius_m: [0.01, 0.05],
      coil_count: null,
      reserve_requirement: DEFAULT_OPTIMISE.reserve,
      reference_limits: LIMITS,
      counts: [7, 7, 7],
      fine_counts: [9, 9, 9],
      effort: DEFAULT_OPTIMISE.effort,
    });
    expect(request.scene.coils).toHaveLength(6);
  });

  it("asks for the coil count and the rules of placement when the poses are searched", () => {
    const request = guidedRequest(
      scene(6),
      {
        ...DEFAULT_GUIDED,
        searchPoses: true,
        identical: false,
        budget_W: null,
        maxCurrent_A: 6,
        maxVoltage_V: 24,
        nodes: 5,
        fineCheck: false,
      },
      { ...DEFAULT_OPTIMISE, coilCount: 8, symmetry: "rot4", onAxis: 0, openings: ["+z"], maxTilt_deg: 90 },
      LIMITS,
    );
    expect(request).toMatchObject({
      search_poses: true,
      identical_coils: false,
      power_budget_W: null,
      max_current_A: 6,
      max_voltage_V: 24,
      coil_count: 8,
      symmetry: "rot4",
      on_axis: 0,
      counts: [5, 5, 5],
      fine_counts: null,
    });
    expect(request.openings).toEqual([{ face: "+z", width_m: DEFAULT_OPTIMISE.openingWidth_m }]);
    expect(request.max_tilt_rad).toBeCloseTo(Math.PI / 2, 12);
  });

  it("says why settings cannot be designed for", () => {
    expect(guidedError(DEFAULT_GUIDED, DEFAULT_OPTIMISE, scene(6))).toBeNull();
    expect(guidedError(DEFAULT_GUIDED, DEFAULT_OPTIMISE, scene(0))).toContain("no coils whose layout could be kept");
    // With the poses searched the scene needs no coils, but the shape of the layout must divide.
    const searched = { ...DEFAULT_GUIDED, searchPoses: true };
    expect(guidedError(searched, { ...DEFAULT_OPTIMISE, coilCount: 8, symmetry: "rot4", onAxis: 0 }, scene(0))).toBeNull();
    expect(guidedError(searched, { ...DEFAULT_OPTIMISE, coilCount: 6, symmetry: "rot4", onAxis: 0 }, scene(0))).toContain(
      "do not divide",
    );
    expect(guidedError({ ...DEFAULT_GUIDED, length_m: [0.05, 0.02] }, DEFAULT_OPTIMISE, scene(6))).toContain("length");
    expect(
      guidedError(
        { ...DEFAULT_GUIDED, innerRadius_m: [0.03, 0.03], build_m: [0.02, 0.02], length_m: [0.03, 0.03] },
        DEFAULT_OPTIMISE,
        scene(6),
      ),
    ).toContain("Nothing is left to size");
    expect(guidedError({ ...DEFAULT_GUIDED, budget_W: 0 }, DEFAULT_OPTIMISE, scene(6))).toContain("watt budget");
    expect(guidedError({ ...DEFAULT_GUIDED, peakRatio: 0.5 }, DEFAULT_OPTIMISE, scene(6))).toContain("peak ratio");
  });
});

describe("reading a guided design", () => {
  it("says which phase runs and what the best design so far is", () => {
    expect(phaseText(null)).toBe("Starting…");
    expect(phaseText(guidedProgress())).toBe("Phase 2 of 3 · Coil sizing");
    expect(phaseText(guidedProgress({ phase: 1, phases: 3, phase_key: "layout" }))).toBe("Phase 1 of 3 · Layout search");
    expect(phaseText(guidedProgress({ phase: 3, phases: 4, phase_key: "joint" }))).toBe(
      "Phase 3 of 4 · Joint layout & coil sizing",
    );
    expect(phaseDetail(guidedProgress())).toBe("Start 1 of 1, generation 9 of 26");
    expect(phaseDetail(guidedProgress({ stage: "polish" }))).toBe("Refining the best designs");
    expect(phaseDetail(guidedProgress({ phase_key: "score", stage: "score" }))).toBe("Hold maps of the designs found");
    expect(bestText(ESTIMATE, 100)).toBe("1294 cm³ · 65.2 W of 100 W · 1.85 A continuous · meets every limit");
    expect(bestText({ ...ESTIMATE, meets: "over_budget", supply_power_W: 119.5 }, null)).toBe(
      "1294 cm³ · 120 W · 1.85 A continuous · holds everywhere, over the watt budget",
    );
    expect(bestText({ ...ESTIMATE, meets: "collides", volume_m3: null, supply_power_W: null, continuous_current_A: null }, 100)).toBe(
      "windings too close to each other",
    );
  });

  it("lays the scene as it is and the designs out side by side", () => {
    const rows = guidedRows(guidedResult());
    expect(rows.map((row) => row.label)).toEqual(["Current scene", "Design 1", "Design 2"]);
    expect(rows.map((row) => row.key)).toEqual(["reference", 0, 1]);
    expect(rows[1]).toMatchObject({
      meets: "all",
      meetsText: "meets everything",
      volume: "1294",
      copper: "6.93",
      power: "65.2",
      overBudget: false,
      held: "125/125",
      fullCoverage: true,
      reserve: "0.61",
      reserveShort: false,
      current: "1.85 / 2.78",
      holdCurrent: "1.85",
      voltage: "11.9",
      winding: "911 × AWG 19",
      size: "52 / 94 / 45",
      fineHeld: "343/343",
      beatsReference: true,
    });
    expect(rows[2]).toMatchObject({ meets: "over_budget", overBudget: true, power: "112", beatsReference: false });
    // The scene as it is: its own limits, no peak above them, no finer check.
    expect(rows[0]).toMatchObject({ volume: "905", current: "5.00 / 5.00", fineHeld: null, beatsReference: null });
    expect(guidedRows(guidedResult({ reference: null }))).toHaveLength(2);
  });

  it("sums a result up in a sentence", () => {
    expect(guidedSummary(guidedResult())).toBe(
      "The smallest design that meets everything: 1294 cm³ of winding, 6.93 kg of copper (143 % of the current scene); " +
        "it needs 2.78 A and 11.9 V per channel.",
    );
    const over = guidedResult({ layouts: [design({ meets: "over_budget", within_budget: false, supply_power_W: 119.5 })] });
    expect(guidedSummary(over)).toContain("No design meets everything");
    expect(guidedSummary(over)).toContain("takes 120 W at its worst position, over the budget of 100 W");
    expect(guidedSummary(guidedResult({ layouts: [design({ meets: "not_covered", scorecard: scorecard(113, 55) })] }))).toContain(
      "holds the ball at 113 of 125 positions",
    );
    const between = guidedResult({
      layouts: [design({ meets: "check_short", fine: scorecard(294, 68.8, { n_positions: 343, full_coverage: false }) })],
    });
    expect(guidedMeetsText("check_short")).toBe("does not hold between the positions searched");
    expect(guidedSummary(between)).toContain(
      "holds the ball at all 125 positions it was searched on, but at 294 of 343 positions of the finer check",
    );
    expect(guidedSummary(between)).toContain("Search with more positions per side, or lower the largest rise of the heat limit");
    expect(guidedSummary({ ...between, counts: [7, 7, 7] })).toContain("heat limit. Lower the largest rise of the heat limit");
    const hard = guidedResult({
      layouts: [
        design({
          meets: "check_short",
          fine: scorecard(294, 68.8, { n_positions: 343, full_coverage: false, peak_current_A: statistic(2.51) }),
        }),
      ],
    });
    expect(guidedSummary(hard)).toContain(
      "(the hardest of the others needs 2.51 A, 1.35 × the continuous current and about 1.8 × the heat, within the 2.78 A its drivers " +
        "give at most: held there for a while, not without end)",
    );
    expect(guidedSummary(guidedResult({ layouts: [] }))).toBe("No design was found.");
    expect(guidedConditions(guidedResult())).toBe(
      "Least winding volume with the ball held on 5 × 5 × 5 positions, a force reserve of 0.5 × weight, every coil " +
        "within +40 K, a budget of 100 W in the warm copper, current free, voltage free.",
    );
    expect(guidedConditions(guidedResult({ power_budget_W: null, max_current_A: 6, max_voltage_V: 24, reserve_requirement: 0 }))).toContain(
      "no force reserve, every coil within +40 K, no watt budget, 6 A per channel (4 A continuous), 24 V per coil",
    );
  });
});

describe("the progress banner", () => {
  it("shows the mode, the phase, the percent and the best so far of a running guided design", () => {
    const view = bannerView(guidedJob("running", { guided_progress: guidedProgress(), elapsed_ms: 83_000 }), 100);
    expect(view).toMatchObject({
      kind: "guided",
      live: true,
      title: "Layout search, then coil sizing",
      phase: "Phase 2 of 3 · Coil sizing",
      percent: 62,
      elapsed: "1 min 23 s",
    });
    expect(view.detail).toBe("Start 1 of 1, generation 9 of 26 · 431 designs tried");
    expect(view.best).toContain("1294 cm³ · 65.2 W of 100 W");
    expect(bannerView(guidedJob("queued"), 100)).toMatchObject({ title: "Guided design", live: true, percent: 0, phase: "Waiting for another job to end", best: null });
  });

  it("says how a guided design ended", () => {
    const done = bannerView(guidedJob("done", { guided_result: guidedResult({ mode: "joint" }), guided_progress: guidedProgress() }), 100);
    expect(done).toMatchObject({ live: false, percent: 100, title: "Joint layout & coil sizing", phase: "Finished: 2 designs", best: null });
    expect(done.detail).toContain("The smallest design that meets everything");
    expect(bannerView(guidedJob("cancelled", { guided_progress: guidedProgress() }), 100)).toMatchObject({
      live: false,
      phase: "Cancelled",
      percent: 62,
    });
    expect(bannerView(guidedJob("failed", { error: "nothing to vary" }), 100)).toMatchObject({ phase: "Failed", detail: "nothing to vary" });
  });

  it("shows a layout search too", () => {
    const view = bannerView(job("running", { progress: progress(), elapsed_ms: 5000 }), null);
    expect(view).toMatchObject({ kind: "layout", title: "Layout search", live: true, percent: 25, detail: "1800 layouts tried" });
    expect(view.phase).toContain("generation 41 of 80");
    expect(view.best).toBe("worst-case power 50.4 W · held at 125 of 125 positions");
    expect(bannerView(job("done", { result: result() }), null)).toMatchObject({ phase: "Finished: 2 layouts", percent: 100 });
  });

  it("a reload picks up a guided design as it does a search", () => {
    expect(jobToResume([job("done", { id: "a" }), guidedJob("running", { id: "b" })])?.id).toBe("b");
    expect(jobToResume([guidedJob("done", { id: "a" })])?.id).toBe("a");
  });
});

describe("applying a design", () => {
  beforeEach(() => {
    useApp.setState({
      scene: null,
      presetId: null,
      sceneLabel: null,
      presets: [],
      selection: null,
      view: DEFAULT_VIEW,
      heat: { ...HEAT, max_rise_K: 55 },
      hold: { ...DEFAULT_HOLD, limits: { max_current_A: 8, min_field_T: 1e-3 } },
      score: { ...DEFAULT_SCORE, nodes: 3 },
      optimise: {
        ...DEFAULT_OPTIMISE_MODE,
        job: guidedJob("done", { guided_result: guidedResult(), guided_progress: guidedProgress() }),
      },
    });
    useApp.getState().loadScene(scene(1), "single");
  });

  it("a finished design changes nothing until it is applied", () => {
    const state = useApp.getState();
    expect(state.scene?.coils).toHaveLength(1);
    expect(state.presetId).toBe("single");
    expect(state.optimise.beforeApply).toBeNull();
    expect(state.hold.limits.max_current_A).toBe(8);
  });

  it("makes the design the scene, with its limits, beside the scene it replaces", () => {
    applyDesign(0);
    const state = useApp.getState();
    expect(state.scene?.coils).toHaveLength(6);
    expect(state.sceneLabel).toBe("Guided design 1, 6 coils");
    expect(state.hold.limits).toEqual({ max_current_A: 1.853, min_field_T: 5e-4, peak_current_A: 2.78 });
    expect(state.heat.max_rise_K).toBe(40);
    expect(state.score).toMatchObject({ active: true, nodes: 5 });
    expect(state.score.reference).toMatchObject({ label: "Current scene", nodes: 5, limits: LIMITS });
    expect(state.optimise.beforeApply).toMatchObject({ presetId: "single", applied: "Design 1", limits: { max_current_A: 8 } });
    expect(state.optimise.beforeApply?.scene.coils).toHaveLength(1);
    // The result stays, so another design can be applied; the scene kept is still the first.
    applyDesign(1);
    expect(useApp.getState().optimise.beforeApply).toMatchObject({ applied: "Design 2", presetId: "single" });
    expect(useApp.getState().optimise.beforeApply?.scene.coils).toHaveLength(1);
    applyDesign(7);
    expect(useApp.getState().optimise.beforeApply?.applied).toBe("Design 2");
  });

  it("puts the scene back as it was", () => {
    applyDesign(0);
    restoreScene();
    const state = useApp.getState();
    expect(state.scene?.coils).toHaveLength(1);
    expect(state.presetId).toBe("single");
    expect(state.hold.limits).toMatchObject({ max_current_A: 8, min_field_T: 1e-3 });
    expect(state.heat.max_rise_K).toBe(55);
    expect(state.score.reference).toBeNull();
    expect(state.optimise.beforeApply).toBeNull();
    expect(state.optimise.job?.state).toBe("done");
    restoreScene();
    expect(useApp.getState().scene?.coils).toHaveLength(1);
  });

  it("the best so far of a running design can be looked at and taken back", () => {
    useApp.setState({
      optimise: { ...DEFAULT_OPTIMISE_MODE, job: guidedJob("running", { guided_progress: guidedProgress() }) },
    });
    applyBestSoFar();
    expect(useApp.getState().scene?.coils).toHaveLength(6);
    expect(useApp.getState().sceneLabel).toBe("Best so far, 6 coils");
    expect(useApp.getState().optimise.beforeApply?.applied).toBe("Best so far");
    restoreScene();
    expect(useApp.getState().scene?.coils).toHaveLength(1);
  });
});
