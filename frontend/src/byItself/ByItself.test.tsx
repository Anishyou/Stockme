import { render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ByItself as Saved, NotStarted } from "../api/types";
import { OFF, aloneOf, cost, entry, missed, on, planned, team } from "../test/byItself";
import { user } from "../test/page";
import { refuse, serve } from "../test/server";
import { ByItself } from "./ByItself";
import { ByItselfPage } from "./ByItselfPage";
import { reasonText } from "./words";

const SHOW = "GET /by-itself/earnings";
const SET = "PUT /by-itself/earnings";
const COST = "GET /by-itself/earnings/cost";
const BUDGET = {
  month_starts_at: "2027-01-01T00:00:00Z",
  month_ends_at: "2027-02-01T00:00:00Z",
  limit_usd: "20.00",
  spent_usd: "8.00",
  open_runs_usd: "0",
  left_usd: "12.00",
};

function open(saved: Saved, answers: Parameters<typeof serve>[0] = {}) {
  const api = serve({
    [SHOW]: saved,
    [COST]: cost(),
    "GET /lineups": [team(1), team(2, "openrouter:v/b"), aloneOf(3)],
    "GET /budget": BUDGET,
    ...answers,
  });
  render(<ByItself kind="earnings" />);
  return api;
}
const pill = (word: string) => screen.findByText(word, { selector: "[role=status] span" });
const button = (name: string | RegExp) => screen.findByRole("button", { name });

it("is off, and says what it would cost before anybody switches it on", async () => {
  const api = open(OFF);
  expect(await pill("Off")).toBeVisible();
  expect(await screen.findByText(/One run usually costs about \$0.31. No run costs more than \$0.80/)).toBeVisible();
  expect(screen.getByText(/3 reports are expected. Together that is usually about \$0.93, and at most \$2.40/)).toBeVisible();
  expect(await screen.findByText(/The monthly budget of \$20.00 has \$12.00 left\./)).toBeVisible();
  expect(screen.getByText(/picking the best of many teams afterwards would reward luck/)).toBeVisible();
  expect(screen.queryByText("Coming up")).toBeNull();

  api.set(SET, on());
  api.set(SHOW, on());
  await user.click(await button("Switch on"));
  expect(await pill("On")).toBeVisible();
  expect(api.sent(SET)).toEqual([{ is_on: true, team: 1, one_model: null, at_most_usd: "0.80" }]);
  expect(screen.getByText(/You agreed to at most \$0.80 for each run/)).toBeVisible();
  expect(await button("Switch off")).toHaveFocus();
});

it("offers saved teams only, and one model alone as an extra", async () => {
  const api = open(OFF, { "POST /lineups": aloneOf(3, "openrouter:v/b") });
  const select = await screen.findByLabelText("Which team");
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
    "Team 1, v/a via OpenRouter",
    "Team 2, v/b via OpenRouter",
  ]);
  await user.selectOptions(select, "2");
  expect(api.sent("POST /lineups")).toEqual([]); // Nothing is saved before it is wanted.
  api.set(COST, cost({ one_model_usual_usd: "0.05" }));
  await user.click(screen.getByRole("checkbox", { name: /Ask one model alone as well/ }));
  expect(await screen.findByText(/and one model alone about \$0.05 more/)).toBeVisible();
  expect(api.sent("POST /lineups")).toEqual([
    { name: "1 judge", agents: [{ role: "judge", model: "openrouter:v/b" }] },
  ]);
  api.set(SET, on());
  await user.click(await button("Switch on"));
  await waitFor(() => {
    expect(api.sent(SET)).toEqual([{ is_on: true, team: 2, one_model: 3, at_most_usd: "0.80" }]);
  });
});

it("changes the team only with a button of its own", async () => {
  const api = open(on());
  await user.selectOptions(await screen.findByLabelText("Which team"), "2");
  api.set(SET, on({ team: team(2, "openrouter:v/b") }));
  api.set(SHOW, on({ team: team(2, "openrouter:v/b") }));
  await user.click(await button("Use this from now on"));
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Use this from now on" })).toBeNull();
  });
  expect(api.sent(SET)).toMatchObject([{ team: 2 }]);
  await user.click(await button("Switch off"));
  expect(api.sent(SET).at(-1)).toEqual({ is_on: false, team: 2, one_model: null });
});

it("asks for a new amount if a run can cost more by now", async () => {
  const way = { reason: "dearer", text: "Dearer", agree_usd: "1.20" } as const;
  const api = open(on({ plan: [planned({ in_the_way: way })] }), { [SET]: on() });
  expect(await pill("Waiting")).toBeVisible();
  expect(screen.getByText(/can now cost up to \$1.20, more than the \$0.80 that you agreed to/)).toBeVisible();
  api.set(SHOW, on());
  await user.click(await button("Agree to $1.20"));
  expect(api.sent(SET)).toEqual([{ is_on: true, team: 1, one_model: null, at_most_usd: "1.20" }]);
  expect(await pill("On")).toBeVisible();
});

it("cannot be switched on without a budget, and leads to one", async () => {
  const api = open(OFF, {
    [COST]: cost({ refusal: { code: "no_budget", text: "There is no monthly budget. Set one first" } }),
    "GET /budget": { ...BUDGET, limit_usd: null, left_usd: "0" },
  });
  expect(await screen.findByText(/Not possible now: There is no monthly budget/)).toBeVisible();
  expect(await button("Switch on")).toHaveAttribute("aria-disabled", "true");
  await user.click(await button("Set a monthly budget"));
  expect(await screen.findByRole("dialog")).toBeVisible();
  expect(api.sent(SET)).toEqual([]);
});

it("says why it was refused", async () => {
  open(OFF, { [SET]: refuse(409, "Nothing has changed, because the price has risen") });
  await screen.findByText(/One run usually costs/);
  await user.click(await button("Switch on"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Nothing has changed, because the price has risen.");
});

it("marks a test team and asks for no amount", async () => {
  open(on({ team: team(1, "fake:steady"), at_most_usd: null }), {
    "GET /lineups": [team(1, "fake:steady")],
    [COST]: cost({ usual_usd: "0", at_most_usd: "0", week_usual_usd: "0", week_at_most_usd: "0", expected: 1 }),
  });
  expect(await screen.findByText("Test")).toBeVisible();
  expect(await screen.findByText(/Free, because these test agents make their answers up/)).toBeVisible();
  expect(screen.getByText("In the next 7 days, 1 report is expected.")).toBeVisible();
  expect(screen.queryByText(/agreed/)).toBeNull();
});

it("shows what comes, what ran and what was missed with the reason", async () => {
  const many = [2, 3, 4, 5, 6].map((id) => planned({ company_id: id, company: `Company ${String(id)}` }));
  open(
    on({
      plan: [
        planned({
          opens_at: "2020-01-01T00:00:00Z",
          in_the_way: { reason: "no_estimate", text: "x", agree_usd: null },
        }),
        ...many,
      ],
      diary: [
        entry({ made_up: true }),
        entry({ run_id: 4, one_model: true, status: "failed" }),
        missed({ company: "Off AG", at: "2027-01-07T10:00:00Z" }),
      ],
    }),
  );
  expect(await screen.findByText(/Due now/)).toBeVisible();
  expect(screen.getByText(/There is no estimate of the analysts to compare with/)).toBeVisible();
  expect(screen.queryByText(/Company 6/)).toBeNull();
  await user.click(await button("Show all 6 that come up"));
  expect(screen.getByText(/Company 6/).closest("li")).toHaveFocus();

  const link = screen.getAllByRole("link", { name: /Example AG, 2027-Q1/ });
  expect(link.map((one) => one.getAttribute("href"))).toEqual(["/?event=7&run=3", "/?event=7&run=4"]);
  expect(link[1]).toHaveTextContent("One model alone");
  const row = within(screen.getByText(/Off AG/).closest("li") as HTMLElement);
  expect(row.getByText("Missed")).toBeVisible();
  expect(row.getByText(/The app was off, or busy with others/)).toBeVisible();
});

it("still shows the diary once it is off", async () => {
  open({ ...OFF, team: team(1), diary: [entry()] });
  expect(await screen.findByText("Locked")).toBeVisible();
  expect(screen.queryByText("Coming up")).toBeNull();
});

it("leads to a first forecast if no team is saved", async () => {
  open(OFF, { "GET /lineups": [aloneOf(3)] });
  expect(await screen.findByRole("link", { name: "Start one forecast yourself" })).toHaveAttribute("href", "/");
  expect(screen.queryByRole("button", { name: "Switch on" })).toBeNull();
});

it("has both kinds on a page of the forecasts", async () => {
  serve({ [SHOW]: OFF, "GET /by-itself/price": OFF, "GET /lineups": [] });
  render(<ByItselfPage />);
  expect(await screen.findAllByText("Off")).toHaveLength(2);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Forecasts that start by themselves");
  expect(screen.getByRole("link", { name: "By itself" })).toHaveAttribute("aria-current", "page");
});

it("never shows a reason as code", () => {
  const reasons: NotStarted[] = ["no_estimate", "nothing_to_read", "no_close", "no_key", "no_budget",
    "budget_too_low", "dearer", "no_price", "reported", "moved", "not_running", "added_late"];
  for (const reason of reasons) expect(reasonText(reason, null)).toMatch(/^[A-Z].*\.$/);
  expect(reasonText("other", "Something odd with fake:steady")).toBe("Something odd with Test model.");
});
