import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ByItself as Saved, NotStarted } from "../api/types";
import { OFF, aloneOf, cost, entry, missed, on, planned, team } from "../test/byItself";
import { user } from "../test/page";
import { madeFrom } from "../test/teams";
import { refuse, serve } from "../test/server";
import { ByItself } from "./ByItself";
import { ByItselfPage } from "./ByItselfPage";
import { missedText, refusalText, waitingText } from "./words";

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
/** The element whose whole text this is, although some of it is strong */
const said = (text: string) =>
  screen.findByText((_, element) => element?.tagName === "P" && element.textContent === text);
const button = (name: string | RegExp) => screen.findByRole("button", { name });

it("is off, and says what it would cost before anybody switches it on", async () => {
  const api = open(OFF);
  expect(await pill("Off")).toBeVisible();
  expect(await said("One run: usually about $0.31, never more than $0.80.")).toBeVisible();
  expect(
    await said(
      "Next 7 days: 3 reports, usually about $0.93, at most $2.40. The monthly budget of $20.00 has $12.00 left.",
    ),
  ).toBeVisible();
  expect(screen.getByText(/Picking the best of many teams afterwards would only reward luck/)).toBeVisible();
  expect(screen.queryByText("What comes next")).toBeNull();
  expect(screen.queryByText(/what is due now/)).toBeNull();

  api.set(SET, on());
  api.set(SHOW, on());
  await user.click(await button("Switch on, at most $0.80 a run"));
  expect(await pill("On")).toBeVisible();
  expect(api.sent(SET)).toEqual([{ is_on: true, team: 1, one_model: null, at_most_usd: "0.80", seen: null }]);
  expect(screen.getByText(/You agreed to at most \$0.80 for each run/)).toBeVisible();
  expect(await button("Switch off")).toHaveFocus();
});

it("offers saved teams only, and one model alone as an extra", async () => {
  const api = open(OFF, { "POST /lineups": aloneOf(3, "openrouter:v/b") });
  const select = await screen.findByLabelText("Which team");
  expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
    "Team 1: v/a via OpenRouter, 1 judge. \u2068Team 1\u2069",
    "Team 2: v/b via OpenRouter, 1 judge. \u2068Team 2\u2069",
  ]);
  await user.selectOptions(select, "2");
  expect(api.sent("POST /lineups")).toEqual([]); // Nothing is saved before it is wanted.
  api.set(COST, cost({ one_model_usual_usd: "0.05" }));
  await user.click(screen.getByRole("checkbox", { name: /Ask one model alone as well/ }));
  expect(await screen.findByText(/to compare the two, usually for about \$0.05 each time. This is not for forecasts that you start yourself/)).toBeVisible();
  expect(api.sent("POST /lineups")).toEqual([
    { name: "1 judge", agents: [{ role: "judge", model: "openrouter:v/b" }] },
  ]);
  api.set(SET, on());
  await user.click(await button("Switch on, at most $0.80 a run"));
  await waitFor(() => {
    expect(api.sent(SET)).toEqual([{ is_on: true, team: 2, one_model: 3, at_most_usd: "0.80", seen: null }]);
  });
});

it("shows what the owner tells a team, and takes a told judge for a team", async () => {
  const told = { ...team(5), made_from: madeFrom({ lineup_id: 1 }) };
  const toldJudge = { ...aloneOf(4), name: "1 judge, with an instruction", made_from: madeFrom({ lineup_id: 3 }) };
  const lineups = [told, toldJudge, aloneOf(3), team(1)];
  const api = open(OFF, { "GET /lineups": lineups, "POST /lineups": aloneOf(3) });
  const select = await screen.findByLabelText("Which team");
  expect(within(select).getAllByRole("option").map((o) => o.getAttribute("value"))).toEqual(["5", "4", "1"]);
  expect(select).toHaveValue("1"); // A new version is only for whoever chooses it.
  expect(screen.queryByRole("group", { name: /comes from/ })).toBeNull();

  await user.selectOptions(select, "4");
  const words = "Name the <b>one-off</b> effects.";
  expect(within(screen.getByRole("group", { name: "Where team 4 comes from" })).getByText(words)).toBeVisible();
  await user.click(screen.getByRole("checkbox", { name: /Ask one model alone as well/ }));
  const running = on({ team: toldJudge, one_model: aloneOf(3), plan: [planned({ lineup_id: 4 })], diary: [entry({ lineup_id: 4 })] });
  api.set(SET, running);
  api.set(SHOW, running);
  await user.click(await button("Switch on, at most $0.80 a run"));
  // The plain judge is the model alone, never the one with the instruction.
  expect(api.sent(SET)).toEqual([{ is_on: true, team: 4, one_model: 3, at_most_usd: "0.80", seen: null }]);
  expect(await screen.findByText(/On since .* with team 4: 1 judge, with an instruction, .*one model alone after it/)).toBeVisible();
  expect(screen.getAllByText(/, team 4$/)).toHaveLength(2); // In the plan and in the diary.

  await user.selectOptions(select, "5"); // What is switched on goes on being shown.
  expect(screen.getAllByRole("group", { name: /comes from/ }).map((one) => one.getAttribute("aria-label"))).toEqual([
    "Where team 4 comes from",
    "Where team 5 comes from",
  ]);
});

it("changes the team only with a button of its own", async () => {
  const api = open(on());
  await user.selectOptions(await screen.findByLabelText("Which team"), "2");
  api.set(SET, on({ team: team(2, "openrouter:v/b") }));
  api.set(SHOW, on({ number: 2, team: team(2, "openrouter:v/b") }));
  await user.click(await button("Use this team from now on, at most $0.80 a run"));
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: /from now on/ })).toBeNull();
  });
  expect(api.sent(SET)).toMatchObject([{ team: 2, seen: 1 }]);
  await user.click(await button("Switch off"));
  expect(api.sent(SET).at(-1)).toEqual({ is_on: false, team: 2, one_model: null, seen: 2 });
});

it("asks for a new amount if a run can cost more by now", async () => {
  const way = { reason: "dearer", text: "Dearer", agree_usd: "1.20" } as const;
  const api = open(on({ plan: [planned({ in_the_way: way })] }), { [SET]: on() });
  expect(await pill("Needs you")).toBeVisible();
  expect(screen.getByText(/can now cost up to \$1.20, more than the \$0.80 that you agreed to/)).toBeVisible();
  const select = await screen.findByLabelText("Which team");
  await user.selectOptions(select, "2"); // Then that amount is not what this is about.
  expect(screen.queryByRole("button", { name: /Agree to/ })).toBeNull();
  await user.selectOptions(select, "1");
  api.set(SHOW, on({ number: 2 }));
  await user.click(await button("Agree to $1.20"));
  expect(api.sent(SET)).toEqual([{ is_on: true, team: 1, one_model: null, at_most_usd: "1.20", seen: 1 }]);
  expect(await pill("On")).toBeVisible();
});

it("cannot be switched on without a budget, and leads to one", async () => {
  const api = open(OFF, {
    [COST]: cost({ refusal: { code: "no_budget", text: "There is no monthly budget. Set one first" } }),
    "GET /budget": { ...BUDGET, limit_usd: null, left_usd: "0" },
  });
  expect(await screen.findByText("It cannot be switched on yet: there is no monthly budget.")).toBeVisible();
  expect(await button("Switch on")).toHaveAttribute("aria-disabled", "true");
  await user.click(await button("Set a monthly budget"));
  expect(await screen.findByRole("dialog")).toBeVisible();
  api.set("PUT /budget", BUDGET);
  api.set("GET /budget", BUDGET);
  api.set(COST, cost());
  await user.type(screen.getByLabelText(/Most the models may cost/), "20");
  await user.click(await button("Save"));
  expect(await button("Switch on, at most $0.80 a run")).toHaveFocus(); // The link is gone.
  expect(api.sent(SET)).toEqual([]);
});

it("replaces nothing that was switched somewhere else, and shows it", async () => {
  const text = "Nothing has changed, because this was switched somewhere else";
  const api = open(OFF, {
    [SET]: () => Response.json({ detail: text, code: "changed_elsewhere" }, { status: 409 }),
  });
  await user.selectOptions(await screen.findByLabelText("Which team"), "1");
  await button("Switch on, at most $0.80 a run");
  api.set(SHOW, on({ number: 5, team: team(2, "openrouter:v/b") }));
  await user.click(await button("Switch on, at most $0.80 a run"));
  expect(await screen.findByRole("alert")).toHaveTextContent(`${text}.`);
  expect(await screen.findByText(/^On since .* with team 2/)).toBeVisible();
  expect(screen.getByLabelText("Which team")).toHaveValue("2"); // Not the choice from before
  expect(screen.queryByRole("button", { name: /from now on/ })).toBeNull();

  api.set(SET, OFF);
  await user.click(await button("Switch off"));
  expect(api.sent(SET).map((body) => (body as { seen: number | null }).seen)).toEqual([null, 5]);
});

it("says that a dropped team is still switched on", async () => {
  const dropped = { ...team(2, "openrouter:v/b"), dropped: true };
  open(on({ team: dropped }), { "GET /lineups": [dropped, team(1)] });
  expect(
    await said("You dropped this team in the Lab. It still starts by itself until you switch it off."),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "Lab" })).toHaveAttribute("href", "/lab");
  const select = screen.getByLabelText("Which team");
  expect(select).toHaveValue("2"); // That is how it is, and no suggestion.
  expect(within(select).getByRole("option", { name: /^Team 2, dropped: / })).toBeVisible();
});

it("suggests a team that can run and was not dropped", async () => {
  const claude = team(4, "anthropic:claude-opus-5-6");
  const dropped = { ...team(3, "openrouter:v/b"), dropped: true };
  const lineups = { "GET /lineups": [claude, dropped, team(2, "openrouter:v/b"), team(1)] };
  for (const [last, connected, suggested] of [
    [null, ["fake", "openrouter"], "2"],
    [null, ["fake", "anthropic"], "4"],
    [null, ["fake"], "4"], // Nobody can, so the newest says what is missing.
    [team(1), ["openrouter"], "1"],
    [claude, ["openrouter"], "2"],
    [dropped, ["openrouter"], "2"],
    [null, refuse(500, "Not known"), "4"],
  ] as const) {
    open({ ...OFF, team: last }, { ...lineups, "GET /providers/connected": connected });
    expect(await screen.findByLabelText("Which team")).toHaveValue(suggested);
    cleanup();
  }
});

it("names whose key is missing, and how to connect it", async () => {
  const text = "No API key is set for: anthropic";
  open(OFF, { [COST]: cost({ refusal: { code: "no_key", text } }) });
  expect(await screen.findByText("It cannot be switched on yet: the key for Claude is missing.")).toBeVisible();
  await user.click(await button("How to connect it"));
  expect(await screen.findByRole("dialog")).toBeVisible();
  cleanup();
  open(on({ plan: [planned({ in_the_way: { reason: "no_key", text, agree_usd: null } })] }));
  expect((await screen.findAllByText(/The key for Claude is missing\./))[0]).toBeVisible();
  expect(await button("How to connect it")).toBeVisible();
  expect(refusalText({ code: "no_key", text: `${text}, openrouter` })).toBe(
    "It cannot be switched on yet: the keys for Claude and OpenRouter are missing.",
  );
});

it("says why it was refused", async () => {
  open(OFF, { [SET]: refuse(409, "Nothing has changed, because the price has risen") });
  await user.click(await button("Switch on, at most $0.80 a run"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Nothing has changed, because the price has risen.");
});

it("marks a test team and asks for no amount", async () => {
  open(on({ team: team(1, "fake:steady"), at_most_usd: null }), {
    "GET /lineups": [team(1, "fake:steady")],
    [COST]: cost({ usual_usd: "0", at_most_usd: "0", week_usual_usd: "0", week_at_most_usd: "0", expected: 1 }),
  });
  expect(await screen.findByText("Test")).toBeVisible();
  expect(await screen.findByText(/Free, because these test agents make their answers up/)).toBeVisible();
  expect(screen.getByText("Next 7 days: 1 report.")).toBeVisible();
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
        missed({ company: "Late AG", missed_because: "no_estimate" }),
      ],
    }),
  );
  expect(await pill("On")).toBeVisible(); // An estimate can still come in by itself.
  const waiting = within((await screen.findByText(/Can start now, until 22 Apr 2099/)).closest("li") as HTMLElement);
  expect(waiting.getByText("Not yet")).toBeVisible();
  expect(waiting.getByRole("link", { name: "Add the estimate" })).toHaveAttribute("href", "/reports?event=7");
  expect(screen.getByText(/There is no estimate of the analysts to compare with/)).toBeVisible();
  expect(screen.queryByText(/Company 6/)).toBeNull();
  await user.click(await button("Show all 6"));
  expect(screen.getByText(/Company 6/).closest("li")).toHaveFocus();

  const link = screen.getAllByRole("link", { name: "Example AG, 2027-Q1" });
  expect(link.map((one) => one.getAttribute("href"))).toEqual(["/?event=7&run=3", "/?event=7&run=4"]);
  expect(link[1]?.closest("p")).toHaveTextContent("Example AG, 2027-Q1 One model alone");
  const row = within(screen.getByText(/Off AG/).closest("li") as HTMLElement);
  expect(row.getByText("Missed")).toBeVisible();
  const late = within(screen.getByText(/Late AG/).closest("li") as HTMLElement);
  expect(late.getByText(/When it was last tried, there was no estimate/)).toBeVisible();
  expect(late.getByRole("link")).toHaveTextContent("See the report"); // Too late to add one.
  expect(row.getByText(/The app was off, or busy with others/)).toBeVisible();
  expect(row.getByText(/^Until 7 Jan/)).toBeVisible();
  expect(row.getByRole("link", { name: "See the report" })).toBeVisible();
});

it("still shows the diary once it is off", async () => {
  open({ ...OFF, team: team(1), diary: [entry()] });
  expect(await screen.findByText("Locked")).toBeVisible();
  expect(screen.queryByText("What comes next")).toBeNull();
});

it("leads to a first forecast if no team is saved", async () => {
  open(OFF, { "GET /lineups": [aloneOf(3)] });
  expect(await screen.findByRole("link", { name: "Start one forecast yourself" })).toHaveAttribute("href", "/");
  expect(screen.queryByRole("button", { name: "Switch on" })).toBeNull();
});

it("has both kinds on a page of the forecasts", async () => {
  const lookBack = { is_on: true, model: "openrouter:v/a", since: "2027-01-01T10:00:00Z", at_most_usd: "0.40", problem: null };
  serve({ [SHOW]: OFF, "GET /by-itself/price": OFF, "GET /lineups": [], "GET /looking-back/switch": lookBack });
  render(<ByItselfPage />);
  expect(await screen.findAllByText("Off")).toHaveLength(2);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Forecasts that start by themselves");
  expect(screen.getByRole("link", { name: "By itself" })).toHaveAttribute("aria-current", "page");
  expect(await said("Look back by itself is on as well, so each forecast that gets a result can also cost a look back of at most $0.40.")).toBeVisible();
});

it("says what has become of a run without a forecast, and until when there is time", async () => {
  const until = "2099-12-28T04:30:00Z";
  open(
    on({
      diary: [
        entry({ status: "failed", text: "the budget of $2 is reached", try_until: until }),
        entry({ run_id: 4, company: "Two AG", status: "cancelled", by_hand: true, try_until: until }),
        entry({ run_id: 5, company: "Three AG", status: "failed", by_hand: true, text: "A fault" }),
      ],
    }),
  );
  const row = async (name: RegExp) => (await screen.findByRole("link", { name })).closest("li") as HTMLElement;
  const failed = await row(/Example AG/);
  expect(failed).toHaveTextContent(
    /The budget of \$2 is reached. It is not tried again by itself. You can start it yourself until 28 Dec 2099/,
  );
  expect(within(failed).getByRole("link", { name: "start it yourself" })).toHaveAttribute("href", "/?event=7");
  expect(await row(/Two AG/)).toHaveTextContent(
    /You started this one yourself. It was cancelled, so there is no forecast. You can start it yourself until/,
  );
  expect(await row(/Three AG/)).toHaveTextContent(/It failed, so there is no forecast.$/);
});

it("leads to the page of a share as long as its question is not asked", async () => {
  serve({
    "GET /by-itself/price": on({
      plan: [planned({ subject_id: null, period: null, in_the_way: { reason: "no_close", text: "x", agree_usd: null } })],
      diary: [missed({ subject_id: null, period: null, missed_because: "not_running" })],
    }),
    "GET /by-itself/price/cost": cost(),
    "GET /lineups": [team(1)],
    "GET /budget": BUDGET,
  });
  render(<ByItself kind="price" />);
  expect(await screen.findByRole("link", { name: "Get the closing price" })).toHaveAttribute("href", "/?share=1&in=week");
  expect(screen.getByRole("link", { name: "Ask it yourself" })).toHaveAttribute("href", "/?share=1&in=week");
  expect(screen.getByText(/The app was off, or busy with others/)).toBeVisible();
  expect(screen.getByText(/Without news, the agents read the past share prices alone/)).toBeVisible();
});

it("says that what is due now starts soon", async () => {
  open(OFF, { [COST]: cost({ due_now: true }) });
  expect(await screen.findByText(/what is due now starts within a few minutes/)).toBeVisible();
});

it("waits for room in the monthly budget, with the way to it", async () => {
  open(on({ plan: [planned({ in_the_way: { reason: "budget_too_low", text: "x", agree_usd: null } })] }));
  expect(await pill("Needs you")).toBeVisible();
  expect(screen.getByText("A forecast is waiting. There is no room for it in the monthly budget.")).toBeVisible();
  expect(await button(/This month \$8.00 of \$20.00/)).toBeVisible();
});

it("goes by keyboard from the team to the checkbox and then to the buttons", async () => {
  open(OFF);
  await button("Switch on, at most $0.80 a run");
  await user.tab();
  expect(screen.getByLabelText("Which team")).toHaveFocus();
  await user.tab();
  expect(screen.getByRole("checkbox")).toHaveFocus();
  await user.tab();
  expect(await button(/Switch on/)).toHaveFocus();
});

it("never shows a reason as code", () => {
  const reasons: NotStarted[] = ["no_estimate", "nothing_to_read", "no_close", "no_key", "no_budget",
    "budget_too_low", "dearer", "no_price", "reported", "moved", "not_running", "added_late"];
  for (const reason of reasons) {
    expect(waitingText(reason, null)).toMatch(/^[A-Z][^_]*\.$/);
    expect(missedText(reason, null)).toMatch(/^[A-Z][^_]*\.$/);
  }
  expect(waitingText("other", "something odd with fake:steady")).toBe("Something odd with Test model.");
  expect(missedText("other", "something odd")).toBe("When it was last tried: Something odd.");
  expect(refusalText({ code: "no_key", text: "No API key" })).toBe(
    "It cannot be switched on yet: the key for one of the models is missing.",
  );
  expect(refusalText({ code: "over_run_budget", text: "this run costs too much" })).toBe(
    "It cannot be switched on yet. This run costs too much.",
  );
});
