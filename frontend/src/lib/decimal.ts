/**
 * Money and chances arrive as decimal strings. They are rounded here as whole numbers,
 * because 0.1 + 0.2 and 0.575 * 100 are not exact as floating point numbers.
 */

/** "0.575" with 2 digits is 58n: the value in hundredths, rounded half away from zero. */
function scaled(value: string, digits: number): bigint | null {
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(value.trim());
  if (!match) return null;
  const [, sign, whole = "0", fraction = ""] = match;
  const kept = fraction.slice(0, digits).padEnd(digits, "0");
  const next = fraction.charAt(digits);
  const size = BigInt(whole + kept) + (next >= "5" ? 1n : 0n);
  return sign ? -size : size;
}

/** Rounded to a fixed number of digits, or null if this is not a decimal number. */
export function round(value: string, digits: number): string | null {
  const size = scaled(value, digits);
  if (size === null) return null;
  const text = (size < 0n ? -size : size).toString().padStart(digits + 1, "0");
  const whole = text.slice(0, text.length - digits);
  return (size < 0n ? "-" : "") + whole + (digits > 0 ? `.${text.slice(-digits)}` : "");
}

/** "$0.42". Tiny amounts are not shown as nothing. */
export function usd(value: string): string {
  const cents = round(value, 2);
  if (cents === null) return "an unknown amount";
  if (cents === "0.00" && /[1-9]/.test(value)) return "less than $0.01";
  return `$${cents}`;
}

/** A chance such as "0.69" in whole percent. */
export function percent(chance: string): number {
  return Number(scaled(chance, 2) ?? 0n);
}

const SIGNS: Record<string, string> = { USD: "$", EUR: "€" };

/** Earnings per share: at least two digits, more only if they say something. */
export function perShare(value: string, currency: string): string {
  const [whole = "0", fraction = ""] = value.split(".");
  const amount = `${whole}.${fraction.replace(/0+$/, "").padEnd(2, "0")}`;
  const sign = SIGNS[currency];
  if (!sign) return `${amount} ${currency}`;
  return amount.startsWith("-") ? `-${sign}${amount.slice(1)}` : sign + amount;
}

/** How full a bar is, from 0 to 1. Only for drawing. */
export function share(part: string, total: string): number {
  const whole = Number(total);
  return whole > 0 ? Math.min(1, Math.max(0, Number(part) / whole)) : 0;
}
