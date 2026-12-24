/**
 * Numbers that somebody types. A comma and a point both mean the decimal point, and nothing
 * ever groups thousands: "1.234" is a little more than one, never 1234. Whoever means 1234
 * writes it like that. What was read is shown beside the field, so nobody has to guess.
 */
export type Typed = { value: string } | { problem: string } | null;

export interface Limits {
  /** Digits that the API takes before and after the point */
  whole: number;
  places: number;
}

const FORM = /^([+-]?)(\d*)(?:[.,](\d*))?$/;

/** A plain decimal string for the API, a problem in plain words, or null for an empty field. */
export function readNumber(typed: string, { whole, places }: Limits): Typed {
  const text = typed.trim().replace(/^[−–]/, "-");
  if (text === "") return null;
  if ((text.match(/[.,]/g)?.length ?? 0) > 1 || /\d[\s'’]\d/.test(text)) {
    return { problem: "Write it without signs between the thousands, such as 1234.50." };
  }
  const match = FORM.exec(text);
  const [, sign = "", before = "", after = ""] = match ?? [];
  if (!match || before + after === "") {
    return { problem: "Write only the number, such as 1.45 or -0.20." };
  }
  if (after.length > places) return { problem: `At most ${places} digits after the point.` };
  const size = before.replace(/^0+(?=\d)/, "") || "0";
  if (size.length > whole) return { problem: `At most ${whole} digits before the point.` };
  const amount = after ? `${size}.${after}` : size;
  return { value: sign === "-" && /[1-9]/.test(amount) ? `-${amount}` : amount };
}

/** Three digits after the point look like thousands to many people. */
export const looksLikeThousands = (typed: string) => /^\s*[+−–-]?[1-9]\d{0,2}[.,]\d{3}\s*$/.test(typed);

/** Still on the way to a number, so there is nothing to complain about yet */
export const isUnfinished = (typed: string) => /^\s*[+−–-]?\d*[.,]?\s*$/.test(typed);
