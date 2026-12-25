import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import {
  OVER,
  PRICES_OFF,
  PRICES_ON,
  QUESTION,
  TERMS,
  listedForecast,
  listedResult,
  marketQuestion,
  priceListed,
  priceQuestion,
  priceResult,
  priceRun,
  priceRunning,
} from "../test/prices";
import { US, left, scored } from "../test/reports";
import { EVENT } from "../test/samples";
import { later, refuse, refuseToAsk, serve } from "../test/server";
import { SILENT, THREE, voices } from "../test/voices";
import { PricesPage } from "./PricesPage";

const user = userEvent.setup();
const ASK = `POST /companies/${US.id}/price-questions`;
const PREVIEW = `GET /companies/${US.id}/price-questions/preview`;
const THEIRS = `GET /companies/${US.id}/market-questions`;
const VOICES = "GET /price-questions/12/who-says-what";
const main = () => screen.getByRole("main");
const canAsk = () =>
  waitFor(() => {
    expect(screen.getByRole("button", { name: "Ask this question" })).toHaveAttribute("aria-disabled", "false");
  });
const press = async () => {
  await canAsk();
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
};
/** The page begins with a price of one's own, so this is a click away. */
const takeTheClose = async () => {
  await user.click(await screen.findByRole("radio", { name: /^Will it go up/ }));
};
const headline = (text: string | RegExp) => screen.findByRole("heading", { level: 1, name: text });
const part = (name: string) => within(screen.getByRole("region", { name }));

function open(address: string, answers: Parameters<typeof serve>[0] = {}) {
  window.history.replaceState(null, "", address);
  const api = serve({
    "GET /companies": [US, EVENT.company],
    "GET /sources": [PRICES_ON],
    "GET /price-questions": [],
    [PREVIEW]: TERMS,
    ...answers,
  });
  render(<PricesPage />);
  return api;
}

/** The page of one question. Its runs, newest first, answer to their numbers. */
const openQuestion = (question = QUESTION, answers: Parameters<typeof serve>[0] = {}) =>
  open(`/prices?question=${question.id}`, {
    [`GET /price-questions/${question.id}`]: question,
    [`GET /price-questions/${question.id}/runs`]: [priceListed()],
    [`GET /price-questions/${question.id}/results`]: [],
    [`GET /price-questions/${question.id}/who-says-what`]: voices(),
    "GET /runs/3": priceRun({ question }),
    ...answers,
  });

it("lists open questions by day and past ones after them, each with what it waits for", async () => {
  open("/prices", {
    "GET /price-questions": [
      { ...OVER, id: 1 },
      { ...OVER, id: 2, state: "result_missing" },
      priceQuestion({ id: 3 }),
      priceQuestion({ id: 4, state: "no_forecast", level: "440.0000", level_kind: "chosen" }),
    ],
  });
  await screen.findByRole("region", { name: "Open" });
  const [first, second] = part("Open").getAllByRole("link");
  expect(first).toHaveTextContent("Sample IncSMP, about a monthAbove $418.63 the last close26 Jan 2099Waits for 26 Jan 2099");
  expect(first).toHaveAttribute("href", "/prices?question=3");
  expect(second).toHaveTextContent(/Above \$440\.00 last close \$418\.63.*No forecast yetLock before/);
  const past = part("Past").getAllByRole("link");
  expect(past.map((link) => link.getAttribute("href"))).toEqual(["/prices?question=2", "/prices?question=1"]);
  expect(past[0]).toHaveTextContent("Waits for the closing price");
  expect(screen.getByRole("link", { name: "Earnings" })).toHaveAttribute("href", "/reports");
});

it("says in the list what we said, what came of it, and how much that is worth", async () => {
  const past = (id: number, change: Partial<typeof OVER>) => ({ ...OVER, id, ...change });
  open("/prices", {
    "GET /price-questions": [
      past(1, { forecast: listedForecast({ call: "right" }), result: listedResult() }),
      past(2, { forecast: listedForecast({ call: "wrong", versions: 3 }), result: listedResult({ close: "400.0000", answer: false }) }),
      past(3, { forecast: listedForecast({ median: "0.500000", call: "no_call", made_up: true }), result: listedResult() }),
      past(4, { result: listedResult({ close: "215.0000", shares: "2" }) }),
      past(5, { forecast: listedForecast(), state: "result_missing" }),
      priceQuestion({ id: 6, forecast: listedForecast({ median: "0.310000" }) }),
      priceQuestion({ id: 7, state: "no_forecast" }),
    ],
  });
  await screen.findByRole("region", { name: "Past" });
  const row = (id: number) => {
    const found = screen.getAllByRole("link").find((link) => link.getAttribute("href") === `/prices?question=${id}`);
    if (!found) throw new Error(`No row ${id}`);
    return found;
  };
  expect(row(1)).toHaveTextContent(/We said 69% ?RightClosed at \$430\.00$/);
  expect(row(1)).not.toHaveTextContent(/version|Test/);
  expect(row(2)).toHaveTextContent(/We said 69%The first of 3 versionsWrongClosed at \$400\.00$/);
  expect(row(3)).toHaveTextContent(/We said 50% TestToo close to call/);
  expect(row(4)).toHaveTextContent(/No forecastClosed at \$430\.00, counted without the split$/);
  expect(row(5)).toHaveTextContent(/69% chanceProbably yesWaits for the closing price$/);
  expect(row(6)).toHaveTextContent(/31% chanceProbably notWaits for 26 Jan 2099$/);
  expect(row(7)).not.toHaveTextContent(/We said|chance/);
});

it("explains itself without any question, and says why there is no list", async () => {
  open("/prices");
  expect(await screen.findByText("No question yet")).toBeVisible();
  expect(screen.getAllByRole("link", { name: "Ask a question" })).toHaveLength(1);
  cleanup();
  open("/prices", { "GET /price-questions": refuse(400, "The database is asleep") });
  expect(await screen.findByRole("alert")).toHaveTextContent("The database is asleep.");
});

it("asks who goes up, and lands on the page of the question", async () => {
  const api = open("/prices?ask", {
    [ASK]: priceQuestion({ state: "no_forecast" }),
    "GET /price-questions/12": priceQuestion({ state: "no_forecast" }),
    "GET /price-questions/12/runs": [],
    "GET /price-questions/12/results": [],
  });
  const send = await screen.findByRole("button", { name: "Ask this question" });
  expect(send).toHaveAttribute("aria-disabled", "true");
  await user.selectOptions(screen.getByLabelText("Company"), String(US.id));
  await takeTheClose();
  await user.click(screen.getByRole("radio", { name: /About a month/ }));
  await screen.findByRole("heading", { level: 2, name: "Will Sample Inc close above $418.63?" });
  expect(main()).toHaveTextContent(/Day ?Mon, 26 Jan 2099.*Last close ?\$418\.63 ?On 23 Dec 2098.*Lock before ?29 Dec 2098/);
  expect(api.sent(ASK)).toEqual([]);
  await press();
  const title = await headline("Will Sample Inc close above $418.63?");
  expect(title).toHaveFocus();
  expect(api.sent(ASK)).toEqual([{ horizon: "month", seen: TERMS }]);
  expect(window.location.search).toBe("?question=12");
  // Everything that makes up the question
  expect(main()).toHaveTextContent(/On Mon, 26 Jan 2099, in New York\. \$418\.63 was the last close, on 23 Dec 2098, so the question is whether the share goes up\. A forecast has to lock before/);
  expect(main()).toHaveTextContent(/usually trade.* German time/);
  expect(screen.getByRole("link", { name: "Prepare a run" })).toHaveAttribute("href", "/?price=12");
});

it("shows the question with another price while it is typed, also the German way", async () => {
  const { company } = EVENT;
  const path = `/companies/${company.id}/price-questions`;
  const terms = { ...TERMS, currency: "EUR", last_close: "212.3500", level_kind: "chosen" as const };
  const api = open(`/prices?ask=${company.id}`, {
    [`GET ${path}/preview`]: terms,
    [`GET ${path}/preview?horizon=week&level=2150.5`]: { ...terms, level: "2150.5000" },
    [`GET ${path}/preview?horizon=week&level=21505`]: refuseToAsk(422, "level_too_far", { last_close: "212.3500", last_close_day: "2026-12-23", currency: "EUR" }),
    [`POST ${path}`]: { ...priceQuestion(), company },
  });
  await user.click(await screen.findByRole("radio", { name: /above another price/ }));
  expect(screen.getByText("Write down the price to beat first.")).toBeVisible();
  const field = screen.getByRole("textbox", { name: "Price to beat, in euros" });
  await user.type(field, "21505");
  expect(await screen.findByText(/more than ten times above or below the last close, which was €212\.35 on 23 Dec 2026/)).toBeVisible();
  const send = screen.getByRole("button", { name: "Ask this question" });
  expect(send).toHaveAttribute("aria-disabled", "true");
  expect(screen.getByText("It cannot be asked like this. The reason stands above.")).toBeVisible();
  // It appears while somebody types, so it takes nothing away from the field.
  expect(field).toHaveFocus();
  await user.clear(field);
  await user.type(field, "2150,5");
  await screen.findByRole("heading", { level: 2, name: /above €2150\.50\?/ });
  await press();
  expect(api.sent(`POST ${path}`)).toEqual([{ horizon: "week", level: "2150.5", seen: { ...terms, level: "2150.5000" } }]);
});

it("knows Polymarket only for US shares", async () => {
  open(`/prices?ask=${EVENT.company.id}`);
  expect(await screen.findByRole("radio", { name: /Only for US shares/ })).toBeDisabled();
});

it("does not leave the question before on show while the next one is worked out", async () => {
  open(`/prices?ask=${US.id}`);
  await takeTheClose();
  await canAsk();
  await user.click(screen.getByRole("radio", { name: /About three months/ }));
  expect(screen.queryByRole("heading", { level: 2 })).toBeNull();
  expect(screen.getByText("Working out the exact question.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Ask this question" })).toHaveAttribute("aria-disabled", "true");
  await canAsk();
});

it("shows the new terms if they changed, and stores nothing before they are confirmed", async () => {
  const newer = { ...TERMS, level: "425.0000", last_close: "425.0000", last_close_day: "2098-12-24" };
  const slow = later();
  const api = open(`/prices?ask=${US.id}`, { [ASK]: refuseToAsk(409, "terms_changed") });
  await takeTheClose();
  await canAsk();
  api.set(PREVIEW, slow.answer);
  await press();
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The question has changed since you looked");
  expect(alert).toHaveFocus();
  // The old terms are gone at once, so that nobody confirms them a second time.
  expect(screen.queryByText(/418\.63/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
  slow.give(newer);
  await screen.findByRole("heading", { level: 2, name: "Will Sample Inc close above $425.00?" });
  expect(main()).toHaveTextContent("On 24 Dec 2098");
  expect(api.sent(ASK)).toHaveLength(1);
  api.set(ASK, priceQuestion());
  await press();
  expect(api.sent(ASK)).toEqual([{ horizon: "week", seen: TERMS }, { horizon: "week", seen: newer }]);
});

it("keeps the question on show when the answer gets lost, to ask it again", async () => {
  const api = open(`/prices?ask=${US.id}`, { [ASK]: refuse(502, "Bad gateway") });
  await takeTheClose();
  await press();
  expect(await screen.findByRole("alert")).toHaveTextContent("Try it again: no question is stored twice.");
  expect(screen.getByRole("heading", { level: 2 })).toBeVisible();
  await press();
  expect(api.sent(ASK)).toHaveLength(2);
});

it("keeps trying while the preview does not come", async () => {
  open(`/prices?ask=${US.id}`, { [PREVIEW]: refuse(500, "Broken") });
  await takeTheClose();
  expect(await screen.findByText("This page keeps trying.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Ask this question" })).toHaveAttribute("aria-disabled", "true");
  expect(screen.queryByText(/cannot be asked like this/)).toBeNull();
});

it.each([
  ["12.34567", "This price cannot be used. At most 4 digits after the point."],
  ["12345678901", "This price cannot be used. At most 10 digits before the point."],
  ["0,00", "The price to beat has to be above zero."],
  [",", "Write down the price to beat first."],
])("says why %s is no price to beat", async (typed, why) => {
  open(`/prices?ask=${US.id}`);
  await user.click(await screen.findByRole("radio", { name: /above another price/ }));
  await user.type(screen.getByRole("textbox"), typed);
  expect(screen.getByText(why)).toBeVisible();
  expect(screen.getByRole("button", { name: "Ask this question" })).toHaveAttribute("aria-disabled", "true");
});

it("asks only once, however often the form is sent", async () => {
  const slow = later();
  const api = open(`/prices?ask=${US.id}`, { [ASK]: slow.answer });
  await takeTheClose();
  await canAsk();
  const form = screen.getByRole("button", { name: "Ask this question" }).closest("form");
  if (!form) throw new Error("No form");
  fireEvent.submit(form);
  await screen.findByRole("button", { name: "Asking" });
  fireEvent.submit(form);
  expect(api.sent(ASK)).toHaveLength(1);
  // And what is on show stays the question that was sent.
  expect(screen.getByRole("combobox", { name: "Company" })).toBeDisabled();
  expect(screen.getByRole("radio", { name: /About a month/ })).toBeDisabled();
});

it("lets go of a question of Polymarket when the company changes", async () => {
  const other = { ...US, id: 9, name: "Zeta Inc", ticker: "ZTA" };
  const api = open(`/prices?ask=${US.id}`, {
    "GET /companies": [US, other],
    [THEIRS]: { held_back: "", questions: [marketQuestion()] },
    "GET /companies/9/market-questions": { held_back: "", questions: [] },
  });
  await user.click(await screen.findByRole("radio", { name: /The same as Polymarket asks/ }));
  await user.click(await screen.findByRole("radio", { name: "Above $420.00" }));
  await user.selectOptions(screen.getByLabelText("Company"), "9");
  expect(await screen.findByText(/has no open question/)).toBeVisible();
  expect(screen.getByText("Pick one of Polymarket’s questions first.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
  expect(api.sent("POST /companies/9/price-questions")).toEqual([]);
});

it("takes over a question of Polymarket, without any price of it", async () => {
  const api = open(`/prices?ask=${US.id}`, {
    [THEIRS]: {
      held_back: "Prices are held back",
      questions: [
        marketQuestion(),
        marketQuestion({ level: "430.0000", traded: false }),
        marketQuestion({ level: "440.0000", question_id: 41 }),
        marketQuestion({
          day: "2098-12-28",
          can_ask: false,
          horizon: null,
          reason: "Between now and the close on 2098-12-28, 2 trading days begin. It has to be 3 to 70",
          code: "too_near",
        }),
      ],
    },
    [ASK]: refuseToAsk(409, "asked_already", { question_id: 77 }),
  });
  await user.click(await screen.findByRole("radio", { name: /The same as Polymarket asks/ }));
  expect(screen.queryByRole("group", { name: "How far ahead?" })).toBeNull();
  const day = within(await screen.findByRole("group", { name: "Mon, 26 Jan 2099, about a month ahead" }));
  expect(day.getByRole("radio", { name: /\$430\.00 ?Nobody has traded it yet/ })).toBeEnabled();
  expect(day.getByRole("link", { name: /\$440\.00/ })).toHaveAttribute("href", "/prices?question=41");
  expect(screen.getByText(/This day is too near/)).toBeInTheDocument();
  expect(main()).toHaveTextContent("Its prices stay hidden here until your forecast is locked");
  expect(main()).not.toHaveTextContent("%");
  await user.click(day.getByRole("radio", { name: "Above $420.00" }));
  await press();
  expect(api.sent(ASK)).toEqual([{ day: "2099-01-26", level: "420.0000", seen: TERMS }]);
  expect(await screen.findByRole("link", { name: "Open it" })).toHaveAttribute("href", "/prices?question=77");
});

it("never repeats what the service says when Polymarket fails, since a price could be in it", async () => {
  const api = open(`/prices?ask=${US.id}`, { [THEIRS]: refuse(503, "Polymarket says 0.57 and broke down") });
  await user.click(await screen.findByRole("radio", { name: /The same as Polymarket asks/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Polymarket’s questions could not be loaded");
  expect(document.body).not.toHaveTextContent("0.57");
  api.set(THEIRS, { held_back: "", questions: [] });
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText(/has no open question about closing prices/)).toBeVisible();
});

it("says once that closing prices are not connected, and shows the steps on request", async () => {
  open(`/prices?ask=${US.id}`, { "GET /sources": [PRICES_OFF], [PREVIEW]: refuseToAsk(409, "no_close") });
  await takeTheClose();
  expect(await screen.findByText(/No closing price of Sample Inc is stored yet/)).toBeVisible();
  const how = await screen.findAllByRole("button", { name: "How to connect it" });
  expect(how).toHaveLength(1);
  expect(document.body).not.toHaveTextContent(/docker|\.env|_KEY/);
  await user.click(screen.getByRole("button", { name: "How to connect it" }));
  const steps = within(screen.getByRole("dialog", { name: "Connect EODHD" }));
  expect(steps.getByText("docker compose up -d")).toBeVisible();
  expect(steps.getByText("EODHD_API_KEY=")).toBeVisible();
});

it("collects prices that are too old, and then shows the question by itself", async () => {
  const api = open(`/prices?ask=${US.id}`, {
    [PREVIEW]: refuseToAsk(409, "close_too_old", { last_close_day: "2026-12-11" }),
    [`POST /companies/${US.id}/collect`]: [],
  });
  await takeTheClose();
  expect(await screen.findByText(/is from 11 Dec 2026/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "How to connect it" })).toBeNull();
  const collect = await screen.findByRole("button", { name: /Collect now/ });
  api.set(PREVIEW, TERMS);
  await user.click(collect);
  const title = await screen.findByRole("heading", { level: 2, name: "Will Sample Inc close above $418.63?" });
  // The button is gone, so the keyboard goes on at the question.
  await waitFor(() => {
    expect(title.closest("[role=status]")).toHaveFocus();
  });
  await canAsk();
});

it("sends whoever has no company to the page that adds one", async () => {
  open("/prices?ask", { "GET /companies": [] });
  expect(await screen.findByRole("link", { name: /Add one/ })).toHaveAttribute("href", "/reports");
});

it("shows a locked forecast, each model and Polymarket beside it", async () => {
  openQuestion(QUESTION, { "GET /price-questions/12/who-says-what": THREE });
  await headline("Sample Inc will probably go up");
  expect(part("Forecast").getByText("chance of closing above $418.63").parentElement).toHaveTextContent("69%");
  expect(main()).toHaveTextContent("Waits for 26 Jan 2099. Nothing can change the forecast now.");
  expect(within(screen.getByRole("region", { name: "How the models answered" })).getAllByRole("listitem")).toHaveLength(3);
  expect(await part("Who says what").findByText("57%")).toBeVisible();
  expect(part("What changed since last quarter").getByText("It is less sure of its growth.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "What happened" })).toBeNull();
  // Before its day has ended there is nothing to look at again.
  expect(screen.queryByRole("button", { name: "Look again" })).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
});

it.each([true, false])("says when the forecast locked in trading hours: %s", async (duringTrading) => {
  openQuestion(QUESTION, { "GET /runs/3": priceRun({ duringTrading }) });
  await headline("Sample Inc will probably go up");
  const note = screen.queryByText(/locked during trading hours.*does not compare it with the price alone/);
  expect(note !== null).toBe(duringTrading);
});

it("shows no price of Polymarket while the agents work", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = openQuestion(priceQuestion({ state: "running" }), {
    "GET /price-questions/12/runs": [priceListed({ status: "running", version: null, counts_for: [], locked_at: null })],
    "GET /runs/3": priceRunning(),
    [VOICES]: SILENT,
  });
  await headline("Will Sample Inc close above $418.63?");
  expect(main()).toHaveTextContent("Agents at work. The number stays hidden until the lock.");
  expect(main()).not.toHaveTextContent(/Polymarket|%/);
  expect(screen.getByRole("link", { name: "Watch the run" })).toHaveAttribute("href", "/?price=12&run=3");
  // The page finds out by itself that it has locked.
  api.set("GET /price-questions/12", QUESTION);
  api.set("GET /price-questions/12/runs", [priceListed()]);
  api.set("GET /runs/3", priceRun());
  api.set(VOICES, THREE);
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await headline("Sample Inc will probably go up");
  expect(await part("Who says what").findByText("57%")).toBeVisible();
});

it("shows how close the forecast was once the result is there", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, scoring: scored("right") }),
    "GET /price-questions/12/results": [priceResult()],
  });
  await headline("We said 69%. Sample Inc closed above $418.63. Right call.");
  const happened = screen.getByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("$11.37 above the price to beat");
  // The headline has said the call, and once is enough.
  expect(main().textContent.match(/Right call/g)).toHaveLength(1);
  expect(happened).toHaveTextContent("One question proves little");
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("$430.00");
  expect(screen.queryByText(/Waits for/)).toBeNull();
});

it("shows our agents as the list does, although one model alone was first", async () => {
  const team = priceRun();
  const alone = priceRun({ median: "0.310000" });
  openQuestion(QUESTION, {
    "GET /price-questions/12/runs": [
      priceListed({ id: 4, lineup_id: 2, version: "2:p2", locked_at: "2020-04-02T10:00:00Z" }),
      priceListed(),
    ],
    "GET /runs/3": { ...alone, agents: alone.agents.filter(({ role }) => role === "judge").slice(0, 1) },
    "GET /runs/4": { ...team, id: 4 },
  });
  await headline("Sample Inc will probably go up");
  expect(part("Forecast").getByText("chance of closing above $418.63").parentElement).toHaveTextContent("69%");
  expect(main()).toHaveTextContent("One model alone never goes before a team.");
});

it("finds out by itself what happened, and whether we were right", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = openQuestion({ ...OVER, state: "result_missing" }, {
    "GET /runs/3": priceRun({ question: OVER, scoring: left("result_missing") }),
  });
  await headline("Sample Inc will probably go up");
  api.set("GET /price-questions/12", OVER);
  api.set("GET /price-questions/12/results", [priceResult()]);
  api.set("GET /runs/3", priceRun({ question: OVER, scoring: scored("right") }));
  await act(() => vi.advanceTimersByTimeAsync(60_100));
  await headline(/^We said 69%/);
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await headline(/Right call\.$/);
  // Now everything is known, so nobody has to be asked again.
  const before = api.sent("GET /runs/3").length;
  await act(() => vi.advanceTimersByTimeAsync(120_000));
  expect(api.sent("GET /runs/3")).toHaveLength(before);
});

it.each([
  ["failed to load", refuse(500, "Broken"), "The runs and forecasts could not be loaded"],
  ["are still on their way", () => new Promise(() => undefined), "Loading the runs and forecasts."],
])("says nothing about our forecast when the runs %s", async (_, runs, text) => {
  openQuestion(OVER, {
    "GET /price-questions/12/runs": runs,
    "GET /price-questions/12/results": [priceResult()],
  });
  const happened = await screen.findByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("It closed above $418.63");
  expect(main()).toHaveTextContent(text);
  expect(main()).not.toHaveTextContent(/no forecast|Nobody|judge/i);
  await headline("Will Sample Inc close above $418.63?");
});

it("says that there was no forecast if that is known", async () => {
  openQuestion(OVER, {
    "GET /price-questions/12/runs": [],
    "GET /price-questions/12/results": [priceResult()],
  });
  expect(await screen.findByText(/Nobody forecast this/)).toBeVisible();
});

it("shows the page although the result never comes", async () => {
  openQuestion(QUESTION, { "GET /price-questions/12/results": () => new Promise(() => undefined) });
  await headline("Sample Inc will probably go up");
  expect(main()).toHaveTextContent("Loading the result.");
});

it("does not compare a close in another currency", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, scoring: left("does_not_match") }),
    "GET /price-questions/12/results": [priceResult({ currency: "EUR" })],
  });
  await headline("We said 69%. Sample Inc closed at €430.00, which is in another currency than the question.");
  const happened = screen.getByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("The closing price is in another currency than the forecast.");
  expect(happened).not.toHaveTextContent(/above|below|, by/);
});

it("does not send anybody to watch a run that is too late to lock", async () => {
  openQuestion(priceQuestion({ state: "running", lock_before: "2020-01-01T00:00:00Z" }), {
    "GET /price-questions/12/runs": [priceListed({ status: "running", version: null, counts_for: [], locked_at: null })],
    "GET /runs/3": priceRunning(),
  });
  expect(await screen.findByText(/Too late for a forecast/)).toBeVisible();
  expect(await screen.findByRole("region", { name: "Earlier runs" })).toBeVisible();
  expect(screen.queryByRole("link", { name: "Watch the run" })).toBeNull();
});

it("goes on at the first new row after the whole list is shown", async () => {
  open("/prices", {
    "GET /price-questions": Array.from({ length: 23 }, (_, i) => priceQuestion({ id: i + 1 })),
  });
  await user.click(await screen.findByRole("button", { name: "Show all 23" }));
  const rows = part("Open").getAllByRole("link");
  expect(rows).toHaveLength(23);
  expect(rows[20]).toHaveFocus();
});

it("explains a split, and keeps what was corrected", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, scoring: scored("right") }),
    "GET /price-questions/12/results": [
      priceResult({ id: 2, number: 2, close: "215.0000", shares: "2.0000000000", reason: "The source had an error" }),
      priceResult(),
    ],
  });
  await headline(/^We said 69%/);
  const happened = screen.getByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("one has become 2");
  expect(happened).toHaveTextContent("$430.00");
  const result = screen.getByRole("region", { name: "Result" });
  expect(result).toHaveTextContent("Corrected, because: The source had an error");
  expect(within(result).getByText("Corrected once")).toBeVisible();
});

it("looks again only with a reason, and says what came of it", async () => {
  const missing: typeof OVER = { ...OVER, state: "result_missing" };
  const api = openQuestion(missing, {
    "POST /price-questions/12/recheck": { outcome: "no_close", result: null },
  });
  await headline(/will probably go up/);
  expect(main()).toHaveTextContent("Waits for the closing price. It comes when prices are collected the next time.");
  await user.click(screen.getByRole("button", { name: "Look again" }));
  const dialog = within(screen.getByRole("dialog"));
  const why = dialog.getByLabelText("Why look again?");
  expect(why).toHaveFocus();
  // Nothing but the reason can be typed in.
  expect(dialog.getAllByRole("textbox")).toHaveLength(1);
  const look = dialog.getByRole("button", { name: "Look again" });
  expect(look).toHaveAttribute("aria-disabled", "true");
  await user.type(why, "Prices came in");
  await user.click(look);
  expect(await dialog.findByText(/No closing price of 27 Jan 2020 is stored yet/)).toBeVisible();
  expect(api.sent("POST /price-questions/12/recheck")).toEqual([{ reason: "Prices came in" }]);

  api.set("POST /price-questions/12/recheck", { outcome: "new", result: priceResult() });
  api.set("GET /price-questions/12", OVER);
  api.set("GET /price-questions/12/results", [priceResult()]);
  api.set("GET /runs/3", priceRun({ question: OVER, scoring: scored("right") }));
  await user.click(look);
  expect(await dialog.findByText(/The closing price is recorded/)).toBeVisible();
  await headline(/Right call\.$/);
});

it("says in the words of the service why a split keeps a result back", async () => {
  openQuestion({ ...OVER, state: "result_missing" }, {
    "POST /price-questions/12/recheck": { outcome: "splits_unknown", note: "It is recorded about a week later by itself.", result: null },
  });
  await headline(/will probably go up/);
  await user.click(screen.getByRole("button", { name: "Look again" }));
  const dialog = within(screen.getByRole("dialog"));
  await user.type(dialog.getByLabelText("Why look again?"), "Curious");
  await user.click(dialog.getByRole("button", { name: "Look again" }));
  expect(await dialog.findByText("It is recorded about a week later by itself.")).toBeVisible();
});

it("says that it is too late, and leads to a new question", async () => {
  openQuestion(priceQuestion({ state: "no_forecast", lock_before: "2020-01-01T00:00:00Z" }), {
    "GET /price-questions/12/runs": [],
  });
  await headline("Will Sample Inc close above $418.63?");
  expect(main()).toHaveTextContent("Too late for a forecast. None locked before the deadline.");
  expect(screen.getByRole("link", { name: "Ask a new question" })).toHaveAttribute("href", "/?share=2&in=week");
  expect(screen.queryByRole("link", { name: "Prepare a run" })).toBeNull();
});

it.each([
  ["runs", "The runs and forecasts could not be loaded", "Result"],
  ["results", "The result could not be loaded", "Earlier runs"],
])("keeps the rest of the page when the %s fail", async (what, text, rest) => {
  const api = openQuestion(QUESTION, { [`GET /price-questions/12/${what}`]: refuse(500, "Broken") });
  expect(await screen.findByText(new RegExp(text))).toHaveTextContent("Something went wrong on the server.");
  expect(screen.getByRole("region", { name: rest })).toBeVisible();
  expect(screen.getByRole("region", { name: "The question" })).toBeVisible();
  api.set(`GET /price-questions/12/${what}`, []);
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(screen.queryByText(new RegExp(text))).toBeNull();
  });
});

it("knows a question that is not there, and one that is still loading", async () => {
  const slow = later();
  open("/prices?question=99", { "GET /price-questions/99": slow.answer });
  await headline("Loading the question");
  slow.give(refuse(404, "No price question with this id"));
  await headline("There is no such question");
  expect(screen.getByRole("link", { name: "All share price forecasts" })).toHaveAttribute("href", "/prices");
});

it("promises no closing price while its source is not connected", async () => {
  openQuestion(QUESTION, { "GET /sources": [PRICES_OFF] });
  await headline("Sample Inc will probably go up");
  await waitFor(() => {
    expect(main()).toHaveTextContent("The closing price cannot arrive yet, because no price service is connected.");
  });
  expect(screen.getByRole("region", { name: "Result" })).not.toHaveTextContent("price service");
  expect(main()).not.toHaveTextContent("comes by itself");
  await user.click(screen.getByRole("button", { name: "How to connect it" }));
  expect(screen.getByRole("dialog", { name: "Connect EODHD" })).toBeVisible();
  cleanup();
  openQuestion(QUESTION, { "GET /sources": [{ ...PRICES_OFF, usable: true, daily: true }] });
  await headline("Sample Inc will probably go up");
  expect(main()).toHaveTextContent("The closing price of that day comes by itself.");
});

it("says all the time that fake agents made a forecast up", async () => {
  openQuestion(QUESTION, { "GET /runs/3": priceRun() });
  await headline("Sample Inc will probably go up");
  expect(screen.getAllByText(/are fake|made up|make up/)).toHaveLength(1);
  expect(screen.getByRole("note")).toHaveTextContent(
    "Test mode. These agents are fake and make up every answer.",
  );
});

it.each([
  ["loads", () => later().answer],
  ["fails", () => new Response("", { status: 500 })],
])("promises nothing about the closing price while the list of sources %s", async (_, answer) => {
  openQuestion(QUESTION, { "GET /sources": answer() });
  await headline("Sample Inc will probably go up");
  expect(main()).toHaveTextContent("The closing price of that day follows.");
  expect(main()).not.toHaveTextContent(/comes by itself|once closing prices are connected/);
});
