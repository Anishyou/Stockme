import { expect, it } from "vitest";
import { OUT, listed, reportRun } from "../test/reports";
import { EVENT } from "../test/samples";
import { serve } from "../test/server";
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

it("tells two prompts of one lineup apart", async () => {
  const runs = [
    listed({ id: 4, version: "1:2", prompt_version: "2", locked_at: "2020-04-02T10:00:00Z" }),
    listed(),
  ];
  serve({ ...base, [RUNS]: runs, "GET /runs/3": reportRun(), "GET /runs/4": reportRun({ id: 4 }) });
  const { versions } = await loadReport(EVENT.id);
  expect(versions.map((version) => version.label)).toEqual([
    "Lineup 1 with prompts 1",
    "Lineup 1 with prompts 2",
  ]);
  expect(labelOf(listed(), [listed()])).toBe("Lineup 1");
});

it("never hands on the salt", async () => {
  serve({ ...base, [RUNS]: [listed()], "GET /runs/3": reportRun() });
  const report = await loadReport(EVENT.id);
  expect(JSON.stringify(report)).not.toMatch(/"salt"|do-not-show-this|"statement"/);
  expect(report.versions[0]?.counting.beats_index?.forecast.index_name).toBe("DAX");
});
