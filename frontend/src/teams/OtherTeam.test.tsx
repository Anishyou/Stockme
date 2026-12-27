import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { user } from "../test/page";
import { sampleRun } from "../test/samples";
import { refuse, serve } from "../test/server";
import { other } from "../test/teams";
import { OtherTeam, costOf } from "./OtherTeam";

const LIST = "GET /runs/3/other-versions";
const START = "POST /events/7/runs";
const show = () => render(<OtherTeam run={3} kind="earnings" subject={7} />);
const ASK = { name: "Ask team 13 the same" };

it("asks the other team the same, with its cost before the press", async () => {
  const api = serve({ [LIST]: [other()], [START]: sampleRun({ id: 8 }) });
  show();
  expect(await screen.findByText("It usually costs about $0.31, and at most $0.99.")).toBeVisible();
  expect(screen.getByText("Name the <b>one-off</b> effects.")).toBeVisible();
  expect(api.sent(START)).toEqual([]);
  api.set(LIST, [other({ run_id: 8, can_start: false })]);
  await user.click(screen.getByRole("button", ASK));
  const link = await screen.findByRole("link", { name: "See the run of team 13" });
  expect(link).toHaveAttribute("href", "/?event=7&run=8");
  await expect.poll(() => document.activeElement).toBe(link);
  expect(api.sent(START)).toEqual([{ lineup_id: 13, documents_of_run: 3 }]);
  expect(screen.queryByRole("button")).toBeNull();
});

it("says why it cannot be asked", async () => {
  serve({ [LIST]: [other({ can_start: false, reason: "The exchange has opened" })] });
  show();
  expect(await screen.findByText("Not possible now: The exchange has opened.")).toBeVisible();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says why an answer that is there does not count", async () => {
  serve({ [LIST]: [other({ run_id: 8, can_start: false, reason: "The two did not read the same documents" })] });
  show();
  expect(
    await screen.findByText(/asked about this too, but that does not count for the test\. The two did not read/),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "See the run of team 13" })).toBeVisible();
});

it("looks again after a failed start, since the run may be on", async () => {
  const api = serve({ [LIST]: [other()], [START]: () => refuse(409, "Over the monthly budget") });
  show();
  await user.click(await screen.findByRole("button", ASK));
  expect(await screen.findByRole("alert")).toHaveTextContent("Over the monthly budget.");
  await expect.poll(() => api.sent(LIST)).toHaveLength(2);
});

it("shows nothing if there is no test", async () => {
  const api = serve({ [LIST]: [] });
  show();
  await expect.poll(() => api.sent(LIST)).toHaveLength(1);
  expect(screen.queryByRole("region")).toBeNull();
});

it("never promises more than the budget of the run, and says what is free", () => {
  const { estimate } = other();
  expect(costOf({ ...estimate, at_most_usd: "5" })).toBe("It usually costs about $0.31, and at most $2.00.");
  expect(costOf({ ...estimate, estimated_usd: "0", at_most_usd: "0.0000" })).toMatch(/^Free/);
  expect(costOf({ ...estimate, estimated_usd: null })).toBe("");
});
