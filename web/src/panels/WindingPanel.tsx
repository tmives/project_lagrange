import { api, ApiError } from "../api/client";
import { sceneFileName } from "../state/sceneFile";
import { useApp } from "../state/store";
import { designFileText, driverText, formatMass, groupLabel, windingCsv, windingGroups, windingRows } from "../state/winding";
import { Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { trimNumber } from "../units/units";
import { LimitsEditor } from "./HoldPanel";

function download(name: string, text: string, type: string): void {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

/** Choose turns and wire for every coil by the winding rule, and make the scene so rewound the scene. */
async function rewindScene(): Promise<void> {
  const { scene, hold, heat, winding, optimise, setWindingPanel, replaceScene } = useApp.getState();
  if (!scene || winding.rewinding) return;
  setWindingPanel({ rewinding: true, error: null });
  try {
    const { maxFill, wire, ampereTurnBudget_A } = optimise.settings.winding;
    const rule = { max_fill: maxFill, wire, max_ampere_turns_A: ampereTurnBudget_A > 0 ? ampereTurnBudget_A : null };
    const spec = await api.windingSpec(scene, hold.limits, heat, winding.supply_V, rule);
    replaceScene(spec.scene);
    setWindingPanel({ rewinding: false });
  } catch (error) {
    const message = error instanceof ApiError || error instanceof Error ? error.message : String(error);
    setWindingPanel({ rewinding: false, error: message });
  }
}

/**
 * The winding spec: what to wind for every coil of the scene and what the
 * coils then ask of the drivers, as a table and as files to build from.
 */
export function WindingPanel() {
  const scene = useApp((s) => s.scene);
  const mode = useApp((s) => s.winding);
  const result = useApp((s) => s.results.winding);
  const scorecard = useApp((s) => (s.results.score.status === "ready" ? (s.results.score.data?.header.scorecard ?? null) : null));
  const sceneLabel = useApp((s) => s.sceneLabel);
  const presetName = useApp((s) => s.presets.find((p) => p.id === s.presetId)?.name ?? null);
  const lengthUnit = useApp((s) => s.units.length);
  if (!scene || !mode.open) return null;

  const { setWindingPanel } = useApp.getState();
  const spec = result.data;
  const busy = result.status === "loading";
  const groups = spec ? windingGroups(spec.coils) : [];
  const rows = spec ? windingRows(lengthUnit, spec.limits) : [];
  const base = sceneFileName(scene, sceneLabel ?? presetName).replace(/\.json$/, "");
  const loose = spec ? spec.coils.filter((coil) => !coil.awg_exact).length : 0;
  const hot = spec ? spec.coils.filter((coil) => !coil.within_heat_limit).length : 0;

  return (
    <section className="panel-section" aria-label="Winding spec" data-testid="winding-panel">
      <h2>Winding spec</h2>
      <p className="hint">
        What to wind for every coil of the scene, and what the coils then ask of the drivers: from the winding section,
        the turns and the fill factor of each coil, the limits below and the heat model.
      </p>

      <LimitsEditor testId="winding" />
      <Row label="Supply" unit="V">
        <NumberInput
          label="Supply voltage of the drivers (V); 0: suggest one"
          testId="winding-supply"
          value={mode.supply_V ?? 0}
          format={(v) => trimNumber(v, 2)}
          step={12}
          validate={(v) => (v >= 0 ? null : "Must not be negative.")}
          onCommit={(v) => setWindingPanel({ supply_V: v > 0 ? v : null })}
        />
      </Row>
      <p className="hint">
        0 suggests a supply: the smallest of 12, 24, 36 and 48 V with twice the largest steady voltage of a coil, which
        leaves half of it to change the current.
      </p>

      {result.status === "error" && (
        <p className="badge error" data-testid="winding-error">
          {result.error}
        </p>
      )}
      {mode.error && (
        <p className="badge error" data-testid="winding-rewind-error">
          {mode.error}
        </p>
      )}
      {!spec && result.status !== "error" && <p className="hint">Working out the windings…</p>}

      {spec && (
        <>
          {hot > 0 && (
            <p className="badge warn" data-testid="winding-over-heat">
              {hot === spec.coils.length ? "The coils do" : `${hot} of ${spec.coils.length} coils do`} not carry{" "}
              {trimNumber(spec.limits.max_current_A, 3)} A without end: a hold within the current limit can take them
              above the heat limit of +{trimNumber(spec.heat.max_rise_K, 1)} K. Derive turns and wire for the drivers,
              or lower the current limit.
            </p>
          )}
          {loose > 0 && (
            <p className="badge info" data-testid="winding-loose">
              {loose === spec.coils.length ? "The turns" : `The turns of ${loose} coils`} and the fill factor were not
              chosen from the wire table: the wire shown is what they imply, with the nearest gauge beside it.
            </p>
          )}
          <div className="table-scroll">
            <table className="readout compare spec" data-testid="winding-table" aria-busy={busy}>
              <thead>
                <tr>
                  <th />
                  {groups.map((group) => (
                    <th key={group.ids[0]} data-testid={`winding-group-${group.ids[0]}`} title={group.names.join(", ")}>
                      {groupLabel(group, spec.coils.length)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.key}>
                    <th title={row.title}>{row.label}</th>
                    {groups.map((group) => (
                      <td
                        key={group.ids[0]}
                        className={row.over?.(group.spec) ? "over" : ""}
                        data-testid={`winding-${row.key}-${group.ids[0]}`}
                      >
                        {row.value(group.spec)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>Drivers</h3>
          <p className="hint" data-testid="winding-driver">
            {driverText(spec)}
          </p>
          <dl className="derived">
            <dt>Copper, all coils</dt>
            <dd data-testid="winding-copper">{formatMass(spec.copper_mass_kg)}</dd>
          </dl>

          <div className="button-row">
            <button
              type="button"
              data-testid="winding-rewind"
              disabled={mode.rewinding || busy}
              title="Choose the turns and the wire gauge of every coil for the drivers: the most turns of one gauge that fit its section and keep it within the heat limit at the current limit. Each coil keeps its place, its section and its ampere-turns."
              onClick={() => void rewindScene()}
            >
              Derive turns and wire
            </button>
            <button
              type="button"
              data-testid="winding-export-csv"
              title="One line per coil: where it sits, what to wind and what it then is"
              onClick={() => download(`${base}-windings.csv`, windingCsv(spec, scene), "text/csv")}
            >
              Export table (CSV)
            </button>
            <button
              type="button"
              data-testid="winding-export-json"
              title="The design as one file: the scene, the winding spec with the driver requirements and, if the layout is being scored, its scorecard"
              onClick={() => download(`${base}-design.json`, designFileText(scene, spec, scorecard), "application/json")}
            >
              Export design (JSON)
            </button>
          </div>
          <p className="hint">
            Resistance is of copper at 20 °C and at the heat limit. The heat limit is the current a coil carries
            without end; it follows a film coefficient that has not been measured, so wind one coil and check its rise
            before winding the set. The design file holds the scorecard when the layout is being scored.
          </p>
        </>
      )}

      <div className="button-row">
        <button type="button" data-testid="winding-close" onClick={() => setWindingPanel({ open: false })}>
          Close
        </button>
      </div>
    </section>
  );
}
