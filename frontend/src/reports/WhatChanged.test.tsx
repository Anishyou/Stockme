import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import type { Run, RunAgent } from "../api/types";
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
  const [first, second] = within(outlook).getAllByRole("link");
  expect(first).toHaveAttribute("href", "https://example.com/q3-statement");
  expect(second).toHaveAttribute("href", "https://example.com/q4-statement");
  expect(outlook).toHaveTextContent("Statement of the third quarter, 29 Oct 2026");
  expect(section()).toHaveTextContent("Words that the other passage does not have are underlined.");
});

it("says that something is no longer mentioned as what the agent says, and names the report", () => {
  render(<WhatChanged run={withAgent({ claims: CHANGES.slice(1) })} />);
  const gone = within(section()).getByRole("article");
  expect(gone).toHaveTextContent("Not mentioned any more, says the agent.Statement of the fourth quarter, 28 Jan 2027");
  // What a document says is text.
  expect(gone).toHaveTextContent("<b>We will</b> buy back shares by June.");
  expect(gone.querySelector("mark")).toBeNull();
  expect(gone).toHaveTextContent("Better or worse is unclear");
});

it("says why there is nothing", () => {
  const { rerender } = render(<WhatChanged run={withAgent(null)} />);
  expect(section()).toHaveTextContent("This team had no agent that compares the company's reports.");
  rerender(<WhatChanged run={withAgent({ claims: [], reason: "Only one report is stored" })} />);
  expect(section()).toHaveTextContent("Nothing was compared. Only one report is stored.");
  rerender(<WhatChanged run={withAgent({ claims: [], claims_dropped: 2 })} />);
  expect(section()).toHaveTextContent(
    "The agent compared Statement of the fourth quarter with Statement of the third quarter and named no change that can be shown.",
  );
  expect(section()).toHaveTextContent("2 changes left out, because the reports do not bear them out word for word.");
});

it("shows a long list in part", async () => {
  const claims = Array.from({ length: 7 }, () => CHANGES).flat().slice(0, 7);
  render(<WhatChanged run={withAgent({ claims })} />);
  expect(within(section()).getAllByRole("article")).toHaveLength(5);
  await userEvent.click(screen.getByRole("button", { name: "Show all 7 changes" }));
  expect(within(section()).getAllByRole("article")).toHaveLength(7);
});
