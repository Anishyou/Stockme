import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { ScoredVersion } from "../api/types";
import {
  UNSCORED,
  beside,
  calibration,
  comparison,
  duel,
  entry,
  leaderboard,
  lineup,
  scoreboard,
  version,
} from "../test/labSamples";
import { source } from "../test/reports";
import { serve } from "../test/server";
import { LabPage } from "./LabPage";

/** The Lab, when it is about the share price */
const user = userEvent.setup();
const ALL = { during_trading: 0, closes_missing: 0 };
const TEAM = version(1, "Current team", { without_base_rate: ALL });
const NEW = version(2, "New version", { without_base_rate: ALL });
const WEEK = "question=closes_above&horizon=week&level=last_close";

function open(versions: ScoredVersion[], answers: Parameters<typeof serve>[0] = {}, address = `/lab?${WEEK}`) {
  window.history.replaceState(null, "", address);
  const [first = NEW, second = TEAM] = versions;
  const api = serve({
    "GET /lab/scoreboard": scoreboard(...versions),
    "GET /lineups": versions.map((v) => ({ ...lineup(1, "openrouter:v/a"), id: v.lineup_id })),
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/a"), entry("openrouter:v/b")]),
    "GET /lab/compare": duel(first, second),
    "GET /lab/beside": beside(first),
    "GET /lab/calibration": calibration(first, { 6: [28, 0.66, 0.61] }),
    ...answers,
  });
  render(<LabPage />);
  return api;
}
const headline = (text: string) =>
  waitFor(() => {
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(text);
  });
const part = (name: string | RegExp) => screen.getByRole("region", { name });

it("chooses the kind of question, how far ahead and which price to beat", async () => {
  const api = open([TEAM], { [`GET /lab/scoreboard?${WEEK}`]: scoreboard() }, "/lab?question=eps_beat&first=1%3A1");
  await headline("Undecided: Current team is not proven better than the past average");
  expect(screen.queryByRole("group", { name: "How far ahead" })).toBeNull();

  await user.click(screen.getByRole("button", { name: "Share price" }));
  await headline("No forecasts yet");
  // Versions of the reports are not taken along.
  expect(window.location.search).toBe(`?${WEEK}`);
  expect(part("What it takes")).toHaveTextContent("The closing price follows.");
  expect(part("What will appear here")).toHaveTextContent("30 shared results from 3 calendar months");

  api.set("GET /lab/scoreboard?question=closes_above&horizon=quarter&level=chosen", scoreboard(TEAM));
  await user.click(screen.getByRole("button", { name: "Three months" }));
  await user.click(screen.getByRole("button", { name: "Above a chosen price" }));
  await headline("Undecided: Current team is not proven better than the price alone");
  expect(window.location.search).toBe("?question=closes_above&horizon=quarter&level=chosen");
});

it("measures against the price alone, and never speaks of reports or past averages", async () => {
  open([NEW, TEAM]);
  await headline("Undecided: New version or Current team could be better");
  const error = part(/ against the price alone$/);
  expect(part("Our agents against the others")).toHaveTextContent(
    "The price alone is a plain calculation. It knows the last close before the lock",
  );
  expect(error).toHaveTextContent("0.2 betterThe price alone0.2 worse".replaceAll("0.2", "0.05"));
  expect(screen.getByRole("main")).not.toHaveTextContent(/base rate|past average|report|season|events/i);
  expect(screen.getByRole("main")).toHaveTextContent("spread over new calendar months and not all from one");
});

it("counts what cannot be compared, in plain words", async () => {
  const some = version(1, "Current team", {
    events: 42,
    base_rate: { mean_brier: 0.2, comparison: comparison({ shared_events: 30, mean_difference: -0.024 }) },
    without_base_rate: { during_trading: 11, closes_missing: 1 },
  });
  open([some]);
  await headline("Undecided: Current team is not proven better than the price alone");
  expect(screen.getByRole("main")).toHaveTextContent("Only 30 of them can be compared with the price alone. There its error is 0.024 lower than that.");
  expect(part(/ against the price alone$/)).toHaveTextContent("30 of 42 questions compared");
  // On those 30, and not on all 42: 0.200 - 0.024 = 0.176
  expect(screen.getByRole("button", { name: /^Current team: error 0\.176, 0\.024 lower than the price alone/ })).toBeVisible();
  const [, row] = within(screen.getByRole("table", { name: /^Error of each version/, hidden: true })).getAllByRole("row", { hidden: true });
  expect(row).toHaveTextContent(/300\.1760\.200−0\.024.*420\.181/);
  const left = part("What the scores leave out");
  expect(left).toHaveTextContent("11 forecasts locked during trading hours");
  expect(left).toHaveTextContent("1 forecast had too few closing prices stored");
});

it("still shows a version that has nothing to be compared with", async () => {
  open([version(1, "Current team", { events: 3, base_rate: null, without_base_rate: { during_trading: 3, closes_missing: 0 } })]);
  await headline("Too early to say how good Current team is");
  expect(screen.getByRole("main")).toHaveTextContent("has an error of 0.181 after 3 results. It cannot be compared with the price alone: all its forecasts locked during trading hours");
  expect(part(/ against the price alone$/)).toHaveTextContent("1 version has scores, but none that can be compared with the price alone.");
});

it.each([
  [0, "each time the exchange opened or closed between the two locks, so the later one could know more"],
  [40, "5 questions left out here, because the exchange opened or closed between the two locks, so the later one could know more."],
])("says that a later lock is not compared: %i shared", async (shared, text) => {
  const none = { verdict: "not_enough_data", mean_difference: null, interval: null, no_interval_because: "Shared events: 0. At least 30 are needed" } as const;
  open([NEW, TEAM], {
    "GET /lab/compare": duel(NEW, TEAM, {
      different_sessions: 5,
      comparison: comparison({ shared_events: shared, ...(shared === 0 && none) }),
    }),
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/a"), entry("openrouter:v/b")], { shared_events: shared, different_sessions: 5 }),
  });
  await waitFor(() => {
    expect(part("Compare two versions")).toHaveTextContent(text);
  });
  expect(part("Model leaderboard")).toHaveTextContent(/the exchange opened or closed between the(ir)? locks/);
  expect(within(part("Model leaderboard")).getByRole("columnheader", { name: "Cost per question" })).toBeVisible();
});

it("does not ask anybody to record a closing price", async () => {
  open([version(1, "Team", { ...UNSCORED, missing: 2 })]);
  await headline("Nothing is scored yet");
  expect(screen.queryByText(/without a result, although/)).toBeNull();
  expect(part("What the scores leave out")).toHaveTextContent(
    "Closing price missingThe day is over, but its closing price is not stored yet. It follows.",
  );
});

it("does not promise a closing price while its source is not connected", async () => {
  open([version(1, "Team", { ...UNSCORED, missing: 2 })], {
    "GET /sources": [source({ name: "eodhd-prices" })],
  });
  await headline("Nothing is scored yet");
  const takes = part("What it takes");
  await waitFor(() => {
    expect(takes).toHaveTextContent("But the closing price cannot arrive yet, because no price service is connected.");
  });
  expect(part("What the scores leave out")).toHaveTextContent("It cannot arrive yet, because no price service is connected.");
  expect(document.body).not.toHaveTextContent("comes by itself");
  await user.click(within(takes).getByRole("button", { name: "How to connect it" }));
  expect(screen.getByRole("dialog", { name: "Connect EODHD" })).toHaveTextContent("EODHD_API_KEY=");
});
