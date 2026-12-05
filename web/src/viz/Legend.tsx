import { useMemo } from "react";

import type { Scene } from "../api/types";
import { findCoil } from "../state/scene";
import { useApp } from "../state/store";
import { type FieldUnit, fieldFromSI, fieldToSI, formatLength, formatSignificant, trimNumber } from "../units/units";
import { arrowLayout, forceArrowLayout } from "./arrows";
import {
  type ColorRange,
  colorRange,
  colorTicks,
  LOG_DECADES,
  NO_DATA_COLORS,
  REDUCED_ACCURACY_COLOR,
  viridisCss,
} from "./colormaps";
import { lineColorRange, lineCounts } from "./fieldlines";
import {
  classCounts,
  MAP_CLASS_COLORS,
  MAP_CLASS_LABELS,
  MAP_CLASSES,
  MAP_QUANTITY_LABELS,
  type MapQuantity,
  mapGridShape,
  mapRange,
  mapValues,
} from "./holdmap";

const rgb = (c: readonly number[]) => `rgb(${c.join(",")})`;
const BAR_GRADIENT = viridisCss();
const HATCH = `repeating-linear-gradient(45deg, ${rgb(NO_DATA_COLORS[0])} 0 3px, ${rgb(NO_DATA_COLORS[1])} 3px 6px)`;

/** Ticks are 1-2-5 values, so one significant figure states them exactly. */
function tickLabel(value: number): string {
  const magnitude = Math.abs(value);
  if (magnitude !== 0 && (magnitude < 1e-3 || magnitude >= 1e6)) return formatSignificant(value, 2);
  return trimNumber(value, 6);
}

/** Whose field a view shows: one coil, or how many of the scene's coils are summed. */
function sourceText(scene: Scene, source: string, active: readonly string[]): string {
  const coil = source === "combined" ? undefined : findCoil(scene, source);
  if (coil) return `${coil.name || coil.id} only`;
  return `${active.length} of ${scene.coils.length} coil${scene.coils.length === 1 ? "" : "s"}, combined`;
}

function cachedNote(compute: { basis_misses: number }, active: readonly string[]): string {
  return compute.basis_misses === 0 && active.length > 0 ? " (cached basis)" : "";
}

const SAME = (v: number) => v;

/**
 * The colour bar for `range`. `toDisplay` and `fromDisplay` convert between
 * the unit of the range and the unit it is labelled in.
 */
function ScaleBar({ range, toDisplay = SAME, fromDisplay = SAME, testId }: {
  range: ColorRange;
  toDisplay?: (v: number) => number;
  fromDisplay?: (v: number) => number;
  testId: string;
}) {
  const ticks = colorTicks(range, toDisplay, fromDisplay);
  return (
    <div className="colorbar">
      <div className="colorbar-bar" style={{ background: BAR_GRADIENT }} />
      <div className="colorbar-ticks">
        <span className="tick end" style={{ bottom: "100%" }} data-testid={`${testId}-max`}>
          {formatSignificant(toDisplay(range.max), 3)}
        </span>
        {ticks
          .filter((tick) => tick.t > 0.09 && tick.t < 0.91)
          .map((tick) => (
            <span key={tick.value} className="tick" style={{ bottom: `${tick.t * 100}%` }}>
              {tickLabel(toDisplay(tick.value))}
            </span>
          ))}
        <span className="tick end" style={{ bottom: "0%" }} data-testid={`${testId}-min`}>
          {range.clampedBelow ? "≤ " : ""}
          {formatSignificant(toDisplay(range.min), 3)}
        </span>
      </div>
    </div>
  );
}

/** The colour bar for |B| on `range`, labelled in the display unit. */
function ColorBar({ range, unit, testId }: { range: ColorRange; unit: FieldUnit; testId: string }) {
  return (
    <ScaleBar
      range={range}
      toDisplay={(v) => fieldFromSI(v, unit)}
      fromDisplay={(v) => fieldToSI(v, unit)}
      testId={testId}
    />
  );
}

const OVER_LIMIT_HATCH =
  "repeating-linear-gradient(45deg, rgb(20,60,70) 0 3px, rgb(49,104,142) 3px 7px)";
const JUMP_MARK = "radial-gradient(circle, #fff 0 2.5px, #000 2.5px 4.5px, transparent 4.5px)";

/**
 * Key of a map of the hold: what a cell is, the scale of the quantity shown,
 * how many positions are held, and what the hatching and the dots mean.
 */
function HoldMapLegend({ quantity }: { quantity: MapQuantity }) {
  const map = useApp((s) => s.results.holdMap);
  const view = useApp((s) => s.view.slice);
  const fieldUnit = useApp((s) => s.units.field);

  const data = map.data;
  const values = useMemo(() => (data ? mapValues(data, quantity) : null), [data, quantity]);
  const range = useMemo(() => (values ? mapRange(values, view.scale) : null), [values, view.scale]);
  const counts = useMemo(() => (data ? classCounts(data) : null), [data]);

  const unit = {
    held: "",
    peak_current: "A",
    power: "W",
    temperature: "K",
    time_constant: "ms",
    reserve: "× weight",
    field: fieldUnit,
  }[quantity];
  const title = `${MAP_QUANTITY_LABELS[quantity]}${unit ? ` [${unit}]` : ""}`;

  if (!data || !counts) {
    return (
      <div className="legend-block" data-testid="legend-map">
        <div className="legend-title">{title}</div>
        <p className={map.status === "error" ? "badge error" : "hint"} data-testid="legend-map-state">
          {map.status === "error" ? `No map shown: ${map.error}` : "Solving the hold at every position…"}
        </p>
      </div>
    );
  }

  const card = data.header.scorecard;
  const [rows, columns] = mapGridShape(data);
  const asField = quantity === "field";
  const nJump = card.n_jump_positions;

  return (
    <div className="legend-block" data-testid="legend-map" aria-busy={map.status === "loading"}>
      <div className="legend-title">
        {title}
        {values ? ` · ${view.scale === "log" ? "log scale" : "linear scale"}` : ""}
      </div>
      <div className="legend-source">Each cell: the hold with the ball&apos;s centre at its middle.</div>
      <div className="legend-source" data-testid="legend-map-held">
        {card.n_feasible} of {card.n_positions} positions held within {trimNumber(data.header.limits.max_current_A, 3)} A
      </div>

      {values &&
        (range ? (
          <ScaleBar
            range={range}
            toDisplay={asField ? (v) => fieldFromSI(v, fieldUnit) : undefined}
            fromDisplay={asField ? (v) => fieldToSI(v, fieldUnit) : undefined}
            testId="legend-map"
          />
        ) : (
          <p className="badge info" data-testid="legend-map-state">
            No position has a value.
          </p>
        ))}
      {range?.clampedBelow && (
        <p className="hint">Log scale shows {LOG_DECADES} decades; smaller values are drawn in the lowest colour.</p>
      )}

      <div className="legend-keys">
        {values === null
          ? MAP_CLASSES.filter((kind) => counts[kind] > 0 && kind !== "touches_winding").map((kind) => (
              <div key={kind} data-testid={`legend-map-class-${kind}`}>
                <span className="swatch" style={{ background: rgb(MAP_CLASS_COLORS[kind]) }} /> {MAP_CLASS_LABELS[kind]} (
                {counts[kind]})
              </div>
            ))
          : null}
        {values !== null && counts.over_current > 0 && (
          <div data-testid="legend-map-over">
            <span className="swatch" style={{ background: OVER_LIMIT_HATCH }} /> not held: balance only above the limit (
            {counts.over_current})
          </div>
        )}
        {values !== null && counts.no_balance > 0 && (
          <div data-testid="legend-map-no-balance">
            <span className="swatch" style={{ background: rgb(MAP_CLASS_COLORS.no_balance) }} /> no balance (
            {counts.no_balance})
          </div>
        )}
        {counts.touches_winding > 0 && (
          <div data-testid="legend-map-touching">
            <span className="swatch" style={{ background: HATCH }} /> ball would touch a winding ({counts.touches_winding})
          </div>
        )}
        {nJump > 0 && (
          <div data-testid="legend-map-jumps">
            <span className="swatch" style={{ background: JUMP_MARK }} /> the hold changes abruptly toward a neighbour (
            {nJump})
          </div>
        )}
        {view.showFlags && card.n_reduced_accuracy > 0 && (
          <div>
            <span className="swatch" style={{ background: rgb(REDUCED_ACCURACY_COLOR) }} /> reduced accuracy (near copper)
          </div>
        )}
      </div>
      {quantity === "temperature" && (
        <p className="hint" data-testid="legend-map-temperature">
          Above ambient, of the hottest coil if the hold is kept up. The heat limit is +
          {trimNumber(data.header.heat.max_rise_K, 1)} K: {card.n_over_temperature} of {card.n_feasible} held positions
          are above it.
        </p>
      )}
      {quantity === "reserve" && (
        <p className="hint">On {card.reserve_count} directions, the ball free to turn: the best found, held positions only.</p>
      )}
      <div className="legend-meta" data-testid="legend-map-meta">
        {columns} × {rows} positions · {formatSignificant(data.header.compute.elapsed_ms / 1000, 2)} s
        {map.status === "loading" ? " · recomputing…" : ""}
      </div>
    </div>
  );
}

/** Colour scale of the field slice: what the colours mean, in which unit, on which scale. */
function SliceLegend({ scene }: { scene: Scene }) {
  const slice = useApp((s) => s.results.slice);
  const view = useApp((s) => s.view.slice);
  const unit = useApp((s) => s.units.field);

  const data = slice.data;
  if (!data) {
    return (
      <div className="legend-block">
        <div className="legend-title">|B| [{unit}]</div>
        <p className={slice.status === "error" ? "badge error" : "hint"} data-testid="legend-state">
          {slice.status === "error" ? `No field shown: ${slice.error}` : "Computing…"}
        </p>
      </div>
    );
  }

  const { stats, active_coil_ids: active, shape } = data.header;
  const range = colorRange(stats.B_mag_min_T, stats.B_mag_max_T, view.scale);

  return (
    <div className="legend-block" aria-busy={slice.status === "loading"}>
      <div className="legend-title">
        |B| [{unit}] · {view.scale === "log" ? "log scale" : "linear scale"}
      </div>
      <div className="legend-source" data-testid="legend-source">
        {sourceText(scene, view.source, active)}
      </div>

      {active.length === 0 ? (
        <p className="badge info" data-testid="legend-state">
          No active sources: the field is zero everywhere.
        </p>
      ) : range === null ? (
        <p className="badge info" data-testid="legend-state">
          The field is zero on this slice.
        </p>
      ) : (
        <ColorBar range={range} unit={unit} testId="legend" />
      )}
      {range?.clampedBelow && (
        <p className="hint">Log scale shows {LOG_DECADES} decades; weaker field is drawn in the lowest colour.</p>
      )}

      <div className="legend-keys">
        {stats.n_inside_winding > 0 && (
          <div>
            <span className="swatch" style={{ background: HATCH }} /> no data (inside winding)
          </div>
        )}
        {view.showFlags && stats.n_reduced_accuracy > 0 && (
          <div>
            <span className="swatch" style={{ background: rgb(REDUCED_ACCURACY_COLOR) }} /> reduced accuracy (near copper)
          </div>
        )}
      </div>
      <div className="legend-meta" data-testid="legend-meta">
        {shape[1]} × {shape[0]} samples · {formatSignificant(data.header.compute.elapsed_ms, 2)} ms
        {cachedNote(data.header.compute, active)}
      </div>
    </div>
  );
}

/**
 * What the arrows mean: which field strength the longest and the shortest
 * arrow stand for, and where and why samples have no arrow.
 */
function ArrowLegend({ scene, showSource }: { scene: Scene; showSource: boolean }) {
  const arrows = useApp((s) => s.results.arrows);
  const scale = useApp((s) => s.view.arrows.scale);
  const source = useApp((s) => s.view.slice.source);
  const unit = useApp((s) => s.units.field);

  const data = arrows.data;
  const layout = useMemo(() => (data ? arrowLayout(data, scale) : null), [data, scale]);

  if (!data || !layout) {
    return (
      <div className="legend-block" data-testid="legend-arrows">
        <div className="legend-title">B arrows [{unit}]</div>
        <p className={arrows.status === "error" ? "badge error" : "hint"} data-testid="legend-arrows-state">
          {arrows.status === "error" ? `No arrows shown: ${arrows.error}` : "Computing…"}
        </p>
      </div>
    );
  }

  const { range, glyphs } = layout;
  const { active_coil_ids: active, shape, compute } = data.header;
  const samples = (n: number) => `${n} sample${n === 1 ? "" : "s"}`;

  return (
    <div className="legend-block" data-testid="legend-arrows" aria-busy={arrows.status === "loading"}>
      <div className="legend-title">
        B arrows [{unit}] · {scale === "log" ? "log length" : "linear length"}
      </div>
      {showSource && (
        <div className="legend-source" data-testid="legend-arrows-source">
          {sourceText(scene, source, active)}
        </div>
      )}

      {active.length === 0 ? (
        <p className="badge info" data-testid="legend-arrows-state">
          No active sources: the field is zero everywhere.
        </p>
      ) : range === null ? (
        <p className="badge info" data-testid="legend-arrows-state">
          The field is zero at every sample.
        </p>
      ) : (
        <dl className="arrow-scale" data-testid="legend-arrows-scale">
          <dt>Longest</dt>
          <dd data-testid="legend-arrows-max">{formatSignificant(fieldFromSI(range.max, unit), 3)}</dd>
          <dt>Shortest</dt>
          <dd data-testid="legend-arrows-min">
            {scale === "linear"
              ? "0 (length ∝ |B|)"
              : `${range.clampedBelow ? "≤ " : ""}${formatSignificant(fieldFromSI(range.min, unit), 3)}`}
          </dd>
        </dl>
      )}
      {scale === "log" && range?.clampedBelow && (
        <p className="hint">Log length spans {LOG_DECADES} decades; weaker field is drawn at the shortest length.</p>
      )}

      <div className="legend-keys">
        {glyphs.nFlagged > 0 && (
          <div>
            <span className="swatch" style={{ background: rgb(REDUCED_ACCURACY_COLOR) }} /> reduced accuracy (near copper)
          </div>
        )}
        {glyphs.nInsideWinding > 0 && (
          <div data-testid="legend-arrows-inside">no arrow inside a winding ({samples(glyphs.nInsideWinding)})</div>
        )}
        {glyphs.nNull > 0 && active.length > 0 && range !== null && (
          <div data-testid="legend-arrows-null">no arrow where the field is zero ({samples(glyphs.nNull)})</div>
        )}
        {glyphs.nOutside > 0 && (
          <div data-testid="legend-arrows-outside">no arrow outside the spherical workspace ({samples(glyphs.nOutside)})</div>
        )}
      </div>
      <div className="legend-meta" data-testid="legend-arrows-meta">
        {glyphs.count} arrow{glyphs.count === 1 ? "" : "s"} · {[...shape].reverse().join(" × ")} samples ·{" "}
        {formatSignificant(compute.elapsed_ms, 2)} ms
        {cachedNote(compute, active)}
      </div>
    </div>
  );
}

/**
 * What the force arrows mean: each is the force on the ball with its centre
 * at that sample; which force the longest and the shortest arrow stand for,
 * in millinewtons and in multiples of the ball's weight; and where and why
 * samples have no arrow.
 */
function ForceArrowLegend({ scene, showSource }: { scene: Scene; showSource: boolean }) {
  const arrows = useApp((s) => s.results.forceArrows);
  const scale = useApp((s) => s.view.arrows.scale);
  const quantity = useApp((s) => s.view.arrows.quantity);
  const source = useApp((s) => s.view.slice.source);

  const data = arrows.data;
  const layout = useMemo(() => (data ? forceArrowLayout(data, scale) : null), [data, scale]);
  const title = quantity === "net_force" ? "Net force on the ball" : "Magnetic force on the ball";

  if (!data || !layout) {
    return (
      <div className="legend-block" data-testid="legend-force">
        <div className="legend-title">{title} [mN]</div>
        <p className={arrows.status === "error" ? "badge error" : "hint"} data-testid="legend-force-state">
          {!scene.target
            ? "Add a ball to the scene to see the force on it."
            : arrows.status === "error"
              ? `No arrows shown: ${arrows.error}`
              : "Computing…"}
        </p>
      </div>
    );
  }

  const { range, glyphs, nUndefined, nZero } = layout;
  const { active_coil_ids: active, shape, compute, target } = data.header;
  const samples = (n: number) => `${n} sample${n === 1 ? "" : "s"}`;
  const weight = target.weight_mag_N;
  const withWeights = (newtons: number) =>
    `${formatSignificant(newtons * 1000, 3)} (${formatSignificant(newtons / weight, 3)} × weight)`;

  return (
    <div className="legend-block" data-testid="legend-force" aria-busy={arrows.status === "loading"}>
      <div className="legend-title">
        {title} [mN] · {scale === "log" ? "log length" : "linear length"}
      </div>
      <div className="legend-source">Each arrow: the force on the ball if its centre were there.</div>
      {showSource && (
        <div className="legend-source" data-testid="legend-force-source">
          {sourceText(scene, source, active)}
        </div>
      )}

      {range === null ? (
        <p className="badge info" data-testid="legend-force-state">
          {glyphs.nInsideWinding + nUndefined + glyphs.nOutside === data.mask.length
            ? "No sample has a force value."
            : "The force is zero at every sample."}
        </p>
      ) : (
        <dl className="arrow-scale" data-testid="legend-force-scale">
          <dt>Longest</dt>
          <dd data-testid="legend-force-max">{withWeights(range.max)}</dd>
          <dt>Shortest</dt>
          <dd data-testid="legend-force-min">
            {scale === "linear" ? "0 (length ∝ |F|)" : `${range.clampedBelow ? "≤ " : ""}${withWeights(range.min)}`}
          </dd>
        </dl>
      )}
      {active.length === 0 && quantity === "net_force" && (
        <p className="badge info" data-testid="legend-force-no-sources">
          No active sources: only the weight acts.
        </p>
      )}
      {scale === "log" && range?.clampedBelow && (
        <p className="hint">Log length spans {LOG_DECADES} decades; a weaker force is drawn at the shortest length.</p>
      )}

      <div className="legend-keys">
        {glyphs.nFlagged > 0 && (
          <div>
            <span className="swatch" style={{ background: rgb(REDUCED_ACCURACY_COLOR) }} /> reduced accuracy (near copper)
          </div>
        )}
        {glyphs.nInsideWinding > 0 && (
          <div data-testid="legend-force-touching">
            no arrow where the ball would touch a winding ({samples(glyphs.nInsideWinding)})
          </div>
        )}
        {nUndefined > 0 && (
          <div data-testid="legend-force-undefined">
            no arrow at a field null, where a free ball has no direction ({samples(nUndefined)})
          </div>
        )}
        {nZero > 0 && range !== null && (
          <div data-testid="legend-force-zero">no arrow where the force is zero ({samples(nZero)})</div>
        )}
        {glyphs.nOutside > 0 && (
          <div data-testid="legend-force-outside">no arrow outside the spherical workspace ({samples(glyphs.nOutside)})</div>
        )}
      </div>
      <div className="legend-meta" data-testid="legend-force-meta">
        {glyphs.count} arrow{glyphs.count === 1 ? "" : "s"} · {[...shape].reverse().join(" × ")} samples ·{" "}
        {formatSignificant(compute.elapsed_ms, 2)} ms
        {cachedNote(compute, active)}
      </div>
    </div>
  );
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/**
 * What the field lines show: what their colour means, where and why lines
 * end, which start points gave no line, and how the lines were computed.
 */
function LineLegend({ scene, showSource }: { scene: Scene; showSource: boolean }) {
  const lines = useApp((s) => s.results.lines);
  const coloring = useApp((s) => s.view.lines.color);
  const sliceView = useApp((s) => s.view.slice);
  const sliceHeader = useApp((s) => s.results.slice.data?.header ?? null);
  const fieldUnit = useApp((s) => s.units.field);
  const lengthUnit = useApp((s) => s.units.length);

  const data = lines.data;
  if (!data) {
    return (
      <div className="legend-block" data-testid="legend-lines">
        <div className="legend-title">Field lines</div>
        <p className={lines.status === "error" ? "badge error" : "hint"} data-testid="legend-lines-state">
          {lines.status === "error" ? `No lines shown: ${lines.error}` : "Computing…"}
        </p>
      </div>
    );
  }

  const header = data.header;
  const { active_coil_ids: active, compute } = header;
  const counts = lineCounts(header);
  const { range, shared } = lineColorRange(header, sliceView.visible ? sliceHeader : null, sliceView.scale);
  const colored = coloring === "magnitude" && range !== null;
  const { ends, skippedSeeds } = counts;

  return (
    <div className="legend-block" data-testid="legend-lines" aria-busy={lines.status === "loading"}>
      <div className="legend-title">
        Field lines{colored ? ` · colour |B| [${fieldUnit}]` : ""}
      </div>
      {showSource && (
        <div className="legend-source" data-testid="legend-lines-source">
          {sourceText(scene, sliceView.source, active)}
        </div>
      )}

      {active.length === 0 ? (
        <p className="badge info" data-testid="legend-lines-state">
          No active sources: there is no field to follow.
        </p>
      ) : counts.lines === 0 ? (
        <p className="badge info" data-testid="legend-lines-state">
          No start point gave a line.
        </p>
      ) : colored && shared ? (
        <p className="hint" data-testid="legend-lines-scale">
          Same colour scale as the heatmap.
        </p>
      ) : colored && range ? (
        <>
          <div className="legend-source">{range.scale === "log" ? "log scale" : "linear scale"}</div>
          <ColorBar range={range} unit={fieldUnit} testId="legend-lines" />
          {range.clampedBelow && (
            <p className="hint">Log scale shows {LOG_DECADES} decades; weaker field is drawn in the lowest colour.</p>
          )}
        </>
      ) : null}

      <div className="legend-keys">
        {header.stats.n_reduced_accuracy > 0 && (
          <div>
            <span className="swatch" style={{ background: rgb(REDUCED_ACCURACY_COLOR) }} /> reduced accuracy (near copper)
          </div>
        )}
        {counts.closedLoops > 0 && <div data-testid="legend-lines-closed">{plural(counts.closedLoops, "closed loop")}</div>}
        {ends.winding > 0 && (
          <div data-testid="legend-lines-winding">{plural(ends.winding, "end")} on a winding: not followed into copper</div>
        )}
        {ends.field_null > 0 && <div data-testid="legend-lines-null">{plural(ends.field_null, "end")} at a field null</div>}
        {ends.length_limit > 0 && (
          <div data-testid="legend-lines-limit">
            {plural(ends.length_limit, "end")} cut off after {formatLength(header.max_length_m, lengthUnit)} {lengthUnit}
          </div>
        )}
        {skippedSeeds.inside_winding > 0 && (
          <div data-testid="legend-lines-inside">
            no line from inside a winding ({plural(skippedSeeds.inside_winding, "start point")})
          </div>
        )}
        {skippedSeeds.no_field > 0 && active.length > 0 && (
          <div data-testid="legend-lines-nofield">
            no line where the field is zero ({plural(skippedSeeds.no_field, "start point")})
          </div>
        )}
        {skippedSeeds.outside_bounds > 0 && (
          <div data-testid="legend-lines-outside">
            no line from outside the traced region ({plural(skippedSeeds.outside_bounds, "start point")})
          </div>
        )}
      </div>
      <div className="legend-meta" data-testid="legend-lines-meta">
        {plural(counts.lines, "line")} · {header.n_vertices} points · {formatSignificant(compute.elapsed_ms, 2)} ms
        {compute.table_misses === 0 && compute.table_hits > 0 ? " (cached table)" : ""}
      </div>
      {counts.lines > 0 && (
        <p className="hint" data-testid="legend-lines-accuracy">
          Traced on a field table good to {trimNumber(header.accuracy_target * 100, 3)} %. Probe for values.
        </p>
      )}
    </div>
  );
}

/** Key of the dots that mark the positions a layout was scored on. */
function ScoreLegend() {
  const data = useApp((s) => s.results.score.data);
  const counts = useMemo(() => (data ? classCounts(data) : null), [data]);
  if (!data || !counts) return null;
  return (
    <div className="legend-block" data-testid="legend-score">
      <div className="legend-title">Scored positions</div>
      <div className="legend-source">Each dot: the hold with the ball&apos;s centre there. Click one to put the ball there.</div>
      <div className="legend-keys">
        {MAP_CLASSES.filter((kind) => counts[kind] > 0).map((kind) => (
          <div key={kind} data-testid={`legend-score-${kind}`}>
            <span className="swatch dot" style={{ background: rgb(MAP_CLASS_COLORS[kind]) }} /> {MAP_CLASS_LABELS[kind]} (
            {counts[kind]})
          </div>
        ))}
      </div>
    </div>
  );
}

/** Legends of the field views that are switched on. */
export function Legend() {
  const scene = useApp((s) => s.scene);
  const showSlice = useApp((s) => s.view.slice.visible);
  const sliceQuantity = useApp((s) => s.view.slice.quantity);
  const showArrows = useApp((s) => s.view.arrows.visible);
  const showLines = useApp((s) => s.view.lines.visible);
  const arrowQuantity = useApp((s) => s.view.arrows.quantity);
  const showScore = useApp((s) => s.score.active && s.score.showPositions && s.results.score.data !== null);
  if (!scene || (!showSlice && !showArrows && !showLines && !showScore)) return null;
  const showField = showSlice && sliceQuantity === "B";

  return (
    <div className="legend" data-testid="legend">
      {showSlice && (sliceQuantity === "B" ? <SliceLegend scene={scene} /> : <HoldMapLegend quantity={sliceQuantity} />)}
      {showArrows &&
        (arrowQuantity === "field" ? (
          <ArrowLegend scene={scene} showSource={!showField} />
        ) : (
          <ForceArrowLegend scene={scene} showSource={!showField} />
        ))}
      {showLines && <LineLegend scene={scene} showSource={!showField && !showArrows} />}
      {showScore && <ScoreLegend />}
    </div>
  );
}
