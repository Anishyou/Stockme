import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { chatAnswer } from "../test/server";
import { ALL_WORDS, replyOf, storedOf } from "./serviceWords";

/** As the service wrote them on 24 December 2026 */
const NONE =
  "No stored document of this company was published since 2026-08-26 07:00 UTC. Collect some with POST /api/companies/2/collect or send them with the request.";
const TIGHT =
  "The budget of $2.00 should be enough, but if the agents write far more than usual, the run would be stopped without a forecast.";
const REASON =
  "This cannot start. There is no monthly budget, so only lineups of free models can run. Set one with PUT /api/budget.";
const DRAFT =
  "This draft is about SAP (SAP, DE), whose report for 2026-Q4 is expected on 2027-01-28.";
const LINEUP = "The lineup has 2 agents: 1 bull and 1 judge.";

const estimate = (change: object) => ({ ...chatAnswer().estimate, ...change });

it("looks for words that the service still writes", () => {
  // npm runs the tests in frontend/.
  const read = (file: string) => readFileSync(`../backend/stockme/${file}`, "utf8");
  const source = ["chat/desk.py", "chat/estimate.py", "sources/documents.py", "forecasting/monthly.py"]
    .map(read)
    .join("\n")
    // Long sentences are cut into several strings.
    .replace(/"\s*\n\s*f?"/g, "");
  expect(ALL_WORDS.filter((words) => !source.includes(words))).toEqual([]);
});

it("leaves out of a reply what the page keeps on show", () => {
  const reply = `Changed: 1 judge instead of 5. ${DRAFT} ${LINEUP} 1 of them is fake: free, but with made-up answers, so only good for a test. It usually costs about $1,204.10, and at most less than $0.01 if no call has to be repeated. ${TIGHT} ${NONE} ${REASON}`;
  const answer = chatAnswer({ reply, estimate: estimate({ warnings: [TIGHT, NONE] }), reason: REASON });
  expect(replyOf(answer, true)).toBe(`Changed: 1 judge instead of 5. ${LINEUP}`);
  expect(replyOf(answer, false)).toBe(`Changed: 1 judge instead of 5. ${DRAFT} ${LINEUP}`);
});

it("keeps the reply whole while the page has no company to show anything about", () => {
  const reply = `${LINEUP} It costs nothing. ${REASON}`;
  expect(replyOf(chatAnswer({ reply, event: null, reason: REASON }), false)).toBe(reply);
});

it("never leaves an empty reply", () => {
  expect(replyOf(chatAnswer({ reply: "It costs nothing." }), true)).toBe("It costs nothing.");
});

it("reads how much is stored", () => {
  const amount = (n: string) =>
    estimate({
      assumptions: [
        `No documents are named, so the agents get what is stored of this company now: ${n} with 1,200 bytes of text.`,
      ],
    });
  expect(storedOf(amount("1 document"))).toEqual({ amount: "1 document" });
  expect(storedOf(amount("1,034 documents"))).toEqual({ amount: "1,034 documents" });
  expect(storedOf(estimate({ warnings: [NONE] }))).toBe("none");
  expect(storedOf(estimate({ assumptions: ["Something new"] }))).toBeNull();
  expect(storedOf(null)).toBeNull();
});
