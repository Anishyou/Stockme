import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import {
  DOCUMENT,
  PAID,
  RUNS,
  START,
  addDocument,
  ask,
  button,
  chat,
  draftOf,
  flowStep,
  isBlocked,
  openReady,
  paidAnswer,
  pickEvent,
  settle,
  step,
  user,
} from "../test/page";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { chatAnswer, later, reads, refuse, serve } from "../test/server";
import { DEFAULT_AGENTS, setCount } from "./lineup";
import { RunPage } from "./RunPage";

/** Everything here is about money: what starts, how often, and at which price. */

type Asked = { message: string; draft: { lineup: { agents: unknown[] } } | null; documents: object[] };
type Api = ReturnType<typeof serve>;

const MONTH = {
  limit_usd: "20",
  spent_usd: "0",
  open_runs_usd: "0",
  left_usd: "20",
  month_ends_at: "2027-05-01T00:00:00Z",
};
const listed = (change = {}) => ({
  id: 3,
  lineup_id: 1,
  lineup_name: "Mine",
  status: "running",
  error: null,
  started_at: "2027-04-01T10:00:00Z",
  finished_at: null,
  budget_usd: "2",
  spent_usd: "0",
  ...change,
});
const said = (api: Api) => (api.sent("POST /chat") as Asked[]).filter((q) => q.message !== "");
const priced = (api: Api) =>
  (api.sent("POST /chat") as Asked[]).filter((q) => q.message === "" && q.draft);
const lose = () => {
  throw new TypeError("Failed to fetch");
};
/** Answers the chat only when it is told to, and prices at once. */
const slowChat = (slow: ReturnType<typeof later>) => ({ message }: Asked) =>
  message === "" ? chatAnswer() : slow.answer();

let seven: ReturnType<typeof chatAnswer>;
beforeEach(() => {
  seven = chatAnswer({ changed: "Seven.", draft: draftOf(setCount(DEFAULT_AGENTS, "judge", 7), 8) });
});

it("keeps a run on the screen when an answer of the chat comes late", async () => {
  const slow = later();
  const api = serve({ "POST /chat": slowChat(slow) });
  await openReady();
  await ask("research another with 7 judges");
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  await act(async () => {
    slow.give(seven);
    await slow.answer();
  });
  expect(await chat().findByText(/this answer was not used/)).toBeVisible();
  expect(button("Cancel the run")).toBeVisible();
  expect(window.location.search).toBe("?event=7&run=3");
  expect(api.sent(START)).toHaveLength(1);
});

it("does not let a late answer of the chat undo what was changed by hand", async () => {
  const slow = later();
  serve({ "POST /chat": slowChat(slow) });
  await openReady();
  await ask("make it 7 judges");
  await user.click(screen.getByRole("button", { name: "One judge fewer" }));
  slow.give(seven);
  expect(await chat().findByText(/this answer was not used/)).toBeVisible();
  expect(flowStep(/^4 judges/)).toBeVisible();
  expect(window.location.search).toBe("?event=7");
});

it("asks and changes nothing while a start is on its way", async () => {
  const slow = later();
  const api = serve({ [START]: slow.answer });
  await openReady();
  await user.click(button("Start the run"));
  await ask("make it 7 judges");
  expect(said(api)).toEqual([]);
  expect(screen.getByPlaceholderText("Tell it what to do")).toHaveValue("make it 7 judges");
  expect(isBlocked("Start the run")).toBe(true);
  // A disabled button would lose the keyboard focus.
  expect(button("Start the run")).toBeEnabled();
  await user.click(button("Start the run"));
  for (const name of ["One judge more", "One agent more", "Remove Q4 statement"]) {
    expect(button(name)).toBeDisabled();
  }
  expect(screen.getByLabelText("Company and report")).toBeDisabled();
  slow.give(sampleRun());
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toHaveLength(1);
});

it.each([
  ["no answer came", lose],
  ["the way to the service broke down", new Response("Bad gateway", { status: 502 })],
])("finds the run it started although %s", async (_, answer) => {
  const api = serve({ [RUNS]: [listed({ id: 2, status: "done" })], [START]: answer });
  await openReady();
  await screen.findByRole("region", { name: "Runs of this event" });
  api.set(RUNS, [listed(), listed({ id: 2, status: "done" })]);
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(button("Cancel the run")).toHaveFocus();
  expect(window.location.search).toBe("?event=7&run=3");
  expect(api.sent(START)).toHaveLength(1);
});

it("finds a lost run that has already ended, because it is newer than the click", async () => {
  const before = listed({ id: 2, status: "done" });
  const api = serve({ [RUNS]: [before], [START]: lose, "GET /runs/3": lockedRun() });
  await openReady();
  await screen.findByRole("region", { name: "Runs of this event" });
  api.set(RUNS, [listed({ status: "done" }), before]);
  await user.click(button("Start the run"));
  expect(await screen.findByText("69%")).toBeVisible();
});

/** Lets time go by after vi.useFakeTimers(). */
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

it("looks a second time for a run that was slow to show up", async () => {
  const before = listed({ id: 2, status: "done" });
  const api = serve({ [RUNS]: [before], [START]: lose });
  await openReady();
  await screen.findByRole("region", { name: "Runs of this event" });
  const looks = api.sent(RUNS).length;
  vi.useFakeTimers();
  fireEvent.click(button("Start the run"));
  await pass(1000);
  expect(api.sent(RUNS)).toHaveLength(looks + 1);
  api.set(RUNS, [listed(), before]);
  await pass(3000);
  expect(screen.getAllByRole("button", { name: "Cancel the run" })).not.toHaveLength(0);
  expect(api.sent(START)).toHaveLength(1);
});

it("looks for a lost run for a minute, and even then does not promise that there is none", async () => {
  const api = serve({ [RUNS]: lose, [START]: lose });
  await openReady();
  await screen.findByText(/read these and past share prices/);
  vi.useFakeTimers();
  fireEvent.click(button("Start the run"));
  await pass(100);
  expect(chat().getByText(/Checking for about a minute/)).toBeVisible();
  api.set(RUNS, []);
  await pass(50_000);
  expect(isBlocked("Start the run")).toBe(true);
  fireEvent.click(button("Start the run"));
  await pass(20_000);
  expect(chat().getByText(/It could still come.*there may be two/)).toBeVisible();
  expect(isBlocked("Start the run")).toBe(false);
  expect(api.sent(START)).toHaveLength(1);
});

it("says next to the button on phones what went wrong", async () => {
  serve({ [START]: refuse(409, "The month has only $0.10 left") });
  await openReady();
  await user.click(button("Start the run"));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The month has only $0.10 left");
  expect(alert.parentElement).toContainElement(
    screen.getAllByRole("button", { name: "Start the run" })[1] ?? null,
  );
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("does not start what costs money before its price is known", async () => {
  const slow = later();
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  expect(isBlocked("Start the run")).toBe(false);

  api.set("POST /chat", slow.answer);
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect(screen.queryByText("Estimated cost $0.42")).toBeNull();
  expect(screen.getAllByText("Working out the cost")[0]).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);

  await waitFor(() => {
    expect(priced(api).at(-1)?.draft?.lineup.agents).toHaveLength(PAID.length + 1);
  });
  slow.give(paidAnswer());
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toHaveLength(1);
  });
});

it("lets free agents start without waiting for a price", async () => {
  const slow = later();
  const api = serve({ "POST /chat": slow.answer });
  await openReady();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toHaveLength(1);
  });
});

it.each([
  ["the service does not answer", new Response("", { status: 502 }), /cannot be reached/],
  [
    "it has no price",
    paidAnswer({ estimate: { ...chatAnswer().estimate, estimated_usd: null, at_most_usd: null } }),
    /could not be worked out/,
  ],
])("offers to ask for the cost again when %s", async (_, answer, words) => {
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("POST /chat", answer);
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  await screen.findAllByRole("button", { name: "Try again" });
  expect(screen.getAllByText(words)[0]).toBeVisible();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);

  api.set("POST /chat", paidAnswer());
  await user.click(button("Try again"));
  expect(button("Start the run")).toHaveFocus();
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  expect(isBlocked("Start the run")).toBe(false);
});

it("asks for the cost again by itself", async () => {
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("POST /chat", lose);
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  await screen.findAllByRole("button", { name: "Try again" });
  api.set("POST /chat", paidAnswer());
  expect((await screen.findAllByText("Estimated cost $0.42", {}, { timeout: 6000 }))[0]).toBeVisible();
}, 10_000);

it("leads from a run back to a draft with a price of its own, never straight to a start", async () => {
  const slow = later();
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  // The same agents as before, so that only the old price could be mistaken for the new one
  const agents = lockedRun().agents;
  const again = PAID.map((agent, i) => ({ ...agents[Math.min(i, 7)], ...agent, position: i + 1 }));
  api.set("GET /runs/3", { ...lockedRun(), agents: again });
  api.set("POST /chat", slow.answer);
  await screen.findAllByRole("button", { name: "Prepare another run" }, { timeout: 3000 });
  await settle();
  await user.click(button("Prepare another run"));
  await settle();
  expect(isBlocked("Start the run")).toBe(true);
  expect(screen.queryByText("Estimated cost $0.42")).toBeNull();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toHaveLength(1);

  slow.give(paidAnswer());
  await screen.findAllByText("Estimated cost $0.42");
  expect(priced(api).at(-1)?.documents).toHaveLength(1);
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toHaveLength(2);
  });
  expect(api.sent(START)[1]).toMatchObject({ documents: [DOCUMENT] });
}, 10_000);

it("takes a second press on Cancel for nothing else", async () => {
  const cancelled = sampleRun({ status: "cancelled" });
  const api = serve({ "POST /runs/3/cancel": cancelled });
  await openReady();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  // Enter once more, right after the start
  await user.keyboard("{Enter}");
  expect(api.sent("POST /runs/3/cancel")).toEqual([]);
  await settle();
  await user.keyboard("{Enter}");
  await screen.findAllByRole("button", { name: "Prepare another run" });
  await user.keyboard("{Enter}");
  expect(button("Prepare another run")).toHaveFocus();
  expect(api.sent(START)).toHaveLength(1);
});

it("does not start at a price that was old when somebody came back", async () => {
  const slow = later();
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("POST /chat", slow.answer);
  // A computer that slept: the clock has moved on, and no timer has run.
  const now = Date.now();
  vi.spyOn(Date, "now").mockImplementation(() => now + 61_000);
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);
  expect(isBlocked("Start the run")).toBe(true);
  expect(screen.getAllByText("Working out the cost")[0]).toBeVisible();
  slow.give(paidAnswer());
  await screen.findAllByText("Estimated cost $0.42");
  expect(isBlocked("Start the run")).toBe(false);
  vi.restoreAllMocks();
});

it("does not send other documents than those it shows", async () => {
  const api = serve({ [RUNS]: [listed({ status: "done" })], "GET /runs/3": lockedRun() });
  await openReady();
  const runs = await screen.findByRole("region", { name: "Runs of this event" });
  await user.click(within(runs).getByRole("button"));
  const papers = () => screen.getByRole("region", { name: "Documents" });
  await within(papers()).findByText("Quarterly statement");
  expect(screen.queryByRole("button", { name: "Run it again" })).toBeNull();

  await user.click(button("Prepare another run"));
  await settle();
  expect(api.sent(START)).toEqual([]);
  expect(within(papers()).getByText("Q4 statement")).toBeVisible();
  expect(within(papers()).queryByText("Quarterly statement")).toBeNull();
  expect(flowStep(/^3 judges/)).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toMatchObject([{ documents: [DOCUMENT] }]);
  });
});

it("takes a number of agents only when it is finished", async () => {
  const api = serve({});
  await openReady();
  await user.click(flowStep(/^5 judges/));
  const field = () => step().getByLabelText("Agents");
  await user.type(field(), "{Backspace}");
  expect(field()).toHaveValue(null);
  await user.type(field(), "12");
  expect(flowStep(/^5 judges/)).toBeVisible();
  await user.keyboard("{Enter}");
  expect(flowStep(/^12 judges/)).toBeVisible();

  await user.clear(field());
  await user.tab();
  expect(field()).toHaveValue(12);
  await user.clear(field());
  await user.type(field(), "3");
  await user.click(button("Start the run"));
  expect(flowStep(/^3 judges/)).toBeVisible();
  await waitFor(() => {
    expect(api.sent("POST /lineups")).toMatchObject([{ agents: { length: 8 } }]);
  });
});

const NO_MONTH = "This cannot start. There is no monthly budget. Set one with PUT /api/budget.";
const refusedFor = (blocked_by: NonNullable<ReturnType<typeof chatAnswer>["blocked_by"]>, reason: string) =>
  paidAnswer({ can_start: false, blocked_by, reason });

it.each([
  ["there is none", null, /there is no monthly budget yet/],
  ["it is nothing", "0.00", /the monthly budget is \$0/],
])("explains in its own words that paid models need a monthly budget: %s", async (_, limit_usd, words) => {
  const api = serve({
    "POST /chat": refusedFor("no_budget", NO_MONTH),
    "GET /budget": { ...MONTH, limit_usd },
    "PUT /budget": MONTH,
  });
  await openReady();
  expect((await screen.findAllByText(words))[0]).toBeVisible();
  expect(screen.queryByText(/PUT/)).toBeNull();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);

  const slow = later();
  api.set("POST /chat", slow.answer);
  api.set("GET /budget", MONTH);
  await user.click(button("Change the monthly budget"));
  await user.clear(screen.getByLabelText(/Models may cost/));
  await user.type(screen.getByLabelText(/Models may cost/), "20");
  await user.click(screen.getByRole("button", { name: "Save" }));
  // The old refusal was about the old budget.
  expect((await screen.findAllByText("Working out the cost"))[0]).toBeVisible();
  expect(screen.queryByText(words)).toBeNull();
  slow.give(paidAnswer());
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  });
});

it("says once what is in the way when it learns of it only from a refused start", async () => {
  const full = "This run may cost up to $2.0000, but only $0.4000 of the monthly budget of $20 is left";
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH, [START]: refuse(409, full) });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("POST /chat", refusedFor("budget_too_low", `This cannot start. ${full}.`));
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Change the monthly budget" });
  expect(isBlocked("Start the run")).toBe(true);
  expect(chat().getByText("The run did not start.")).toBeVisible();
  // One in the chat, and one beside the button on phones
  expect(screen.getAllByText(/only \$0.4000 of the monthly budget/)).toHaveLength(2);
});

it("shows a refusal as it is if the chat sees nothing in the way", async () => {
  const words = "The report date has just moved. Look at it again";
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH, [START]: refuse(409, words) });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  const looks = api.sent("GET /budget").length;
  await user.click(button("Start the run"));
  expect(await screen.findByRole("alert")).toHaveTextContent(`That did not work. ${words}.`);
  // It may have been lowered in another window.
  expect(api.sent("GET /budget").length).toBeGreaterThan(looks);
});

it("asks for nothing more once the report is out", async () => {
  const nothing = reads(0, { problem: "nothing_stored" });
  serve({
    "POST /chat": chatAnswer({
      reading: nothing,
      can_start: false,
      blocked_by: "reported",
      reason: "This cannot start. finnhub says so. Correct it with PATCH /api/events/7.",
    }),
  });
  render(<RunPage />);
  await pickEvent();
  expect((await screen.findAllByText(/this report is already out/))[0]).toBeVisible();
  expect(screen.queryByText(/PATCH/)).toBeNull();
  expect(isBlocked("Start the run")).toBe(true);
  expect(screen.queryByText(/Add a document by hand/)).toBeNull();
});

it("notices from a refused start that the report time has passed", async () => {
  const api = serve({ [START]: refuse(409, "The report time has passed") });
  await openReady();
  api.set("GET /events", []);
  api.set("GET /events?upcoming=false", [EVENT]);
  await user.click(button("Start the run"));
  expect(await screen.findByText(/can no longer be forecast/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();
});

it("does not repeat why a cost is not known", async () => {
  serve({
    "POST /chat": paidAnswer({
      estimate: {
        ...chatAnswer().estimate,
        estimated_usd: null,
        at_most_usd: null,
        warnings: ["The cost is not known: no such model."],
      },
      can_start: false,
      blocked_by: "no_price",
      reason: "This cannot start: no such model.",
    }),
    "GET /budget": MONTH,
  });
  await openReady();
  expect((await screen.findAllByText("This cannot start: no such model."))[0]).toBeVisible();
  expect(screen.queryByText(/The cost is not known/)).toBeNull();
});

it("names the budget of the run as the most it can cost, if it could write for more", async () => {
  const estimate = { ...chatAnswer().estimate, at_most_usd: "17.32" };
  serve({ "POST /chat": paidAnswer({ estimate }), "GET /budget": MONTH });
  await openReady();
  const cost = (await screen.findAllByText("Estimated cost $0.42"))[0]?.parentElement;
  expect(cost).toHaveTextContent("Estimated cost $0.42, at most $2.00, then the run stops");
});

it("does not start while the name of another model is only half written", async () => {
  const api = serve({});
  await openReady();
  await user.selectOptions(step().getByLabelText("Model"), "Another model…");
  await user.type(step().getByLabelText("Model"), "clever");
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);
  expect(isBlocked("Start the run")).toBe(true);
  expect(screen.getAllByText(/The model is not finished yet/)[0]).toBeVisible();

  // Left with a whole name in it, the field counts.
  await user.clear(step().getByLabelText("Model"));
  await user.type(step().getByLabelText("Model"), "fake:clever");
  await user.click(button("Start the run"));
  expect(flowStep(/^Filings/)).toHaveTextContent("Test model clever");
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toHaveLength(1);
  });
  expect(api.sent("POST /lineups")).toMatchObject([{ agents: { 0: { model: "fake:clever" } } }]);
});

it("points to a run of the same report that is already on", async () => {
  const api = serve({ [RUNS]: [listed()] });
  await openReady();
  expect((await screen.findAllByText(/A run of this report is already on/))[0]).toBeVisible();
  await user.click(button("Show it"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(screen.queryByText(/already on/)).toBeNull();
  expect(api.sent(START)).toEqual([]);

  // Back in the browser leads to the draft, as it was.
  act(() => {
    window.history.back();
  });
  await screen.findAllByRole("button", { name: "Start the run" });
  expect(window.location.search).toBe("?event=7");
  expect(screen.getByText("Q4 statement")).toBeVisible();
});

it("keeps the keyboard on the button, and ignores a key that is held down", async () => {
  const api = serve({});
  await openReady();
  button("Start the run").focus();
  await user.keyboard("{Enter}");
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(button("Cancel the run")).toHaveFocus();
  expect(fireEvent.keyDown(button("Cancel the run"), { key: "Enter", repeat: true })).toBe(false);
  expect(api.sent(START)).toHaveLength(1);
});

it("offers no start for a report that is out", async () => {
  window.history.replaceState(null, "", "/?event=8");
  const old = { ...EVENT, id: 8, report_at: "2026-01-22T07:00:00Z" };
  serve({ "GET /events?upcoming=false": [EVENT, old] });
  render(<RunPage />);
  await screen.findByText(/The report came on 22 Jan 2026/);
  await addDocument();
  expect(screen.queryByRole("button", { name: /Start the run/ })).toBeNull();
  expect(screen.getByText(/can no longer be forecast/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect(screen.queryByRole("button", { name: /Start the run/ })).toBeNull();
  await pickEvent();
  expect(button("Start the run")).toBeVisible();
  expect(screen.queryByText(/can no longer be forecast/)).toBeNull();
});

it("does not ask the chat to change a run that has not arrived yet", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const slow = later();
  const api = serve({ "GET /runs/3": slow.answer });
  render(<RunPage />);
  await screen.findByText("Loading the run", { selector: "strong" });
  await ask("make it 7 judges");
  expect(said(api)).toEqual([]);
  slow.give(sampleRun());
  expect(await screen.findAllByRole("button", { name: "Cancel the run" })).not.toHaveLength(0);
});

it("does not take an older run that is still on for the one whose answer got lost", async () => {
  const older = listed({ id: 2 });
  const api = serve({ [RUNS]: [older], [START]: lose });
  await openReady();
  await screen.findAllByText(/A run of this report is already on/);
  const looks = api.sent(RUNS).length;
  vi.useFakeTimers();
  fireEvent.click(button("Start the run"));
  await pass(1000);
  expect(api.sent(RUNS).length).toBeGreaterThan(looks);
  expect(chat().queryByText(/this run is there/)).toBeNull();
  api.set(RUNS, [listed(), older]);
  await pass(3000);
  expect(chat().getByText(/this run is there/)).toBeVisible();
  expect(window.location.search).toBe("?event=7&run=3");
});

it("shows that a button is not ready yet as long as it takes no press", async () => {
  serve({ "GET /runs/3": sampleRun() });
  await openReady();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(isBlocked("Cancel the run")).toBe(true);
  await settle();
  expect(isBlocked("Cancel the run")).toBe(false);
});
