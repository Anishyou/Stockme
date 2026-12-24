import type { ReactNode } from "react";
import { cx } from "../cx";
import site from "../Site.module.css";
import css from "./Preview.module.css";

/** One loop in a box. A screen reader hears what it shows instead of its parts. */
export function Preview({
  area,
  shows,
  caption = "Sample data",
  children,
}: {
  area: (element: HTMLElement | null) => void;
  shows: string;
  caption?: string;
  children: ReactNode;
}) {
  return (
    <figure ref={area}>
      <div role="img" aria-label={shows} className={cx(css.stage, site.rise)}>
        <div className={css.inside}>{children}</div>
      </div>
      <figcaption className={css.sample}>{caption}</figcaption>
    </figure>
  );
}

/** The time between two steps of every preview */
export const BEAT = 950;

/** Whether what comes at one step is there: it stays until the last step of the loop. */
export const during = (t: number, from: number, end: number) => t >= from && t < end;
