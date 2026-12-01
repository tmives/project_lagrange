// Inputs that edit SI values in the user's display units.
import type { ReactNode } from "react";

import { useApp } from "../state/store";
import { formatLength, lengthFromSI, lengthToSI, trimNumber } from "../units/units";
import { NumberInput } from "./NumberInput";

const LENGTH_STEP = { mm: 1, in: 0.05 } as const;
const LENGTH_DECIMALS = { mm: 3, in: 4 } as const;

export function Row({ label, unit, children }: { label: string; unit?: string; children: ReactNode }) {
  return (
    <div className="row">
      <span className="row-label">{label}</span>
      <span className="row-control">{children}</span>
      <span className="row-unit">{unit ?? ""}</span>
    </div>
  );
}

interface LengthInputProps {
  label: string;
  value_m: number;
  onCommit_m: (metres: number) => void;
  /** Validates the SI value. */
  validate_m?: (metres: number) => string | null;
  testId?: string;
}

export function LengthInput({ label, value_m, onCommit_m, validate_m, testId }: LengthInputProps) {
  const unit = useApp((s) => s.units.length);
  return (
    <NumberInput
      label={`${label} (${unit})`}
      testId={testId}
      value={Number(formatLength(value_m, unit))}
      format={(v) => trimNumber(v, LENGTH_DECIMALS[unit])}
      step={LENGTH_STEP[unit]}
      validate={validate_m ? (v) => validate_m(lengthToSI(v, unit)) : undefined}
      onCommit={(v) => onCommit_m(lengthToSI(v, unit))}
    />
  );
}

interface VectorInputProps {
  label: string;
  value_m: readonly [number, number, number];
  onCommit_m: (value: [number, number, number]) => void;
  testId?: string;
}

/** X, Y, Z lengths on one row. */
export function PositionInput({ label, value_m, onCommit_m, testId }: VectorInputProps) {
  const unit = useApp((s) => s.units.length);
  return (
    <Row label={label} unit={unit}>
      <span className="triple">
        {(["X", "Y", "Z"] as const).map((axis, k) => (
          <LengthInput
            key={axis}
            label={`${label} ${axis}`}
            testId={testId ? `${testId}-${axis.toLowerCase()}` : undefined}
            value_m={value_m[k]!}
            onCommit_m={(v) => {
              const next: [number, number, number] = [value_m[0], value_m[1], value_m[2]];
              next[k] = v;
              onCommit_m(next);
            }}
          />
        ))}
      </span>
    </Row>
  );
}

export function lengthLabel(metres: number, unit: "mm" | "in"): string {
  return `${trimNumber(lengthFromSI(metres, unit), unit === "mm" ? 1 : 3)} ${unit}`;
}
