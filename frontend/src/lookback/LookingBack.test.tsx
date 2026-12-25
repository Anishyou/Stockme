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
  expect(api.sent(START)).toEqual([{ model: OPUS }]);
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
    "It cost $0.31. It read 3 documents from after the lock. 1 point without a known source was left out.",
  );
  expect(page.getByText(/An idea for the judges/).closest("p")).toHaveTextContent("Ask about taxes.");
  expect(page.getByRole("link", { name: "Decide in the Lab" })).toHaveAttribute("href", "/lab#looking-back");
});

it("says why it failed and what that cost, and offers another try", async () => {
  const failed = lookBack({ status: "failed", error: "The service restarted", cost_usd: "0.98", cost_known: false });
  open([lookBacks({ failed })]);
  const page = await section();
  expect(await page.findByText(/did not work/)).toBeVisible();
  expect(page.getByText(/The service restarted/)).toHaveTextContent(
    "It counts with $0.98, because its exact cost is not known.",
  );
  expect(await start()).toBeVisible();
});

it("says why it cannot start, and does not start then", async () => {
  const api = open([lookBacks()], {
    [COST]: cost({ refusal: "No monthly budget is set, so only free fake agents can run" }),
  });
  expect(await screen.findByText(/No monthly budget is set/)).toBeVisible();
  await user.click(await start());
  expect(api.sent(START)).toEqual([]);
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
  await user.click(await page.findByText("Earlier ones (1)"));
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
    "The estimate",
    "The index",
  ]);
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
