import { isFinished } from "../api/jobs";
import type { Effort, Face, JobStatus, OptimiseEstimate, OptimiseResult, Scene, Symmetry } from "../api/types";
import {
  type ComparisonRow,
  comparisonRows,
  conditionsText,
  EFFORT_LABELS,
  estimateText,
  FACES,
  formatDuration,
  hasAxis,
  layoutShapeError,
  layoutVerdict,
  MAX_OPTIMISE_COILS,
  meetsText,
  OPTIMISE_NODES,
  type Range,
  stageText,
  SYMMETRY_LABELS,
  windingError,
  type WindingSettings,
} from "../state/optimise";
import {
  cancelOptimise,
  dismissOptimise,
  openBestSoFar,
  openLayout,
  openReference,
  startOptimise,
} from "../state/optimiseJob";
import { useApp } from "../state/store";
import { LengthInput, lengthLabel, Row } from "../ui/fields";
import { NumberInput } from "../ui/NumberInput";
import { formatSignificant, trimNumber } from "../units/units";
import { GuidedPanel } from "./GuidedPanel";
import { LimitsEditor } from "./HoldPanel";

const COUNTS = Array.from({ length: MAX_OPTIMISE_COILS }, (_, k) => k + 1);
const SYMMETRIES = Object.keys(SYMMETRY_LABELS) as Symmetry[];
const EFFORTS = Object.keys(EFFORT_LABELS) as Effort[];
const FACE_LABELS: Record<Face, string> = { "+x": "+X", "-x": "−X", "+y": "+Y", "-y": "−Y", "+z": "+Z", "-z": "−Z" };

const nonNegative = (v: number) => (v >= 0 ? null : "Must not be negative.");

/** What the coils of a layout are wound like: the scene's first coil, or the placeholder. */
function windingText(scene: Scene, identical: boolean, unit: "mm" | "in"): string {
  const first = scene.coils[0]?.geometry;
  if (!first) return "Every coil gets the placeholder winding (the scene has no coil to take one from).";
  const winding =
    `${lengthLabel(2 * first.inner_radius_m, unit)} inner and ${lengthLabel(2 * first.outer_radius_m, unit)} outer ` +
    `diameter, ${lengthLabel(first.length_m, unit)} long, ${first.turns} turns`;
  if (identical || scene.coils.length === 1) return `Every coil gets the winding of ${scene.coils[0]!.name}: ${winding}.`;
  return "The coils get the windings of the scene's coils, in their order, repeating if the scene has fewer.";
}

/** A dimension of the winding section: searched over a range, or kept as it is in the scene. */
function ShapeRow(props: {
  label: string;
  testId: string;
  varied: boolean;
  range: Range;
  /** Shown value per metre of the stored one: 2 for a radius shown as a diameter. */
  factor?: number;
  /** The dimension as it is kept when it is not varied [m]. */
  kept_m: number;
  onVary: (varied: boolean) => void;
  onRange: (range: Range) => void;
}) {
  const unit = useApp((s) => s.units.length);
  const { label, testId, varied, range, factor = 1, kept_m, onVary, onRange } = props;
  return (
    <div className="row">
      <span className="row-label">
        <label className="check inline" title={`Search the ${label.toLowerCase()} with the layout`}>
          <input
            type="checkbox"
            checked={varied}
            onChange={(e) => onVary(e.currentTarget.checked)}
            data-testid={`${testId}-vary`}
          />
          {label}
        </label>
      </span>
      {varied ? (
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
      ) : (
        <span className="row-control kept" data-testid={`${testId}-kept`}>
          kept at {lengthLabel(factor * kept_m, unit)}
        </span>
      )}
      <span className="row-unit">{varied ? unit : ""}</span>
    </div>
  );
}

function Windings({ scene, winding }: { scene: Scene; winding: WindingSettings }) {
  const limit = useApp((s) => s.hold.limits.max_current_A);
  const rise = useApp((s) => s.heat.max_rise_K);
  const { setOptimiseWinding: set } = useApp.getState();
  const first = scene.coils[0]?.geometry ?? { inner_radius_m: 0.03, outer_radius_m: 0.05, length_m: 0.03 };
  return (
    <>
      <ShapeRow
        label="Bore diameter"
        testId="optimise-winding-inner"
        varied={winding.varyInner}
        range={winding.innerRadius_m}
        factor={2}
        kept_m={first.inner_radius_m}
        onVary={(varyInner) => set({ varyInner })}
        onRange={(innerRadius_m) => set({ innerRadius_m })}
      />
      <ShapeRow
        label="Radial build"
        testId="optimise-winding-build"
        varied={winding.varyBuild}
        range={winding.build_m}
        kept_m={first.outer_radius_m - first.inner_radius_m}
        onVary={(varyBuild) => set({ varyBuild })}
        onRange={(build_m) => set({ build_m })}
      />
      <ShapeRow
        label="Length"
        testId="optimise-winding-length"
        varied={winding.varyLength}
        range={winding.length_m}
        kept_m={first.length_m}
        onVary={(varyLength) => set({ varyLength })}
        onRange={(length_m) => set({ length_m })}
      />
      <Row label="Wire">
        <select
          value={winding.wire}
          onChange={(e) => set({ wire: e.currentTarget.value as WindingSettings["wire"] })}
          data-testid="optimise-winding-wire"
        >
          <option value="awg">A gauge of the wire table (AWG 10 to 40)</option>
          <option value="ideal">Any diameter</option>
        </select>
      </Row>
      <Row label="Largest fill">
        <NumberInput
          label="Largest share of the winding section that is copper"
          testId="optimise-winding-fill"
          value={winding.maxFill}
          format={(v) => trimNumber(v, 3)}
          step={0.05}
          validate={(v) => (v > 0 && v <= 1 ? null : "Between 0 and 1.")}
          onCommit={(maxFill) => set({ maxFill })}
        />
      </Row>
      <Row label="Ampere-turn budget" unit="A·t">
        <NumberInput
          label="Largest ampere-turns of a coil at the peak current; 0: what the heat allows"
          testId="optimise-winding-budget"
          value={winding.ampereTurnBudget_A}
          format={(v) => trimNumber(v, 0)}
          step={100}
          validate={nonNegative}
          onCommit={(ampereTurnBudget_A) => set({ ampereTurnBudget_A })}
        />
      </Row>
      <p className="hint" data-testid="optimise-winding">
        Every coil of a layout tried is wound for the drivers: with the most turns of one wire that fit its section and
        keep it within +{trimNumber(rise, 1)} K at {trimNumber(limit, 3)} A, so any hold within the current limit can be
        kept up. The ticked dimensions are searched together with the positions
        {winding.mode === "per_set" ? ", one shape for each set of coils the symmetry maps onto each other" : ""}; a
        bigger coil sheds more heat and so carries more ampere-turns, but sits further from the ball. An ampere-turn
        budget of 0 leaves the turns to the heat limit.
      </p>
    </>
  );
}

function Setup({ scene, disabled }: { scene: Scene; disabled: boolean }) {
  const settings = useApp((s) => s.optimise.settings);
  const lengthUnit = useApp((s) => s.units.length);
  const { setOptimiseSettings: set } = useApp.getState();
  const fits = (symmetry: Symmetry) => [0, 1, 2].some((axis) => layoutShapeError(settings.coilCount, symmetry, axis) === null);
  const fine = settings.nodes + 2;

  return (
    <fieldset className="plain" disabled={disabled} data-testid="optimise-setup">
      <Row label="Coils">
        <select
          value={settings.coilCount}
          onChange={(e) => set({ coilCount: Number(e.currentTarget.value) })}
          data-testid="optimise-count"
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
          value={settings.symmetry}
          onChange={(e) => set({ symmetry: e.currentTarget.value as Symmetry })}
          data-testid="optimise-symmetry"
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
          value={settings.onAxis}
          disabled={!hasAxis(settings.symmetry)}
          onChange={(e) => set({ onAxis: Number(e.currentTarget.value) })}
          data-testid="optimise-on-axis"
        >
          {[0, 1, 2].map((axis) => (
            <option
              key={axis}
              value={axis}
              disabled={layoutShapeError(settings.coilCount, settings.symmetry, axis) !== null}
            >
              {axis === 0 ? "No coil" : axis === 1 ? "One coil, above" : "Two coils, above and below"}
            </option>
          ))}
        </select>
      </Row>
      <p className="hint">
        A symmetry makes the search faster and the result easier to build. Without one, start from a symmetric result:
        the scene&apos;s coils are among the layouts the search starts from.
      </p>

      <h3>Windings</h3>
      <Row label="Coils are">
        <select
          value={settings.winding.mode}
          onChange={(e) => useApp.getState().setOptimiseWinding({ mode: e.currentTarget.value as WindingSettings["mode"] })}
          data-testid="optimise-winding-mode"
        >
          <option value="scene">Wound as in the scene</option>
          <option value="identical">Wound for the drivers: one shape for all</option>
          <option value="per_set">Wound for the drivers: one shape per set</option>
        </select>
      </Row>
      {settings.winding.mode === "scene" ? (
        <>
          <label className="check">
            <input
              type="checkbox"
              checked={settings.identical}
              onChange={(e) => set({ identical: e.currentTarget.checked })}
              data-testid="optimise-identical"
            />
            Identical coils
          </label>
          <p className="hint" data-testid="optimise-winding">
            {windingText(scene, settings.identical, lengthUnit)} The search moves and turns the coils; it does not
            change a winding, and a hold within the current limit may still take a coil above the heat limit.
          </p>
        </>
      ) : (
        <Windings scene={scene} winding={settings.winding} />
      )}

      <h3>Objective</h3>
      <p className="hint">
        Lowest worst-case hold power over the ball-centre region. A layout that holds the ball at every position within
        the current limit ranks before one that does not, and among those one with the force reserve ranks first.
      </p>
      <LimitsEditor testId="optimise" />
      <Row label="Force reserve" unit="× weight">
        <NumberInput
          label="Force reserve asked for (multiples of the ball's weight; 0: none)"
          testId="optimise-reserve"
          value={settings.reserve}
          format={(v) => trimNumber(v, 3)}
          step={0.1}
          validate={nonNegative}
          onCommit={(reserve) => set({ reserve })}
        />
      </Row>
      <Row label="Positions">
        <select
          value={settings.nodes}
          onChange={(e) => set({ nodes: Number(e.currentTarget.value) })}
          data-testid="optimise-nodes"
        >
          {OPTIMISE_NODES.map((n) => (
            <option key={n} value={n}>
              {n} × {n} × {n} ({n ** 3})
            </option>
          ))}
        </select>
      </Row>
      <label className="check">
        <input
          type="checkbox"
          checked={settings.fineCheck}
          onChange={(e) => set({ fineCheck: e.currentTarget.checked })}
          data-testid="optimise-fine"
        />
        Check the layouts found on {fine} × {fine} × {fine} positions
      </label>

      <h3>Placement</h3>
      <p className="hint">
        Every winding stays outside the coil keep-out of the workspace and clear of the access openings, and no two
        windings come closer than the least gap.
      </p>
      <Row label="Largest standoff" unit={lengthUnit}>
        <LengthInput
          label="Largest gap between a winding and the keep-out"
          testId="optimise-standoff"
          value_m={settings.maxStandoff_m}
          validate_m={nonNegative}
          onCommit_m={(maxStandoff_m) => set({ maxStandoff_m })}
        />
      </Row>
      <Row label="Least gap" unit={lengthUnit}>
        <LengthInput
          label="Least gap between two windings"
          testId="optimise-gap"
          value_m={settings.minGap_m}
          validate_m={nonNegative}
          onCommit_m={(minGap_m) => set({ minGap_m })}
        />
      </Row>
      <Row label="Largest tilt" unit="°">
        <NumberInput
          label="Largest tilt of a coil's axis away from the centre of the workspace (degrees)"
          testId="optimise-tilt"
          value={settings.maxTilt_deg}
          format={(v) => trimNumber(v, 1)}
          step={5}
          validate={(v) => (v >= 0 && v <= 90 ? null : "Between 0 and 90 degrees.")}
          onCommit={(maxTilt_deg) => set({ maxTilt_deg })}
        />
      </Row>
      <div className="row">
        <span className="row-label" title="A square passage from the middle of a face of the workspace outward, kept free of copper. A coil may surround it. On a spherical workspace it runs outward along the axis, from where its corners meet the sphere.">
          Access openings
        </span>
        <span className="row-control faces" role="group" aria-label="Faces with an access opening">
          {FACES.map((face) => (
            <label key={face} className="check inline">
              <input
                type="checkbox"
                checked={settings.openings.includes(face)}
                onChange={(e) =>
                  set({
                    openings: e.currentTarget.checked
                      ? FACES.filter((f) => f === face || settings.openings.includes(f))
                      : settings.openings.filter((f) => f !== face),
                  })
                }
                data-testid={`optimise-opening-${face}`}
              />
              {FACE_LABELS[face]}
            </label>
          ))}
        </span>
        <span className="row-unit" />
      </div>
      {settings.openings.length > 0 && (
        <Row label="Opening width" unit={lengthUnit}>
          <LengthInput
            label="Side of an access opening"
            testId="optimise-opening-width"
            value_m={settings.openingWidth_m}
            validate_m={(v) => (v > 0 ? null : "Must be greater than zero.")}
            onCommit_m={(openingWidth_m) => set({ openingWidth_m })}
          />
        </Row>
      )}

      <h3>Search</h3>
      <Row label="Effort">
        <select
          value={settings.effort}
          onChange={(e) => set({ effort: e.currentTarget.value as Effort })}
          data-testid="optimise-effort"
        >
          {EFFORTS.map((effort) => (
            <option key={effort} value={effort}>
              {EFFORT_LABELS[effort]}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Layouts to return">
        <select
          value={settings.results}
          onChange={(e) => set({ results: Number(e.currentTarget.value) })}
          data-testid="optimise-results"
        >
          {[1, 2, 3, 4, 5, 6].map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </Row>
      <Row label="Compare with">
        <select
          value={settings.reference}
          onChange={(e) => set({ reference: e.currentTarget.value as "cube" | "scene" })}
          data-testid="optimise-reference"
        >
          <option value="cube">The six-coil cube</option>
          <option value="scene" disabled={scene.coils.length === 0}>
            The scene as it is
          </option>
        </select>
      </Row>
    </fieldset>
  );
}

function Estimate({ estimate, limit_A }: { estimate: OptimiseEstimate; limit_A: number }) {
  const number = (value: number | null, digits = 3) => (value === null ? "—" : formatSignificant(value, digits));
  const placed = estimate.meets !== "collides" && estimate.meets !== "not_placed";
  return (
    <>
      <p
        className={`badge ${estimate.meets === "all" ? "ok" : "warn"}`}
        data-testid="optimise-best-meets"
        data-meets={estimate.meets}
      >
        {estimateText(estimate)}
      </p>
      {placed && (
        <dl className="derived" data-testid="optimise-best">
          <dt>Held within {trimNumber(limit_A, 3)} A</dt>
          <dd data-testid="optimise-best-held" className={estimate.n_held === estimate.n_positions ? "" : "over"}>
            {estimate.n_held} of {estimate.n_positions} positions
          </dd>
          <dt>Worst-case power</dt>
          <dd data-testid="optimise-best-power">{number(estimate.worst_power_W)} W</dd>
          <dt>Mean power</dt>
          <dd>{number(estimate.mean_power_W)} W</dd>
          <dt title="Over the limit: an estimate of the current limit the layout would need">Peak current</dt>
          <dd data-testid="optimise-best-peak">{number(estimate.worst_peak_A)} A</dd>
          <dt>Force reserve</dt>
          <dd data-testid="optimise-best-reserve" className={estimate.n_reserve_short ? "over" : ""}>
            {estimate.n_reserve_checked === 0
              ? "not checked yet"
              : `short at ${estimate.n_reserve_short} of ${estimate.n_reserve_checked} positions checked`}
          </dd>
        </dl>
      )}
    </>
  );
}

function Running({ job }: { job: JobStatus }) {
  const limit = useApp((s) => s.hold.limits.max_current_A);
  const progress = job.progress;
  const fraction = progress?.fraction ?? 0;
  const cancelled = job.state === "cancelled";
  return (
    <div data-testid="optimise-running">
      {!cancelled && (
        <>
          <div
            className="progress"
            role="progressbar"
            aria-label="Progress of the search"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(fraction * 100)}
            data-testid="optimise-progress"
          >
            <div className="progress-fill" style={{ width: `${Math.round(fraction * 100)}%` }} />
          </div>
          <p className="hint" data-testid="optimise-stage">
            {job.state === "queued" ? "Waiting for another search to end…" : stageText(progress)}
            {progress ? ` · ${progress.evaluations} layouts tried` : ""} · {formatDuration(job.elapsed_ms)}
          </p>
        </>
      )}
      {progress?.best && (
        <>
          <h3>Best so far</h3>
          <Estimate estimate={progress.best} limit_A={limit} />
          <p className="hint">
            What the search knows while it runs: a quick bound on the hold. A position counted as held is held; the
            scorecard of a finished layout can only be as good or better.
          </p>
          {progress.best_scene && (
            <div className="button-row">
              <button type="button" data-testid="optimise-open-best" onClick={openBestSoFar}>
                Open best so far as the scene
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}

const columnClass = (row: ComparisonRow) => (row.key === "reference" ? "reference" : "");

function Results({ result, job }: { result: OptimiseResult; job: JobStatus }) {
  const scene = useApp((s) => s.scene);
  const rows = comparisonRows(result);
  const fine = result.fine_counts;
  const reference = result.reference;
  return (
    <div data-testid="optimise-result">
      <h3>Layouts found</h3>
      <p className="hint" data-testid="optimise-conditions">
        {conditionsText(result, scene?.workspace.ball_clearance_m ?? 0)} {result.evaluations} layouts tried in{" "}
        {formatDuration(job.elapsed_ms)}.
      </p>
      <table className="readout compare" data-testid="optimise-table">
        <thead>
          <tr>
            <th />
            {rows.map((row) => (
              <th
                key={row.key}
                className={columnClass(row)}
                title={meetsText(row.meets)}
                data-testid={`optimise-row-${row.key}`}
                data-meets={row.meets}
                data-beats={row.beatsReference === null ? "" : String(row.beatsReference)}
              >
                {row.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th title="Positions at which the ball is held within the current limit, of those scored">Held</th>
            {rows.map((row) => (
              <td
                key={row.key}
                className={`${columnClass(row)} ${row.fullCoverage ? "met" : "over"}`}
                data-testid={`optimise-row-${row.key}-held`}
              >
                {row.held}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Worst-case hold power over the positions: what layouts are ranked on once they meet the same">
              Worst power [W]
            </th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-power`}>
                {row.power}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Median hold power over the positions">Median power [W]</th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-median`}>
                {row.medianPower}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Largest coil current over the positions; above the limit, the limit the layout would need">
              Peak current [A]
            </th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-peak`}>
                {row.peak}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Steady rise above ambient of the hottest coil over the held positions, if a hold is kept up; flagged above the heat limit">
              Hottest coil [K]
            </th>
            {rows.map((row) => (
              <td
                key={row.key}
                className={`${columnClass(row)} ${row.overTemperature ? "over" : ""}`}
                data-testid={`optimise-row-${row.key}-temperature`}
              >
                {row.temperature}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Smallest force reserve over the held positions where it was checked, in multiples of the ball's weight">
              Least reserve [× weight]
            </th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-reserve`}>
                {row.reserve}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Held positions short of the reserve asked for, of those where it was checked">Short of reserve</th>
            {rows.map((row) => (
              <td
                key={row.key}
                className={`${columnClass(row)} ${row.reserveShort ? "over" : ""}`}
                data-testid={`optimise-row-${row.key}-short`}
              >
                {row.reserveShortOf}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Pairs of neighbouring positions between which the least-power hold changes solution branch">
              Jumps
            </th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-jumps`}>
                {row.jumps}
              </td>
            ))}
          </tr>
          {fine && (
            <>
              <tr className="group">
                <th colSpan={rows.length + 1}>
                  Checked on {fine[0]} × {fine[1]} × {fine[2]} positions
                </th>
              </tr>
              <tr>
                <th title="Positions held within the current limit on the finer lattice">Held</th>
                {rows.map((row) => (
                  <td
                    key={row.key}
                    className={`${columnClass(row)} ${row.fineFullCoverage ? "met" : "over"}`}
                    data-testid={`optimise-row-${row.key}-fine`}
                  >
                    {row.fineHeld ?? "—"}
                  </td>
                ))}
              </tr>
              <tr>
                <th title="Worst-case hold power on the finer lattice">Worst power [W]</th>
                {rows.map((row) => (
                  <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-fine-power`}>
                    {row.finePower ?? "—"}
                  </td>
                ))}
              </tr>
            </>
          )}
          <tr className="group">
            <th colSpan={rows.length + 1}>Windings</th>
          </tr>
          <tr>
            <th title="Turns and wire of the coils; coils wound alike are given once">Turns × wire</th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-winding`}>
                {row.winding}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Bore diameter, outer diameter and length of the windings">Bore / outer / length [mm]</th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-size`}>
                {row.size}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Copper of all coils">Copper [kg]</th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-copper`}>
                {row.copper}
              </td>
            ))}
          </tr>
          <tr>
            <th title="Largest steady voltage of a coil at the peak current and, in brackets, the supply suggested for it">
              Coil voltage (supply) [V]
            </th>
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)} data-testid={`optimise-row-${row.key}-voltage`}>
                {row.voltage}
              </td>
            ))}
          </tr>
          <tr>
            <th />
            {rows.map((row) => (
              <td key={row.key} className={columnClass(row)}>
                <button
                  type="button"
                  className="link"
                  data-testid={`optimise-open-${row.key}`}
                  title={
                    row.key === "reference"
                      ? "Open the layout the search was compared with as the scene"
                      : "Open this layout as the scene, scored beside the reference; it can be edited like any scene"
                  }
                  onClick={() => (row.key === "reference" ? openReference() : openLayout(row.key))}
                >
                  open
                </button>
                {row.key !== "reference" && (
                  <>
                    {" · "}
                    <button
                      type="button"
                      className="link"
                      data-testid={`optimise-spec-${row.key}`}
                      title="Open this layout as the scene and show its winding spec: what to wind and what the drivers must give"
                      onClick={() => {
                        openLayout(row.key as number);
                        useApp.getState().setWindingPanel({ open: true });
                      }}
                    >
                      spec
                    </button>
                  </>
                )}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      {result.layouts.map((layout, k) => (
        <p
          key={k}
          className={`badge ${layout.beats_reference ? "ok" : layout.beats_reference === null ? "info" : "warn"}`}
          data-testid={`optimise-verdict-${k}`}
        >
          Layout {k + 1}: {layoutVerdict(layout, reference).replace(/^This layout /, "")}
          {layout.clearance.ok ? "" : " It breaks a placement rule."}
        </p>
      ))}
      <p className="hint">
        Each layout was scored like a scene, by the hold map; opening one and scoring it gives the same scorecard. The
        layouts differ from each other by more than 10 mm per coil on average. A layout that holds everywhere on the
        lattice may still miss positions between its nodes: the finer check shows how much.
      </p>
    </div>
  );
}

/**
 * The layout search: where to put a chosen number of coils so that the ball
 * is held over the whole ball-centre region at the least worst-case power.
 * It runs on the server in the background; the panel shows the best layout
 * so far and, at the end, the layouts found beside the reference.
 */
function LayoutSearch({ scene }: { scene: Scene }) {
  const mode = useApp((s) => s.optimise);
  const { setOptimiseOpen } = useApp.getState();
  const { settings } = mode;
  const job = mode.job?.kind === "optimise" ? mode.job : null;
  const live = mode.job !== null && !isFinished(mode.job.state);
  const problem =
    layoutShapeError(settings.coilCount, settings.symmetry, settings.onAxis) ?? windingError(settings.winding);

  return (
    <>
      <p className="hint">
        Searches where to put the coils around the workspace and, if asked, how to wind them, for the scene&apos;s
        ball and workspace. The search runs
        in the background: the scene stays editable, and each layout found opens as an ordinary scene.
      </p>

      <Setup scene={scene} disabled={live || mode.starting} />

      {problem && (
        <p className="badge warn" data-testid="optimise-problem">
          {problem}
        </p>
      )}
      {mode.error && (
        <p className="badge error" data-testid="optimise-error">
          {mode.error}
        </p>
      )}

      <div className="button-row">
        {live ? (
          <button type="button" data-testid="optimise-cancel" onClick={() => void cancelOptimise()}>
            Cancel search
          </button>
        ) : (
          <button
            type="button"
            className="primary"
            data-testid="optimise-start"
            disabled={problem !== null || mode.starting}
            onClick={() => void startOptimise()}
          >
            {job ? "Search again" : "Start search"}
          </button>
        )}
        {job && !live && (
          <button type="button" data-testid="optimise-dismiss" onClick={dismissOptimise}>
            Clear result
          </button>
        )}
        <button type="button" data-testid="optimise-close" onClick={() => setOptimiseOpen(false)}>
          Close
        </button>
      </div>

      {job && (
        <p
          className={`badge ${job.state === "failed" ? "error" : job.state === "done" ? "ok" : "info"}`}
          data-testid="optimise-state"
          data-state={job.state}
        >
          {job.state === "queued" && "Waiting to start."}
          {job.state === "running" && "Searching in the background."}
          {job.state === "done" && `Search finished: ${job.result?.layouts.length ?? 0} layouts.`}
          {job.state === "cancelled" && "Search cancelled. The best layout it had found is kept below."}
          {job.state === "failed" && `Search failed: ${job.error ?? "unknown error"}`}
        </p>
      )}
      {job && (live || job.state === "cancelled") && <Running job={job} />}
      {job?.state === "done" && job.result && <Results result={job.result} job={job} />}
    </>
  );
}

/**
 * The Optimise panel. Two goals share it and the one job the server runs at
 * a time: the guided design (the smallest coils that hold the ball within
 * the limits) and the layout search (the layout of least hold power).
 */
export function OptimisePanel() {
  const scene = useApp((s) => s.scene);
  const open = useApp((s) => s.optimise.open);
  const goal = useApp((s) => s.optimise.goal);
  const live = useApp((s) => s.optimise.job !== null && !isFinished(s.optimise.job.state));
  if (!scene || !open) return null;
  const { setOptimise } = useApp.getState();

  return (
    <section className="panel-section" aria-label="Optimise" data-testid="optimise-panel" data-goal={goal}>
      <h2>Optimise</h2>
      <div className="segmented wide" role="group" aria-label="What to optimise">
        <button
          type="button"
          className={goal === "guided" ? "active" : ""}
          aria-pressed={goal === "guided"}
          disabled={live}
          data-testid="optimise-goal-guided"
          title="The smallest coils that hold the ball within a watt budget, the heat limit and your current and voltage limits"
          onClick={() => setOptimise({ goal: "guided", error: null })}
        >
          Smallest coils
        </button>
        <button
          type="button"
          className={goal === "layout" ? "active" : ""}
          aria-pressed={goal === "layout"}
          disabled={live}
          data-testid="optimise-goal-layout"
          title="Where to put the coils for the least worst-case hold power, with the coils as they are or wound for given drivers"
          onClick={() => setOptimise({ goal: "layout", error: null })}
        >
          Least hold power
        </button>
      </div>
      {goal === "guided" ? <GuidedPanel scene={scene} /> : <LayoutSearch scene={scene} />}
    </section>
  );
}
