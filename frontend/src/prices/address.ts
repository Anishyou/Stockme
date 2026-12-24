import { id } from "../run/address";

export type Place =
  | { at: "list" }
  /** The company can be chosen already */
  | { at: "ask"; company: number | null }
  /** The version whose forecast was chosen, if one was. The number 0 names no question. */
  | { at: "question"; question: number; version: string | null };

export function readPlace(): Place {
  const query = new URLSearchParams(window.location.search);
  const question = query.get("question");
  if (question !== null) {
    return { at: "question", question: id(question) ?? 0, version: query.get("version") };
  }
  return query.has("ask") ? { at: "ask", company: id(query.get("ask")) } : { at: "list" };
}

export const LIST = "/prices";
export const askLink = (company: number | null = null) => `${LIST}?ask${company === null ? "" : `=${company}`}`;
/** With a version, such as "12:p1", it opens at that forecast. */
export const questionLink = (question: number, version?: string | null) =>
  `${LIST}?question=${question}${version ? `&${new URLSearchParams({ version }).toString()}` : ""}`;

/** Stays in the address, so that a reload shows the same. It is no step for the Back button. */
export function writeVersion(question: number, version: string) {
  window.history.replaceState(null, "", questionLink(question, version));
}
