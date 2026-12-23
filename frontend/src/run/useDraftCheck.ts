import { useEffect, useState } from "react";
import { sendChat } from "../api/chat";
import { ApiError } from "../api/request";
import type { Agent, ChatAnswer, ChatDraft, DocumentSize } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { DEFAULT_AGENTS } from "./lineup";

export type DraftCheck = Pick<ChatAnswer, "estimate" | "can_start" | "reason">;

/** Long enough that a few quick clicks on "one judge more" ask only once */
const PAUSE = 300;

/**
 * What a draft would cost, and whether it could start. An empty chat message asks for
 * just that. Null if there is no answer, as from a server that has no chat.
 */
export function useDraftCheck(draft: ChatDraft | null, sizes: DocumentSize[]) {
  const [found, setFound] = useState<{ asked: string; check: DraftCheck | null } | null>(null);
  const [noChat, setNoChat] = useState(false);
  const asked = JSON.stringify({ draft, sizes });

  useEffect(() => {
    if (noChat) return;
    let current = true;
    const timer = setTimeout(() => {
      const question = JSON.parse(asked) as { draft: ChatDraft | null; sizes: DocumentSize[] };
      if (!question.draft) return;
      sendChat("", question.draft, question.sizes).then(
        (check) => {
          if (current) setFound({ asked, check });
        },
        (error: unknown) => {
          if (error instanceof ApiError && error.unknownAddress) setNoChat(true);
          if (current) setFound({ asked, check: null });
        },
      );
    }, PAUSE);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [asked, noChat]);

  const answered = found?.asked === asked;
  return { check: answered ? found.check : null, checking: !answered && !noChat };
}

const newDraft = () => sendChat("", null, []);

/** The lineup of a new draft, with the models from the settings of the service. */
export function useDefaultAgents(): Agent[] {
  const { data } = useAnswer(newDraft);
  return data?.draft.lineup.agents ?? DEFAULT_AGENTS;
}
