import type { Change, RunAgent, RunClaim } from "../api/types";
import { count } from "../lib/words";

/** A finding of the agent that compares two reports */
export interface Found {
  claim: RunClaim;
  change: Change;
}

const ORDER: Change["direction"][] = ["worse", "better", "unclear"];

/** What these agents found, each change once and what reads as worse first. */
export function changesOf(agents: RunAgent[]): Found[] {
  const first = new Map<string, Found>();
  for (const claim of agents.flatMap((agent) => agent.claims)) {
    if (!claim.change) continue;
    const { before, after } = claim.change;
    const passages = JSON.stringify([before, after].map((side) => bare(side?.text ?? "")));
    if (!first.has(passages)) first.set(passages, { claim, change: claim.change });
  }
  const found = [...first.values()];
  return ORDER.flatMap((way) => found.filter(({ change }) => change.direction === way));
}

/** Two agents can write the same passage with other quotation marks, dashes or spaces. */
const bare = (text: string) =>
  text
    .replace(/["'\u2018-\u201f\u00ab\u00bb\u2039\u203a]/g, "")
    .replace(/\s*[-\u2010-\u2015\u2212]+\s*/g, "-")
    .replace(/\s+/g, " ")
    .trim();

/** "4 read as worse, 2 as better, 2 unclear" */
export function tallyOf(found: Found[]): string {
  if (found.every(({ change }) => change.direction === "unclear")) {
    return `${count(found.length, "change")}, better or worse is unclear`;
  }
  const sizes = ORDER.map((way) => [way, found.filter(({ change }) => change.direction === way).length] as const);
  return sizes
    .filter(([, size]) => size > 0)
    .map(([way, size], place) => {
      if (place === 0) return `${size} read as ${way}`;
      return way === "unclear" ? `${size} unclear` : `${size} as ${way}`;
    })
    .join(", ");
}
