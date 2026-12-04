// The layout search as the UI sees it: its settings, the request they make,
// and how its progress and its results read. Pure functions; the search
// itself runs on the server as a job.
import type {
  Effort,
  Face,
  HeatModel,
  HoldLimits,
  JobStatus,
  LayoutMeets,
  OptimisedLayout,
  OptimiseEstimate,
  OptimiseProgress,
  OptimiseReference,
  OptimiseRequest,
  OptimiseResult,
  Scene,
  Scorecard,
  Symmetry,
} from "../api/types";
import { formatSignificant, trimNumber } from "../units/units";
import { DEFAULT_HEAT, windingGroups, windingShort } from "./winding";

export const MAX_OPTIMISE_COILS = 16;
export const OPTIMISE_NODES = [3, 5, 7] as const;
export const FACES: readonly Face[] = ["+x", "-x", "+y", "-y", "+z", "-z"];

export const SYMMETRY_LABELS: Record<Symmetry, string> = {
  none: "None: every coil on its own",
  mirror: "Mirror: left and right (X)",
  mirror2: "Two mirrors: X and Y",
  rot2: "Half turns about the vertical",
  rot3: "Third turns about the vertical",
  rot4: "Quarter turns about the vertical",
};

/** Coils that the symmetry maps onto each other: the size of a set. */
const SET_SIZE: Record<Symmetry, number> = { none: 1, mirror: 2, mirror2: 4, rot2: 2, rot3: 3, rot4: 4 };

export const EFFORT_LABELS: Record<Effort, string> = {
  quick: "Quick: one start, a first look",
  standard: "Standard: three starts",
  thorough: "Thorough: six starts, longer",
};

/** A range of a winding dimension [m], smallest first. */
export type Range = [number, number];

/**
 * How the search winds the coils. "scene": as they are wound in the scene.
 * Otherwise every candidate is wound for the drivers, and the ticked
 * dimensions of the winding section are searched with the layout: one shape
 * for all coils, or one for each set of coils the symmetry maps onto each
 * other.
 */
export interface WindingSettings {
  mode: "scene" | "identical" | "per_set";
  varyInner: boolean;
  innerRadius_m: Range;
  varyBuild: boolean;
  /** Outer radius minus inner radius. */
  build_m: Range;
  varyLength: boolean;
  length_m: Range;
  /** Largest share of the section that is copper. */
  maxFill: number;
  wire: "awg" | "ideal";
  /** Ampere-turn budget per coil at the peak current; 0: what the heat allows. */
  ampereTurnBudget_A: number;
}

export const DEFAULT_WINDING: WindingSettings = {
  mode: "scene",
  varyInner: true,
  innerRadius_m: [0.01, 0.05],
  varyBuild: true,
  build_m: [0.008, 0.05],
  varyLength: true,
  length_m: [0.01, 0.07],
  maxFill: 0.6,
  wire: "awg",
  ampereTurnBudget_A: 0,
};

export interface OptimiseSettings {
  coilCount: number;
  symmetry: Symmetry;
  /** Coils on the vertical through the centre: above, then below. */
  onAxis: number;
  identical: boolean;
  /** Force reserve asked for, in multiples of the ball's weight; 0: none. */
  reserve: number;
  /** Nodes per side of the lattice of ball positions. */
  nodes: number;
  /** Check the layouts found on a lattice two nodes finer per side. */
  fineCheck: boolean;
  effort: Effort;
  results: number;
  seed: number;
  /** Faces of the workspace with an access opening. */
  openings: Face[];
  openingWidth_m: number;
  reference: "cube" | "scene";
  maxStandoff_m: number;
  minGap_m: number;
  maxTilt_deg: number;
  winding: WindingSettings;
}

export const DEFAULT_OPTIMISE: OptimiseSettings = {
  coilCount: 8,
  symmetry: "rot4",
  onAxis: 0,
  identical: true,
  reserve: 0.5,
  nodes: 5,
  fineCheck: true,
  effort: "standard",
  results: 3,
  seed: 0,
  openings: [],
  openingWidth_m: 0.04,
  reference: "cube",
  maxStandoff_m: 0.06,
  minGap_m: 0.002,
  maxTilt_deg: 60,
  winding: DEFAULT_WINDING,
};

/** Why the winding settings cannot be searched, or null if they can. */
export function windingError(winding: WindingSettings): string | null {
  if (winding.mode === "scene") return null;
  const ranges: [boolean, Range, string, boolean][] = [
    [winding.varyInner, winding.innerRadius_m, "bore diameter", false],
    [winding.varyBuild, winding.build_m, "radial build", true],
    [winding.varyLength, winding.length_m, "length", true],
  ];
  for (const [varied, [low, high], name, positive] of ranges) {
    if (!varied) continue;
    if (!(low <= high)) return `The smallest ${name} is above the largest.`;
    if (positive ? !(low > 0) : !(low >= 0)) return `The ${name} must be greater than zero.`;
    if (high > 1) return `The ${name} is limited to 1 m.`;
  }
  if (!(winding.maxFill > 0 && winding.maxFill <= 1)) return "The fill factor is between 0 and 1.";
  return null;
}

/** The winding part of a search request: null keeps the windings of the scene. */
export function windingRequest(winding: WindingSettings): OptimiseRequest["winding"] {
  if (winding.mode === "scene") return null;
  return {
    shapes: winding.mode,
    inner_radius_m: winding.varyInner ? winding.innerRadius_m : null,
    build_m: winding.varyBuild ? winding.build_m : null,
    length_m: winding.varyLength ? winding.length_m : null,
    max_fill: winding.maxFill,
    wire: winding.wire,
    max_ampere_turns_A: winding.ampereTurnBudget_A > 0 ? winding.ampereTurnBudget_A : null,
  };
}

/** Whether the symmetry has a vertical axis that a coil can sit on. */
export function hasAxis(symmetry: Symmetry): boolean {
  return symmetry !== "none" && symmetry !== "mirror";
}

/** Why `count` coils cannot be laid out with this symmetry, or null if they can. The engine's rule. */
export function layoutShapeError(count: number, symmetry: Symmetry, onAxis: number): string | null {
  if (!Number.isInteger(count) || count < 1 || count > MAX_OPTIMISE_COILS) {
    return `Choose between 1 and ${MAX_OPTIMISE_COILS} coils.`;
  }
  if (onAxis > 0 && !hasAxis(symmetry)) return "Coils on the vertical axis need two mirrors or turns about the vertical.";
  if (symmetry === "none" || symmetry === "mirror") return null;
  const rest = count - onAxis;
  const size = SET_SIZE[symmetry];
  if (rest < 0 || rest % size !== 0) {
    const off = onAxis === 0 ? "" : ` with ${onAxis} on the axis`;
    return `${count} coils${off} do not divide into sets of ${size}. Change the count, the coils on the axis or the symmetry.`;
  }
  return null;
}

/**
 * The symmetry and the coils on the axis to use after the coil count or the
 * symmetry was changed: what was chosen if it fits, else the same symmetry
 * with another number of coils on the axis, else no symmetry.
 */
export function fitShape(
  count: number,
  symmetry: Symmetry,
  onAxis: number,
): Pick<OptimiseSettings, "symmetry" | "onAxis"> {
  const wanted = hasAxis(symmetry) ? onAxis : 0;
  for (const axis of [wanted, 0, 2, 1]) {
    if (layoutShapeError(count, symmetry, axis) === null) return { symmetry, onAxis: axis };
  }
  return { symmetry: "none", onAxis: 0 };
}

/** The request that starts a search with these settings on this scene. */
export function optimiseRequest(
  scene: Scene,
  settings: OptimiseSettings,
  limits: HoldLimits,
  heat: HeatModel = DEFAULT_HEAT,
): OptimiseRequest {
  const fine = settings.nodes + 2;
  return {
    scene,
    coil_count: settings.coilCount,
    symmetry: settings.symmetry,
    on_axis: settings.onAxis,
    identical_coils: settings.identical,
    openings: settings.openings.map((face) => ({ face, width_m: settings.openingWidth_m })),
    min_gap_m: settings.minGap_m,
    max_standoff_m: settings.maxStandoff_m,
    max_tilt_rad: (settings.maxTilt_deg * Math.PI) / 180,
    limits,
    heat,
    winding: windingRequest(settings.winding),
    reserve_requirement: settings.reserve,
    counts: [settings.nodes, settings.nodes, settings.nodes],
    fine_counts: settings.fineCheck ? [fine, fine, fine] : null,
    detect_jumps: true,
    reference: settings.reference === "scene" && scene.coils.length > 0 ? "scene" : "cube",
    effort: settings.effort,
    results: settings.results,
    seed: settings.seed,
  };
}

/** Where a running search is, in a sentence. */
export function stageText(progress: OptimiseProgress | null): string {
  if (!progress) return "Starting the search…";
  switch (progress.stage) {
    case "search":
      return (
        `Searching: start ${progress.island} of ${progress.islands}, generation ${progress.generation} of ` +
        `${progress.generations}`
      );
    case "polish":
      return "Refining the best layouts";
    case "score":
      return "Scoring the layouts found";
  }
}

/** A duration as "42 s" or "3 min 05 s". */
export function formatDuration(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 60) return `${seconds} s`;
  return `${Math.floor(seconds / 60)} min ${String(seconds % 60).padStart(2, "0")} s`;
}

const ESTIMATE_TEXT: Record<OptimiseEstimate["meets"], string> = {
  all: "Holds at every position, with the force reserve",
  reserve_short: "Holds at every position; short of the force reserve",
  over_current: "Does not hold at every position within the current limit",
  no_balance: "No currents balance the ball at some positions",
  collides: "Windings too close to each other",
  not_placed: "A coil has no place clear of the openings",
};

export function estimateText(estimate: OptimiseEstimate): string {
  return ESTIMATE_TEXT[estimate.meets];
}

const MEETS_TEXT: Record<LayoutMeets, string> = {
  all: "holds everywhere, with the reserve",
  reserve_short: "holds everywhere, short of the reserve",
  not_covered: "does not hold everywhere",
};

export function meetsText(meets: LayoutMeets): string {
  return MEETS_TEXT[meets];
}

const watts = (value: number | null) => (value === null ? "—" : formatSignificant(value, 3));

export interface ComparisonRow {
  /** "reference" or the index of the layout in the result. */
  key: "reference" | number;
  label: string;
  meets: LayoutMeets;
  /** Positions held within the current limit, of those scored: "108/125". */
  held: string;
  fullCoverage: boolean;
  /** Worst-case power [W], 3 significant figures; "—" without a balance somewhere. */
  power: string;
  /** Median power over the positions [W]. */
  medianPower: string;
  /** Largest coil current over the positions [A]. */
  peak: string;
  /** Smallest force reserve in multiples of the ball's weight; "—" if it was not evaluated. */
  reserve: string;
  /** Checked positions short of the reserve asked for, of those checked: "0/23". */
  reserveShortOf: string;
  reserveShort: boolean;
  /** Pairs of neighbouring positions between which the hold jumps, of those with a balance. */
  jumps: string;
  /** The same layout on the finer lattice; null if it was not checked. */
  fineHeld: string | null;
  fineFullCoverage: boolean;
  finePower: string | null;
  beatsReference: boolean | null;
  /** Steady rise of the hottest coil over the held positions [K]; "—" if nothing is held. */
  temperature: string;
  /** Held positions where a coil would settle above the heat limit. */
  overTemperature: boolean;
  /** Turns and wire of the coils, those wound alike once: "429 × AWG 13". */
  winding: string;
  /** Bore diameter, outer diameter and length of the windings [mm]: "70 / 141 / 52". */
  size: string;
  /** Copper of all coils [kg]. */
  copper: string;
  /** Largest steady voltage of a coil at the peak current, and the supply that goes with it [V]. */
  voltage: string;
}

function comparisonRow(
  key: ComparisonRow["key"],
  label: string,
  entry: OptimisedLayout | OptimiseReference,
  reserveRequirement: number,
): ComparisonRow {
  const card: Scorecard = entry.scorecard;
  const fine = entry.fine;
  const worstReserve = card.reserve_N.worst;
  // The scorecard states what was asked for in newtons: that gives the ball's weight.
  const weight_N = reserveRequirement > 0 ? card.reserve_requirement_N / reserveRequirement : 0;
  const hottest = card.temperature_rise_K;
  const groups = windingGroups(entry.winding.coils);
  const mm = (metres: number) => trimNumber(metres * 1000, 0);
  const driver = entry.winding.driver;
  return {
    temperature: hottest.count === 0 ? "—" : hottest.worst === null ? "∞" : `+${hottest.worst.toFixed(1)}`,
    overTemperature: card.n_over_temperature > 0,
    winding: groups.map((group) => windingShort(group.spec)).join("; "),
    size: groups
      .map(({ spec }) => `${mm(spec.inner_diameter_m)} / ${mm(spec.outer_diameter_m)} / ${mm(spec.length_m)}`)
      .join("; "),
    copper: formatSignificant(entry.winding.copper_mass_kg, 3),
    voltage: `${formatSignificant(driver.resistive_voltage_V, 3)} (${trimNumber(driver.supply_voltage_V, 3)})`,
    key,
    label,
    meets: entry.meets,
    held: `${card.n_feasible}/${card.n_positions}`,
    fullCoverage: card.full_coverage,
    power: watts(card.objective_W),
    medianPower: watts(card.power_W.median),
    peak: card.peak_current_A.worst === null ? "—" : formatSignificant(card.peak_current_A.worst, 3),
    reserve: worstReserve === null || !(weight_N > 0) ? "—" : (worstReserve / weight_N).toFixed(2),
    reserveShortOf: card.reserve_N.count > 0 ? `${card.n_reserve_short}/${card.reserve_N.count}` : "—",
    reserveShort: card.n_reserve_short > 0,
    jumps: `${card.n_jump_pairs}/${card.n_pairs}`,
    fineHeld: fine ? `${fine.n_feasible}/${fine.n_positions}` : null,
    fineFullCoverage: fine ? fine.full_coverage : false,
    finePower: fine ? watts(fine.objective_W) : null,
    beatsReference: "beats_reference" in entry ? entry.beats_reference : null,
  };
}

export function layoutLabel(index: number, layout: OptimisedLayout): string {
  const count = layout.scene.coils.length;
  return `Optimised layout ${index + 1}, ${count} coil${count === 1 ? "" : "s"}`;
}

/** The reference and the layouts found, one row each, as the comparison table shows them. */
export function comparisonRows(result: OptimiseResult): ComparisonRow[] {
  const rows: ComparisonRow[] = [];
  const asked = result.reserve_requirement;
  if (result.reference) rows.push(comparisonRow("reference", result.reference.name, result.reference, asked));
  result.layouts.forEach((layout, k) => rows.push(comparisonRow(k, `Layout ${k + 1}`, layout, asked)));
  return rows;
}

/** How a layout stands against the search's reference, in a sentence. */
export function layoutVerdict(layout: OptimisedLayout, reference: OptimiseReference | null): string {
  const card = layout.scorecard;
  const own = `${meetsText(layout.meets)} (${card.n_feasible} of ${card.n_positions}), worst-case power ${watts(card.objective_W)} W`;
  if (!reference || layout.beats_reference === null) return `This layout ${own}.`;
  const other = reference.scorecard;
  const theirs =
    `${meetsText(reference.meets)} (${other.n_feasible} of ${other.n_positions}), ` +
    `worst-case power ${watts(other.objective_W)} W`;
  return `${layout.beats_reference ? "Ahead of" : "Not ahead of"} the ${reference.name.toLowerCase()}: this layout ${own}; the ${reference.name.toLowerCase()} ${theirs}.`;
}

/** The conditions a result was scored under, in a sentence. */
export function conditionsText(result: OptimiseResult, ballClearance_m: number): string {
  const [n] = result.counts;
  const reserve =
    result.reserve_requirement > 0
      ? `force reserve of ${trimNumber(result.reserve_requirement, 2)} × weight asked for on ${result.reserve_count} directions at every second position`
      : "no force reserve asked for";
  const fine = result.fine_counts ? `; checked on ${result.fine_counts[0]} × ${result.fine_counts[1]} × ${result.fine_counts[2]}` : "";
  const peak = result.limits.peak_current_A ?? null;
  const within = peak === null ? "" : ` within ${trimNumber(peak, 3)} A`;
  const wound = result.winding
    ? ` Every coil was wound for the drivers: the most turns of one wire${result.winding.wire === "awg" ? " gauge" : ""} ` +
      `that keep it within +${trimNumber(result.heat.max_rise_K, 1)} K at ${trimNumber(result.limits.max_current_A, 3)} A.`
    : "";
  return (
    `Scored on ${n} × ${result.counts[1]} × ${result.counts[2]} positions of the ball-centre region ` +
    `(ball clearance ${trimNumber(ballClearance_m * 1000, 2)} mm) at ${trimNumber(result.limits.max_current_A, 3)} A and ` +
    `${trimNumber(result.limits.min_field_T * 1000, 3)} mT, ${reserve}${within}${fine}.${wound}`
  );
}

/** The job to show after a reload: the one waiting or running, else the last one that ended with a result. */
export function jobToResume(jobs: JobStatus[]): JobStatus | null {
  const optimise = jobs.filter((job) => job.kind === "optimise" || job.kind === "guided");
  const live = optimise.filter((job) => job.state === "queued" || job.state === "running");
  if (live.length) return live[0]!;
  const done = optimise.filter((job) => job.state === "done");
  return done.length ? done[done.length - 1]! : null;
}
