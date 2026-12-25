import css from "./Short.module.css";

/** What it cost of what it may cost. Shorter where the header has no room, but always read out in full. */
export function Short({ of, amounts, children }: { of: "run" | "month"; amounts: [string, string]; children: string }) {
  return (
    <>
      <span className={css.full}>{children}</span>
      <span className={css.short} aria-hidden="true">
        <span className={css.extra}>This </span>
        {of} {amounts.join(" / ")}
      </span>
    </>
  );
}
