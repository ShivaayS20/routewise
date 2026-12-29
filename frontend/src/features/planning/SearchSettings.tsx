import { useId } from "react";
import { ROUNDS_LIMITS, SEED_LIMITS, type SearchOptions } from "./options";

interface Props {
  value: SearchOptions;
  onChange: (value: SearchOptions) => void;
}

/** Shown only for the adaptive search, because the other methods have nothing to set. */
export function SearchSettings({ value, onChange }: Props) {
  return (
    <details className="advanced">
      <summary>Advanced settings</summary>
      <NumberField
        label="Search rounds"
        hint="More rounds take longer and may find a better plan."
        limits={ROUNDS_LIMITS}
        value={value.rounds}
        onChange={(rounds) => {
          onChange({ ...value, rounds });
        }}
      />
      <NumberField
        label="Random seed"
        hint="The same seed always gives the same plan. Another seed may give a different one."
        limits={SEED_LIMITS}
        value={value.seed}
        onChange={(seed) => {
          onChange({ ...value, seed });
        }}
      />
    </details>
  );
}

interface FieldProps {
  label: string;
  hint: string;
  limits: { min: number; max: number };
  value: number;
  onChange: (value: number) => void;
}

function NumberField({ label, hint, limits: { min, max }, value, onChange }: FieldProps) {
  const id = useId();
  const valid = Number.isInteger(value) && value >= min && value <= max;
  return (
    <div className="choice">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="number"
        min={min}
        max={max}
        step={1}
        value={Number.isNaN(value) ? "" : value}
        aria-describedby={`${id}-hint`}
        aria-invalid={!valid}
        onChange={(event) => {
          onChange(event.target.valueAsNumber);
        }}
      />
      <p id={`${id}-hint`} className={valid ? "hint" : "hint invalid"}>
        {valid ? hint : `Enter a whole number from ${min} to ${max}.`}
      </p>
    </div>
  );
}
