import { useCallback, useEffect, useState } from "react";
import { sendChat } from "../api/chat";
import { ApiError, messageOf } from "../api/request";
import type { Agent, ChatAnswer, ChatDraft, DocumentSize } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { DEFAULT_AGENTS } from "./lineup";
import { COST_UNKNOWN } from "./serviceWords";

/** What the service says about a draft: its cost, and whether it can start. */
export type DraftCheck =
  | { state: "checking" }
  | ({ state: "checked" } & Pick<ChatAnswer, "estimate" | "can_start" | "reason">)
  /** No answer, or one without a cost. It is asked again after a while. */
  | { state: "failed"; estimate: ChatAnswer["estimate"] | null; reason: string }
  /** This server has no chat, so it cannot work out a cost. */
  | { state: "none" };

/** Long enough that a few quick clicks on "one judge more" ask only once */
const PAUSE = 300;
const FIRST_RETRY = 4000;
const LONGEST_RETRY = 60_000;
/** Stored documents can become more at any time, and the price follows them. */
const STAYS_FRESH = 60_000;

const NO_COST = "The cost could not be worked out.";

function read(answer: ChatAnswer): DraftCheck {
  const { estimate, can_start, reason } = answer;
  return can_start && estimate.estimated_usd === null
    ? {
        state: "failed",
        estimate,
        reason: estimate.warnings.find((w) => w.startsWith(COST_UNKNOWN)) ?? NO_COST,
      }
    : { state: "checked", estimate, can_start, reason };
}

/**
 * Asks what a draft would cost. An empty chat message does just that. Null asks nothing. The
 * last answer holds until the draft or the limit of the month changes. A new version only
 * asks again, behind the scenes.
 */
export function useDraftCheck(
  draft: ChatDraft | null,
  sizes: DocumentSize[],
  limit: string | null,
  version: string,
) {
  const [found, setFound] = useState<{ asked: string; check: DraftCheck } | null>(null);
  const [noChat, setNoChat] = useState(false);
  const [round, setRound] = useState(0);
  const asked = draft && JSON.stringify({ draft, sizes, limit });

  useEffect(() => {
    if (noChat || asked === null) return;
    const question = JSON.parse(asked) as { draft: ChatDraft; sizes: DocumentSize[] };
    let current = true;
    let failures = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const look = async () => {
      let check: DraftCheck;
      try {
        check = read(await sendChat("", question.draft, question.sizes));
      } catch (error) {
        if (error instanceof ApiError && error.unknownAddress) {
          setNoChat(true);
          return;
        }
        check = { state: "failed", estimate: null, reason: `${NO_COST} ${messageOf(error)}` };
      }
      if (!current) return;
      setFound({ asked, check });
      if (check.state !== "failed") {
        failures = 0;
        if (question.sizes.length > 0) return;
        timer = setTimeout(() => {
          if (!document.hidden) void look();
        }, STAYS_FRESH);
        return;
      }
      timer = setTimeout(() => void look(), Math.min(FIRST_RETRY * 2 ** failures, LONGEST_RETRY));
      failures += 1;
    };

    timer = setTimeout(() => void look(), PAUSE);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [asked, noChat, round, version]);

  const checkAgain = useCallback(() => {
    setFound(null);
    setRound((n) => n + 1);
  }, []);
  const check: DraftCheck = noChat
    ? { state: "none" }
    : found && found.asked === asked
      ? found.check
      : { state: "checking" };
  return { check, checkAgain };
}

const newDraft = () => sendChat("", null, []);

/** The lineup of a new draft, with the models from the settings of the service. */
export function useDefaultAgents(): Agent[] {
  const { data } = useAnswer(newDraft);
  return data?.draft.lineup.agents ?? DEFAULT_AGENTS;
}
