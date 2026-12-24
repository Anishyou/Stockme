import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { draftOf } from "../test/page";
import { chatAnswer, serve } from "../test/server";
import { DEFAULT_AGENTS } from "./lineup";
import { useDraftCheck } from "./useDraftCheck";

const SIZE = { text_bytes: 10, title_bytes: 5 };
const draft = draftOf(DEFAULT_AGENTS);
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

it.each([
  ["looks once a minute at what is stored, because that can grow", [], 3],
  ["asks only once about documents that cannot change", [SIZE], 1],
])("%s", async (_, sizes, times) => {
  vi.useFakeTimers();
  const api = serve({ "POST /chat": chatAnswer() });
  const { result } = renderHook(() => useDraftCheck(draft, sizes, null, ""));
  await pass(1000);
  expect(result.current.check.state).toBe("checked");
  await pass(120_000);
  expect(api.sent("POST /chat")).toHaveLength(times);
  expect(result.current.check.state).toBe("checked");
});
