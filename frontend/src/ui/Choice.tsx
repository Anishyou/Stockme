import css from "./Choice.module.css";

/** One of several ways to go on, with a line about it. A radio button in a card. */
export function Choice({
  group,
  name,
  about,
  checked,
  disabled = false,
  className = "",
  onChoose,
}: {
  /** The same for all cards of which only one can be chosen */
  group: string;
  name: string;
  about?: string | undefined;
  checked: boolean;
  disabled?: boolean;
  className?: string | undefined;
  onChoose: () => void;
}) {
  return (
    <label className={`${css.choice ?? ""} ${className}`}>
      <input type="radio" name={group} checked={checked} disabled={disabled} onChange={onChoose} />
      <span>
        <strong>{name}</strong>
        {about && <span className={css.about}>{about}</span>}
      </span>
    </label>
  );
}
