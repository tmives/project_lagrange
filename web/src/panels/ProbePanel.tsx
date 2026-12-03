import type { Vec3 } from "../api/types";
import { useApp } from "../state/store";
import { PositionInput } from "../ui/fields";
import { formatField, formatGradient, gradientUnit } from "../units/units";
import { ForceReadout } from "./ForceReadout";

function Components({ value, scale_T, testId }: { value: Vec3; scale_T: number; testId?: string }) {
  const unit = useApp((s) => s.units.field);
  return (
    <>
      <td data-testid={testId ? `${testId}-mag` : undefined}>{formatField(Math.hypot(...value), unit, scale_T)}</td>
      {value.map((component, k) => (
        <td key={k} data-testid={testId ? `${testId}-${"xyz"[k]}` : undefined}>
          {formatField(component, unit, scale_T)}
        </td>
      ))}
    </>
  );
}

export function ProbePanel() {
  const scene = useApp((s) => s.scene);
  const position = useApp((s) => s.probePosition_m);
  const probe = useApp((s) => s.results.probe);
  const fieldUnit = useApp((s) => s.units.field);
  const { setProbePosition } = useApp.getState();
  if (!scene) return null;

  const data = probe.data;
  const inside = data?.inside_winding[0] ?? false;
  const reduced = data?.reduced_accuracy[0] ?? false;
  const noSources = data !== null && data.active_coil_ids.length === 0;
  const total = data?.B_T[0] ?? null;
  const gradient = data?.grad_B_T_per_m[0] ?? null;
  const forces = data?.target ?? null;
  // Largest single-coil contribution at the probe: the scale against which a
  // cancelled sum (a field null) is told apart from rounding residue.
  const scale_T = data
    ? Math.max(0, ...Object.values(data.per_coil_T).map((rows) => (rows[0] ? Math.hypot(...rows[0]) : 0)))
    : 0;

  return (
    <section className="panel-section" aria-label="Field probe">
      <h2>Field probe</h2>
      <PositionInput label="Position" testId="probe-position" value_m={position} onCommit_m={setProbePosition} />
      <p className="hint">Click the field slice to move the probe.</p>

      {probe.status === "error" && <p className="badge error">{probe.error}</p>}
      {noSources && (
        <p className="badge info" data-testid="probe-no-sources">
          No active sources: every coil is disabled, so the field is zero.
        </p>
      )}
      {inside && (
        <p className="badge error" data-testid="probe-inside">
          Inside a winding: no value. The model has no meaningful local field between conductors.
        </p>
      )}
      {reduced && (
        <p className="badge warn" data-testid="probe-reduced">
          Reduced accuracy: this point is close to the copper, below the 10⁻⁴ target.
        </p>
      )}

      <table className="readout" data-testid="probe-table" aria-busy={probe.status === "loading"}>
        <thead>
          <tr>
            <th>[{fieldUnit}]</th>
            <th>|B|</th>
            <th>Bx</th>
            <th>By</th>
            <th>Bz</th>
          </tr>
        </thead>
        <tbody>
          <tr className="total">
            <th>Total</th>
            {total ? (
              <Components value={total} scale_T={scale_T} testId="probe-total" />
            ) : (
              <td colSpan={4} data-testid="probe-total-mag">
                {inside ? "no data" : "—"}
              </td>
            )}
          </tr>
          {data &&
            scene.coils.length > 1 &&
            scene.coils.map((coil) => {
              const value = data.per_coil_T[coil.id]?.[0];
              if (value === undefined) return null;
              return (
                <tr key={coil.id} className={coil.drive.enabled ? "" : "muted"}>
                  <th title={coil.drive.enabled ? undefined : "Disabled"}>{coil.name || coil.id}</th>
                  {value === null ? <td colSpan={4}>no data</td> : <Components value={value} scale_T={scale_T} />}
                </tr>
              );
            })}
        </tbody>
      </table>

      <h3>Gradient of B</h3>
      <table className="readout" data-testid="probe-gradient" aria-busy={probe.status === "loading"}>
        <thead>
          <tr>
            <th>[{gradientUnit(fieldUnit)}]</th>
            <th>∂/∂x</th>
            <th>∂/∂y</th>
            <th>∂/∂z</th>
          </tr>
        </thead>
        <tbody>
          {(["x", "y", "z"] as const).map((component, i) => (
            <tr key={component}>
              <th>B{component}</th>
              {gradient ? (
                (["x", "y", "z"] as const).map((along, j) => (
                  // A gradient below 1e-9 of the field scale per metre is rounding residue.
                  <td key={along} data-testid={`probe-gradient-${component}${along}`}>
                    {formatGradient(gradient[i]![j]!, fieldUnit, scale_T)}
                  </td>
                ))
              ) : (
                <td colSpan={3}>{inside ? "no data" : "—"}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>

      {forces && (
        <>
          <h3>Ball centred at the probe</h3>
          <p className="hint">The force the scene&apos;s ball would feel with its centre at the probe position.</p>
          <ForceReadout
            scene={scene}
            forces={forces}
            fieldScale_T={scale_T}
            busy={probe.status === "loading"}
            testId="probe-force"
          />
        </>
      )}
    </section>
  );
}
