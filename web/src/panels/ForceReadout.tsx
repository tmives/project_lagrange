import type { Scene, TargetForces, Vec3 } from "../api/types";
import { formatForce, formatTorque, formatWeights, trimNumber } from "../units/units";

function Components({ value, format, testId }: { value: Vec3; format: (v: number) => string; testId?: string }) {
  return (
    <>
      <td data-testid={testId ? `${testId}-mag` : undefined}>{format(Math.hypot(...value))}</td>
      {value.map((component, k) => (
        <td key={k} data-testid={testId ? `${testId}-${"xyz"[k]}` : undefined}>
          {format(component)}
        </td>
      ))}
    </>
  );
}

interface ForceReadoutProps {
  scene: Scene;
  forces: TargetForces;
  /** Which of the response's points to show. */
  index?: number;
  /** Largest single-coil |B| at the point [T]: the scale that tells a zero torque from rounding residue. */
  fieldScale_T: number;
  /** Show each coil's share of the magnetic force. */
  perCoil?: boolean;
  busy?: boolean;
  testId: string;
}

/**
 * Force and torque on the ball with its centre at one point, as the engine
 * computed them: magnetic force, weight and their sum in millinewtons and
 * as multiples of the weight, torque in millinewton metres.
 */
export function ForceReadout({ scene, forces, index = 0, fieldScale_T, perCoil = false, busy, testId }: ForceReadoutProps) {
  const { properties } = forces;
  const weight = properties.weight_N as Vec3;
  const weightMag = properties.weight_mag_N;
  const touches = forces.touches_winding[index] ?? false;
  const undefinedDirection = forces.orientation_undefined[index] ?? false;
  const reduced = forces.reduced_accuracy[index] ?? false;
  const magnetic = (forces.force_N[index] ?? null) as Vec3 | null;
  const net = (forces.net_force_N[index] ?? null) as Vec3 | null;
  const torque = (forces.torque_N_m[index] ?? null) as Vec3 | null;
  const moment = (forces.moment_A_m2[index] ?? null) as Vec3 | null;

  // Sizes of the terms the sums were made from: a result far below them is
  // rounding residue and is shown as 0.
  const coilScale = Math.max(
    0,
    ...Object.values(forces.per_coil_force_N).map((rows) => {
      const row = rows[index];
      return row ? Math.hypot(...row) : 0;
    }),
  );
  const forceScale = Math.max(weightMag, coilScale);
  const torqueScale = properties.moment_A_m2 * fieldScale_T;
  const force = (v: number) => formatForce(v, forceScale);
  const noValue = touches ? "no data" : undefinedDirection ? "undefined" : "—";
  const momentMag = moment ? Math.hypot(...moment) : 0;

  return (
    <>
      {touches && (
        <p className="badge error" data-testid={`${testId}-touching`}>
          The ball would touch a winding here: no value. The point-dipole force holds only with all the copper outside
          the ball.
        </p>
      )}
      {undefinedDirection && (
        <p className="badge info" data-testid={`${testId}-undefined`}>
          Field null: a ball that is free to turn has no direction here, so there is no force value. Give the ball a
          fixed direction to see the force on it.
        </p>
      )}
      {reduced && (
        <p className="badge warn" data-testid={`${testId}-reduced`}>
          Reduced accuracy: the ball&apos;s centre is close to the copper, below the 10⁻⁴ target.
        </p>
      )}

      <table className="readout" data-testid={`${testId}-table`} aria-busy={busy}>
        <thead>
          <tr>
            <th>[mN]</th>
            <th>|F|</th>
            <th>Fx</th>
            <th>Fy</th>
            <th>Fz</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>Magnetic</th>
            {magnetic ? (
              <Components value={magnetic} format={force} testId={`${testId}-magnetic`} />
            ) : (
              <td colSpan={4} data-testid={`${testId}-magnetic-mag`}>
                {noValue}
              </td>
            )}
          </tr>
          {perCoil &&
            scene.coils.length > 1 &&
            scene.coils.map((coil) => {
              const rows = forces.per_coil_force_N[coil.id];
              if (rows === undefined) return null;
              const value = (rows[index] ?? null) as Vec3 | null;
              return (
                <tr key={coil.id} className="muted">
                  <th title={coil.drive.enabled ? "This coil's share of the magnetic force" : "Disabled"}>
                    · {coil.name || coil.id}
                  </th>
                  {value ? <Components value={value} format={force} /> : <td colSpan={4}>{noValue}</td>}
                </tr>
              );
            })}
          <tr>
            <th>Weight</th>
            <Components value={weight} format={force} testId={`${testId}-weight`} />
          </tr>
          <tr className="total">
            <th>Net</th>
            {net ? (
              <Components value={net} format={force} testId={`${testId}-net`} />
            ) : (
              <td colSpan={4} data-testid={`${testId}-net-mag`}>
                {noValue}
              </td>
            )}
          </tr>
        </tbody>
        <thead>
          <tr>
            <th>[mN·m]</th>
            <th>|τ|</th>
            <th>τx</th>
            <th>τy</th>
            <th>τz</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>Torque</th>
            {torque ? (
              <Components value={torque} format={(v) => formatTorque(v, torqueScale)} testId={`${testId}-torque`} />
            ) : (
              <td colSpan={4} data-testid={`${testId}-torque-mag`}>
                {noValue}
              </td>
            )}
          </tr>
        </tbody>
      </table>

      <dl className="derived">
        <dt>Magnetic force</dt>
        <dd data-testid={`${testId}-magnetic-weights`}>
          {magnetic ? `${formatWeights(Math.hypot(...magnetic), weightMag, forceScale)} × weight` : noValue}
        </dd>
        <dt>Net force</dt>
        <dd data-testid={`${testId}-net-weights`}>
          {net ? `${formatWeights(Math.hypot(...net), weightMag, forceScale)} × weight` : noValue}
        </dd>
        <dt>North pole points along</dt>
        <dd data-testid={`${testId}-moment-direction`}>
          {moment && momentMag > 0
            ? `(${moment.map((c) => trimNumber(c / momentMag, 3)).join(", ")})${properties.orientation === "free" ? ", along B" : ", fixed"}`
            : noValue}
        </dd>
      </dl>
    </>
  );
}
