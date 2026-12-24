import { request } from "./request";
import type { ChatAbout, ChatAnswer, ChatDraft, DocumentSize } from "./types";

/** An empty message only prices the draft again. Without a draft, a new one is made. */
export const sendChat = (
  message: string,
  draft: ChatDraft | null,
  documents: DocumentSize[],
  /** What is chosen on the page. A message that does not say what it means keeps it. */
  about?: ChatAbout,
  /** A run whose documents these agents would read again, in place of any others */
  documentsOfRun: number | null = null,
) =>
  request<ChatAnswer>("POST", "/chat", {
    body: {
      message,
      draft,
      ...(documentsOfRun === null ? { documents } : { documents_of_run: documentsOfRun }),
      ...(about && { about }),
    },
  });
