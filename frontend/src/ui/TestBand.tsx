import type { ReactNode, Ref } from "react";
import type { Agent } from "../api/types";
import { isFake } from "../run/lineup";
import css from "./TestBand.module.css";

/** What the band says about these agents, or null if all of them are real. */
export function testText(agents: Agent[]): string | null {
  const fakes = agents.filter((agent) => isFake(agent.model)).length;
  if (fakes === 0) return null;
  if (fakes === agents.length) {
    return fakes === 1
      ? "This agent is fake and makes up its answer."
      : "These agents are fake and make up every answer.";
  }
  const some = fakes === 1 ? "is fake and makes up its answer" : "are fake and make up their answers";
  return `${fakes} of these ${agents.length} agents ${some}, so the result is not a real forecast.`;
}

/**
 * Below the header, as long as anything on the page was made up. It stays in sight while the
 * page scrolls, so that no number can be read without it. Lists have a mark on each row.
 */
export function TestBand({
  text,
  ref,
  children,
}: {
  text: string | null;
  ref?: Ref<HTMLDivElement>;
  children?: ReactNode;
}) {
  if (text === null) return null;
  return (
    <div ref={ref} role="note" className={css.band}>
      <p>
        <strong>Test mode.</strong> {text}
      </p>
      {children}
    </div>
  );
}

/** The short form for a row of a list */
export function TestMark() {
  return (
    <span className={css.mark} title="Fake agents made this up">
      Test
    </span>
  );
}
