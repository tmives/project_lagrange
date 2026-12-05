import { isFinished } from "../api/jobs";
import type { Effort, GuidedResult, JobStatus, Scene, Symmetry } from "../api/types";
import {
  bestText,
  designCount,
  guidedConditions,
  guidedError,
  GUIDED_NODES,
  guidedMeetsText,
  guidedMode,
  type GuidedRow,
  guidedRows,
  guidedSummary,
  MODE_LABELS,
  modeText,
  phaseDetail,
  phaseText,
} from "../state/guided";
import {
  EFFORT_LABELS,
  FACES,
  formatDuration,
  hasAxis,
  layoutShapeError,
  MAX_OPTIMISE_COILS,
  type Range,
  SYMMETRY_LABELS,
} from "../state/optimise";
import {
  applyBestSoFar,
  applyDesign,
  cancelOptimise,
  dismissOptimise,
  restoreScene,
  startGuided,
} from "../state/optimiseJob";
import { useApp } from "../state/store";
import { LengthInput, lengthLabel, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { OptionalNumberInput } from "../ui/OptionalNumberInput";
import { fieldFromSI, fieldToSI, formatSignificant, trimNumber } from "../units/units";

const COUNTS = Array.from({ length: MAX_OPTIMISE_COILS }, (_, k) => k + 1);
const SYMMETRIES = Object.keys(SYMMETRY_LABELS) as Symmetry[];
const EFFORTS = Object.keys(EFFORT_LABELS) as Effort[];

const positive = (v: number) => (v > 0 ? null : "Must be greater than zero.");
const nonNegative = (v: number) => (v >= 0 ? null : "Must not be negative.");

/** What the design is for, read from the scene: it is edited in the scene, not here. */
function Given({ scene }: { scene: Scene }) {
  const unit = useApp((s) => s.units.length);
  const fallback = useApp((s) => s.model?.default_target ?? null);
  const [low, high] = scene.workspace.bounds_m;
  const ball = scene.target ?? fallback;
  const size = [0, 1, 2].map((k) => lengthLabel(high[k]! - low[k]!, unit).replace(` ${unit}`, "")).join(" × ");
  const mass_kg = ball ? (ball.mass_kg ?? (ball.density_kg_m3 * Math.PI * ball.diameter_m ** 3) / 6) : 0;
  return (
    <dl className="derived" data-testid="guided-given">
      <dt>Workspace</dt>
      <dd data-testid="guided-given-workspace">
        {size} {unit}
      </dd>
      <dt>Ball</dt>
      <dd data-testid="guided-given-ball">
        {ball ? `${lengthLabel(ball.diameter_m, unit)}, ${formatSignificant(mass_kg * 1000, 3)} g` : "the default ball"}
        {scene.target ? "" : " (default; the scene has none)"}
      </dd>
      <dt>Coils in the scene</dt>
      <dd data-testid="guided-given-coils">{scene.coils.length}</dd>
    </dl>
  );
}

function RangeRow(props: {
  label: string;
  testId: string;
  range: Range;
  /** Shown value per metre of the stored one: 2 for a radius shown as a diameter. */
  factor?: number;
  onRange: (range: Range) => void;
}) {
  const unit = useApp((s) => s.units.length);
  const { label, testId, range, factor = 1, onRange } = props;
  return (
    <div className="row">
      <span className="row-label">{label}</span>
      <span className="row-control pair">
        <LengthInput
          label={`Smallest ${label.toLowerCase()}`}
          testId={`${testId}-min`}
          value_m={factor * range[0]}
          validate_m={nonNegative}
          onCommit_m={(v) => onRange([v / factor, range[1]])}
        />
        <LengthInput
          label={`Largest ${label.toLowerCase()}`}
          testId={`${testId}-max`}
          value_m={factor * range[1]}
          validate_m={nonNegative}
          onCommit_m={(v) => onRange([range[0], v / factor])}
        />
      </span>
      <span className="row-unit">{unit}</span>
    </div>
  );
}

function Setup({ scene, disabled }: { scene: Scene; disabled: boolean }) {
  const guided = useApp((s) => s.optimise.guided);
  const search = useApp((s) => s.optimise.settings);
  const limits = useApp((s) => s.hold.limits);
  const heat = useApp((s) => s.heat);
  const lengthUnit = useApp((s) => s.units.length);
  const fieldUnit = useApp((s) => s.units.field);
  const nominal = useApp((s) => s.model?.nominal_coil_voltage_V ?? 12);
  const { setGuidedSettings: set, setOptimiseSettings: setSearch, setHoldLimits, setHeat } = useApp.getState();
  const mode = guidedMode(guided);
  const fits = (symmetry: Symmetry) => [0, 1, 2].some((axis) => layoutShapeError(search.coilCount, symmetry, axis) === null);
  const fine = guided.nodes + 2;

  return (
    <fieldset className="plain" disabled={disabled} data-testid="guided-setup">
      <h3>1 · What is held</h3>
      <Given scene={scene} />
      <p className="hint">Taken from the scene: change the workspace, the ball or the coils there.</p>

      <h3>2 · What may change</h3>
      <label className="check">
        <input
          type="checkbox"
          checked={guided.searchPoses}
          onChange={(e) => set({ searchPoses: e.currentTarget.checked })}
          data-testid="guided-search-poses"
        />
        Search coil poses
      </label>
      <p className="hint">
        {guided.searchPoses
          ? "Where the coils stand and how they point is searched."
          : "Off: every coil stays on its line from the centre of the workspace, with its direction and its gap to the keep-out."}
      </p>
      <div className="segmented wide" role="group" aria-label="Sizes of the coils">
        <button
          type="button"
          className={guided.identical ? "active" : ""}
          aria-pressed={guided.identical}
          data-testid="guided-identical"
          onClick={() => set({ identical: true })}
        >
          Identical coils
        </button>
        <button
          type="button"
          className={guided.identical ? "" : "active"}
          aria-pressed={!guided.identical}
          data-testid="guided-per-coil"
          onClick={() => set({ identical: false })}
        >
          Per-coil sizes
        </button>
      </div>
      <div className={`mode-card ${mode === "joint" ? "long" : ""}`} data-testid="guided-mode" data-mode={mode}>
        <strong>{MODE_LABELS[mode]}</strong>
        <p>{modeText(mode)}</p>
        {mode === "joint" && (
          <p className="long-note" data-testid="guided-mode-long">
            Longer runtime. The banner at the top shows the progress, and the search can be cancelled with its best
            design kept.
          </p>
        )}
      </div>

      {guided.searchPoses && (
        <>
          <Row label="Coils">
            <select
              value={search.coilCount}
              onChange={(e) => setSearch({ coilCount: Number(e.currentTarget.value) })}
              data-testid="guided-count"
            >
              {COUNTS.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </Row>
          <Row label="Symmetry">
            <select
              value={search.symmetry}
              onChange={(e) => setSearch({ symmetry: e.currentTarget.value as Symmetry })}
              data-testid="guided-symmetry"
            >
              {SYMMETRIES.map((symmetry) => (
                <option key={symmetry} value={symmetry} disabled={!fits(symmetry)}>
                  {SYMMETRY_LABELS[symmetry]}
                </option>
              ))}
            </select>
          </Row>
          <Row label="On the vertical axis">
            <select
              value={search.onAxis}
              disabled={!hasAxis(search.symmetry)}
              onChange={(e) => setSearch({ onAxis: Number(e.currentTarget.value) })}
              data-testid="guided-on-axis"
            >
              {[0, 1, 2].map((axis) => (
                <option
                  key={axis}
                  value={axis}
                  disabled={layoutShapeError(search.coilCount, search.symmetry, axis) !== null}
                >
                  {axis === 0 ? "No coil" : axis === 1 ? "One coil, above" : "Two coils, above and below"}
                </option>
              ))}
            </select>
          </Row>
          <details className="more">
            <summary data-testid="guided-placement-more">Placement</summary>
            <Row label="Largest standoff" unit={lengthUnit}>
              <LengthInput
                label="Largest gap between a winding and the keep-out"
                testId="guided-standoff"
                value_m={search.maxStandoff_m}
                validate_m={nonNegative}
                onCommit_m={(maxStandoff_m) => setSearch({ maxStandoff_m })}
              />
            </Row>
            <Row label="Least gap" unit={lengthUnit}>
              <LengthInput
                label="Least gap between two windings"
                testId="guided-gap"
                value_m={search.minGap_m}
                validate_m={nonNegative}
                onCommit_m={(minGap_m) => setSearch({ minGap_m })}
              />
            </Row>
            <Row label="Largest tilt" unit="°">
              <NumberInput
                label="Largest tilt of a coil's axis away from the centre of the workspace (degrees)"
                testId="guided-tilt"
                value={search.maxTilt_deg}
                format={(v) => trimNumber(v, 1)}
                step={5}
                validate={(v) => (v >= 0 && v <= 90 ? null : "Between 0 and 90 degrees.")}
                onCommit={(maxTilt_deg) => setSearch({ maxTilt_deg })}
              />
            </Row>
            <div className="row">
              <span className="row-label">Access openings</span>
              <span className="row-control faces" role="group" aria-label="Faces with an access opening">
                {FACES.map((face) => (
                  <label key={face} className="check inline">
                    <input
                      type="checkbox"
                      checked={search.openings.includes(face)}
                      onChange={(e) =>
                        setSearch({
                          openings: e.currentTarget.checked
                            ? FACES.filter((f) => f === face || search.openings.includes(f))
                            : search.openings.filter((f) => f !== face),
                        })
                      }
                      data-testid={`guided-opening-${face}`}
                    />
                    {face.replace("-", "−").toUpperCase()}
                  </label>
                ))}
              </span>
              <span className="row-unit" />
            </div>
          </details>
        </>
      )}

      <h3>3 · Coil sizes to choose from</h3>
      <RangeRow
        label="Bore diameter"
        testId="guided-inner"
        factor={2}
        range={guided.innerRadius_m}
        onRange={(innerRadius_m) => set({ innerRadius_m })}
      />
      <RangeRow label="Radial build" testId="guided-build" range={guided.build_m} onRange={(build_m) => set({ build_m })} />
      <RangeRow label="Length" testId="guided-length" range={guided.length_m} onRange={(length_m) => set({ length_m })} />
      <p className="hint">
        Smallest and largest of each dimension. Equal values keep a dimension fixed. Every coil tried is wound with the
        most turns of one wire that its section and the limits below allow.
      </p>
      <details className="more">
        <summary data-testid="guided-wire-more">Wire</summary>
        <Row label="Wire">
          <select
            value={guided.wire}
            onChange={(e) => set({ wire: e.currentTarget.value as "awg" | "ideal" })}
            data-testid="guided-wire"
          >
            <option value="awg">A gauge of the wire table (AWG 10 to 40)</option>
            <option value="ideal">Any diameter</option>
          </select>
        </Row>
        <Row label="Largest fill">
          <NumberInput
            label="Largest share of the winding section that is copper"
            testId="guided-fill"
            value={guided.maxFill}
            format={(v) => trimNumber(v, 3)}
            step={0.05}
            validate={(v) => (v > 0 && v <= 1 ? null : "Between 0 and 1.")}
            onCommit={(maxFill) => set({ maxFill })}
          />
        </Row>
      </details>

      <h3>4 · Limits</h3>
      <p className="hint" data-testid="guided-objective">
        The design sought is the one with the least winding volume (the least copper) that holds the ball at every
        position within these limits.
      </p>
      <Row label="Watt budget" unit="W">
        <OptionalNumberInput
          label="Most power the hold may take at its worst position (W); empty: no budget"
          testId="guided-budget"
          value={guided.budget_W}
          format={(v) => trimNumber(v, 2)}
          validate={positive}
          placeholder="none"
          onCommit={(budget_W) => set({ budget_W })}
        />
      </Row>
      <Row label="Heat limit" unit="K">
        <NumberInput
          label="Largest steady rise of a winding above ambient (K)"
          testId="guided-max-rise"
          value={heat.max_rise_K}
          format={(v) => trimNumber(v, 1)}
          step={5}
          validate={positive}
          onCommit={(max_rise_K) => setHeat({ max_rise_K })}
        />
      </Row>
      <Row label="Current limit" unit="A">
        <OptionalNumberInput
          label="Most current a driver channel gives (A); empty: free"
          testId="guided-max-current"
          value={guided.maxCurrent_A}
          format={(v) => trimNumber(v, 3)}
          validate={positive}
          placeholder="free"
          onCommit={(maxCurrent_A) => set({ maxCurrent_A })}
        />
      </Row>
      <Row label="Voltage limit" unit="V">
        <OptionalNumberInput
          label="Most steady voltage across a coil (V); empty: free"
          testId="guided-max-voltage"
          value={guided.maxVoltage_V}
          format={(v) => trimNumber(v, 3)}
          validate={positive}
          placeholder="free"
          onCommit={(maxVoltage_V) => set({ maxVoltage_V })}
        />
      </Row>
      <p className="hint" data-testid="guided-limits-text">
        The heat limit always applies: it comes from the coil model. The watt budget is what the supply and the cooling
        are built for, counted in the warm copper.{" "}
        {guided.maxCurrent_A === null
          ? `With the current left free, each design reports the current and voltage its drivers must give; its coils are wound for ${
              guided.maxVoltage_V === null
                ? `a nominal ${trimNumber(nominal, 1)} V`
                : `${trimNumber(guided.maxVoltage_V, 3)} V`
            } per coil.`
          : `Holds are kept within ${trimNumber(guided.maxCurrent_A / guided.peakRatio, 3)} A, and the rest of the ${trimNumber(guided.maxCurrent_A, 3)} A is for the force reserve.${
              guided.maxVoltage_V === null ? " The voltage each design needs is reported." : ""
            }`}
      </p>
      <Row label="Force reserve" unit="× weight">
        <NumberInput
          label="Force reserve asked for (multiples of the ball's weight; 0: none)"
          testId="guided-reserve"
          value={search.reserve}
          format={(v) => trimNumber(v, 3)}
          step={0.1}
          validate={nonNegative}
          onCommit={(reserve) => setSearch({ reserve })}
        />
      </Row>
      <details className="more">
        <summary data-testid="guided-limits-more">More limits</summary>
        <Row label="Peak ratio">
          <NumberInput
            label="Largest current of a channel over the current of a steady hold"
            testId="guided-peak-ratio"
            value={guided.peakRatio}
            format={(v) => trimNumber(v, 2)}
            step={0.1}
            validate={(v) => (v >= 1 && v <= 10 ? null : "Between 1 and 10.")}
            onCommit={(peakRatio) => set({ peakRatio })}
          />
        </Row>
        <Row label="Field floor" unit={fieldUnit}>
          <NumberInput
            label={`Smallest |B| at the ball (${fieldUnit})`}
            testId="guided-min-field"
            value={Number(formatSignificant(fieldFromSI(limits.min_field_T, fieldUnit), 6))}
            format={(v) => trimNumber(v, 4)}
            step={fieldUnit === "mT" ? 0.1 : 1}
            validate={positive}
            onCommit={(v) => setHoldLimits({ min_field_T: fieldToSI(v, fieldUnit) })}
          />
        </Row>
        <Row label="Ambient" unit="°C">
          <NumberInput
            label="Air temperature (°C)"
            testId="guided-ambient"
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
            testId="guided-film"
            value={heat.film_coefficient_W_per_m2_K}
            format={(v) => trimNumber(v, 2)}
            step={1}
            validate={positive}
            onCommit={(film_coefficient_W_per_m2_K) => setHeat({ film_coefficient_W_per_m2_K })}
          />
        </Row>
      </details>

      <h3>5 · Search</h3>
      <Row label="Positions">
        <select
          value={guided.nodes}
          onChange={(e) => set({ nodes: Number(e.currentTarget.value) })}
          data-testid="guided-nodes"
        >
          {GUIDED_NODES.map((n) => (
            <option key={n} value={n}>
              {n} × {n} × {n} ({n ** 3})
            </option>
          ))}
        </select>
      </Row>
      <label className="check">
        <input
          type="checkbox"
          checked={guided.fineCheck}
          onChange={(e) => set({ fineCheck: e.currentTarget.checked })}
          data-testid="guided-fine"
        />
        Check the designs found on {fine} × {fine} × {fine} positions
      </label>
      <p className="hint" data-testid="guided-lattice-hint">
        The smallest coils only just hold the positions they are searched on. On a coarse lattice the ball is then
        not held in bands between them: the check shows it, and a design that fails it is listed as such.
      </p>
      <Row label="Effort">
        <select
          value={search.effort}
          onChange={(e) => setSearch({ effort: e.currentTarget.value as Effort })}
          data-testid="guided-effort"
        >
          {EFFORTS.map((effort) => (
            <option key={effort} value={effort}>
              {EFFORT_LABELS[effort]}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Designs to return">
        <select
          value={search.results}
          onChange={(e) => setSearch({ results: Number(e.currentTarget.value) })}
          data-testid="guided-results"
        >
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </Row>
    </fieldset>
  );
}

function Running({ job }: { job: JobStatus }) {
  const budget = useApp((s) => s.optimise.guided.budget_W);
  const progress = job.guided_progress ?? null;
  const fraction = progress?.fraction ?? 0;
  const cancelled = job.state === "cancelled";
  return (
    <div data-testid="guided-running">
      {!cancelled && (
        <>
          <div
            className="progress"
            role="progressbar"
            aria-label="Progress of the design"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(fraction * 100)}
            data-testid="guided-progress"
          >
            <div className="progress-fill" style={{ width: `${Math.round(fraction * 100)}%` }} />
          </div>
          <p className="hint" data-testid="guided-stage" data-phase={progress?.phase_key ?? ""}>
            {job.state === "queued" ? "Waiting for another job to end…" : phaseText(progress)}
            {progress ? ` · ${phaseDetail(progress)} · ${progress.evaluations} designs tried` : ""} ·{" "}
            {formatDuration(job.elapsed_ms)}
          </p>
        </>
      )}
      {progress?.best && (
        <>
          <h3>Best so far</h3>
          <p
            className={`badge ${progress.best.meets === "all" ? "ok" : "warn"}`}
            data-testid="guided-best"
            data-meets={progress.best.meets}
          >
            {bestText(progress.best, budget)}
          </p>
          <p className="hint">
            What the search knows while it runs: a quick bound on the hold. The designs it ends with are scored in
            full.
          </p>
          {progress.best_scene && (
            <div className="button-row">
              <button
                type="button"
                data-testid="guided-apply-best"
                title="Look at the best design so far as the scene. The scene as it is now is kept and can be restored."
                onClick={applyBestSoFar}
              >
                Apply best so far to the scene
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Results({ result, job }: { result: GuidedResult; job: JobStatus }) {
  const applied = useApp((s) => s.optimise.beforeApply?.applied ?? null);
  const rows = guidedRows(result);
  const fine = result.fine_counts;
  const best = result.layouts[0];
  const column = (row: GuidedRow) =>
    row.key === "reference" ? "reference" : applied === row.label ? "applied" : "";
  const line = (
    title: string,
    hint: string,
    id: string,
    value: (row: GuidedRow) => string,
    flag: (row: GuidedRow) => string = () => "",
    rowClass?: string,
  ) => (
    <tr className={rowClass}>
      <th title={hint}>{title}</th>
      {rows.map((row) => (
        <td key={row.key} className={`${column(row)} ${flag(row)}`} data-testid={`guided-row-${row.key}-${id}`}>
          {value(row)}
        </td>
      ))}
    </tr>
  );
  return (
    <div data-testid="guided-result" data-mode={result.mode}>
      <h3>Designs found</h3>
      <p className={`badge ${best?.meets === "all" ? "ok" : "warn"}`} data-testid="guided-summary">
        {guidedSummary(result)}
      </p>
      <p className="hint" data-testid="guided-conditions">
        {MODE_LABELS[result.mode]}. {guidedConditions(result)} {result.evaluations} designs tried in{" "}
        {formatDuration(job.elapsed_ms)}.
      </p>
      <table className="readout compare" data-testid="guided-table">
        <thead>
          <tr>
            <th />
            {rows.map((row) => (
              <th
                key={row.key}
                className={column(row)}
                title={row.meetsText}
                data-testid={`guided-row-${row.key}`}
                data-meets={row.meets}
                data-beats={row.beatsReference === null ? "" : String(row.beatsReference)}
              >
                {row.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {line(
            "Meets",
            "What the design meets: the hold at every position, the force reserve, the heat limit, the watt budget and, " +
              "if it was asked for, the hold on the finer lattice of the check",
            "meets",
            (row) => guidedMeetsText(row.meets),
            (row) => (row.meets === "all" ? "met" : "over"),
            "words",
          )}
          {line(
            "Winding volume [cm³]",
            "Volume of the windings of all coils: what the designs are ranked on once they meet the same",
            "volume",
            (row) => row.volume,
          )}
          {line("Copper [kg]", "Copper of all coils", "copper", (row) => row.copper)}
          {line(
            "Worst power, warm [W]",
            "Power of the hold at the position that takes most, with every coil at its steady temperature; flagged over the watt budget",
            "power",
            (row) => row.power,
            (row) => (row.overBudget ? "over" : ""),
          )}
          {line(
            "Hottest coil [K]",
            "Steady rise above ambient of the hottest coil over the held positions; flagged above the heat limit",
            "temperature",
            (row) => row.temperature,
            (row) => (row.overTemperature ? "over" : ""),
          )}
          {line(
            "Held",
            "Positions at which the ball is held within the continuous current, of those scored",
            "held",
            (row) => row.held,
            (row) => (row.fullCoverage ? "met" : "over"),
          )}
          {line(
            "Least reserve [× weight]",
            "Smallest force reserve over the held positions where it was checked, in multiples of the ball's weight",
            "reserve",
            (row) => row.reserve,
          )}
          {line(
            "Short of reserve",
            "Held positions short of the reserve asked for, of those where it was checked",
            "short",
            (row) => row.reserveShortOf,
            (row) => (row.reserveShort ? "over" : ""),
          )}
          {fine &&
            line(
              `Held on ${fine[0]} × ${fine[1]} × ${fine[2]}`,
              "Positions held on the finer lattice",
              "fine",
              (row) => row.fineHeld ?? "—",
              (row) => (row.fineHeld === null ? "" : row.fineFullCoverage ? "met" : "over"),
            )}
          <tr className="group">
            <th colSpan={rows.length + 1}>What the drivers must give</th>
          </tr>
          {line(
            "Current, steady / peak [A]",
            "The current the coils are wound to carry without end, and the largest a channel must give",
            "current",
            (row) => row.current,
          )}
          {line(
            "Largest hold current [A]",
            "Largest current of a coil in a hold over the positions",
            "hold-current",
            (row) => row.holdCurrent,
          )}
          {line(
            "Coil voltage [V]",
            "Steady voltage across the coil that needs most, warm, at the peak current",
            "voltage",
            (row) => row.voltage,
          )}
          <tr className="group">
            <th colSpan={rows.length + 1}>Windings</th>
          </tr>
          {line("Turns × wire", "Turns and wire of the coils; coils wound alike are given once", "winding", (row) => row.winding)}
          {line(
            "Bore / outer / length [mm]",
            "Bore diameter, outer diameter and length of the windings",
            "size",
            (row) => row.size,
          )}
          <tr>
            <th />
            {rows.map((row) => (
              <td key={row.key} className={column(row)}>
                {row.key === "reference" ? (
                  <span className="kept">as it is</span>
                ) : applied === row.label ? (
                  <span data-testid={`guided-applied-${row.key}`}>applied</span>
                ) : (
                  <button
                    type="button"
                    className="link"
                    data-testid={`guided-apply-${row.key}`}
                    title="Make this design the scene. The scene as it is now is kept and can be restored."
                    onClick={() => applyDesign(row.key as number)}
                  >
                    apply
                  </button>
                )}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      <p className="hint">
        Nothing here has changed the scene. Applying a design makes it the scene, with the limits it was wound for, and
        scores it beside the scene it replaces; the scene before it can be restored. Each design was scored like a
        scene, by the hold map.
      </p>
    </div>
  );
}

/** What is applied over the scene, with the way back: under the table or the best so far it was applied from. */
function Applied() {
  const before = useApp((s) => s.optimise.beforeApply);
  if (!before) return null;
  return (
    <div className="applied-note" data-testid="guided-applied">
      <strong>{before.applied}</strong> is applied to the scene. The scene before it is kept.
      <div className="button-row">
        <button type="button" data-testid="guided-restore" onClick={restoreScene}>
          Restore previous scene
        </button>
        <button
          type="button"
          data-testid="guided-keep"
          title="Keep the applied design and forget the scene before it"
          onClick={() => useApp.getState().setOptimise({ beforeApply: null })}
        >
          Keep
        </button>
      </div>
    </div>
  );
}

/**
 * The guided design: the smallest coils that hold the scene's ball over the
 * whole ball-centre region within a watt budget, the heat limit and, if
 * given, a current and a voltage limit. Two switches choose what may change:
 * the places of the coils, and whether the coils are alike. It runs on the
 * server; nothing changes the scene until a design is applied.
 */
export function GuidedPanel({ scene }: { scene: Scene }) {
  const mode = useApp((s) => s.optimise);
  const job = mode.job?.kind === "guided" ? mode.job : null;
  const live = mode.job !== null && !isFinished(mode.job.state);
  const problem = guidedError(mode.guided, mode.settings, scene);
  const { setOptimiseOpen } = useApp.getState();

  return (
    <>
      <p className="hint" data-testid="guided-intro">
        Finds the smallest coils that hold the ball everywhere in the workspace within your limits. It runs in the
        background and does not change the scene until you apply a design.
      </p>

      <Setup scene={scene} disabled={live || mode.starting} />

      {problem && (
        <p className="badge warn" data-testid="guided-problem">
          {problem}
        </p>
      )}
      {mode.error && (
        <p className="badge error" data-testid="guided-error">
          {mode.error}
        </p>
      )}

      <div className="button-row">
        {live ? (
          <button type="button" data-testid="guided-cancel" onClick={() => void cancelOptimise()}>
            Cancel
          </button>
        ) : (
          <button
            type="button"
            className="primary"
            data-testid="guided-start"
            disabled={problem !== null || mode.starting}
            onClick={() => void startGuided()}
          >
            {job ? "Design again" : "Start design"}
          </button>
        )}
        {job && !live && (
          <button type="button" data-testid="guided-dismiss" onClick={dismissOptimise}>
            Clear result
          </button>
        )}
        <button type="button" data-testid="guided-close" onClick={() => setOptimiseOpen(false)}>
          Close
        </button>
      </div>

      {job && (
        <p
          className={`badge ${job.state === "failed" ? "error" : job.state === "done" ? "ok" : "info"}`}
          data-testid="guided-state"
          data-state={job.state}
        >
          {job.state === "queued" && "Waiting to start."}
          {job.state === "running" && "Designing in the background."}
          {job.state === "done" && `Finished: ${designCount(job.guided_result?.layouts.length ?? 0)}.`}
          {job.state === "cancelled" && "Cancelled. The best design it had found is kept below."}
          {job.state === "failed" && `Failed: ${job.error ?? "unknown error"}`}
        </p>
      )}
      {job && (live || job.state === "cancelled") && <Running job={job} />}
      {job?.state === "done" && job.guided_result && <Results result={job.guided_result} job={job} />}
      <Applied />
    </>
  );
}
