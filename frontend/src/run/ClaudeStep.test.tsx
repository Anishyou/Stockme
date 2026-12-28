import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ChatAnswer } from "../api/types";
import { START, ask, asking, button, draftOf, isBlocked, pickEvent, step, user } from "../test/page";
import { chatAnswer, serve } from "../test/server";
import { TEAMS } from "../test/teams";
import { DEFAULT_AGENTS } from "./lineup";
import { RunPage } from "./RunPage";

const [OPUS, SONNET, HAIKU] = ["opus-5-6", "sonnet-5-6", "haiku-5-5"].map((name) => `anthropic:claude-${name}`);
const TEAM = {
  connected: true,
  models: {
    filings: [HAIKU],
    news: [HAIKU],
    numbers: [HAIKU],
    changes: [HAIKU],
    bull: [SONNET],
    bear: [SONNET],
    judge: [OPUS, SONNET, HAIKU],
  },
};
const JUDGES = [OPUS, SONNET, HAIKU, OPUS, SONNET];

interface Sent {
  draft: { lineup: { agents: { role: string; model: string }[] } } | null;
}

/** A service that knows a price for Claude, and no budget for it */
const priced = ({ draft }: Sent): ChatAnswer => {
  const agents = (draft?.lineup.agents ?? DEFAULT_AGENTS) as typeof DEFAULT_AGENTS;
  const free = agents.every(({ model }) => model.startsWith("fake:"));
  const { estimate } = chatAnswer();
  return chatAnswer({
    changed: "",
    draft: draftOf(agents),
    estimate: { ...estimate, estimated_usd: free ? "0" : "0.41000000", at_most_usd: free ? "0" : "31.00000000" },
    ...(!free && { can_start: false, reason: "No budget", blocked_by: "no_budget" as const }),
  });
};
const open = (answers: Parameters<typeof serve>[0] = {}) => {
  const api = serve({
    "GET /claude-team": TEAM,
    "POST /chat": priced,
    "GET /budget": { limit_usd: null, spent_usd: "0", open_runs_usd: "0", left_usd: "0", month_ends_at: "2027-01-01T00:00:00Z" },
    ...answers,
  });
  render(<RunPage />);
  return api;
};
const OFFER = "Use Claude for all agents";
const BACK = "Use test agents again";
const judges = async () => {
  await user.click(await screen.findByRole("button", { name: /judges/ }));
  return step().getAllByRole("combobox", { hidden: true, name: /^Agent/ }).map((one) => (one as HTMLSelectElement).value);
};

it("offers Claude with its price, and only changes the draft", async () => {
  const api = open();
  await pickEvent();
  expect(await asking().findByText(/With Claude, a run usually costs about \$0\.41\. At most it costs \$2\.00, then the run stops\./, undefined, { timeout: 4000 })).toBeVisible();
  await user.click(button(OFFER));
  // The same button leads back, so the keyboard is still on it.
  expect(button(BACK)).toHaveFocus();
  expect(await judges()).toEqual(JUDGES);
  // The price stands at the question, and without a monthly budget nothing can start.
  expect(await asking().findByText(/11 agents, about \$0\.41\./, undefined, { timeout: 4000 })).toBeVisible();
  expect(asking().getByText(/^These models cost money, and there is no monthly budget yet/)).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
  expect(api.sent(START)).toEqual([]);
  expect(api.sent("POST /lineups")).toEqual([]);
}, 10_000);

it("begins new teams with Claude until somebody goes back", async () => {
  open();
  await user.click(await screen.findByRole("button", { name: OFFER }));
  cleanup();
  window.sessionStorage.clear();
  open();
  expect(await judges()).toEqual(JUDGES);
  expect(asking().getByText("New teams on this computer begin with Claude.")).toBeVisible();
  await user.click(button(BACK));
  expect(await judges()).toEqual(["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"]);
  cleanup();
  window.sessionStorage.clear();
  open();
  expect(await screen.findByRole("button", { name: OFFER })).toBeVisible();
});

it("keeps the size of the team, and gives a role that comes back the model of its neighbours", async () => {
  open();
  await user.click(await screen.findByRole("button", { name: "One judge fewer" }));
  await user.click(await screen.findByRole("button", { name: OFFER }));
  expect(await judges()).toEqual([OPUS, SONNET, HAIKU, OPUS]);
  await user.click(screen.getByRole("button", { name: /^News/ }));
  await user.click(step().getByRole("button", { name: "One agent fewer" }));
  await user.click(step().getByRole("button", { name: "One agent more" }));
  expect(step().getByLabelText("Model")).toHaveValue(HAIKU);
});

it.each([
  [null, "0", /^.*cannot start yet: there is no monthly budget\./, "Set a monthly budget"],
  ["0.00", "0", /^.*cannot start yet: the monthly budget is \$0\./, "Change the monthly budget"],
  ["20.00", "1.50", /it needs \$2\.00 free in the monthly budget, and only \$1\.50 is left/, "Change the monthly budget"],
])("says beforehand that the budget is not enough: %s", async (limit_usd, left_usd, words, way) => {
  open({ "GET /budget": { limit_usd, spent_usd: "0", open_runs_usd: "0", left_usd, month_ends_at: "2027-01-01T00:00:00Z" } });
  await pickEvent();
  expect(await asking().findByText(words, undefined, { timeout: 4000 })).toBeVisible();
  await user.click(asking().getByRole("button", { name: way }));
  expect(screen.getByRole("dialog", { name: "Monthly budget" })).toBeVisible();
});

it("says nothing about a budget that is enough", async () => {
  open({ "GET /budget": { limit_usd: "20", spent_usd: "0", open_runs_usd: "0", left_usd: "20", month_ends_at: "2027-01-01T00:00:00Z" } });
  await pickEvent();
  await asking().findByText(/With Claude, a run usually costs/, undefined, { timeout: 4000 });
  expect(asking().queryByText(/cannot start yet/)).toBeNull();
});

it("gives back the agents that were there before, also after a reload", async () => {
  const own = DEFAULT_AGENTS.map(({ role, model }) => ({ role, model: role === "bull" ? "openrouter:vendor/a" : model === "fake:two" ? "fake:four" : model }));
  const mixed = { "POST /chat": (body: Sent) => (body.draft ? priced(body) : chatAnswer({ draft: draftOf(own) })) };
  open(mixed);
  await user.click(await screen.findByRole("button", { name: OFFER }));
  expect(await judges()).toEqual(JUDGES);
  await user.click(screen.getByRole("button", { name: "One judge fewer" }));
  cleanup();
  open(mixed);
  expect(screen.queryByRole("button", { name: BACK })).toBeNull(); // One of them costs money.
  await user.click(await screen.findByRole("button", { name: "Use the agents from before again" }));
  // What was changed meanwhile stays.
  expect(await judges()).toEqual(["fake:one", "fake:four", "fake:three", "fake:four"]);
  await user.click(screen.getByRole("button", { name: /^Bull/ }));
  expect(step().getByLabelText("Model")).toHaveValue("openrouter:vendor/a");
});

it("offers nothing without a key, on an older server, and in a team that is real already", async () => {
  open({ "GET /claude-team": { ...TEAM, connected: false } });
  await pickEvent();
  expect(screen.queryByRole("button", { name: OFFER })).toBeNull();
  cleanup();
  open({ "GET /claude-team": () => Response.json({ detail: "Not Found" }, { status: 404 }) });
  await pickEvent();
  expect(screen.queryByRole("button", { name: OFFER })).toBeNull();
  cleanup();
  const real = DEFAULT_AGENTS.map(({ role }) => ({ role, model: "openrouter:vendor/a" }));
  open({ "POST /chat": chatAnswer({ draft: draftOf(real) }) });
  await pickEvent();
  expect(screen.queryByRole("button", { name: OFFER })).toBeNull();
});

it("goes back to test agents if the key is gone", async () => {
  window.localStorage.setItem("stockme:claude", "yes");
  open({ "GET /claude-team": { ...TEAM, connected: false } });
  expect(await judges()).toEqual(["fake:one", "fake:two", "fake:three", "fake:four", "fake:five"]);
  expect(screen.queryByRole("button", { name: BACK })).toBeNull();
});

it("works if the wish cannot be kept", async () => {
  vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
    throw new DOMException("Blocked", "SecurityError");
  });
  open();
  await user.click(await screen.findByRole("button", { name: OFFER }));
  expect(await judges()).toEqual(JUDGES);
});

it("says what a run costs is not known, instead of working on it for ever", async () => {
  const { estimate } = chatAnswer();
  open({
    "POST /chat": (body: Sent) => {
      const answer = priced(body);
      const real = answer.draft.lineup.agents.some(({ model }) => model === OPUS);
      return real ? { ...answer, can_start: true, estimate: { ...estimate, estimated_usd: null } } : answer;
    },
  });
  await pickEvent();
  expect(await asking().findByText(/What a run with Claude costs could not be worked out yet/, undefined, { timeout: 4000 })).toBeVisible();
  await ask("hello");
  await waitFor(() => {
    expect(button(OFFER)).toBeEnabled();
  });
});

it.each([
  ["offered", OFFER],
  ["taken back", BACK],
])("is not %s for a team with an instruction, which would be gone with other models", async (_, name) => {
  const api = open({ "GET /lineups": TEAMS });
  await pickEvent();
  if (name === BACK) await user.click(await screen.findByRole("button", { name: OFFER }));
  expect(await screen.findByRole("button", { name })).toBeVisible();
  await user.selectOptions(await screen.findByLabelText("Team"), "13");
  expect(screen.queryByRole("button", { name: OFFER })).toBeNull();
  expect(screen.queryByRole("button", { name: BACK })).toBeNull();
  await expect.poll(() => api.sent("POST /chat").at(-1)).toMatchObject({ draft: { lineup_id: 13 } });
  // Team 12 has none, so nothing gets lost.
  await user.selectOptions(screen.getByLabelText("Team"), "12");
  expect(await screen.findByRole("button", { name: OFFER })).toBeVisible();
});
