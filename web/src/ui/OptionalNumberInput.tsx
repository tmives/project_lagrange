import { useState } from "react";

export interface OptionalNumberInputProps {
  /** Current value; null: none given. */
  value: number | null;
  /** Called with each valid edit; null when the field is emptied. */
  onCommit: (value: number | null) => void;
  format: (value: number) => string;
  /** Return a message to reject a value; it is shown under the field while it has focus. */
  validate?: (value: number) => string | null;
  /** Shown while the field is empty: what an empty field means. */
  placeholder: string;
  label: string;
  testId?: string;
  disabled?: boolean;
}

/** null: empty; undefined: not a number. */
function parse(text: string): number | null | undefined {
  const trimmed = text.trim();
  if (trimmed === "") return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : undefined;
}

/**
 * Text field for a number that may be left empty. As `NumberInput`: while
 * focused it shows what the user typed and commits every valid value.
 */
export function OptionalNumberInput(props: OptionalNumberInputProps) {
  const { value, onCommit, format, validate, placeholder, label, testId, disabled } = props;
  const [draft, setDraft] = useState<string | null>(null);

  const text = draft ?? (value === null ? "" : format(value));
  const parsed = parse(text);
  const problem = parsed === undefined ? "Enter a number, or leave empty." : parsed === null ? null : (validate?.(parsed) ?? null);
  const shownProblem = draft !== null ? problem : null;

  return (
    <span className="number-field">
      <input
        className="number-input"
        type="text"
        inputMode="decimal"
        aria-label={label}
        aria-invalid={shownProblem !== null}
        data-testid={testId}
        disabled={disabled}
        placeholder={placeholder}
        value={text}
        onFocus={(e) => {
          setDraft(value === null ? "" : format(value));
          e.currentTarget.select();
        }}
        onChange={(e) => {
          const next = e.currentTarget.value;
          setDraft(next);
          const candidate = parse(next);
          if (candidate === undefined || candidate === value) return;
          if (candidate === null || !validate?.(candidate)) onCommit(candidate);
        }}
        onBlur={() => setDraft(null)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
          if (e.key === "Escape") {
            setDraft(null);
            e.currentTarget.blur();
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
