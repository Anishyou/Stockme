import { render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { DocumentSize } from "../api/types";
import {
  START,
  addDocument,
  ask,
  button,
  chat,
  isBlocked,
  paidAnswer,
  pickEvent,
  settle,
  user,
} from "../test/page";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { chatAnswer, later, reads, refuse, serve } from "../test/server";
import { RunPage } from "./RunPage";

/** A run without documents in its request reads what is stored about the company. */

const NONE = "No stored document of this company was published since 2026-08-26 07:00 UTC.";
const { estimate } = chatAnswer();
const nothing = {
  reading: reads(0, { problem: "nothing_stored", warning: NONE }),
  estimate: { ...estimate, warnings: [NONE] },
};
/** Documents by hand take the place of the stored ones. */
const emptyStore = ({ documents }: { documents: DocumentSize[] }) =>
  chatAnswer(documents.length > 0 ? { reading: null } : nothing);
const papers = () => within(screen.getByRole("region", { name: "Documents" }));

it("starts with the stored documents, and says before how many there are", async () => {
  const slow = later();
  const api = serve({ "POST /chat": slow.answer });
  render(<RunPage />);
  await pickEvent();
  expect(papers().getByText(/Looking up what is stored/)).toBeVisible();
  // Not even free agents start before it is clear what they would read.
  expect(isBlocked("Start the run")).toBe(true);
  slow.give(chatAnswer({ reading: reads(3) }));
  expect(await papers().findByText(/read the 3 documents stored about this company.*Past share prices come on top/)).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
  });
});

it("says that nothing is stored, and lets one be added by hand", async () => {
  const api = serve({ "POST /chat": emptyStore });
  render(<RunPage />);
  await pickEvent();
  expect(await screen.findByText(/^Nothing recent is stored about this company/)).toBeVisible();
  expect(screen.queryByText(NONE)).toBeNull();
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();

  // At once, although this button was the one to start a moment ago
  await addDocument();
  await settle();
  expect(isBlocked("Start the run")).toBe(false);
  expect(papers().getByText(/read these and past share prices, not what is stored/)).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toMatchObject([{ documents: [{ title: "Q4 statement" }] }]);
  });
});

it("names everything that is in the way, not only the first", async () => {
  serve({
    "POST /chat": paidAnswer({
      ...nothing,
      can_start: false,
      blocked_by: "no_key",
      reason: "This cannot start, because no API key is set for openrouter.",
    }),
  });
  render(<RunPage />);
  await pickEvent();
  expect(await screen.findByText(/^Nothing recent is stored/)).toBeVisible();
  expect(screen.getByText(/no API key is set for openrouter/)).toBeVisible();
});

it("notices when more documents were stored in the meantime", async () => {
  const api = serve({ "POST /chat": chatAnswer({ reading: reads(3) }) });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  api.set("POST /chat", chatAnswer({ reading: reads(4) }));
  document.dispatchEvent(new Event("visibilitychange"));
  // The old answer stands until the new one is here.
  expect(isBlocked("Start the run")).toBe(false);
  expect(await papers().findByText(/the 4 documents/)).toBeVisible();
});

it("goes back to a draft after a run of stored documents, because there may be others now", async () => {
  const api = serve({ "POST /chat": chatAnswer({ reading: reads(3) }) });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  await user.click(button("Start the run"));
  api.set("GET /runs/3", lockedRun());
  await screen.findByRole("button", { name: "Prepare another run" }, { timeout: 3000 });
  expect(papers().getByText("Quarterly statement")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Run it again" })).toBeNull();

  api.set("POST /chat", chatAnswer({ reading: reads(4) }));
  await settle();
  await user.click(button("Prepare another run"));
  expect(await papers().findByText(/the 4 documents/)).toBeVisible();
  expect(papers().queryByText("Quarterly statement")).toBeNull();
  expect(api.sent(START)).toHaveLength(1);
});

it("looks again at what is stored when a start is refused", async () => {
  const api = serve({ "POST /chat": chatAnswer(), [START]: refuse(409, NONE) });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  api.set("POST /chat", emptyStore);
  await user.click(button("Start the run"));
  expect(await screen.findByText(/^Nothing recent is stored/)).toBeVisible();
  expect(screen.getByText("The run did not start.")).toBeVisible();
  expect(screen.queryByText(new RegExp(NONE))).toBeNull();
});

it("says before the start how many stored documents do not fit", async () => {
  serve({ "POST /chat": chatAnswer({ reading: reads(3, { left_out: 2 }) }) });
  render(<RunPage />);
  await pickEvent();
  expect(await papers().findByText(/the 3 documents stored.*2 more would not fit/)).toBeVisible();
});

it("says before the start that a team reads the earlier report too, and what for", async () => {
  const reading = reads(4, { with_earlier_report: true });
  const api = serve({ "POST /chat": chatAnswer({ reading }) });
  render(<RunPage />);
  await pickEvent();
  const among = "read the 4 documents stored about this company, among them the report before the newest one";
  expect(await papers().findByText(new RegExp(`${among}, only to compare the two\\.`))).toBeVisible();

  const { lineup, ...draft } = chatAnswer().draft;
  const judges = { ...lineup, agents: lineup.agents.filter(({ role }) => role === "judge") };
  api.set("POST /chat", chatAnswer({ reading, draft: { ...draft, lineup: judges } }));
  await settle();
  await ask("a single agent");
  expect(await papers().findByText(new RegExp(`${among}\\.`))).toBeVisible();
});

it("names the earlier report if the team has nobody to compare it", async () => {
  const report = { title: "Statement before", url: "https://example.com/before", published_at: "2027-01-01T08:00:00Z" };
  const long = { ...report, title: "Annual report", because: "too_long" };
  const run = { ...sampleRun(), left_out: [{ ...report, because: "earlier_report" }, long] };
  serve({ "POST /chat": chatAnswer({ reading: reads(3) }), [START]: run, "GET /runs/3": run });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  await user.click(button("Start the run"));
  expect(await screen.findByText("2 stored documents left out")).toBeVisible();
  expect(papers().getByText(/1 Jan 2027, the report before the newest one, which this team has nobody to compare/)).toBeInTheDocument();
  expect(papers().getByText(/1 Jan 2027, too long for this run/)).toBeInTheDocument();
});

it("still names what a run left out when the page is opened again", async () => {
  const report = { title: "Statement before", url: "https://example.com/before", published_at: "2027-01-01T08:00:00Z" };
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": { ...lockedRun(), left_out: [{ ...report, because: "too_long" }] } });
  render(<RunPage />);
  expect(await screen.findByText("1 stored document left out, too long for this run")).toBeVisible();
});

it("says in the chat only what a message has changed", async () => {
  const warning = "The budget of $2.00 could be too small.";
  const api = serve({
    "POST /chat": paidAnswer({
      reply: `Changed: 7 judges instead of 5. It usually costs about $0.42. ${warning}`,
      changed: "Changed: 7 judges instead of 5.",
      estimate: { ...estimate, warnings: [warning] },
    }),
  });
  render(<RunPage />);
  await pickEvent();
  await ask("use 7 judges");
  expect(await chat().findByText("Changed: 7 judges instead of 5.")).toBeVisible();
  expect(await screen.findByText(/about \$0\.42\.$/)).toBeVisible();
  expect(screen.getAllByText(warning)).toHaveLength(1);

  // Without a company the page shows none of the rest, so the chat says all of it.
  const reply = "Changed: 7 judges instead of 5. It needs a company.";
  api.set("POST /chat", chatAnswer({ event: null, reading: null, reply, changed: "Changed." }));
  await ask("use 7 judges");
  expect(await chat().findByText(reply)).toBeVisible();
});

it("says how to begin with an empty database, and notices the first company", async () => {
  const api = serve({ "GET /events": [], "GET /companies": [] });
  render(<RunPage />);
  const steps = () => within(screen.getByRole("region", { name: "First steps" }));
  await screen.findByRole("region", { name: "First steps" });
  expect(document.body).not.toHaveTextContent(/docker|python/);
  await user.click(steps().getByRole("button", { name: "How to add them" }));
  expect(screen.getByText("docker compose exec api python -m stockme.starter")).toBeVisible();
  expect(steps().getByRole("link", { name: "Earnings" })).toHaveAttribute("href", "/reports");
  expect(isBlocked("Start the run")).toBe(true);

  api.set("GET /companies", [EVENT.company]);
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await screen.findByRole("option", { name: "Example AG" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "First steps" })).toBeNull();
});

it("shows a run that read stored documents with their sources", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": sampleRun() });
  render(<RunPage />);
  expect(await screen.findByRole("link", { name: "Quarterly statement" })).toBeVisible();
});

it("says that all stored documents are too long, not that there are none", async () => {
  serve({ "POST /chat": chatAnswer({ reading: reads(0, { problem: "all_too_long", left_out: 2 }) }) });
  render(<RunPage />);
  await pickEvent();
  expect(await screen.findByText(/are all too long for a run/)).toBeVisible();
  expect(papers().getByText(/is too long for a run/)).toBeVisible();
  expect(papers().queryByText(/None yet/)).toBeNull();
});
