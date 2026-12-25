import { render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { InCommon, LookBackSwitch } from "../api/types";
import { OFF, causes, cost, inCommon, wrongCall } from "../test/lookBacks";
import { user } from "../test/page";
import { refuse, serve } from "../test/server";
import { InLab } from "./InLab";

const COMMON = "GET /looking-back/in-common";
const SWITCH = "GET /looking-back/switch";
const SET = "PUT /looking-back/switch";

function open(found: InCommon, saved: LookBackSwitch = OFF, answers: Parameters<typeof serve>[0] = {}) {
  const api = serve({
    [COMMON]: found,
    [SWITCH]: saved,
    "GET /looking-back/switch/cost": cost(),
    ...answers,
  });
  render(<InLab ready />);
  return api;
}
/** The card of the switch says in one word where it stands. */
const pill = async (word: string) => {
  const card = within(await screen.findByRole("region", { name: "Look back by itself" }));
  return card.findByText(word, { selector: "[role=status] span" });
};
const MODEL = "openrouter:v/a";
const ON: LookBackSwitch = { is_on: true, model: MODEL, since: "2027-01-05T10:00:00Z",
  at_most_usd: "0.99",
  problem: null,
};

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

const FIVE = [1, 2, 3, 4, 5].map((n) => wrongCall(n, n < 3 ? `Idea ${n}` : null));

it("counts how often a cause was named, with links to the forecasts", async () => {
  open(inCommon(causes(FIVE.slice(0, 4), { wrong_calls: 6, is_enough: true })));
  expect(await screen.findByText("Named in 4 of 6 wrong calls")).toBeVisible();
  expect(screen.queryByText(/Too few to see a pattern/)).toBeNull();
  await user.click(screen.getByText("The 4 forecasts"));
  expect(screen.getAllByRole("link", { name: "Example AG, 2027-Q1" })[0]).toHaveAttribute("href", "/reports?event=7&version=12%3A1");
});

it("says that a few wrong calls show no pattern", async () => {
  open(inCommon(causes(FIVE.slice(0, 2))));
  expect(await screen.findByText(/Too few to see a pattern/)).toBeVisible();
  expect(screen.getByText(/2 wrong calls have been looked back on, and it takes at least 5/)).toBeVisible();
});

it("only sorts the ideas by what the owner decides, and takes it back", async () => {
  const api = open(inCommon(causes(FIVE)), OFF, { "PUT /looking-back/ideas/2": {} });
  const cards = () => screen.getAllByRole("article");
  await screen.findByText("Idea 2");
  expect(screen.getByText(/The ideas change nothing by themselves/)).toBeVisible();

  const second = within(cards()[1] as HTMLElement);
  const decided = FIVE.map((call) =>
    call.run_id === 2 && call.idea ? { ...call, idea: { ...call.idea, decision: "worth_testing" as const } } : call,
  );
  api.set(COMMON, inCommon(causes(decided)));
  await user.click(second.getByRole("button", { name: "Worth testing" }));
  const undo = await screen.findByRole("button", { name: "Undo" });
  expect(cards()[0]).toHaveTextContent("Idea 2");
  expect(undo).toHaveFocus();

  await user.click(undo);
  await waitFor(() => {
    expect(api.sent("PUT /looking-back/ideas/2")).toEqual([{ decision: "worth_testing" }, { decision: "undecided" }]);
  });
});

it("keeps tests with fake agents away from the count", async () => {
  open(inCommon(causes([]), causes(FIVE.slice(0, 1))));
  expect(await screen.findByText(/No wrong call has been looked back on yet/)).toBeVisible();
  const tests = screen.getByText("Tests with made-up answers (1 wrong call)");
  expect(screen.getByText("Named in 1 of 1 wrong call")).not.toBeVisible();
  await user.click(tests);
  expect(screen.getByText("Named in 1 of 1 wrong call")).toBeVisible();
});

it("keeps an idea with a decision after its answer was replaced", async () => {
  const first = wrongCall(1, "Old idea");
  const kept = first.idea ? [{ ...first, idea: { ...first.idea, decision: "dropped" as const } }] : [];
  const api = open(inCommon(causes([], { kept })), OFF, { "PUT /looking-back/ideas/1": {} });
  expect(await screen.findByText("Ideas you decided on, from answers that were replaced since")).toBeVisible();
  const card = within(screen.getByRole("article"));
  expect(card.getByText("Dropped")).toBeVisible();
  expect(card.getByRole("link", { name: "Example AG, 2027-Q1" })).toBeVisible();
  const before = api.sent(COMMON).length;
  await user.click(card.getByRole("button", { name: "Undo" }));
  // It does not vanish under the finger, although it is in the list no more.
  await user.click(await card.findByRole("button", { name: "Worth testing" }));
  expect(await card.findByRole("button", { name: "Undo" })).toBeVisible();
  expect(api.sent("PUT /looking-back/ideas/1")).toEqual([{ decision: "undecided" }, { decision: "worth_testing" }]);
  expect(api.sent(COMMON)).toHaveLength(before);
});

it("opens the tests for whoever was sent to them", async () => {
  Element.prototype.scrollIntoView = vi.fn();
  window.history.replaceState(null, "", "/lab#looking-back-tests");
  open(inCommon(causes([]), causes(FIVE.slice(0, 1))));
  expect(await screen.findByText("Named in 1 of 1 wrong call")).toBeVisible();
  expect(screen.getByText(/^Tests with made-up answers/)).toHaveFocus();
});

it("lets the keyboard go on where somebody was sent to", async () => {
  Element.prototype.scrollIntoView = vi.fn();
  window.history.replaceState(null, "", "/lab#looking-back");
  open(inCommon(causes(FIVE)));
  await waitFor(() => {
    expect(screen.getByRole("heading", { name: "What our wrong calls have in common" })).toHaveFocus();
  });
});

it("says why a model cannot do it", async () => {
  const refusal = { text: "No API key is set for Anthropic", code: "no_key" as const, shortage: null, agree_usd: null };
  const api = open(inCommon(causes([])), OFF, {
    "GET /looking-back/switch/cost": cost({ usual_usd: null, at_most_usd: null, refusal }),
  });
  expect(await screen.findByText("Not possible with this model: no API key is set for Anthropic.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Switch on" }));
  expect(api.sent(SET)).toEqual([]);
});

it("waits for room in the monthly budget, and says once there is some", async () => {
  const budget = {
    limit_usd: "20.00",
    spent_usd: "19.60",
    open_runs_usd: "0",
    left_usd: "0.40",
    month_ends_at: "2027-02-01T00:00:00Z",
  };
  const problem = {
    text: "Only for programs",
    code: "budget_too_low" as const,
    shortage: { limit_usd: "20.00", left_usd: "0.40", needed_usd: "0.98000000" },
    agree_usd: null,
  };
  const api = open(inCommon(causes([])), { ...ON, problem }, { "GET /budget": budget, "PUT /budget": budget });
  expect(await pill("Waiting")).toBeVisible();
  expect(
    await screen.findByText(
      "A result is waiting. The monthly budget of $20.00 has $0.40 left, and a look back can cost $0.98. It starts by itself once there is room.",
    ),
  ).toBeVisible();
  await user.click(await screen.findByRole("button", { name: /This month/ }));
  api.set("GET /budget", { ...budget, limit_usd: "30.00", left_usd: "10.40" });
  await user.click(await screen.findByRole("button", { name: "Save" }));
  expect(await screen.findByText(/There is room for it now/)).toBeVisible();
});

it("waits for a new yes if one can cost more than what was agreed to", async () => {
  const problem = { text: "Only for programs", code: null, shortage: null, agree_usd: "1.20" };
  const api = open(inCommon(causes([])), { ...ON, problem }, { [SET]: ON });
  expect(await pill("Waiting")).toBeVisible();
  expect(screen.getByText(/You agreed to at most \$0.99 for each one/)).toBeVisible();
  expect(
    screen.getByText("A result is waiting. A look back can now cost up to $1.20, more than the $0.99 that you agreed to."),
  ).toBeVisible();
  api.set(SWITCH, { ...ON, at_most_usd: "1.20" });
  await user.click(screen.getByRole("button", { name: "Agree to $1.20" }));
  expect(api.sent(SET)).toEqual([{ is_on: true, model: MODEL, at_most_usd: "1.20" }]);
  expect(await pill("On")).toBeVisible();
  expect(screen.getByRole("button", { name: "Switch off" })).toHaveFocus();
});

it("says what each one costs before the switch goes on", async () => {
  const api = open(inCommon(causes([])), { ...OFF, model: "openrouter:v/a" }, { [SET]: OFF });
  expect(await pill("Off")).toBeVisible();
  expect(await screen.findByText("Each one usually costs about $0.24, and at most $0.99.")).toBeVisible();
  api.set(SWITCH, {
    ...ON,
    problem: { text: "The price list did not come in time", code: null, shortage: null, agree_usd: null },
  });
  await user.click(screen.getByRole("button", { name: "Switch on" }));
  expect(api.sent(SET)).toEqual([{ is_on: true, model: "openrouter:v/a", at_most_usd: "0.98100000" }]);
  expect(await pill("Waiting")).toBeVisible();
  expect(screen.getByText(/looks back on results that were recorded after 5 Jan 2027/)).toBeVisible();
  expect(screen.getByText("A result is waiting. The price list did not come in time.")).toBeVisible();

  // Another model only counts once somebody takes it.
  expect(screen.queryByRole("button", { name: "Use this model" })).toBeNull();
  await user.selectOptions(screen.getByLabelText("Which model looks back"), "fake:steady");
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Use this model" })).toHaveAttribute("aria-disabled", "false");
  });
  await user.click(screen.getByRole("button", { name: "Switch off" }));
  expect(api.sent(SET).at(-1)).toEqual({ is_on: false, model: "openrouter:v/a" });
});

it("tells why the switch stayed off", async () => {
  open(inCommon(causes([])), OFF, { [SET]: refuse(409, "Set a monthly budget first") });
  await screen.findByText(/Free, because a test model/);
  await user.click(screen.getByRole("button", { name: "Switch on" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Set a monthly budget first.");
  expect(await pill("Off")).toBeVisible();
});

it("is not there with a service that knows nothing of it", async () => {
  const api = serve({});
  render(<InLab ready />);
  await waitFor(() => {
    expect(api.sent(COMMON)).toHaveLength(1);
  });
  expect(screen.queryByRole("region")).toBeNull();
});
