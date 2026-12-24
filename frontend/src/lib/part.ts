import { messageOf } from "../api/request";

/** One part of a page, or why it is missing. One that fails must not take the others along. */
export type Part<T> = { data: T; problem: null } | { data: null; problem: string };

export async function part<T>(answer: Promise<T>): Promise<Part<T>> {
  try {
    return { data: await answer, problem: null };
  } catch (error) {
    return { data: null, problem: messageOf(error) };
  }
}
