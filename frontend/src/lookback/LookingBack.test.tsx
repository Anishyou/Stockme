import { act, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { LookBacks } from "../api/types";
import type { Version } from "../reports/versions";
import { RUNNING, cost, lookBack, lookBacks } from "../test/lookBacks";
import { user } from "../test/page";
import { WRONG, locked, reportRun, scoredRun } from "../test/reports";
import { refuse, serve } from "../test/server";
import { LookingBack } from "./LookingBack";

const OPUS = "anthropic:claude-opus-5-6";
const SUBJECT = "GET /looking-back/subjects/7";
const COST = "GET /looking-back/forecasts/5/cost";
const START = "POST /looking-back/forecasts/5";

const run = reportRun({
  ...scoredRun(WRONG),
  agents: reportRun().agents.map((agent) => ({ ...agent, model: OPUS })),
});
const version: Version = {
  key: "1:1",
  label: "Team 1",
  name: "Three judges",
  fake: false,
  alone: false,
  counting: {
    eps_beat: { run, forecast: locked("eps_beat") },
    beats_index: { run, forecast: locked("beats_index") },
  },
  run,
};

function open(own: LookBacks[], answers: Parameters<typeof serve>[0] = {}) {
  const api = serve({ [SUBJECT]: own, [COST]: cost(), ...answers });
  render(<LookingBack id={7} version={version} news="1" />);
  return api;
}
const section = async () => within(await screen.findByRole("region", { name: "Looking back" }));
const start = () => screen.findByRole("button", { name: "Look back" });

afterEach(() => {
  vi.useRealTimers();
});

it("names the cost before it starts, then shows its progress and what came of it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = open([lookBacks()], { [START]: RUNNING });
  const page = await section();
  expect(await page.findByText("It usually costs about $0.24, and at most $0.99.")).toBeVisible();
  // Its judges' model is proposed.
  expect(page.getByLabelText("Which model looks back")).toHaveValue(OPUS);

  api.set(SUBJECT, [lookBacks({ running: RUNNING })]);
  await user.click(await start());
  expect(await page.findByText(/An agent is looking back/)).toBeVisible();
  // With the limit that was seen, so that nobody pays more than that.
  expect(api.sent(START)).toEqual([{ model: OPUS, at_most_usd: "0.98100000" }]);
  expect(page.queryByRole("button", { name: "Look back" })).toBeNull();
  expect(document.activeElement).toContainElement(page.getByText(/An agent is looking back/));

  api.set(SUBJECT, [lookBacks({ newest: lookBack() })]);
  await act(() => vi.advanceTimersByTimeAsync(3100));
  expect(await page.findByText("It could not be known at the lock")).toBeVisible();
  expect(page.queryByText(/An agent is looking back/)).toBeNull();
});

it("shows what a model wrote as text, with what each point rests on", async () => {
  open([lookBacks({ newest: lookBack() })]);
  const page = await section();
  expect(await page.findByText("A <b>tax refund</b> decided it.")).toBeVisible();
  expect(page.getByText(/Claim of the bull agent/)).toHaveTextContent("“Sales rise” Known before the lock: Q4 statement");
  expect(page.getByRole("link", { name: /Q4 statement/ })).toHaveAttribute("href", "https://example.com/q4");
  expect(page.queryByRole("link", { name: /Q1 statement/ })).toBeNull();
  expect(page.getByText(/Published after the lock/)).toHaveTextContent("Q1 statement");
  expect(page.getByText(/^By Claude Opus 5.6/)).toHaveTextContent(
    "It cost $0.31. It read 3 documents from after the lock. 1 point was left out, because it named no known source or was one too many.",
  );
  expect(page.getByText(/An idea for the judges/).closest("p")).toHaveTextContent("Ask about taxes.");
  expect(page.getByText(/It changes nothing by itself/)).toBeVisible();
  expect(page.getByRole("link", { name: "Sort it in the Lab" })).toHaveAttribute("href", "/lab#looking-back");
  expect(page.getByText("Main reason")).toBeVisible();
  expect(page.queryByText(/later news is missing/)).toBeNull();
});

it("says why it failed and what that cost, and offers another try", async () => {
  const failed = lookBack({ status: "failed", error: "The service restarted", cost_usd: "0.98", cost_known: false });
  open([lookBacks({ failed })]);
  const page = await section();
  expect(await page.findByText(/did not work/)).toBeVisible();
  expect(page.getByText(/The service restarted/)).toHaveTextContent(
    "Its exact cost is not known, so the most it could cost, $0.98, was taken from the monthly budget.",
  );
  expect(await start()).toBeVisible();
});

it("says why it cannot start, and does not start then", async () => {
  const api = open([lookBacks()], {
    [COST]: cost({
      refusal: {
        text: "This look back may cost up to $0.981, but only $0.40 is left",
        code: "budget_too_low",
        shortage: { limit_usd: "20.00", left_usd: "0.40000000", needed_usd: "0.98100000" },
        agree_usd: null,
      },
    }),
  });
  expect(
    await screen.findByText("Not possible now: the monthly budget of $20.00 has $0.40 left, and this can cost up to $0.99."),
  ).toBeVisible();
  expect(screen.queryByText(/It usually costs/)).toBeNull();
  await user.click(await start());
  expect(api.sent(START)).toEqual([]);
});

it("says why a model cannot do it, instead of its cost", async () => {
  const refusal = { text: "No API key is set for Anthropic", code: "no_key" as const, shortage: null, agree_usd: null };
  open([lookBacks()], { [COST]: cost({ usual_usd: null, at_most_usd: null, refusal }) });
  expect(await screen.findByText("Not possible with this model: no API key is set for Anthropic.")).toBeVisible();
  expect(screen.queryByText("Working out the cost.")).toBeNull();
});

it("keeps the reason and the focus if another tab was faster", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = open([lookBacks()], { [START]: refuse(409, "Somebody is looking back on this one already") });
  const page = await section();
  await page.findByText(/It usually costs/);
  api.set(SUBJECT, [lookBacks({ running: RUNNING })]);
  await user.click(await start());
  expect(await page.findByText(/An agent is looking back/)).toHaveTextContent("You can leave this page.");
  expect(page.getByRole("alert")).toHaveTextContent("Somebody is looking back on this one already.");
  expect(document.activeElement).toContainElement(page.getByRole("alert"));
  // Once that one has ended, there is nothing left to explain.
  api.set(SUBJECT, [lookBacks({ newest: lookBack() })]);
  await act(() => vi.advanceTimersByTimeAsync(3100));
  expect(await page.findByText("It could not be known at the lock")).toBeVisible();
  expect(page.queryByRole("alert")).toBeNull();
});

it("asks for the cost again if the price has risen", async () => {
  const api = open([lookBacks()], { [START]: refuse(409, "Nothing has started, because the price has risen") });
  await screen.findByText(/It usually costs/);
  api.set(COST, cost({ at_most_usd: "1.20000000" }));
  await user.click(await start());
  expect(await screen.findByRole("alert")).toHaveTextContent("the price has risen.");
  expect(await screen.findByText(/and at most \$1.20/)).toBeVisible();
  await user.click(await start());
  expect(api.sent(START).at(-1)).toEqual({ model: OPUS, at_most_usd: "1.20000000" });
});

it("tells what the service says if somebody else was faster", async () => {
  const api = open([lookBacks()], { [START]: refuse(409, "Somebody is looking back on this one already") });
  await screen.findByText(/It usually costs/);
  const before = api.sent(SUBJECT).length;
  await user.click(await start());
  expect(await screen.findByRole("alert")).toHaveTextContent("Somebody is looking back on this one already.");
  await waitFor(() => {
    expect(api.sent(SUBJECT).length).toBeGreaterThan(before);
  });
});

it("keeps one about an earlier result, and says so", async () => {
  open([lookBacks({ earlier: [lookBack({ about_earlier_result: true, explanation: "Old words." })] })]);
  const page = await section();
  await user.click(await page.findByText("Earlier answers (1)"));
  expect(page.getByText("Old words.")).toBeVisible();
  expect(page.getByText(/before it was corrected/)).toBeVisible();
  expect(await start()).toBeVisible();
});

it("asks for no cost of another one until somebody wants it", async () => {
  const api = open([lookBacks({ newest: lookBack({ model: "fake:steady", made_up: true, idea: null }) })]);
  const page = await section();
  expect(await page.findByText("Test")).toBeVisible();
  expect(api.sent(COST)).toEqual([]);
  await user.click(page.getByText("Look back again"));
  expect(await page.findByText(/It usually costs/)).toBeVisible();
  await user.selectOptions(page.getByLabelText("Which model looks back"), "fake:steady");
  expect(await page.findByText(/Free, because a test model makes its answer up/)).toBeVisible();
  expect(page.getByText(/For a real forecast, that only shows how it looks/)).toBeVisible();
});

it("has a part for each question that has something to say, and none without a result", async () => {
  const other = lookBacks({ forecast_id: 6, question: "beats_index", newest: lookBack({ id: 2, idea: null }) });
  open([lookBacks({ newest: lookBack() }), other, lookBacks({ run_id: 99, forecast_id: 8 })]);
  const page = await section();
  expect(page.getAllByRole("heading", { level: 3 }).map((title) => title.textContent)).toEqual([
    "The estimate: wrong call",
    "The index: too close to call", // 50%
  ]);
});

it("names the verdict by the same rule as the result above it", async () => {
  const near = { ...version, counting: { eps_beat: { run, forecast: { ...locked("eps_beat"), median: "0.52" } } } };
  serve({ [SUBJECT]: [lookBacks()], [COST]: cost() });
  render(<LookingBack id={7} version={near} news="1" />);
  expect(await screen.findByRole("heading", { name: "The estimate: too close to call" })).toBeVisible();
});

it("says why the other question has none", async () => {
  const other = lookBacks({
    forecast_id: 6,
    question: "beats_index",
    call: null,
    cannot: "The result is not recorded yet",
  });
  open([lookBacks({ newest: lookBack({ call: "right" }) }), other]);
  const page = await section();
  expect(await page.findByRole("heading", { name: "The index" })).toBeVisible();
  expect(page.getByText("The result is not recorded yet.")).toBeVisible();
});

it("names the agent that compares the reports like the others", async () => {
  const idea = { change: "Weigh what is gone.", agent: "changes", effect: "Fewer slips.", decision: "undecided" as const };
  open([lookBacks({ newest: lookBack({ idea }) })]);
  expect((await section()).getByText(/changes agent/)).toBeVisible();
});

it("tells of a replaced answer why, and leads nowhere from its idea", async () => {
  const idea = { change: "Ask twice.", agent: "judge", effect: "Fewer slips." };
  open([
    lookBacks({
      newest: lookBack({ id: 3, idea: { ...idea, decision: "worth_testing" } }),
      earlier: [
        lookBack({ id: 4, made_up: true, model: "fake:steady", idea: null }),
        lookBack({ id: 2, idea: { ...idea, decision: "dropped" } }),
        lookBack({ id: 1, day_was_over: false, by_itself: true }),
      ],
    }),
  ]);
  const page = await section();
  await user.click(await page.findByText("Earlier answers (3)"));
  expect(page.getByText("By a test model, which never replaces a real one.")).toBeVisible();
  expect(page.getAllByText("Replaced by a newer answer.")).toHaveLength(2);
  expect(page.getByText("You dropped it in the Lab.")).toBeVisible();
  expect(page.getByText(/later news is missing/)).toBeVisible();
  expect(page.getByText(/, started by itself, /)).toBeVisible();
  // Only the one that counts has a link.
  expect(page.getAllByRole("link", { name: /the Lab/ })).toHaveLength(1);
  expect(page.getByText(/You marked it worth testing in/)).toHaveTextContent("You marked it worth testing in the Lab.");
});

it("leads from a test to the tests in the Lab", async () => {
  open([lookBacks({ made_up: true, newest: lookBack({ made_up: true }) })]);
  expect(await screen.findByRole("link", { name: "Sort it in the Lab" })).toHaveAttribute(
    "href",
    "/lab#looking-back-tests",
  );
});

it("closes the points at first on a phone", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(max-width: 600px)",
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  open([lookBacks({ newest: lookBack() })]);
  const page = await section();
  const fold = await page.findByText("What it rests on (2)");
  expect(page.getByText("Sales did rise.")).not.toBeVisible();
  await user.click(fold);
  expect(page.getByText("Sales did rise.")).toBeVisible();
});

it("is not there as long as nothing is scored", async () => {
  const api = open([lookBacks({ call: null, cannot: "The result is not known yet" })]);
  await waitFor(() => {
    expect(api.sent(SUBJECT)).toHaveLength(1);
  });
  await act(async () => {
    await Promise.resolve();
  });
  expect(screen.queryByRole("region", { name: "Looking back" })).toBeNull();
});
