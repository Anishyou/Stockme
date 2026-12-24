import { act, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { Market } from "../api/types";
import { showWhen } from "../lib/dates";
import { user } from "../test/page";
import { PRICE, lockedRun, sampleRun } from "../test/samples";
import { preferReducedMotion } from "../test/setup";
import { serve } from "../test/server";
import { RunPage } from "./RunPage";

/** The price of the outside market: only after the lock, and honest about its gaps. */

const openRun = (run: object) => {
  window.history.replaceState(null, "", "/?run=3");
  const api = serve({ "GET /runs/3": run });
  render(<RunPage />);
  return api;
};
const result = () => screen.findByRole("region", { name: "Result" });

it("shows the market's probability beside ours, with its source and time", async () => {
  openRun(lockedRun(PRICE));
  const box = within(await result());
  expect(box.getByText("69%")).toBeVisible();
  expect(box.getByText("62%")).toBeVisible();
  const when = showWhen(PRICE.fetched_at ?? "");
  expect(box.getByText(`says Polymarket, an outside market, ${when}.`)).toBeVisible();
  expect(box.getByRole("link", { name: PRICE.question ?? "" })).toHaveAttribute("href", PRICE.url);
  expect(box.queryByText(/Little is traded/)).toBeNull();
});

it("says that a price with little trading means little", async () => {
  openRun(lockedRun({ ...PRICE, thin: true }));
  expect(within(await result()).getByText(/Little is traded/)).toBeVisible();
});

it("has no market price for the question about the index", async () => {
  openRun(lockedRun(PRICE));
  await result();
  await user.click(screen.getByRole("button", { name: "Beats the DAX" }));
  expect(await result()).toHaveTextContent("55%");
  expect(await result()).not.toHaveTextContent("Polymarket");
});

it.each<[Market["status"], RegExp]>([
  ["no_market", /had no market/],
  ["other_question", /asked a different question/],
  ["closed", /already closed/],
  ["no_trades", /Nobody had traded/],
  ["failed", /could not be fetched/],
])("says in one sentence why there is no price: %s", async (status, words) => {
  openRun(lockedRun({ status }));
  expect(within(await result()).getByRole("status")).toHaveTextContent(words);
});

it.each<Market["status"]>(["not_covered", "not_asked"])("says nothing if nobody asked: %s", async (status) => {
  openRun(lockedRun({ status }));
  expect(await result()).toHaveTextContent("69%");
  expect(await result()).not.toHaveTextContent("Polymarket");
});

it("keeps the price back until the lock scene is over", async () => {
  preferReducedMotion(false);
  const api = openRun(sampleRun());
  await screen.findAllByRole("button", { name: "Cancel the run" });
  api.set("GET /runs/3", lockedRun(PRICE));
  await screen.findByText("All answers are in", {}, { timeout: 3000 });
  expect(document.body).not.toHaveTextContent("Polymarket");
  expect(document.body).not.toHaveTextContent("62%");
  expect(await screen.findByText("62%", {}, { timeout: 8000 })).toBeVisible();
}, 15_000);

it("waits for a price that comes after the run is done", async () => {
  const api = openRun(lockedRun({ status: "fetching" }));
  expect(within(await result()).getByText(/Looking up what Polymarket/)).toBeVisible();
  api.set("GET /runs/3", lockedRun(PRICE));
  expect(await screen.findByText("62%", {}, { timeout: 3000 })).toBeVisible();
});

it("stops waiting at some point, and says so", async () => {
  vi.useFakeTimers();
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  const api = openRun(lockedRun({ status: "fetching" }));
  await pass(50_000);
  expect(screen.getByText(/Looking up what Polymarket/)).toBeVisible();
  await pass(12_000);
  expect(screen.getByText(/has not arrived. Reload/)).toBeVisible();
  const asked = api.sent("GET /runs/3").length;
  await pass(60_000);
  expect(api.sent("GET /runs/3")).toHaveLength(asked);
});

it("does not speak of a lost connection when only the price is missing", async () => {
  const api = openRun(lockedRun({ status: "fetching" }));
  await result();
  const asked = api.sent("GET /runs/3").length;
  api.set("GET /runs/3", new Response("", { status: 502 }));
  await vi.waitFor(() => {
    expect(api.sent("GET /runs/3").length).toBeGreaterThan(asked + 1);
  }, 5000);
  expect(screen.queryByText(/Connection lost/)).toBeNull();
  api.set("GET /runs/3", lockedRun(PRICE));
  expect(await screen.findByText("62%", {}, { timeout: 6000 })).toBeVisible();
}, 15_000);
