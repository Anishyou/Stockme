import { useId, type ReactNode } from "react";
import css from "./Field.module.css";

/** A label above an input. The child gets the id that belongs to the label. */
export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (ids: { id: string; "aria-describedby"?: string; className: string }) => ReactNode;
}) {
  const id = useId();
  const about = `${id}-hint`;
  return (
    <div className={css.field}>
      <label htmlFor={id}>{label}</label>
      {children({ id, className: css.input ?? "", ...(hint && { "aria-describedby": about }) })}
      {hint && (
        <p id={about} className={css.hint}>
          {hint}
        </p>
      )}
    </div>
  );
}
