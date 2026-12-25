import { render, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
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
const FIVE = [1, 2, 3, 4, 5].map((n) => wrongCall(n, n < 3 ? `Idea ${n}` : null));

it("counts how often a cause was named, with links to the forecasts", async () => {
  open(inCommon(causes(FIVE.slice(0, 4), { wrong_calls: 6, is_enough: true })));
  expect(await screen.findByText("Named in 4 of 6 wrong calls")).toBeVisible();
  expect(screen.queryByText(/Too few to see a pattern/)).toBeNull();
  await user.click(screen.getByText("The 4 forecasts"));
  expect(screen.getAllByRole("link", { name: "Example AG, 2027-Q1" })[0]).toHaveAttribute("href", "/reports?event=7");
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

it("says what each one costs before the switch goes on", async () => {
  const api = open(inCommon(causes([])), { ...OFF, model: "openrouter:v/a" }, { [SET]: OFF });
  expect(await screen.findByText("It is off.")).toBeVisible();
  expect(await screen.findByText("Each one usually costs about $0.24, and at most $0.99.")).toBeVisible();
  api.set(SWITCH, { is_on: true, model: "openrouter:v/a", since: "2027-01-05T10:00:00Z", problem: "The monthly budget is used up" });
  await user.click(screen.getByRole("button", { name: "Switch on" }));
  expect(api.sent(SET)).toEqual([{ is_on: true, model: "openrouter:v/a" }]);
  expect(await screen.findByText("It is on.")).toBeVisible();
  expect(screen.getByText(/looks back on results that were recorded after 5 Jan 2027/)).toBeVisible();
  expect(screen.getByText(/One has to wait. The monthly budget is used up/)).toBeVisible();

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
  expect(screen.getByText("It is off.")).toBeVisible();
});

it("is not there with a service that knows nothing of it", async () => {
  const api = serve({});
  render(<InLab ready />);
  await waitFor(() => {
    expect(api.sent(COMMON)).toHaveLength(1);
  });
  expect(screen.queryByRole("region")).toBeNull();
});
