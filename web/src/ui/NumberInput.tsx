import { useState } from "react";

export interface NumberInputProps {
  /** Current value, in the unit shown to the user. */
  value: number;
  /** Called with each valid edit. */
  onCommit: (value: number) => void;
  format: (value: number) => string;
  /** Return a message to reject a value; it is shown under the field while it has focus. */
  validate?: (value: number) => string | null;
  integer?: boolean;
  /** Increment for the arrow keys (x10 with Shift). */
  step?: number;
  label: string;
  testId?: string;
  disabled?: boolean;
}

function parse(text: string, integer: boolean): number | null {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  if (!Number.isFinite(value)) return null;
  if (integer && !Number.isInteger(value)) return null;
  return value;
}

/**
 * Text field for a number. While focused it shows what the user typed and
 * commits every valid value; otherwise it shows the formatted current value,
 * so unit switches and external edits appear without any state syncing.
 */
export function NumberInput(props: NumberInputProps) {
  const { value, onCommit, format, validate, integer = false, step = 1, label, testId, disabled } = props;
  const [draft, setDraft] = useState<string | null>(null);

  const text = draft ?? format(value);
  const parsed = parse(text, integer);
  const problem = parsed === null ? "Enter a number." : (validate?.(parsed) ?? null);

  const tryCommit = (next: string) => {
    const candidate = parse(next, integer);
    if (candidate !== null && !validate?.(candidate) && candidate !== value) onCommit(candidate);
  };

  const shownProblem = draft !== null ? problem : null;

  return (
    <span className="number-field">
      <input
        className="number-input"
        type="text"
        inputMode={integer ? "numeric" : "decimal"}
        aria-label={label}
        aria-invalid={shownProblem !== null}
        data-testid={testId}
        disabled={disabled}
        value={text}
        onFocus={(e) => {
          setDraft(format(value));
          e.currentTarget.select();
        }}
        onChange={(e) => {
          setDraft(e.currentTarget.value);
          tryCommit(e.currentTarget.value);
        }}
        onBlur={() => setDraft(null)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          if (e.key === "Escape") {
            setDraft(null);
            e.currentTarget.blur();
          }
          if (e.key === "ArrowUp" || e.key === "ArrowDown") {
            e.preventDefault();
            const base = parsed ?? value;
            const delta = (e.key === "ArrowUp" ? 1 : -1) * step * (e.shiftKey ? 10 : 1);
            // Round away binary noise from repeated stepping (0.1 + 0.2).
            const next = format(Number((base + delta).toPrecision(12)));
            setDraft(next);
            tryCommit(next);
          }
        }}
      />
      {shownProblem && (
        <span className="input-problem" role="alert">
          {shownProblem} Not applied.
        </span>
      )}
    </span>
  );
}
