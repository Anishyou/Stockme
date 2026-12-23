import { request } from "./request";
import type { ChatAnswer, ChatDraft, DocumentSize } from "./types";

/** An empty message only prices the draft again. Without a draft, a new one is made. */
export const sendChat = (message: string, draft: ChatDraft | null, documents: DocumentSize[]) =>
  request<ChatAnswer>("POST", "/chat", { body: { message, draft, documents } });
