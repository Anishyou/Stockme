import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { Comparison, LeftOut, ScoredVersion } from "../api/types";
import {
  TOO_LITTLE,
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
import { later, refuse, serve } from "../test/server";
import { preferReducedMotion } from "../test/setup";
import { LabPage } from "./LabPage";

const user = userEvent.setup();
const TEAM = version(1, "Current team");
const NEW = version(2, "New version");
const REAL = lineup(1, "openrouter:v/a");
const SAID = { 6: [28, 0.66, 0.61], 8: [4, 0.84, 1] } satisfies Parameters<typeof calibration>[1];

/** A Lab with these versions, the newest first */
// The Lab opens on share prices, and most of this is about reports.
beforeEach(() => {
  window.history.replaceState(null, "", "/lab?question=eps_beat");
});

function open(versions: ScoredVersion[], answers: Parameters<typeof serve>[0] = {}) {
  const [first = NEW, second = TEAM] = versions;
  const api = serve({
    "GET /lab/scoreboard": scoreboard(...versions),
    "GET /lineups": versions.map((v) => ({ ...REAL, id: v.lineup_id })),
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/a"), entry("openrouter:v/b")]),
    "GET /lab/compare": duel(first, second),
    "GET /lab/beside": beside(first),
    "GET /lab/calibration": calibration(first, SAID),
    ...answers,
  });
  render(<LabPage />);
  return api;
}

/** A version whose forecasts were all left out, for these reasons */
const leftOut = (reasons: Partial<LeftOut>) =>
  version(1, "Team", { ...UNSCORED, left_out: { ...TEAM.left_out, ...reasons } });

const BETTER = { verdict: "first_better", mean_difference: -0.024, interval: { low: -0.04, high: -0.008 } } as const;
const WORSE = { verdict: "second_better", mean_difference: 0.024, interval: { low: 0.008, high: 0.04 } } as const;

/** A version that did like this against the past average */
const against = (id: number, name: string, change: Partial<Comparison>, events = 42) =>
  version(id, name, { events, base_rate: { mean_brier: 0.205, comparison: comparison(change) } });

const headline = async (text: string) => {
  await waitFor(() => {
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(text);
  });
};
const part = (name: string) => within(screen.getByRole("region", { name }));
const page = () => screen.getByRole("main");

it("explains what will appear while there is nothing", async () => {
  open([]);
  await headline("No forecasts yet");
  expect(part("What it takes").getByRole("link", { name: "Ask" })).toHaveAttribute("href", "/");
  expect(part("What it takes").getByRole("link", { name: "Forecasts" })).toHaveAttribute("href", "/reports");
  expect(part("What will appear here").getByText(/30 shared results/)).toBeVisible();
  expect(screen.queryByText("What the scores leave out")).toBeNull();
});

it("asks for results that are missing before anything is scored", async () => {
  open([version(1, "Team", { ...UNSCORED, missing: 2 })]);
  await headline("Nothing is scored yet");
  expect(screen.getByText(/^2 forecasts without a result, although the report is out/)).toBeVisible();
  expect(part("What the scores leave out").getByText("Result missing", { selector: "dt" }).closest("div")).toHaveTextContent("2");
  expect(screen.queryByRole("heading", { name: / against the past average$/ })).toBeNull();
});

it.each([
  [{}, "There are runs, but none of them has locked a forecast"],
  [{ not_reported_yet: 2, result_missing: 1 }, "none of them has a result to be measured against"],
  [{ not_reported_yet: 2, locked_late: 1 }, "none of them could be scored. The reasons stand below."],
  [{ does_not_match: 1 }, "none of them could be scored. The reasons stand below."],
])("says why nothing is scored: %o", async (reasons, text) => {
  open([leftOut(reasons)]);
  await headline("Nothing is scored yet");
  expect(page()).toHaveTextContent(text);
});

it.each([
  [BETTER, "Better than the past average", "Team is better than the past average", "0.181, 0.024 lower than the past average, 95% range: 0.008 to 0.040 lower"],
  [WORSE, "Worse than the past average", "Team is worse than the past average", "0.229, 0.024 higher than the past average, 95% range: 0.008 to 0.040 higher"],
])("does not turn a finding against the past average around", async (change, words, title, detail) => {
  open([against(1, "Team", change)]);
  await headline(title);
  expect(page()).toHaveTextContent("With fewer than 150 events a range can be too narrow");
  const row = within(screen.getByRole("list", { name: "Versions, newest first" })).getByRole("listitem");
  expect(row).toHaveTextContent(`${words}, 42 events`);
  const mark = within(row).getByRole("button", { name: `Team: error ${detail}` });
  // Better stands on the left.
  const at = Number.parseFloat(mark.querySelector("span")?.style.getPropertyValue("--at") ?? "");
  expect(at).toBeCloseTo(change === BETTER ? 26 : 74);
});

it("warns below 150 events of each finding against the past average, if two are compared too", async () => {
  const care = /^With fewer than 150 events/;
  open([NEW, against(1, "Current team", BETTER)]);
  await headline("Undecided");
  // The comparison of the two is undecided, so this can only be about the base rate.
  const chart = part("All versions against the past average");
  expect(chart.getByText(care)).not.toBeVisible();
  await user.click(chart.getByText("How this is worked out"));
  expect(chart.getByText(care)).toBeVisible();
  cleanup();
  open([NEW, TEAM]);
  await headline("Undecided");
  expect(screen.queryByText(care)).toBeNull();
});

it("does not call many results from too few seasons too few results", async () => {
  const because = "Seasons with shared events, counted per country: 2. At least 3 are needed";
  open([against(1, "Team", { ...TOO_LITTLE, shared_events: 60, no_interval_because: because }, 60)]);
  await headline("Too early to say whether Team is better than the past average");
  expect(page()).toHaveTextContent("Cannot be told yet, 60 events");
  expect(page()).not.toHaveTextContent("Too few results");
  cleanup();
  open([against(1, "Team", TOO_LITTLE, 9)]);
  await headline("Too early to say whether Team is better than the past average");
  expect(page()).toHaveTextContent("Too few results, 9 events");
});

it("warns of findings that are due to luck or to few events", async () => {
  const many = Array.from({ length: 10 }, (_, i) => against(10 - i, `V${10 - i}`, i === 7 ? BETTER : {}, 200));
  open(many);
  await headline("Undecided");
  expect(page()).toHaveTextContent("about one still looks so by luck alone");
  expect(page()).not.toHaveTextContent("With fewer than 150 events");
});

it("measures a single version against the past average", async () => {
  open([TEAM], { "GET /lab/compare": refuse(500, "Nobody should ask") });
  await headline("Undecided: Current team is not proven better than the past average");
  expect(page()).toHaveTextContent("Current team has an error of 0.181 after 42 results. The past average scores 0.205");
  expect(screen.queryByRole("region", { name: "Compare two versions" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Second version" })).toBeNull();
});

it("says that a small difference is undecided, and what it takes", async () => {
  open([NEW, TEAM]);
  await headline("Undecided: New version or Current team could be better");
  expect(page()).toHaveTextContent(
    "So far New version has the lower error, by 0.012 against Current team. On the 42 events that both forecast, chance can explain that. About 140 more results are needed to tell, spread over new seasons and not all from one.",
  );
  const compare = part("Compare two versions");
  await user.click(compare.getByText("How the number of further results is worked out"));
  expect(compare.getByText(/assumes that the difference so far is the true one, and that new seasons bring results like those/)).toBeVisible();
  expect(compare.getByText("0.012 lower than")).toBeVisible();
  expect(compare.getByText("0.040 lower to 0.016 higher")).toBeVisible();
  expect(page()).not.toHaveTextContent(/winner/i);
});

it("does not call anybody better with too little data", async () => {
  open([NEW, TEAM], {
    "GET /lab/compare": duel(NEW, TEAM, {
      comparison: TOO_LITTLE,
      further_results: { more: 21, note: "The least it takes" },
      different_estimates: 2,
    }),
  });
  await headline("Too early to say whether New version is better than Current team");
  expect(page()).toHaveTextContent("Shared events: 9. At least 30 are needed. It takes at least 21 more.");
  expect(page()).toHaveTextContent("2 events left out here, because the two were asked about different estimates.");
  expect(page()).not.toHaveTextContent("has the lower error");
});

it("says so if both score the same", async () => {
  open([NEW, TEAM], {
    "GET /lab/compare": duel(NEW, TEAM, {
      comparison: comparison({ mean_difference: 0, interval: { low: 0, high: 0 } }),
      further_results: { more: null, note: "Both score the same so far" },
    }),
  });
  await headline("So far New version and Current team are equally good");
  expect(page()).toHaveTextContent("They have the same average error on the 42 events");
  expect(page()).toHaveTextContent("Both have the same error on every single event");
  expect(page()).not.toHaveTextContent("80% chance");
});

it("does not call different estimates a lack of events", async () => {
  open([NEW, TEAM], {
    "GET /lab/compare": duel(NEW, TEAM, {
      comparison: comparison({ ...TOO_LITTLE, shared_events: 0, mean_difference: null }),
      different_estimates: 40,
    }),
    "GET /lab/leaderboard": leaderboard(
      [entry("openrouter:v/a", UNRANKED), entry("openrouter:v/b", UNRANKED)],
      { shared_events: 0, different_estimates: 40, not_ranked_because: "There are no shared events yet" },
    ),
  });
  await headline("New version and Current team cannot be compared yet");
  expect(page()).toHaveTextContent("Both have a score for the same 40 events, but they were asked about different estimates");
  expect(page()).toHaveTextContent("They share 40 events, but were asked about different estimates");
  expect(page()).toHaveTextContent("All of these models judged the same 40 events, but");
  expect(page()).not.toHaveTextContent(/in common|No event was judged/);
});

it.each([
  [0, "different_documents", "Both have a score for the same 5 events, but each time", "They share 5 events, but each time"],
  [40, "different_documents", "So far New version has the lower error", "5 events left out here, because"],
  [0, "answered_before", "Both have a score for the same 5 events, but each time", "They share 5 events, but each time"],
  [40, "answered_before", "So far New version has the lower error", "5 events left out here, because"],
  [0, "before_saved", "Both have a score for the same 5 events, but each time", "They share 5 events, but each time"],
  [40, "before_saved", "So far New version has the lower error", "5 events left out here, because"],
] as const)("says why two are not compared: %i shared, %s", async (shared, reason, summary, finding) => {
  const none = { ...TOO_LITTLE, shared_events: 0, mean_difference: null };
  open([NEW, { ...TEAM, one_model: "openrouter:v/a" }], {
    "GET /lab/compare": duel(NEW, TEAM, {
      comparison: comparison(shared === 0 ? none : { shared_events: shared }),
      [reason]: 5,
    }),
  });
  const why = {
    answered_before: "the same model had answered alone before, and only its first answer can count.",
    different_documents: "the two did not read the same documents, so one of them could know more.",
    before_saved: "one of the two had answered before the new team was saved.",
  }[reason];
  expect(await screen.findByText(new RegExp(`${finding} ${why}`))).toBeVisible();
  expect(page()).toHaveTextContent(summary);
  expect(page()).not.toHaveTextContent("in common");
});

it.each([
  [BETTER, "New version has the lower error, by 0.024 against Current team", "0.024 lower than", "First is better", 26, "New version forecasts better than Current team"],
  [WORSE, "Current team has the lower error, by 0.024 against New version", "0.024 higher than", "Second is better", 74, "Current team forecasts better than New version"],
] as const)("names the better version if it is decided", async (change, text, than, finding, at, title) => {
  open([NEW, TEAM], {
    "GET /lab/compare": duel(NEW, TEAM, {
      comparison: comparison(change),
      further_results: null,
    }),
  });
  await headline(title);
  expect(page()).toHaveTextContent(text);
  expect(page()).toHaveTextContent("the 95% range is 0.008 to 0.040 lower.");
  const compare = part("Compare two versions");
  expect(compare.getByText(/^With fewer than 150 events a range can be too narrow/)).toBeVisible();
  expect(compare.getByText(than)).toBeVisible();
  expect(compare.getByRole("row", { name: /^Finding/, hidden: true })).toHaveTextContent(finding);
  // The scale says who is better on which side, and the mark stands on that side.
  const [left, , right] = [...(compare.getByText("Equal").parentElement?.children ?? [])];
  expect(left).toHaveTextContent("First better");
  expect(right).toHaveTextContent("Second better");
  const mark = screen.getByRole("region", { name: "Compare two versions" }).querySelector<HTMLElement>("[style*='--at']");
  expect(Number.parseFloat(mark?.style.getPropertyValue("--at") ?? "")).toBeCloseTo(at);
});

it("shows the numbers of each version as a table too", async () => {
  open([NEW, version(1, "Current team", { ...UNSCORED, cost_usd: "0", runs: 1 })]);
  await screen.findByRole("heading", { name: / against the past average$/ });
  const table = await screen.findByRole("table", { name: /^Error of each version/, hidden: true });
  const rows = within(table).getAllByRole("row", { hidden: true }).map((row) => row.textContent);
  expect(rows[1]).toBe("New versionUndecided420.1810.205−0.024−0.040 to +0.016420.1810.1830.1850$3.10 for 45 runs");
  expect(rows[2]).toBe("Current teamNothing scored–––––0–––01 run, no cost");
});

it("keeps the choice in the address and brings it back", async () => {
  const third = version(3, "Third");
  window.history.replaceState(null, "", "/lab?question=beats_index&first=1:1");
  open([third, NEW, TEAM], {
    "GET /lab/compare": refuse(500, "Another pair"),
    "GET /lab/compare?question=beats_index&first=1%3A1&second=3%3A1": duel(TEAM, third),
    "GET /lab/compare?question=beats_index&first=1%3A1&second=2%3A1": duel(TEAM, NEW),
  });
  await headline("Undecided");
  expect(screen.getByRole("button", { name: "Beats the index" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByLabelText("First version")).toHaveValue("1:1");
  expect(screen.getByLabelText("Second version")).toHaveValue("3:1");
  await user.selectOptions(screen.getByLabelText("Second version"), "2:1");
  await waitFor(() => {
    expect(page()).toHaveTextContent("by 0.012 against New version");
  });
  expect(window.location.search).toBe("?question=beats_index&first=1%3A1&second=2%3A1");
});

it("takes the old finding away until the answer to a new question is there", async () => {
  const slow = later();
  open([NEW, version(1, "Current team", { missing: 1 })], {
    "GET /lineups": [lineup(2, "fake:one"), lineup(1, "fake:one")],
    "GET /lab/calibration?question=beats_index&version=2%3A1": slow.answer,
    "GET /lab/calibration?question=beats_index&version=1%3A1": calibration(TEAM, SAID),
    "GET /lab/calibration?question=eps_beat&version=1%3A1": calibration(TEAM, SAID),
  });
  await headline("Undecided");
  await user.click(screen.getByRole("button", { name: "Beats the index" }));
  expect(page()).toHaveAttribute("aria-busy", "true");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Loading the results");
  expect(page()).not.toHaveTextContent(/So far|track record|although the report is out/);
  expect(screen.getByText("What the scores leave out")).not.toBeVisible();
  slow.give(calibration(NEW, { 1: [3, 0.12, 0] }));
  expect(await screen.findByRole("button", { name: "Said 12%, happened 0%, 3 forecasts" })).toBeVisible();
  await headline("Undecided");
  expect(page()).toHaveAttribute("aria-busy", "false");
});

it("says what the address names in vain", async () => {
  window.history.replaceState(null, "", "/lab?question=eps_beat&first=&second=99:1&model=gone&model=");
  open([NEW, TEAM]);
  await headline("Undecided");
  expect(page()).toHaveTextContent(
    "The address names 99:1, but there is no such version. This page chose from the others instead.",
  );
  expect(page()).toHaveTextContent("The address names gone, but no such model has a scored answer here. So this shows all models.");
  expect(screen.getByLabelText("First version")).toHaveValue("2:1");
});

it("promises no other version if there is none", async () => {
  window.history.replaceState(null, "", "/lab?question=eps_beat&first=99:1");
  open([leftOut({ not_reported_yet: 1 })]);
  await headline("Nothing is scored yet");
  expect(page()).toHaveTextContent("but there is no such version.");
  expect(page()).not.toHaveTextContent("instead");
});

it("follows the address when the Back button changes it", async () => {
  open([NEW, version(1, "Current team", { missing: 1 })], {
    "GET /lab/compare?question=eps_beat&first=1%3A1&second=2%3A1": duel(TEAM, NEW),
  });
  await headline("Undecided");
  const steps = window.history.length;
  await user.click(screen.getByRole("link", { name: "See what is left out" }));
  expect(screen.getByRole("region", { name: "What the scores leave out" })).toHaveFocus();
  expect(window.history).toHaveLength(steps);
  expect(window.location.hash).toBe("");

  window.history.replaceState(null, "", "/lab?question=eps_beat&first=1:1&second=2:1");
  act(() => {
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await waitFor(() => {
    expect(screen.getByLabelText("First version")).toHaveValue("1:1");
  });
});

it("shows missing results of the other question, and the way there", async () => {
  open([NEW, TEAM], {
    "GET /lab/scoreboard?question=beats_index": scoreboard(NEW, version(1, "Current team", { missing: 3 })),
  });
  await headline("Undecided");
  expect(page()).toHaveTextContent("On the other question, 3 forecasts without a result, although the report is out.");
  await user.click(screen.getByRole("button", { name: "Go to “Beats the index”" }));
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  expect(await screen.findByText("3 forecasts without a result, although the report is out.")).toBeVisible();
  expect(window.location.search).toBe("?question=beats_index");
});

it("chooses the newest pair that has something to say", async () => {
  const [fresh, third] = [version(4, "Fresh", UNSCORED), version(3, "Third")];
  const answers = { "GET /lab/compare": duel(third, NEW, { comparison: TOO_LITTLE }) };
  open([fresh, third, NEW, TEAM], {
    ...answers,
    "GET /lab/compare?question=eps_beat&first=2%3A1&second=1%3A1": duel(NEW, TEAM),
  });
  await headline("Undecided");
  expect(screen.getByLabelText("First version")).toHaveValue("2:1");
  expect(screen.getByLabelText("Second version")).toHaveValue("1:1");
  expect(page()).toHaveTextContent(
    "The newest versions cannot be compared yet. These two are the newest that can. About the newest two: Shared events: 9. At least 30 are needed.",
  );
  cleanup();
  // If no pair has, it is the newest two with a score.
  open([fresh, third, NEW, TEAM], answers);
  await headline("Too early to say whether Third is better than New version");
  expect(screen.getByLabelText("First version")).toHaveValue("3:1");
  expect(screen.getByLabelText("Second version")).toHaveValue("2:1");
  expect(page()).not.toHaveTextContent(/newest that can/);
});

const comeBack = () => {
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
};

it("gives up the search after ten pairs, says so, and does not repeat it for the same scores", async () => {
  const many = Array.from({ length: 6 }, (_, i) => version(6 - i, `V${6 - i}`));
  const api = open(many, { "GET /lab/compare": duel(NEW, TEAM, { comparison: TOO_LITTLE }) });
  await headline("Too early to say whether V6 is better than V5");
  expect(page()).toHaveTextContent("Older ones may be, and you can choose them below.");
  const asked = () => api.sent("GET /lab/compare").length;
  expect(asked()).toBe(10);
  comeBack();
  // The old finding stays, since it is about the same thing.
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Too early to say whether V6 is better than V5");
  await waitFor(() => {
    expect(asked()).toBe(11);
  });
  await user.click(screen.getByRole("button", { name: "v/a via OpenRouter" }));
  await screen.findByText("1 model is left out of this leaderboard.");
  expect(asked()).toBe(11);
  // With another score the search is worth it again.
  api.set("GET /lab/scoreboard", scoreboard(version(6, "V6", { events: 43 }), ...many.slice(1)));
  comeBack();
  await waitFor(() => {
    expect(asked()).toBe(21);
  });
});

it("counts what is scored and left out, in all and for each version", async () => {
  const left = { not_first_run: 1, locked_late: 2, time_disputed: 6, not_reported_yet: 3, result_missing: 4, does_not_match: 5 };
  open([version(2, "New version", { left_out: left }), version(1, "Current team", { events: 9, left_out: left })]);
  await headline("Undecided");
  const section = part("What the scores leave out");
  const totals = section.getAllByRole("definition").map((cell) => cell.textContent);
  expect(totals).toEqual(["51", "8", "6", "4", "12", "2", "10"]);
  expect(section.getByRole("row", { name: /^Current team/, hidden: true })).toHaveTextContent("Current team9432615");
  const errors = screen.getByRole("table", { name: /^Error of each version/, hidden: true });
  const cells = within(within(errors).getByRole("row", { name: /^Current team/, hidden: true })).getAllByRole("cell", { hidden: true });
  expect(cells.at(-2)).toHaveTextContent(/^21$/);
});

it("shows no dots before the chart is seen, since on the line they would look perfect", async () => {
  preferReducedMotion(false);
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {
        // Never seen
      }
      disconnect() {
        // Nothing to let go of
      }
    },
  );
  open([TEAM]);
  const chart = await screen.findByRole("group", { name: "Calibration of Current team" });
  expect(chart).toHaveAttribute("data-stage", "unseen");
});

it("moves each dot from the claim to the outcome, once it is seen", async () => {
  preferReducedMotion(false);
  open([TEAM], { "GET /lab/calibration": calibration(TEAM, { 1: [9, 0.196, 0.3], 2: [10, 0.204, 0.31], 8: [4, 0.84, 1] }) });
  const dot = await screen.findByRole("button", { name: /^Said 84%/ });
  const height = () => dot.parentElement?.style.getPropertyValue("--y");
  expect(height()).toBe("84%");
  expect(dot.closest("[data-stage]")).toHaveAttribute("data-stage", "claims");
  await waitFor(() => {
    expect(height()).toBe("100%");
  });
  expect(dot.closest("[data-stage]")).toHaveAttribute("data-stage", "outcomes");
  // A dot that stepped aside still hangs on a line that starts at its claim.
  const near = screen.getByRole("button", { name: /^Said 20%, happened 30%/ }).parentElement?.style;
  expect(near?.getPropertyValue("--aside")).toMatch(/^-\d+px$/);
  expect(near?.getPropertyValue("--claim")).toBe("19.6%");
  expect(near?.getPropertyValue("--lean")).toMatch(/^-0\.\d+rad$/);
  // Two of the three have fewer than 10, and two would cover each other.
  expect(page()).toHaveTextContent("Dots with fewer than 10 forecasts can be far off by chance.");
  expect(page()).toHaveTextContent("stand side by side");
  expect(page()).toHaveTextContent("Above it, yes came more often than claimed, below it less often.");
});

it("leans the line of a moved dot towards it, above and below the dashed line", async () => {
  // Two that are too low and would cover each other: the first moves left, the second right.
  open([TEAM], { "GET /lab/calibration": calibration(TEAM, { 6: [10, 0.696, 0.3], 7: [10, 0.704, 0.31] }) });
  const style = async (said: RegExp) =>
    (await screen.findByRole("button", { name: said })).parentElement?.style;
  const first = await style(/happened 30%/);
  const second = await style(/happened 31%/);
  expect(first?.getPropertyValue("--aside")).toMatch(/^-/);
  expect(second?.getPropertyValue("--aside")).toMatch(/^\d/);
  // These lines hang down from the claim, so turning them clockwise takes their end to the left.
  expect(first?.getPropertyValue("--lean")).toMatch(/^0\.\d+rad$/);
  expect(second?.getPropertyValue("--lean")).toMatch(/^-0\.\d+rad$/);
});

it("walks through the calibration with the arrow keys", async () => {
  open([NEW, TEAM], {
    "GET /lab/calibration?question=eps_beat&version=1%3A1": calibration(TEAM, { 6: [40, 0.65, 0.7] }),
  });
  const first = await screen.findByRole("button", { name: "Said 66%, happened 61%, 28 forecasts" });
  first.focus();
  await user.keyboard("{ArrowRight}");
  expect(screen.getByRole("button", { name: "Said 84%, happened 100%, 4 forecasts" })).toHaveFocus();
  await user.keyboard("{ArrowRight}{Home}");
  expect(first).toHaveFocus();
  expect(page()).toHaveTextContent("Dots with fewer than 10 forecasts can be far off by chance.");

  await user.click(screen.getByRole("button", { name: "Second version" }));
  expect(screen.getByRole("button", { name: "Said 65%, happened 70%, 40 forecasts" })).toBeVisible();
  expect(page()).toHaveTextContent("So far all its claims are alike");
});

it("shows at first only some of many versions, but always the two that are compared", async () => {
  const many = Array.from({ length: 30 }, (_, i) => version(30 - i, `Version ${30 - i}`));
  window.history.replaceState(null, "", "/lab?question=eps_beat&first=2:1&second=1:1");
  open(many);
  const list = within(await screen.findByRole("list", { name: "Versions, newest first" }));
  const shown = () => list.getAllByRole("listitem").map((row) => within(row).getByTitle(/^Version/).textContent);
  expect(shown()).toEqual([30, 29, 28, 27, 2, 1].map((n) => `Version ${n}`));
  await user.click(screen.getByRole("button", { name: "Show all 30 versions" }));
  expect(shown()).toHaveLength(30);
});

/** As if somebody had chosen these: ["model", "fake:one"] */
const chose = (...parts: [string, string][]) => {
  window.history.replaceState(null, "", `/lab?${new URLSearchParams([["question", "eps_beat"], ...parts]).toString()}`);
};

it("names lineups and models that make their answers up", async () => {
  chose(["model", "fake:one"], ["model", "openrouter:v/clever"]);
  open([NEW, TEAM], {
    "GET /lineups": [lineup(2, "fake:one"), lineup(1, "fake:one", "fake:two")],
    "GET /lab/leaderboard": leaderboard([entry("fake:one"), entry("openrouter:v/clever")]),
  });
  await headline("Undecided");
  expect(screen.getByRole("note")).toHaveTextContent(
    "Test mode. These agents are fake and make up every answer.",
  );
  const models = part("Model leaderboard");
  expect(models.getByRole("row", { name: /^Test model one ?Test/ })).toBeVisible();
  expect(models.getByRole("row", { name: /^v\/clever/ })).not.toHaveTextContent("Test");
});

it("says so if only one of the versions is made up", async () => {
  chose(["first", "2:1"], ["second", "1:1"]);
  open([NEW, TEAM], { "GET /lineups": [lineup(2, "openrouter:v/a"), lineup(1, "fake:one", "openrouter:v/a")] });
  await headline("Undecided");
  expect(screen.getByRole("note")).toHaveTextContent(
    "Fake agents made up answers of at least one of these versions, so this is no track record.",
  );
});

const UNRANKED = { mean_brier: null, rank: null, standing: "not_enough_data" } as const;
const BEHIND = {
  rank: 3,
  standing: "behind_leader",
  mean_brier: 0.27,
  behind_leader_by: 0.1,
  interval: { low: 0.02, high: 0.18 },
} as const;
const LEADER = { standing: "leader", mean_brier: 0.17 } as const;

const ranks = () =>
  part("Model leaderboard").getAllByRole("rowheader").map((cell) => cell.textContent);

it("does not turn a tie between models into a ranking", async () => {
  open([TEAM], {
    "GET /lab/leaderboard": leaderboard([
      entry("openrouter:v/zeta", LEADER),
      entry("openrouter:v/alpha", { rank: 2, forecasts: 77 }),
      entry("openrouter:v/slow", BEHIND),
    ]),
  });
  await screen.findByRole("heading", { name: / against the past average$/ });
  expect(ranks()).toEqual([
    "Too close to call",
    "v/alpha via OpenRouter",
    "v/zeta via OpenRouter",
    "Behind by more than chance explains",
    "v/slow via OpenRouter0.100 above the lowest error, range 0.020 to 0.180",
  ]);
  const board = part("Model leaderboard");
  expect(board.getByRole("columnheader", { name: "Error on the 42 shared events" })).toBeVisible();
  expect(board.getByRole("row", { name: /^v\/alpha/ })).toHaveTextContent("v/alpha via OpenRouter0.18077");
  expect(board.getByText("Compared on 42 events. Any that is not behind could be the best one. Within a group they stand by name.")).toBeVisible();
  expect(board.getByText(/^With fewer than 150 events/)).toBeVisible();
});

it("keeps apart what cannot be told from what is too close", async () => {
  open([TEAM], {
    "GET /lab/leaderboard": leaderboard([
      entry("openrouter:v/zeta", LEADER),
      entry("openrouter:v/same", { standing: "not_enough_data", behind_leader_by: 0.02 }),
      entry("openrouter:v/slow", BEHIND),
    ]),
  });
  await screen.findByRole("heading", { name: / against the past average$/ });
  expect(ranks().filter((name) => !name.startsWith("v/slow"))).toEqual([
    "Lowest error so far",
    "v/zeta via OpenRouter",
    "Behind by more than chance explains",
    "Cannot be told yet",
    "v/same via OpenRouter",
  ]);
  expect(page()).toHaveTextContent("For 1 model it cannot be told yet");
});

it("says what a report costs with each model, and what is not in it", async () => {
  chose(["model", "fake:one"], ...["a", "b", "c"].map((name): [string, string] => ["model", `openrouter:v/${name}`]));
  open([TEAM], {
    "GET /lab/leaderboard": leaderboard([
      entry("fake:one", { cost_per_event_usd: "0.00000000" }),
      entry("openrouter:v/a", { cost_per_event_usd: "0.21400000", cost_unclear: 2 }),
      entry("openrouter:v/b", { cost_per_event_usd: null, cost_unclear: 42 }),
      entry("openrouter:v/c", { cost_per_event_usd: "0.00040000" }),
    ]),
  });
  await headline("Undecided");
  const rows = part("Model leaderboard").getAllByRole("row").slice(2);
  expect(rows.map((row) => within(row).getAllByRole("cell").at(-1)?.textContent)).toEqual([
    "Free",
    "$0.212 of unknown cost",
    "Unknown",
    "less than $0.01",
  ]);
  expect(page()).toHaveTextContent("It leaves out answers of unknown cost");
});

it("does not rank models with too few results", async () => {
  open([TEAM], {
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/b", UNRANKED), entry("openrouter:v/a", UNRANKED)], {
      shared_events: 9,
      not_ranked_because: "Shared events: 9. At least 30 are needed",
    }),
  });
  await screen.findByRole("heading", { name: / against the past average$/ });
  expect(ranks()).toEqual(["v/a via OpenRouter", "v/b via OpenRouter"]);
  expect(page()).toHaveTextContent("It cannot be told yet which one is better.Shared events: 9.");
});

it("says that a finding is only about the models that were chosen", async () => {
  window.history.replaceState(null, "", "/lab?question=eps_beat&model=openrouter:v/zeta&model=openrouter:v/slow");
  const two = [entry("openrouter:v/zeta", LEADER), entry("openrouter:v/slow", BEHIND)];
  open([TEAM], {
    "GET /lab/leaderboard": leaderboard(two, { shared_events: 200 }),
    "GET /lab/leaderboard?question=eps_beat": leaderboard([...two, entry("openrouter:v/x"), entry("openrouter:v/y")]),
  });
  await screen.findByRole("heading", { name: / against the past average$/ });
  const board = part("Model leaderboard");
  expect(board.getByText("2 models are left out of this leaderboard.")).toBeVisible();
  expect(await board.findByText("Compared on 200 events. Of the models chosen here, one is ahead of all others.")).toBeVisible();
  expect(board.queryByText(/^With fewer than 150/)).toBeNull();
});

it("offers to leave models out if they share no events", async () => {
  const apart = leaderboard([entry("openrouter:v/a", UNRANKED), entry("openrouter:v/b", UNRANKED)], {
    shared_events: 0,
    not_ranked_because: "There are no shared events yet",
  });
  open([TEAM], {
    "GET /lab/leaderboard": apart,
    "GET /lab/leaderboard?question=eps_beat&model=openrouter%3Av%2Fa": leaderboard([
      entry("openrouter:v/a", { standing: "leader" }),
    ]),
  });
  await screen.findByRole("heading", { name: / against the past average$/ });
  expect(page()).toHaveTextContent("No event was judged by all of these models, so they cannot be compared.");
  await user.click(screen.getByRole("button", { name: "v/b via OpenRouter" }));
  await waitFor(() => {
    expect(ranks()).toEqual(["v/a via OpenRouter"]);
  });
  expect(window.location.search).toBe("?question=eps_beat&model=openrouter%3Av%2Fa");
  // The last one stays.
  await user.click(screen.getByRole("button", { name: "v/a via OpenRouter" }));
  expect(window.location.search).toContain("model=openrouter%3Av%2Fa");
  await user.click(screen.getByRole("button", { name: "v/b via OpenRouter" }));
  expect(window.location.search).toBe("?question=eps_beat");
});

it("says what went wrong instead of showing old numbers", async () => {
  open([NEW, TEAM], {
    "GET /lab/scoreboard": refuse(400, "Something is off"),
    "GET /lab/scoreboard?question=eps_beat": scoreboard(NEW, TEAM),
  });
  await headline("Undecided");
  await user.click(screen.getByRole("button", { name: "Beats the index" }));
  await headline("The Lab cannot be shown");
  expect(page()).toHaveTextContent("Something is off");
  // Not even hidden ones
  expect(screen.queryByText("What the scores leave out")).toBeNull();
  expect(page()).not.toHaveTextContent("last numbers");
});

it.each([
  [503, "This page keeps trying."],
  [400, "Something is off."],
])("keeps the last numbers if new ones fail with %i, and says whether it goes on", async (status, text) => {
  const api = open([NEW, TEAM]);
  await headline("Undecided");
  api.set("GET /lab/scoreboard", refuse(status, "Something is off"));
  comeBack();
  expect(await screen.findByText(/may be out of date/)).toHaveTextContent(text);
  await headline("Undecided");
});

it.each([
  ["GET /lab/compare", "Compare two versions", "The comparison", "The comparison is missing"],
  ["GET /lab/calibration", "When it says 70%, does it happen 70%?", "Its calibration", "Undecided"],
  ["GET /lab/leaderboard", "Model leaderboard", "The leaderboard", "Undecided"],
])("shows the rest if one part fails: %s", async (call, region, what, title) => {
  const api = open([NEW, TEAM], { [call]: refuse(500, "Broken") });
  await headline(title);
  expect(part(region).getByText(new RegExp(`^${what} could not be loaded`))).toBeVisible();
  expect(screen.getByRole("list", { name: "Versions, newest first" })).toBeVisible();
  expect(part("What the scores leave out").getByText("Scored", { selector: "dt" })).toBeVisible();
  // Repaired
  const answers = {
    "GET /lab/compare": duel(NEW, TEAM),
    "GET /lab/calibration": calibration(NEW, SAID),
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/a"), entry("openrouter:v/b")]),
  };
  api.set(call, answers[call as keyof typeof answers]);
  await user.click(part(region).getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(screen.queryByText(/could not be loaded/)).toBeNull();
  });
  await headline("Undecided");
});

it("says that the other question could not be checked, even if nothing is missing here", async () => {
  open([NEW, TEAM], { "GET /lab/scoreboard?question=beats_index": refuse(400, "Something is off") });
  await headline("Undecided: New version or Current team could be better");
  expect(page()).toHaveTextContent("Whether results are missing for “Beats the index” could not be checked.");
  expect(page()).not.toHaveTextContent("although the report is out.");
});

it("says what could not be checked, and shows the rest", async () => {
  open([NEW, version(1, "Current team", { missing: 1 })], {
    "GET /lab/scoreboard?question=beats_index": refuse(400, "Something is off"),
    "GET /lineups": refuse(500, "Broken"),
  });
  await headline("Undecided: New version or Current team could be better");
  expect(page()).toHaveTextContent(
    "Whether results are missing for “Beats the index” could not be checked. Something is off.",
  );
  expect(page()).toHaveTextContent("1 forecast without a result, although the report is out.");
  expect(page()).toHaveTextContent("Whether fake agents made up these answers could not be checked.");
});

it("leaves test models out of the leaderboard as long as there are others", async () => {
  const real = leaderboard([entry("openrouter:v/a")]);
  const api = open([NEW, TEAM], {
    "GET /lab/leaderboard": leaderboard([entry("fake:one"), entry("openrouter:v/a"), entry("fake:two")]),
    "GET /lab/leaderboard?question=eps_beat&model=openrouter%3Av%2Fa": real,
  });
  await headline("Undecided");
  await waitFor(() => {
    expect(ranks()).toEqual(["v/a via OpenRouter"]);
  });
  const board = part("Model leaderboard");
  expect(board.getByText("2 test models are left out, because their answers are made up.")).toBeVisible();
  await user.click(board.getByText("Choose models (1 of 3)"));
  api.set(
    "GET /lab/leaderboard?question=eps_beat&model=fake%3Aone&model=openrouter%3Av%2Fa",
    leaderboard([entry("fake:one"), entry("openrouter:v/a")]),
  );
  await user.click(board.getByRole("button", { name: "Test model one" }));
  await waitFor(() => {
    expect(ranks()).toContain("Test model one Test");
  });
  expect(board.getByText("1 model is left out of this leaderboard.")).toBeVisible();
  expect(new URLSearchParams(window.location.search).getAll("model")).toEqual(["fake:one", "openrouter:v/a"]);
  // Back at the usual choice, the address names nobody.
  await user.click(board.getByRole("button", { name: "Test model one" }));
  expect(new URLSearchParams(window.location.search).getAll("model")).toEqual([]);
});

it("shows test models if there is nothing else", async () => {
  open([NEW, TEAM], { "GET /lab/leaderboard": leaderboard([entry("fake:one"), entry("fake:two")]) });
  await headline("Undecided");
  expect(ranks()).toEqual(expect.arrayContaining(["Test model one Test", "Test model two Test"]));
  expect(page()).not.toHaveTextContent("left out, because their answers are made up");
});

it("does not compare with a test version that nobody has chosen", async () => {
  const [newest, older] = [version(3, "Newest"), version(2, "Older")];
  const models = [lineup(3, "fake:one"), lineup(2, "openrouter:v/a"), lineup(1, "fake:two")];
  const api = open([newest, older, TEAM], { "GET /lineups": models });
  await headline("Undecided: Older is not proven better than the past average");
  expect(part("Compare two versions").getByText(/^Only one version with real models has a score so far/)).toBeVisible();
  expect(api.sent("GET /lab/compare")).toHaveLength(0);
  await user.selectOptions(screen.getByLabelText("Second version"), "3:1");
  await waitFor(() => {
    expect(api.sent("GET /lab/compare")).toHaveLength(1);
  });
  expect(screen.getByLabelText("First version")).toHaveValue("2:1");
});

it("compares with no dropped team unless somebody chooses it, and marks it", async () => {
  const [newest, older] = [version(3, "Newest"), version(2, "Older")];
  const dropped = { ...lineup(3, "openrouter:v/c"), dropped: true };
  const models = [dropped, lineup(2, "openrouter:v/a"), lineup(1, "openrouter:v/b")];
  open([newest, older, TEAM], { "GET /lineups": models });
  await waitFor(() => {
    expect(screen.getByLabelText("First version")).toHaveValue("2:1");
  });
  const second = screen.getByLabelText("Second version");
  expect(second).toHaveValue("1:1");
  expect(within(second).getByRole("option", { name: /^Team 3, dropped: / })).toBeInTheDocument();
  const rows = within(screen.getByRole("list", { name: "Versions, newest first" })).getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("Dropped"); // It keeps its row.
  cleanup();
  window.history.replaceState(null, "", "/lab");
  open([newest, older], { "GET /lineups": [dropped, lineup(2, "openrouter:v/a")] });
  expect(await screen.findByText(/^Only one version that you have not dropped has a score so far\. You can choose the one that you dropped above/)).toBeVisible();
});

it("leaves test versions out of the chart of all versions, unless one is chosen", async () => {
  const versions = [version(3, "Newest"), version(2, "Older"), TEAM];
  const models = [lineup(3, "fake:one"), lineup(2, "openrouter:v/a"), lineup(1, "openrouter:v/b")];
  open(versions, { "GET /lineups": models });
  await waitFor(() => {
    expect(screen.getByRole("list", { name: "Versions, newest first" })).toBeVisible();
  });
  const rows = () => within(screen.getByRole("list", { name: "Versions, newest first" })).getAllByRole("listitem");
  expect(rows()).toHaveLength(2);
  expect(page()).toHaveTextContent("1 test version is left out, because its answers are made up.");
  await user.selectOptions(screen.getByLabelText("Second version"), "3:1");
  await waitFor(() => {
    expect(rows()).toHaveLength(3);
  });
  expect(page()).not.toHaveTextContent("test version is left out");
});

it("tells teams of the same name apart by their models", async () => {
  open([version(2, "Team"), version(1, "Team")], {
    "GET /lineups": [lineup(2, "anthropic:claude-opus-5-6"), lineup(1, "anthropic:claude-haiku-5-5")],
  });
  await headline("Undecided: Team (Claude Opus 5.6) or Team (Claude Haiku 5.5) could be better");
  expect(within(screen.getByLabelText("First version")).getAllByRole("option")[0]).toHaveTextContent(
    /^Team 2: Claude Opus 5\.6, 1 judge\. /,
  );
});

it("loads only the leaderboard again for another choice of models", async () => {
  const slow = later();
  const api = open([NEW, TEAM], {
    "GET /lab/leaderboard?question=eps_beat&model=openrouter%3Av%2Fa": slow.answer,
  });
  await headline("Undecided");
  await user.click(screen.getByRole("button", { name: "v/b via OpenRouter" }));
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Undecided");
  const board = part("Model leaderboard");
  expect(board.getByText("Loading the leaderboard of these models.")).toBeVisible();
  expect(board.queryByText(/^Compared on/)).toBeNull();
  slow.give(leaderboard([entry("openrouter:v/a", { standing: "leader" })]));
  await waitFor(() => {
    expect(ranks()).toEqual(["v/a via OpenRouter"]);
  });
  // One for each question, and nothing more
  expect(api.sent("GET /lab/scoreboard")).toHaveLength(2);
  expect(api.sent("GET /lab/compare")).toHaveLength(1);
  expect(api.sent("GET /lab/leaderboard")).toHaveLength(2);
});
