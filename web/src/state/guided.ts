// The guided design as the UI sees it: its settings, the request they make,
// the mode the two switches choose, and how its progress and its results
// read. Pure functions; the design itself runs on the server as a job.
import type {
  GuidedEstimate,
  GuidedLayout,
  GuidedMeets,
  GuidedMode,
  GuidedPhase,
  GuidedProgress,
  GuidedReference,
  GuidedRequest,
  GuidedResult,
  HeatModel,
  HoldLimits,
  JobStatus,
  Scene,
} from "../api/types";
import { formatSignificant, trimNumber } from "../units/units";
import {
  formatDuration,
  layoutShapeError,
  type OptimiseSettings,
  type Range,
  stageText,
} from "./optimise";
import { DEFAULT_HEAT, windingGroups, windingShort } from "./winding";

/** What only the guided design asks; the effort and the rules of placement are the layout search's. */
export interface GuidedSettings {
  /** Search where the coils stand; false: the scene's coils keep their layout. */
  searchPoses: boolean;
  /** One size for all coils; false: a size per coil (per set of coils the symmetry maps onto each other). */
  identical: boolean;
  /** Most power the hold may take at its worst position, in the warm copper [W]; null: no budget. */
  budget_W: number | null;
  /** Most current a driver channel gives [A]; null: free, the design reports what it needs. */
  maxCurrent_A: number | null;
  /** Most steady voltage across a coil [V]; null: free. */
  maxVoltage_V: number | null;
  /** Largest current of a channel over its continuous current. */
  peakRatio: number;
  innerRadius_m: Range;
  /** Outer radius minus inner radius. */
  build_m: Range;
  length_m: Range;
  maxFill: number;
  wire: "awg" | "ideal";
  /**
   * Positions per side of the lattice the designs are searched on. Finer than the layout search's: the
   * smallest coils only just hold the positions sampled, and a coarse lattice leaves bands between them
   * that are not held.
   */
  nodes: number;
  /** Check the designs found on a lattice two positions per side finer; a design that fails it is ranked so. */
  fineCheck: boolean;
}

export const DEFAULT_GUIDED: GuidedSettings = {
  searchPoses: false,
  identical: true,
  budget_W: 100,
  maxCurrent_A: null,
  maxVoltage_V: null,
  peakRatio: 1.5,
  innerRadius_m: [0.01, 0.05],
  build_m: [0.008, 0.05],
  length_m: [0.01, 0.07],
  maxFill: 0.6,
  wire: "awg",
  nodes: 7,
  fineCheck: true,
};

/** Positions per side a guided design can be searched on: the check on two more stays within the largest map. */
export const GUIDED_NODES = [3, 5, 7] as const;

/** The mode the two switches choose. The engine's rule. */
export function guidedMode(settings: Pick<GuidedSettings, "searchPoses" | "identical">): GuidedMode {
  if (settings.searchPoses) return settings.identical ? "layout_then_size" : "joint";
  return settings.identical ? "size" : "size_each";
}

export const MODE_LABELS: Record<GuidedMode, string> = {
  size: "Coil sizing on the current layout",
  size_each: "Per-coil sizing on the current layout",
  layout_then_size: "Layout search, then coil sizing",
  joint: "Joint layout & coil sizing",
};

const MODE_TEXT: Record<GuidedMode, string> = {
  size:
    "The coils stay where they are and all get one size: the smallest that holds the ball within the limits. " +
    "The quickest of the four.",
  size_each:
    "The coils stay where they are and are sized one by one. Coils that are mirror images or turns of each " +
    "other share a size, so the layout keeps its symmetry.",
  layout_then_size:
    "Two steps: first where the coils stand, for the least power with coils of the present size; then one " +
    "size for the coils of each layout found, and of the layout in the scene.",
  joint:
    "The two-step search first; then a size per set of coils on each layout found; then places and sizes " +
    "together from those designs, as one problem with many more unknowns. It returns nothing worse than " +
    "the two steps and can find what they cannot, and it runs much longer: expect about twice the runtime " +
    "of the two-step search.",
};

export function modeText(mode: GuidedMode): string {
  return MODE_TEXT[mode];
}

const PHASE_LABELS: Record<GuidedPhase, string> = {
  layout: "Layout search",
  size: "Coil sizing",
  joint: "Joint layout & coil sizing",
  score: "Scoring the designs found",
};

export function phaseLabel(key: GuidedPhase): string {
  return PHASE_LABELS[key];
}

/** Why the settings cannot be designed for on this scene, or null if they can. */
export function guidedError(settings: GuidedSettings, search: OptimiseSettings, scene: Scene): string | null {
  if (settings.searchPoses) {
    const shape = layoutShapeError(search.coilCount, search.symmetry, search.onAxis);
    if (shape) return shape;
  } else if (scene.coils.length === 0) {
    return "The scene has no coils whose layout could be kept. Add coils, or search the coil poses too.";
  }
  const ranges: [Range, string, boolean][] = [
    [settings.innerRadius_m, "bore diameter", false],
    [settings.build_m, "radial build", true],
    [settings.length_m, "length", true],
  ];
  for (const [[low, high], name, positive] of ranges) {
    if (!(low <= high)) return `The smallest ${name} is above the largest.`;
    if (positive ? !(low > 0) : !(low >= 0)) return `The ${name} must be greater than zero.`;
    if (high > 1) return `The ${name} is limited to 1 m.`;
  }
  if (ranges.every(([[low, high]]) => low === high)) {
    return "Nothing is left to size: give at least one dimension of the winding a range.";
  }
  if (!(settings.maxFill > 0 && settings.maxFill <= 1)) return "The fill factor is between 0 and 1.";
  if (!(settings.peakRatio >= 1 && settings.peakRatio <= 10)) return "The peak ratio is between 1 and 10.";
  for (const [value, name] of [
    [settings.budget_W, "watt budget"],
    [settings.maxCurrent_A, "current limit"],
    [settings.maxVoltage_V, "voltage limit"],
  ] as const) {
    if (value !== null && !(value > 0)) return `The ${name} must be greater than zero, or left empty.`;
  }
  return null;
}

/** The request that starts a guided design with these settings on this scene. */
export function guidedRequest(
  scene: Scene,
  settings: GuidedSettings,
  search: OptimiseSettings,
  limits: HoldLimits,
  heat: HeatModel = DEFAULT_HEAT,
): GuidedRequest {
  const fine = settings.nodes + 2;
  return {
    scene,
    search_poses: settings.searchPoses,
    identical_coils: settings.identical,
    power_budget_W: settings.budget_W,
    max_current_A: settings.maxCurrent_A,
    max_voltage_V: settings.maxVoltage_V,
    peak_ratio: settings.peakRatio,
    min_field_T: limits.min_field_T,
    heat,
    inner_radius_m: settings.innerRadius_m,
    build_m: settings.build_m,
    length_m: settings.length_m,
    max_fill: settings.maxFill,
    wire: settings.wire,
    coil_count: settings.searchPoses ? search.coilCount : null,
    symmetry: search.symmetry,
    on_axis: search.onAxis,
    openings: search.openings.map((face) => ({ face, width_m: search.openingWidth_m })),
    min_gap_m: search.minGap_m,
    max_standoff_m: search.maxStandoff_m,
    max_tilt_rad: (search.maxTilt_deg * Math.PI) / 180,
    reserve_requirement: search.reserve,
    reference_limits: limits,
    counts: [settings.nodes, settings.nodes, settings.nodes],
    fine_counts: settings.fineCheck ? [fine, fine, fine] : null,
    detect_jumps: true,
    effort: search.effort,
    results: search.results,
    seed: search.seed,
  };
}

const cm3 = (volume_m3: number) => formatSignificant(volume_m3 * 1e6, 3);
const figure = (value: number | null | undefined, digits = 3) =>
  value === null || value === undefined ? "—" : formatSignificant(value, digits);

/** What the search's bound says of its best design so far, in a few words. */
const ESTIMATE_TEXT: Record<GuidedEstimate["meets"], string> = {
  all: "meets every limit",
  reserve_short: "holds everywhere; the force reserve is not yet confirmed",
  over_budget: "holds everywhere, over the watt budget",
  over_current: "does not hold at every position yet",
  no_balance: "no currents balance the ball at some positions",
  collides: "windings too close to each other",
  not_placed: "a coil has no place clear of the openings",
};

/** The best design so far in one line: "1290 cm³ · 65.2 W of 100 W · 1.85 A continuous". */
export function bestText(estimate: GuidedEstimate, budget_W: number | null): string {
  const parts: string[] = [];
  if (estimate.volume_m3 !== null) parts.push(`${cm3(estimate.volume_m3)} cm³`);
  if (estimate.supply_power_W !== null) {
    parts.push(
      `${figure(estimate.supply_power_W)} W${budget_W === null ? "" : ` of ${trimNumber(budget_W, 1)} W`}`,
    );
  }
  if (estimate.continuous_current_A !== null) parts.push(`${figure(estimate.continuous_current_A)} A continuous`);
  parts.push(ESTIMATE_TEXT[estimate.meets]);
  return parts.join(" · ");
}

/** Where a running guided design is: "Phase 2 of 3 · Coil sizing". */
export function phaseText(progress: GuidedProgress | null): string {
  if (!progress) return "Starting…";
  return `Phase ${progress.phase} of ${progress.phases} · ${phaseLabel(progress.phase_key)}`;
}

/** What the phase is doing, below its name. */
export function phaseDetail(progress: GuidedProgress): string {
  if (progress.phase_key === "score") return "Hold maps of the designs found";
  switch (progress.stage) {
    case "search":
      return (
        `Start ${progress.island} of ${progress.islands}, generation ${progress.generation} of ` +
        `${progress.generations}`
      );
    case "polish":
      return "Refining the best designs";
    case "score":
      return "Scoring the designs found";
  }
}

const MEETS_TEXT: Record<GuidedMeets, string> = {
  all: "meets everything",
  reserve_short: "short of the force reserve",
  over_budget: "over the watt budget",
  check_short: "does not hold between the positions searched",
  not_covered: "does not hold everywhere",
};

export function guidedMeetsText(meets: GuidedMeets): string {
  return MEETS_TEXT[meets];
}

export interface GuidedRow {
  /** "reference" or the index of the design in the result. */
  key: "reference" | number;
  label: string;
  meets: GuidedMeets;
  meetsText: string;
  /** Winding volume of all coils [cm³]. */
  volume: string;
  /** Copper of all coils [kg]. */
  copper: string;
  /** Worst-case power in the warm copper [W]; "—" if nothing is held. */
  power: string;
  overBudget: boolean;
  /** Steady rise of the hottest coil over the held positions [K]. */
  temperature: string;
  overTemperature: boolean;
  /** Positions held within the continuous current: "125/125". */
  held: string;
  fullCoverage: boolean;
  /** Smallest force reserve in multiples of the ball's weight. */
  reserve: string;
  reserveShortOf: string;
  reserveShort: boolean;
  /** What a driver channel must give: continuous / largest [A]. */
  current: string;
  /** Largest current a coil carries in a hold [A]. */
  holdCurrent: string;
  /** Steady voltage across the coil that needs most, at the largest current [V]. */
  voltage: string;
  /** Turns and wire of the coils, those wound alike once. */
  winding: string;
  /** Bore diameter, outer diameter and length of the windings [mm]. */
  size: string;
  /** The same design on the finer lattice; null if it was not checked. */
  fineHeld: string | null;
  fineFullCoverage: boolean;
  beatsReference: boolean | null;
}

function guidedRow(
  key: GuidedRow["key"],
  label: string,
  entry: GuidedLayout | GuidedReference,
  result: GuidedResult,
): GuidedRow {
  const card = entry.scorecard;
  const asked = result.reserve_requirement;
  const weight_N = asked > 0 ? card.reserve_requirement_N / asked : 0;
  const worstReserve = card.reserve_N.worst;
  const hottest = card.temperature_rise_K;
  const groups = windingGroups(entry.winding.coils);
  const mm = (metres: number) => trimNumber(metres * 1000, 0);
  const peak = entry.limits.peak_current_A ?? entry.limits.max_current_A;
  return {
    key,
    label,
    meets: entry.meets,
    meetsText: MEETS_TEXT[entry.meets],
    volume: cm3(entry.volume_m3),
    copper: formatSignificant(entry.copper_mass_kg, 3),
    power: figure(entry.supply_power_W),
    overBudget: entry.within_budget === false,
    temperature: hottest.count === 0 ? "—" : hottest.worst === null ? "∞" : `+${hottest.worst.toFixed(1)}`,
    overTemperature: card.n_over_temperature > 0,
    held: `${card.n_feasible}/${card.n_positions}`,
    fullCoverage: card.full_coverage,
    reserve: worstReserve === null || !(weight_N > 0) ? "—" : (worstReserve / weight_N).toFixed(2),
    reserveShortOf: card.reserve_N.count > 0 ? `${card.n_reserve_short}/${card.reserve_N.count}` : "—",
    reserveShort: card.n_reserve_short > 0,
    current: `${figure(entry.limits.max_current_A)} / ${figure(peak)}`,
    holdCurrent: figure(entry.hold_current_A),
    voltage: figure(entry.peak_voltage_V),
    winding: groups.map((group) => windingShort(group.spec)).join("; "),
    size: groups
      .map(({ spec }) => `${mm(spec.inner_diameter_m)} / ${mm(spec.outer_diameter_m)} / ${mm(spec.length_m)}`)
      .join("; "),
    fineHeld: entry.fine ? `${entry.fine.n_feasible}/${entry.fine.n_positions}` : null,
    fineFullCoverage: entry.fine ? entry.fine.full_coverage : false,
    beatsReference: "beats_reference" in entry ? entry.beats_reference : null,
  };
}

/** The scene as it is and the designs found, one row each, as the comparison table shows them. */
export function guidedRows(result: GuidedResult): GuidedRow[] {
  const rows: GuidedRow[] = [];
  if (result.reference) rows.push(guidedRow("reference", result.reference.name, result.reference, result));
  result.layouts.forEach((layout, k) => rows.push(guidedRow(k, `Design ${k + 1}`, layout, result)));
  return rows;
}

export function designLabel(index: number, layout: GuidedLayout): string {
  const count = layout.scene.coils.length;
  return `Guided design ${index + 1}, ${count} coil${count === 1 ? "" : "s"}`;
}

/**
 * How far a design is from holding the positions of the finer check it misses: the current the hardest of
 * them needs against the continuous current it is wound for and the largest its drivers give.
 */
function checkMiss(design: GuidedLayout): string {
  const needed = design.fine?.peak_current_A.worst;
  const continuous = design.limits.max_current_A;
  if (needed === null || needed === undefined || !(continuous > 0) || !(needed > continuous)) return "";
  const peak = design.limits.peak_current_A;
  const within =
    peak !== null && peak !== undefined && needed <= peak
      ? `, within the ${figure(peak)} A its drivers give at most: held there for a while, not without end`
      : peak !== null && peak !== undefined
        ? `, more than the ${figure(peak)} A its drivers give`
        : "";
  const ratio = needed / continuous;
  return (
    ` (the hardest of the others needs ${figure(needed)} A, ${trimNumber(ratio, 2)} × the continuous current ` +
    `and about ${trimNumber(ratio * ratio, 1)} × the heat${within})`
  );
}

/** The outcome of a finished guided design, in a sentence: what its best design meets and how big it is. */
export function guidedSummary(result: GuidedResult): string {
  const best = result.layouts[0];
  if (!best) return "No design was found.";
  const size = `${cm3(best.volume_m3)} cm³ of winding, ${formatSignificant(best.copper_mass_kg, 3)} kg of copper`;
  const needs =
    `${figure(best.limits.peak_current_A ?? best.limits.max_current_A)} A and ` +
    `${figure(best.peak_voltage_V)} V per channel`;
  if (best.meets === "all") {
    const reference = result.reference;
    const against =
      reference && reference.meets === "all" && reference.volume_m3 > 0
        ? ` (${trimNumber((best.volume_m3 / reference.volume_m3) * 100, 0)} % of the current scene)`
        : "";
    return `The smallest design that meets everything: ${size}${against}; it needs ${needs}.`;
  }
  const why: Record<Exclude<GuidedMeets, "all">, string> = {
    reserve_short: "it holds the ball everywhere but is short of the force reserve at some positions",
    over_budget:
      `it holds the ball everywhere but takes ${figure(best.supply_power_W)} W at its worst position, over the ` +
      `budget of ${trimNumber(result.power_budget_W ?? 0, 1)} W`,
    check_short:
      `it holds the ball at all ${best.scorecard.n_positions} positions it was searched on, but at ` +
      `${best.fine?.n_feasible ?? 0} of ${best.fine?.n_positions ?? 0} positions of the finer check` +
      checkMiss(best),
    not_covered: `it holds the ball at ${best.scorecard.n_feasible} of ${best.scorecard.n_positions} positions`,
  };
  const finer =
    Math.max(...result.counts) < Math.max(...GUIDED_NODES) ? "Search with more positions per side, or lower" : "Lower";
  const advice =
    best.meets === "check_short"
      ? "The smallest coils only just hold the positions they were searched on, and a harder position " +
        `between them is then not held within the heat limit. ${finer} the largest rise of the heat limit: ` +
        "the design is then rated below what its coils can shed, which leaves heat to spare for such positions " +
        "(the check, made at the design's own rating, still reports them)."
      : "Widen the size ranges, raise the budget or the limits, or search the coil poses.";
  return `No design meets everything. The closest: ${why[best.meets]}; ${size}. ${advice}`;
}

/** The conditions a guided result was found under, in a sentence. */
export function guidedConditions(result: GuidedResult): string {
  const [nx, ny, nz] = result.counts;
  const budget =
    result.power_budget_W === null
      ? "no watt budget"
      : `a budget of ${trimNumber(result.power_budget_W, 1)} W in the warm copper`;
  const current =
    result.max_current_A === null
      ? "current free"
      : `${trimNumber(result.max_current_A, 3)} A per channel (${trimNumber(result.max_current_A / result.peak_ratio, 3)} A continuous)`;
  const voltage = result.max_voltage_V === null ? "voltage free" : `${trimNumber(result.max_voltage_V, 3)} V per coil`;
  const reserve =
    result.reserve_requirement > 0
      ? `a force reserve of ${trimNumber(result.reserve_requirement, 2)} × weight`
      : "no force reserve";
  return (
    `Least winding volume with the ball held on ${nx} × ${ny} × ${nz} positions, ${reserve}, every coil within ` +
    `+${trimNumber(result.heat.max_rise_K, 1)} K, ${budget}, ${current}, ${voltage}.`
  );
}

/** "1 design", "3 designs". */
export function designCount(count: number): string {
  return `${count} design${count === 1 ? "" : "s"}`;
}

export interface BannerView {
  kind: "guided" | "layout";
  state: JobStatus["state"];
  title: string;
  /** "Phase 2 of 3 · Coil sizing", or what a layout search is doing. */
  phase: string;
  detail: string;
  /** 0 to 100. */
  percent: number;
  best: string | null;
  elapsed: string;
  live: boolean;
}

/** What the progress banner shows of a job. */
export function bannerView(job: JobStatus, budget_W: number | null): BannerView {
  const live = job.state === "queued" || job.state === "running";
  const elapsed = formatDuration(job.elapsed_ms);
  if (job.kind === "guided") {
    const progress = job.guided_progress ?? null;
    const result = job.guided_result ?? null;
    const mode = result?.mode ?? progress?.mode ?? null;
    const title = mode ? MODE_LABELS[mode] : "Guided design";
    let phase = phaseText(progress);
    let detail = progress ? `${phaseDetail(progress)} · ${progress.evaluations} designs tried` : "";
    if (job.state === "queued") [phase, detail] = ["Waiting for another job to end", ""];
    if (job.state === "done") {
      [phase, detail] = [`Finished: ${designCount(result?.layouts.length ?? 0)}`, result ? guidedSummary(result) : ""];
    }
    if (job.state === "cancelled") [phase, detail] = ["Cancelled", "The best design it had found is kept."];
    if (job.state === "failed") [phase, detail] = ["Failed", job.error ?? "unknown error"];
    return {
      kind: "guided",
      state: job.state,
      title,
      phase,
      detail,
      percent: job.state === "done" ? 100 : Math.round((progress?.fraction ?? 0) * 100),
      best: progress?.best && job.state !== "done" ? bestText(progress.best, budget_W) : null,
      elapsed,
      live,
    };
  }
  const progress = job.progress ?? null;
  let phase = stageText(progress);
  let detail = progress ? `${progress.evaluations} layouts tried` : "";
  if (job.state === "queued") [phase, detail] = ["Waiting for another job to end", ""];
  if (job.state === "done") [phase, detail] = [`Finished: ${job.result?.layouts.length ?? 0} layouts`, ""];
  if (job.state === "cancelled") [phase, detail] = ["Cancelled", "The best layout it had found is kept."];
  if (job.state === "failed") [phase, detail] = ["Failed", job.error ?? "unknown error"];
  const best = progress?.best;
  return {
    kind: "layout",
    state: job.state,
    title: "Layout search",
    phase,
    detail,
    percent: job.state === "done" ? 100 : Math.round((progress?.fraction ?? 0) * 100),
    best:
      best && job.state !== "done" && best.worst_power_W !== null
        ? `worst-case power ${formatSignificant(best.worst_power_W, 3)} W · held at ${best.n_held} of ${best.n_positions} positions`
        : null,
    elapsed,
    live,
  };
}
