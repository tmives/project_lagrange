// On-axis profile of the selected coil: engine result drawn over the
// closed-form solution, with their largest deviation stated. This is visible
// validation; both curves and the deviation are computed by the server.
import { findCoil } from "../state/scene";
import { useApp } from "../state/store";
import { fieldFromSI, formatSignificant, lengthFromSI } from "../units/units";

const W = 300;
const H = 150;
const PAD = { left: 44, right: 10, top: 10, bottom: 26 };

function path(xs: number[], ys: number[]): string {
  return xs.map((x, k) => `${k === 0 ? "M" : "L"}${x.toFixed(1)},${ys[k]!.toFixed(1)}`).join("");
}

export function AxisProfileChart() {
  const scene = useApp((s) => s.scene);
  const selection = useApp((s) => s.selection);
  const profile = useApp((s) => s.results.profile);
  const units = useApp((s) => s.units);
  const coil = scene && selection?.kind === "coil" ? findCoil(scene, selection.id) : undefined;
  if (!coil) return null;

  const data = profile.data && profile.data.coil_id === coil.id ? profile.data : null;

  let body = <p className="hint">{profile.status === "error" ? profile.error : "Computing…"}</p>;
  if (data) {
    const s = data.s_m.map((v) => lengthFromSI(v, units.length));
    const engine = data.B_axial_T.map((v) => fieldFromSI(v, units.field));
    const closed = data.B_axial_closed_form_T.map((v) => fieldFromSI(v, units.field));
    const yMin = Math.min(0, ...engine, ...closed);
    const yMax = Math.max(0, ...engine, ...closed);
    const span = yMax - yMin || 1;
    const sx = (v: number) => PAD.left + ((v - s[0]!) / (s[s.length - 1]! - s[0]!)) * (W - PAD.left - PAD.right);
    const sy = (v: number) => H - PAD.bottom - ((v - yMin) / span) * (H - PAD.top - PAD.bottom);
    const xs = s.map(sx);
    const stride = Math.max(1, Math.floor(s.length / 25));
    const passes = data.max_rel_deviation < data.accuracy_target;

    body = (
      <>
        <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="On-axis field profile">
          <line x1={PAD.left} x2={W - PAD.right} y1={sy(0)} y2={sy(0)} className="chart-axis" />
          <line x1={sx(0)} x2={sx(0)} y1={PAD.top} y2={H - PAD.bottom} className="chart-axis" />
          <path d={path(xs, closed.map(sy))} className="chart-closed" />
          {engine.map((v, k) =>
            k % stride === 0 ? <circle key={k} cx={xs[k]} cy={sy(v)} r={2} className="chart-engine" /> : null,
          )}
          <text x={PAD.left - 4} y={sy(yMax) + 4} textAnchor="end">
            {formatSignificant(yMax, 3)}
          </text>
          <text x={PAD.left - 4} y={sy(yMin) + 4} textAnchor="end">
            {formatSignificant(yMin, 3)}
          </text>
          <text x={PAD.left} y={H - 8} textAnchor="start">
            {formatSignificant(s[0]!, 3)}
          </text>
          <text x={W - PAD.right} y={H - 8} textAnchor="end">
            {formatSignificant(s[s.length - 1]!, 3)}
          </text>
          <text x={(PAD.left + W - PAD.right) / 2} y={H - 8} textAnchor="middle">
            distance along axis [{units.length}]
          </text>
          <text x={10} y={(PAD.top + H - PAD.bottom) / 2} textAnchor="middle" transform={`rotate(-90 10 ${(PAD.top + H - PAD.bottom) / 2})`}>
            B axial [{units.field}]
          </text>
        </svg>
        <div className="chart-legend">
          <span className="swatch line" /> closed form: {data.closed_form}
          <br />
          <span className="swatch dot" /> engine
        </div>
        <p className={`badge ${passes ? "ok" : "warn"}`} data-testid="profile-deviation">
          Max deviation {formatSignificant(data.max_rel_deviation, 2)} (target &lt; {formatSignificant(data.accuracy_target, 1)})
        </p>
      </>
    );
  }

  return (
    <section className="panel-section" aria-label="On-axis validation">
      <h2>On-axis check · {coil.name || coil.id}</h2>
      {body}
    </section>
  );
}
