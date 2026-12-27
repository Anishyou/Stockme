import { useCallback, useMemo } from "react";
import { showWhoSaysWhat } from "../api/reports";
import { listLineups, showRun } from "../api/runs";
import type { Agent, RunDocument, SubjectKind } from "../api/types";
import { modelName } from "../lib/models";
import { useAnswer } from "../lib/useAnswer";
import { list } from "../lib/words";
import type { Team } from "./TeamChoice";
import { agentsOf, isFake, modelsOf } from "./lineup";

/** The judges first, since one model alone is a judge */
const judgesFirst = (agents: Agent[]) => modelsOf([...agentsOf(agents, "judge"), ...agents]);

const NOT_KNOWN =
  "What has answered alone so far could not be looked up, nor what the agents have read. So this answer may not count beside theirs.";
const NO_REAL_MODEL =
  "The agents are real, but no real model is known here. The one below is fake. Choose a real one at the judge, or it cannot stand beside them.";
const FAKE_BESIDE_REAL =
  "The agents are real and this model is fake, so it cannot stand beside them. Choose a real one at the judge.";
const realBesideFake = (hasOwn: boolean) =>
  `The agents are fake, so a real model does not stand beside them. It reads ${hasOwn ? "the documents that were added by hand" : "what is stored now"}.`;
const PLACE_TAKEN =
  "Beside the agents, the place of one model alone is taken or closed. So this answer would only show in the Lab.";
const LATER =
  "The exchange has opened or closed since the agents locked, so this answer would be shown beside theirs but not count.";
const OWN_DOCUMENTS =
  "This reads the documents that were added by hand, and not what the agents have read. So its answer will not count beside theirs. Remove them, and it reads the same.";

/** Whether these agents are one model alone. A single judge with an instruction is a team. */
export const isAlone = (agents: Agent[], team: Team | null) =>
  agents.length === 1 && agents[0]?.role === "judge" && !team?.madeFrom;

const NO_PAPERS: RunDocument[] = [];

/** What a run has read. Empty as long as that is not known */
function usePapersOf(run: number | null): RunDocument[] {
  const load = useCallback(() => showRun(run ?? 0), [run]);
  return useAnswer(run === null ? null : load).data?.documents ?? NO_PAPERS;
}

interface Draft {
  /** Whether the address asks for one model alone. Otherwise the draft can still be one. */
  wanted: boolean;
  /** Whether a run is on the screen, and no draft */
  hasRun: boolean;
  kind: SubjectKind;
  /** The number of the report or question, if it has one */
  event: number | null;
  usual: Agent[];
  /** Null until it is changed for the first time */
  draft: Agent[] | null;
  /** The saved team that the draft is, if it is one */
  team: Team | null;
  /** Documents were added to it by hand */
  hasOwn: boolean;
}

/**
 * A draft of one model alone, however it came about. As soon as a team has locked, it is there to
 * stand beside the first one, so it reads what that one has read. If the address asks for it, it
 * is also real or fake as that team is, whatever the settings say. Only the first answer that a
 * model gives alone can count, so it offers one that has not answered this yet: from that team,
 * then from the usual one, then from any other that is saved.
 */
export function useAlone({ wanted, hasRun, kind, event, usual, draft, team: chosenTeam, hasOwn }: Draft) {
  const isDraft = !hasRun && (wanted || isAlone(draft ?? usual, chosenTeam));
  // Looked up anew whenever a draft becomes one, because runs may have locked meanwhile.
  const load = useMemo(
    () => (isDraft && event !== null ? () => showWhoSaysWhat(kind, event) : null),
    [isDraft, kind, event],
  );
  const said = useAnswer(load);
  const saved = useAnswer(wanted && isDraft ? listLineups : null);

  const answers = (said.data ?? []).filter((one) => one.agents.version != null);
  // A report has two questions, and a test can have answered only one of them.
  const beside = answers.find((one) => !one.made_up) ?? answers[0];
  const [usualJudge] = agentsOf(usual, "judge");
  const wantsFake = beside ? beside.made_up : isFake(usualJudge?.model ?? "");
  const team = saved.data?.find(({ id }) => beside?.agents.version?.startsWith(`${id}:`))?.agents ?? [];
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
  const chosen = draft?.[0]?.model ?? (wanted ? undefined : usual[0]?.model);
  const model = chosen ?? fresh ?? known[0];

  const isAgain = model !== undefined && answered.includes(model);
  const isWrongKind = model === undefined || (beside !== undefined && isFake(model) !== wantsFake);
  // What a test has read can be made up as well, so no real model gets it.
  const isRealBesideFake = isWrongKind && wantsFake;
  const reads = hasOwn || isRealBesideFake ? null : (beside?.agents.run_id ?? null);
  const papers = usePapersOf(reads);
  if (!isDraft) {
    return { isDraft, agents: usual, known: true, note: null, spent: false, retry: null, reads: null, documents: NO_PAPERS };
  }

  const notes: string[] = [];
  if (said.error) notes.push(NOT_KNOWN);
  if (isRealBesideFake) notes.push(realBesideFake(hasOwn));
  else if (isWrongKind) notes.push(!wanted || (chosen && known.length > 0) ? FAKE_BESIDE_REAL : NO_REAL_MODEL);
  const isOther = hasOwn && beside !== undefined && !isRealBesideFake;
  if (isOther) notes.push(OWN_DOCUMENTS);
  const isTaken = beside !== undefined && !beside.one_model.can_ask;
  const isLater = beside !== undefined && !isTaken && !beside.one_model.would_count;
  if (answered.length > 0 && (isAgain || !chosen)) {
    const done = `${list(answered.map(modelName))} ${answered.length > 1 ? "have" : "has"} already answered this alone, and only a first answer can count beside the agents.`;
    notes.push(
      isAgain
        ? `${done} So this one will not count.${isTaken ? "" : " For one that can, choose another model below, at the judge."}`
        : `${done} So this asks ${modelName(model ?? "")}.`,
    );
  }
  // A test takes no place from a real one.
  if (isTaken && !isAgain && !isRealBesideFake) notes.push(PLACE_TAKEN);
  else if (isLater && !isRealBesideFake) notes.push(LATER);
  return {
    isDraft,
    agents: !wanted ? usual : usualJudge ? [{ ...usualJudge, model: model ?? usualJudge.model }] : [],
    /** Until then nobody knows which model to offer, nor what this one has to read. */
    known:
      (event === null || said.data !== null || said.error !== null) &&
      (!wanted || saved.data !== null || saved.error !== null),
    note: notes.join(" ") || null,
    /** Nobody can say that this one would count beside the agents. */
    spent: said.error !== null || isWrongKind || isOther || isAgain || isTaken || isLater,
    retry: said.error ? said.reload : null,
    /** The run of the agents. This one reads the same, or the two could not be compared. */
    reads,
    documents: papers,
  };
}
