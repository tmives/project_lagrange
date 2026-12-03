import { useApp } from "../state/store";
import { formatLength } from "../units/units";
import { NET_FORCE_ARROW_CAP } from "../viewport/BallMesh";
import { ForceReadout } from "./ForceReadout";

/** The force on the scene's ball where it is: magnetic force, weight, net force and torque. */
export function BallPanel() {
  const scene = useApp((s) => s.scene);
  const ball = useApp((s) => s.results.ball);
  const lengthUnit = useApp((s) => s.units.length);
  const target = scene?.target;
  if (!scene || !target) return null;

  const data = ball.data;
  const forces = data?.target ?? null;
  const noSources = data !== null && data.active_coil_ids.length === 0;
  const fieldScale_T = data
    ? Math.max(0, ...Object.values(data.per_coil_T).map((rows) => (rows[0] ? Math.hypot(...rows[0]) : 0)))
    : 0;

  return (
    <section className="panel-section" aria-label="Force on the ball" data-testid="ball-panel">
      <h2>Force on the ball</h2>
      <p className="hint" data-testid="ball-position">
        {target.name || "Ball"} at ({target.position_m.map((v) => formatLength(v, lengthUnit)).join(", ")}) {lengthUnit}
        . The orange arrow in the 3D view is the net force, drawn in proportion to it up to {NET_FORCE_ARROW_CAP} ×
        weight.
      </p>
      {ball.status === "error" && <p className="badge error">{ball.error}</p>}
      {noSources && (
        <p className="badge info" data-testid="ball-no-sources">
          No active sources: only the weight acts on the ball.
        </p>
      )}
      {forces ? (
        <ForceReadout
          scene={scene}
          forces={forces}
          fieldScale_T={fieldScale_T}
          perCoil
          busy={ball.status === "loading"}
          testId="ball"
        />
      ) : (
        ball.status !== "error" && <p className="hint">Computing…</p>
      )}
      <p className="hint" data-testid="ball-earnshaw">
        Zero net force is a balance point, not a stable hold: with steady currents the ball moves away from it in at
        least one direction (Earnshaw&apos;s theorem).
      </p>
    </section>
  );
}
