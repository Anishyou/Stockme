import { describe as group, expect, it } from "vitest";
import {
  agentsOf,
  DEFAULT_AGENTS,
  describe,
  inOrder,
  modelsOf,
  setCount,
  setModel,
  teamAtWork,
} from "./lineup";

const judges = (agents: typeof DEFAULT_AGENTS) => agentsOf(agents, "judge").map((a) => a.model);

group("the number of agents", () => {
  it("grows with the models of the group in turn", () => {
    const seven = setCount(DEFAULT_AGENTS, "judge", 7);
    expect(judges(seven)).toEqual([...judges(DEFAULT_AGENTS), "fake:one", "fake:two"]);
  });

  it("can drop to none, but not for the judges", () => {
    expect(agentsOf(setCount(DEFAULT_AGENTS, "news", 0), "news")).toEqual([]);
    expect(judges(setCount(DEFAULT_AGENTS, "judge", -3))).toEqual(["fake:one"]);
  });

  it("brings a role back where it belongs", () => {
    const without = setCount(DEFAULT_AGENTS, "news", 0);
    expect(setCount(without, "news", 1)).toEqual(DEFAULT_AGENTS);
  });

  it("stays within what the page can draw", () => {
    expect(judges(setCount(DEFAULT_AGENTS, "judge", 1e9))).toHaveLength(999);
  });
});

it("changes the model of a group or of one agent", () => {
  const all = setModel(DEFAULT_AGENTS, "judge", "openrouter:a/b");
  expect(modelsOf(agentsOf(all, "judge"))).toEqual(["openrouter:a/b"]);
  const one = setModel(DEFAULT_AGENTS, "judge", "openrouter:a/b", 1);
  expect(judges(one).slice(0, 3)).toEqual(["fake:one", "openrouter:a/b", "fake:three"]);
  expect(agentsOf(one, "bull")).toEqual(agentsOf(DEFAULT_AGENTS, "bull"));
});

it("can leave out the agent that compares two reports", () => {
  const without = setCount(DEFAULT_AGENTS, "changes", 0);
  expect(without).toHaveLength(10);
  expect(describe(without)).toBe("3 analysts, a bull, a bear and 5 judges");
  expect(setCount(without, "changes", 1)).toEqual(DEFAULT_AGENTS);
});

it("puts agents into their working order", () => {
  expect(inOrder([...DEFAULT_AGENTS].reverse()).map((a) => a.role)).toEqual(
    DEFAULT_AGENTS.map((a) => a.role),
  );
});

it("describes a lineup in words", () => {
  expect(describe(DEFAULT_AGENTS)).toBe("4 analysts, a bull, a bear and 5 judges");
  expect(describe([{ role: "judge", model: "fake:one" }])).toBe("1 judge");
});

group("what a team does, in one sentence", () => {
  const start = (agents: typeof DEFAULT_AGENTS) => teamAtWork(agents).split(". ")[0];

  it("names the number that is really there", () => {
    expect(start(DEFAULT_AGENTS)).toBe("Eleven AI agents read the news, argue for and against, and lock in a probability");
    expect(start(setCount(DEFAULT_AGENTS, "judge", 9))).toMatch(/^15 AI agents/);
  });

  it("does not speak of an argument that nobody has", () => {
    expect(start(setCount(DEFAULT_AGENTS, "bear", 0))).toBe("Ten AI agents read the news and lock in a probability");
    expect(start([{ role: "judge", model: "fake:one" }])).toBe("One AI agent reads the news and locks in a probability");
  });
});
