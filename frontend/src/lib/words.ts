/** "1 judge", "5 judges" */
export function count(size: number, one: string, many = `${one}s`): string {
  return `${size} ${size === 1 ? one : many}`;
}

/** "a", "a and b", "a, b and c" */
export function list(items: string[]): string {
  if (items.length < 2) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1) ?? ""}`;
}

/** With a capital, to begin a sentence */
export const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** Reasons from the service come with or without a full stop. */
export const sentence = (text: string) => (/[.!?]$/.test(text) ? text : `${text}.`);
