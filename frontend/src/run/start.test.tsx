import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it } from "vitest";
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
  step,
  user,
} from "../test/page";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { chatAnswer, later, refuse, serve } from "../test/server";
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
  seven = chatAnswer({ reply: "Seven.", draft: draftOf(setCount(DEFAULT_AGENTS, "judge", 7), 8) });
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

it("looks a second time for a run that was slow to show up", async () => {
  const before = listed({ id: 2, status: "done" });
  const api = serve({ [RUNS]: [before], [START]: lose });
  await openReady();
  await screen.findByRole("region", { name: "Runs of this event" });
  const looks = api.sent(RUNS).length;
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(RUNS)).toHaveLength(looks + 1);
  });
  api.set(RUNS, [listed(), before]);
  await screen.findAllByRole("button", { name: "Cancel the run" }, { timeout: 4000 });
  expect(api.sent(START)).toHaveLength(1);
}, 10_000);

it("offers another start after a lost one only when no run has shown up", async () => {
  const api = serve({ [RUNS]: lose, [START]: lose });
  await openReady();
  await user.click(button("Start the run"));
  expect(await chat().findByText(/Checking whether the run has started/)).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
  await user.click(button("Start the run"));
  api.set(RUNS, []);
  expect(await chat().findByText(/no new run has shown up/, {}, { timeout: 5000 })).toBeVisible();
  expect(isBlocked("Start the run")).toBe(false);
  expect(api.sent(START)).toHaveLength(1);
}, 10_000);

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
  ["the service does not answer", new Response("", { status: 502 }), /does not answer/],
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

it("shows the price of running it again, and sends the same agents and documents", async () => {
  const run = lockedRun();
  const paidRun = {
    ...run,
    agents: run.agents.map((agent) => ({ ...agent, model: "openrouter:vendor/a" })),
  };
  const slow = later();
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  api.set("POST /chat", slow.answer);
  api.set("GET /runs/3", paidRun);
  await screen.findAllByRole("button", { name: "Run it again" }, { timeout: 3000 });
  expect(isBlocked("Run it again")).toBe(true);
  await waitFor(() => {
    expect(priced(api).at(-1)?.draft?.lineup.agents).toHaveLength(run.agents.length);
  });
  expect(priced(api).at(-1)?.documents).toHaveLength(1);

  slow.give(paidAnswer());
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  await user.click(button("Run it again"));
  await waitFor(() => {
    expect(api.sent(START)).toHaveLength(2);
  });
  expect(api.sent(START)[1]).toMatchObject({ documents: [DOCUMENT] });
});

it("does not run again what the service refuses", async () => {
  const api = serve({});
  await openReady();
  await user.click(button("Start the run"));
  api.set("POST /chat", chatAnswer({ can_start: false, reason: "The report time has passed." }));
  api.set("GET /runs/3", lockedRun());
  await screen.findAllByRole("button", { name: "Run it again" }, { timeout: 3000 });
  expect((await screen.findAllByText("The report time has passed."))[0]).toBeVisible();
  await user.click(button("Run it again"));
  expect(api.sent(START)).toHaveLength(1);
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

it("explains in its own words that paid models need a monthly budget", async () => {
  const none = { ...MONTH, limit_usd: null };
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": none, "PUT /budget": MONTH });
  await openReady();
  expect((await screen.findAllByText(/there is no monthly budget yet/))[0]).toBeVisible();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);

  await user.click(button("Change the monthly budget"));
  api.set("GET /budget", MONTH);
  await user.type(screen.getByLabelText(/Models may cost/), "20");
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  });
});

it("does so as well when it learns of it only from a refused start", async () => {
  const api = serve({
    "POST /chat": paidAnswer(),
    "GET /budget": MONTH,
    [START]: refuse(409, "There is no monthly budget. Set one with PUT /api/budget"),
  });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("GET /budget", { ...MONTH, limit_usd: "0.00" });
  await user.click(button("Start the run"));
  expect(await screen.findByRole("alert")).toHaveTextContent("the monthly budget is $0");
  expect(screen.queryByText(/PUT/)).toBeNull();
});

it("says once that the month is full, and offers to change the budget", async () => {
  const full = "This run may cost up to $2.0000, but only $0.4000 of the monthly budget of $20 is left";
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH, [START]: refuse(409, full) });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("POST /chat", paidAnswer({ can_start: false, reason: `This cannot start. ${full}.` }));
  api.set("GET /budget", { ...MONTH, left_usd: "0.4" });
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Change the monthly budget" });
  expect(isBlocked("Start the run")).toBe(true);
  // One in the chat, and one beside the button on phones
  expect(screen.getAllByText(/only \$0.4000 of the monthly budget/)).toHaveLength(2);

  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect((await screen.findAllByText(`This cannot start. ${full}.`))[0]).toBeVisible();
});

it("shows any other refusal as it is, even if there is no budget either", async () => {
  const words = "The report date has just moved. Look at it again";
  const api = serve({ "POST /chat": paidAnswer(), "GET /budget": MONTH, [START]: refuse(409, words) });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  api.set("GET /budget", { ...MONTH, limit_usd: "0.00" });
  await user.click(button("Start the run"));
  expect(await screen.findByRole("alert")).toHaveTextContent(words);
});

it("does not hold on to an old refusal once the budget has changed", async () => {
  const slow = later();
  const none = { ...MONTH, limit_usd: null };
  const reason = "This cannot start. There is no monthly budget. Set one with PUT /api/budget.";
  const api = serve({
    "POST /chat": paidAnswer({ can_start: false, reason }),
    "GET /budget": none,
    "PUT /budget": MONTH,
  });
  await openReady();
  await screen.findAllByText("Estimated cost $0.42");
  expect(screen.queryByText(/PUT/)).toBeNull();
  api.set("POST /chat", slow.answer);
  api.set("GET /budget", MONTH);
  await user.click(button("Change the monthly budget"));
  await user.type(screen.getByLabelText(/Models may cost/), "20");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect((await screen.findAllByText("Working out the cost"))[0]).toBeVisible();
  expect(screen.queryByText(/no monthly budget/)).toBeNull();
  slow.give(paidAnswer());
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  });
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
