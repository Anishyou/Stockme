import { useCallback, useEffect, useState } from "react";
import { sendChat } from "../api/chat";
import { estimateNewPriceRun, estimatePriceRun } from "../api/prices";
import { ApiError, messageOf } from "../api/request";
import type { ChatAnswer, ChatDraft, DocumentSize, Horizon } from "../api/types";
import { afterPause, onReturn } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { DEFAULT_AGENTS, inOrder } from "./lineup";

type Facts = Pick<ChatAnswer, "estimate" | "reading" | "can_start" | "reason" | "blocked_by"> & {
  /** Whether the run would be scored */
  counting?: ChatAnswer["counting"];
};

/** What the service says about a draft: its cost, what it would read, and whether it can start. */
export type DraftCheck =
  | { state: "checking" }
  | ({ state: "checked" } & Facts)
  /** No answer, or one without a cost. It is asked again after a while. */
  | {
      state: "failed";
      estimate: Facts["estimate"] | null;
      reading: Facts["reading"];
      reason: string;
    }
  /** This server has no chat, so it cannot work out a cost. */
  | { state: "none" };

/** Long enough that a few quick clicks on "one judge more" ask only once */
const PAUSE = 300;
const FIRST_RETRY = 4000;
const LONGEST_RETRY = 60_000;
/** Prices and stored documents can change at any time. Nothing starts at an older price. */
const STAYS_FRESH = 60_000;
/** Early enough that the new answer is there before the old one runs out */
const ASK_AGAIN = 45_000;

const NO_COST = "The cost could not be worked out.";

function read({ estimate, reading, can_start, reason, blocked_by, counting }: Facts): DraftCheck {
  if (can_start && estimate.estimated_usd === null) {
    const why = estimate.warnings.find((warning) => warning !== reading?.warning);
    return { state: "failed", estimate, reading, reason: why ?? NO_COST };
  }
  return { state: "checked", estimate, reading, can_start, reason, blocked_by, counting };
}

/** A question about a share: its number, or what makes it one that nobody has asked yet */
export type Price = number | { company: number; horizon: Horizon };

/** What a check is about. Of price questions the chat knows nothing, so they are named apart. */
interface Asked {
  draft: ChatDraft;
  price: Price | null;
  sizes: DocumentSize[];
  /** The run whose documents it would read again */
  ofRun: number | null;
}

async function lookUp(asked: string): Promise<DraftCheck> {
  const { draft, price, sizes, ofRun } = JSON.parse(asked) as Asked;
  try {
    // In the order in which they would be saved, or the service would not know them again.
    // A saved team keeps its order, whatever that is.
    const team = draft.lineup_id ?? null;
    const agents = team === null ? inOrder(draft.lineup.agents) : draft.lineup.agents;
    if (price === null) {
      const sorted = { ...draft, lineup: { ...draft.lineup, agents } };
      return read(await sendChat("", sorted, sizes, undefined, ofRun));
    }
    return read(
      typeof price === "number"
        ? await estimatePriceRun(price, agents, sizes, ofRun, team)
        : await estimateNewPriceRun(price.company, { horizon: price.horizon }, agents, sizes, team),
    );
  } catch (error) {
    if (error instanceof ApiError && error.unknownAddress) return { state: "none" };
    const reason = `${NO_COST} ${messageOf(error)}`;
    return { state: "failed", estimate: null, reading: null, reason };
  }
}

interface Found {
  asked: string;
  check: DraftCheck;
  /** When it was asked */
  at: number;
}

const isOld = ({ check, at }: Found) =>
  check.state === "checked" && Date.now() - at >= STAYS_FRESH;

/**
 * Asks what a draft would cost. An empty chat message does just that. Null asks nothing. An
 * answer holds for a minute, and only until the draft or the limit of the month changes. A
 * new version asks again behind the scenes.
 */
export function useDraftCheck(
  draft: ChatDraft | null,
  price: Price | null,
  sizes: DocumentSize[],
  ofRun: number | null,
  limit: string | null,
  version: string,
) {
  const [found, setFound] = useState<Found | null>(null);
  const [round, setRound] = useState(0);
  const asked = draft && JSON.stringify({ draft, price, sizes, ofRun, limit });
  const noChat = found?.check.state === "none";

  useEffect(() => {
    if (noChat || asked === null) return;
    const question = asked;
    let current = true;
    let failures = 0;
    let stop = afterPause(PAUSE, look, "also hidden");

    function look() {
      const at = Date.now();
      void lookUp(question).then((check) => {
        if (!current) return;
        setFound({ asked: question, check, at });
        const failed = check.state === "failed";
        const pause = failed ? Math.min(FIRST_RETRY * 2 ** failures, LONGEST_RETRY) : ASK_AGAIN;
        failures = failed ? failures + 1 : 0;
        stop = afterPause(pause, look);
      });
    }

    return () => {
      current = false;
      stop();
    };
  }, [asked, noChat, round, version]);

  // An old answer goes away by itself. A computer that slept runs no timers, so the way back
  // to this page looks at the clock as well.
  useEffect(() => {
    if (!found) return;
    const drop = () => {
      if (isOld(found)) setFound((now) => (now === found ? null : now));
    };
    const timer = setTimeout(drop, Math.max(0, found.at + STAYS_FRESH - Date.now()));
    const stop = onReturn(drop);
    return () => {
      clearTimeout(timer);
      stop();
    };
  }, [found]);

  /** Forgets the answer and asks for a new one */
  const checkAgain = useCallback(() => {
    setFound(null);
    setRound((n) => n + 1);
  }, []);

  /** The same without a pause, for when the answer decides what to say */
  const checkNow = useCallback(async (): Promise<DraftCheck> => {
    if (asked === null) return { state: "checking" };
    setFound(null);
    const at = Date.now();
    const check = await lookUp(asked);
    if (check.state === "checked") setFound({ asked, check, at });
    else setRound((n) => n + 1);
    return check;
  }, [asked]);

  const check: DraftCheck =
    found && (noChat || found.asked === asked) ? found.check : { state: "checking" };
  return {
    check,
    checkAgain,
    checkNow,
    /** For the moment of a click. What is on the screen can be a little behind the clock. */
    isStale: () => found !== null && isOld(found),
    checkedAt: found?.at ?? null,
  };
}

const newDraft = () => sendChat("", null, []);

/**
 * The team of a new draft, with the models from the settings of the service. Until it has
 * answered nobody knows whether they are real. Only one that has no such answer gets fake ones.
 */
export function useDefaultAgents() {
  const { data, error } = useAnswer(newDraft);
  return {
    agents: data?.draft.lineup.agents ?? DEFAULT_AGENTS,
    known: data !== null || (error !== null && !error.lost),
  };
}
