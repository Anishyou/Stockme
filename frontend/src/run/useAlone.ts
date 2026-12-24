import { useCallback } from "react";
import { showWhoSaysWhat } from "../api/reports";
import { listLineups, showRun } from "../api/runs";
import type { Agent, RunDocument } from "../api/types";
import { modelName } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { list } from "../lib/words";
import type { Place } from "./address";
import { agentsOf, isFake, modelsOf } from "./lineup";

/** The judges first, since one model alone is a judge */
const judgesFirst = (agents: Agent[]) => modelsOf([...agentsOf(agents, "judge"), ...agents]);

const NOT_KNOWN =
  "What has answered alone so far could not be looked up, so this model may have done so already. Then it would not count.";
const NO_REAL_MODEL =
  "The agents are real, but no real model is known here. The one below is fake. Choose a real one at the judge, or it cannot stand beside them.";
const PLACE_TAKEN =
  "Beside the agents, the place of one model alone is taken or closed. So this answer would only show in the Lab.";
const LATER =
  "The exchange has opened or closed since the agents locked, so this answer would be shown beside theirs but not count.";

/** Whether these agents are one model alone */
export const isAlone = (agents: Agent[]) => agents.length === 1 && agents[0]?.role === "judge";

const NO_PAPERS: RunDocument[] = [];

/** What a run has read. Empty as long as that is not known */
function usePapersOf(run: number | null): RunDocument[] {
  const load = useCallback(() => showRun(run ?? 0), [run]);
  return useAnswer(run === null ? null : load).data?.documents ?? NO_PAPERS;
}

/**
 * The draft of one model alone. It is there to stand beside the team that locked first, so it is
 * real or fake as that one is, whatever the settings say, and it reads what that one has read. Only
 * the first answer that a model gives alone can count, so it offers one that has not answered this
 * yet: from that team, then from the usual one, then from any other that is saved.
 */
export function useAlone({ alone, kind, event, run }: Place, usual: Agent[], draft: Agent[] | null) {
  const load = useCallback(() => showWhoSaysWhat(kind, event ?? 0), [kind, event]);
  const said = useAnswer(alone && run === null && event !== null ? load : null);
  const saved = useAnswer(alone && run === null ? listLineups : null);

  const answers = (said.data ?? []).filter((one) => one.agents.version != null);
  // A report has two questions, and a test can have answered only one of them.
  const beside = answers.find((one) => !one.made_up) ?? answers[0];
  const reads = beside?.agents.run_id ?? null;
  const papers = usePapersOf(reads);
  if (!alone) {
    return { agents: usual, known: true, note: null, spent: false, retry: null, reads: null, documents: NO_PAPERS };
  }

  const team = saved.data?.find(({ id }) => beside?.agents.version?.startsWith(`${id}:`))?.agents ?? [];
  const [usualJudge] = agentsOf(usual, "judge");
  const wantsFake = beside ? beside.made_up : isFake(usualJudge?.model ?? "");
  const known = [
    ...new Set([
      ...judgesFirst(team),
      ...judgesFirst(usual),
      ...modelsOf((saved.data ?? []).flatMap((one) => one.agents)),
    ]),
  ].filter((model) => isFake(model) === wantsFake);
  const answered = [...new Set(answers.flatMap((one) => one.one_model.answered))];
  const fresh = known.find((model) => !answered.includes(model));
  // Somebody can have chosen another one meanwhile.
  const chosen = draft?.[0]?.model;
  const model = chosen ?? fresh ?? known[0];

  const isAgain = model !== undefined && answered.includes(model);
  const isWrongKind = model === undefined || (beside !== undefined && isFake(model) !== wantsFake);
  const notes: string[] = [];
  if (said.error) notes.push(NOT_KNOWN);
  if (isWrongKind) notes.push(wantsFake ? "The agents are fake, so a real model does not stand beside them." : NO_REAL_MODEL);
  if (answered.length > 0 && (isAgain || !chosen)) {
    const done = `${list(answered.map(modelName))} ${answered.length > 1 ? "have" : "has"} already answered this alone, and only a first answer can count beside the agents.`;
    notes.push(
      isAgain
        ? `${done} So this one will not count. For one that can, choose another model below, at the judge.`
        : `${done} So this asks ${modelName(model ?? "")}.`,
    );
  }
  const isTaken = beside !== undefined && !beside.one_model.can_ask;
  const isLater = beside !== undefined && !isTaken && !beside.one_model.would_count;
  if (isTaken) notes.push(PLACE_TAKEN);
  else if (isLater) notes.push(LATER);
  return {
    agents: usualJudge ? [{ ...usualJudge, model: model ?? usualJudge.model }] : [],
    known: (event === null || said.data !== null || said.error !== null) && (saved.data !== null || saved.error !== null),
    note: notes.join(" ") || null,
    /** Nobody can say that this one would count beside the agents. */
    spent: said.error !== null || isWrongKind || isAgain || isTaken || isLater,
    retry: said.error ? said.reload : null,
    /** The run of the agents. This one reads the same, or the two could not be compared. */
    reads,
    documents: papers,
  };
}
