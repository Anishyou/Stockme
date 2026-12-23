import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { chatAnswer, refuse, serve } from "../test/server";
import { DEFAULT_AGENTS, setCount } from "./lineup";
import { RunPage } from "./RunPage";

const START = `POST /events/${EVENT.id}/runs`;
const user = userEvent.setup();
const flowStep = (name: RegExp) => screen.getByRole("button", { name });
const chat = () => within(screen.getByRole("log"));
const button = (name: string) => {
  const [first] = screen.getAllByRole("button", { name });
  if (!first) throw new Error(`No button ${name}`);
  return first;
};

async function pickEvent() {
  await user.selectOptions(await screen.findByLabelText("Company and report"), String(EVENT.id));
}

async function addDocument(url = "https://example.com/q4") {
  await user.click(button("Add a document"));
  const dialog = within(screen.getByRole("dialog"));
  await user.type(dialog.getByLabelText("Title"), "Q4 statement");
  await user.type(dialog.getByLabelText("Address"), url);
  fireEvent.change(dialog.getByLabelText("Published"), { target: { value: "2026-01-30T09:00" } });
  await user.type(dialog.getByLabelText("Text"), "Revenue grew.");
  await user.click(dialog.getByRole("button", { name: "Add" }));
}

it("goes from a company to a locked forecast, and starts only on a click", async () => {
  const api = serve({});
  render(<RunPage />);
  await pickEvent();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Example AG, before earnings");
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();

  await addDocument();
  expect(api.sent(START)).toEqual([]);
  api.set("GET /runs/3", lockedRun());
  await user.click(button("Start the run"));

  expect(await screen.findByText("69%")).toBeVisible();
  expect(screen.getByRole("region", { name: "Result" })).toHaveTextContent("from 58% to 72%");
  expect(chat().getByText(/Locked at 69%/)).toBeVisible();
  expect(api.sent("POST /lineups")).toEqual([
    { name: "3 analysts, a bull, a bear and 5 judges", agents: DEFAULT_AGENTS },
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

it("uses a lineup that was saved before, so that the Lab counts it as one", async () => {
  const api = serve({ "GET /lineups": [{ id: 5, name: "Mine", agents: DEFAULT_AGENTS }] });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toMatchObject([{ lineup_id: 5 }]);
  });
  expect(api.sent("POST /lineups")).toEqual([]);
});

it("changes a step by hand, and shows it in the flow", async () => {
  serve({});
  render(<RunPage />);
  await user.click(flowStep(/^News/));
  const step = within(screen.getByRole("region", { name: "Selected step" }));
  await user.click(step.getByRole("button", { name: "One agent more" }));
  expect(flowStep(/^News/)).toHaveTextContent("2 × fake:steady");
  await user.selectOptions(step.getByLabelText("Model"), "fake:two");
  expect(flowStep(/^News/)).toHaveTextContent("2 × fake:two");
  await user.selectOptions(step.getByLabelText("Model"), "Another model…");
  await user.type(step.getByLabelText("Model"), "openrouter:vendor/clever");
  await user.click(step.getByRole("button", { name: "Use it" }));
  expect(flowStep(/^News/)).toHaveTextContent("2 × clever");
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect(flowStep(/^6 judges/)).toBeVisible();
});

it("takes the draft of the chat over and sends the one on the screen", async () => {
  const seven = setCount(DEFAULT_AGENTS, "judge", 7);
  const paid = seven.map((agent) => ({ ...agent, model: "openrouter:vendor/clever" }));
  const api = serve({
    "POST /chat": ({ message }: { message: string }) =>
      message === "make it 7 judges"
        ? chatAnswer({ reply: "Seven <i>judges</i>.", draft: draftWith(paid) })
        : chatAnswer({ draft: draftWith(message === "" ? paid : seven) }),
  });
  const draftWith = (agents: typeof paid) => ({ event_id: 7, lineup: { name: "Draft", agents } });
  render(<RunPage />);
  await user.click(await screen.findByRole("button", { name: "One judge fewer" }));
  await user.type(screen.getByRole("textbox", { name: /Try/ }), "make it 7 judges{Enter}");

  expect(await chat().findByText("Seven <i>judges</i>.")).toBeVisible();
  expect(flowStep(/^7 judges/)).toBeVisible();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Example AG");
  const [message] = api.sent("POST /chat").filter((b) => (b as { message: string }).message);
  expect(message).toMatchObject({ draft: { event_id: null, lineup: { agents: { length: 11 } } } });
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  expect(screen.getByText("Documents of 200 kB in all")).toBeInTheDocument();
});

it("does not start what the service says cannot start", async () => {
  serve({
    "POST /chat": chatAnswer({ can_start: false, reason: "No API key is set for openrouter." }),
  });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  expect((await screen.findAllByText("No API key is set for openrouter."))[0]).toBeVisible();
  expect(button("Start the run")).toBeDisabled();
});

it("says why a run was refused", async () => {
  serve({ [START]: refuse(409, "The month has only $0.10 left") });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.click(button("Start the run"));
  expect(await chat().findByText(/The month has only \$0.10 left/)).toBeVisible();
  expect(button("Start the run")).toBeEnabled();
});

it("warns that a run may have started when the answer got lost", async () => {
  serve({
    [START]: () => {
      throw new TypeError("Failed to fetch");
    },
  });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.click(button("Start the run"));
  expect(await chat().findByText(/may have started all the same/)).toBeVisible();
});

it("takes a double click for one, so that it does not cancel what it started", async () => {
  const api = serve({ "POST /runs/3/cancel": sampleRun({ status: "cancelled" }) });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  fireEvent.click(button("Start the run"), { detail: 1 });
  await screen.findAllByRole("button", { name: "Cancel the run" });
  fireEvent.click(button("Cancel the run"), { detail: 2 });
  expect(api.sent("POST /runs/3/cancel")).toEqual([]);
});

it("cancels a run", async () => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({ "POST /runs/3/cancel": sampleRun({ status: "cancelled" }) });
  render(<RunPage />);
  await screen.findAllByRole("button", { name: "Cancel the run" });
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
  expect(screen.getByText(/This is a test, not a forecast/)).toBeVisible();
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
  await user.type(screen.getByLabelText(/Models may cost/), "12,50");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("button", { name: "This month $0.00 of $12.50" })).toBeVisible();
  expect(api.sent("PUT /budget")).toEqual([{ limit_usd: "12.50" }]);
});

it("stays calm without a service", async () => {
  serve({ "GET /events": new Response("Bad gateway", { status: 502 }) });
  render(<RunPage />);
  expect(await screen.findByText(/The service does not answer/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /budget/ })).toBeNull();
});
