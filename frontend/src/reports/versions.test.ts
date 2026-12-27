import { expect, it } from "vitest";
import { OUT, listed, reportRun } from "../test/reports";
import { EVENT } from "../test/samples";
import { serve } from "../test/server";
import { madeFrom } from "../test/teams";
import { choose, labelOf, loadReport } from "./versions";

const RUNS = `GET /events/${EVENT.id}/runs`;
const base = { [`GET /events/${EVENT.id}`]: OUT, [`GET /events/${EVENT.id}/results`]: [] };
const paid = (run: ReturnType<typeof reportRun>) => ({
  ...run,
  agents: run.agents.map((agent) => ({ ...agent, model: "openrouter:vendor/a" })),
});

it("shows only runs that the API counts, and asks for no other", async () => {
  const api = serve({
    ...base,
    [RUNS]: [
      listed({ id: 5, status: "running", locked_at: null, counts_for: [] }),
      listed({ id: 4 }),
      // Locked earlier by this list, but the API decides and not the page.
      listed({ id: 3, locked_at: "2020-03-01T10:00:00Z", counts_for: [] }),
      listed({ id: 2, status: "failed", locked_at: null, counts_for: [] }),
    ],
    "GET /runs/4": reportRun({ id: 4 }),
  });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map((version) => version.run.id)).toEqual([4]);
  for (const id of [2, 3, 5]) expect(api.sent(`GET /runs/${id}`)).toEqual([]);
});

it("takes the forecast for each question from the run that counts for it", async () => {
  serve({
    ...base,
    [RUNS]: [
      listed({ id: 4, locked_at: "2020-04-02T10:00:00Z", counts_for: ["eps_beat"] }),
      listed({ id: 3, counts_for: ["beats_index"] }),
    ],
    "GET /runs/3": reportRun(),
    "GET /runs/4": reportRun({ id: 4 }),
  });
  const { versions } = await loadReport(EVENT.id);
  expect(versions).toHaveLength(1);
  expect(versions[0]?.counting.beats_index?.run.id).toBe(3);
  expect(versions[0]?.counting.eps_beat?.run.id).toBe(4);
});

it("takes a single judge with an instruction for a team", async () => {
  const judge = (run: ReturnType<typeof reportRun>) => ({ ...run, agents: run.agents.slice(-1) });
  serve({
    ...base,
    [RUNS]: [
      listed({ id: 4, lineup_id: 13, version: "13:1", locked_at: "2020-04-02T10:00:00Z" }),
      listed({ id: 3, lineup_id: 12, version: "12:1", locked_at: "2020-04-01T10:00:00Z" }),
    ],
    "GET /runs/3": judge(reportRun()),
    "GET /runs/4": judge(reportRun({ id: 4, made_from: madeFrom() })),
  });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map(({ alone }) => alone)).toEqual([true, false]);
  expect(choose(versions, null)?.key).toBe("13:1");
});

it("begins with the version that locked first, but not with a test", async () => {
  serve({
    ...base,
    [RUNS]: [
      listed({ id: 5, lineup_id: 7, version: "7:1", locked_at: "2020-04-03T10:00:00Z" }),
      listed({ id: 4, lineup_id: 8, version: "8:1", locked_at: "2020-04-02T10:00:00Z" }),
      listed({ id: 3, lineup_id: 9, version: "9:1" }),
    ],
    "GET /runs/3": reportRun(),
    "GET /runs/4": paid(reportRun({ id: 4 })),
    "GET /runs/5": paid(reportRun({ id: 5 })),
  });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map((version) => version.key)).toEqual(["9:1", "8:1", "7:1"]);
  expect(choose(versions, null)?.key).toBe("8:1");
  expect(choose(versions, "7:1")?.key).toBe("7:1");
  expect(choose(versions, "12345:1")?.key).toBe("8:1");
  expect(choose(versions.slice(0, 1), null)?.key).toBe("9:1");
  expect(choose([], null)).toBeNull();
});

it("begins with the forecast that the list and the comparison call our agents", async () => {
  const day = (n: number) => `2020-04-0${n}T10:00:00Z`;
  const alone = (run: ReturnType<typeof reportRun>) => ({
    ...run,
    agents: run.agents.filter((agent) => agent.role === "judge").slice(0, 1),
  });
  const late = (run: ReturnType<typeof reportRun>) => ({
    ...run,
    forecasts: run.forecasts.map((forecast) => ({ ...forecast, locked_in_time: false })),
  });
  const run = (id: number) => reportRun({ id });
  serve({
    ...base,
    [RUNS]: [1, 2, 3, 4, 5, 6].map((n) =>
      listed({ id: n, lineup_id: n, version: `${n}:1`, locked_at: day(n) }),
    ),
    "GET /runs/1": alone(run(1)),
    "GET /runs/2": run(2),
    "GET /runs/3": late(paid(run(3))),
    "GET /runs/4": alone(paid(run(4))),
    "GET /runs/5": paid(run(5)),
    "GET /runs/6": paid(run(6)),
  });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map((version) => version.alone)).toEqual([true, false, false, true, false, false]);
  const first = (...numbers: number[]) =>
    choose(versions.filter((version) => numbers.includes(version.run.id)), null)?.run.id;
  // As in backend/stockme/lab/who.py: a real team, one real model, and only then the tests.
  expect(first(1, 2, 3, 4, 5, 6)).toBe(5);
  expect(first(1, 2, 3, 4)).toBe(4);
  expect(first(1, 2)).toBe(2);
  expect(first(1)).toBe(1);
  // One that locked late counts for nothing, so a test goes before it.
  expect(first(1, 2, 3)).toBe(2);
  expect(first(3)).toBe(3);
  // Whoever asks for one gets it.
  expect(choose(versions, "4:1")?.run.id).toBe(4);
});

it("tells two prompts of one lineup apart", async () => {
  const runs = [
    listed({ id: 4, version: "1:2", prompt_version: "2", locked_at: "2020-04-02T10:00:00Z" }),
    listed(),
  ];
  serve({ ...base, [RUNS]: runs, "GET /runs/3": reportRun(), "GET /runs/4": reportRun({ id: 4 }) });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map((version) => version.label)).toEqual([
    "Team 1 with prompts 1",
    "Team 1 with prompts 2",
  ]);
  expect(labelOf(listed(), [listed()])).toBe("Team 1");
});

it("never hands on the salt", async () => {
  serve({ ...base, [RUNS]: [listed()], "GET /runs/3": reportRun() });
  const report = await loadReport(EVENT.id);
  expect(JSON.stringify(report)).not.toMatch(/"salt"|do-not-show-this|"statement"/);
  expect(report.versions[0]?.counting.beats_index?.forecast.index_name).toBe("DAX");
});
