import css from "./Short.module.css";

/** Words that get shorter where the header has no room. Screen readers always get all of them. */
export function Short({ short, children }: { short: string; children: string }) {
  return (
    <>
      <span className={css.full}>{children}</span>
      <span className={css.short} aria-hidden="true">
        {short}
      </span>
    </>
  );
}
