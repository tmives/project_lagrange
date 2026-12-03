// Reading a layout's scorecard: its rows, its flags in words and how two
// scorecards rank. Pure functions; the numbers come from the engine.
import type { HoldLimits, Scorecard, ScoreFlag, ScoreStatistic } from "../api/types";
import { type FieldUnit, fieldFromSI, formatSignificant, trimNumber } from "../units/units";

export type ScoreRowKey =
  | "power"
  | "peak_current"
  | "temperature"
  | "time_constant"
  | "field"
  | "reserve"
  | "frozen_reserve";

export interface ScoreRow {
  key: ScoreRowKey;
  label: string;
  unit: string;
  /** What "worst" means for this row. */
  worstIs: "largest" | "smallest";
  /** Which positions the row is taken over. */
  over: string;
  /** In the row's unit; null if no position has a value. */
  worst: number | null;
  median: number | null;
  /** Where the worst value is [m]. */
  worstPosition_m: [number, number, number] | null;
  count: number;
}

function row(
  key: ScoreRowKey,
  label: string,
  unit: string,
  worstIs: ScoreRow["worstIs"],
  over: string,
  statistic: ScoreStatistic,
  convert: (value: number) => number = (value) => value,
): ScoreRow {
  return {
    key,
    label,
    unit,
    worstIs,
    over,
    worst: statistic.worst === null ? null : convert(statistic.worst),
    median: statistic.median === null ? null : convert(statistic.median),
    worstPosition_m: statistic.worst_position_m,
    count: statistic.count,
  };
}

/** The rows of a scorecard in display units. `weight_N` is the ball's weight, in which the reserve is read. */
export function scoreRows(card: Scorecard, weight_N: number, fieldUnit: FieldUnit): ScoreRow[] {
  const balanced = "positions with a balance, held or not";
  const held = "held positions where the reserve was evaluated";
  const weights = (newtons: number) => newtons / weight_N;
  return [
    row("power", "Total power", "W", "largest", balanced, card.power_W),
    row("peak_current", "Peak current", "A", "largest", balanced, card.peak_current_A),
    row("temperature", "Hottest coil, rise", "K", "largest", "held positions", card.temperature_rise_K),
    row("time_constant", "Fall-away time", "ms", "smallest", balanced, card.time_constant_ms),
    row("reserve", "Force reserve", "× weight", "smallest", held, card.reserve_N, weights),
    row("frozen_reserve", "Reserve, moment frozen", "× weight", "smallest", held, card.frozen_reserve_N, weights),
    row("field", "|B| at the ball", fieldUnit, "smallest", balanced, card.B_mag_T, (tesla) =>
      fieldFromSI(tesla, fieldUnit),
    ),
  ];
}

/** A scorecard figure, 4 significant figures; "—" where there is none. */
export function formatScore(value: number | null): string {
  if (value === null) return "—";
  // A reserve of nothing comes out of the solver as rounding residue.
  if (Math.abs(value) < 1e-9) return "0";
  return formatSignificant(value, 4);
}

/**
 * Sort key of a layout, smaller is better: the worst-case hold power, as in
 * the engine. A layout with a position that has no balance at all ranks
 * last. A layout that misses the current limit somewhere is still ranked on
 * its power; with `preferCoverage`, layouts that hold everywhere come first.
 */
export function rankKey(card: Scorecard, preferCoverage = false): [number, number] {
  return [card.full_coverage || !preferCoverage ? 0 : 1, card.objective_W ?? Infinity];
}

/** Negative if `a` ranks ahead of `b`, positive if behind, 0 if level. */
export function compareScorecards(a: Scorecard, b: Scorecard, preferCoverage = false): number {
  const ka = rankKey(a, preferCoverage);
  const kb = rankKey(b, preferCoverage);
  if (ka[0] !== kb[0]) return ka[0] - kb[0];
  if (ka[1] === kb[1]) return 0;
  return ka[1] < kb[1] ? -1 : 1;
}

const positions = (n: number) => `${n} position${n === 1 ? "" : "s"}`;

/** A flag of a scorecard as a sentence. */
export function flagText(flag: ScoreFlag, card: Scorecard, limits: HoldLimits, weight_N: number): string {
  switch (flag) {
    case "over_current":
      return (
        `Not held within ${trimNumber(limits.max_current_A, 3)} A at ${card.n_over_current} of ` +
        `${positions(card.n_positions)}` +
        (card.peak_current_A.worst === null
          ? "."
          : `: holding everywhere sampled takes ${formatSignificant(card.peak_current_A.worst, 3)} A.`)
      );
    case "no_balance":
      return `No currents balance the ball at ${positions(card.n_no_balance)}.`;
    case "touches_winding":
      return `The ball would touch a winding at ${positions(card.n_touches_winding)}.`;
    case "reserve_short":
      return (
        `Force reserve below ${formatSignificant(card.reserve_requirement_N / weight_N, 2)} × weight at ` +
        `${card.n_reserve_short} of ${positions(card.reserve_N.count)} checked.`
      );
    case "over_temperature": {
      const worst = card.temperature_rise_K.worst;
      return (
        `Held, but not for long, at ${card.n_over_temperature} of ${positions(card.n_feasible)} held: kept up, the ` +
        `hold takes a coil above the heat limit of +${trimNumber(card.max_rise_K, 1)} K` +
        (worst === null ? ", with no steady temperature at the worst." : `, to +${formatSignificant(worst, 3)} K at the worst.`)
      );
    }
    case "inside_keepout":
      return "A winding is inside the coil keep-out.";
  }
}

/** How the present layout stands against a reference, in a sentence. */
export function verdict(card: Scorecard, reference: Scorecard): string {
  const order = compareScorecards(card, reference);
  const power = (c: Scorecard) => (c.objective_W === null ? "no balance somewhere" : `${formatSignificant(c.objective_W, 3)} W`);
  const held = (c: Scorecard) => `${c.n_feasible} of ${c.n_positions}`;
  const coverage = ` It holds ${held(card)} positions within the limit, the reference ${held(reference)}.`;
  // A difference below the digits shown is not called ahead or behind.
  if (order === 0 || power(card) === power(reference)) {
    return `Level with the reference on worst-case power (${power(card)}).${coverage}`;
  }
  return (
    `${order < 0 ? "Ahead of" : "Behind"} the reference on worst-case power: ${power(card)} against ` +
    `${power(reference)}.${coverage}`
  );
}

/** Whether two scorecards were taken under the same conditions, and if not, why a comparison is loose. */
export function comparisonCaveat(
  limits: HoldLimits,
  nodes: number,
  reference: { limits: HoldLimits; nodes: number },
): string | null {
  const differs: string[] = [];
  if (
    limits.max_current_A !== reference.limits.max_current_A ||
    limits.min_field_T !== reference.limits.min_field_T ||
    (limits.peak_current_A ?? null) !== (reference.limits.peak_current_A ?? null)
  ) {
    differs.push("other limits");
  }
  if (nodes !== reference.nodes) differs.push("another lattice");
  return differs.length ? `The reference was scored with ${differs.join(" and ")}.` : null;
}
