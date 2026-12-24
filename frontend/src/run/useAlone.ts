import { useCallback } from "react";
import { showWhoSaysWhat } from "../api/reports";
import { listLineups } from "../api/runs";
import type { Agent } from "../api/types";
import { list } from "../lib/words";
import { useAnswer } from "../lib/useAnswer";
import type { Place } from "./address";
import { agentsOf, isFake, modelsOf, shortModel } from "./lineup";

/**
 * The draft of one model alone. Only the first answer that a model gives alone can count, so it
 * offers one that has not answered this yet: a judge of the usual team, then its other models,
 * then those of saved teams. Fake models never stand in for real ones, or the other way round.
 */
export function useAlone({ alone, kind, event, run }: Place, usual: Agent[]) {
  const load = useCallback(() => showWhoSaysWhat(kind, event ?? 0), [kind, event]);
  const said = useAnswer(alone && run === null && event !== null ? load : null);
  const saved = useAnswer(alone && run === null ? listLineups : null);
  if (!alone) return { agents: usual, known: true, note: null, spent: false };

  const answered = [...new Set((said.data ?? []).flatMap((one) => one.one_model.answered))];
  const judge = agentsOf(usual, "judge").slice(0, 1);
  const first = judge[0]?.model ?? "";
  const models = modelsOf([...judge, ...agentsOf(usual, "judge"), ...usual, ...(saved.data ?? []).flatMap((one) => one.agents)]);
  const fresh = models.find((model) => isFake(model) === isFake(first) && !answered.includes(model));
  const done = answered.length > 1 ? `${list(answered.map(shortModel))} have` : `${shortModel(answered[0] ?? "")} has`;
  return {
    /** All that are known have answered, so this one could not count beside the agents. */
    spent: answered.length > 0 && fresh === undefined,
    agents: judge.map((agent) => ({ ...agent, model: fresh ?? agent.model })),
    known: (event === null || said.data !== null || said.error !== null) && (saved.data !== null || saved.error !== null),
    note:
      answered.length === 0
        ? null
        : fresh === undefined
          ? `${done} already answered this alone, and only a first answer can count beside the agents. So this one will not count. For one that can, choose another model below, at the judge.`
          : `${done} already answered this alone, and only a first answer can count beside the agents. So this asks ${shortModel(fresh)}.`,
  };
}
