import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { lockedRun, sampleRun } from "../test/samples";
import { useRun } from "./useRun";

const fetchRun = vi.fn<() => Promise<Response>>();
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", fetchRun);
  fetchRun.mockReset();
  fetchRun.mockImplementation(() => Promise.resolve(Response.json(sampleRun())));
  hide(false);
});

function hide(hidden: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}

it("asks until the run has ended, and then no more", async () => {
  const { result } = renderHook(() => useRun(3));
  await pass(0);
  expect(result.current.run?.status).toBe("running");
  fetchRun.mockImplementation(() => Promise.resolve(Response.json(lockedRun())));
  await pass(1000);
  expect(result.current.run?.status).toBe("done");
  expect(result.current.live).toBe(true);
  await pass(60_000);
  expect(fetchRun).toHaveBeenCalledTimes(2);
});

it("never hands out the statement with the salt", async () => {
  fetchRun.mockImplementation(() => Promise.resolve(Response.json(lockedRun())));
  const { result } = renderHook(() => useRun(3));
  await pass(0);
  expect(result.current.run?.forecasts).toHaveLength(2);
  expect(result.current.live).toBe(false);
  expect(JSON.stringify(result.current.run)).not.toContain("salt");
});

it("rests while the page is hidden", async () => {
  renderHook(() => useRun(3));
  await pass(0);
  hide(true);
  await pass(60_000);
  expect(fetchRun).toHaveBeenCalledTimes(1);
  hide(false);
  await pass(0);
  expect(fetchRun).toHaveBeenCalledTimes(2);
});

it("survives a lost connection and keeps what it knew", async () => {
  const { result } = renderHook(() => useRun(3));
  await pass(0);
  fetchRun.mockImplementation(() => Promise.reject(new TypeError("Failed to fetch")));
  await pass(1000);
  expect(result.current.offline).toBe(true);
  expect(result.current.run?.status).toBe("running");
  fetchRun.mockImplementation(() => Promise.resolve(Response.json(lockedRun())));
  await pass(15_000);
  expect(result.current.offline).toBe(false);
  expect(result.current.run?.status).toBe("done");
});

it("stops when there is no such run", async () => {
  fetchRun.mockImplementation(() =>
    Promise.resolve(Response.json({ detail: "No run with this id" }, { status: 404 })),
  );
  const { result } = renderHook(() => useRun(99));
  await pass(60_000);
  expect(result.current.missing).toBe(true);
  expect(fetchRun).toHaveBeenCalledTimes(1);
});
