import { vi } from "vitest";
import type { ChatAnswer } from "../api/types";
import { DEFAULT_AGENTS } from "../run/lineup";
import { EVENT, sampleRun } from "./samples";

type Answer = object | ((body: never) => object);
export interface Sent {
  call: string;
  body: unknown;
}

export const refuse = (status: number, detail: unknown) => Response.json({ detail }, { status });

export const chatAnswer = (change: Partial<ChatAnswer> = {}): ChatAnswer => ({
  reply: "Drafted.",
  event: EVENT,
  draft: { event_id: EVENT.id, lineup: { name: "Draft", agents: DEFAULT_AGENTS } },
  estimate: {
    estimated_usd: "0.42000000",
    at_most_usd: "1.10000000",
    budget_usd: "2.00",
    warnings: [],
    assumptions: ["Documents of 200 kB in all"],
  },
  can_start: true,
  reason: null,
  ...change,
});

/** Stands in for the API. An address that is not listed answers as FastAPI does. */
export function serve(answers: Record<string, Answer>) {
  const sent: Sent[] = [];
  const all: Record<string, Answer> = {
    "GET /events": [EVENT],
    "GET /lineups": [],
    "POST /lineups": { id: 1 },
    [`POST /events/${EVENT.id}/runs`]: sampleRun(),
    "GET /runs/3": sampleRun(),
    ...answers,
  };
  vi.stubGlobal("fetch", (path: string, init: RequestInit) => {
    const call = `${init.method ?? "GET"} ${path.replace(/^\/api/, "").replace(/\?.*/, "")}`;
    const body: unknown = typeof init.body === "string" ? JSON.parse(init.body) : null;
    sent.push({ call, body });
    const answer = all[call] ?? refuse(404, "Not Found");
    const result = typeof answer === "function" ? (answer as (body: unknown) => object)(body) : answer;
    return Promise.resolve(result instanceof Response ? result.clone() : Response.json(result));
  });
  return {
    sent: (call: string) => sent.filter((s) => s.call === call).map((s) => s.body),
    set: (call: string, answer: Answer) => {
      all[call] = answer;
    },
  };
}
