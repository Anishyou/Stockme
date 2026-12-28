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
  await screen.findByRole("region", { name: "Open" });
  expect(rows("Open")).toEqual(["Q1 Waits for the report", "Q2 Agents at work", "Q3 No forecast yet"]);
  // The last one to come out stands first.
  expect(rows("Past")).toEqual(["Q3 Result recorded", "Q2 Half of the result missing", "Q1 Result missing"]);
  const asked = api.sent("GET /events/1/runs").length + api.sent("GET /events/1/results").length;
  expect(asked).toBe(0);
});

it("goes on at the first new row after the whole list is shown", async () => {
  open({ "GET /events": Array.from({ length: 23 }, (_, i) => ({ ...AHEAD, id: i + 1 })) });
  await user.click(await screen.findByRole("button", { name: "Show all 23" }));
  const rows = within(screen.getByRole("region", { name: "Open" })).getAllByRole("link");
  expect(rows).toHaveLength(23);
  expect(rows[20]).toHaveFocus();
});

it("shows an empty database how to begin", async () => {
  open({ "GET /companies": [] });
  const first = within(await screen.findByRole("region", { name: "First steps" }));
  expect(first.getByRole("button", { name: "Add a company" })).toBeVisible();
  expect(document.body).not.toHaveTextContent(/docker|python|\.env|_KEY/);
  await user.click(first.getByRole("button", { name: "How to add the first 20" }));
  expect(dialog().getByText("docker compose exec api python -m stockme.starter")).toBeVisible();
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
  await user.click(await screen.findByRole("button", { name: "Add an earnings date" }));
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
  await press("Add the date");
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
  await press("Add the date");
  await screen.findByRole("link", { name: "Open the report" });
  expect(api.sent("POST /companies/2/events")[0]).not.toHaveProperty("eps_estimate");
});

it("says that a time in the past cannot be forecast any more", async () => {
  open();
  await fillReport();
  type("Report time", "2020-01-20T16:30");
  expect(dialog().getByText(/no agent can forecast this report any more/)).toBeVisible();
});

it("says once that no source is connected, and shows the steps on request", async () => {
  open();
  const text = await screen.findByText(/No source of news, dates or prices is connected yet/);
  expect(text).toHaveTextContent("Until then, nothing is collected.");
  expect(screen.queryByRole("button", { name: /Collect now/ })).toBeNull();
  expect(document.body).not.toHaveTextContent(/docker|\.env|_KEY/);
  await user.click(screen.getByRole("button", { name: "How to connect it" }));
  expect(screen.getByRole("dialog", { name: "Connect Finnhub" })).toHaveTextContent("FINNHUB_API_KEY=");
});

it("marks forecasts that fake agents made up", async () => {
  open({ "GET /events": [{ ...AHEAD, made_up: true }, { ...AHEAD, id: 8, period: "2027-Q2" }] });
  const [test, real] = await screen.findAllByRole("link", { name: /Waits for the report/ });
  expect(test).toHaveTextContent(/Waits for the report ?Test$/);
  expect(real).toHaveTextContent(/Waits for the report$/);
});

it("says the chance of each forecast, as the list of share prices does", async () => {
  const forecast = { question: "eps_beat", median: "0.690000", made_up: true, call: null };
  open({
    "GET /events": [
      { ...AHEAD, made_up: true, forecast },
      { ...AHEAD, id: 8, forecast: { question: "beats_index", median: "0.310000", made_up: false } },
      { ...OUT, id: 9, forecast },
    ],
  });
  const ahead = within(await screen.findByRole("region", { name: "Open" })).getAllByRole("link");
  expect(ahead[0]).toHaveTextContent(/69% chance ?Test.*Waits for the report$/);
  expect(ahead[1]).toHaveTextContent(/31% chance.*Against the/);
  expect(ahead[1]).not.toHaveTextContent("Test");
  expect(within(screen.getByRole("region", { name: "Past" })).getByRole("link")).toHaveTextContent("We said 69%");
});

it("says of each past forecast whether it was right, as the list of share prices does", async () => {
  const past = (id: number, median: string, call: "right" | "wrong" | "no_call" | null, change = {}) => ({
    ...OUT,
    id,
    state: "result_recorded",
    forecast: { question: "eps_beat", median, made_up: false, call },
    ...change,
  });
  open({
    "GET /events": [
      past(1, "0.690000", "right"),
      past(2, "0.310000", "wrong"),
      past(3, "0.500000", "no_call"),
      past(4, "0.690000", "right", { state: "result_incomplete" }),
      past(5, "0.690000", null),
      past(6, "0.690000", "right", { forecast: { question: "beats_index", median: "0.690000", made_up: false, call: "right" } }),
    ],
  });
  const rows = within(await screen.findByRole("region", { name: "Past" })).getAllByRole("link");
  // The last one to come out stands first.
  const words = ["Right", "Wrong", "Too close to call", "RightHalf of the result missing", "Result recorded", "Result recorded"].reverse();
  for (const [i, word] of words.entries()) expect(rows[i]?.textContent.endsWith(word), word).toBe(true);
});

it("sorts companies as people do, small letters as well", async () => {
  const named = (id: number, name: string) => ({ ...US, id, name, ticker: name.toUpperCase() });
  open({ "GET /companies": [named(1, "SAP"), named(2, "Bayer"), named(3, "adidas")] });
  await user.click(await screen.findByRole("button", { name: "Add an earnings date" }));
  const options = within(dialog().getByLabelText("Company")).getAllByRole("option");
  expect(options.map((option) => option.textContent).join()).toMatch(/adidas.*Bayer.*SAP/);
});

it("opens the form for a company that the address names, and only once", async () => {
  window.history.replaceState(null, "", "/reports?add=2");
  open();
  expect(await screen.findByRole("dialog", { name: "Add an earnings date" })).toBeVisible();
  expect(dialog().getByLabelText("Company")).toHaveDisplayValue(new RegExp(US.name));
  expect(window.location.search).toBe("");
});

it("refuses a currency that does not exist, and allows an unusual one", async () => {
  const api = open({
    "POST /companies/2/events": refuse(422, [
      { loc: ["body", "currency"], msg: "Value error, ZZZ is not a currency that this app knows. Such as EUR or USD" },
    ]),
  });
  await user.click(await screen.findByRole("button", { name: "Add an earnings date" }));
  type("Company", "2");
  expect(dialog().queryByText(/usually report in/)).toBeNull();
  type("Currency", "eur");
  expect(dialog().getByLabelText("Currency")).toHaveAccessibleDescription(
    "Companies from the United States usually report in USD. EUR is fine if this one does.",
  );
  type("Currency", "zzz");
  type("Fiscal year", "2027");
  type("Period", "Q1");
  type("Report time", "2099-01-05T16:00");
  type("Basis", "gaap");
  await press("Add the date");
  expect(await dialog().findByRole("alert")).toHaveTextContent(
    "Currency: ZZZ is not a currency that this app knows. Such as EUR or USD.",
  );
  expect(api.sent("POST /companies/2/events")).toHaveLength(1);
});

it.each([
  ["cannot be reached", () => { throw new TypeError("Failed to fetch"); }, "Stockme cannot be reached right now."],
  ["breaks down", refuse(500, "Internal Server Error"), "Something went wrong on the server."],
])("says so when the server %s, and recovers", async (_, broken, text) => {
  const api = open({ "GET /events": broken });
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(text);
  expect(alert).not.toHaveTextContent("Internal");
  api.set("GET /events", [AHEAD]);
  await user.click(within(alert).getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Open" })).toBeVisible();
  expect(screen.queryByText(text)).toBeNull();
});
