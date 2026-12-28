import { act, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PAID, addDocument, ask, asking, button, chat, flowStep, isBlocked, step, user } from "../test/page";
import { MARKET, OVER, PRICES_OFF, TERMS, priceListed, priceQuestion, priceRun, priceRunning } from "../test/prices";
import { EVENT, lockedRun } from "../test/samples";
import { chatAnswer, later, listedCompany, reads, refuse, refuseToAsk, serve } from "../test/server";
import { voices } from "../test/voices";
import { DEFAULT_AGENTS } from "./lineup";
import { RunPage } from "./RunPage";

/** The Run screen, when it is about the share price */
const OPEN = priceQuestion({ state: "no_forecast" });
const START = "POST /price-questions/12/runs";
const { estimate, reading } = chatAnswer();
const COST = { estimate, reading, can_start: true, reason: null, blocked_by: null };

function open(address = "/?price=12", answers: Parameters<typeof serve>[0] = {}) {
  window.history.replaceState(null, "", address);
  const api = serve({
    "GET /price-questions": [OPEN],
    "GET /price-questions/12": OPEN,
    "GET /price-questions/12/runs": [],
    "POST /price-questions/12/estimate": COST,
    [START]: { ...priceRunning(), left_out: [] },
    "GET /runs/3": priceRunning(),
    ...answers,
  });
  render(<RunPage />);
  return api;
}
const title = (text: string) => screen.findByRole("heading", { level: 1, name: text });
/** The question of a draft stands below the button, and that of a run is the title. */
const line = (text: RegExp | string) => asking().findByText(text, undefined, { timeout: 4000 });
const EXACT = /^Will Sample Inc close above \$418\.63 on 26 Jan 2099\?/;
const TITLE = "Will Sample Inc close above $418.63 on 26 Jan 2099?";
const details = () => asking().getByText("Details").parentElement;

it("says the right question from the draft to the lock", async () => {
  const api = open();
  await line(EXACT);
  const main = screen.getByRole("main");
  expect(details()).toHaveTextContent(/On Mon, 26 Jan 2099, in New York.*has to lock before/);
  expect(details()).toHaveTextContent(/usually trade.* German time/);
  expect(flowStep(/^Bull/)).toHaveTextContent("Builds the strongest case that it closes above.");
  await waitFor(() => {
    expect(api.sent("POST /price-questions/12/estimate")).toHaveLength(1);
  }, { timeout: 4000 });
  // The cost is worked out for these agents and this question, not by the chat, and saves nothing.
  expect(api.sent("POST /price-questions/12/estimate")).toEqual([{ agents: DEFAULT_AGENTS, documents: [] }]);
  expect(api.sent("POST /lineups")).toEqual([]);
  expect(api.sent("POST /chat")).toEqual([{ message: "", draft: null, documents: [] }]); // The usual lineup

  api.set("GET /runs/3", priceRun({ market: MARKET }));
  api.set("GET /price-questions/12/runs", [priceListed()]);
  await user.click(button("Start the run"));
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent(/69% ?chance of closing above \$418\.63\. Sample Inc will probably go up\./);
  });
  expect(within(result).getByRole("link", { name: "See who says what" })).toHaveAttribute(
    "href",
    expect.stringMatching(/^\/prices\?question=12/),
  );
  await title(TITLE);
  expect(result).toHaveTextContent(/57% ?says Polymarket/);
  expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
  expect(window.location.search).toBe("?price=12&run=3");
  expect(screen.queryByRole("group", { name: "Question" })).toBeNull();
  expect(await screen.findByRole("region", { name: "Earlier runs" })).toBeInTheDocument();
  expect(main).not.toHaveTextContent(/earnings|estimate of|beat|index/i);
  await user.click(flowStep(/^3 judges/));
  expect(step().getByText(/72%/)).toHaveTextContent("to close above the price asked about");
});

it("shows no price of Polymarket before the lock", async () => {
  open("/?price=12&run=3");
  await title(TITLE);
  await screen.findAllByText(/analysts are reading|Ready|Waiting|waiting/i);
  expect(document.body).not.toHaveTextContent(/57%|Polymarket/);
});

it("knows from the run alone what it is about", async () => {
  open("/?run=3", { "GET /runs/3": priceRun() });
  await title(TITLE);
});

const SHARE = "/companies/2/price-questions";
/** Nobody has asked about this share yet. */
const NEW = {
  "GET /companies": [EVENT.company, OPEN.company],
  [`GET ${SHARE}/preview`]: TERMS,
  [`POST ${SHARE}/estimate`]: COST,
  [`POST ${SHARE}`]: OPEN,
};

async function choose(company = "Sample Inc") {
  await screen.findByRole("option", { name: company });
  await user.selectOptions(screen.getByLabelText("Company"), company);
}
const ready = () =>
  waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  }, { timeout: 4000 });

it("shows what a new question would ask, and stores it only with the press on start", async () => {
  const api = open("/", NEW);
  await title("What should the agents forecast?");
  expect(screen.getByText(/^Eleven AI agents read the news/)).toBeVisible();
  expect(await line("Choose a company first.")).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
  await choose();
  await user.selectOptions(screen.getByLabelText("How far ahead"), "In a month");
  expect(await line(EXACT)).toBeVisible();
  expect(window.location.search).toBe("?share=2&in=month");
  await ready();
  expect(asking().getByText(EXACT)).toHaveTextContent(/11 agents, free\.$/);
  expect(details()).toHaveTextContent(/stores this question for good/);
  // The cost comes without storing anything.
  expect(api.sent(`POST ${SHARE}/estimate`).at(-1)).toMatchObject({ horizon: "month", agents: { length: 11 } });
  expect(api.sent(`POST ${SHARE}`)).toEqual([]);

  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(button("Cancel the run")).toHaveFocus();
  await title(TITLE);
  // What is stored is what stood on the page.
  expect(api.sent(`POST ${SHARE}`)).toEqual([{ horizon: "month", seen: TERMS }]);
  expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
  expect(window.location.search).toBe("?price=12&run=3");
});

it("finds a question that was asked before, and does not ask it twice", async () => {
  const api = open("/?share=2&in=month", {
    ...NEW,
    [`GET ${SHARE}/preview`]: refuseToAsk(409, "asked_already", { question_id: 12 }),
  });
  expect(await line(EXACT)).toBeVisible();
  expect(screen.getByLabelText("How far ahead")).toHaveDisplayValue("In a month");
  expect(asking().getByRole("link", { name: "The page of this question" })).toHaveAttribute("href", "/prices?question=12");
  await ready();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(`POST ${SHARE}`)).toEqual([]);
  expect(api.sent(START)).toHaveLength(1);
});

it.each([
  ["its terms are new", refuseToAsk(409, "terms_changed"), /The question has changed since you looked/],
  ["it was asked elsewhere", refuseToAsk(409, "asked_already", { question_id: 12 }), /just been asked somewhere else/],
  ["the answer got lost", () => Promise.reject(new TypeError("Failed to fetch")), /no question is stored twice/],
])("starts nothing if the question could not be stored, because %s", async (_, answer, words) => {
  const api = open("/?share=2", { ...NEW, [`POST ${SHARE}`]: answer });
  await line(EXACT);
  await ready();
  await user.click(button("Start the run"));
  expect(await asking().findByRole("alert")).toHaveTextContent(words);
  expect(api.sent(START)).toEqual([]);
});

it("takes two presses for one question and one run", async () => {
  const slow = later();
  const api = open("/?share=2", { ...NEW, [`POST ${SHARE}`]: slow.answer });
  await line(EXACT);
  await ready();
  await user.dblClick(button("Start the run"));
  expect(screen.getByLabelText("Company")).toBeDisabled();
  expect(button("Earnings: will they beat?")).toBeDisabled();
  slow.give(OPEN);
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(`POST ${SHARE}`)).toHaveLength(1);
  expect(api.sent(START)).toHaveLength(1);
});

it("holds on to a question that was stored although its run did not start", async () => {
  const api = open("/?share=2", { ...NEW, [START]: refuse(409, "The month has only $0.10 left") });
  await line(EXACT);
  await ready();
  await user.click(button("Start the run"));
  expect(await asking().findByRole("alert")).toHaveTextContent(
    "The question is stored, but the run did not start. The month has only $0.10 left.",
  );
  expect(window.location.search).toBe("?price=12");
  expect(screen.getByLabelText("How far ahead")).toHaveDisplayValue("On 26 Jan 2099");
  api.set(START, { ...priceRunning(), left_out: [] });
  await ready();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(`POST ${SHARE}`)).toHaveLength(1);
}, 10_000);

it("looks for the lost run of a question that is new", async () => {
  const api = open("/?share=2", { ...NEW, [START]: () => Promise.reject(new TypeError("Failed to fetch")) });
  await line(EXACT);
  await ready();
  api.set("GET /price-questions/12/runs", [
    priceListed({ status: "running", version: null, counts_for: [], locked_at: null }),
  ]);
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" }, { timeout: 4000 });
  expect(window.location.search).toBe("?price=12&run=3");
  expect(api.sent(START)).toHaveLength(1);
}, 10_000);

it("says in one sentence that there is no price yet, and what helps", async () => {
  open("/?share=2", {
    ...NEW,
    // Those of another company are there.
    "GET /companies": [listedCompany(EVENT.company), listedCompany(OPEN.company, false)],
    [`GET ${SHARE}/preview`]: refuseToAsk(409, "no_close"),
    "GET /sources": [PRICES_OFF],
  });
  expect(await line(/^No closing price of Sample Inc is stored yet/)).toBeVisible();
  expect(await asking().findByRole("button", { name: "How to connect it" })).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
  expect(asking().getByRole("link", { name: "Ask about another price" })).toHaveAttribute("href", "/prices?ask=2");
});

it("says on the first day that no share price can be asked about, and what can", async () => {
  open("/?share=2", {
    ...NEW,
    "GET /companies": [listedCompany(OPEN.company, false), listedCompany(EVENT.company, false)],
    [`GET ${SHARE}/preview`]: refuseToAsk(409, "no_close"),
    "GET /sources": [PRICES_OFF],
  });
  expect(await line(/^A share price cannot be asked about yet: no source of prices is connected/)).toBeVisible();
  await user.click(button("How to connect EODHD"));
  const steps = within(screen.getByRole("dialog"));
  expect(steps.getByText(/News comes for about two companies a day/)).toBeVisible();
  expect(steps.getByText(/The first prices of all 20 companies take about three days/)).toBeVisible();
  await user.click(steps.getByRole("button", { name: "Close" }));
  // What is stored cannot be looked up without a question, so nothing goes on saying that it is.
  await waitFor(() => {
    expect(screen.queryByText(/^Looking up what is stored/)).toBeNull();
  });
  await user.click(button("Ask about earnings"));
  expect(button("Earnings: will they beat?")).toHaveAttribute("aria-pressed", "true");
  expect(screen.queryByText(/^A share price cannot be asked about yet/)).toBeNull();
});

const TABLE = {
  title: "Closing prices of Sample Inc until 2026-12-23",
  url: "https://eodhd.com/financial-summary/SMPL.US",
  published_at: "2026-12-23T21:00:00Z",
};

it("runs on past prices alone, and says so before and after", async () => {
  const alone = { ...COST, reading: reads(0, { prices_alone: true }) };
  const api = open("/?share=2", { ...NEW, [`POST ${SHARE}/estimate`]: alone, "POST /price-questions/12/estimate": alone });
  await line(EXACT);
  await ready();
  const papers = within(screen.getByRole("region", { name: "Documents" }));
  expect(papers.getByText(/^No news and no filing is stored about this company, so the agents only read its past share prices/)).toBeVisible();
  const run = priceRun();
  const [paper] = run.documents;
  api.set("GET /runs/3", { ...run, documents: [{ ...paper, ...TABLE }] });
  api.set("GET /price-questions/12/runs", [priceListed()]);
  await user.click(button("Start the run"));
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent("The agents only had past share prices to go by, and no news or filing.");
  });
  expect(screen.getAllByRole("link", { name: /^Closing prices of Sample Inc until 23 Dec 2026/ })[0]).toBeVisible();
}, 10_000);

it("says that there is no such question, also on the first day", async () => {
  open("/?price=99", {
    "GET /companies": [listedCompany(OPEN.company, false)],
    "GET /price-questions/99": refuse(404, "No question with this id"),
    "GET /sources": [PRICES_OFF],
  });
  expect(await line(/^There is no such question/)).toBeVisible();
  expect(screen.queryByText(/^A share price cannot be asked about yet/)).toBeNull();
});

it("says that no report date is known, and where to add one", async () => {
  open("/?share=2", NEW);
  await line(EXACT);
  await user.click(button("Earnings: will they beat?"));
  // The company stays, whatever the kind.
  expect(screen.getByLabelText("Company")).toHaveDisplayValue("Sample Inc");
  expect(screen.queryByLabelText("How far ahead")).toBeNull();
  expect(await line(/^No report date of Sample Inc is known yet/)).toBeVisible();
  expect(asking().getByRole("link", { name: "Add an earnings date" })).toHaveAttribute("href", "/reports?add=2");
  expect(isBlocked("Start the run")).toBe(true);
  await choose("Example AG");
  expect(await line(/^Will Example AG beat the estimate of €1\.45\?/)).toBeVisible();
  expect(window.location.search).toBe("?event=7");
});

it("starts from one model alone if the address asks for it, and only on a press", async () => {
  const api = open("/?price=12&alone");
  await line(EXACT);
  expect(asking().getByText(EXACT)).toHaveTextContent(/1 agent, free\.$/);
  expect(screen.getByText(/^One AI agent reads the news and locks in a probability/)).toBeVisible();
  await ready();
  expect(api.sent(START)).toEqual([]);
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent("POST /lineups").at(-1)).toMatchObject({ agents: [{ role: "judge" }] });
});

const answeredBy = (...answered: string[]) => ({
  "GET /price-questions/12/who-says-what": voices({
    made_up: answered.every((model) => model.startsWith("fake:")),
    one_model: { answered, status: "locked" },
  }),
});

it("asks a model that has not answered this alone yet, and says why", async () => {
  const api = open("/?price=12&alone", answeredBy("fake:one", "fake:two"));
  await line(EXACT);
  expect(asking().getByText(/^Test model one and Test model two have already answered.*this asks Test model three\.$/)).toBeVisible();
  await ready();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent("POST /lineups").at(-1)).toMatchObject({ agents: [{ role: "judge", model: "fake:three" }] });
});

it("says before the start that a model alone will not count if all have answered", async () => {
  open("/?price=12&alone", {
    ...answeredBy(...DEFAULT_AGENTS.map(({ model }) => model)),
    "POST /price-questions/12/estimate": {
      ...COST,
      counting: { word: "first", text: "This is the run that counts.", needs_confirmation: false },
    },
    "GET /lineups": [{ id: 1, name: "Real", agents: [{ position: 1, role: "judge", model: "openrouter:vendor/a" }], created_at: OPEN.lock_before }],
  });
  await line(EXACT);
  await ready();
  expect(asking().queryByText("This is the run that counts.")).toBeNull();
  // A real model costs money and is no stand-in for a fake one.
  expect(asking().getByText(/So this one will not count\. For one that can, choose another model below/)).toBeVisible();
});

it("offers a model of a saved team when the usual one has answered alone", async () => {
  const saved = "openrouter:vendor/b";
  const api = open("/?price=12&alone", {
    ...answeredBy("openrouter:vendor/a"),
    "POST /chat": chatAnswer({ draft: { event_id: null, lineup: { name: "Draft", agents: PAID } } }),
    "GET /lineups": [{ id: 1, name: "B", agents: [{ position: 1, role: "judge", model: saved }], created_at: OPEN.lock_before }],
  });
  await line(EXACT);
  expect(asking().getByText(/So this asks vendor\/b via OpenRouter\.$/)).toBeVisible();
  await waitFor(() => {
    expect(api.sent("POST /price-questions/12/estimate").at(-1)).toEqual({
      agents: [{ role: "judge", model: saved }],
      documents_of_run: 3,
    });
  }, { timeout: 4000 });
});

it("says what helps if there is nothing to read, and takes a document added by hand", async () => {
  const api = open("/?price=12", {
    "POST /price-questions/12/estimate": { ...COST, reading: reads(0, { problem: "nothing_stored" }), can_start: true },
    "GET /sources": [PRICES_OFF],
  });
  await line(EXACT);
  expect(await asking().findByText(/^Nothing recent is stored about this company/, undefined, { timeout: 4000 })).toBeVisible();
  expect(await screen.findByText("No source of news is connected for this company.")).toBeVisible();
  expect(document.body).not.toHaveTextContent(/docker|\.env|_KEY/);
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();
  await addDocument();
  await waitFor(() => {
    expect(api.sent("POST /price-questions/12/estimate").at(-1)).toMatchObject({ documents: [{ text_bytes: expect.any(Number) as number }] });
  }, { timeout: 4000 });
  await ready();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toMatchObject([{ documents: [{ title: expect.any(String) as string }] }]);
}, 15_000);

it("cannot be started after the deadline", async () => {
  open("/?price=12", { "GET /price-questions/12": { ...OVER, state: "too_late" } });
  await line(/on 27 Jan 2020\? The deadline of this question has passed/);
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();
  expect(screen.getByRole("main")).not.toHaveTextContent("German time");
});

it("takes only the team from the chat if the message names nothing else to ask", async () => {
  const seven = [...PAID, ...PAID.slice(-2)];
  const api = open("/?price=12", {
    "POST /chat": () =>
      chatAnswer({
        changed: "The team has 7 judges.",
        about: { kind: "price", company_id: 2, horizon: "month" },
        chosen: false,
        event: null,
        draft: { event_id: null, lineup: { name: "Draft", agents: seven } },
      }),
  });
  await line(EXACT);
  await ask("7 judges");
  expect(await chat().findByText("The team has 7 judges.")).toBeVisible();
  expect(flowStep(/^7 judges/)).toBeVisible();
  await line(EXACT);
  expect(window.location.search).toBe("?price=12");
  // The cost is that of the new team for this question.
  expect(await screen.findAllByText(/\$0\.42/, undefined, { timeout: 4000 })).not.toHaveLength(0);
  expect(api.sent("POST /price-questions/12/estimate").at(-1)).toEqual({ agents: seven, documents: [] });
  expect(api.sent("POST /lineups")).toEqual([]);
  expect(api.sent("POST /chat").at(-1)).toMatchObject({ draft: { event_id: null }, about: { kind: "price" } });
});

it("says that there is no such question", async () => {
  open("/?price=99", { "GET /price-questions/99": refuse(404, "No price question with this id") });
  expect(await line(/^There is no such question/)).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
});

it("tells when the exchange is open right now, and looks at the clock again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date("2027-01-13T14:29:30Z")); // A Wednesday, 15:29 in Germany
  open();
  await line(EXACT);
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent("Shares in New York usually trade from 15:30 to 22:00 German time.");
  await act(() => vi.advanceTimersByTimeAsync(61_000));
  expect(main).toHaveTextContent("New York usually trades right now, until 22:00 German time.");
});

it("says what a lock in trading hours is worth", async () => {
  open();
  await line(EXACT);
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent("still gets its score. But the Lab leaves it out when it compares with the price alone, and compares it only with forecasts that lock in the same trading hours");
  expect(main).not.toHaveTextContent("nothing to compare");
});

it("looks for a run whose start got lost among those of this question", async () => {
  const api = open("/?price=12", { [START]: () => Promise.reject(new TypeError("Failed to fetch")) });
  await line(EXACT);
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  }, { timeout: 4000 });
  const newRun = priceListed({ status: "running", version: null, counts_for: [], locked_at: null });
  api.set("GET /price-questions/12/runs", [newRun]);
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(window.location.search).toBe("?price=12&run=3");
  expect(api.sent(START)).toHaveLength(1);
  expect(api.sent("GET /events/12/runs")).toHaveLength(0);
}, 10_000);

it("does not change what a report says", async () => {
  open(`/?event=${EVENT.id}&run=3`, { "GET /runs/3": lockedRun(), "GET /events/7/runs": [priceListed({ counts_for: ["eps_beat"] })] });
  await title("Will Example AG beat the estimate of €1.45?");
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent("69%chance of a beat. Example AG will probably beat the estimate.");
  });
  expect(screen.getByRole("group", { name: "Question" })).toHaveTextContent("Beats the estimateBeats the DAX");
  expect(screen.getByRole("main")).not.toHaveTextContent("German time");
});

it("does not call probable what the day has settled", async () => {
  const over = priceRun({ question: OVER });
  open("/?price=12&run=3", { "GET /price-questions": [OVER], "GET /price-questions/12": OVER, "GET /runs/3": over });
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent("That day is over by now.");
  });
  expect(result).not.toHaveTextContent("probably");
});

it("says that the first paid run counts, also for a question that is not stored yet", async () => {
  const text = "This is the run that counts.";
  const paid = { ...COST, counting: { word: "first", text, needs_confirmation: false } };
  const api = open("/?share=2&in=month", {
    ...NEW,
    "POST /chat": chatAnswer({ draft: { event_id: null, lineup: { name: "Draft", agents: PAID } } }),
    [`POST ${SHARE}/estimate`]: paid,
  });
  await ready();
  expect(asking().getByText(text)).toBeVisible();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
});
