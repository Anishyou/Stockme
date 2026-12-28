import { vi } from "vitest";
import type { ChatAnswer, Company, CompanyListed, Reading, Refusal, Refused } from "../api/types";
import { DEFAULT_AGENTS } from "../run/lineup";
import { EVENT, sampleRun } from "./samples";

/** A function can also give a promise, for an answer that takes its time. */
type Answer = object | ((body: never) => object);
export interface Sent {
  call: string;
  body: unknown;
}

export const refuse = (status: number, detail: unknown) => Response.json({ detail }, { status });

/** As the service refuses a question about the share price: a fixed word beside the sentence */
export const refuseToAsk = (status: number, code: Refusal, facts: Partial<Refused> = {}) =>
  Response.json(
    { detail: "Only for people", code, question_id: null, last_close: null, last_close_day: null, currency: null, ...facts },
    { status },
  );

/** So many stored documents that a run without its own would read */
export const reads = (documents: number, change: Partial<Reading> = {}): Reading => ({
  documents,
  with_earlier_report: false,
  prices_alone: false,
  left_out: 0,
  since: "2026-12-26T07:00:00Z",
  problem: null,
  warning: null,
  ...change,
});

/** A company as the list has it. Its share can be asked about. */
export const listedCompany = (company: Company, canAsk = true): CompanyListed => ({
  ...company,
  can_ask_share: canAsk,
});

export const chatAnswer = (change: Partial<ChatAnswer> = {}): ChatAnswer => ({
  reply: "Drafted. It costs nothing.",
  changed: "Drafted.",
  about: { kind: "earnings", company_id: EVENT.company.id, horizon: "week" },
  chosen: true,
  event: EVENT,
  draft: { event_id: EVENT.id, lineup: { name: "Draft", agents: DEFAULT_AGENTS } },
  made_from: null,
  estimate: {
    estimated_usd: "0.42000000",
    at_most_usd: "1.10000000",
    budget_usd: "2.00",
    warnings: [],
    assumptions: ["Documents of 200 kB in all"],
  },
  reading: reads(3),
  can_start: true,
  reason: null,
  blocked_by: null,
  ...change,
});

/**
 * Stands in for the API. An address that is not listed answers as FastAPI does. One can be
 * listed with its query, but without the limit in it.
 */
export function serve(answers: Record<string, Answer>) {
  const sent: Sent[] = [];
  const all: Record<string, Answer> = {
    "GET /companies": [listedCompany(EVENT.company)],
    "GET /events": [EVENT],
    "GET /lineups": [],
    "GET /providers/connected": ["anthropic", "fake", "openrouter"],
    "POST /lineups": { id: 1 },
    [`POST /events/${EVENT.id}/runs`]: { ...sampleRun(), left_out: [] },
    "GET /runs/3": sampleRun(),
    ...answers,
  };
  vi.stubGlobal("fetch", async (path: string, init: RequestInit) => {
    const call = `${init.method ?? "GET"} ${path.replace(/^\/api/, "").replace(/\?.*/, "")}`;
    const body: unknown = typeof init.body === "string" ? JSON.parse(init.body) : null;
    sent.push({ call, body });
    const full = `${call}?${path.split("?")[1]?.replace(/&limit=\d+/, "") ?? ""}`;
    const answer = all[full] ?? all[call] ?? refuse(404, "Not Found");
    const ask = (typeof answer === "function" ? answer : () => answer) as (body: unknown) => unknown;
    const result = await Promise.resolve(ask(body));
    return result instanceof Response ? result.clone() : Response.json(result);
  });
  return {
    sent: (call: string) => sent.filter((s) => s.call === call).map((s) => s.body),
    set: (call: string, answer: Answer) => {
      all[call] = answer;
    },
  };
}

/** An answer that comes when the test says so. */
export function later() {
  let give: (answer: object) => void = () => undefined;
  const answer = new Promise<object>((resolve) => {
    give = resolve;
  });
  return { answer: () => answer, give: (what: object) => { give(what); } };
}
