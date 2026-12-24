import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import {
  MARKET,
  OVER,
  PRICES_OFF,
  PRICES_ON,
  QUESTION,
  marketQuestion,
  priceListed,
  priceQuestion,
  priceResult,
  priceRun,
  priceRunning,
} from "../test/prices";
import { US, left, scored } from "../test/reports";
import { EVENT } from "../test/samples";
import { later, refuse, serve } from "../test/server";
import { PricesPage } from "./PricesPage";

const user = userEvent.setup();
const ASK = `POST /companies/${US.id}/price-questions`;
const THEIRS = `GET /companies/${US.id}/market-questions`;
const main = () => screen.getByRole("main");
const headline = (text: string | RegExp) => screen.findByRole("heading", { level: 1, name: text });
const part = (name: string) => within(screen.getByRole("region", { name }));

function open(address: string, answers: Parameters<typeof serve>[0] = {}) {
  window.history.replaceState(null, "", address);
  const api = serve({
    "GET /companies": [US, EVENT.company],
    "GET /sources": [PRICES_ON],
    "GET /price-questions": [],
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
  expect(first).toHaveTextContent("Sample IncSMP, about a monthAbove $418.63the last close26 January 2099Waits for 26 January");
  expect(first).toHaveAttribute("href", "/prices?question=3");
  expect(second).toHaveTextContent(/Above \$440\.00last close \$418\.63.*No forecast yetLock before/);
  const past = part("Past").getAllByRole("link");
  expect(past.map((link) => link.getAttribute("href"))).toEqual(["/prices?question=2", "/prices?question=1"]);
  expect(past[0]).toHaveTextContent("Waits for the closing price");
  expect(screen.getByRole("link", { name: "Earnings" })).toHaveAttribute("href", "/reports");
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
  await user.click(screen.getByRole("radio", { name: /About a month/ }));
  await user.click(send);
  const title = await headline("Will Sample Inc close above $418.63?");
  expect(title).toHaveFocus();
  expect(api.sent(ASK)).toEqual([{ horizon: "month" }]);
  expect(window.location.search).toBe("?question=12");
  // Everything that makes up the question
  expect(main()).toHaveTextContent(/On Monday, 26 January 2099, in New York\. \$418\.63 was the last close, on 23 December 2098, so the question is whether the share goes up\. A forecast has to lock before/);
  expect(main()).toHaveTextContent(/usually trade.* German time/);
  expect(screen.getByRole("link", { name: "Prepare a run" })).toHaveAttribute("href", "/?price=12");
});

it("asks about another price, and reads it the German way as well", async () => {
  const api = open(`/prices?ask=${EVENT.company.id}`, { "POST /companies/1/price-questions": refuse(422, "The level is more than 10 times away from the last close, 212.3500 EUR on 2026-12-23") });
  await user.click(await screen.findByRole("radio", { name: /above another price/ }));
  expect(screen.getByText("Write down the price to beat first.")).toBeVisible();
  const field = screen.getByRole("textbox", { name: "Price to beat, in euros" });
  await user.type(field, "0");
  expect(screen.getByRole("button", { name: "Ask this question" })).toHaveAttribute("aria-disabled", "true");
  await user.clear(field);
  await user.type(field, "2150,5");
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("more than 10 times away from the last close, which was €212.35 on 23 December 2026");
  expect(alert).toHaveFocus();
  expect(api.sent("POST /companies/1/price-questions")).toEqual([{ horizon: "week", level: "2150.5" }]);
  // Polymarket asks about US shares only.
  expect(screen.getByRole("radio", { name: /Only for US shares/ })).toBeDisabled();
  await user.click(screen.getByRole("radio", { name: /About a month/ }));
  expect(screen.queryByRole("alert")).toBeNull();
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
  const form = (await screen.findByRole("button", { name: "Ask this question" })).closest("form");
  if (!form) throw new Error("No form");
  fireEvent.submit(form);
  await screen.findByRole("button", { name: "Asking" });
  fireEvent.submit(form);
  expect(api.sent(ASK)).toHaveLength(1);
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
        }),
      ],
    },
    [ASK]: refuse(409, "This question has been asked already. It is number 77"),
  });
  await user.click(await screen.findByRole("radio", { name: /The same as Polymarket asks/ }));
  expect(screen.queryByRole("group", { name: "How far ahead?" })).toBeNull();
  const day = within(await screen.findByRole("group", { name: "Monday, 26 January 2099, about a month ahead" }));
  expect(day.getByRole("radio", { name: /\$430\.00 ?Nobody has traded it yet/ })).toBeEnabled();
  expect(day.getByRole("link", { name: /\$440\.00/ })).toHaveAttribute("href", "/prices?question=41");
  expect(screen.getByText(/2 trading days would begin until then/)).toBeInTheDocument();
  expect(main()).toHaveTextContent("Its prices stay hidden here until your forecast is locked");
  expect(main()).not.toHaveTextContent("%");
  await user.click(day.getByRole("radio", { name: "Above $420.00" }));
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
  expect(api.sent(ASK)).toEqual([{ day: "2099-01-26", level: "420.0000" }]);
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

it("says how to switch closing prices on, before and after a refusal", async () => {
  open(`/prices?ask=${US.id}`, {
    "GET /sources": [PRICES_OFF],
    [ASK]: refuse(409, "No closing price of Sample Inc is known yet. Collect its data first"),
  });
  expect(await screen.findByText("EODHD_API_KEY")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Ask this question" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("No closing price of Sample Inc is stored yet");
  expect(await within(alert).findByText("docker compose up -d")).toBeVisible();
  expect(screen.getAllByText("EODHD_API_KEY")).toHaveLength(1);
});

it("offers to collect prices that are too old, if their source is on", async () => {
  open(`/prices?ask=${US.id}`, {
    [ASK]: refuse(409, "The last known close of Sample Inc is from 2026-12-11, which is too old to ask who goes up from here. Collect its data first"),
  });
  await user.click(await screen.findByRole("button", { name: "Ask this question" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("is from 11 December 2026");
  expect(await within(alert).findByRole("button")).toBeVisible();
  expect(screen.queryByText("EODHD_API_KEY")).toBeNull();
});

it("sends whoever has no company to the page that adds one", async () => {
  open("/prices?ask", { "GET /companies": [] });
  expect(await screen.findByRole("link", { name: /Add one/ })).toHaveAttribute("href", "/reports");
});

it("shows a locked forecast, each model and Polymarket beside it", async () => {
  openQuestion(QUESTION, { "GET /runs/3": priceRun({ market: MARKET }) });
  await headline("Sample Inc will probably close above $418.63");
  expect(part("Forecast").getByText("likely to close above $418.63").parentElement).toHaveTextContent("69%");
  expect(main()).toHaveTextContent("Waits for 26 January. Nothing can change the forecast now.");
  expect(within(screen.getByRole("region", { name: "How the models answered" })).getAllByRole("listitem")).toHaveLength(3);
  expect(main()).toHaveTextContent(/57% ?says Polymarket/);
  expect(screen.queryByRole("region", { name: "What happened" })).toBeNull();
  // Before its day has ended there is nothing to look at again.
  expect(screen.queryByRole("button", { name: "Look again" })).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("shows no price of Polymarket while the agents work", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = openQuestion(priceQuestion({ state: "running" }), {
    "GET /price-questions/12/runs": [priceListed({ status: "running", version: null, counts_for: [], locked_at: null })],
    "GET /runs/3": priceRunning(),
  });
  await headline("Will Sample Inc close above $418.63?");
  expect(main()).toHaveTextContent("Agents at work. The number stays hidden until the lock.");
  expect(main()).not.toHaveTextContent(/Polymarket|%/);
  expect(screen.getByRole("link", { name: "Watch the run" })).toHaveAttribute("href", "/?price=12&run=3");
  // The page finds out by itself that it has locked.
  api.set("GET /price-questions/12", QUESTION);
  api.set("GET /price-questions/12/runs", [priceListed()]);
  api.set("GET /runs/3", priceRun({ market: MARKET }));
  await act(() => vi.advanceTimersByTimeAsync(4100));
  await headline("Sample Inc will probably close above $418.63");
  expect(main()).toHaveTextContent(/57% ?says Polymarket/);
});

it("shows how close the forecast was once the result is there", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, market: MARKET, scoring: scored("right") }),
    "GET /price-questions/12/results": [priceResult()],
  });
  await headline("We said 69%. Sample Inc closed above $418.63. Right call.");
  const happened = screen.getByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("It closed above $418.63, by $11.37");
  expect(happened).toHaveTextContent("The answer was yes, we said 69%");
  expect(happened).toHaveTextContent("We were 31 points away from what happened, Polymarket 43 points.");
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("$430.00");
  expect(screen.queryByText(/Waits for/)).toBeNull();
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
  await headline("Sample Inc will probably close above $418.63");
  expect(main()).toHaveTextContent("Loading the result.");
});

it("does not compare a close in another currency", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, market: MARKET, scoring: left("does_not_match") }),
    "GET /price-questions/12/results": [priceResult({ currency: "EUR" })],
  });
  await headline("We said 69%. Sample Inc closed at €430.00, which is in another currency than the question.");
  const happened = screen.getByRole("region", { name: "What happened" });
  expect(happened).toHaveTextContent("The closing price is in another currency than the forecast.");
  expect(happened).not.toHaveTextContent(/above|below|, by/);
});

it("puts only a price that Polymarket really had on the line", async () => {
  openQuestion(OVER, {
    "GET /runs/3": priceRun({ question: OVER, market: { ...MARKET, status: "other_question" }, scoring: scored("right") }),
    "GET /price-questions/12/results": [priceResult()],
  });
  const happened = await screen.findByRole("region", { name: "What happened" });
  await waitFor(() => {
    expect(happened).toHaveTextContent("We were 31 points away from what happened.");
  });
  expect(happened).not.toHaveTextContent("Polymarket");
});

it("does not send anybody to watch a run that is too late to lock", async () => {
  openQuestion(priceQuestion({ state: "running", lock_before: "2020-01-01T00:00:00Z" }), {
    "GET /price-questions/12/runs": [priceListed({ status: "running", version: null, counts_for: [], locked_at: null })],
    "GET /runs/3": priceRunning(),
  });
  expect(await screen.findByText(/Too late for a forecast/)).toBeVisible();
  expect(await screen.findByRole("region", { name: "Runs" })).toBeVisible();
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
  await headline(/will probably close above/);
  expect(main()).toHaveTextContent("Waits for the closing price. It comes by itself");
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
  expect(await dialog.findByText(/No closing price of 27 January 2020 is stored yet/)).toBeVisible();
  expect(api.sent("POST /price-questions/12/recheck")).toEqual([{ reason: "Prices came in" }]);

  api.set("POST /price-questions/12/recheck", { outcome: "new", result: priceResult() });
  api.set("GET /price-questions/12", OVER);
  api.set("GET /price-questions/12/results", [priceResult()]);
  api.set("GET /runs/3", priceRun({ question: OVER, scoring: scored("right") }));
  await user.click(look);
  expect(await dialog.findByText(/The closing price is recorded/)).toBeVisible();
  await headline(/Right call\.$/);
});

it("says that it is too late, and leads to a new question", async () => {
  openQuestion(priceQuestion({ state: "no_forecast", lock_before: "2020-01-01T00:00:00Z" }), {
    "GET /price-questions/12/runs": [],
  });
  await headline("Will Sample Inc close above $418.63?");
  expect(main()).toHaveTextContent("Too late for a forecast. None locked before the deadline.");
  expect(screen.getByRole("link", { name: "Ask a new question" })).toHaveAttribute("href", "/prices?ask=2");
  expect(screen.queryByRole("link", { name: "Prepare a run" })).toBeNull();
});

it.each([
  ["runs", "The runs and forecasts could not be loaded", "Result"],
  ["results", "The result could not be loaded", "Runs"],
])("keeps the rest of the page when the %s fail", async (what, text, rest) => {
  const api = openQuestion(QUESTION, { [`GET /price-questions/12/${what}`]: refuse(500, "Broken") });
  expect(await screen.findByText(new RegExp(text))).toHaveTextContent("Broken.");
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
  expect(screen.getByRole("link", { name: "All price questions" })).toHaveAttribute("href", "/prices");
});
