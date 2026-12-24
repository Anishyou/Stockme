import { act, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PricesPage } from "../prices/PricesPage";
import { user } from "../test/page";
import { QUESTION, priceListed, priceRun } from "../test/prices";
import { AHEAD, listed, reportRun } from "../test/reports";
import { EVENT, lockedRun } from "../test/samples";
import { refuse, serve } from "../test/server";
import { THREE, voices } from "../test/voices";
import { ReportsPage } from "./ReportsPage";

/** Our agents, Polymarket and one model alone, on the page of a question and of a report */

const PATH = "GET /price-questions/12/who-says-what";
function open(said: object, answers: Parameters<typeof serve>[0] = {}) {
  window.history.replaceState(null, "", "/prices?question=12");
  const api = serve({
    "GET /price-questions/12": QUESTION,
    "GET /price-questions/12/runs": [priceListed()],
    "GET /price-questions/12/results": [],
    "GET /runs/3": priceRun(),
    "GET /sources": [],
    [PATH]: said,
    ...answers,
  });
  const { container } = render(<PricesPage />);
  return { ...api, container };
}
const section = async () => within(await screen.findByRole("region", { name: "Who says what" }));
const rows = async () => (await section()).getAllByRole("listitem").map((row) => row.textContent);

it("sets the three beside each other, with the sentence of the service", async () => {
  open(THREE);
  expect(await rows()).toEqual(["Our agents69%", "Polymarket57%", "One model alonevendor/clever via OpenRouter61%"]);
  expect((await section()).getByText(THREE.text)).toBeVisible();
  expect((await section()).queryByRole("link")).toBeNull();
});

it("keeps the row of Polymarket when it has nothing, and says why", async () => {
  open(voices());
  expect((await rows())[1]).toBe("PolymarketPolymarket had no market for this question.");
});

it("only leads to a run of one model alone, and starts nothing", async () => {
  const note = "No model has answered this alone. It is best asked right after the agents.";
  const api = open(voices({ one_model: { note } }));
  expect((await section()).getByText("Not asked yet.")).toBeVisible();
  // Every rule stays readable, one press away.
  expect((await section()).getByText(note)).not.toBeVisible();
  await user.click((await section()).getByText(/^Why/));
  expect((await section()).getByText(note)).toBeVisible();
  expect((await section()).getByRole("link", { name: "Ask one model alone" })).toHaveAttribute("href", "/?price=12&alone");
  expect(api.sent("POST /price-questions/12/runs")).toEqual([]);
});

it("shows an answer that does not count, and says so", async () => {
  const note = "It has read other documents than the agents. It does not count.";
  open(voices({ one_model: { ...THREE.one_model, counts: false, note } }));
  expect((await rows())[2]).toBe(`One model alonevendor/clever via OpenRouter61%${note}`);
});

it("offers another model where the place is taken by an answer that cannot count", async () => {
  open(voices({ one_model: { ...THREE.one_model, counts: false, note: "Another model can still be asked.", can_ask: true, others: 2 } }));
  const said = await section();
  expect(said.getByRole("link", { name: "Ask another model alone" })).toHaveAttribute("href", "/?price=12&alone");
  expect(said.getByText(/^2 other models answered alone\./)).toBeVisible();
  expect(said.getByRole("link", { name: "The Lab shows each." })).toHaveAttribute("href", "/lab?question=closes_above");
});

it("shows our own answer as one that does not count, with the reason", async () => {
  const note = "It locked after an earlier report time that the source now names, so it does not count until you decide.";
  const { container } = open(voices({ agents: { counts: false, note } }));
  expect((await rows())[0]).toBe(`Our agents69%${note}`);
  expect(container.querySelector("[class*=agents] [class*=aside]")).not.toBeNull();
});

it("looks again while a model is at work for the place of an early one", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = open(voices({ one_model: { status: "running", note: "The model is still at work.", can_ask: false, answered: ["a:b"], others: 1 } }));
  await section();
  expect((await rows())[2]).toBe("One model aloneThe model is still at work.1 other model answered alone. The Lab shows each.");
  api.set(PATH, THREE);
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await waitFor(async () => {
    expect((await rows())[2]).toBe("One model alonevendor/clever via OpenRouter61%");
  });
});

it("says after the result how far away each was and who was closest, near 50% to the digit", async () => {
  open({
    ...THREE,
    answer: true,
    closest: ["agents"],
    text: "The agents were closest.",
    agents: { ...THREE.agents, off_by: 31 },
    polymarket: { ...THREE.polymarket, chance: "0.496", off_by: 50.4 },
    one_model: { ...THREE.one_model, off_by: 1 },
  });
  expect(await rows()).toEqual([
    "Our agents69%31 points short of a sure yesClosest",
    "Polymarket49.6%50.4 points short of a sure yes",
    "One model alonevendor/clever via OpenRouter61%1 point short of a sure yes",
  ]);
  expect((await section()).getByText("The agents were closest.")).toBeVisible();
});

it("marks answers that were made up", async () => {
  open(voices({ made_up: true }));
  expect((await section()).getByRole("heading", { level: 2 })).toHaveTextContent("Who says what Test");
});

it("stays about the first team when another one is chosen, and says so", async () => {
  const api = open(THREE, {
    "GET /price-questions/12/runs": [
      priceListed({ id: 4, lineup_id: 2, version: "2:p1", locked_at: "2099-01-01T10:00:00Z" }),
      priceListed(),
    ],
    "GET /runs/4": { ...priceRun({ median: "0.310000" }), id: 4 },
  });
  expect((await section()).queryByText(/The rest of this page/)).toBeNull();
  await user.click(screen.getByRole("button", { name: /^Team 2/ }));
  await screen.findByRole("heading", { level: 1, name: "Sample Inc will probably not go up" });
  expect((await section()).getByText(/^The rest of this page shows Team 2\. Here, our agents are always Team 1, because it was the first real team to lock\.$/)).toBeVisible();
  expect((await rows())[0]).toBe("Our agents69%");
  expect(api.sent(PATH).length).toBeGreaterThan(0);
});

it("looks again while a price is on its way, and then no more", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const market = { ...THREE.polymarket.market, status: "fetching" };
  const api = open({ ...voices(), polymarket: { ...voices().polymarket, market, note: "The price is being looked up." } });
  await section();
  api.set(PATH, THREE);
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await waitFor(async () => {
    expect((await rows())[1]).toBe("Polymarket57%");
  });
  const asked = api.sent(PATH).length;
  await act(() => vi.advanceTimersByTimeAsync(30_000));
  expect(api.sent(PATH)).toHaveLength(asked);
});

it("does not take the page along when it fails", async () => {
  open(refuse(500, "Broken"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Who says what could not be loaded.");
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Sample Inc will probably go up");
});

it("answers both questions about a report", async () => {
  window.history.replaceState(null, "", "/reports?event=7");
  serve({
    "GET /events/7": AHEAD,
    "GET /events/7/runs": [listed()],
    "GET /events/7/results": [],
    "GET /events/7/who-says-what": [
      { ...THREE, question: "eps_beat" },
      voices({ question: "beats_index", agents: { chance: "0.55" }, polymarket: { note: "Polymarket never asks this." } }),
    ],
    "GET /runs/3": reportRun({ forecasts: lockedRun().forecasts }),
    "GET /sources": [],
  });
  render(<ReportsPage />);
  const said = await section();
  expect(said.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
    "Does it beat the estimate? ",
    "Does the share beat the DAX? ",
  ]);
  expect((await rows())[4]).toBe("PolymarketPolymarket never asks this.");
  expect(said.getByRole("link", { name: "Ask one model alone" })).toHaveAttribute("href", `/?event=${EVENT.id}&alone`);
});

const report = (said: object[], runs = [listed()]) => {
  window.history.replaceState(null, "", "/reports?event=7");
  serve({
    "GET /events/7": AHEAD,
    "GET /events/7/runs": runs,
    "GET /events/7/results": [],
    "GET /events/7/who-says-what": said,
    "GET /runs/3": reportRun({ forecasts: lockedRun().forecasts }),
    "GET /sources": [],
  });
  render(<ReportsPage />);
};

it("marks the one question that only fake agents have answered", async () => {
  report([
    voices({ question: "eps_beat", made_up: true, agents: { version: "9:1", run_id: 9 } }),
    voices({ question: "beats_index", made_up: false }),
  ]);
  const said = await section();
  expect(said.getAllByRole("heading").map((h) => h.textContent)).toEqual([
    "Who says what ",
    "Does it beat the estimate? Test",
    "Does the share beat the DAX? ",
  ]);
  // The rest of the page is about the real team, so the note belongs to the first question only.
  expect(said.getAllByText(/The rest of this page shows/)).toHaveLength(1);
  expect(said.getByText(/because it was the first to lock\. Only fake agents have answered this so far\.$/)).toBeVisible();
});

it("says a rule once on the page of a report, and no closing sentence about empty rows", async () => {
  const text = "There is nobody to compare the agents with yet.";
  report([voices({ question: "eps_beat", text }), voices({ question: "beats_index", text })]);
  const said = await section();
  expect(said.getAllByText("Not asked yet.")).toHaveLength(2);
  expect(said.getAllByText(/^Why/)).toHaveLength(1);
  expect(said.queryByText(text)).toBeNull();
});

it("says that a model has answered, but too late", async () => {
  const note = "One model has answered this alone, but it locked too late to count. Now it is too late to ask another one.";
  open(voices({ one_model: { note, can_ask: false } }));
  expect((await rows())[2]).toContain("One model has answered this alone, but it locked too late to count.");
  expect((await rows())[2]).not.toContain("Not asked");
});

const nothing = {
  price: null,
  bid: null,
  ask: null,
  volume: null,
  liquidity: null,
  thin: null,
  url: null,
  question: null,
  eps: null,
  eps_basis: null,
  fetched_at: null,
};

it.each([null, { ...nothing, status: "not_asked" as const }])(
  "says of a test run in a few words that nobody looked at Polymarket",
  async (market) => {
    open(voices({ made_up: true, polymarket: { market, note: "Fake agents answered. So nobody looked." } }));
    expect((await section()).getByText("Not looked up for test runs.")).toBeVisible();
  },
);

it("keeps the reason of the API if somebody did look", async () => {
  const market = { ...nothing, status: "no_market" as const };
  open(voices({ made_up: true, polymarket: { market, note: "Polymarket has no such question." } }));
  const said = await section();
  expect(said.getByText("Polymarket has no such question.")).toBeVisible();
  expect(said.queryByText("Not looked up for test runs.")).toBeNull();
});
