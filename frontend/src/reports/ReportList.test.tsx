import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it } from "vitest";
import { later, refuse, serve } from "../test/server";
import { user } from "../test/page";
import type { EventState } from "../api/types";
import { AHEAD, OUT, US, source } from "../test/reports";
import { ReportsPage } from "./ReportsPage";

type Answers = Parameters<typeof serve>[0];
const open = (answers: Answers = {}) => {
  const api = serve({
    "GET /events": [],
    "GET /companies": [US],
    "GET /sources": [source()],
    ...answers,
  });
  render(<ReportsPage />);
  return api;
};
const dialog = () => within(screen.getByRole("dialog"));
const type = (label: string | RegExp, value: string) => {
  fireEvent.change(dialog().getByLabelText(label), { target: { value } });
};
const press = (name: string) => user.click(dialog().getByRole("button", { name }));

beforeEach(() => {
  window.history.replaceState(null, "", "/reports");
});

it("parts what is ahead from what is out, and says where each one stands", async () => {
  const at = (id: number, state: EventState, of = OUT) => ({ ...of, id, state, period: `2027-Q${id % 10}` });
  const api = open({
    "GET /events": [
      at(1, "result_missing"),
      at(2, "result_incomplete"),
      at(3, "result_recorded"),
      at(11, "locked", AHEAD),
      at(12, "running", AHEAD),
      at(13, "no_forecast", AHEAD),
    ],
  });
  const rows = (name: string) =>
    within(screen.getByRole("region", { name }))
      .getAllByRole("link")
      .map((row) => /Q\d|[A-Z][a-z ]+$/g[Symbol.match](row.textContent)?.join(" "));
  await screen.findByRole("region", { name: "Ahead" });
  expect(rows("Ahead")).toEqual(["Q1 Forecast locked", "Q2 Agents at work", "Q3 No forecast yet"]);
  // The last one to come out stands first.
  expect(rows("Out")).toEqual(["Q3 Result recorded", "Q2 Half of the result missing", "Q1 Result missing"]);
  const asked = api.sent("GET /events/1/runs").length + api.sent("GET /events/1/results").length;
  expect(asked).toBe(0);
});

it("goes on at the first new row after the whole list is shown", async () => {
  open({ "GET /events": Array.from({ length: 23 }, (_, i) => ({ ...AHEAD, id: i + 1 })) });
  await user.click(await screen.findByRole("button", { name: "Show all 23" }));
  const rows = within(screen.getByRole("region", { name: "Ahead" })).getAllByRole("link");
  expect(rows).toHaveLength(23);
  expect(rows[20]).toHaveFocus();
});

it("shows an empty database how to begin", async () => {
  open({ "GET /companies": [] });
  const first = within(await screen.findByRole("region", { name: "First steps" }));
  expect(first.getByText("docker compose exec api python -m stockme.starter")).toBeVisible();
  expect(first.getByRole("button", { name: "Add a company" })).toBeVisible();
});

it("adds a company once, and leads on to its report", async () => {
  const slow = later();
  const api = open({ "GET /companies": [], "POST /companies": slow.answer });
  await user.click(await screen.findByRole("button", { name: "Add a company" }));
  type("Name", " Sample Inc ");
  type("Ticker", "SMP");
  type("Country", "US");
  await user.dblClick(dialog().getByRole("button", { name: "Add the company" }));
  await press("Saving");
  // Escape does not hide how the saving ends.
  fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
  expect(screen.getByRole("dialog")).toBeVisible();
  api.set("GET /companies", [US]);
  slow.give(US);
  const next = await screen.findByRole("button", { name: "Add its report" });
  expect(next.closest("p")).toHaveFocus();
  expect(api.sent("POST /companies")).toEqual([{ name: "Sample Inc", ticker: "SMP", country: "US" }]);

  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "First steps" })).toBeNull();
  });
  await user.click(next);
  expect(dialog().getByLabelText("Company")).toHaveValue("2");
  expect(dialog().getByLabelText("Currency")).toHaveValue("USD");
});

it("keeps the form open when a company is there already", async () => {
  open({ "POST /companies": refuse(409, "This ticker or ISIN is already registered") });
  await user.click(await screen.findByRole("button", { name: "Add a company" }));
  type("Name", "Sample Inc");
  type("Ticker", "SMP");
  type("Country", "US");
  await press("Add the company");
  expect(await dialog().findByRole("alert")).toHaveTextContent("This ticker or ISIN is already registered.");
  expect(dialog().getByLabelText("Name")).toHaveValue("Sample Inc");
});

async function fillReport() {
  await user.click(await screen.findByRole("button", { name: "Add a report" }));
  type("Company", "2");
  type("Fiscal year", "2099");
  type("Period", "Q2");
  type("Time in", "America/New_York");
  type("Report time", "2099-01-20T16:30");
  type("Basis", "adjusted");
}

it("adds a report with its time on the clocks of New York", async () => {
  const api = open({ "POST /companies/2/events": { ...AHEAD, id: 12, company: US, period: "2099-Q2" } });
  await fillReport();
  type("Estimate of earnings per share", "0,74");
  expect(dialog().getByText("Read as $0.74")).toBeVisible();
  expect(dialog().getByText(/own fiscal quarter/)).toBeVisible();
  await press("Add the report");
  expect(await screen.findByRole("link", { name: "Open the report" })).toHaveAttribute(
    "href",
    "/reports?event=12",
  );
  expect(api.sent("POST /companies/2/events")).toEqual([
    {
      period: "2099-Q2",
      report_at: "2099-01-20T21:30:00.000Z",
      eps_estimate: "0.74",
      eps_basis: "adjusted",
      currency: "USD",
    },
  ]);
});

it("sends no estimate if there is none, so that a source may give it", async () => {
  const api = open({ "POST /companies/2/events": { ...AHEAD, company: US } });
  await fillReport();
  await press("Add the report");
  await screen.findByRole("link", { name: "Open the report" });
  expect(api.sent("POST /companies/2/events")[0]).not.toHaveProperty("eps_estimate");
});

it("says that a time in the past cannot be forecast any more", async () => {
  open();
  await fillReport();
  type("Report time", "2020-01-20T16:30");
  expect(dialog().getByText(/no agent can forecast this report any more/)).toBeVisible();
});

it("says once that no source is switched on", async () => {
  open();
  const text = await screen.findByText(/No source is switched on/);
  expect(text).toHaveTextContent("Until then, nothing is collected.");
  expect(screen.queryByRole("button", { name: /Collect now/ })).toBeNull();
});
