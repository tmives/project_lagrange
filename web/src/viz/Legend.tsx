import { useMemo } from "react";

import type { Scene } from "../api/types";
import { findCoil } from "../state/scene";
import { useApp } from "../state/store";
import { fieldFromSI, fieldToSI, formatSignificant, trimNumber } from "../units/units";
import { arrowLayout } from "./arrows";
import { colorRange, colorTicks, LOG_DECADES, NO_DATA_COLORS, REDUCED_ACCURACY_COLOR, viridisCss } from "./colormaps";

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
  const ticks = range ? colorTicks(range, (v) => fieldFromSI(v, unit), (v) => fieldToSI(v, unit)) : [];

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
        <div className="colorbar">
          <div className="colorbar-bar" style={{ background: BAR_GRADIENT }} />
          <div className="colorbar-ticks">
            <span className="tick end" style={{ bottom: "100%" }} data-testid="legend-max">
              {formatSignificant(fieldFromSI(range.max, unit), 3)}
            </span>
            {ticks
              .filter((tick) => tick.t > 0.09 && tick.t < 0.91)
              .map((tick) => (
                <span key={tick.value} className="tick" style={{ bottom: `${tick.t * 100}%` }}>
                  {tickLabel(fieldFromSI(tick.value, unit))}
                </span>
              ))}
            <span className="tick end" style={{ bottom: "0%" }} data-testid="legend-min">
              {range.clampedBelow ? "≤ " : ""}
              {formatSignificant(fieldFromSI(range.min, unit), 3)}
            </span>
          </div>
        </div>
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
      </div>
      <div className="legend-meta" data-testid="legend-arrows-meta">
        {glyphs.count} arrow{glyphs.count === 1 ? "" : "s"} · {[...shape].reverse().join(" × ")} samples ·{" "}
        {formatSignificant(compute.elapsed_ms, 2)} ms
        {cachedNote(compute, active)}
      </div>
    </div>
  );
}

/** Legends of the field views that are switched on. */
export function Legend() {
  const scene = useApp((s) => s.scene);
  const showSlice = useApp((s) => s.view.slice.visible);
  const showArrows = useApp((s) => s.view.arrows.visible);
  if (!scene || (!showSlice && !showArrows)) return null;

  return (
    <div className="legend" data-testid="legend">
      {showSlice && <SliceLegend scene={scene} />}
      {showArrows && <ArrowLegend scene={scene} showSource={!showSlice} />}
    </div>
  );
}
