import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { START, addDocument, ask, asking, button, chat, draftOf, flowStep, pickEvent, settle, step, user } from "../test/page";
import { sampleRun } from "../test/samples";
import { chatAnswer, serve } from "../test/server";
import { TEAMS, madeFrom, other } from "../test/teams";
import { beginDraft } from "./keptDraft";
import { RunPage } from "./RunPage";

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

const AGENTS = TEAMS[1].agents.map(({ role, model }) => ({ role, model }));
const WORDS = "Name the <b>one-off</b> effects.";
const lastDraft = (api: ReturnType<typeof serve>) => (api.sent("POST /chat").at(-1) as { draft: object }).draft;

async function openWithTeam() {
  const api = serve({ "GET /lineups": TEAMS });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  await user.selectOptions(await screen.findByLabelText("Team"), "13");
  return api;
}

it("offers no choice as long as no idea is tested", async () => {
  serve({ "GET /lineups": [TEAMS[0]] });
  render(<RunPage />);
  await pickEvent();
  expect(screen.queryByLabelText("Team")).toBeNull();
});

it("starts the chosen team by its number, and saves no other one", async () => {
  const api = await openWithTeam();
  expect(screen.getByText(WORDS)).toBeVisible();
  // Only the judge is told something.
  expect(screen.getAllByText("With your instruction")).toHaveLength(1);
  expect(screen.getByRole("button", { name: /^1 judge.*With your instruction/ })).toBeVisible();
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: 13, lineup: { agents: AGENTS } });
  await settle();
  await user.click(button("Start the run"));
  await expect.poll(() => api.sent(START)).toMatchObject([{ lineup_id: 13 }]);
  expect(api.sent("POST /lineups")).toEqual([]);
});

it("says that the instruction is gone once the agents change", async () => {
  const api = await openWithTeam();
  await user.click(flowStep(/^News/));
  await user.click(step().getByRole("button", { name: "One agent more" }));
  expect(asking().getByText(/this is no longer team 13, so it has no instruction of yours/)).toBeVisible();
  expect(screen.queryByText(WORDS)).toBeNull();
  expect(screen.getByLabelText("Team")).toHaveDisplayValue("As put together below");
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: null });
  await user.selectOptions(screen.getByLabelText("Team"), "The usual team");
  expect(screen.queryByText(/no longer team 13/)).toBeNull();
});

it("takes the team that the chat has chosen", async () => {
  const api = serve({
    "GET /lineups": TEAMS,
    "POST /chat": (body: { message: string }) =>
      body.message
        ? chatAnswer({ changed: "This is team 13.", made_from: madeFrom(), draft: { ...draftOf(AGENTS), lineup_id: 13 } })
        : chatAnswer(),
  });
  render(<RunPage />);
  await pickEvent();
  await ask("use team 13");
  expect(await chat().findByText("This is team 13.")).toBeVisible();
  expect(await screen.findByLabelText("Team")).toHaveValue("13");
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: 13 });
});

it("keeps a team that the chat has chosen instead of one model alone with the same agents", async () => {
  const api = serve({
    "GET /lineups": TEAMS,
    "POST /chat": ({ message, draft }: { message: string; draft: ReturnType<typeof draftOf> }) =>
      message
        ? chatAnswer({ chosen: true, made_from: madeFrom(), draft: { ...draft, lineup_id: 13 } })
        : chatAnswer(),
  });
  window.history.replaceState(null, "", "/?event=7&alone");
  render(<RunPage />);
  await settle();
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup: { agents: [{ role: "judge" }] } });
  await ask("Research $EXM with team 13");
  expect(await screen.findByText(WORDS)).toBeVisible();
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: 13 });
});

it("prepares another run of the same team, and offers the other one", async () => {
  const run = sampleRun({
    lineup_id: 13,
    version: "13:1",
    status: "done",
    made_from: madeFrom(),
    agents: sampleRun().agents.slice(-1),
  });
  const api = serve({
    "GET /lineups": TEAMS,
    "GET /runs/3": run,
    "GET /runs/3/other-versions": [other({ lineup_id: 12, made_from: null })],
  });
  window.history.replaceState(null, "", "/?event=7&run=3");
  render(<RunPage />);
  const offer = within(await screen.findByRole("region", { name: "Ask the other team the same" }));
  expect(offer.getByRole("button", { name: "Ask team 12 the same" })).toBeVisible();
  expect(screen.getByText(WORDS)).toBeVisible();
  await settle();
  await user.click(button("Prepare another run"));
  // One judge with an instruction is no model alone, so nobody looks up who has answered alone.
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: 13 });
  expect(screen.getByText(WORDS)).toBeVisible();
  expect(api.sent("GET /events/7/who-says-what")).toEqual([]);
});

/** As a new load of the page */
function comeBack(address = "/") {
  cleanup();
  window.history.replaceState(null, "", address);
  render(<RunPage />);
}

it("is still the chosen team after a reload, with its instruction and without keeping the words of it", async () => {
  const api = await openWithTeam();
  expect(JSON.stringify(window.sessionStorage)).not.toContain("one-off");
  comeBack();
  expect(await screen.findByText(WORDS)).toBeVisible();
  expect(screen.getByLabelText("Team")).toHaveValue("13");
  await expect.poll(() => lastDraft(api)).toMatchObject({ lineup_id: 13 });
  await settle();
  await user.click(button("Start the run"));
  await expect.poll(() => api.sent(START)).toMatchObject([{ lineup_id: 13 }]);
  expect(api.sent("POST /lineups")).toEqual([]);
});

it("is still there after a look at one model alone", async () => {
  await openWithTeam();
  comeBack("/?event=7&alone");
  await settle();
  comeBack();
  expect(await screen.findByText(WORDS)).toBeVisible();
});

it.each([
  ["is gone", [TEAMS[0]]],
  ["has other agents", [TEAMS[0], { ...TEAMS[1], agents: TEAMS[1].agents.slice(1) }]],
])("says that the instruction is gone if the kept team %s, and forgets its number", async (_, lineups) => {
  await openWithTeam();
  serve({ "GET /lineups": lineups });
  comeBack();
  expect(await asking().findByText(/^Team 13 is not there any more with these agents/)).toBeVisible();
  expect(flowStep(/^News/)).toBeVisible();
  expect(screen.queryByText(WORDS)).toBeNull();
  serve({ "GET /lineups": TEAMS });
  comeBack();
  await settle();
  expect(screen.queryByText(WORDS)).toBeNull();
});

it("starts nothing as long as nobody knows whether an instruction belongs to the kept team", async () => {
  await openWithTeam();
  const api = serve({ "GET /lineups": () => new Promise(() => undefined) });
  comeBack();
  await screen.findByLabelText("Company");
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);
  expect(api.sent("POST /lineups")).toEqual([]);
});

it("does not trust a kept number that is none", () => {
  const team = AGENTS;
  for (const number of ["13", -1, 1.5, null, {}]) {
    window.sessionStorage.setItem("stockme:draft:1", JSON.stringify({ address: "/?event=7", team, number }));
    expect(beginDraft()).toMatchObject({ team, number: null });
  }
  window.sessionStorage.setItem("stockme:draft:1", JSON.stringify({ address: "/?event=7", team: [], number: 13 }));
  expect(beginDraft()).toMatchObject({ team: null, number: null });
});
