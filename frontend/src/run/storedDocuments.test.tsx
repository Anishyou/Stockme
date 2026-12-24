import { render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { DocumentSize } from "../api/types";
import { START, addDocument, ask, button, chat, isBlocked, paidAnswer, pickEvent, user } from "../test/page";
import { EVENT, lockedRun, sampleRun } from "../test/samples";
import { chatAnswer, later, refuse, serve } from "../test/server";
import { RunPage } from "./RunPage";

/** A run without documents in its request reads what is stored about the company. */

const NONE =
  "No stored document of this company was published since 2026-08-26 07:00 UTC. Collect some with POST /api/companies/2/collect or send them with the request";
const { estimate } = chatAnswer();
const holds = (amount: string) => ({
  ...estimate,
  assumptions: [
    `No documents are named, so the agents get what is stored of this company now: ${amount} with 5,000 bytes of text.`,
  ],
});
const nothing = { ...estimate, warnings: [`${NONE}.`] };
/** Documents by hand take the place of the stored ones. */
const emptyStore = ({ documents }: { documents: DocumentSize[] }) =>
  chatAnswer(documents.length > 0 ? {} : { estimate: nothing });
const papers = () => within(screen.getByRole("region", { name: "Documents" }));

it("starts with the stored documents, and says before how many there are", async () => {
  const slow = later();
  const api = serve({ "POST /chat": slow.answer });
  render(<RunPage />);
  await pickEvent();
  expect(papers().getByText(/Looking up what is stored/)).toBeVisible();
  // Not even free agents start before it is clear what they would read.
  expect(isBlocked("Start the run")).toBe(true);
  slow.give(chatAnswer({ estimate: holds("3 documents") }));
  expect(await papers().findByText(/read the 3 documents stored about this company/)).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toEqual([{ lineup_id: 1 }]);
  });
});

it("says that nothing is stored, and lets one be added by hand", async () => {
  const api = serve({ "POST /chat": emptyStore });
  render(<RunPage />);
  await pickEvent();
  expect((await screen.findAllByText(/^Nothing recent is stored about this company/))[0]).toBeVisible();
  expect(screen.queryByText(/POST \/api/)).toBeNull();
  expect(screen.getByText("Not ready yet")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start the run" })).toBeNull();

  await addDocument();
  expect(await screen.findByText("Ready to start")).toBeVisible();
  expect(papers().getByText(/read only these, not what is stored/)).toBeVisible();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toMatchObject([{ documents: [{ title: "Q4 statement" }] }]);
  });
});

it("names everything that is in the way, not only the first", async () => {
  serve({
    "POST /chat": paidAnswer({
      estimate: nothing,
      can_start: false,
      reason: "This cannot start, because no API key is set for openrouter.",
    }),
  });
  render(<RunPage />);
  await pickEvent();
  expect((await screen.findAllByText(/^Nothing recent is stored/))[0]).toBeVisible();
  expect(screen.getByText(/no API key is set for openrouter/)).toBeVisible();
});

it("notices when more documents were stored in the meantime", async () => {
  const api = serve({ "POST /chat": chatAnswer({ estimate: holds("3 documents") }) });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  api.set("POST /chat", chatAnswer({ estimate: holds("4 documents") }));
  document.dispatchEvent(new Event("visibilitychange"));
  // The old answer stands until the new one is here.
  expect(isBlocked("Start the run")).toBe(false);
  expect(await papers().findByText(/the 4 documents/)).toBeVisible();
});

it("goes back to a draft after a run of stored documents, because there may be others now", async () => {
  const api = serve({ "POST /chat": chatAnswer({ estimate: holds("3 documents") }) });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  await user.click(button("Start the run"));
  api.set("GET /runs/3", lockedRun());
  await screen.findAllByRole("button", { name: "Prepare another run" }, { timeout: 3000 });
  expect(papers().getByText("Quarterly statement")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Run it again" })).toBeNull();

  api.set("POST /chat", chatAnswer({ estimate: holds("4 documents") }));
  await user.click(button("Prepare another run"));
  expect(await papers().findByText(/the 4 documents/)).toBeVisible();
  expect(papers().queryByText("Quarterly statement")).toBeNull();
  expect(api.sent(START)).toHaveLength(1);
});

it("shows a refusal word for word, and looks again at what is stored", async () => {
  const api = serve({
    "POST /chat": chatAnswer({ estimate: holds("3 documents") }),
    [START]: refuse(409, NONE),
  });
  render(<RunPage />);
  await pickEvent();
  await papers().findByText(/the 3 documents/);
  api.set("POST /chat", emptyStore);
  await user.click(button("Start the run"));
  expect(await chat().findByText(new RegExp(NONE))).toBeVisible();
  expect((await screen.findAllByText(/^Nothing recent is stored/))[0]).toBeVisible();
});

it("does not repeat in the chat what stands beside the start button", async () => {
  const warning = "The budget of $2.00 could be too small.";
  const cost = "It usually costs about $0.42, and at most $1.10 if no call has to be repeated.";
  serve({
    "POST /chat": paidAnswer({
      reply: `Changed: 7 judges instead of 5. ${cost} ${warning} Nothing starts until you confirm the draft.`,
      estimate: { ...holds("3 documents"), warnings: [warning] },
    }),
  });
  render(<RunPage />);
  await pickEvent();
  await ask("use 7 judges");
  expect(await chat().findByText("Changed: 7 judges instead of 5.")).toBeVisible();
  expect((await screen.findAllByText("Estimated cost $0.42"))[0]).toBeVisible();
  expect(screen.getAllByText(warning)).toHaveLength(1);
});

it("says how to begin with an empty database, and notices the first company", async () => {
  const api = serve({ "GET /events": [], "GET /companies": [] });
  render(<RunPage />);
  const steps = () => within(screen.getByRole("region", { name: "First steps" }));
  await screen.findByRole("region", { name: "First steps" });
  expect(steps().getByText("docker compose exec api python -m stockme.starter")).toBeVisible();
  expect(screen.queryByLabelText("Company and report")).toBeNull();

  api.set("GET /companies", [EVENT.company]);
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await steps().findByText(/1 company known so far/)).toBeVisible();
  expect(steps().queryByText(/stockme.starter/)).toBeNull();

  api.set("GET /events", [EVENT]);
  document.dispatchEvent(new Event("visibilitychange"));
  expect(await screen.findByLabelText("Company and report")).toBeVisible();
  expect(screen.queryByRole("region", { name: "First steps" })).toBeNull();
});

it("shows a run that read stored documents with their sources", async () => {
  window.history.replaceState(null, "", "/?run=3");
  serve({ "GET /runs/3": sampleRun() });
  render(<RunPage />);
  expect(await screen.findByRole("link", { name: "Quarterly statement" })).toBeVisible();
});
