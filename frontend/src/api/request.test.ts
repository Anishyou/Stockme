import { expect, it, vi } from "vitest";
import { request, type ApiError } from "./request";

async function ask(answer: () => Promise<Response>): Promise<ApiError> {
  vi.stubGlobal("fetch", answer);
  return request("GET", "/events").then(
    () => Promise.reject(new Error("It should have failed")),
    (error: unknown) => error as ApiError,
  );
}
const from = (body: string, status: number) => () => Promise.resolve(new Response(body, { status }));

it.each([
  ["no answer", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["nginx without the server behind it", from("<html>502 Bad Gateway</html>", 502)],
  ["Vite without the server behind it", from("", 500)],
])("says that the server cannot be reached: %s", async (_, answer) => {
  const error = await ask(answer);
  expect(error.message).toBe("The server cannot be reached. Is it running?");
  expect(error.lost).toBe(true);
});

it.each(["Internal Server Error", '{"detail":"Internal Server Error"}', '{"detail":"KeyError: 3"}'])(
  "never shows the words of a crash: %s",
  async (body) => {
    const error = await ask(from(body, 500));
    expect(error.message).toBe("Something went wrong on the server.");
    expect(error.lost).toBe(true);
  },
);

it("shows what the server says on purpose", async () => {
  const text = "Polymarket cannot be read right now: no answer";
  expect((await ask(from(JSON.stringify({ detail: text }), 502))).message).toBe(text);
});
