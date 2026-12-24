import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ChatDraft } from "../api/types";
import { addDocument, ask, asking, button, chat, flowStep, isBlocked, settle, user } from "../test/page";
import { TERMS, priceListed, priceQuestion, priceRun, priceRunning } from "../test/prices";
import { EVENT, lockedRun } from "../test/samples";
import { chatAnswer, later, listedCompany, refuse, refuseToAsk, serve } from "../test/server";
import { SILENT, voices } from "../test/voices";
import { DEFAULT_AGENTS } from "./lineup";
import { RunPage } from "./RunPage";

/** What happens around a question about a share: one model alone, typing, Back, new terms */
const OPEN = priceQuestion({ state: "no_forecast" });
const START = "POST /price-questions/12/runs";
const COSTS = "POST /price-questions/12/estimate";
const SHARE = "/companies/2/price-questions";
const VOICES = "GET /price-questions/12/who-says-what";
const { estimate, reading } = chatAnswer();
const COST = { estimate, reading, can_start: true, reason: null, blocked_by: null };
const HAIKU = "anthropic:claude-haiku-5-5";
const REAL = {
  id: 5,
  name: "Real",
  created_at: OPEN.lock_before,
  agents: ["news", "judge"].map((role, i) => ({ position: i + 1, role, model: HAIKU })),
};

function open(address: string, answers: Parameters<typeof serve>[0] = {}) {
  window.history.replaceState(null, "", address);
  const api = serve({
    "GET /companies": [listedCompany(EVENT.company), listedCompany(OPEN.company)],
    [`GET ${SHARE}/preview`]: TERMS,
    [`POST ${SHARE}/estimate`]: COST,
    [`POST ${SHARE}`]: OPEN,
    "GET /price-questions/12": OPEN,
    "GET /price-questions/12/runs": [],
    [COSTS]: COST,
    [START]: { ...priceRunning(), left_out: [] },
    "GET /runs/3": priceRunning(),
    ...answers,
  });
  render(<RunPage />);
  return api;
}
const EXACT = /^Will Sample Inc close above \$418\.63 on 26 Jan 2099\?/;
const SLOW = { timeout: 4000 };
const line = (text: RegExp | string) => asking().findByText(text, undefined, SLOW);
const ready = () =>
  waitFor(() => {
    expect(isBlocked("Start the run")).toBe(false);
  }, SLOW);
const start = async () => {
  await user.click(button("Start the run"));
  // On a slow machine, a run that is short may have ended before anybody looks.
  await screen.findAllByRole("button", { name: /^(Cancel the run|Prepare another run)$/ }, SLOW);
};
const comeBack = () => {
  act(() => {
    window.dispatchEvent(new Event("focus"));
  });
};

it("asks a real model alone beside real agents, although the usual team is fake", async () => {
  const api = open("/?price=12&alone", {
    [VOICES]: voices({ agents: { version: "5:p2" } }),
    "GET /lineups": [REAL],
    "GET /runs/3": priceRun(),
  });
  await line(EXACT);
  await ready();
  expect(screen.queryByRole("note")).toBeNull();
  await start();
  expect(api.sent("POST /lineups").at(-1)).toMatchObject({ agents: [{ role: "judge", model: HAIKU }] });
});

it("says so if no real model is known for a place beside real agents", async () => {
  open("/?price=12&alone", { [VOICES]: voices() });
  await line(EXACT);
  expect(await line(/The agents are real, but no real model is known here/)).toBeVisible();
  // Nobody takes it for a real one.
  expect(screen.getByRole("note")).toHaveTextContent("Test mode");
});

it("reads what the agents have read, and nothing else", async () => {
  const api = open("/?price=12&alone", { [VOICES]: voices({ made_up: true }), "GET /runs/3": priceRun() });
  await line(EXACT);
  const papers = within(await screen.findByRole("region", { name: "Documents" }));
  const { documents } = priceRun();
  expect(await papers.findByText(`Reads the same ${documents.length} documents as the agents did, so that the two can be compared.`)).toBeVisible();
  expect(papers.getAllByRole("listitem")).toHaveLength(documents.length);
  expect(papers.queryByRole("button")).toBeNull();
  // Another model alone still reads the same.
  await user.click(flowStep(/^1 judge/));
  await user.selectOptions(screen.getByLabelText("Model"), "fake:two");
  await waitFor(() => {
    expect(api.sent(COSTS).at(-1)).toEqual({ agents: [{ role: "judge", model: "fake:two" }], documents_of_run: 3 });
  }, SLOW);
  await ready();
  await start();
  expect(api.sent(START)).toEqual([{ lineup_id: 1, documents_of_run: 3 }]);
}, 15_000);

/** Run 3 of the agents, with documents, and run 4 of one model alone */
const ONE = { ...priceRun(), id: 4, agents: priceRun().agents.filter((one) => one.role === "judge").slice(0, 1) };
const READS = /^Reads the same \d+ documents as the agents did/;
const single = (changed: string) => ({
  "POST /chat": ({ message }: { message: string }) =>
    message === ""
      ? chatAnswer()
      : chatAnswer({
          changed,
          about: { kind: "price", company_id: 2, horizon: "month" },
          chosen: false,
          event: null,
          draft: { event_id: null, lineup: { name: "1 judge", agents: [{ role: "judge", model: "fake:one" }] } },
        }),
});
const papers = () => within(screen.getByRole("region", { name: "Documents" }));

it("reads the same again for a second model alone, after a run", async () => {
  const api = open("/?price=12&alone", {
    [VOICES]: voices({ made_up: true }),
    [START]: { ...ONE, left_out: [] },
    "GET /runs/3": priceRun(),
    "GET /runs/4": ONE,
  });
  await line(EXACT);
  await ready();
  await user.click(button("Start the run"));
  await screen.findByRole("button", { name: "Prepare another run" });
  api.set(VOICES, voices({ made_up: true, one_model: { can_ask: false, answered: ["fake:one"] } }));
  await settle();
  await user.click(button("Prepare another run"));
  // What has happened meanwhile is looked up anew.
  expect(await line(/already answered this alone.*So this one will not count\.$/)).toBeVisible();
  await user.click(flowStep(/^1 judge/));
  await user.selectOptions(screen.getByLabelText("Model"), "fake:two");
  expect(await line(/the place of one model alone is taken or closed/)).toBeVisible();
  expect(await papers().findByText(READS)).toBeVisible();
  await ready();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(START)).toEqual([
      { lineup_id: 1, documents_of_run: 3 },
      { lineup_id: 1, documents_of_run: 3 },
    ]);
  });
  expect(api.sent(COSTS).every((one) => (one as { documents_of_run?: number }).documents_of_run === 3)).toBe(true);
}, 20_000);

it("treats a single agent that was typed as one model alone, and waits for what it has to read", async () => {
  const slow = later();
  const api = open("/?price=12", { [VOICES]: slow.answer, "GET /runs/3": priceRun(), ...single("Changed: a single agent.") });
  await line(EXACT);
  await ready();
  await ask("a single agent");
  await screen.findByRole("button", { name: /^1 judge/ });
  await settle();
  expect(isBlocked("Start the run")).toBe(true);
  slow.give(voices({ made_up: true }));
  expect(await papers().findByText(READS)).toBeVisible();
  await ready();
  expect(api.sent(COSTS).at(-1)).toMatchObject({ agents: [{ model: "fake:one" }], documents_of_run: 3 });
  await start();
  expect(api.sent(START)).toEqual([{ lineup_id: 1, documents_of_run: 3 }]);
}, 15_000);

it("does the same for a report", async () => {
  const api = open(`/?event=${EVENT.id}`, {
    [`GET /events/${EVENT.id}/who-says-what`]: ["eps_beat", "beats_index"].map((question) =>
      voices({ question: question as "eps_beat", made_up: true }),
    ),
    [`GET /events/${EVENT.id}/runs`]: [],
    "GET /runs/3": lockedRun(),
    "POST /chat": ({ message, draft }: { message: string; draft: ChatDraft | null }) =>
      chatAnswer({
        changed: "Changed: a single agent.",
        ...(message === "" ? (draft ? { draft } : {}) : { draft: { event_id: EVENT.id, lineup: { name: "1 judge", agents: [{ role: "judge", model: "fake:one" }] } } }),
      }),
    [`POST /events/${EVENT.id}/runs`]: { ...lockedRun(), left_out: [] },
  });
  await line(/^Will Example AG beat/);
  await ready();
  await ask("a single agent");
  expect(await papers().findByText(READS)).toBeVisible();
  await waitFor(() => {
    expect(api.sent("POST /chat").at(-1)).toMatchObject({ message: "", draft: { lineup: { agents: [{ model: "fake:one" }] } }, documents_of_run: 3 });
  }, SLOW);
  await ready();
  await user.click(button("Start the run"));
  await waitFor(() => {
    expect(api.sent(`POST /events/${EVENT.id}/runs`)).toEqual([{ lineup_id: 1, documents_of_run: 3 }]);
  });
}, 15_000);

it("reads what is stored as long as no team has locked, and beside a test no real model reads its documents", async () => {
  const api = open("/?price=12", { [VOICES]: SILENT, ...single("Changed: a single agent.") });
  await line(EXACT);
  await ask("a single agent");
  await ready();
  expect(papers().queryByText(READS)).toBeNull();
  expect(api.sent(COSTS).at(-1)).toEqual({ agents: [{ role: "judge", model: "fake:one" }], documents: [] });
  cleanup();
  const other = open("/?price=12&alone", { [VOICES]: voices({ made_up: true }), "GET /runs/3": priceRun(), "GET /lineups": [REAL] });
  await line(EXACT);
  await user.click(flowStep(/^1 judge/));
  await user.selectOptions(screen.getByLabelText("Model"), HAIKU);
  expect(await line(/a real model does not stand beside them\. It reads what is stored now\./)).toBeVisible();
  await waitFor(() => {
    expect(other.sent(COSTS).at(-1)).toEqual({ agents: [{ role: "judge", model: HAIKU }], documents: [] });
  }, SLOW);
  await addDocument();
  expect(await line(/does not stand beside them\. It reads the documents that were added by hand\./)).toBeVisible();
  expect(asking().queryByText(/what is stored now/)).toBeNull();
}, 20_000);

it("says that one model alone with documents of its own will not count", async () => {
  const api = open("/?price=12", { [VOICES]: voices({ made_up: true }), "GET /runs/3": priceRun(), ...single("Changed: a single agent.") });
  await line(EXACT);
  await addDocument();
  await ask("a single agent");
  expect(await line(/^This reads the documents that were added by hand.*will not count/)).toBeVisible();
  await waitFor(() => {
    expect(api.sent(COSTS).at(-1)).toMatchObject({ agents: [{ model: "fake:one" }], documents: [{}] });
  }, SLOW);
  expect(api.sent(COSTS).at(-1)).not.toHaveProperty("documents_of_run");
  await user.click(papers().getByRole("button", { name: /^Remove/ }));
  expect(await papers().findByText(READS)).toBeVisible();
  expect(asking().queryByText(/added by hand/)).toBeNull();
}, 15_000);

it("says that a second judge makes it a team that reads what is stored now", async () => {
  const api = open("/?price=12&alone", { [VOICES]: voices({ made_up: true }), "GET /runs/3": priceRun() });
  await line(EXACT);
  await papers().findByText(READS);
  await user.click(button("One judge more"));
  expect(await line(/^This is a team now and no longer one model alone\. So it reads what is stored now/)).toBeVisible();
  await waitFor(() => {
    expect(api.sent(COSTS).at(-1)).toEqual({ agents: [{}, {}].map(() => expect.objectContaining({ role: "judge" }) as unknown), documents: [] });
  }, SLOW);
});

it("says before the start that an answer would come too late to count", async () => {
  open("/?price=12&alone", { [VOICES]: voices({ made_up: true, one_model: { would_count: false } }) });
  await line(EXACT);
  expect(await line(/would be shown beside theirs but not count\.$/)).toBeVisible();
});

it("says that it could not look up who has answered alone, and tries again on a press", async () => {
  const api = open("/?price=12&alone", { [VOICES]: refuse(500, "Broken") });
  await line(EXACT);
  expect(await line(/^What has answered alone so far could not be looked up/)).toBeVisible();
  api.set(VOICES, voices({ made_up: true }));
  await user.click(button("Look it up again"));
  await waitFor(() => {
    expect(asking().queryByText(/could not be looked up/)).toBeNull();
  });
});

it("says that the usual team is back when another company is chosen from one model alone", async () => {
  open("/?price=12&alone", {
    [VOICES]: voices({ made_up: true }),
    "GET /companies/1/price-questions/preview": TERMS,
    "POST /companies/1/price-questions/estimate": COST,
  });
  await line(EXACT);
  expect(flowStep(/^1 judge/)).toBeVisible();
  await screen.findByRole("option", { name: "Example AG" });
  await user.selectOptions(screen.getByLabelText("Company"), "Example AG");
  expect(await line(/^This is the usual team again\. One model alone was only for the question before/)).toBeVisible();
  expect(flowStep(/^5 judges/)).toBeVisible();
});

it("settles again when what a press would store has changed", async () => {
  const api = open("/?share=2");
  await line(EXACT);
  await ready();
  api.set(`GET ${SHARE}/preview`, { ...TERMS, level: "425.0000", last_close: "425.0000", day: "2099-01-27" });
  comeBack();
  await line(/close above \$425\.00 on 27 Jan 2099/);
  expect(isBlocked("Start the run")).toBe(true);
  await user.click(button("Start the run"));
  expect(api.sent(`POST ${SHARE}`)).toEqual([]);
  await ready();
  await start();
  expect(api.sent(`POST ${SHARE}`)).toMatchObject([{ seen: { level: "425.0000" } }]);
}, 10_000);

it("keeps terms away that the service does not take any more", async () => {
  const api = open("/?share=2", { [`POST ${SHARE}`]: refuseToAsk(409, "terms_changed") });
  await line(EXACT);
  await ready();
  const slow = later();
  api.set(`GET ${SHARE}/preview`, slow.answer);
  await user.click(button("Start the run"));
  expect(await asking().findByRole("alert")).toBeVisible();
  // The old ones do not come back while the new ones are on their way.
  expect(asking().queryByText(EXACT)).toBeNull();
  expect(isBlocked("Start the run")).toBe(true);
  slow.give({ ...TERMS, level: "425.0000" });
  await line(/close above \$425\.00/);
  expect(api.sent(START)).toEqual([]);
});

it("stores no question if the team could not be saved", async () => {
  const api = open("/?share=2", { "POST /lineups": refuse(500, "Broken") });
  await line(EXACT);
  await ready();
  await user.click(button("Start the run"));
  expect(await asking().findByRole("alert")).toBeVisible();
  expect(api.sent(`POST ${SHARE}`)).toEqual([]);
  expect(api.sent(START)).toEqual([]);
});

it("knows after the Back button that a run of the new question is on", async () => {
  const api = open("/?share=2");
  await line(EXACT);
  await ready();
  // Stored from here on, so the service names the question instead of its terms.
  api.set(`GET ${SHARE}/preview`, refuseToAsk(409, "asked_already", { question_id: 12 }));
  api.set("GET /price-questions/12/runs", [priceListed({ status: "running", version: null, counts_for: [], locked_at: null })]);
  await start();
  act(() => {
    window.history.back();
  });
  await screen.findByRole("button", { name: "Start the run" });
  expect(isBlocked("Start the run")).toBe(true);
  expect(await line(/A run of this question is already on/)).toBeVisible();
  expect(chat().getByText("That run goes on, also without this page.")).toBeVisible();
  await user.click(button("Show it"));
  expect(await screen.findByRole("button", { name: "Cancel the run" })).toBeVisible();
  expect(api.sent(START)).toHaveLength(1);
}, 10_000);

it.each([
  ["/?price=12&run=999", { "GET /runs/999": refuse(404, "No run") }, "There is no run 999 of this question."],
  ["/?event=7&run=3", { "GET /runs/3": priceRun() }, "There is no run 3 of this report."],
])("says that there is no such run here: %s", async (address, answers, text) => {
  open(address, answers);
  expect(await asking().findByRole("alert")).toHaveTextContent(text);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("What should the agents forecast?");
});

it("takes a share from the chat, and stores and starts nothing", async () => {
  const nine = [...DEFAULT_AGENTS, ...Array.from({ length: 4 }, () => ({ role: "judge" as const, model: "fake:steady" }))];
  const api = open("/", {
    "POST /chat": ({ message }: { message: string }) =>
      message === ""
        ? chatAnswer({ draft: { event_id: null, lineup: { name: "Draft", agents: DEFAULT_AGENTS } } })
        : chatAnswer({
            changed: "Set up for the share of Sample Inc, in a month.",
            about: { kind: "price", company_id: 2, horizon: "month" },
            chosen: true,
            event: null,
            draft: { event_id: null, lineup: { name: "Draft", agents: nine } },
          }),
  });
  // The example in the first message is one that can be typed now.
  expect(await chat().findByText(/in a month with 9 judges/)).toBeVisible();
  await ask("Sample Inc in a month with 9 judges");
  expect(await line(EXACT)).toBeVisible();
  expect(window.location.search).toBe("?share=2&in=month");
  expect(screen.getByLabelText("Company")).toHaveDisplayValue("Sample Inc");
  expect(screen.getByLabelText("How far ahead")).toHaveDisplayValue("In a month");
  expect(flowStep(/^9 judges/)).toBeVisible();
  expect(api.sent("POST /chat").at(-1)).toMatchObject({ about: { kind: "price", horizon: "week" } });
  await ready();
  expect(api.sent(`POST ${SHARE}`)).toEqual([]);
  expect(api.sent(START)).toEqual([]);
});

it("puts the chat behind the page for the keyboard where it stands below it", async () => {
  const order = () => {
    const [talk, main] = [screen.getByRole("log"), screen.getByRole("main")];
    return main.compareDocumentPosition(talk) & Node.DOCUMENT_POSITION_FOLLOWING ? "page, chat" : "chat, page";
  };
  const isNarrow = (narrow: boolean) =>
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("900px") && narrow,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  isNarrow(false);
  open("/");
  await screen.findByLabelText("Company");
  expect(order()).toBe("chat, page");
  cleanup();
  isNarrow(true);
  open("/");
  await screen.findByLabelText("Company");
  expect(order()).toBe("page, chat");
});

it("tells apart whose share can be asked about now, and counts them", async () => {
  open("/", {
    "GET /companies": [
      listedCompany(EVENT.company, false),
      listedCompany(OPEN.company),
    ],
  });
  const list = within(await screen.findByLabelText("Company"));
  const names = async (group: string) =>
    within(await list.findByRole("group", { name: group })).getAllByRole("option").map((one) => one.textContent);
  expect(await names("Ready (1)")).toEqual(["Sample Inc"]);
  expect(await names("No current price yet (1)")).toEqual(["Example AG"]);
});

it("offers nothing to change on a finished run until another one is prepared", async () => {
  open("/?price=12&run=3", { "GET /runs/3": priceRun() });
  expect(await asking().findByRole("link", { name: "See who says what" })).toBeVisible();
  expect(screen.queryByRole("button", { name: /^One (judge|agent) (more|fewer)$/ })).toBeNull();
  await user.click(button("Prepare another run"));
  expect(await screen.findByRole("button", { name: "One judge more" })).toBeVisible();
});
