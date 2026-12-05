import type { Vec3 } from "../api/types";
import { type PlantReadout, plantReadout } from "../state/control";
import { workspaceCenter } from "../state/scene";
import { useApp } from "../state/store";
import { trimNumber } from "../units/units";
import { BallMover } from "./BallMover";
import { holdSummary, STATUS_BADGE } from "./HoldPanel";

function CoilTable({ readout, selectedId, busy }: { readout: PlantReadout; selectedId: string | null; busy: boolean }) {
  const { select } = useApp.getState();
  return (
    <table className="readout plant" data-testid="plant-coils" aria-busy={busy}>
      <thead>
        <tr>
          <th>Coil</th>
          <th title="Command current; its sign is the direction it flows in">I [A]</th>
          <th title="Voltage across the winding at the temperature it settles at">U [V]</th>
          <th title="Power in the winding at the temperature it settles at">P [W]</th>
        </tr>
      </thead>
      <tbody>
        {readout.rows.map((row) => (
          <tr
            key={row.id}
            className={[row.driven ? "" : "muted", row.overLimit ? "over" : "", row.id === selectedId ? "selected" : ""]
              .filter(Boolean)
              .join(" ")}
            onClick={() => select({ kind: "coil", id: row.id })}
          >
            <th title={row.driven ? undefined : "Disabled: it carries no current"}>
              {row.name}
              <span
                className={`meter ${row.overLimit ? "over" : ""}`}
                role="meter"
                aria-label={`${row.name}: share of the current limit`}
                aria-valuemin={0}
                aria-valuemax={1}
                aria-valuenow={row.load ?? 0}
              >
                <span style={{ width: `${(row.load ?? 0) * 100}%` }} />
              </span>
            </th>
            <td data-testid={`plant-current-${row.id}`}>
              {row.current}
              {row.overLimit ? " ▲" : ""}
            </td>
            <td data-testid={`plant-voltage-${row.id}`}>{row.voltage}</td>
            <td
              data-testid={`plant-power-${row.id}`}
              className={row.overTemperature ? "over" : ""}
              title={row.overTemperature ? "Kept up, this takes the winding above the heat limit" : undefined}
            >
              {row.power}
              {row.overTemperature ? " ▲" : ""}
            </td>
          </tr>
        ))}
        <tr className="total">
          <th title="The current is the sum of the magnitudes of the coil currents">System</th>
          <td data-testid="plant-total-current">{readout.totalCurrent}</td>
          <td />
          <td data-testid="plant-total-power">{readout.totalPower}</td>
        </tr>
      </tbody>
    </table>
  );
}

function System({ readout }: { readout: PlantReadout }) {
  return (
    <dl className="derived">
      <dt title="The sum of the magnitudes of the coil currents: what linear drivers draw from the supply together">
        Total current
      </dt>
      <dd data-testid="plant-system-current">{readout.totalCurrent} A</dd>
      <dt title="The power in all windings, each at the temperature it settles at; beside it the same at 20 °C">
        Total power
      </dt>
      <dd data-testid="plant-system-power">
        {readout.totalPower} W ({readout.totalPower20} W at 20 °C)
      </dd>
      <dt>Largest coil current</dt>
      <dd data-testid="plant-peak-current" className={readout.peakOver ? "over" : ""}>
        {readout.peakCurrent}
      </dd>
      <dt title="The largest magnitude of the voltage across a coil: what the steady state asks of the drivers">
        Largest coil voltage
      </dt>
      <dd data-testid="plant-largest-voltage">{readout.largestVoltage} V</dd>
      <dt title="The steady temperature of the hottest coil if this position is kept, and its rise above ambient against the heat limit">
        Hottest coil
      </dt>
      <dd data-testid="plant-hottest">{readout.hottest}</dd>
    </dl>
  );
}

/**
 * The Control view's panel: the design in operation. Where the ball is, and
 * what each coil and the set of coils draws to hold it there. It takes the
 * place of the panels that edit the design.
 */
export function PlantPanel() {
  const scene = useApp((s) => s.scene);
  const control = useApp((s) => s.control);
  const result = useApp((s) => s.results.hold);
  const selection = useApp((s) => s.selection);
  const target = scene?.target;
  if (!scene || !target || !control) return null;

  const { updateTarget, leaveControl } = useApp.getState();
  const hold = result.data;
  const busy = result.status === "loading";
  const readout = hold ? plantReadout(scene, hold) : null;
  const home = (control.design.target?.position_m ?? workspaceCenter(scene.workspace)) as Vec3;
  const atHome = home.every((v, k) => v === target.position_m[k]);

  return (
    <section className="panel-section" aria-label="Control" data-testid="plant-panel">
      <h2>Control</h2>
      <p className="hint">
        The design in operation. Put the ball somewhere, by dragging it in the 3D view or by its position here, and the
        currents that hold it there are solved for. The table says what the coils then draw.
      </p>

      <h3>Ball</h3>
      <BallMover testId="plant" />
      <div className="button-row tight">
        <button
          type="button"
          data-testid="plant-design-position"
          disabled={atHome}
          title="Put the ball back where it is in the design"
          onClick={() => updateTarget({ position_m: home })}
        >
          Back to the design&apos;s position
        </button>
      </div>

      <h3>Coils</h3>
      {result.status === "error" && (
        <p className="badge error" data-testid="plant-error">
          {result.error}
        </p>
      )}
      {hold ? (
        <>
          <p className={`badge ${STATUS_BADGE[hold.status]}`} data-testid="plant-status" data-status={hold.status}>
            {holdSummary(hold)}
          </p>
          {hold.over_temperature && (
            <p className="badge warn" data-testid="plant-over-temperature">
              Held, but not for long: kept up, this position takes a winding above the heat limit of +
              {trimNumber(hold.heat.max_rise_K, 1)} K.
            </p>
          )}
          {hold.reduced_accuracy && (
            <p className="badge warn" data-testid="plant-reduced">
              Reduced accuracy: the ball&apos;s centre is close to the copper.
            </p>
          )}
          {readout && (
            <>
              <CoilTable readout={readout} selectedId={selection?.kind === "coil" ? selection.id : null} busy={busy} />
              <System readout={readout} />
            </>
          )}
          {!hold.solved && (
            <p className="hint">Nothing holds the ball here, so there is nothing the coils draw to hold it.</p>
          )}
        </>
      ) : (
        result.status !== "error" && <p className="hint">Solving…</p>
      )}
      <p className="hint">
        Voltage and power are steady figures, in each winding at the temperature it settles at. The fields and the
        forces in the 3D view are those of the currents shown.
      </p>

      <div className="button-row">
        <button
          type="button"
          data-testid="plant-leave"
          title="Go back to editing the design. It is as it was: the ball and the currents of the Control view are dropped."
          onClick={leaveControl}
        >
          Back to the design
        </button>
      </div>
    </section>
  );
}
