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

const NO_ANSWER = "The service does not answer. Is it running?";
const PATIENCE = 15_000;

interface Problem {
  loc: (string | number)[];
  msg: string;
}

/** FastAPI sends either one sentence or a list of fields with their problems. */
function explain(body: unknown, status: number): string {
  const detail = typeof body === "object" && body && "detail" in body ? body.detail : null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return (detail as Problem[])
      .map(({ loc, msg }) => `${String(loc.at(-1))}: ${msg.replace(/^Value error, /, "")}`)
      .join(". ");
  }
  return status >= 500 ? NO_ANSWER : `The service refused this (${status}).`;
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
    answer = await response.json().catch(() => null);
  } catch {
    throw new ApiError(NO_ANSWER, 0);
  }
  if (!response.ok) {
    const message = explain(answer, response.status);
    // FastAPI's own words for an address or method that it does not know
    const unknown = message === "Not Found" || message === "Method Not Allowed";
    throw new ApiError(message, response.status, unknown, answer);
  }
  return answer as T;
}

export const messageOf = (error: unknown) =>
  error instanceof ApiError ? error.message : "Something went wrong in this page.";
