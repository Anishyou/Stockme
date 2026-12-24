/**
 * Money and chances arrive as decimal strings. They are rounded here as whole numbers,
 * because 0.1 + 0.2 and 0.575 * 100 are not exact as floating point numbers.
 */

/**
 * "0.575" with 2 digits is 58n: the value in hundredths, rounded half away from zero, or
 * always away from zero.
 */
function scaled(value: string, digits: number, up = false): bigint | null {
  const match = /^(-?)(\d+)(?:\.(\d*))?$/.exec(value.trim());
  if (!match) return null;
  const [, sign, whole = "0", fraction = ""] = match;
  const kept = fraction.slice(0, digits).padEnd(digits, "0");
  const more = up ? /[1-9]/.test(fraction.slice(digits)) : fraction.charAt(digits) >= "5";
  const size = BigInt(whole + kept) + (more ? 1n : 0n);
  return sign ? -size : size;
}

/** Rounded to a fixed number of digits, or null if this is not a decimal number. */
export function round(value: string, digits: number, up = false): string | null {
  const size = scaled(value, digits, up);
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

/** For a promise such as "at most": never less than the real amount. */
export function usdUp(value: string): string {
  const cents = round(value, 2, true);
  return cents === null ? "an unknown amount" : `$${cents}`;
}

/** Compared to 8 digits, which is as many as the API keeps. */
export function isMore(amount: string, than: string): boolean {
  const [a, b] = [scaled(amount, 8), scaled(than, 8)];
  return a !== null && b !== null && a > b;
}

/** The exact difference to 8 digits. The API keeps no more than 4 for earnings and changes. */
export function minus(a: string, b: string): string | null {
  const [x, y] = [scaled(a, 8), scaled(b, 8)];
  if (x === null || y === null) return null;
  const size = x - y;
  const digits = (size < 0n ? -size : size).toString().padStart(9, "0");
  return `${size < 0n ? "-" : ""}${digits.slice(0, -8)}.${digits.slice(-8)}`;
}

/** To 4 digits, as the API keeps prices. Splits have up to 10. */
export function times(price: string, shares: string): string | null {
  const [a, b] = [scaled(price, 4), scaled(shares, 10)];
  if (a === null || b === null) return null;
  const digits = (a * b).toString().padStart(15, "0");
  return round(`${digits.slice(0, -14)}.${digits.slice(-14)}`, 4);
}

/** "1.4500" is "1.45": without the zeros that say nothing. */
export const trimmed = (value: string) =>
  value.includes(".") ? value.replace(/\.?0+$/, "") : value;

/** A chance such as "0.69" in whole percent. */
export function percent(chance: string): number {
  return Number(scaled(chance, 2) ?? 0n);
}

/**
 * "69%". Only exactly 0.5 is shown as "50%", because the API takes that for no call: "49.6%"
 * is one, so it gets as many digits as it needs to say so.
 */
export function chanceText(chance: string): string {
  const whole = percent(chance);
  if (whole !== 50 || !/[1-9]/.test(minus(chance, "0.5") ?? "0")) return `${whole}%`;
  const exact = (digits: number) => {
    const [, tens = "", rest = ""] = /^0\.(\d\d)(\d+)$/.exec(round(chance, digits + 2) ?? "") ?? [];
    return `${tens}.${rest}`;
  };
  const digits = [1, 2, 3, 4, 5, 6].find((n) => !/^50\.0+$/.test(exact(n))) ?? 1;
  return `${exact(digits)}%`;
}

/** "69" or "49.6", short enough for the dot of a judge. The number beside it has all digits. */
export const dotText = (chance: string) => chanceText(chance).slice(0, 4).replace("%", "");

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
