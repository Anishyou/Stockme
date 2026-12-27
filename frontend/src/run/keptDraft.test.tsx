import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { NewDocument } from "../api/types";
import { DOCUMENT, START, addDocument, asking, button, flowStep, isBlocked, openReady, settle, user } from "../test/page";
import { TERMS, priceQuestion } from "../test/prices";
import { EVENT } from "../test/samples";
import { chatAnswer, listedCompany, refuseToAsk, serve } from "../test/server";
import { beginDraft } from "./keptDraft";
import { RunPage } from "./RunPage";

const [DRAFT, PAPER] = ["stockme:draft:1", "stockme:paper:1:"];

/** As a new load of the page: nothing in its memory is left, only what the browser keeps. */
function comeBack(address = window.location.pathname + window.location.search) {
  cleanup();
  window.history.replaceState(null, "", address);
  render(<RunPage />);
}

const fewerJudges = async () => {
  await user.click(await screen.findByRole("button", { name: "One judge fewer" }));
};
const document = () => screen.findByRole("link", { name: /^Q4 statement/ });

afterEach(() => {
  vi.restoreAllMocks();
});

it("keeps team, question and documents over a reload and while another page is on", async () => {
  serve({ "POST /chat": chatAnswer() });
  await openReady();
  await fewerJudges();
  for (const address of ["/?event=7", "/"]) {
    comeBack(address);
    expect(await document()).toBeVisible();
    expect(await screen.findByRole("button", { name: /^4 judges/ })).toBeVisible();
    expect(screen.getByLabelText("Company")).toHaveDisplayValue(EVENT.company.name);
    expect(window.location.search).toBe("?event=7");
  }
});

it("lets the address say what it is about, and keeps the team", async () => {
  serve({ "POST /chat": chatAnswer(), "GET /companies": [listedCompany(EVENT.company), listedCompany({ ...EVENT.company, id: 2, name: "Other AG" })] });
  await openReady();
  await fewerJudges();
  comeBack("/?earnings=2");
  expect(await screen.findByRole("button", { name: /^4 judges/ })).toBeVisible();
  await waitFor(() => {
    expect(screen.getByLabelText("Company")).toHaveDisplayValue("Other AG");
  });
  // They were added for another report, and are still there for it.
  expect(screen.queryByRole("link", { name: /^Q4 statement/ })).toBeNull();
  comeBack("/?event=7");
  expect(await document()).toBeVisible();
});

it("does not make one model alone the team of another question", () => {
  window.sessionStorage.setItem(
    DRAFT,
    JSON.stringify({ address: "/?event=7&alone", team: [{ role: "judge", model: "fake:one" }], papers: {} }),
  );
  window.history.replaceState(null, "", "/?event=8");
  expect(beginDraft().team).toBeNull();
  window.history.replaceState(null, "", "/?event=7&alone");
  expect(beginDraft().team).toHaveLength(1);
});

it("keeps the documents when somebody else has just asked the same", async () => {
  const question = priceQuestion({ state: "no_forecast" });
  const share = `/companies/${question.company.id}/price-questions`;
  const { estimate, reading } = chatAnswer();
  const cost = { estimate, reading, can_start: true, reason: null, blocked_by: null };
  const api = serve({
    "GET /companies": [listedCompany(question.company)],
    [`GET ${share}/preview`]: TERMS,
    [`POST ${share}/estimate`]: cost,
    [`POST /price-questions/${question.id}/estimate`]: cost,
    [`GET /price-questions/${question.id}`]: question,
    [`GET /price-questions/${question.id}/runs`]: [],
  });
  window.history.replaceState(null, "", `/?share=${question.company.id}`);
  render(<RunPage />);
  await screen.findByText(/^Will Sample Inc close above/, undefined, { timeout: 4000 });
  await addDocument();
  await waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  }, { timeout: 4000 });
  const taken = refuseToAsk(409, "asked_already", { question_id: question.id });
  api.set(`POST ${share}`, taken);
  api.set(`GET ${share}/preview`, taken);
  await user.click(button("Start the run"));
  expect(await asking().findByRole("alert")).toHaveTextContent(/just been asked somewhere else/);
  expect(await document()).toBeVisible();
}, 15_000);

it("forgets all of it once the run has started", async () => {
  serve({ "POST /chat": chatAnswer() });
  await openReady();
  await settle();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(window.sessionStorage).toHaveLength(0);
  comeBack("/");
  expect(await screen.findByText("Choose a company first.")).toBeVisible();
  expect(screen.queryByRole("link", { name: /^Q4 statement/ })).toBeNull();
}, 10_000);

it("starts over only after a question if documents would go", async () => {
  serve({ "POST /chat": chatAnswer() });
  await openReady();
  await user.click(button("Start over"));
  expect(screen.getByRole("dialog")).toHaveTextContent("This removes the document that you added by hand");
  await user.click(button("Remove it and start over"));
  expect(await screen.findByText("Choose a company first.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start over" })).toBeNull();
  expect(button("Start the run")).toHaveFocus();
  comeBack();
  expect(await screen.findByText("Choose a company first.")).toBeVisible();
  // Without documents there is nothing that cannot be done again in two clicks.
  await fewerJudges();
  await user.click(button("Start over"));
  expect(await screen.findByRole("button", { name: /^5 judges/ })).toBeVisible();
});

it("says at once which document this browser has no room for, and works all the same", async () => {
  const write = Storage.prototype.setItem.bind(window.sessionStorage);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation((key, value) => {
    if (key.startsWith(PAPER)) throw new DOMException("Full", "QuotaExceededError");
    write(key, value);
  });
  const api = serve({ "POST /chat": chatAnswer() });
  await openReady();
  await fewerJudges();
  expect(await screen.findByText(/^This browser has no room to keep “Q4 statement”/)).toHaveTextContent(
    "A run you start now still gets it, but it is gone when you reload or leave this page.",
  );
  comeBack();
  expect(await screen.findByRole("button", { name: /^4 judges/ })).toBeVisible();
  expect(screen.queryByRole("link", { name: /^Q4 statement/ })).toBeNull();
  expect(screen.queryByText(/^This browser has no room/)).toBeNull();
  await addDocument();
  await settle();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Cancel the run" });
  expect(api.sent(START)).toMatchObject([{ documents: [DOCUMENT] }]);
}, 10_000);

it("works without any storage", async () => {
  for (const name of ["sessionStorage", "localStorage"] as const) {
    vi.spyOn(window, name, "get").mockImplementation(() => {
      throw new DOMException("Blocked", "SecurityError");
    });
  }
  serve({ "POST /chat": chatAnswer() });
  await openReady();
  await fewerJudges();
  expect(await screen.findByRole("button", { name: /^4 judges/ })).toBeVisible();
  expect(screen.getByText(/^This browser has no room to keep “Q4 statement”/)).toBeVisible();
});

const GOOD: NewDocument = DOCUMENT;
it.each([
  ["no JSON", "{", {}],
  ["another shape", JSON.stringify([1, 2]), {}],
  ["a team without a judge", JSON.stringify({ address: "/", team: [{ role: "bull", model: "fake:a" }], papers: null }), {}],
  ["a role that there is no more", JSON.stringify({ address: "/", team: [{ role: "macro", model: "fake:a" }] }), {}],
  ["a dangerous address", JSON.stringify({ address: "/", team: null, papers: { "event 7": ["a"] } }), { a: { ...GOOD, url: "javascript:alert(1)" } }],
  ["a document without a date", JSON.stringify({ address: "/", team: null, papers: { "event 7": ["a", "gone", 3] } }), { a: { ...GOOD, published_at: "soon" } }],
])("begins anew if the storage holds %s", (_, draft, papers: Record<string, object>) => {
  window.sessionStorage.setItem(DRAFT, draft);
  for (const [name, paper] of Object.entries(papers)) window.sessionStorage.setItem(PAPER + name, JSON.stringify(paper));
  expect(beginDraft()).toMatchObject({ place: { event: null, company: null, run: null }, team: null, papers: {} });
});

it("takes back what is good among it, and never opens a run from it", () => {
  window.sessionStorage.setItem(
    DRAFT,
    JSON.stringify({ address: "/?event=7&run=3", team: null, papers: { "earnings 7": ["a", "gone"] } }),
  );
  window.sessionStorage.setItem(`${PAPER}a`, JSON.stringify({ ...GOOD, extra: "not of the API" }));
  expect(beginDraft()).toMatchObject({ place: { event: 7, run: null }, papers: { "earnings 7": [GOOD] } });
  expect(beginDraft().papers["earnings 7"]?.[0]).not.toHaveProperty("extra");
});

it("does not keep a document any longer that was removed", async () => {
  serve({ "POST /chat": chatAnswer() });
  await openReady();
  const papers = () => Object.keys(window.sessionStorage).filter((key) => key.startsWith(PAPER));
  expect(papers()).toHaveLength(1);
  await user.click(button("Remove Q4 statement"));
  expect(papers()).toHaveLength(0);
  expect(flowStep(/^5 judges/)).toBeVisible();
});
