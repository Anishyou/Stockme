import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { Run, RunAgent, RunClaim } from "../api/types";
import { CHANGES, lockedRun } from "../test/samples";
import { WhatChanged } from "./WhatChanged";

const withAgent = (change: Partial<RunAgent> | null): Run => {
  const run = lockedRun();
  const agents = run.agents.flatMap((agent) =>
    agent.role === "changes" ? (change ? [{ ...agent, ...change }] : []) : [agent],
  );
  return { ...run, agents };
};
const section = () => screen.getByRole("region", { name: "What changed since last quarter" });

it("shows the old and the new wording, each with its report, and marks what differs", () => {
  render(<WhatChanged run={lockedRun()} />);
  const [outlook] = within(section()).getAllByRole("article");
  if (!outlook) throw new Error("Nothing is shown");
  expect(within(outlook).getByRole("heading", { level: 3 })).toHaveTextContent("It is less sure of its growth.");
  expect(outlook).toHaveTextContent("OutlookRead as worse");
  const [before, now] = within(outlook).getAllByRole("blockquote");
  expect(before).toHaveTextContent("We expect revenue to grow by at least 8% this year.");
  expect(before?.querySelector("mark")).toHaveTextContent("by at least 8%");
  expect(now?.querySelector("mark")).toHaveTextContent("in the high single digits");
  // The boxes say when, and both reports are named once above.
  expect(before?.parentElement).toHaveTextContent("Before · 29 Oct 2026");
  expect(now?.parentElement).toHaveTextContent("Now · 28 Jan 2027");
  const links = within(section()).getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toEqual([
    "https://example.com/q3-statement",
    "https://example.com/q4-statement",
  ]);
  expect(section()).toHaveTextContent("Statement of the third quarter, 29 Oct 2026");
  expect(section()).toHaveTextContent(
    "One agent (Test model) compared the two newest reports. Every quote is copied word for word. Better or worse is the agent's opinion. Underlined words differ between the two quotes.",
  );
});

it("says that something is no longer mentioned as what the agent says, and names the report", () => {
  render(<WhatChanged run={withAgent({ claims: CHANGES.slice(1) })} />);
  const gone = within(section()).getByRole("article");
  expect(gone).toHaveTextContent("Now · 28 Jan 2027No longer in the newest report, says the agent.");
  // What a document says is text.
  expect(gone).toHaveTextContent("<b>We will</b> buy back shares by June.");
  expect(gone.querySelector("mark")).toBeNull();
  expect(section()).not.toHaveTextContent("Underlined");
  expect(section()).toHaveTextContent("1 change, better or worse is unclear");
  expect(gone).toHaveTextContent("Better or worse is unclear");
});

it("says why there is nothing", () => {
  const { rerender } = render(<WhatChanged run={withAgent(null)} />);
  expect(section()).toHaveTextContent("This team had no agent that compares the company's reports.");
  rerender(<WhatChanged run={withAgent({ claims: [], reason: "Only one report is stored" })} />);
  expect(section()).toHaveTextContent("Nothing was compared. Only one report is stored.");
  rerender(<WhatChanged run={withAgent({ claims: [] })} />);
  expect(section()).toHaveTextContent(
    "The agent compared Statement of the third quarter with Statement of the fourth quarter and found no change in what the company says.",
  );
  rerender(<WhatChanged run={withAgent({ claims: [], claims_dropped: 3 })} />);
  expect(section()).toHaveTextContent(
    "and named 3 changes. The reports do not bear any of them out, so none is shown: a quote is too short or not there word for word and number for number, or the other report says the same.",
  );
});

const [SAMPLE] = CHANGES;
const change = (number: number, direction: "better" | "worse" | "unclear"): RunClaim => {
  if (!SAMPLE?.change) throw new Error("The sample has no change");
  const after = { text: `Our goal number ${number} is new.`, document: "D3" };
  return { ...SAMPLE, text: `Change ${number}`, change: { ...SAMPLE.change, direction, after } };
};

it("shows a long list in part, what reads as worse first", async () => {
  const ways = ["unclear", "better", "worse", "better", "worse", "worse", "worse"] as const;
  render(<WhatChanged run={withAgent({ claims: ways.map((way, i) => change(i, way)), claims_dropped: 2 })} />);
  expect(section()).toHaveTextContent("4 read as worse, 2 as better, 1 unclear");
  expect(section()).toHaveTextContent("2 more changes are not shown, because the reports do not bear them out");
  const names = () => within(section()).getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent);
  expect(names()).toEqual(["Change 2", "Change 4", "Change 5", "Change 6", "Change 1"]);
  await userEvent.click(screen.getByRole("button", { name: "Show all 7 changes" }));
  expect(names().slice(5)).toEqual(["Change 3", "Change 0"]);
});

it("shows once what two agents have found", () => {
  const run = withAgent({ claims: [change(1, "worse")] });
  const agents = run.agents.flatMap((agent) =>
    agent.role === "changes"
      ? [agent, { ...agent, position: 90, claims: [{ ...change(1, "worse"), text: "The same." }, change(2, "unclear")] }]
      : [agent],
  );
  render(<WhatChanged run={{ ...run, agents }} />);
  expect(section()).toHaveTextContent("2 agents (Test model) compared");
  expect(section()).toHaveTextContent("1 read as worse, 1 unclear");
  expect(within(section()).getAllByRole("article")).toHaveLength(2);
});
