import type { ReactNode } from "react";
import css from "./State.module.css";

/** "on" is for what is at work or locked, the others are good, need somebody, or went wrong. */
export type Tone = "on" | "good" | "warn" | "bad";

/** Where something stands: a word with a dot. The word says it all, the colour only helps. */
export function State({ tone, children }: { tone: Tone; children: ReactNode }) {
  return <span className={`${css.state ?? ""} ${css[tone] ?? ""}`}>{children}</span>;
}
