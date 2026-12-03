import type { HeatModel, HoldCoil, HoldResponse, HoldStatus, Scene, Vec3 } from "../api/types";
import { nudgedPosition, unitVector } from "../state/scene";
import { useApp } from "../state/store";
import { LengthInput, PositionInput, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import {
  fieldFromSI,
  fieldToSI,
  formatCurrent,
  formatField,
  formatLength,
  formatPower,
  formatSignificant,
  formatWeights,
  trimNumber,
} from "../units/units";

const AXES = ["X", "Y", "Z"] as const;

const DIRECTION_PRESETS: { label: string; axis: Vec3 }[] = [
  { label: "+X", axis: [1, 0, 0] },
  { label: "−X", axis: [-1, 0, 0] },
  { label: "+Y", axis: [0, 1, 0] },
  { label: "−Y", axis: [0, -1, 0] },
  { label: "+Z", axis: [0, 0, 1] },
  { label: "−Z", axis: [0, 0, -1] },
];

const STATUS_BADGE: Record<HoldStatus, "ok" | "warn" | "error"> = {
  feasible: "ok",
  over_current: "warn",
  no_balance: "error",
  touches_winding: "error",
};

/** A unit vector as "(0, 0.707, -0.707)". */
export function formatDirection(direction: readonly number[]): string {
  return `(${direction.map((v) => trimNumber(v, 3)).join(", ")})`;
}

/** A direction along axes or diagonals by the signs of its components: "+X", "−X+Z". */
export function directionName(direction: readonly number[]): string {
  const size = Math.max(...direction.map(Math.abs));
  return direction
    .map((v, k) => (Math.abs(v) > 1e-6 * size ? `${v > 0 ? "+" : "−"}${AXES[k]}` : ""))
    .join("");
}

/** One sentence that says what the solve found. */
export function holdSummary(hold: HoldResponse): string {
  const limit = `${trimNumber(hold.limits.max_current_A, 3)} A`;
  switch (hold.status) {
    case "feasible":
      return hold.limit_active
        ? `Holds within ${limit}, with at least one coil at the limit.`
        : `Holds within ${limit}.`;
    case "over_current": {
      const peak = hold.max_current_A === null ? "—" : formatCurrent(hold.max_current_A);
      const least = hold.least_peak_current_A === null ? null : formatCurrent(hold.least_peak_current_A);
      return (
        `Not feasible at ${limit}: the least-power hold needs ${peak} A` +
        (least ? `, and no hold was found below ${least} A.` : ".")
      );
    }
    case "no_balance":
      return "No currents balance the ball here with the field floor kept.";
    case "touches_winding":
      return "The ball would touch a winding here: no hold.";
  }
}

/** The temperature a coil settles at if the hold is kept up: "58.3", or "∞" if it has none. */
export function coilTemperature(coil: Pick<HoldCoil, "temperature_rise_K" | "over_temperature">, heat: HeatModel): string {
  if (coil.temperature_rise_K === null) return coil.over_temperature ? "∞" : "—";
  return (heat.ambient_C + coil.temperature_rise_K).toFixed(1);
}

function CoilTable({ scene, hold, busy }: { scene: Scene; hold: HoldResponse; busy: boolean }) {
  const names = new Map(scene.coils.map((c) => [c.id, c.name || c.id]));
  return (
    <table className="readout" data-testid="hold-coils" aria-busy={busy}>
      <thead>
        <tr>
          <th>Coil</th>
          <th>I [A]</th>
          <th>U [V]</th>
          <th>P [W]</th>
          <th title="The temperature the winding settles at if the hold is kept up">T [°C]</th>
        </tr>
      </thead>
      <tbody>
        {hold.coils.map((coil) => (
          <tr key={coil.coil_id} className={coil.used ? (coil.over_limit ? "over" : "") : "muted"}>
            <th title={coil.used ? undefined : "Disabled: left out of the solve"}>{names.get(coil.coil_id) ?? coil.coil_id}</th>
            <td data-testid={`hold-current-${coil.coil_id}`}>
              {coil.current_A === null ? "—" : formatCurrent(coil.current_A)}
              {coil.over_limit ? " ▲" : ""}
            </td>
            <td>{coil.voltage_V === null ? "—" : formatSignificant(coil.voltage_V, 3)}</td>
            <td data-testid={`hold-power-${coil.coil_id}`}>{coil.power_W === null ? "—" : formatPower(coil.power_W)}</td>
            <td
              data-testid={`hold-temperature-${coil.coil_id}`}
              className={coil.over_temperature ? "over" : ""}
              title={coil.over_temperature ? "Above the heat limit" : undefined}
            >
              {coilTemperature(coil, hold.heat)}
              {coil.over_temperature ? " ▲" : ""}
            </td>
          </tr>
        ))}
        <tr className="total">
          <th>Total</th>
          <td />
          <td />
          <td data-testid="hold-total-power">{hold.total_power_W === null ? "—" : formatPower(hold.total_power_W)}</td>
          <td />
        </tr>
      </tbody>
    </table>
  );
}

function Feasibility({ hold }: { hold: HoldResponse }) {
  const fieldUnit = useApp((s) => s.units.field);
  const { limits } = hold;
  const peakOver = hold.max_current_A !== null && hold.max_current_A > limits.max_current_A * (1 + 1e-9);
  return (
    <dl className="derived">
      <dt>Peak current</dt>
      <dd data-testid="hold-peak-current" className={peakOver ? "over" : ""}>
        {hold.max_current_A === null ? "—" : formatCurrent(hold.max_current_A)} A of {trimNumber(limits.max_current_A, 3)}{" "}
        A
      </dd>
      {hold.status === "over_current" && hold.least_peak_current_A !== null && (
        <>
          <dt title="The smallest peak current found that balances the ball, whatever the power">Least peak found</dt>
          <dd data-testid="hold-least-peak" className="over">
            {formatCurrent(hold.least_peak_current_A)} A
          </dd>
        </>
      )}
      <dt title="The steady temperature of the hottest coil if this hold is kept up, and its rise above ambient against the heat limit">
        Hottest coil
      </dt>
      <dd data-testid="hold-hottest" className={hold.over_temperature ? "over" : ""}>
        {hold.max_temperature_rise_K === null
          ? hold.over_temperature
            ? "no steady temperature"
            : "—"
          : `${(hold.heat.ambient_C + hold.max_temperature_rise_K).toFixed(1)} °C: +${hold.max_temperature_rise_K.toFixed(1)} K of +${trimNumber(hold.heat.max_rise_K, 1)} K`}
      </dd>
      <dt>|B| at the ball</dt>
      <dd data-testid="hold-field">
        {hold.B_mag_T === null ? "—" : formatField(hold.B_mag_T, fieldUnit)} {fieldUnit}, floor{" "}
        {formatField(limits.min_field_T, fieldUnit)}
      </dd>
      <dt>Net force</dt>
      <dd data-testid="hold-net-force">
        {hold.net_force_per_weight === null ? "—" : `${formatSignificant(hold.net_force_per_weight, 2)} × weight`}
      </dd>
    </dl>
  );
}

function Stability({ hold }: { hold: HoldResponse }) {
  const k = hold.stiffness;
  if (!k) return null;
  return (
    <>
      <h3>Stability</h3>
      <dl className="derived">
        <dt>Unstable directions</dt>
        <dd data-testid="hold-unstable-count">{k.unstable_count} of 3</dd>
        <dt>Leaves fastest along</dt>
        <dd data-testid="hold-unstable-direction">
          {k.unstable_direction ? `± ${formatDirection(k.unstable_direction)}` : "—"}
        </dd>
        <dt title="sqrt(mass / |stiffness|): the time in which a small offset grows e-fold">Time constant</dt>
        <dd data-testid="hold-time-constant">
          {k.time_constant_ms === null ? "—" : `${formatSignificant(k.time_constant_ms, 4)} ms`}
        </dd>
        <dt title="Eigenvalues of the stiffness; negative pushes the ball away">Stiffness</dt>
        <dd data-testid="hold-stiffness">{k.eigenvalues_N_per_m.map((v) => formatSignificant(v, 3)).join(", ")} N/m</dd>
      </dl>
      <p className="hint">
        With steady currents the ball leaves the hold point along the purple line in the 3D view; a controller has to
        act well within the time constant.
      </p>
    </>
  );
}

function Authority({ hold }: { hold: HoldResponse }) {
  const a = hold.authority;
  if (!a) return null;
  const weight = hold.properties.weight_mag_N;
  const perAmpere = (values: readonly number[]) =>
    values.map((v) => formatWeights(v, weight, Math.max(...values))).join(", ");
  return (
    <>
      <h3>Force per ampere</h3>
      <dl className="derived">
        <dt title="The ball follows the field as the currents change">With the ball turning</dt>
        <dd data-testid="hold-authority-turning">{perAmpere(a.turning_principal_N_per_A)}</dd>
        <dt title="The ball's moment kept as it is">Moment frozen</dt>
        <dd data-testid="hold-authority-direct">{perAmpere(a.direct_principal_N_per_A)}</dd>
      </dl>
      <p className="hint">
        In × weight per ampere, for the best, second and third direction of a small current change. A zero means no
        current change pushes the ball that way.
      </p>
    </>
  );
}

function Reserve({ hold }: { hold: HoldResponse }) {
  const r = hold.reserve;
  if (!r) return null;
  const weight = hold.properties.weight_mag_N;
  const scale = Math.max(...r.force_N, ...r.frozen_force_N);
  const weights = (v: number) => formatWeights(v, weight, scale);
  return (
    <>
      <h3>Force reserve</h3>
      <dl className="derived">
        <dt title="The smallest, over 26 directions, of the largest net force the limits allow">Reserve</dt>
        <dd data-testid="hold-reserve">
          {weights(r.reserve_N)} × weight, toward {directionName(r.reserve_direction)}
        </dd>
        <dt title="The same with the ball's moment kept as it is at the hold">Moment frozen</dt>
        <dd data-testid="hold-reserve-frozen">
          {weights(r.frozen_reserve_N)} × weight, toward {directionName(r.frozen_reserve_direction)}
        </dd>
      </dl>
      <table className="readout" data-testid="hold-reserve-table">
        <thead>
          <tr>
            <th>[× weight]</th>
            {DIRECTION_PRESETS.map((p) => (
              <th key={p.label}>{p.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>Turning</th>
            {r.force_N.slice(0, 6).map((v, k) => (
              <td key={k}>{formatSignificant(v / weight, 3)}</td>
            ))}
          </tr>
          <tr className="muted">
            <th>Frozen</th>
            {r.frozen_force_N.slice(0, 6).map((v, k) => (
              <td key={k}>{formatSignificant(v / weight, 3)}</td>
            ))}
          </tr>
        </tbody>
      </table>
      <p className="hint">
        The largest net force the current limit and the field floor allow in a direction, with the ball free to follow
        the field (or kept along its direction, if commanded). The figure with the ball turning is the best found, so
        the true value can be higher.
      </p>
    </>
  );
}

const positive = (v: number) => (v > 0 ? null : "Must be greater than zero");

/**
 * The limits a hold has to respect. One pair for the whole app: the hold
 * panel, the maps of the hold and the layout score all use them.
 */
export function LimitsEditor({ testId }: { testId: string }) {
  const limits = useApp((s) => s.hold.limits);
  const heat = useApp((s) => s.heat);
  const fieldUnit = useApp((s) => s.units.field);
  const { setHoldLimits, setHeat } = useApp.getState();
  return (
    <>
      <Row label="Current limit" unit="A">
        <NumberInput
          label="Current limit (A)"
          testId={`${testId}-max-current`}
          value={limits.max_current_A}
          format={(v) => trimNumber(v, 3)}
          step={0.5}
          validate={positive}
          onCommit={(max_current_A) => setHoldLimits({ max_current_A })}
        />
      </Row>
      <Row label="Field floor" unit={fieldUnit}>
        <NumberInput
          label={`Smallest |B| at the ball (${fieldUnit})`}
          testId={`${testId}-min-field`}
          value={Number(formatSignificant(fieldFromSI(limits.min_field_T, fieldUnit), 6))}
          format={(v) => trimNumber(v, 4)}
          step={fieldUnit === "mT" ? 0.1 : 1}
          validate={positive}
          onCommit={(v) => setHoldLimits({ min_field_T: fieldToSI(v, fieldUnit) })}
        />
      </Row>
      <Row label="Peak current" unit="A">
        <NumberInput
          label="Peak current, for a short time (A)"
          testId={`${testId}-peak-current`}
          value={limits.peak_current_A ?? limits.max_current_A}
          format={(v) => trimNumber(v, 3)}
          step={0.5}
          validate={(v) => (v >= limits.max_current_A ? null : "At least the current limit")}
          onCommit={(v) => setHoldLimits({ peak_current_A: v > limits.max_current_A ? v : null })}
        />
      </Row>
      <Row label="Heat limit" unit="K">
        <NumberInput
          label="Largest steady rise of a winding above ambient (K)"
          testId={`${testId}-max-rise`}
          value={heat.max_rise_K}
          format={(v) => trimNumber(v, 1)}
          step={5}
          validate={positive}
          onCommit={(max_rise_K) => setHeat({ max_rise_K })}
        />
      </Row>
      <details className="more">
        <summary data-testid={`${testId}-heat-more`}>Heat model</summary>
        <Row label="Ambient" unit="°C">
          <NumberInput
            label="Air temperature (°C)"
            testId={`${testId}-ambient`}
            value={heat.ambient_C}
            format={(v) => trimNumber(v, 1)}
            step={1}
            validate={(v) => (v >= -50 && v <= 150 ? null : "Between −50 and 150 °C")}
            onCommit={(ambient_C) => setHeat({ ambient_C })}
          />
        </Row>
        <Row label="Film coefficient" unit="W/m²K">
          <NumberInput
            label="Heat a square metre of winding surface loses per kelvin (W/m²K)"
            testId={`${testId}-film`}
            value={heat.film_coefficient_W_per_m2_K}
            format={(v) => trimNumber(v, 2)}
            step={1}
            validate={positive}
            onCommit={(film_coefficient_W_per_m2_K) => setHeat({ film_coefficient_W_per_m2_K })}
          />
        </Row>
        <p className="hint">
          A winding settles where its copper power leaves through its surface to still air; 12 W/m²K is an estimate for
          a bare coil without a fan, to be replaced by a measurement on a wound coil.
        </p>
      </details>
      <p className="hint">
        Each coil may carry up to the current limit in either direction without end; the force reserve is taken within
        the peak current. A hold that would take a winding above the heat limit is flagged. The field floor keeps
        enough field at the ball to set its direction.
      </p>
    </>
  );
}

/**
 * Hold mode: the currents that balance the ball where it is, whether they fit
 * the limits, how the hold fails if left alone and how much force is left.
 */
export function HoldPanel() {
  const scene = useApp((s) => s.scene);
  const mode = useApp((s) => s.hold);
  const result = useApp((s) => s.results.hold);
  const lengthUnit = useApp((s) => s.units.length);
  const target = scene?.target;
  if (!scene || !target || !mode.active) return null;

  const { updateTarget, setHoldStep, setHoldActive } = useApp.getState();
  const hold = result.data;
  const busy = result.status === "loading";
  const direction = target.moment_direction ?? null;

  const nudge = (axis: 0 | 1 | 2, sign: 1 | -1) =>
    updateTarget({ position_m: nudgedPosition(target.position_m, axis, sign * mode.step_m) });

  return (
    <section className="panel-section" aria-label="Hold" data-testid="hold-panel">
      <h2>Hold</h2>
      <p className="hint">
        The coil currents are solved for, at the least copper power, so that the net force on the ball is zero where it
        is. Move the ball to see how the hold changes.
      </p>

      <h3>Ball</h3>

      <PositionInput
        label="Position"
        testId="hold-position"
        value_m={target.position_m}
        onCommit_m={(position_m) => updateTarget({ position_m })}
      />
      <Row label="Nudge">
        <div className="segmented nudge" role="group" aria-label="Move the ball by one step">
          {AXES.flatMap((name, k) =>
            ([-1, 1] as const).map((sign) => (
              <button
                key={`${name}${sign}`}
                type="button"
                data-testid={`hold-nudge-${name.toLowerCase()}-${sign > 0 ? "plus" : "minus"}`}
                title={`Move the ball ${formatLength(mode.step_m, lengthUnit)} ${lengthUnit} along ${sign > 0 ? "+" : "−"}${name}`}
                onClick={() => nudge(k as 0 | 1 | 2, sign)}
              >
                {sign > 0 ? "+" : "−"}
                {name}
              </button>
            )),
          )}
        </div>
      </Row>
      <Row label="Step" unit={lengthUnit}>
        <LengthInput
          label="Nudge step"
          testId="hold-step"
          value_m={mode.step_m}
          validate_m={positive}
          onCommit_m={setHoldStep}
        />
      </Row>

      <Row label="Moment">
        <div className="segmented" role="group" aria-label="Orientation of the ball in the hold">
          <button
            type="button"
            className={direction === null ? "active" : ""}
            aria-pressed={direction === null}
            data-testid="hold-orientation-free"
            onClick={() => updateTarget({ moment_direction: null })}
          >
            Free
          </button>
          <button
            type="button"
            className={direction !== null ? "active" : ""}
            aria-pressed={direction !== null}
            data-testid="hold-orientation-commanded"
            onClick={() => {
              if (direction !== null) return;
              // Start from the direction the free ball has in the hold, so nothing jumps.
              const settled = hold?.moment_A_m2 ? unitVector(hold.moment_A_m2) : null;
              updateTarget({ moment_direction: settled ?? [0, 0, 1] });
            }}
          >
            Commanded
          </button>
        </div>
      </Row>
      {direction === null ? (
        <p className="hint">The ball turns to lie along the field, whatever direction the field has in the hold.</p>
      ) : (
        <>
          <div className="button-row tight" role="group" aria-label="Commanded direction">
            {DIRECTION_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                data-testid={`hold-direction-${p.label}`}
                onClick={() => updateTarget({ moment_direction: p.axis })}
              >
                {p.label}
              </button>
            ))}
          </div>
          <p className="hint" data-testid="hold-direction">
            The field at the ball is kept along {formatDirection(direction)}, so the ball points that way. Any direction
            can be entered under the ball&apos;s properties.
          </p>
        </>
      )}

      <h3>Limits</h3>
      <LimitsEditor testId="hold" />

      {result.status === "error" && (
        <p className="badge error" data-testid="hold-error">
          {result.error}
        </p>
      )}
      {hold ? (
        <>
          <p className={`badge ${STATUS_BADGE[hold.status]}`} data-testid="hold-status" data-status={hold.status}>
            {holdSummary(hold)}
          </p>
          {hold.over_temperature && (
            <p className="badge warn" data-testid="hold-over-temperature">
              Held, but not for long: kept up, this hold takes a winding above the heat limit of +
              {trimNumber(hold.heat.max_rise_K, 1)} K.
            </p>
          )}
          {hold.reduced_accuracy && (
            <p className="badge warn" data-testid="hold-reduced">
              Reduced accuracy: the ball&apos;s centre is close to the copper.
            </p>
          )}
          {hold.solved && (
            <>
              <CoilTable scene={scene} hold={hold} busy={busy} />
              <Feasibility hold={hold} />
              <Stability hold={hold} />
              <Authority hold={hold} />
              <Reserve hold={hold} />
            </>
          )}
          {!hold.solved && <p className="hint">The coil currents are left as they were.</p>}
        </>
      ) : (
        result.status !== "error" && <p className="hint">Solving…</p>
      )}

      <div className="button-row">
        <button type="button" data-testid="hold-off" onClick={() => setHoldActive(false)}>
          Leave hold mode
        </button>
      </div>
    </section>
  );
}
