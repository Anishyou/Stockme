/** What went wrong, in words that can be shown. */
export class ApiError extends Error {
  /** The HTTP status, or 0 if no answer came at all. */
  readonly status: number;
  /** This server does not know the address, as opposed to a missing record. */
  readonly unknownAddress: boolean;
  /** The whole answer, for facts beside the message */
  readonly body: unknown;

  constructor(message: string, status: number, unknownAddress = false, body: unknown = null) {
    super(message);
    this.body = body;
    this.status = status;
    this.unknownAddress = unknownAddress;
  }

  /** The service or the way to it broke down. What was asked may have been done all the same. */
  get lost(): boolean {
    return this.status === 0 || this.status >= 500;
  }
}

const NO_ANSWER = "Stockme cannot be reached right now.";
const CRASHED = "Something went wrong on the server.";
const PATIENCE = 15_000;

interface Problem {
  loc: (string | number)[];
  msg: string;
}

/**
 * FastAPI sends either one sentence or a list of fields with their problems. What a crash says
 * helps nobody, so it is never shown. If the server is away, what stands in front of it answers
 * instead: nginx with one of the three numbers, and Vite with a 500 without a word.
 */
function explain(body: unknown, status: number): string {
  if (status > 501 && status < 505 && !isOurs(body)) return NO_ANSWER;
  if (status === 500) return body === "" ? NO_ANSWER : CRASHED;
  const detail = isOurs(body) ? body.detail : null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return (detail as Problem[])
      .map(({ loc, msg }) => `${String(loc.at(-1))}: ${msg.replace(/^Value error, /, "")}`)
      .join(". ");
  }
  return status >= 500 ? CRASHED : `The server refused this (${status}).`;
}

const isOurs = (body: unknown): body is { detail: unknown } =>
  typeof body === "object" && body !== null && "detail" in body;

/** JSON as it is meant, or else the text itself */
async function read(response: Response): Promise<unknown> {
  const text = await response.text();
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export async function request<T>(
  method: "GET" | "POST" | "PUT" | "PATCH",
  path: string,
  {
    body,
    signal,
    patience = PATIENCE,
  }: { body?: unknown; signal?: AbortSignal; patience?: number } = {},
): Promise<T> {
  const limit = AbortSignal.timeout(patience);
  let response: Response;
  let answer: unknown;
  try {
    response = await fetch(`/api${path}`, {
      method,
      signal: signal ? AbortSignal.any([signal, limit]) : limit,
      ...(body !== undefined && {
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      }),
    });
    answer = await read(response);
  } catch {
    throw new ApiError(NO_ANSWER, 0);
  }
  if (!response.ok) {
    const message = explain(answer, response.status);
    // FastAPI's own words for an address or method that it does not know
    const unknown = message === "Not Found" || message === "Method Not Allowed";
    throw new ApiError(message, response.status, unknown, answer);
  }
  return (typeof answer === "string" ? null : answer) as T;
}

/** The fixed word that some refusals have beside their sentence */
export function codeOf(error: unknown): string | null {
  const body = error instanceof ApiError ? error.body : null;
  return typeof body === "object" && body && "code" in body && typeof body.code === "string" ? body.code : null;
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "Something went wrong in this page.";
