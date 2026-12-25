import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it } from "vitest";
import { LabPage } from "../lab/LabPage";
import { PricesPage } from "../prices/PricesPage";
import { ReportsPage } from "../reports/ReportsPage";
import { version } from "../test/labSamples";
import { OFF, causes, cost, inCommon, lookBack, lookBacks } from "../test/lookBacks";
import { OVER, PRICES_ON, priceListed, priceResult, priceRun } from "../test/prices";
import { OUT, WRONG, epsResult, listed, scored, scoredRun } from "../test/reports";
import { EVENT } from "../test/samples";
import { serve } from "../test/server";
import { voices } from "../test/voices";

const EXPLAINED = lookBack();
const COMMON = {
  "GET /looking-back/in-common": inCommon(causes([])),
  "GET /looking-back/switch": OFF,
  "GET /looking-back/switch/cost": cost(),
};
const section = async () => within(await screen.findByRole("region", { name: "Looking back" }));

const ORDER = ["What happened", "Looking back", "Arguments", "What changed since last quarter"];
/** Each of these parts, as they follow each other. One that came twice would be here twice. */
const order = () =>
  screen.getAllByRole("region").flatMap((part) => ORDER.filter((name) => part.ariaLabel === name));

beforeEach(() => {
  window.history.replaceState(null, "", "/");
});

it("stands on the page of a report below its result", async () => {
  window.history.replaceState(null, "", `/reports?event=${EVENT.id}`);
  serve({
    [`GET /events/${EVENT.id}`]: OUT,
    [`GET /events/${EVENT.id}/runs`]: [listed()],
    [`GET /events/${EVENT.id}/results`]: [epsResult()],
    [`GET /events/${EVENT.id}/who-says-what`]: [voices({ question: "eps_beat" })],
    "GET /runs/3": scoredRun(WRONG),
    "GET /sources": [],
    [`GET /looking-back/subjects/${EVENT.id}`]: [lookBacks({ newest: EXPLAINED })],
  });
  render(<ReportsPage />);
  expect(await (await section()).findByText("It could not be known at the lock")).toBeVisible();
  expect(order()).toEqual(ORDER);
});

it("stands on the page of a share price below its result", async () => {
  window.history.replaceState(null, "", `/prices?question=${OVER.id}`);
  const question = { ...OVER, state: "result_recorded" as const };
  const run = priceRun({ question });
  serve({
    "GET /sources": [PRICES_ON],
    [`GET /price-questions/${OVER.id}`]: question,
    [`GET /price-questions/${OVER.id}/runs`]: [priceListed()],
    [`GET /price-questions/${OVER.id}/results`]: [priceResult()],
    [`GET /price-questions/${OVER.id}/who-says-what`]: voices(),
    "GET /runs/3": { ...run, forecasts: run.forecasts.map((one) => ({ ...one, scoring: scored("wrong") })) },
    [`GET /looking-back/subjects/${OVER.id}`]: [lookBacks({ question: "closes_above", newest: EXPLAINED })],
  });
  render(<PricesPage />);
  expect(await (await section()).findByText("It could not be known at the lock")).toBeVisible();
  expect(order()).toEqual(ORDER);
});

it("stands in the Lab, also before there is any score", async () => {
  window.history.replaceState(null, "", "/lab?question=eps_beat");
  serve({ ...COMMON, "GET /lab/scoreboard": { question: "eps_beat", versions: [version(1, "Team", { events: 0 })] } });
  render(<LabPage />);
  expect(await screen.findByRole("heading", { name: "What our wrong calls have in common" })).toBeVisible();
  expect(await screen.findByRole("heading", { name: "Look back by itself" })).toBeVisible();
});
