import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { IdeaTest } from "../api/types";
import { TOO_LITTLE, comparison } from "../test/labSamples";
import { user } from "../test/page";
import { refuse, serve } from "../test/server";
import { ideaTest, madeFrom } from "../test/teams";
import { Tests, foundBy } from "./Tests";
import { termsOf } from "./terms";

const TOPIC = { question: "eps_beat", horizon: "week", level: "last_close" } as const;
const TERMS = termsOf(TOPIC);
const LIST = "GET /lab/tests";

function open(...tests: IdeaTest[]) {
  const api = serve({ [LIST]: { question: "eps_beat", tests }, "PUT /lab/tests/13": {} });
  render(<Tests topic={TOPIC} terms={TERMS} />);
  return api;
}
const one = async (team = 13) => within(await screen.findByRole("article", { name: new RegExp(`^Team ${team}`) }));

it("says what is tested, how far it is, and what is still needed", async () => {
  open(
    ideaTest({
      waiting: 2,
      made_up: true,
      left_out: [{ events: 1, text: "the two did not read the same documents" }],
      made_from: madeFrom({
        instructions: [
          { agent: "news", text: "Be brief." },
          { agent: "judge", text: "Name the <b>one-off</b> effects." },
        ],
      }),
    }),
  );
  const test = await one();
  expect(test.getByRole("heading", { name: "Team 13 against team 12" })).toBeVisible();
  expect(test.getByText("Name the <b>one-off</b> effects.")).toBeVisible();
  expect(test.getByText("Be brief.")).toBeVisible();
  expect(test.getByText("Fewer surprises.")).toBeVisible();
  expect(test.getByText("Cannot be told yet")).toBeVisible();
  expect(test.getByText("Test")).toBeVisible();
  expect(test.getByText(/9 events so far that both answered/).closest("p")).toHaveTextContent(
    "It takes at least 21 more to tell whether it helped. 2 more events wait for their result.",
  );
  expect(test.getByText("1 event left out: the two did not read the same documents.")).toBeVisible();
  expect(screen.getByText(/^“Keep” and “Drop” end the test: the app no longer offers to ask both teams/)).toBeVisible();
});

it("keeps, drops and takes it back", async () => {
  const api = open(ideaTest(), ideaTest({ lineup_id: 11 }));
  // The service puts it behind the open one. Here it stays where it was until the next visit.
  api.set(LIST, { question: "eps_beat", tests: [ideaTest({ lineup_id: 11 }), ideaTest({ decision: "drop" })] });
  await user.click((await one()).getByRole("button", { name: "Drop team 13" }));
  const undo = await screen.findByRole("button", { name: "Undo for team 13" });
  expect(undo).toHaveFocus();
  expect(screen.getByText("Dropped")).toBeVisible();
  const names = () => screen.getAllByRole("article").map((test) => test.getAttribute("aria-label"));
  expect(names()).toEqual(["Team 13 against team 12", "Team 11 against team 12"]);
  await user.click(undo);
  expect(api.sent("PUT /lab/tests/13")).toEqual([{ decision: "drop" }, { decision: "open" }]);
});

it("says that dropping a team does not switch it off", async () => {
  const api = open(ideaTest({ starts_by_itself: true }), ideaTest({ lineup_id: 11 }));
  const test = await one();
  expect(test.getByText(/^This team starts by itself\. “Drop” does not switch that off\./)).toBeVisible();
  expect(test.getByRole("link", { name: "Go to By itself" })).toHaveAttribute("href", "/by-itself");
  expect((await one(11)).queryByRole("link", { name: "Go to By itself" })).toBeNull();
  api.set(LIST, { question: "eps_beat", tests: [ideaTest({ starts_by_itself: true, decision: "drop" })] });
  await user.click(test.getByRole("button", { name: "Drop team 13" }));
  expect(await screen.findByText(/^You dropped this team, but it still starts by itself until you switch it off\./)).toBeVisible();
});

it.each([
  [0, 1, "No event yet that both answered. It takes at least 21 more to tell whether it helped. 1 more event waits for its result."],
  [1, 0, "1 event so far that both answered. It takes at least 21 more to tell whether it helped."],
])("counts %i answered and %i waiting", async (shared, waiting, text) => {
  open(ideaTest({ waiting, comparison: comparison({ ...TOO_LITTLE, shared_events: shared }) }));
  expect((await one()).getByText(/that both answered\./).closest("p")).toHaveTextContent(text);
});

it("shows nothing without a test or with an older service", async () => {
  const api = open();
  await expect.poll(() => api.sent(LIST)).toHaveLength(1);
  expect(screen.queryByRole("region")).toBeNull();
  serve({ [LIST]: () => refuse(404, "Not Found") });
  render(<Tests topic={TOPIC} terms={TERMS} />);
  expect(screen.queryByRole("region")).toBeNull();
});

it.each([
  [comparison({ verdict: "first_better", interval: { low: -0.03, high: -0.01 } }), "It helped", /^The new team was closer to what happened: its error is lower by 0.012\..*0.010 to 0.030 lower/],
  [comparison({ verdict: "second_better", mean_difference: 0.02 }), "It did not help", /^The new team was further from what happened: its error is higher by 0.020/],
  [comparison(), "Cannot be told yet", /lower error, by 0.012, but chance can explain that. About 140 more/],
  [comparison({ interval: { low: 0, high: 0 }, mean_difference: 0 }), "Cannot be told yet", /same error each time/],
  [
    comparison({ verdict: "not_enough_data", interval: null, no_interval_because: "All from one season" }),
    "Cannot be told yet",
    /All from one season/,
  ],
])("puts the finding into plain words", (found, word, text) => {
  const said = foundBy(ideaTest({ comparison: found, further_results: { more: 140, note: "" } }), TERMS);
  expect(said.word).toBe(word);
  expect(said.text).toMatch(text);
});
