import { describe, expect, it } from "vitest";
import type { ScoredVersion } from "../api/types";
import { TOO_LITTLE, comparison, duel, lineup, version } from "../test/labSamples";
import { madeFrom } from "../test/teams";
import { termsOf } from "./terms";
import { against, nameVersions, needed, obstacle, range, share, short, signed, size } from "./words";

const REPORTS = termsOf({ question: "eps_beat", horizon: "week" });
const SPREAD = "spread over new seasons and not all from one";

it("does not show a tiny difference as none", () => {
  expect(size(-0.0002)).toBe("less than 0.001");
  expect(size(0)).toBe("0.000");
  expect([-0.024, 0.0002, 0, 1e-17].map(against)).toEqual([
    "0.024 lower than",
    "less than 0.001 higher than",
    "the same as",
    "the same as",
  ]);
  expect(signed(-0.0002)).toBe("−0.000");
  expect(signed(0.0104)).toBe("+0.010");
});

it.each([
  [-0.04, -0.008, "0.008 to 0.040 lower"],
  [0.008, 0.04, "0.008 to 0.040 higher"],
  [-0.04, 0.016, "0.040 lower to 0.016 higher"],
  [-0.082, -0.0002, "less than 0.001 to 0.082 lower"],
  [-0.0004, 0.03, "less than 0.001 lower to 0.030 higher"],
  [-0.0004, -0.0001, "less than 0.001 lower"],
  [0, 0.04, "0.000 to 0.040 higher"],
  [0, 0, "no difference at all"],
])("puts the range from %f to %f into words", (low, high, text) => {
  expect(range({ low, high })).toBe(text);
});

it.each([
  [1, "About 1 more result is needed to tell, from a new season."],
  [37, `About 37 more results are needed to tell, ${SPREAD}.`],
  [141, `About 150 more results are needed to tell, ${SPREAD}.`],
  [2083, `About 2,100 more results are needed to tell, ${SPREAD}.`],
  [3_167_843, `More than 10,000 further results are needed to tell, ${SPREAD}.`],
])("never promises more precision than %i has", (more, text) => {
  expect(needed(more, REPORTS)).toBe(text);
});

it("rounds shares as people do", () => {
  expect(share(0.575)).toBe("58%");
  expect(share(0.30000000000000004)).toBe("30%");
});

it.each([
  [{ shared_events: 0 }, 40, "The newest two were asked about different estimates."],
  [
    { shared_events: 60, no_interval_because: "Seasons with shared events, counted per country: 2. At least 3 are needed" },
    0,
    "About the newest two: Seasons with shared events, counted per country: 2. At least 3 are needed.",
  ],
  [{}, 1, "Shared events: 9. At least 30 are needed. For 1 event more, they were asked about different estimates."],
])("names the true reason why two cannot be compared", (change, different_estimates, text) => {
  const [one, two] = [version(2, "New"), version(1, "Old")];
  const pair = duel(one, two, { comparison: comparison({ ...TOO_LITTLE, ...change }), different_estimates });
  expect(obstacle(pair, REPORTS)).toContain(text);
});

describe("names", () => {
  const names = (...versions: Parameters<typeof nameVersions>[0]) =>
    [...nameVersions(versions, []).values()].map(({ name }) => name);

  it("stay as they are if they differ", () => {
    expect(names(version(2, "New"), version(1, "Old"))).toEqual(["New", "Old"]);
  });

  it("get what tells them apart, and only that", () => {
    const prompts = { version: "1:2", prompt_version: "2" };
    expect(names(version(2, "Team"), version(1, "Team"))).toEqual([
      "Team (team 2)",
      "Team (team 1)",
    ]);
    expect(names(version(1, "Team", prompts), version(1, "Team"))).toEqual([
      "Team (prompt 2)",
      "Team (prompt 1)",
    ]);
  });

  it("say which team has an instruction, even if nothing else has this name", () => {
    expect(names(version(13, "Team, with an instruction", { made_from: madeFrom() }), version(12, "Team"))).toEqual([
      "Team, with an instruction (team 13 with your instruction)",
      "Team (team 12)",
    ]);
  });

  it("are never cut in a headline, which takes the number of the team instead", () => {
    const brief = (...versions: ScoredVersion[]) => [...nameVersions(versions, []).values()].map((one) => one.brief);
    const long = "One analyst with a debate and five judges on three models";
    expect(brief(version(13, long, { made_from: madeFrom() }), version(12, "Team"), version(9, "Other"))).toEqual([
      "team 13",
      "team 12",
      "Other",
    ]);
    expect(brief(version(4, long))).toEqual(["team 4"]);
  });

  it("are cut after a whole word", () => {
    expect(short("One analyst with a debate and five judges on three models")).toBe("One analyst with a debate and five judges…");
    expect(short("Two words")).toBe("Two words");
  });

  it("are told apart even if only their hidden ends differ", () => {
    const long = "x".repeat(60);
    const [one, two] = names(version(2, `${long}a`), version(1, `${long}b`));
    expect(one).toMatch(/^x{43}… \(team 2\)$/);
    expect(two).toMatch(/\(team 1\)$/);
  });

  it("say what differs, except where a test of an idea gives them a number", () => {
    const real = [
      lineup(1, "anthropic:claude-opus-5-6"),
      lineup(2, "anthropic:claude-haiku-5-5"),
      lineup(3, "anthropic:claude-haiku-5-5"),
    ];
    const all = [version(1, "Team"), version(2, "Team")];
    const named = (...versions: ScoredVersion[]) => [...nameVersions(versions, real).values()];
    expect(named(...all)).toMatchObject([
      { name: "Team (Claude Opus 5.6)", brief: "Team (Claude Opus 5.6)" },
      { name: "Team (Claude Haiku 5.5)", brief: "Team (Claude Haiku 5.5)" },
    ]);
    const test = version(3, "Team", { made_from: madeFrom({ lineup_id: 2 }) });
    expect(named(...all, test).map(({ name }) => name)).toEqual([
      expect.stringMatching(/^Team \(/),
      "Team (team 2)",
      "Team (team 3 with your instruction)",
    ]);
  });

  it("cannot turn the numbers beside them around", () => {
    const [named] = nameVersions([version(1, "\u202eTeam\u2069 one")], []).values();
    expect(named).toMatchObject({ name: "Team one", full: "Team one", option: "Team 1: \u2068Team one\u2069" });
  });

  it("know whose models are not real", () => {
    const known = nameVersions(
      [version(4, "d"), version(3, "c"), version(2, "b"), version(1, "a")],
      [lineup(3, "fake:one"), lineup(2, "fake:one", "openrouter:v/m"), lineup(1, "openrouter:v/m")],
    );
    expect([...known.values()].map(({ madeUp }) => madeUp)).toEqual(["unknown", "all", "some", "none"]);
  });
});
