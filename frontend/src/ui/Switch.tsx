import css from "./Switch.module.css";

/** A few choices side by side, of which one is on. */
export function Switch<T extends string>({
  label,
  options,
  current,
  disabled = false,
  onChange,
}: {
  label: string;
  /** What it asks can stand behind the name, where there is room. */
  options: { value: T; name: string; asks?: string }[];
  current: T;
  disabled?: boolean;
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className={css.switch}>
      {options.map(({ value, name, asks }) => (
        <button
          key={value}
          type="button"
          aria-pressed={value === current}
          disabled={disabled}
          onClick={() => {
            onChange(value);
          }}
        >
          {name}
          {asks && <span className={css.asks}>: {asks}</span>}
        </button>
      ))}
    </div>
  );
}
