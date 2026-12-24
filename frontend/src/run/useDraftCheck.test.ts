import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { draftOf } from "../test/page";
import { chatAnswer, later, serve } from "../test/server";
import { DEFAULT_AGENTS } from "./lineup";
import { useDraftCheck } from "./useDraftCheck";

const draft = draftOf(DEFAULT_AGENTS);
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const start = () => renderHook(() => useDraftCheck(draft, null, [], null, null, "")).result;

function hide(hidden: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}

beforeEach(() => {
  vi.useFakeTimers();
  hide(false);
});

it("asks again before an answer is a minute old, so that a price is always at hand", async () => {
  const api = serve({ "POST /chat": chatAnswer() });
  const result = start();
  await pass(1000);
  for (let i = 0; i < 12; i++) {
    expect(result.current.check.state).toBe("checked");
    await pass(10_000);
  }
  expect(api.sent("POST /chat")).toHaveLength(3);
});

it("lets a price go after a minute, even if no newer one has come", async () => {
  const slow = later();
  const api = serve({ "POST /chat": chatAnswer() });
  const result = start();
  await pass(1000);
  api.set("POST /chat", slow.answer);
  await pass(55_000);
  expect(result.current.check.state).toBe("checked");
  await pass(5000);
  expect(result.current.check.state).toBe("checking");
});

it("does not ask while nobody looks, and shows no old price to who comes back", async () => {
  const api = serve({ "POST /chat": chatAnswer() });
  const result = start();
  await pass(1000);
  hide(true);
  await pass(600_000);
  expect(api.sent("POST /chat")).toHaveLength(1);
  act(() => {
    hide(false);
  });
  expect(result.current.check.state).toBe("checking");
  await pass(0);
  expect(api.sent("POST /chat")).toHaveLength(2);
  expect(result.current.check.state).toBe("checked");
});
