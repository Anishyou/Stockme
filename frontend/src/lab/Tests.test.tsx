import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { IdeaTest } from "../api/types";
import { comparison } from "../test/labSamples";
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
    "It takes at least 21 more to tell whether it helped. 2 events more wait for the result.",
  );
  expect(test.getByText("1 event left out: the two did not read the same documents.")).toBeVisible();
  expect(screen.getByText(/between two seasons only/)).toBeVisible();
});

it("keeps, drops and takes it back", async () => {
  const api = open(ideaTest());
  api.set(LIST, { question: "eps_beat", tests: [ideaTest({ decision: "drop" })] });
  await user.click((await one()).getByRole("button", { name: "Drop team 13" }));
  const undo = await screen.findByRole("button", { name: "Undo for team 13" });
  expect(undo).toHaveFocus();
  expect(screen.getByText("Dropped")).toBeVisible();
  await user.click(undo);
  expect(api.sent("PUT /lab/tests/13")).toEqual([{ decision: "drop" }, { decision: "open" }]);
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
  [comparison({ verdict: "first_better", interval: { low: -0.03, high: -0.01 } }), "It helped", /lower by 0.012.*0.010 to 0.030 lower/],
  [comparison({ verdict: "second_better", mean_difference: 0.02 }), "It did not help", /higher by 0.020/],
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
