import { findCoil } from "../state/scene";
import { useApp } from "../state/store";
import { fieldFromSI, fieldToSI, formatSignificant, trimNumber } from "../units/units";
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

/** Colour scale of the field slice: what the colours mean, in which unit, on which scale. */
export function Legend() {
  const scene = useApp((s) => s.scene);
  const slice = useApp((s) => s.results.slice);
  const view = useApp((s) => s.view.slice);
  const unit = useApp((s) => s.units.field);
  if (!scene || !view.visible) return null;

  const data = slice.data;
  if (!data) {
    return (
      <div className="legend" data-testid="legend">
        <div className="legend-title">|B| [{unit}]</div>
        <p className={slice.status === "error" ? "badge error" : "hint"} data-testid="legend-state">
          {slice.status === "error" ? `No field shown: ${slice.error}` : "Computing…"}
        </p>
      </div>
    );
  }

  const { stats, active_coil_ids: active, shape } = data.header;
  const range = colorRange(stats.B_mag_min_T, stats.B_mag_max_T, view.scale);
  const sourceCoil = view.source === "combined" ? undefined : findCoil(scene, view.source);
  const sourceText = sourceCoil
    ? `${sourceCoil.name || sourceCoil.id} only`
    : `${active.length} of ${scene.coils.length} coil${scene.coils.length === 1 ? "" : "s"}, combined`;
  const ticks = range ? colorTicks(range, (v) => fieldFromSI(v, unit), (v) => fieldToSI(v, unit)) : [];

  return (
    <div className="legend" data-testid="legend" aria-busy={slice.status === "loading"}>
      <div className="legend-title">
        |B| [{unit}] · {view.scale === "log" ? "log scale" : "linear scale"}
      </div>
      <div className="legend-source" data-testid="legend-source">
        {sourceText}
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
        {data.header.compute.basis_misses === 0 && active.length > 0 ? " (cached basis)" : ""}
      </div>
    </div>
  );
}
