import type { HoldLimits, Scorecard, Vec3 } from "../api/types";
import { comparisonCaveat, flagText, formatScore, type ScoreRow, scoreRows, verdict } from "../state/score";
import { SCORE_NODES, useApp } from "../state/store";
import { SCORE_RESERVE_STRIDE } from "../state/useCompute";
import { Row } from "../ui/fields";
import { formatLength, formatSignificant, trimNumber } from "../units/units";
import { LimitsEditor } from "./HoldPanel";

/** How many nodes of an n-per-side lattice the reserve is evaluated at. */
function reserveNodes(nodes: number): number {
  return Math.ceil(nodes / SCORE_RESERVE_STRIDE) ** 3;
}

function Coverage({ card, limits }: { card: Scorecard; limits: HoldLimits }) {
  const limit = `${trimNumber(limits.max_current_A, 3)} A`;
  return (
    <dl className="derived">
      <dt>Held within {limit}</dt>
      <dd data-testid="score-held" className={card.full_coverage ? "" : "over"}>
        {card.n_feasible} of {card.n_positions} positions
      </dd>
      <dt title="Held, but only with at least one coil at the current limit">Of those, at the limit</dt>
      <dd data-testid="score-limit-active">{card.n_limit_active}</dd>
      <dt title="A balance exists, but none was found within the current limit">Balance above the limit</dt>
      <dd data-testid="score-over-current">{card.n_over_current}</dd>
      {card.n_no_balance + card.n_touches_winding > 0 && (
        <>
          <dt>No balance</dt>
          <dd data-testid="score-no-balance" className="over">
            {card.n_no_balance + card.n_touches_winding}
          </dd>
        </>
      )}
      <dt title="Neighbouring positions between which the best hold changes solution branch: the currents jump there">
        Abrupt changes of the hold
      </dt>
      <dd data-testid="score-jumps">
        {card.n_jump_pairs} of {card.n_pairs} neighbouring pairs
      </dd>
    </dl>
  );
}

function ScoreTable({ rows, reference, busy, onGo }: {
  rows: ScoreRow[];
  reference: ScoreRow[] | null;
  busy: boolean;
  onGo: (position: Vec3) => void;
}) {
  const lengthUnit = useApp((s) => s.units.length);
  return (
    <table className="readout score" data-testid="score-table" aria-busy={busy}>
      <thead>
        <tr>
          <th />
          <th>Worst</th>
          <th>Median</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {rows.flatMap((row, k) => {
          const position = row.worstPosition_m;
          const where = position ? `(${position.map((v) => formatLength(v, lengthUnit)).join(", ")}) ${lengthUnit}` : "";
          const own = (
            <tr key={row.key}>
              <th title={`Over the ${row.over} (${row.count}); the worst is the ${row.worstIs}`}>
                {row.label} [{row.unit}]
              </th>
              <td data-testid={`score-${row.key}-worst`}>{formatScore(row.worst)}</td>
              <td data-testid={`score-${row.key}-median`}>{formatScore(row.median)}</td>
              <td>
                {position && (
                  <button
                    type="button"
                    className="link"
                    data-testid={`score-${row.key}-go`}
                    title={`Put the ball where this is worst: ${where}`}
                    onClick={() => onGo(position)}
                  >
                    go
                  </button>
                )}
              </td>
            </tr>
          );
          if (!reference) return [own];
          return [
            own,
            <tr key={`${row.key}-reference`} className="muted reference">
              <th>reference</th>
              <td data-testid={`score-ref-${row.key}-worst`}>{formatScore(reference[k]!.worst)}</td>
              <td data-testid={`score-ref-${row.key}-median`}>{formatScore(reference[k]!.median)}</td>
              <td />
            </tr>,
          ];
        })}
      </tbody>
    </table>
  );
}

/**
 * Score mode: the layout's hold over the whole ball-centre region, reduced
 * to a scorecard that is recomputed after every edit of the layout, and a
 * kept reference to compare another layout against.
 */
export function ScorePanel() {
  const scene = useApp((s) => s.scene);
  const mode = useApp((s) => s.score);
  const result = useApp((s) => s.results.score);
  const regions = useApp((s) => s.results.regions.data);
  const fieldUnit = useApp((s) => s.units.field);
  if (!scene || !scene.target || !mode.active) return null;

  const { setScore, setScoreActive, keepScoreReference, clearScoreReference, updateTarget } = useApp.getState();
  const data = result.data;
  const busy = result.status === "loading";
  const header = data?.header;
  const card = header?.scorecard;
  const weight = header?.target.weight_mag_N ?? 0;
  const reference = mode.reference;
  const coilName = (id: string) => scene.coils.find((c) => c.id === id)?.name || id;
  const inside = regions?.inside_keepout_coil_ids ?? [];

  return (
    <section className="panel-section" aria-label="Layout score" data-testid="score-panel">
      <h2>Layout score</h2>
      <p className="hint">
        The hold is solved with the ball&apos;s centre at every position of a lattice filling the ball-centre region.
        The score is the worst case over those positions. It is recomputed whenever a coil, the ball or a limit
        changes: move a coil and watch it.
      </p>

      <Row label="Positions">
        <select
          value={mode.nodes}
          onChange={(e) => setScore({ nodes: Number(e.currentTarget.value) })}
          data-testid="score-nodes"
        >
          {SCORE_NODES.map((n) => (
            <option key={n} value={n}>
              {n} × {n} × {n} ({n ** 3})
            </option>
          ))}
        </select>
      </Row>
      <LimitsEditor testId="score" />
      <label className="check">
        <input
          type="checkbox"
          checked={mode.showPositions}
          onChange={(e) => setScore({ showPositions: e.currentTarget.checked })}
          data-testid="score-show-positions"
        />
        Show the positions in the 3D view
      </label>

      {result.status === "error" && (
        <p className="badge error" data-testid="score-error">
          {result.error}
        </p>
      )}
      {busy && (
        <p className="badge info" data-testid="score-busy">
          {card ? "Rescoring: the figures below are of the layout before the last change." : "Scoring the layout…"}
        </p>
      )}

      {header && card && (
        <>
          <p
            className={`badge ${card.flags.length ? "warn" : "ok"}`}
            data-testid="score-objective"
            data-flagged={card.flags.length > 0}
          >
            Score: worst-case power{" "}
            {card.objective_W === null ? "— (no balance somewhere)" : `${formatSignificant(card.objective_W, 4)} W`}
            {card.flags.length ? ", flagged" : ", held everywhere sampled"}
          </p>
          {card.flags.map((flag) => (
            <p key={flag} className="badge warn" data-testid={`score-flag-${flag}`}>
              {flag === "inside_keepout" && inside.length
                ? `Inside the coil keep-out: ${inside.map(coilName).join(", ")}.`
                : flagText(flag, card, header.limits, weight)}
            </p>
          ))}

          <Coverage card={card} limits={header.limits} />
          <ScoreTable
            rows={scoreRows(card, weight, fieldUnit)}
            reference={reference ? scoreRows(reference.card, weight, fieldUnit) : null}
            busy={busy}
            onGo={(position_m) => updateTarget({ position_m })}
          />
          <p className="hint">
            A position that balances only above the current limit is not held, but still counts toward power and peak
            current: with the least power found ignoring the limit, and the least peak current found. The reserve is
            taken on {card.reserve_count} directions at {reserveNodes(mode.nodes)} of the positions.
          </p>
          <p className="hint" data-testid="score-meta">
            {card.n_positions} positions · {formatSignificant(header.compute.elapsed_ms / 1000, 2)} s
          </p>

          <h3>Compare</h3>
          {reference ? (
            <>
              <dl className="derived">
                <dt>Reference</dt>
                <dd data-testid="score-reference">{reference.label}</dd>
                <dt>Held</dt>
                <dd data-testid="score-reference-held">
                  {reference.card.n_feasible} of {reference.card.n_positions} positions
                </dd>
                <dt>Flags</dt>
                <dd data-testid="score-reference-flags">
                  {reference.card.flags.length ? reference.card.flags.map((f) => f.replace("_", " ")).join(", ") : "none"}
                </dd>
              </dl>
              <p className="badge info" data-testid="score-verdict">
                {verdict(card, reference.card)}
              </p>
              {comparisonCaveat(header.limits, mode.nodes, reference) && (
                <p className="badge warn" data-testid="score-caveat">
                  {comparisonCaveat(header.limits, mode.nodes, reference)}
                </p>
              )}
            </>
          ) : (
            <p className="hint">
              Keep this scorecard, then load another preset or move coils: both are shown side by side.
            </p>
          )}
          <div className="button-row">
            <button type="button" data-testid="score-keep" disabled={busy} onClick={keepScoreReference}>
              {reference ? "Replace reference" : "Keep as reference"}
            </button>
            {reference && (
              <button type="button" data-testid="score-clear" onClick={clearScoreReference}>
                Clear reference
              </button>
            )}
          </div>
        </>
      )}

      <div className="button-row">
        <button type="button" data-testid="score-off" onClick={() => setScoreActive(false)}>
          Stop scoring
        </button>
      </div>
    </section>
  );
}
