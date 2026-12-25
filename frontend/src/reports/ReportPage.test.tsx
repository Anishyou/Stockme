import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { NewResult } from "../api/types";
import { user } from "../test/page";
import {
  AHEAD,
  OUT,
  RIGHT,
  WRONG,
  epsResult,
  indexResult,
  left,
  listed,
  reportRun,
  scoredRun,
  source,
} from "../test/reports";
import { EVENT, lockedRun } from "../test/samples";
import { later, refuse, serve } from "../test/server";
import { voices } from "../test/voices";
import { ReportsPage } from "./ReportsPage";

const REPORT = `GET /events/${EVENT.id}`;
const RUNS = `GET /events/${EVENT.id}/runs`;
const RESULTS = `GET /events/${EVENT.id}/results`;
const STORE = `POST /events/${EVENT.id}/results`;
const VOICES = `GET /events/${EVENT.id}/who-says-what`;
const CHANGE = `PATCH /events/${EVENT.id}`;

type Answers = Parameters<typeof serve>[0];
const open = (answers: Answers = {}) => {
  const api = serve({
    [REPORT]: OUT,
    [RUNS]: [listed()],
    [RESULTS]: [],
    [VOICES]: [voices({ question: "eps_beat" }), voices({ question: "beats_index", agents: { chance: "0.55" } })],
    "GET /runs/3": scoredRun(left("result_missing")),
    "GET /sources": [source()],
    ...answers,
  });
  render(<ReportsPage />);
  return api;
};
const headline = (text: string | RegExp) => screen.findByRole("heading", { level: 1, name: text });
const dialog = () => within(screen.getByRole("dialog"));
const type = (label: string | RegExp, value: string) => {
  fireEvent.change(dialog().getByLabelText(label), { target: { value } });
};
const press = (name: string | RegExp) => user.click(dialog().getByRole("button", { name }));
const comeBack = () => {
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
};
/** So long the button that stores takes no press after it has come up. */
const settle = () => act(() => new Promise((done) => setTimeout(done, 850)));

beforeEach(() => {
  window.history.replaceState(null, "", `/reports?event=${EVENT.id}`);
});

it("shows the locked forecast, its arguments and what comes next", async () => {
  const run = lockedRun();
  open({ [REPORT]: AHEAD, "GET /runs/3": reportRun({ forecasts: run.forecasts }) });
  await headline("Example AG will probably beat the estimate");
  const forecast = within(screen.getByRole("region", { name: "Forecast" }));
  expect(forecast.getAllByText("69%")[0]).toBeVisible();
  expect(forecast.getByText(/estimate of €1.45 per share/)).toBeVisible();
  expect(screen.getByText(/55% chance of beating the DAX. Example AG could go either way/)).toBeVisible();
  expect((await forecast.findAllByText("Polymarket"))[0]).toBeVisible();
  expect(screen.getByText("<b>Claim</b> of bull")).toBeVisible();
  const changed = screen.getByRole("region", { name: "What changed since last quarter" });
  expect(changed).toHaveTextContent("It is less sure of its growth.");
  const parts = screen.getAllByRole("region").map((part) => part.getAttribute("aria-label"));
  expect(parts.indexOf("What changed since last quarter")).toBe(parts.indexOf("Arguments") + 1);
  expect(screen.getByText(/record here what it said/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /Record/ })).toBeNull();
  expect(document.body.innerHTML).not.toMatch(/do-not-show-this|"salt"/);
  expect(document.title).toBe("Example AG, 2027-Q1 · Stockme");
});

it("shows no number of a run that is not locked, and looks again until it is", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = open({
    [REPORT]: AHEAD,
    [RUNS]: [listed({ status: "running", finished_at: null, locked_at: null, counts_for: [] })],
  });
  await headline("Will Example AG beat?");
  expect(screen.getByText(/stays hidden until the lock/)).toBeVisible();
  expect(screen.getByRole("link", { name: "Watch the run" })).toHaveAttribute("href", "/?event=7&run=3");
  expect(document.querySelector("main")?.textContent).not.toMatch(/\d%/);
  expect(api.sent("GET /runs/3")).toEqual([]);

  api.set(RUNS, [listed()]);
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await headline("Example AG will probably beat the estimate");
});

it("says what to do without a forecast", async () => {
  open({ [REPORT]: AHEAD, [RUNS]: [] });
  await headline("Will Example AG beat?");
  expect(screen.getByRole("link", { name: "Prepare a run" })).toHaveAttribute("href", "/?event=7");
  expect(screen.getByText("No agents have worked on this report yet.")).toBeVisible();
  expect(await screen.findByText(/No source of news, dates or prices is connected yet/)).not.toHaveTextContent("KEY");
});

it("says that a past report can no longer be forecast", async () => {
  open({ [RUNS]: [] });
  await headline("Example AG without a forecast");
  expect(screen.getByText(/can no longer be forecast/)).toBeVisible();
  expect(screen.queryByRole("link", { name: "Prepare a run" })).toBeNull();
  expect(screen.getByRole("button", { name: "Record the reported figure" })).toBeVisible();
});

it("judges both questions once the results are there", async () => {
  open({ [RESULTS]: [indexResult(), epsResult()], "GET /runs/3": scoredRun(RIGHT, WRONG) });
  await headline("We said 69%. Example AG beat. Right call.");
  const happened = within(screen.getByRole("region", { name: "What happened" }));
  expect(happened.getByRole("heading", { name: "It beat, by 7 cents" })).toBeVisible();
  expect(happened.getByRole("heading", { name: "The stock fell behind the DAX, by 1.6 points" })).toBeVisible();
  // The headline says it already.
  expect(screen.getAllByText(/Right call/)).toHaveLength(1);
  // It could go either way before the result, so it is not wrong after it.
  expect(happened.getByText("Too close to call, 55 points short of a sure no.")).toBeVisible();
});

it("does not judge a forecast that was too late", async () => {
  open({ "GET /runs/3": scoredRun(left("locked_late")), [RESULTS]: [epsResult()] });
  await headline("We said 69%. It does not count.");
  expect(document.body.textContent).not.toMatch(/(Right|Wrong) call/);
});

it("shows what was typed once more, and stores it once", async () => {
  const api = open();
  api.set(STORE, () => {
    api.set(RESULTS, [epsResult({ reported_eps: "1.2340" })]);
    api.set("GET /runs/3", scoredRun(WRONG));
    return epsResult({ reported_eps: "1.2340" });
  });
  await user.click(await screen.findByRole("button", { name: "Record the reported figure" }));
  type("Reported earnings per share", "1.234");
  expect(dialog().getByText(/Read as €1.234, with a decimal point. For thousands, write 1234/)).toBeVisible();
  type("Source address", "https://example.com/q1");
  await press("Check it once more");
  expect(dialog().getByText("€1.234")).toBeVisible();
  expect(dialog().getByText(/stored for good/)).toBeVisible();
  // The second press of a double click must not store anything.
  await press("Store it for good");
  expect(api.sent(STORE)).toEqual([]);

  await settle();
  await user.dblClick(dialog().getByRole("button", { name: "Store it for good" }));
  await headline("We said 69%. Example AG missed. Wrong call.");
  expect(screen.queryByRole("dialog")).toBeNull();
  const typed: NewResult = {
    question: "eps_beat",
    reported_eps: "1.234",
    eps_basis: "ifrs",
    currency: "EUR",
    source_url: "https://example.com/q1",
  };
  expect(api.sent(STORE)).toEqual([typed]);
});

it("refuses a number that could be read in two ways, and an odd source", async () => {
  open();
  await user.click(await screen.findByRole("button", { name: "Record the reported figure" }));
  type("Reported earnings per share", "1.234,50");
  type("Source address", "https://example.com/q1");
  await press("Check it once more");
  expect(dialog().getByRole("alert")).toHaveTextContent("Reported earnings per share: Write it without signs");
  type("Reported earnings per share", "1234,50");
  expect(dialog().queryByRole("alert")).toBeNull();
  type("Source address", "javascript:alert(1)");
  await press("Check it once more");
  expect(dialog().getByRole("alert")).toHaveTextContent("has to start with https://");
});

it("records the first session with commas and a minus", async () => {
  const api = open({ [RESULTS]: [epsResult()], [STORE]: indexResult() });
  await user.click(await screen.findByRole("button", { name: "Record the first session" }));
  type(/Change of the share/, "−1,2");
  type(/Change of the DAX/, "0.4");
  type("Source address", "https://example.com/prices");
  await press("Check it once more");
  expect(dialog().getByText("−1.2%")).toBeVisible();
  await settle();
  await press("Store it for good");
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(api.sent(STORE)).toEqual([
    {
      question: "beats_index",
      share_change_pct: "-1.2",
      index_change_pct: "0.4",
      source_url: "https://example.com/prices",
    },
  ]);
});

it("corrects a result with a reason and keeps the history in sight", async () => {
  const fixed = epsResult({ id: 5, number: 2, reported_eps: "1.4000", reason: "Typed wrongly" });
  const api = open({ [RESULTS]: [epsResult()] });
  api.set(STORE, () => {
    api.set(RESULTS, [fixed, epsResult()]);
    api.set("GET /runs/3", scoredRun(WRONG));
    return fixed;
  });
  await user.click(await screen.findByRole("button", { name: "Correct: Reported earnings per share" }));
  expect(dialog().getByLabelText("Reported earnings per share")).toHaveValue("1.52");
  type("Why it is corrected", " Typed wrongly ");
  await press("Check it once more");
  expect(dialog().getByRole("alert")).toHaveTextContent("This is what is stored already.");
  type("Reported earnings per share", "1.4");
  await press("Check it once more");
  expect(dialog().getByText("Instead of").nextSibling).toHaveTextContent("€1.52, IFRS");
  await settle();
  await press("Store it for good");
  await headline("We said 69%. Example AG missed. Wrong call.");
  expect(api.sent(STORE)).toMatchObject([{ reported_eps: "1.4", reason: "Typed wrongly", corrects: 1 }]);
  const results = within(screen.getByRole("region", { name: "Results" }));
  expect(results.getByText("Corrected once")).toBeVisible();
  expect(results.getByText("€1.52, IFRS")).toBeInTheDocument();
});

async function send(api: ReturnType<typeof open>) {
  await user.click(await screen.findByRole("button", { name: "Record the reported figure" }));
  type("Reported earnings per share", "1.52");
  type("Source address", "https://example.com/q1");
  await press("Check it once more");
  await settle();
  await press("Store it for good");
  return api;
}
const lost = () => {
  throw new TypeError("Failed to fetch");
};

it("looks for a result after a lost answer instead of sending it again", async () => {
  const api = open();
  api.set(STORE, () => {
    api.set(RESULTS, [epsResult()]);
    api.set("GET /runs/3", scoredRun(RIGHT));
    return lost();
  });
  await send(api);
  await headline("We said 69%. Example AG beat. Right call.");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(api.sent(STORE)).toHaveLength(1);
});

it("does not send again while nobody knows whether it is stored", async () => {
  const api = open();
  api.set(STORE, () => {
    api.set(RESULTS, lost);
    return lost();
  });
  await send(api);
  expect(await dialog().findByRole("alert")).toHaveTextContent("not clear whether this is stored");
  api.set(RESULTS, []);
  await press("Look again");
  expect(await dialog().findByRole("button", { name: "Store it for good" })).toBeVisible();
  expect(dialog().getByRole("alert")).toHaveTextContent("not in the history");
  expect(api.sent(STORE)).toHaveLength(1);
});

it("finds a lost result that arrived late, before it sends it once more", async () => {
  const api = open({ [STORE]: lost });
  await send(api);
  expect(await dialog().findByRole("alert")).toHaveTextContent("not in the history");
  api.set(RESULTS, [epsResult()]);
  await press("Store it for good");
  expect(await screen.findByRole("heading", { name: "It is stored" })).toBeVisible();
  expect(dialog().getByRole("status")).toHaveTextContent("It is in the history once.");
  expect(dialog().getByRole("button", { name: "Done" })).toHaveFocus();
  expect(api.sent(STORE)).toHaveLength(1);
});

it("says nothing about a lost answer once the next try has stored it", async () => {
  const api = open({ [STORE]: lost });
  await send(api);
  expect(await dialog().findByRole("alert")).toBeVisible();
  api.set(STORE, epsResult());
  await press("Store it for good");
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(api.sent(STORE)).toHaveLength(2);
});

it("turns into a correction if another tab was faster", async () => {
  const api = open();
  api.set(STORE, () => {
    api.set(RESULTS, [epsResult({ reported_eps: "1.60" })]);
    return refuse(409, "This question has a result already. To correct it, give a reason and the number of the result that you correct");
  });
  await send(api);
  expect(await dialog().findByRole("alert")).toHaveTextContent("another result has been recorded: €1.60, IFRS");
  expect(await dialog().findByLabelText("Why it is corrected")).toBeVisible();
  expect(dialog().getByLabelText("Reported earnings per share")).toHaveValue("1.52");
  type("Why it is corrected", "Read again");
  await press("Check it once more");
  expect(dialog().getByText("Instead of").nextSibling).toHaveTextContent("€1.60, IFRS");
  await settle();
  api.set(STORE, epsResult({ number: 2 }));
  await press("Store it for good");
  await waitFor(() => {
    expect(api.sent(STORE)).toMatchObject([{ question: "eps_beat" }, { reason: "Read again", corrects: 1 }]);
  });
});

/** Opens a correction of 1.52, while somebody else corrects it to 1.99 without this page knowing. */
async function overtaken(change: () => void) {
  const theirs = epsResult({
    id: 5,
    number: 2,
    reported_eps: "1.9900",
    source_url: "https://example.com/theirs",
    reason: "Theirs",
  });
  const api = open({ [RESULTS]: [epsResult()] });
  await user.click(await screen.findByRole("button", { name: "Correct: Reported earnings per share" }));
  // Coming back to the page loads the new one behind the form, which does not notice.
  api.set(RESULTS, [theirs, epsResult()]);
  api.set(STORE, ({ corrects }: NewResult) =>
    corrects === 2
      ? epsResult({ number: 3 })
      : refuse(409, "The newest result of this question is number 2, not 1. Look at it before you correct it"),
  );
  comeBack();
  await waitFor(() => {
    expect(api.sent(RESULTS)).toHaveLength(2);
  });
  change();
  type("Why it is corrected", "Better");
  await press("Check it once more");
  await settle();
  await press("Store it for good");
  expect(await dialog().findByRole("alert")).toHaveTextContent("another result has been recorded: €1.99, IFRS");
  expect(screen.getByRole("dialog").querySelector("form")).toHaveFocus();
  return api;
}

it("never puts an old figure back by correcting only its address", async () => {
  const api = await overtaken(() => {
    type("Source address", "https://example.com/better");
  });
  expect(api.sent(STORE)).toMatchObject([{ reported_eps: "1.52", corrects: 1 }]);
  expect(dialog().getByLabelText("Reported earnings per share")).toHaveValue("1.99");
  expect(dialog().getByLabelText("Source address")).toHaveValue("https://example.com/better");
  await press("Check it once more");
  await settle();
  await press("Store it for good");
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(api.sent(STORE)[1]).toMatchObject({ reported_eps: "1.99", corrects: 2 });
});

it("keeps a typed figure when somebody else was faster", async () => {
  await overtaken(() => {
    type("Reported earnings per share", "1.4");
  });
  expect(dialog().getByRole("alert")).toHaveTextContent("Nothing of yours is stored.");
  expect(dialog().getByLabelText("Reported earnings per share")).toHaveValue("1.4");
  // Not the address of the other result, which says something else.
  expect(dialog().getByLabelText("Source address")).toHaveValue(epsResult().source_url);
});

it("does not call a first try that arrived late the work of somebody else", async () => {
  const api = open({ [STORE]: lost });
  await send(api);
  expect(await dialog().findByRole("alert")).toHaveTextContent("not in the history");
  api.set(RESULTS, [epsResult()]);
  await press("Change something");
  type("Reported earnings per share", "1.53");
  await press("Check it once more");
  await settle();
  await press("Store it for good");
  await waitFor(() => {
    expect(dialog().getByRole("alert")).toHaveTextContent("It may be your own first try");
  });
  expect(dialog().getByRole("alert")).not.toHaveTextContent("Nothing of yours");
  expect(api.sent(STORE)).toHaveLength(1);
});

it("takes a lost correction for stored only if it came after the one it corrects", async () => {
  // Number 1 said the same once, and number 2 replaced it.
  const history = [epsResult({ id: 5, number: 2, reported_eps: "1.6", reason: "x" }), epsResult()];
  const api = open({ [RESULTS]: history, [STORE]: lost });
  await user.click(await screen.findByRole("button", { name: "Correct: Reported earnings per share" }));
  type("Reported earnings per share", "1.52");
  type("Why it is corrected", "It was right before");
  await press("Check it once more");
  await settle();
  await press("Store it for good");
  expect(await dialog().findByRole("alert")).toHaveTextContent("not in the history");
  expect(api.sent(STORE)).toHaveLength(1);
});

it("knows that nothing can lose more than all", async () => {
  open({ [RESULTS]: [epsResult()] });
  await user.click(await screen.findByRole("button", { name: "Record the first session" }));
  type("Source address", "https://example.com/prices");
  type(/Change of the DAX/, "0.4");
  type(/Change of the share/, "-100.5");
  await press("Check it once more");
  expect(dialog().getByRole("alert")).toHaveTextContent("Nothing can lose more than 100 percent.");
  type(/Change of the share/, "-100");
  await press("Check it once more");
  expect(dialog().getByText("−100%")).toBeVisible();
});

it("goes on from the headline when the last missing result is stored", async () => {
  const api = open({ [RESULTS]: [epsResult()] });
  await user.click(await screen.findByRole("button", { name: "Record the first session" }));
  type(/Change of the share/, "-1.2");
  type(/Change of the DAX/, "0.4");
  type("Source address", "https://example.com/prices");
  await press("Check it once more");
  await settle();
  api.set(STORE, () => {
    api.set(RESULTS, [indexResult(), epsResult()]);
    return indexResult();
  });
  await press("Store it for good");
  await waitFor(() => {
    expect(screen.queryByRole("button", { name: "Record the first session" })).toBeNull();
  });
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
});

it("sends only what was changed, because a sent field stops following the source", async () => {
  const slow = later();
  const follows = { ...AHEAD, report_at_follows_source: true, eps_estimate_follows_source: true };
  const api = open({ [REPORT]: follows, [CHANGE]: slow.answer });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  expect(dialog().getAllByText(/Follows the source now/)).toHaveLength(2);
  expect(dialog().getByLabelText("Basis")).toBeDisabled();
  await press("Save the change");
  expect(dialog().getByRole("alert")).toHaveTextContent("Nothing is different yet.");
  type("Estimate of earnings per share", "1,5");
  expect(dialog().getByText(/keep the estimate they were asked about/)).toBeVisible();
  await press("Save the change");
  await press("Saving");
  slow.give(follows);
  await waitFor(() => {
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  expect(api.sent(CHANGE)).toEqual([{ eps_estimate: "1.5" }]);
});

it("warns that an estimate from a source goes away with its basis", async () => {
  const follows = { ...AHEAD, eps_estimate_follows_source: true };
  const api = open({ [REPORT]: follows, [RUNS]: [], [CHANGE]: follows });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  type("Basis", "gaap");
  expect(dialog().getByText(/goes away with this change/)).toBeVisible();
  await user.click(dialog().getByRole("checkbox"));
  await press("Save the change");
  await waitFor(() => {
    expect(api.sent(CHANGE)).toEqual([{ eps_basis: "gaap", eps_estimate: "1.45" }]);
  });
});

it("shows a refused change in plain words and keeps what was typed", async () => {
  open({
    [CHANGE]: refuse(
      409,
      "The report time has passed and this event has runs or results, so it cannot move into the future",
    ),
  });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  type("Report time", "2099-05-01T10:00");
  await press("Save the change");
  expect(await dialog().findByRole("alert")).toHaveTextContent("this report has runs or results");
  expect(dialog().getByLabelText("Report time")).toHaveValue("2099-05-01T10:00");
});

const FOLLOWS = { ...AHEAD, report_at_follows_source: true, eps_estimate_follows_source: true };

/** The source changes the report while the form is open, and the page loads it again. */
async function changedBehindTheForm(before: object, after: object) {
  const api = open({ [REPORT]: before, [CHANGE]: after });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  api.set(REPORT, after);
  comeBack();
  expect(await dialog().findByText(/has changed since this form was opened/)).toBeVisible();
  return api;
}

it("does not send back a report time that the source has moved", async () => {
  const api = await changedBehindTheForm(FOLLOWS, { ...FOLLOWS, report_at: "2099-04-17T07:00:00+02:00" });
  type("Estimate of earnings per share", "2.05");
  await press("Save the change");
  await waitFor(() => {
    expect(api.sent(CHANGE)).toEqual([{ eps_estimate: "2.05" }]);
  });
});

it("does not take away an estimate that the source has filled in", async () => {
  const api = await changedBehindTheForm({ ...FOLLOWS, eps_estimate: null }, { ...FOLLOWS, eps_estimate: "2.2200" });
  type("Report time", "2099-05-01T10:00");
  await press("Save the change");
  await waitFor(() => {
    expect(api.sent(CHANGE)).toEqual([{ report_at: new Date("2099-05-01T10:00").toISOString() }]);
  });
});

it("does not send a time that is only shown on the clocks of another place", async () => {
  // It has seconds, which the field does not know.
  const api = open({ [REPORT]: { ...FOLLOWS, report_at: "2099-04-22T05:00:30Z" }, [CHANGE]: FOLLOWS });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  type("Time in", "America/New_York");
  expect(dialog().getByLabelText("Report time")).toHaveValue("2099-04-22T01:00");
  type("Estimate of earnings per share", "2.05");
  await press("Save the change");
  await waitFor(() => {
    expect(api.sent(CHANGE)).toEqual([{ eps_estimate: "2.05" }]);
  });
});

it("stands a year that is half typed", async () => {
  open({ [REPORT]: AHEAD });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  type("Time in", "America/New_York");
  for (const year of ["0002", "0020", "0202"]) {
    type("Report time", `${year}-04-22T07:00`);
    expect(dialog().queryByText(/clocks go/)).toBeNull();
  }
  type("Report time", "2027-11-07T01:30");
  expect(dialog().getByText(/show this time twice. The first one is meant/)).toBeVisible();
  type("Report time", "2027-03-14T02:30");
  expect(dialog().getByText(/does not exist there/)).toBeVisible();
});

it("warns about every forecast that a new time would shut out", async () => {
  open({
    [RUNS]: [listed({ id: 4, lineup_id: 2, version: "2:1" }), listed()],
    "GET /runs/4": reportRun({ id: 4 }),
  });
  await user.click(await screen.findByRole("button", { name: "Change the report" }));
  type("Report time", "2020-03-01T10:00");
  expect(dialog().getByText(/2 forecasts have locked after this time/)).toBeVisible();
});

const TWO = [
  listed({ id: 4, lineup_id: 2, version: "2:1", locked_at: "2020-04-02T10:00:00Z" }),
  listed(),
];

it("lets the owner choose between lineups and keeps the choice in the address", async () => {
  const other = scoredRun(WRONG, left("result_missing"), reportRun({ id: 4 }));
  const forecasts = other.forecasts.map((f) => ({ ...f, median: "0.31" }));
  open({
    [RUNS]: TWO,
    [RESULTS]: [epsResult()],
    "GET /runs/3": scoredRun(RIGHT),
    "GET /runs/4": { ...other, forecasts },
  });
  await headline("We said 69%. Example AG beat. Right call.");
  await user.click(screen.getByRole("button", { name: /Team 2/ }));
  await headline("Team 2 said 31%. Example AG beat. Wrong call.");
  expect(screen.getByRole("button", { name: /Team 2/ })).toHaveAttribute("aria-pressed", "true");
  expect(new URLSearchParams(window.location.search).get("version")).toBe("2:1");
});

it("does not say that nobody forecast what another lineup did", async () => {
  window.history.replaceState(null, "", `/reports?event=${EVENT.id}&version=2:1`);
  const [first, second] = TWO;
  open({
    [RUNS]: [{ ...first, counts_for: ["beats_index"] }, second],
    [RESULTS]: [epsResult(), indexResult()],
    "GET /runs/4": reportRun({ id: 4 }),
  });
  const happened = within(await screen.findByRole("region", { name: "What happened" }));
  expect(happened.getByText(/This team gave no forecast for it, but another one above did/)).toBeVisible();
  expect(happened.queryByText(/Nobody/)).toBeNull();
});

it("says that no source brings back an estimate that was removed", async () => {
  open({ [REPORT]: { ...AHEAD, eps_estimate: null } });
  expect(await screen.findByText("Removed by you. No source fills it in.")).toBeVisible();
});

it("says what each run is worth", async () => {
  open({
    [RUNS]: [
      listed({ id: 6, counts_for: [] }),
      listed({ id: 5, lineup_id: 2, version: "2:1", counts_for: ["eps_beat"] }),
      listed(),
    ],
    "GET /runs/5": reportRun({ id: 5 }),
  });
  const runs = within(await screen.findByRole("region", { name: "Earlier runs" }));
  expect(runs.getAllByText("Locked, the first of its team")).toHaveLength(1);
  expect(runs.getAllByText("Locked, but not the first of its team")).toHaveLength(1);
  expect(runs.getAllByText("Locked, the first of its team for the earnings")).toHaveLength(1);
});

it("reads the clock again when somebody comes back after a long sleep", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  open({ [REPORT]: AHEAD });
  await headline("Example AG will probably beat the estimate");
  // Asleep, the clock goes on but no timer does.
  vi.setSystemTime(new Date("2099-05-01T00:00:00Z"));
  comeBack();
  await headline(/We said 69%/);
});

it("believes the service that a report is out, even if the clock here is behind", async () => {
  open({ [REPORT]: { ...AHEAD, state: "result_missing" } });
  await headline(/We said 69%/);
  expect(screen.getByRole("button", { name: "Record the reported figure" })).toBeVisible();
});

it("never sets a timer that is longer than a browser can count", async () => {
  const timer = vi.spyOn(globalThis, "setTimeout");
  open({ [REPORT]: AHEAD });
  await headline("Example AG will probably beat the estimate");
  await waitFor(() => {
    // Anything longer would fire at once, again and again.
    expect(Math.max(...timer.mock.calls.map(([, ms]) => ms ?? 0))).toBe(2 ** 31 - 1);
  });
  timer.mockRestore();
});

it("turns at the report time, also if that is more than one timer away", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const day = 86_400_000;
  vi.setSystemTime(new Date(AHEAD.report_at).getTime() - 30 * day);
  open({ [REPORT]: AHEAD });
  await headline("Example AG will probably beat the estimate");
  await act(() => vi.advanceTimersByTimeAsync(29 * day));
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("will probably beat the estimate");
  await act(() => vi.advanceTimersByTimeAsync(day));
  await headline(/We said 69%/);
});

it("says calmly that there is no such report", async () => {
  window.history.replaceState(null, "", "/reports?event=99");
  open();
  await headline("There is no such report");
  expect(screen.getByRole("link", { name: "All earnings forecasts" })).toHaveAttribute("href", "/reports");
});

it.each([true, false])("keeps the band on the page of a report that fake agents forecast: %s", async (fake) => {
  const run = lockedRun();
  const agents = fake ? run.agents : run.agents.map((agent) => ({ ...agent, model: "openrouter:v/a" }));
  open({ [REPORT]: AHEAD, "GET /runs/3": reportRun({ agents }) });
  await headline("Example AG will probably beat the estimate");
  if (fake) expect(screen.getByRole("note")).toHaveTextContent("Test mode. These agents are fake");
  else expect(screen.queryByRole("note")).toBeNull();
});

it("marks tests in the list of teams and in the list of runs", async () => {
  const run = lockedRun();
  const real = run.agents.map((agent) => ({ ...agent, model: "openrouter:v/a" }));
  open({
    [RUNS]: [{ ...TWO[0], made_up: true }, listed()],
    "GET /runs/3": reportRun({ agents: real }),
    "GET /runs/4": reportRun({ id: 4, version: "2:1" }),
  });
  const teams = within(await screen.findByRole("group", { name: "Show the forecast of" })).getAllByRole("button");
  const runs = within(screen.getByRole("region", { name: "Earlier runs" })).getAllByRole("listitem");
  const marked = (items: HTMLElement[]) =>
    items.filter((item) => within(item).queryByText("Test")).map((item) => /Team \d/i.exec(item.textContent)?.[0]);
  expect(marked(teams)).toEqual(["Team 2"]);
  expect(marked(runs)).toEqual(["team 2"]);
});

const earlier = {
  source: "finnhub-earnings",
  report_date: "2020-04-21",
  hour: null,
  report_at: "2020-04-20T22:00:00Z",
  seen_at: null,
};
const DISPUTED: Answers = {
  [REPORT]: { ...OUT, earlier_report: earlier },
  "GET /runs/3": scoredRun(left("time_disputed"), left("time_disputed")),
  [RESULTS]: [epsResult()],
};

it("shows both times if the source names an earlier one, and corrects ours", async () => {
  const api = open({ ...DISPUTED, [RUNS]: [listed({ locked_at: "2020-04-21T10:00:00Z" })], [CHANGE]: OUT });
  await headline("We said 69%. It does not count yet.");
  const forecast = screen.getByRole("region", { name: "Forecast" });
  expect(forecast).toHaveTextContent("now says 21 Apr 2020. That is 20 Apr 2020, 22:00 at the earliest. Here it is 22 Apr 2020, 05:00.");
  await user.click(screen.getByRole("button", { name: "Correct the time" }));
  expect(dialog().getByText(/^A forecast has locked after this time/)).toBeVisible();
  await settle();
  api.set(REPORT, { ...OUT, report_at: earlier.report_at });
  await press("Save the change");
  expect(api.sent(CHANGE)).toEqual([{ report_at: "2020-04-20T22:00:00.000Z" }]);
  await waitFor(() => {
    expect(screen.queryByText(/may have come earlier/)).toBeNull();
  });
});

it("keeps our time against the source", async () => {
  const api = open({ ...DISPUTED, [CHANGE]: OUT });
  const keep = await screen.findByRole("button", { name: "Keep the time here" });
  api.set(REPORT, OUT);
  api.set("GET /runs/3", scoredRun(RIGHT));
  await user.click(keep);
  await headline("We said 69%. Example AG beat. Right call.");
  expect(api.sent(CHANGE)).toEqual([{ refused_source_time: earlier.report_at }]);
  await waitFor(() => {
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
  });
});

const decision = (change: object) => ({
  refused_source_time: earlier.report_at,
  decided_at: "2020-04-23T10:00:00Z",
  result_was_known: false,
  ...change,
});

it("says when the source had the figure before our time", async () => {
  const seen = { ...earlier, hour: null, seen_at: "2020-04-21T16:00:00Z" };
  open({ ...DISPUTED, [REPORT]: { ...OUT, earlier_report: seen } });
  expect(await screen.findByText(/already had the reported figure on 21 Apr 2020, 16:00/)).toHaveTextContent(
    "for a report of 21 Apr 2020. That is 20 Apr 2020, 22:00 at the earliest. Here it is 22 Apr 2020, 05:00.",
  );
});

it("says openly that a time was chosen after the result, and takes it back", async () => {
  const kept = { ...OUT, time_decision: decision({ result_was_known: true }) };
  const api = open({ [REPORT]: kept, [CHANGE]: OUT });
  const said = await screen.findByText(/You kept the one here on 23 Apr/);
  expect(said).toHaveTextContent("A result was already known then, so this choice was not blind.");
  const back = decision({ refused_source_time: null, result_was_known: true });
  api.set(REPORT, { ...OUT, earlier_report: earlier, time_decision: back });
  await user.click(screen.getByRole("button", { name: "Take this back" }));
  expect(await screen.findByRole("button", { name: "Keep the time here" })).toBeVisible();
  expect(screen.getByText(/now it is open again/)).toHaveTextContent("not blind");
  expect(api.sent(CHANGE)).toEqual([{ refused_source_time: null }]);
});

it("says a correction only if the result was known", async () => {
  const corrected = (known: boolean) => ({
    ...OUT,
    time_decision: decision({ refused_source_time: null, result_was_known: known }),
  });
  open({ [REPORT]: corrected(true) });
  expect(await screen.findByText(/You changed the one here/)).toHaveTextContent("not blind");
  expect(screen.queryByRole("button", { name: "Take this back" })).toBeNull();
  cleanup();
  open({ [REPORT]: corrected(false) });
  await screen.findByRole("region", { name: "Forecast" });
  expect(screen.queryByText(/You changed/)).toBeNull();
});
