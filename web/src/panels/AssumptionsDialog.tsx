import { useApp } from "../state/store";
import { formatSignificant } from "../units/units";

/** What a displayed field value or force means: the model's assumptions and accuracy, as stated by the engine. */
export function AssumptionsDialog({ onClose }: { onClose: () => void }) {
  const model = useApp((s) => s.model);
  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <div
        className="dialog"
        role="dialog"
        aria-modal="true"
        aria-label="Model assumptions"
        onClick={(e) => e.stopPropagation()}
        data-testid="assumptions-dialog"
      >
        <h2>What the field values mean</h2>
        {model ? (
          <>
            <p>{model.result_statement}</p>
            <h3>Assumptions</h3>
            <table className="assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Accuracy</h3>
            <ul>
              <li>
                Target: relative error below {formatSignificant(model.accuracy_target, 1)} with respect to the model
                above.
              </li>
              <li>
                Closer to the copper than {formatSignificant(model.reduced_accuracy_fraction * 100, 2)} % of the
                winding&apos;s larger dimension (radial build or length), values are flagged as reduced accuracy:
                about 1.6 mm for a 30 mm long winding.
              </li>
              <li>Inside a winding there is no value.</li>
              <li>
                Field lines are drawings, traced on an interpolated copy of the field that agrees with it to{" "}
                {formatSignificant(model.field_line_accuracy_target * 100, 1)} %. A line stops at a winding, at the edge
                of the traced region, where it closes on itself or at a field null. How closely lines are spaced
                follows their start points, not the field strength.
              </li>
            </ul>
            <h3>Force on the ball</h3>
            <p data-testid="force-statement">{model.force_statement}</p>
            <table className="assumptions" data-testid="target-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.target_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Holding the ball</h3>
            <p data-testid="hold-statement">{model.hold_statement}</p>
            <table className="assumptions" data-testid="hold-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.hold_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Maps of the hold and the layout score</h3>
            <p data-testid="map-statement">{model.map_statement}</p>
            <table className="assumptions" data-testid="map-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.map_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Layout search</h3>
            <p data-testid="search-statement">{model.search_statement}</p>
            <table className="assumptions" data-testid="search-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.search_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Windings and heat</h3>
            <p data-testid="winding-statement">{model.winding_statement}</p>
            <table className="assumptions" data-testid="winding-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.winding_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Control view</h3>
            <p data-testid="control-statement">{model.control_statement}</p>
            <table className="assumptions" data-testid="control-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.control_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Guided design</h3>
            <p data-testid="guided-statement">{model.guided_statement}</p>
            <table className="assumptions" data-testid="guided-assumptions">
              <thead>
                <tr>
                  <th />
                  <th>Assumption</th>
                  <th>Stops holding when</th>
                </tr>
              </thead>
              <tbody>
                {model.guided_assumptions.map((a) => (
                  <tr key={a.id}>
                    <th>{a.id}</th>
                    <td>{a.statement}</td>
                    <td>{a.breaks_when}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p>Model information is not available.</p>
        )}
        <div className="button-row">
          <button type="button" onClick={onClose} autoFocus>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
