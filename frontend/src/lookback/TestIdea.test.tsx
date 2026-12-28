import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Company } from "../api/types";
import { causes, inCommon, wrongCall } from "../test/lookBacks";
import { user } from "../test/page";
import { EVENT } from "../test/samples";
import { listedCompany, refuse, serve } from "../test/server";
import { TEAMS, madeFrom } from "../test/teams";
import { InLab } from "./InLab";
import plainLines from "../test/plainLines.json";
import { doubtsAbout, inOneLine } from "./instruction";

const SAVE = "POST /looking-back/ideas/1/version";
const BUTTON = "Save as a new team";

async function openForm(answers: Parameters<typeof serve>[0] = {}) {
  const call = wrongCall(1, "Ask about\n one-off effects.");
  const worth = { ...call, idea: call.idea && { ...call.idea, decision: "worth_testing" as const } };
  const api = serve({
    "GET /looking-back/in-common": inCommon(causes([worth])),
    "GET /lineups": TEAMS,
    [SAVE]: { ...TEAMS[1], id: 14, made_from: madeFrom() },
    ...answers,
  });
  render(<InLab ready />);
  await user.click(await screen.findByRole("button", { name: "Test this idea" }));
  await screen.findByLabelText("Instruction");
  return { api, form: within(screen.getByRole("dialog", { name: "Test this idea" })) };
}

it("offers a test only for an idea that is worth testing", async () => {
  serve({ "GET /looking-back/in-common": inCommon(causes([wrongCall(1, "An idea")])) });
  render(<InLab ready />);
  await screen.findByText("An idea");
  expect(screen.queryByRole("button", { name: "Test this idea" })).toBeNull();
});

it("saves exactly what stands on the screen, and nothing before that", async () => {
  const { api, form } = await openForm();
  const text = form.getByLabelText("Instruction");
  expect(form.getByLabelText("Team")).toHaveFocus();
  expect(text).toHaveValue("Ask about one-off effects.");
  expect(form.getByLabelText("Team")).toHaveValue("12");
  expect(form.getByLabelText("Who gets the instruction")).toHaveValue("judge");
  expect(form.getByText("Read this text before you save.")).toBeVisible();
  expect(form.getByText(/^Saving makes a new team and leaves team 12 as it is\. Nothing starts/)).toBeVisible();
  fireEvent.change(text, { target: { value: "Name every\u200b one-off\neffect. " } });
  expect(text).toHaveValue("Name every one-off effect. ");
  await user.selectOptions(form.getByLabelText("Who gets the instruction"), "The whole team");
  expect(api.sent(SAVE)).toEqual([]);

  await user.click(form.getByRole("button", { name: BUTTON }));
  const done = within(await screen.findByRole("dialog", { name: "Team 14 is saved" }));
  expect(api.sent(SAVE)).toEqual([
    { lineup_id: 12, agent: "team", instruction: "Name every one-off effect.", expected_effect: "Fewer surprises." },
  ]);
  expect(done.getByText(/type “use team 14”/)).toBeVisible();
  expect(document.activeElement).toHaveTextContent(/^Team 14 is team 12 with an instruction of yours/);
  await user.click(done.getByRole("button", { name: "Stay here" }));
  expect(screen.getByText("Made from it: team 14.")).toBeVisible();
});

it("shows what a team was told before, and asks who gets it if the agent is not there", async () => {
  const idea = wrongCall(1, "An idea");
  const forBulls = { ...idea, idea: idea.idea && { ...idea.idea, decision: "worth_testing" as const, agent: "bull" } };
  const { form } = await openForm({ "GET /looking-back/in-common": inCommon(causes([forBulls])) });
  expect(form.getByLabelText("Who gets the instruction")).toHaveValue("");
  expect(form.queryByText(/with an instruction of yours/)).toBeNull();
  await user.selectOptions(form.getByLabelText("Team"), "13");
  expect(form.getByText("The new team keeps what team 13 was told already:")).toBeVisible();
  expect(form.getByText("Name the <b>one-off</b> effects.")).toBeVisible();
  await user.click(form.getByRole("button", { name: BUTTON }));
  expect(form.getByRole("alert")).toHaveTextContent("Choose who gets the instruction first.");
});

it("chooses no dropped team by itself", async () => {
  const [, plain] = TEAMS;
  const { form } = await openForm({ "GET /lineups": [{ ...TEAMS[0], dropped: true }, plain] });
  const select = form.getByLabelText("Team");
  expect(select).toHaveValue(String(plain.id));
});

it("stops a text that is too long and says what the service refuses", async () => {
  const { api, form } = await openForm({ [SAVE]: () => refuse(409, "There is a team with exactly this") });
  const text = form.getByLabelText("Instruction");
  fireEvent.change(text, { target: { value: "x".repeat(601) } });
  await user.click(form.getByRole("button", { name: BUTTON }));
  expect(form.getByRole("alert")).toHaveTextContent("The instruction is too long. It can have 600 characters.");
  expect(api.sent(SAVE)).toEqual([]);
  fireEvent.change(text, { target: { value: "Short." } });
  await user.click(form.getByRole("button", { name: BUTTON }));
  expect(await form.findByText("There is a team with exactly this.")).toBeVisible();
  expect(text).toHaveValue("Short.");
});

it("warns of a company and of a result, and still lets the owner decide", async () => {
  const { api, form } = await openForm({ "GET /companies": [listedCompany(EVENT.company)] });
  fireEvent.change(form.getByLabelText("Instruction"), { target: { value: "Example missed by 4%." } });
  expect(form.getByText(/It seems to name Example AG/)).toBeVisible();
  expect(form.getByText(/It seems to name a result/)).toBeVisible();
  await user.click(form.getByRole("button", { name: BUTTON }));
  await screen.findByRole("dialog", { name: "Team 14 is saved" });
  expect(api.sent(SAVE)).toHaveLength(1);
});

const company = (name: string, ticker: string): Company => ({ ...EVENT.company, name, ticker });

it.each([
  ["Look at siemens first.", "Siemens AG", "SIE", 1],
  ["Buy SIE.", "Siemens AG", "SIE", 1],
  ["Sieve the news.", "Siemens AG", "SIE", 0],
  ["Go on as before.", "ON Semiconductor Corp.", "ON", 0],
  ["Mind A and B.", "Agilent", "A", 0],
  ["Was Q3 2026 special?", "Siemens AG", "SIE", 1],
])("knows what may hold for one question only: %s", (text, name, ticker, doubts) => {
  expect(doubtsAbout(text, [company(name, ticker)])).toHaveLength(doubts);
});

// The service refuses by the same cases, see backend/tests/test_ideas.py.
it.each(plainLines)("leaves only what can be seen: $name", ({ typed, clean }) => {
  expect(inOneLine(typed)).toBe(clean);
  expect(inOneLine(clean)).toBe(clean);
});

it("says what is missing until the owner writes it", async () => {
  const { api, form } = await openForm();
  const [text, effect] = [form.getByLabelText("Instruction"), form.getByLabelText("What you expect from it")];
  fireEvent.change(text, { target: { value: "  " } });
  fireEvent.change(effect, { target: { value: "" } });
  await user.click(form.getByRole("button", { name: BUTTON }));
  expect(form.getByRole("alert")).toHaveTextContent("Write the instruction first.");
  expect(text).toHaveFocus();
  await user.type(text, "Short.");
  expect(form.queryByRole("alert")).toBeNull();
  await user.click(form.getByRole("button", { name: BUTTON }));
  expect(form.getByRole("alert")).toHaveTextContent("Write what you expect from it first.");
  expect(effect).toHaveFocus();
  expect(api.sent(SAVE)).toEqual([]);
});

it.each(["Cancel", "Close"])("keeps what was typed after %s", async (name) => {
  const { api, form } = await openForm();
  fireEvent.change(form.getByLabelText("Instruction"), { target: { value: "My own words." } });
  await user.selectOptions(form.getByLabelText("Team"), "13");
  await user.click(form.getByRole("button", { name }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Test this idea" }));
  expect(await screen.findByLabelText("Instruction")).toHaveValue("My own words.");
  expect(screen.getByLabelText("Team")).toHaveValue("13");
  expect(api.sent(SAVE)).toEqual([]);
});

it("offers no whole team where there are only judges", async () => {
  const [team] = TEAMS;
  const alone = { ...team, agents: team.agents.slice(-1) };
  const { form } = await openForm({ "GET /lineups": [alone] });
  expect(within(form.getByLabelText("Who gets the instruction")).getAllByRole("option")).toHaveLength(2);
  expect(form.getByLabelText("Who gets the instruction")).toHaveValue("judge");
});
