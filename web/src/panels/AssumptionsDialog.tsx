import { useApp } from "../state/store";
import { formatSignificant } from "../units/units";

/** What a displayed field value means: the model's assumptions and accuracy, as stated by the engine. */
export function AssumptionsDialog({ onClose }: { onClose: () => void }) {
  const model = useApp((s) => s.model);
  const particleModel = useApp((s) => s.particleModel);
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
            </ul>
            {particleModel && (
              <>
                <h3>Moving particles</h3>
                <p>{particleModel.result_statement}</p>
                <table className="assumptions" data-testid="particle-assumptions">
                  <thead>
                    <tr>
                      <th />
                      <th>Assumption</th>
                      <th>Stops holding when</th>
                    </tr>
                  </thead>
                  <tbody>
                    {particleModel.assumptions.map((a) => (
                      <tr key={a.id}>
                        <th>{a.id}</th>
                        <td>{a.statement}</td>
                        <td>{a.breaks_when}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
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
