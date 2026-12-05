import { nudgedPosition } from "../state/scene";
import { useApp } from "../state/store";
import { LengthInput, PositionInput, Row } from "../ui/fields";
import { formatLength } from "../units/units";

const AXES = ["X", "Y", "Z"] as const;

const positive = (v: number) => (v > 0 ? null : "Must be greater than zero");

/**
 * Where the ball is, with the ways to move it by numbers: the position
 * itself, and steps along the axes. `testId` prefixes the test ids, so that
 * each panel that moves the ball has its own.
 */
export function BallMover({ testId }: { testId: string }) {
  const position = useApp((s) => s.scene?.target?.position_m);
  const step_m = useApp((s) => s.hold.step_m);
  const lengthUnit = useApp((s) => s.units.length);
  if (!position) return null;

  const { updateTarget, setHoldStep } = useApp.getState();
  const nudge = (axis: 0 | 1 | 2, sign: 1 | -1) =>
    updateTarget({ position_m: nudgedPosition(position, axis, sign * step_m) });

  return (
    <>
      <PositionInput
        label="Position"
        testId={`${testId}-position`}
        value_m={position}
        onCommit_m={(position_m) => updateTarget({ position_m })}
      />
      <Row label="Nudge">
        <div className="segmented nudge" role="group" aria-label="Move the ball by one step">
          {AXES.flatMap((name, k) =>
            ([-1, 1] as const).map((sign) => (
              <button
                key={`${name}${sign}`}
                type="button"
                data-testid={`${testId}-nudge-${name.toLowerCase()}-${sign > 0 ? "plus" : "minus"}`}
                title={`Move the ball ${formatLength(step_m, lengthUnit)} ${lengthUnit} along ${sign > 0 ? "+" : "−"}${name}`}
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
          testId={`${testId}-step`}
          value_m={step_m}
          validate_m={positive}
          onCommit_m={setHoldStep}
        />
      </Row>
    </>
  );
}
