import { expect, it } from "vitest";
import type { Run, RunAgent } from "../api/types";
import { lockedRun, sampleRun } from "../test/samples";
import { claimsText, groupState, leftOutText, narrate, stageOf, toneOf } from "./progress";

const withStates = (state: (agent: RunAgent) => RunAgent["state"]): Run => {
  const run = sampleRun();
  return { ...run, agents: run.agents.map((agent) => ({ ...agent, state: state(agent) })) };
};
const isAnalyst = (agent: RunAgent) => ["filings", "news", "numbers", "changes"].includes(agent.role);

it("follows the order of the agents", () => {
  expect(stageOf(null)).toBe("ready");
  expect(stageOf(sampleRun())).toBe("read");
  expect(stageOf(withStates((a) => (isAnalyst(a) ? "done" : "waiting")))).toBe("argue");
  expect(stageOf(withStates((a) => (a.role === "judge" ? "working" : "done")))).toBe("judge");
  expect(stageOf(lockedRun())).toBe("locked");
  expect(stageOf(sampleRun({ status: "failed" }))).toBe("stopped");
});

it("skips the stages of roles that are left out", () => {
  const run = sampleRun();
  const agents = run.agents.filter((agent) => agent.role === "judge");
  expect(stageOf({ ...run, agents })).toBe("judge");
});

it("sums a group up in a few words", () => {
  const [first, second, third] = sampleRun().agents;
  if (!first || !second || !third) throw new Error("The sample has too few agents");
  expect(groupState([first]).text).toBe("Waiting");
  expect(groupState([{ ...first, state: "working" }]).text).toBe("Reading");
  expect(groupState([{ ...first, state: "done" }, second, third]).text).toBe("1 of 3 done");
  expect(groupState([{ ...first, state: "failed" }, second]).text).toBe("Failed");
  expect(groupState([]).text).toBe("Left out");
});

it("counts claims and their documents", () => {
  const agents = lockedRun().agents.filter((agent) => isAnalyst(agent) && agent.role !== "changes");
  expect(claimsText(agents)).toBe("3 claims from 1 document");
  expect(claimsText(sampleRun().agents)).toBe("Found nothing it could back with a source");
});

it("says what the agent that compares two reports has done", () => {
  const agent = lockedRun().agents.find(({ role }) => role === "changes");
  if (!agent) throw new Error("The sample has no such agent");
  const none = { ...agent, claims: [] };
  expect(claimsText([agent])).toBe("2 changes found");
  // Another agent that found the same adds nothing.
  expect(claimsText([agent, agent])).toBe("2 changes found");
  expect(claimsText([{ ...none, claims_dropped: 3 }])).toBe("3 changes, none could be confirmed");
  expect(claimsText([{ ...none, claims_dropped: 1 }])).toBe("1 change, not confirmed");
  expect(claimsText([none])).toBe("Found no change");
  expect(claimsText([{ ...none, reason: "Only one report is stored" }])).toBe("Had nothing to compare");
  expect(groupState([{ ...none, state: "working" }]).text).toBe("Reading");
  expect(leftOutText([agent])).toBeNull();
  expect(leftOutText([{ ...agent, claims_dropped: 1 }])).toBe(
    "1 more change is not shown, because the reports do not bear it out: a quote is too short or not there word for word and number for number, or the other report says the same.",
  );
  expect(leftOutText([{ ...none, claims_dropped: 2 }])).toBe(
    "2 changes are not shown, because the reports do not bear them out: a quote is too short or not there word for word and number for number, or the other report says the same.",
  );
  expect(leftOutText([{ ...agent, role: "news", claims_dropped: 2 }])).toBe(
    "2 claims left out, because no source was named.",
  );
});

it("does not call an agent done that was never asked", () => {
  const agent = lockedRun().agents.find(({ role }) => role === "changes");
  if (!agent) throw new Error("The sample has no such agent");
  const skipped = { ...agent, claims: [], calls: 0, reason: "Only one report is stored" };
  expect(groupState([skipped])).toEqual({ busy: false, done: true, text: "Skipped" });
  expect(toneOf([skipped])).toBeNull();
  expect(groupState([agent]).text).toBe("Done");
  expect(toneOf([agent])).toBe("good");
});

it("keeps the number to itself until the scene has shown it", () => {
  const run = lockedRun();
  const text = (revealed: boolean) => narrate(run, revealed, "DAX").map((note) => note.text).join(" ");
  expect(text(false)).not.toContain("69");
  expect(text(true)).toContain("Locked: 69% chance of a beat");
  // It stays in the chat when the next draft has real agents.
  expect(text(true)).toContain("This was a test: fake agents made up every answer.");
});

it("says what a stopped run has cost", () => {
  expect(narrate(sampleRun({ status: "cancelled" }), false, "DAX").at(-1)?.text).toBe(
    "You cancelled the run. It cost at most $0.12.",
  );
});

it("says in the chat as well why a run failed", () => {
  const failed = sampleRun({ status: "failed", error: "The budget of $2 is reached" });
  expect(narrate(failed, false, "DAX").at(-1)?.text).toBe(
    "The run failed, so there is no forecast. The budget of $2 is reached. It cost at most $0.12.",
  );
});

it("says in the note of a lock how much of it was made up", () => {
  const run = lockedRun();
  const last = (isReal: (agent: RunAgent) => boolean) =>
    narrate(
      { ...run, agents: run.agents.map((a) => (isReal(a) ? { ...a, model: "openrouter:v/a" } : a)) },
      true,
      "DAX",
    ).at(-1)?.text;
  expect(last(() => true)).toBe("Locked: 69% chance of a beat. Nothing can change it now.");
  expect(last(isAnalyst)).toContain("fake agents made up some of the answers");
});
