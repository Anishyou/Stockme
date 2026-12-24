import { act, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PAID, ask, button, chat, flowStep, isBlocked, step, user } from "../test/page";
import { MARKET, OVER, PRICES_OFF, priceListed, priceQuestion, priceRun, priceRunning } from "../test/prices";
import { EVENT, lockedRun } from "../test/samples";
import { chatAnswer, reads, refuse, serve } from "../test/server";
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

it("says the right question from the draft to the lock", async () => {
  const api = open();
  await title("Will Sample Inc close above $418.63?");
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent(/On Mon, 26 Jan 2099, in New York.*has to lock before/);
  expect(main).toHaveTextContent(/usually trade.* German time/);
  expect(flowStep(/^Bull/)).toHaveTextContent("Builds the strongest case that it closes above.");
  await waitFor(() => {
    expect(api.sent("POST /price-questions/12/estimate")).toHaveLength(1);
  }, { timeout: 4000 });
  // The cost is worked out for these agents and this question, not by the chat, and saves nothing.
  expect(api.sent("POST /price-questions/12/estimate")).toEqual([{ agents: DEFAULT_AGENTS }]);
  expect(api.sent("POST /lineups")).toEqual([]);
  expect(api.sent("POST /chat")).toEqual([{ message: "", draft: null, documents: [] }]); // The usual lineup

  api.set("GET /runs/3", priceRun({ market: MARKET }));
  api.set("GET /price-questions/12/runs", [priceListed()]);
  await user.click(button("Start the run"));
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent(/69% ?chance of closing above \$418\.63\. Sample Inc will probably close above \$418\.63\./);
  });
  expect(within(result).getByRole("link", { name: "Read the report" })).toHaveAttribute(
    "href",
    expect.stringMatching(/^\/prices\?question=12/),
  );
  expect(result).toHaveTextContent(/57% ?says Polymarket/);
  expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
  expect(window.location.search).toBe("?price=12&run=3");
  expect(screen.queryByRole("group", { name: "Question" })).toBeNull();
  expect(await screen.findByRole("region", { name: "Runs of this question" })).toBeInTheDocument();
  expect(main).not.toHaveTextContent(/earnings|estimate of|beat|index/i);
  await user.click(flowStep(/^3 judges/));
  expect(step().getByText(/72%/)).toHaveTextContent("to close above the price asked about");
});

it("shows no price of Polymarket before the lock", async () => {
  open("/?price=12&run=3");
  await title("Will Sample Inc close above $418.63?");
  await screen.findAllByText(/analysts are reading|Ready|Waiting|waiting/i);
  expect(document.body).not.toHaveTextContent(/57%|Polymarket/);
});

it("knows from the run alone what it is about", async () => {
  open("/?run=3", { "GET /runs/3": priceRun() });
  await title("Will Sample Inc close above $418.63?");
});

it("lets both kinds be picked in one list, and keeps the reports if the questions fail", async () => {
  open("/");
  const list = await screen.findByLabelText("Report or share price");
  await waitFor(() => {
    expect(within(list).getAllByRole("group").map((group) => group.getAttribute("label"))).toEqual(["Earnings reports", "Share prices"]);
  });
  await user.selectOptions(list, "12");
  await title("Will Sample Inc close above $418.63?");
  expect(window.location.search).toBe("?price=12");
  await user.selectOptions(list, String(EVENT.id));
  await title("Example AG, before earnings");
  expect(window.location.search).toBe("?event=7");
});

it("shows only the reports if there is no list of questions", async () => {
  open("/", { "GET /price-questions": refuse(500, "Broken") });
  const list = await screen.findByLabelText("Company and report");
  expect(within(list).queryByRole("group")).toBeNull();
  await user.selectOptions(list, String(EVENT.id));
  await title("Example AG, before earnings");
});

it("reads only what is stored, and says how to get something to read", async () => {
  const api = open("/?price=12", {
    "POST /price-questions/12/estimate": { ...COST, reading: reads(0, { problem: "nothing_stored" }), can_start: true },
    "GET /sources": [PRICES_OFF],
  });
  await title("Will Sample Inc close above $418.63?");
  expect(await screen.findAllByText(/no recent news of this company is stored/, undefined, { timeout: 4000 })).not.toHaveLength(0);
  expect(await screen.findByRole("button", { name: "How to connect it" })).toBeVisible();
  expect(document.body).not.toHaveTextContent(/docker|\.env|_KEY/);
  expect(screen.queryByRole("button", { name: "Add a document" })).toBeNull();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);
});

it("cannot be started after the deadline", async () => {
  open("/?price=12", { "GET /price-questions/12": { ...OVER, state: "too_late" } });
  await title("Will Sample Inc close above $418.63?");
  expect((await screen.findAllByText(/The deadline of this question has passed/))[0]).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();
  expect(screen.getByRole("main")).not.toHaveTextContent("German time");
});

it("takes the lineup from the chat, but never leaves the question for a report", async () => {
  const seven = [...PAID, ...PAID.slice(-2)];
  const api = open("/?price=12", {
    "POST /chat": () => chatAnswer({ changed: "Drafted for Example AG.", draft: { event_id: EVENT.id, lineup: { name: "Draft", agents: seven } } }),
  });
  await title("Will Sample Inc close above $418.63?");
  await ask("research Example with 7 judges");
  expect(await chat().findByText(/I can only look up earnings reports/)).toBeVisible();
  expect(flowStep(/^7 judges/)).toBeVisible();
  await title("Will Sample Inc close above $418.63?");
  // The cost is that of the new lineup for this question.
  expect(await screen.findAllByText(/\$0\.42/, undefined, { timeout: 4000 })).not.toHaveLength(0);
  expect(api.sent("POST /price-questions/12/estimate").at(-1)).toEqual({ agents: seven });
  expect(api.sent("POST /lineups")).toEqual([]);
  expect(api.sent("POST /chat").at(-1)).toMatchObject({ draft: { event_id: null } });
});

it("says that there is no such question", async () => {
  open("/?price=99", { "GET /price-questions/99": refuse(404, "No price question with this id") });
  await title("There is no such question");
});

it("tells when the exchange is open right now, and looks at the clock again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date("2027-01-13T14:29:30Z")); // A Wednesday, 15:29 in Germany
  open();
  await title("Will Sample Inc close above $418.63?");
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent("Shares in New York usually trade from 15:30 to 22:00 German time.");
  await act(() => vi.advanceTimersByTimeAsync(61_000));
  expect(main).toHaveTextContent("New York usually trades right now, until 22:00 German time.");
});

it("says what a lock in trading hours is worth", async () => {
  open();
  await title("Will Sample Inc close above $418.63?");
  const main = screen.getByRole("main");
  expect(main).toHaveTextContent("still gets its score. But the Lab leaves it out when it compares with price only, and compares it only with forecasts that lock in the same trading hours");
  expect(main).not.toHaveTextContent("nothing to compare");
});

it("looks for a run whose start got lost among those of this question", async () => {
  const api = open("/?price=12", { [START]: () => Promise.reject(new TypeError("Failed to fetch")) });
  await title("Will Sample Inc close above $418.63?");
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  }, { timeout: 4000 });
  const newRun = priceListed({ status: "running", version: null, counts_for: [], locked_at: null });
  api.set("GET /price-questions/12/runs", [newRun]);
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(window.location.search).toBe("?price=12&run=3");
  expect(api.sent(START)).toHaveLength(1);
  expect(api.sent("GET /events/12/runs")).toHaveLength(0);
}, 10_000);

it("does not change what a report says", async () => {
  open(`/?event=${EVENT.id}&run=3`, { "GET /runs/3": lockedRun(), "GET /events/7/runs": [priceListed({ counts_for: ["eps_beat"] })] });
  await title("Example AG, before earnings");
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent("69%chance of a beat. Example AG will probably beat.");
  });
  expect(screen.getByRole("group", { name: "Question" })).toHaveTextContent("Beats the estimateBeats the DAX");
  expect(screen.getByRole("main")).not.toHaveTextContent("German time");
});
