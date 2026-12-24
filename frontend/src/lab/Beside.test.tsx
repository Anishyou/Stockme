import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import type { Beside as Line, Comparison, ScoredVersion } from "../api/types";
import {
  TOO_LITTLE,
  beside,
  calibration,
  comparison,
  duel,
  entry,
  leaderboard,
  line,
  lineup,
  scoreboard,
  version,
} from "../test/labSamples";
import { refuse, serve } from "../test/server";
import { LabPage } from "./LabPage";

const user = userEvent.setup();
const TEAM = version(1, "Current team");
const alone = (id: number, model: string, change: Partial<ScoredVersion> = {}) =>
  version(id, `One ${model}`, { one_model: model, ...change });
const CLEVER = alone(2, "openrouter:v/clever");
const AHEAD: Partial<Comparison> = { verdict: "first_better", interval: { low: -0.04, high: -0.008 } };

// The Lab opens on share prices, and most of this is about reports.
beforeEach(() => {
  window.history.replaceState(null, "", "/lab?question=eps_beat");
});

function open(lines: Line[], versions = [TEAM], answers: Parameters<typeof serve>[0] = {}) {
  const api = serve({
    "GET /lab/scoreboard": scoreboard(...versions),
    "GET /lineups": versions.map((v) => ({ ...lineup(1, "openrouter:v/a"), id: v.lineup_id })),
    "GET /lab/leaderboard": leaderboard([entry("openrouter:v/a")]),
    "GET /lab/compare": duel(TEAM, CLEVER),
    "GET /lab/calibration": calibration(TEAM, {}),
    "GET /lab/beside": beside(TEAM, ...lines),
    ...answers,
  });
  render(<LabPage />);
  return api;
}
const section = () => screen.findByRole("region", { name: "Our agents against the others" });
/** The box with this heading */
async function box(name: RegExp) {
  const heading = within(await section()).getByRole("heading", { name });
  const item = heading.closest("li");
  if (!item) throw new Error("No box");
  return item;
}

it("says once what an error means, at the top", async () => {
  open([]);
  expect(await screen.findByText(/0 is perfect, 0\.25 is a coin flip/)).toBeVisible();
  expect(screen.getAllByText(/coin flip/)).toHaveLength(1);
});

it("sets our agents beside each of the others, with a box of its own", async () => {
  open([
    line("base_rate", { comparison: comparison({ ...AHEAD, mean_difference: -0.024 }) }),
    line("polymarket", {
      mean_errors: { version: 0.19, other: 0.15 },
      comparison: comparison({ verdict: "second_better", mean_difference: 0.04, interval: { low: 0.01, high: 0.07 } }),
      left_out: [{ reason: "no_market", events: 12, text: "Polymarket had no question on it" }],
    }),
    line("one_model", { other: CLEVER, mean_errors: { version: 0.2, other: 0.21 }, comparison: TOO_LITTLE }),
  ]);
  const base = await box(/^Past average/);
  expect(base).toHaveTextContent("Our agents0.181Past average0.205");
  expect(within(base).getByText("Our agents were better, on 42 events. Fewer than 150, so take this with some care.")).toBeVisible();
  const market = await box(/^Polymarket/);
  expect(within(market).getByText(/^Polymarket was better, on 42 events\. Fewer than 150/)).toBeVisible();
  expect(await box(/^One model alone v\/clever via OpenRouter/)).toHaveTextContent("Too few results: 9 events, and it takes at least 30.");
  expect(screen.queryByText(/No model alone has/)).toBeNull();
});

it("keeps the limits of a box one press away", async () => {
  open([
    line("base_rate", { comparison: comparison({ ...AHEAD, mean_difference: -0.024 }), further_results: null }),
    line("polymarket", {
      left_out: [
        { reason: "no_market", events: 12, text: "Polymarket had no question on it" },
        { reason: "closed", events: 1, text: "The market had closed" },
      ],
    }),
  ]);
  const base = within(await box(/^Past average/));
  const range = base.getByText(/95% range is 0\.008 to 0\.040 lower/);
  expect(range).not.toBeVisible();
  await user.click(base.getByText(/^How this is worked out/));
  expect(range).toBeVisible();
  expect(base.getByText(/an error here cannot be compared with one there/)).toBeVisible();
  expect(base.getByText(/^With fewer than 150 events/)).toBeVisible();

  const market = within(await box(/^Polymarket/));
  expect(market.getByText("Undecided after 42 events: it could be chance.")).toBeVisible();
  await user.click(market.getByText(/^How this is worked out/));
  expect(market.getByText(/About 140 more results are needed/)).toBeVisible();
  expect(market.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "12 events. Polymarket had no question on it.",
    "1 event. The market had closed.",
  ]);
});

it("says why nothing is shared, if there is a single reason", async () => {
  const none = comparison({ ...TOO_LITTLE, shared_events: 0, mean_difference: null });
  const text = "The two did not read the same documents, so one of them could know more";
  open([
    line("base_rate"),
    line("one_model", {
      other: CLEVER,
      mean_errors: null,
      comparison: none,
      left_out: [{ reason: "different_documents", events: 42, text }],
    }),
  ]);
  const model = await box(/^One model alone/);
  expect(within(model).getByText(`${text}.`)).toBeVisible();
  expect(model).not.toHaveTextContent("Our agents0");
});

it("tells two teams of the same model apart, marks fakes, and warns of luck among many", async () => {
  const [again, fake] = [alone(5, "openrouter:v/clever"), alone(6, "fake:one")];
  open([line("base_rate"), ...[CLEVER, again, fake].map((other) => line("one_model", { other }))]);
  expect(await box(/clever via OpenRouter, team 2, prompt 1/)).toHaveTextContent("about one in 20 looks better or worse by luck alone");
  expect(await box(/clever via OpenRouter, team 5, prompt 1/)).not.toHaveTextContent(/^One model alone.*Test/);
  expect(within(await box(/Test model one/)).getByText("Test")).toBeVisible();
});

it("says so if no model was asked alone yet", async () => {
  open([]);
  expect(await box(/^One model alone/)).toHaveTextContent("No model alone has a scored forecast yet.");
});

it("begins with our agents, although a model alone was asked later", async () => {
  const api = open([], [CLEVER, TEAM]);
  await section();
  expect(api.sent("GET /lab/beside")).toHaveLength(1);
  expect(screen.getByLabelText("First version")).toHaveValue("1:1");
  expect(screen.getByLabelText("Second version")).toHaveValue("2:1");
});

it("does not call one model alone our agents", async () => {
  window.history.replaceState(null, "", "/lab?question=eps_beat&first=2:1");
  open([], [CLEVER, TEAM], { "GET /lab/beside": beside(CLEVER) });
  const region = await screen.findByRole("region", { name: "This model against the others" });
  expect(region).not.toHaveTextContent(/our agents/i);
  expect(region).toHaveTextContent("Undecided after 42 events");
});

it("keeps the rest of the page if the comparison cannot be loaded", async () => {
  const api = open([], [TEAM], { "GET /lab/beside": refuse(500, "Something broke") });
  const region = within(await section());
  expect(region.getByRole("status")).toHaveTextContent("The comparison with the others could not be loaded.");
  expect(screen.getByText("What the scores leave out")).toBeVisible();
  api.set("GET /lab/beside", beside(TEAM));
  await user.click(region.getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(region.getByRole("heading", { name: /^Past average/ })).toBeVisible();
  });
});
