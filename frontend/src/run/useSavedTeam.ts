import { listAllLineups } from "../api/lab";
import type { Agent } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { isSame } from "./lineup";
import type { Team } from "./TeamChoice";

/**
 * The saved team that a draft is. A reload only keeps its number, never the words of an
 * instruction, so a number is looked up: it counts if that team is there and has these agents.
 */
export function useSavedTeam(chosen: Team | number | null, agents: Agent[] | null) {
  const number = typeof chosen === "number" ? chosen : null;
  const { data, error } = useAnswer(number === null ? null : listAllLineups);
  if (typeof chosen !== "number") return { team: chosen, known: true, number: chosen?.id ?? null, note: null };
  const found = data?.find(({ id }) => id === chosen);
  if (found && agents && isSame(found.agents, agents)) {
    return { team: { id: found.id, madeFrom: found.made_from }, known: true, number, note: null };
  }
  const known = data !== null || (error !== null && !error.lost);
  return {
    team: null,
    /** Until then nobody knows whether an instruction goes with these agents. */
    known,
    /** What to keep. One that is not there is dropped. */
    number: data === null ? number : null,
    note: !known
      ? null
      : data === null
        ? `Team ${chosen} could not be looked up, so these agents have no instruction of yours. Reload the page to try again.`
        : `Team ${chosen} is not there any more with these agents, so they have no instruction of yours.`,
  };
}
