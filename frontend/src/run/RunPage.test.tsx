import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  RUNS,
  START,
  addDocument,
  ask,
  asking,
  button,
  chat,
  fillDocument,
  flowStep,
  isBlocked,
  openReady,
  paidAnswer,
  pickEvent,
  settle,
  step,
  user,
} from "../test/page";
import { listed } from "../test/reports";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { preferReducedMotion } from "../test/setup";
import { chatAnswer, later, refuse, serve } from "../test/server";
import { DEFAULT_AGENTS, setCount } from "./lineup";
import { RunPage } from "./RunPage";

it("goes from a company to a locked forecast, and starts only on a click", async () => {
  const api = serve({});
  render(<RunPage />);
  await pickEvent();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("What should the agents forecast?");
  expect(asking().getByText(/^Will Example AG beat the estimate of €1\.45\? The report for 2027-Q1 comes on 22 Apr 2027.*11 agents, free\.$/)).toBeVisible();
  await addDocument();
  expect(api.sent(START)).toEqual([]);
  api.set("GET /runs/3", lockedRun());
  await user.click(button("Start the run"));

  expect(await screen.findByText("69%")).toBeVisible();
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("from 58% to 72%");
  expect(chat().getByText(/Locked: 69% chance of a beat/)).toBeVisible();
  expect(api.sent("POST /lineups")).toEqual([
    { name: "4 analysts, a bull, a bear and 5 judges", agents: DEFAULT_AGENTS },
  ]);
  expect(api.sent(START)).toEqual([
    {
      lineup_id: 1,
      documents: [
        {
          title: "Q4 statement",
          url: "https://example.com/q4",
          published_at: new Date("2026-01-30T09:00").toISOString(),
          text: "Revenue grew.",
        },
      ],
    },
  ]);
  expect(window.location.search).toBe("?event=7&run=3");
});

it("leaves it to the service whether a lineup was saved before, however many there are", async () => {
  const api = serve({ "POST /lineups": { id: 5, name: "Mine", agents: DEFAULT_AGENTS } });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toMatchObject([{ lineup_id: 5 }]);
  });
  expect(api.sent("POST /lineups")).toMatchObject([{ agents: DEFAULT_AGENTS }]);
});

it("changes a step by hand, and shows it in the flow", async () => {
  serve({});
  render(<RunPage />);
  await user.click(flowStep(/^News/));
  const step = within(screen.getByRole("region", { name: "Selected step" }));
  await user.click(step.getByRole("button", { name: "One agent more" }));
  expect(flowStep(/^News/)).toHaveTextContent("2 × Test model");
  await user.selectOptions(step.getByLabelText("Model"), "fake:two");
  expect(flowStep(/^News/)).toHaveTextContent("2 × Test model two");
  await user.selectOptions(step.getByLabelText("Model"), "Another model…");
  await user.type(step.getByLabelText("Model"), "openrouter:vendor/clever");
  await user.click(step.getByRole("button", { name: "Use it" }));
  expect(step.getByLabelText("Model")).toHaveFocus();
  expect(flowStep(/^News/)).toHaveTextContent("2 × vendor/clever via OpenRouter");
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect(flowStep(/^6 judges/)).toBeVisible();
});

it("takes the draft of the chat over, although it was about shares, and sends the one on the screen", async () => {
  const seven = setCount(DEFAULT_AGENTS, "judge", 7);
  const paid = seven.map((agent) => ({ ...agent, model: "openrouter:vendor/clever" }));
  const api = serve({
    "POST /chat": ({ message }: { message: string }) =>
      message === "make it 7 judges"
        ? chatAnswer({ changed: "Seven <i>judges</i>.", draft: draftWith(paid) })
        : chatAnswer({ draft: draftWith(message === "" ? paid : seven) }),
  });
  const draftWith = (agents: typeof paid) => ({ event_id: 7, lineup: { name: "Draft", agents } });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: "One judge fewer" }));
  await user.type(screen.getByRole("textbox", { name: /Try/ }), "make it 7 judges{Enter}");

  expect(await chat().findByText(/^Seven <i>judges<\/i>\.$/)).toBeVisible();
  expect(flowStep(/^7 judges/)).toBeVisible();
  expect(screen.getByLabelText("Company")).toHaveDisplayValue("Example AG");
  expect(window.location.search).toBe("?event=7");
  const [message] = api.sent("POST /chat").filter((b) => (b as { message: string }).message);
  expect(message).toMatchObject({ draft: { event_id: null, lineup: { agents: { length: 12 } } } });
  expect(await screen.findByText(/13 agents, about \$0\.42\.$/)).toBeVisible();
  expect(screen.getByText("Documents of 200 kB in all")).toBeInTheDocument();
});

it("does not start what the service says cannot start", async () => {
  serve({
    "POST /chat": chatAnswer({ can_start: false, reason: "No API key is set for openrouter." }),
  });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  expect(await screen.findByText("No API key is set for openrouter.")).toBeVisible();
  expect(button("Start the run")).toHaveAttribute("aria-disabled", "true");
});

it("says why a run was refused", async () => {
  serve({ [START]: refuse(409, "The month has only $0.10 left") });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.click(button("Start the run"));
  expect(await asking().findByText(/The month has only \$0.10 left/)).toBeVisible();
  expect(button("Start the run")).toHaveAttribute("aria-disabled", "false");
});

it("takes a double click for one, so that it does not cancel what it started", async () => {
  const api = serve({ "POST /runs/3/cancel": sampleRun({ status: "cancelled" }) });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  fireEvent.click(button("Start the run"), { detail: 1 });
  await screen.findByRole("button", { name: "Cancel the run" });
  fireEvent.click(button("Cancel the run"), { detail: 2 });
  expect(api.sent("POST /runs/3/cancel")).toEqual([]);
});

it("makes no mistake of cancelling a run that has just ended", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({ "POST /runs/3/cancel": refuse(409, "This run has already ended") });
  render(<RunPage />);
  await screen.findByRole("button", { name: "Cancel the run" });
  api.set("GET /runs/3", sampleRun({ status: "done" }));
  await user.click(button("Cancel the run"));
  expect(await screen.findByText("It had already finished.")).toBeVisible();
  expect(screen.queryByText(/already ended/)).toBeNull();
  expect(screen.queryByRole("button", { name: "Cancel the run" })).toBeNull();
});

it("cancels a run", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({ "POST /runs/3/cancel": sampleRun({ status: "cancelled" }) });
  render(<RunPage />);
  await screen.findByRole("button", { name: "Cancel the run" });
  await user.click(button("Cancel the run"));
  expect(await screen.findByText("You cancelled this run")).toBeVisible();
  expect(api.sent("POST /runs/3/cancel")).toHaveLength(1);
});

it("says why a run failed", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": sampleRun({ status: "failed", error: "The budget of $2 is reached" }) });
  render(<RunPage />);
  const result = await screen.findByRole("region", { name: "Result" });
  expect(result).toHaveTextContent("The run failed");
  expect(result).toHaveTextContent("The budget of $2 is reached. There is no forecast.");
  expect(screen.getByRole("region", { name: "What to forecast" })).toHaveTextContent(/^Stopped ?Failed/);
});

it("does not call a cancelled run a failure", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": sampleRun({ status: "cancelled" }) });
  render(<RunPage />);
  expect(await screen.findByRole("region", { name: "What to forecast" })).toHaveTextContent(/^Stopped/);
  expect(screen.queryByText("Failed")).toBeNull();
});

it("shows claims as text with their source, and nothing secret", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": lockedRun() });
  const { container } = render(<RunPage />);
  const step = within(await screen.findByRole("region", { name: "Selected step" }));
  expect(step.getByText("<b>Claim</b> of filings")).toBeVisible();
  expect(step.getByRole("link", { name: "Quarterly statement" })).toHaveAttribute(
    "href",
    "https://example.com/q4",
  );
  expect(screen.getByText("Odd link")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Odd link" })).toBeNull();
  expect(container.innerHTML).not.toContain("do-not-show-this");
  // In the band, which stays in sight, and in the chat, which outlives the run on the page
  expect(screen.getAllByText(/are fake|made up|make up|a test/)).toHaveLength(2);
  expect(screen.getByRole("note")).toHaveTextContent("These agents are fake and make up every answer.");
});

it("says how to add an agent that a run was without, and names both reports for one it had", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const run = lockedRun();
  serve({ "GET /runs/3": { ...run, agents: run.agents.filter(({ role }) => role !== "news") } });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: /^News/ }));
  const step = () => within(screen.getByRole("region", { name: "Selected step" }));
  expect(step().getByText("Left out of this run. To add it, prepare another run.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /^Changes/ }));
  expect(step().getAllByRole("article")).toHaveLength(2);
  expect(step().getAllByRole("link", { name: "Statement of the third quarter" })).toHaveLength(1);
});

it("keeps the judges' words hidden until the lock", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const locked = lockedRun();
  const api = serve({ "GET /runs/3": sampleRun({ agents: locked.agents }) });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: /^3 judges/ }));
  expect(screen.queryByText("Reason of fake:one")).toBeNull();
  api.set("GET /runs/3", locked);
  expect(await screen.findByText("Reason of fake:one", {}, { timeout: 3000 })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Beats the DAX" }));
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("55%");
});

it("sets the monthly budget", async () => {
  const month = {
    limit_usd: null,
    spent_usd: "0.00000000",
    open_runs_usd: "0",
    left_usd: "0",
    month_ends_at: "2027-05-01T00:00:00Z",
  };
  const api = serve({ "GET /budget": month, "PUT /budget": { ...month, limit_usd: "12.50" } });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: "Set a monthly budget" }));
  api.set("GET /budget", { ...month, limit_usd: "12.50" });
  await user.type(screen.getByLabelText(/Most the models may cost/), "12,50");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("button", { name: "This month $0.00 of $12.50" })).toBeVisible();
  expect(api.sent("PUT /budget")).toEqual([{ limit_usd: "12.50" }]);
});

it("stays calm without a service, and comes back with it", async () => {
  const api = serve({ "GET /companies": new Response("Bad gateway", { status: 502 }) });
  render(<RunPage />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Stockme cannot be reached right now.");
  expect(flowStep(/^News/).closest("[inert]")).not.toBeNull();
  expect(screen.queryByRole("button", { name: /budget/ })).toBeNull();
  api.set("GET /companies", [EVENT.company]);
  expect(await screen.findByRole("option", { name: "Example AG" }, { timeout: 4000 })).toBeVisible();
  expect(flowStep(/^News/).closest("[inert]")).toBeNull();
});

it("plays the lock scene for a run that locks before the visitor's eyes", async () => {
  preferReducedMotion(false);
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({ "GET /runs/3": sampleRun() });
  render(<RunPage />);
  await screen.findByRole("button", { name: "Cancel the run" });
  api.set("GET /runs/3", lockedRun());
  expect(await screen.findByText("All answers are in", {}, { timeout: 3000 })).toBeVisible();
  expect(screen.queryByText("69%")).toBeNull();
  expect(chat().queryByText(/Locked/)).toBeNull();
  expect(await screen.findByText(/drop out in pairs/, {}, { timeout: 4000 })).toBeVisible();
  expect(screen.queryByText("69%")).toBeNull();
  expect(await screen.findByText("69%", {}, { timeout: 4000 })).toBeVisible();
}, 15_000);

it("shows a run that had already locked without a scene", async () => {
  preferReducedMotion(false);
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": lockedRun() });
  render(<RunPage />);
  await screen.findByRole("region", { name: "Result" });
  expect(screen.getByText("69%")).toBeVisible();
});

it("changes nothing while a run is on, and says when the connection is lost", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({});
  render(<RunPage />);
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(screen.getByPlaceholderText("Tell it what to do")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "One judge more" })).toBeNull();
  expect(step().queryByRole("button", { name: "One agent more" })).toBeNull();
  expect(step().queryByRole("combobox")).toBeNull();
  expect(screen.queryByText(/Connection lost/)).toBeNull();
  api.set("GET /runs/3", new Response("", { status: 502 }));
  expect(await screen.findByText(/Connection lost/, {}, { timeout: 3000 })).toBeVisible();
  expect(button("Cancel the run")).toBeVisible();
}, 10_000);

it("shows what was spent, not what is set aside", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": sampleRun({ spent_usd: "0.12", reserved_usd: "0.55" }) });
  render(<RunPage />);
  expect(await screen.findByText("This run: $0.12 of at most $2.00")).toBeVisible();
});

it("keeps the month and the list of runs up to date", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const month = {
    limit_usd: "20",
    spent_usd: "1",
    open_runs_usd: "0",
    left_usd: "19",
    month_ends_at: "2027-05-01T00:00:00Z",
  };
  const api = serve({ "GET /budget": month, [RUNS]: [] });
  render(<RunPage />);
  await screen.findByRole("button", { name: "This month $1.00 of $20.00" });
  api.set("GET /budget", { ...month, spent_usd: "1.5" });
  api.set("GET /runs/3", sampleRun({ spent_usd: "0.6" }));
  await screen.findByRole("button", { name: "This month $1.50 of $20.00" }, { timeout: 3000 });

  // Another tab starts a run.
  const other = {
    id: 4,
    lineup_id: 1,
    lineup_name: "Other tab",
    status: "running",
    error: null,
    started_at: "2027-04-01T10:00:00Z",
    finished_at: null,
    budget_usd: "2",
    spent_usd: "0",
  };
  api.set(RUNS, [other]);
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await screen.findByText(/Other tab/)).toBeVisible();
}, 10_000);

it("rounds the highest cost up, and shows the warnings of the service", async () => {
  const warning = "The budget of $2.00 should be enough, but the run could be stopped.";
  const estimate = {
    ...chatAnswer().estimate,
    at_most_usd: "24.25100000",
    budget_usd: "25.00",
    warnings: [warning],
  };
  serve({ "POST /chat": paidAnswer({ estimate }) });
  await openReady();
  await screen.findByText(/about \$0\.42\.$/);
  expect(asking().getByText("At most it costs $24.26.")).toBeInTheDocument();
  expect(screen.getByText(warning)).toBeVisible();
});

it("does not speak of a lock that will not come", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const { agents } = lockedRun();
  serve({ "GET /runs/3": sampleRun({ status: "cancelled", agents }) });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: /^3 judges/ }));
  expect(step().getAllByText(/never locked/)).toHaveLength(3);
  expect(screen.queryByText(/until the lock/)).toBeNull();
  expect(screen.queryByText("Reason of fake:one")).toBeNull();
});

it.each([
  ["a date ahead", { date: "2999-01-01T00:00" }, /must not see the future/],
  ["an address that runs code", { url: "javascript:alert(1)" }, /has to start with https/],
  ["more text than the API takes", { text: "ab".repeat(500_001) }, /1,000,002 characters/],
])("refuses a document with %s", async (_, change, words) => {
  serve({});
  render(<RunPage />);
  await pickEvent();
  await user.click(button("Add a document"));
  fillDocument(change);
  expect(await screen.findByRole("alert")).toHaveTextContent(words);
  expect(screen.queryByText("Q4 statement")).toBeNull();
});

it("says which stored documents were too long for a run", async () => {
  const left_out = [
    { title: "Annual report", url: "https://example.com/ar", published_at: "2026-02-01T08:00:00Z", because: "too_long" },
  ];
  const run = { ...sampleRun(), left_out };
  serve({ [START]: run, "GET /runs/3": run });
  await openReady();
  await user.click(button("Start the run"));
  expect(await screen.findByText("1 stored document left out, too long for this run")).toBeVisible();
  expect(screen.getByRole("link", { name: "Annual report" })).toBeInTheDocument();
});

it("shows a locked run with the estimate that the judges were asked about", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const moved = { ...EVENT, eps_estimate: "9.9900", report_at: "2027-04-29T07:00:00+02:00" };
  serve({ "GET /events": [moved], "GET /runs/3": lockedRun() });
  render(<RunPage />);
  expect(await screen.findByRole("heading", { level: 1, name: "Will Example AG beat the estimate of €1.45?" })).toBeVisible();
  expect(screen.getByText(/The report for 2027-Q1 comes on 22 Apr 2027/)).toBeVisible();
  expect(screen.queryByText(/9\.99/)).toBeNull();
});

it("lets the median fall from the line of the judges, not the mean", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": lockedRun() });
  render(<RunPage />);
  const line = await screen.findByRole("img", { name: /^Judges range/ });
  expect(within(line).getByText("69")).toBeInTheDocument();
  expect(within(line).queryByText("12")).toBeNull();
});

it("shows the estimate that a run has got if it changed just before the start", async () => {
  const api = serve({});
  await openReady();
  expect(screen.getByText(/estimate of €1.45/)).toBeVisible();
  api.set("GET /events", [{ ...EVENT, eps_estimate: "1.6000" }]);
  await user.click(button("Start the run"));
  expect(await screen.findByText(/estimate of €1.60/)).toBeVisible();
});

it("says that a date from the source is only expected", async () => {
  serve({ "GET /events": [{ ...EVENT, report_at_follows_source: true }] });
  render(<RunPage />);
  await pickEvent();
  expect(asking().getByText(/The report for 2027-Q1 is expected on 22 Apr 2027/)).toBeVisible();
  await user.click(asking().getByText("Details"));
  expect(asking().getByText(/at the earliest, and the forecast locks before that/)).toBeVisible();
});

it("goes to the result when it locks, but not if somebody has scrolled away", async () => {
  const shown: string[] = [];
  Element.prototype.scrollIntoView = function () {
    shown.push(this.id);
  };
  for (const scrolls of [null, () => fireEvent.wheel(document.body), () => user.tab()]) {
    window.history.replaceState(null, "", "/?run=3");
    const api = serve({});
    const { unmount } = render(<RunPage />);
    await screen.findByRole("button", { name: "Cancel the run" });
    expect(shown).toEqual([]);
    await scrolls?.();
    api.set("GET /runs/3", lockedRun());
    await screen.findByText("69%", {}, { timeout: 3000 });
    if (scrolls) expect(shown).toEqual([]);
    // The number can be there a moment before the page moves.
    else {
      await waitFor(() => {
        expect(shown).toContain("result");
      });
    }
    shown.length = 0;
    unmount();
  }
}, 10_000);

it("takes the keyboard from the main button to the result when a run ends, so that no key throws it away", async () => {
  // With and without a scroll by hand, which keeps the page where it is.
  for (const scrolls of [false, true]) {
    window.history.replaceState(null, "", "/?run=3");
    const api = serve({});
    const { unmount } = render(<RunPage />);
    const main = await screen.findByRole("button", { name: "Cancel the run" });
    main.focus();
    if (scrolls) {
      fireEvent.wheel(document.body);
      // The result is below what the window shows.
      const box = { top: 5000, bottom: 5200 } as DOMRect;
      vi.spyOn(screen.getByRole("region", { name: "Result" }), "getBoundingClientRect").mockReturnValue(box);
    }
    api.set("GET /runs/3", lockedRun());
    await screen.findByRole("button", { name: "Prepare another run" }, { timeout: 3000 });
    expect(scrolls ? screen.getByText(/^Locked /, { selector: "strong" }) : screen.getByRole("region", { name: "Result" })).toHaveFocus();
    await settle();
    await user.keyboard(" {Enter}");
    expect(window.location.search).toContain("run=3");
    expect(button("Prepare another run")).toBeVisible();
    unmount();
  }
}, 12_000);

it("leaves the keyboard where it is when a run ends, if it is not on the main button", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({});
  render(<RunPage />);
  await screen.findByRole("button", { name: "Cancel the run" });
  const judges = flowStep(/judges/);
  judges.focus();
  api.set("GET /runs/3", lockedRun());
  await screen.findByRole("button", { name: "Prepare another run" }, { timeout: 3000 });
  expect(judges).toHaveFocus();
});

it("keeps the keyboard in the list when a document is removed", async () => {
  serve({});
  await openReady();
  await addDocument();
  await addDocument();
  const papers = within(screen.getByRole("region", { name: "Documents" }));
  const removers = () => papers.queryAllByRole("button", { name: /^Remove/ });
  for (const [at, left, next] of [[1, 2, 1], [1, 1, 0]] as const) {
    removers()[at]?.focus();
    await user.keyboard("{Enter}");
    expect(removers()).toHaveLength(left);
    expect(removers()[next]).toHaveFocus();
  }
  await user.keyboard(" ");
  expect(removers()).toHaveLength(0);
  expect(papers.getByRole("heading", { name: "Documents" })).toHaveFocus();
});

describe("the chat below the page", () => {
  /** What stands above the chat grows, and jsdom has no layout, so the test says where it is. */
  function layout() {
    const watching = new Set<() => void>();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        readonly changed: () => void;
        constructor(changed: () => void) {
          this.changed = changed;
        }
        observe(element: Element) {
          if (element === document.body) watching.add(this.changed);
        }
        disconnect() {
          watching.delete(this.changed);
        }
      },
    );
    const moved: unknown[] = [];
    Element.prototype.scrollIntoView = function (options) {
      if (this.tagName === "ASIDE") moved.push(options);
    };
    let bottom = 700;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(
      () => ({ top: bottom - 300, bottom }) as DOMRect,
    );
    const grow = (to: number) => {
      bottom = to;
      for (const changed of watching) changed();
      return act(() => new Promise((done) => setTimeout(done, 120)));
    };
    return { moved, grow };
  }

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("stays in sight after a message, as long as nobody scrolls away", async () => {
    const { moved, grow } = layout();
    serve({});
    render(<RunPage />);
    await screen.findByPlaceholderText("Tell it what to do");
    await grow(1400);
    expect(moved).toEqual([]); // Nobody has written anything yet.
    await ask("9 judges");
    moved.length = 0;
    await grow(700);
    expect(moved).toEqual([]); // All of it can be seen.
    await grow(1400);
    expect(moved).toEqual([{ block: "end", behavior: "auto" }]);
    fireEvent.wheel(document.body);
    await grow(1600);
    expect(moved).toHaveLength(1);
    await ask("8 judges");
    moved.length = 0;
    await grow(1700);
    expect(moved).toHaveLength(1);
    fireEvent.pointerDown(screen.getByRole("heading", { level: 1 }));
    await grow(1800);
    expect(moved).toHaveLength(1);
  });

  it("does not move a page that has the chat at its side", async () => {
    vi.stubGlobal("matchMedia", () => ({
      matches: false,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const { moved, grow } = layout();
    serve({});
    render(<RunPage />);
    await ask("9 judges");
    await grow(1400);
    expect(moved).toEqual([]);
  });
});

it("does not move the page for a run that was locked long ago", async () => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": lockedRun() });
  render(<RunPage />);
  await screen.findByText("69%");
  expect(scroll).not.toHaveBeenCalled();
});

it("keeps the keyboard on a minus button that has reached its end", async () => {
  serve({});
  await openReady();
  const fewer = step().getByRole("button", { name: "One agent fewer" });
  fewer.focus();
  await user.keyboard("{Enter}{Enter}");
  expect(step().getByLabelText("Agents")).toHaveValue(0);
  expect(fewer).toHaveFocus();
  expect(fewer).toHaveAttribute("aria-disabled", "true");
});

it("asks no more for what does not answer while nobody sees the page", async () => {
  vi.useFakeTimers();
  const hide = (hidden: boolean) => {
    Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
  };
  hide(true);
  const api = serve({ "GET /events": new Response("", { status: 502 }) });
  render(<RunPage />);
  await act(() => vi.advanceTimersByTimeAsync(300_000));
  expect(api.sent("GET /events")).toHaveLength(1);
  hide(false);
  document.dispatchEvent(new Event("visibilitychange"));
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(api.sent("GET /events").length).toBeGreaterThan(1);
});

it("tells a crash from a server that is away, and can be asked to look again", async () => {
  const api = serve({ "GET /companies": new Response("Internal Server Error", { status: 500 }) });
  render(<RunPage />);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Something went wrong on the server.");
  expect(document.body).not.toHaveTextContent("Internal Server Error");
  expect(isBlocked("Start the run")).toBe(true);
  api.set("GET /companies", [EVENT.company]);
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("option", { name: "Example AG" })).toBeVisible();
  expect(screen.queryByText(/Something went wrong/)).toBeNull();
  expect(document.querySelector("main [inert]")).toBeNull();
});

it("says that a report is not there", async () => {
  window.history.replaceState(null, "", "/?event=99999");
  serve({});
  render(<RunPage />);
  expect(await screen.findByText(/^There is no such report/)).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
});

it("leads from the result to its report, and to the same lineup there", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  serve({ "GET /runs/3": lockedRun(), [RUNS]: [] });
  render(<RunPage />);
  const result = within(await screen.findByRole("region", { name: "Result" }));
  expect(await result.findByRole("link", { name: "See who says what" })).toHaveAttribute(
    "href",
    "/reports?event=7&version=1%3A1",
  );
});

it("says in words what a chance below the middle means", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  const run = lockedRun();
  serve({ "GET /runs/3": { ...run, forecasts: run.forecasts.map((f) => ({ ...f, median: "0.41" })) } });
  render(<RunPage />);
  expect(await screen.findByRole("region", { name: "Result" })).toHaveTextContent(
    "41%chance of a beat. Example AG will probably not beat the estimate.",
  );
});

it.each<[string[], string | null]>([
  [["fake:one"], "1 of these 9 agents is fake and makes up its answer, so the result is not a real forecast."],
  [["fake:one", "fake:two"], "2 of these 9 agents are fake and make up their answers"],
  [[], null],
])("warns as long as anybody in the lineup is fake: %s", async (fakes, words) => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  const run = lockedRun();
  const agents = run.agents.map((a) => (fakes.includes(a.model) ? a : { ...a, model: "openrouter:v/a" }));
  serve({ "GET /runs/3": { ...run, agents } });
  render(<RunPage />);
  await screen.findByText("69%");
  if (words) expect(screen.getByRole("note")).toHaveTextContent(`Test mode. ${words}`);
  else expect(screen.queryByRole("note")).toBeNull();
});

it("refuses a model of a provider that does not exist, before it is in the draft", async () => {
  serve({ "GET /providers": ["anthropic", "openrouter", "fake"] });
  render(<RunPage />);
  await user.click(flowStep(/^News/));
  await user.selectOptions(step().getByLabelText("Model"), "Another model…");
  await user.type(step().getByLabelText("Model"), "openai:gpt-9");
  const words = 'There is no provider "openai" here. A model starts with anthropic, openrouter or fake.';
  expect(await step().findByText(words)).toBeVisible();
  expect(step().getByLabelText("Model").getAttribute("aria-describedby")).toContain(step().getByText(words).id);
  expect(step().getByText(words).id).not.toBe("");
  await user.click(step().getByRole("button", { name: "Use it" }));
  // Going on elsewhere does not take it either.
  await user.click(flowStep(/^News/));
  expect(flowStep(/^News/)).toHaveTextContent("Test model");
  expect(flowStep(/^News/)).not.toHaveTextContent("gpt");
  await user.clear(step().getByLabelText("Model"));
  await user.type(step().getByLabelText("Model"), "openrouter:openai/gpt-9");
  expect(step().queryByText(/There is no provider/)).toBeNull();
  await user.click(step().getByRole("button", { name: "Use it" }));
  expect(flowStep(/^News/)).toHaveTextContent("GPT-9 via OpenRouter");
});

it("says nothing about real or fake until it knows who works here", async () => {
  const slow = later();
  serve({ "POST /chat": slow.answer });
  render(<RunPage />);
  await pickEvent();
  expect(screen.queryByRole("note")).toBeNull();
  expect(asking().getByText(/Loading the agents\.$/)).toBeVisible();
  expect(screen.getByRole("main")).toHaveTextContent("AI agents read the news");
  expect(document.body).not.toHaveTextContent(/free\./);
  expect(isBlocked("Start the run")).toBe(true);
  expect(flowStep(/^News/).closest("[inert]")).not.toBeNull();
  slow.give(paidAnswer());
  await screen.findByText(/^\w+ AI agents read the news/);
  expect(screen.queryByRole("note")).toBeNull();
  expect(flowStep(/^News/)).not.toHaveTextContent("Test model");
});

it("never shows a number of fake agents without the band, even while the usual team is not known", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  serve({ "POST /chat": later().answer, "GET /runs/3": lockedRun() });
  render(<RunPage />);
  await screen.findByText("69%");
  expect(screen.getByRole("note")).toHaveTextContent("Test mode.");
});

it("does not call probable what has happened", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  serve({
    "GET /runs/3": lockedRun(),
    "GET /events": [],
    [`GET /events/${EVENT.id}`]: { ...EVENT, report_at: "2020-04-22T07:00:00+02:00" },
  });
  render(<RunPage />);
  const result = await screen.findByRole("region", { name: "Result" });
  await waitFor(() => {
    expect(result).toHaveTextContent("69%chance of a beat. The report is out by now.");
  });
  expect(result).not.toHaveTextContent("probably");
});

it("does not make up a name while the company is not known", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  const down = () => new Response("", { status: 500 });
  serve({ "GET /runs/3": lockedRun(), "GET /events": down(), [`GET /events/${EVENT.id}`]: down() });
  render(<RunPage />);
  expect(await screen.findByRole("region", { name: "Result" })).toHaveTextContent(/chance of a beat\. Probably/i);
  expect(await screen.findByRole("heading", { level: 1, name: "What this run was about cannot be shown" })).toBeVisible();
  expect(document.body).not.toHaveTextContent("The company will");
});

it("dims the flow only while there is nothing to forecast", async () => {
  const api = serve({ "GET /companies": [], "GET /events": [] });
  const { unmount } = render(<RunPage />);
  await screen.findByRole("option", { name: "Choose a company" });
  await waitFor(() => {
    expect(flowStep(/^News/).closest("[inert]")).not.toBeNull();
  });
  unmount();
  api.set("GET /companies", [EVENT.company]);
  api.set("GET /events", [EVENT]);
  render(<RunPage />);
  await pickEvent();
  expect(flowStep(/^News/).closest("[inert]")).toBeNull();
});

it("tries again to load a run", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  const api = serve({ "GET /runs/3": new Response("", { status: 500 }) });
  render(<RunPage />);
  const alert = await screen.findByRole("alert");
  expect(screen.queryByText("69%")).toBeNull();
  api.set("GET /runs/3", lockedRun());
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("69%")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps the keyboard when the button that opened the budget is gone", async () => {
  const month = {
    limit_usd: null,
    spent_usd: "0",
    open_runs_usd: "0",
    left_usd: "0",
    month_ends_at: "2027-05-01T00:00:00Z",
  };
  const api = serve({ "GET /budget": month, "PUT /budget": { ...month, limit_usd: "20" } });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: "Set a monthly budget" }));
  api.set("GET /budget", { ...month, limit_usd: "20" });
  await user.type(screen.getByLabelText(/Most the models may cost/), "20");
  await user.click(button("Save"));
  expect(await screen.findByRole("button", { name: "This month $0.00 of $20.00" })).toHaveFocus();
});

it("follows the height of the band, so that it covers nothing", async () => {
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(71);
  serve({ "POST /chat": chatAnswer() });
  const { container } = render(<RunPage />);
  await screen.findByRole("note");
  expect(container.firstElementChild).toHaveStyle({ "--band": "71px" });
  vi.restoreAllMocks();
});

it("marks the runs of fake agents, and says when another forecast of the team counts", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  serve({
    "GET /runs/3": lockedRun(),
    [RUNS]: [listed({ made_up: true, counts_for: [] }), listed({ id: 2, started_at: "2020-03-01T10:00:00Z" })],
  });
  render(<RunPage />);
  const items = within(await screen.findByRole("region", { name: "Earlier runs" })).getAllByRole("listitem");
  expect(items.map((item) => within(item).queryByText("Test") !== null)).toEqual([true, false]);
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("Only its first one counts");
});

it("does not say so about the first forecast of a team", async () => {
  window.history.replaceState(null, "", "/?event=7&run=3");
  serve({ "GET /runs/3": lockedRun(), [RUNS]: [listed()] });
  render(<RunPage />);
  await screen.findByRole("region", { name: "Earlier runs" });
  expect(screen.getByRole("region", { name: "Result" })).not.toHaveTextContent("Only its first one counts");
});
