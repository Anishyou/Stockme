import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi, type MockInstance } from "vitest";
import { serve } from "../test/server";
import { InvestPage } from "./InvestPage";

const user = userEvent.setup();
const part = (name: RegExp) => within(screen.getByRole("region", { name }));
const amount = () => screen.getByLabelText("Play money, in euros");
const type = (value: string) => fireEvent.change(amount(), { target: { value } });
const rows = () =>
  within(screen.getByRole("table", { name: /Sample positions/ }))
    .getAllByRole("row")
    .map((row) => row.textContent);
const press = (name: RegExp) => user.click(screen.getByRole("button", { name }));

/** Right after an answer, "Take it back" takes no press yet. */
const settle = () => act(() => new Promise((done) => setTimeout(done, 1050)));

/** Whatever would leave the page or stay after it */
let asked: Pick<MockInstance, "mock">[];

beforeEach(() => {
  serve({});
  asked = [
    vi.spyOn(globalThis, "fetch"),
    vi.spyOn(XMLHttpRequest.prototype, "open"),
    vi.spyOn(Storage.prototype, "setItem"),
    vi.spyOn(window.history, "pushState"),
    vi.spyOn(window.history, "replaceState"),
  ];
  render(<InvestPage />);
});

/** Everything that can be changed or pressed, once */
async function useAll() {
  type("33333");
  await user.click(screen.getByLabelText(/Short term/));
  await user.click(screen.getByLabelText(/^5%/));
  await press(/^Yes, sell/);
  await press(/^No, do not buy/);
}

it("says all the time and beside all figures that they are samples", async () => {
  const check = () => {
    expect(screen.getByRole("note")).toHaveTextContent("Preview. Play money, invented companies.");
    for (const name of [/^Set up/, /^The plan/, /later/, /order/, /^Positions/]) {
      expect(part(name).getByText("Sample, play money")).toBeVisible();
    }
    expect(screen.getByText(/Not investment advice, and no promise of a return/)).toBeVisible();
  };
  check();
  await useAll();
  check();
});

it("has invented companies only", async () => {
  const check = () => {
    const shown = [
      ...part(/^The plan/).getAllByRole("heading", { level: 3 }),
      ...part(/order/).getAllByRole("heading", { level: 3 }),
    ].map(({ textContent }) => textContent);
    expect(shown.length).toBeGreaterThan(6);
    for (const name of shown) expect(name).toMatch(/^((Sell all of|Buy) )?Sample \w+$|^Stays in cash$/);
  };
  check();
  await useAll();
  check();
});

it("asks nobody and stores nothing, whatever is pressed", async () => {
  await useAll();
  await settle();
  await press(/^Take it back: sell/);
  expect(asked.map((spy) => spy.mock.calls.length)).toEqual([0, 0, 0, 0, 0]);
});

it("forgets everything when it is loaded again", async () => {
  await useAll();
  document.body.innerHTML = "";
  render(<InvestPage />);
  expect(amount()).toHaveValue("10000");
  expect(screen.getByLabelText(/Long term/)).toBeChecked();
  expect(screen.getByRole("heading", { name: "2 orders wait" })).toBeVisible();
});

it("plans with what was set up", async () => {
  expect(screen.getByRole("heading", { name: /^The plan/ })).toHaveTextContent(
    "The plan: five companies, €2,500 in cash",
  );
  expect(part(/^The plan/).getByText("€2,200")).toBeVisible();
  type("20000");
  expect(part(/^The plan/).getByText("€4,400")).toBeVisible();
  await user.click(screen.getByLabelText(/^5%/));
  expect(screen.getByRole("heading", { name: /^The plan/ })).toHaveTextContent("€10,000 in cash");
  await user.click(screen.getByLabelText(/Short term/));
  expect(part(/^The plan/).getByText("Sample Retail")).toBeVisible();
  expect(screen.getByRole("heading", { name: /^60 trading days later/ })).toBeVisible();
});

it("keeps the last good amount and says why another one is not taken", () => {
  for (const [typed, problem] of [
    ["0", "at least €1,000"],
    ["-5000", "at least €1,000"],
    ["99999999999999999999", "ends at €1,000,000"],
    ["abc", "Write only the number"],
    ["12,000", "write 12000"],
    ["", "Type an amount"],
  ] as const) {
    type(typed);
    expect(amount()).toHaveAttribute("aria-invalid", "true");
    expect(amount()).toHaveAccessibleDescription(expect.stringContaining(problem) as string);
    expect(amount()).toHaveAccessibleDescription(
      expect.stringContaining("The sample stays at €10,000.") as string,
    );
    expect(part(/^The plan/).getByText("€2,200")).toBeVisible();
  }
  type("12000");
  expect(amount()).toHaveAttribute("aria-invalid", "false");
  expect(part(/^The plan/).getByText("€2,640")).toBeVisible();
});

it("shows the forecast behind each company, and that the middle answer counts", async () => {
  const plan = part(/^The plan/);
  await user.click(plan.getByText(/sample forecast for Sample Software/));
  expect(plan.getByText(/said 58%, 64%, 69%, 70% and 72%/)).toBeVisible();
  expect(plan.getByText("69%")).toBeVisible();
});

it("tells the same result in its words and in its tables, good or bad", async () => {
  const went = part(/later/);
  const text = () => screen.getByRole("region", { name: /later/ }).textContent;
  const last = () => {
    const table = screen.getByRole("table", { name: /value of the play money/, hidden: true });
    return within(table).getAllByRole("row", { hidden: true }).at(-1)?.textContent;
  };
  expect(went.getByRole("heading")).toHaveTextContent(
    "One year later: €302 up, €338 behind an index fund",
  );
  expect(text()).toContain("yes to every purchase and sale so far");
  expect(text()).toContain("−€998, −9.6%Week 11 to 22");
  expect(text()).toContain("Index fund at worst: −7.8%");
  expect(text()).toContain("€9,370€370 above your limit");
  expect(text()).toContain("−€338Not good enough");
  expect(last()).toBe("Week 52€10,302+3.0%€10,640+6.4%−€338");
  expect(rows()).toContainEqual(expect.stringMatching(/^Sample Motors.*€900€738−€162−18\.0%$/));
  expect(rows()).toContainEqual(expect.stringMatching(/^Sample Software.*€2,200€2,574\+€374\+17\.0%$/));
  expect(rows()).toContainEqual(expect.stringMatching(/^Together.*€10,302\+€302\+3\.0%$/));

  await user.click(screen.getByLabelText(/Short term/));
  expect(went.getByRole("heading")).toHaveTextContent("€192 up, €72 ahead of an index fund");
  expect(text()).toContain("+€72One good sample proves nothing");
});

it("draws the lines, the limit and the losses where they belong", () => {
  const slider = screen.getByRole("slider");
  const paths = [...slider.querySelectorAll("path")].slice(-3).map((p) => p.getAttribute("d") ?? "");
  const end = (d?: string) => Number(d?.split(" ").at(-1));
  const [limit, index, agents] = paths;
  // Higher on the page is a smaller number. The index fund ends above the agents.
  expect(end(index)).toBeLessThan(end(agents));
  expect(Number(/ ([\d.]+)H/.exec(limit ?? "")?.[1])).toBeGreaterThan(end(agents));
  const bar = (name: string) =>
    screen.getByRole("row", { name: new RegExp(`^${name}`) }).querySelector<HTMLElement>("[style]");
  expect(bar("Sample Motors")?.style.right).toBe("50%");
  expect(bar("Sample Software")?.style.left).toBe("50%");
});

it("changes only the sample on a yes, and can take it back", async () => {
  const before = rows();
  expect(before.some((row) => row.includes("Sample Energy"))).toBe(false);
  await press(/^Yes, sell all of Sample Motors/);
  await press(/^Yes, buy Sample Energy/);
  expect(screen.getByRole("heading", { name: "No order waits" })).toBeVisible();
  expect(screen.getAllByText(/Nothing was ordered\./)).toHaveLength(2);
  const after = rows();
  expect(after.findIndex((row) => row.includes("Sample Motors"))).toBeGreaterThan(
    after.findIndex((row) => row.startsWith("Sold")),
  );
  expect(after.some((row) => row.includes("Sample Energy"))).toBe(true);
  const total = (all: string[]) => all.find((row) => row.startsWith("Together"));
  expect(total(after)).toBe(total(before));
  await settle();
  await press(/^Take it back: sell/);
  await press(/^Take it back: buy/);
  expect(rows()).toEqual(before);
});

it("changes nothing on a no, and keeps the focus in place", async () => {
  const before = rows();
  await press(/^No, do not sell/);
  expect(screen.getByText("You said no. Nothing changes.")).toBeVisible();
  expect(rows()).toEqual(before);
  expect(screen.getByRole("button", { name: /^Take it back: sell/ })).toHaveFocus();
  expect(screen.getByRole("heading", { name: "1 order waits" })).toBeVisible();
});

it("asks again when the plan changes", async () => {
  await press(/^Yes, sell/);
  type("20000");
  expect(screen.getByRole("heading", { name: "2 orders wait" })).toBeVisible();
});

it("reads out any moment of the chart by keyboard and has all of them in a table", async () => {
  const chart = screen.getByRole("slider", { name: /Value over time/ });
  const said = () => chart.getAttribute("aria-valuetext");
  expect(said()).toMatch(/^Week 52: the agents €10,\d{3}, \+/);
  chart.focus();
  await user.keyboard("{ArrowLeft}");
  expect(said()).toMatch(/^Week 51:/);
  await user.keyboard("{Home}{ArrowLeft}");
  expect(said()).toBe("Week 0: the agents €10,000, 0.0%. Index fund €10,000, 0.0%");
  await user.keyboard("{PageUp}{ArrowRight}");
  expect(said()).toMatch(/^Week 11:/);
  await user.tab();
  expect(said()).toMatch(/^Week 52:/);
  const table = screen.getByRole("table", { name: /value of the play money/, hidden: true });
  expect(within(table).getAllByRole("row", { hidden: true })).toHaveLength(54);
});

it("shows the four conditions before real money", () => {
  const gate = part(/^Before any real money/);
  expect(gate.getAllByRole("listitem")).toHaveLength(4);
  expect(gate.getByText(/At least 200 scored events, all forecast live/)).toBeVisible();
  expect(gate.getByText(/95% interval that excludes zero improvement/)).toBeVisible();
  expect(gate.getByText(/is ahead of a matching mix .* after fees, spreads and tax/)).toBeVisible();
  expect(gate.getByText(/every order approved by you/)).toBeVisible();
});

it("is in the header, marked as a preview", () => {
  const link = screen.getByRole("link", { name: "Invest preview" });
  expect(link).toHaveAttribute("href", "/invest");
  expect(link).toHaveAttribute("aria-current", "page");
});

it.each([
  [/^Yes, buy Sample Energy/, /You said yes\./],
  [/^No, do not buy Sample Energy/, /You said no\./],
])("does not take an answer back with the second click of a double click: %s", async (name, said) => {
  const back = /^Take it back: buy/;
  // Where the first click was, "Take it back" stands by the time of the second one.
  await press(name);
  await press(back);
  expect(screen.getByText(said)).toBeVisible();
  await settle();
  await press(back);
  expect(screen.queryByText(said)).toBeNull();
  // The same the other way round
  await press(/^Yes, buy Sample Energy/);
  expect(screen.queryByText(/You said yes\./)).toBeNull();
});
