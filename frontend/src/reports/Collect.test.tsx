import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { source, US } from "../test/reports";
import { user } from "../test/page";
import { later, serve } from "../test/server";
import { CollectNow, sourcesFor } from "./Collect";

const COLLECT = `POST /companies/${US.id}/collect`;

it("says once how to switch on several sources", () => {
  const off = [source({ name: "finnhub-earnings" }), source(), source({ name: "edgar", problem: "Set EDGAR_CONTACT" })];
  expect(sourcesFor(off, "US").why).toBe(
    "No source is switched on. Earnings dates from Finnhub and news from Finnhub: Set FINNHUB_API_KEY to use this source. Filings from SEC EDGAR: Set EDGAR_CONTACT.",
  );
  expect(sourcesFor([], "US").why).toBe("No source is switched on.");
});

it("knows that a source may not cover a country", () => {
  const on = [source({ usable: true, problem: null })];
  expect(sourcesFor(on, "US")).toEqual({ usable: on, why: null });
  expect(sourcesFor(on, "DE").why).toBe("No source that is switched on covers companies from Germany.");
});

it("collects once, and says what each source found", async () => {
  const slow = later();
  const api = serve({ [COLLECT]: slow.answer });
  const done = vi.fn();
  render(<CollectNow company={US} onDone={done} />);
  const button = screen.getByRole("button", { name: "Collect now for Sample Inc" });
  // Two presses before the page has drawn the first one
  act(() => {
    button.click();
    button.click();
  });
  expect(await screen.findByRole("status")).toHaveTextContent("This can take some minutes.");
  slow.give([
    { source: "finnhub-news", new: 3, error: null },
    { source: "edgar", new: 0, error: null },
    { source: "finnhub-earnings", new: 0, error: "It answered with 503" },
  ]);
  expect(await screen.findByText("News from Finnhub: 3 new.")).toBeVisible();
  expect(screen.getByText("Filings from SEC EDGAR: nothing new.")).toBeVisible();
  expect(screen.getByText("Earnings dates from Finnhub failed: It answered with 503.")).toBeVisible();
  expect(api.sent(COLLECT)).toHaveLength(1);
  expect(done).toHaveBeenCalledOnce();
});

it("waits as long as the first collection of a company can take", async () => {
  const patience = vi.spyOn(AbortSignal, "timeout");
  serve({ [COLLECT]: [] });
  render(<CollectNow company={US} onDone={() => undefined} />);
  await user.click(screen.getByRole("button"));
  // As long as the web server in front of the API waits, see nginx.conf.
  expect(patience).toHaveBeenCalledWith(600_000);
  patience.mockRestore();
});

it("does not ask for a repeat after a lost answer", async () => {
  serve({
    [COLLECT]: () => {
      throw new TypeError("Failed to fetch");
    },
  });
  render(<CollectNow company={US} onDone={() => undefined} />);
  await user.click(screen.getByRole("button"));
  expect(await screen.findByText(/may still be going on/)).toBeVisible();
});
