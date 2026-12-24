import { render, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ChatAnswer } from "../api/types";
import {
  START,
  addDocument,
  button,
  isBlocked,
  openReady,
  paidAnswer,
  pickEvent,
  settle,
  user,
} from "../test/page";
import { priceQuestion, priceRunning } from "../test/prices";
import { chatAnswer, refuse, serve } from "../test/server";
import { RunPage } from "./RunPage";

/** Only the first run of a lineup counts. Nobody should pay for another one by accident. */

const FIRST: ChatAnswer["counting"] = {
  word: "first",
  text: "This is the run that counts.",
  needs_confirmation: false,
};
const TEXT = "Another run will not be scored, and it usually costs about $0.42.";
const REPEAT: ChatAnswer["counting"] = { word: "already_locked", text: TEXT, needs_confirmation: true };
const YES = "Run it without a score";

const ready = () =>
  waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  });

it("says before the first paid run that it is the one that counts", async () => {
  const api = serve({ "POST /chat": paidAnswer({ counting: FIRST }) });
  await openReady();
  expect((await screen.findAllByText("This is the run that counts."))[0]).toBeVisible();
  await ready();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)[0]).not.toHaveProperty("confirm_unscored");
});

it("starts a paid repeat only after a yes, and says so to the service", async () => {
  const api = serve({ "POST /chat": paidAnswer({ counting: REPEAT }) });
  await openReady();
  expect((await screen.findAllByText(TEXT))[0]).toBeVisible();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);

  await user.click(button(YES));
  expect(screen.queryByRole("button", { name: YES })).toBeNull();
  expect(screen.getAllByText(TEXT)[0]).toBeVisible();
  expect(button("Start the run")).toHaveFocus();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toMatchObject([{ confirm_unscored: true }]);
});

it("asks again once the draft or the price is another one", async () => {
  const api = serve({ "POST /chat": paidAnswer({ counting: REPEAT }) });
  await openReady();
  await user.click((await screen.findAllByRole("button", { name: YES }))[0] ?? document.body);
  const dearer = "Another run will not be scored, and it usually costs about $0.50.";
  api.set("POST /chat", paidAnswer({ counting: { ...REPEAT, text: dearer } }));
  await user.click(screen.getByRole("button", { name: "One judge more" }));
  expect((await screen.findAllByRole("button", { name: YES }))[0]).toBeVisible();
  expect(screen.getAllByText(dearer)[0]).toBeVisible();
  expect(isBlocked("Start the run")).toBe(true);
});

it("only notes it for a free run", async () => {
  const text = "Another run will not be scored.";
  const api = serve({
    "POST /chat": chatAnswer({ counting: { word: "already_locked", text, needs_confirmation: false } }),
  });
  await openReady();
  expect((await screen.findAllByText(text))[0]).toBeVisible();
  expect(screen.queryByRole("button", { name: YES })).toBeNull();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toHaveLength(1);
});

it("shows the question if another tab was faster", async () => {
  const api = serve({
    "POST /chat": paidAnswer({ counting: FIRST }),
    [START]: refuse(409, "A run is already on. To start it all the same, send confirm_unscored"),
  });
  await openReady();
  await ready();
  api.set("POST /chat", paidAnswer({ counting: REPEAT }));
  await user.click(button("Start the run"));
  expect((await screen.findAllByRole("button", { name: YES }))[0]).toBeVisible();
  expect(screen.getAllByText("The run did not start.")[0]).toBeVisible();
  expect(document.body).not.toHaveTextContent("confirm_unscored");
});

it("asks for a price question as well", async () => {
  window.history.replaceState(null, "", "/?price=12");
  const question = priceQuestion({ state: "no_forecast" });
  const { estimate, reading } = paidAnswer();
  const start = "POST /price-questions/12/runs";
  const api = serve({
    "POST /chat": paidAnswer(),
    "GET /price-questions": [question],
    "GET /price-questions/12": question,
    "GET /price-questions/12/runs": [],
    "POST /price-questions/12/estimate": { estimate, reading, can_start: true, reason: null, blocked_by: null, counting: REPEAT },
    [start]: { ...priceRunning(), left_out: [] },
  });
  render(<RunPage />);
  await user.click((await screen.findAllByRole("button", { name: YES }))[0] ?? document.body);
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(start)).toMatchObject([{ confirm_unscored: true }]);
  });
});

it("does not start a run that its budget would stop", async () => {
  const reason = "This run usually costs about $3.10, but one run may spend $2.00 at most.";
  const api = serve({
    "POST /chat": paidAnswer({ can_start: false, blocked_by: "over_run_budget", reason, counting: FIRST }),
  });
  render(<RunPage />);
  await pickEvent();
  await addDocument();
  expect((await screen.findAllByText(reason))[0]).toBeVisible();
  await settle();
  await user.click(button("Start the run"));
  expect(api.sent(START)).toEqual([]);
  expect(screen.queryByText("This is the run that counts.")).toBeNull();
  // It is not the budget of the month that is too small.
  expect(screen.queryByRole("button", { name: "Change the monthly budget" })).toBeNull();
});

it("warns if the source says that the report is out, and still starts", async () => {
  const text = "The source of the earnings dates says that this report came on 2027-04-20.";
  const api = serve({
    "POST /chat": paidAnswer({ counting: { word: "time_disputed", text, needs_confirmation: false } }),
  });
  await openReady();
  expect((await screen.findAllByText(text))[0]).toBeVisible();
  expect(screen.getAllByText(text)[0]?.className).toMatch(/warning/);
  await ready();
  await user.click(button("Start the run"));
  await screen.findAllByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toHaveLength(1);
});
