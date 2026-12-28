import { expect, it } from "vitest";
import type { Lineup, Role } from "../api/types";
import { whatDiffers } from "./teams";

const [OPUS, SONNET, HAIKU] = ["opus-5-6", "sonnet-5-6", "haiku-5-5"].map((name) => `anthropic:claude-${name}`) as [
  string,
  string,
  string,
];

const team = (id: number, ...agents: [Role, string][]): Lineup => ({
  id,
  name: "Team",
  created_at: "2027-01-01T00:00:00Z",
  made_from: null,
  dropped: false,
  agents: agents.map(([role, model], i) => ({ position: i + 1, role, model })),
});
const differ = (...teams: Lineup[]) => [...whatDiffers(teams.map(({ id }) => id), teams)];

it("names the one model that a whole team is on", () => {
  expect(differ(team(1, ["news", HAIKU], ["judge", HAIKU]), team(2, ["news", SONNET], ["judge", SONNET]))).toEqual([
    [1, "Claude Haiku 5.5"],
    [2, "Claude Sonnet 5.6"],
  ]);
});

it("names only the roles whose models differ, the judges first", () => {
  const one = team(1, ["news", HAIKU], ["bull", HAIKU], ["judge", OPUS], ["judge", OPUS]);
  expect(differ(one, team(2, ["news", HAIKU], ["bull", SONNET], ["judge", OPUS], ["judge", OPUS]))).toEqual([
    [1, "bull on Claude Haiku 5.5"],
    [2, "bull on Claude Sonnet 5.6"],
  ]);
  expect(
    differ(one, team(2, ["news", SONNET], ["bull", HAIKU], ["judge", OPUS], ["judge", SONNET])),
  ).toEqual([
    [1, "judges on Claude Opus 5.6"],
    [2, "judges on Claude Opus 5.6 and Claude Sonnet 5.6"],
  ]);
});

it("says more only where less would not do", () => {
  const judges: [Role, string][] = [["judge", OPUS], ["judge", SONNET], ["judge", HAIKU]];
  const first = team(1, ["news", HAIKU], ["bull", HAIKU], ...judges);
  const second = team(2, ["news", HAIKU], ["bull", SONNET], ["judge", OPUS], ["judge", HAIKU], ["judge", SONNET]);
  expect(differ(first, second)).toEqual([
    [1, "judges on Claude Opus 5.6 and 2 more, bull on Claude Haiku 5.5"],
    [2, "judges on Claude Opus 5.6 and 2 more, bull on Claude Sonnet 5.6"],
  ]);
});

it("does not list test models one by one", () => {
  const test = team(1, ["news", "fake:steady"], ["judge", "fake:one"], ["judge", "fake:two"]);
  expect(differ(test, team(2, ["news", HAIKU], ["judge", OPUS], ["judge", SONNET]))).toEqual([
    [1, "test models"],
    [2, "judges on Claude Opus 5.6 and Claude Sonnet 5.6"],
  ]);
});

it("claims nothing about a team that is not known, or that nothing tells apart", () => {
  const one = team(1, ["judge", OPUS]);
  expect(whatDiffers([1, 2], [one]).size).toBe(0);
  expect(differ(one, team(2, ["judge", OPUS]))).toEqual([]);
  expect(differ(one, team(2, ["judge", OPUS]), team(3, ["judge", HAIKU]))).toEqual([[3, "Claude Haiku 5.5"]]);
});
