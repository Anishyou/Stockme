import type { Company } from "../api/types";

/** The limit of the API for the instruction and for the expected effect */
export const LONGEST = 600;

/** As the API counts: a character outside the basic plane is one, not two. */
export const lengthOf = (text: string) => Array.from(text).length;

// Line breaks, spaces other than the plain one, and letters that look like a space
const BLANK =
  /(?: *[\t-\r\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\u115f\u1160\u2800\u3164\uffa0\u{13441}\u{13442}])+ */gu;

/**
 * Only what can be seen, so what stands on the screen is exactly what is saved and what the agents
 * get. Three < or > in a row become two, because the prompts mark with three where a text ends. The
 * API refuses whatever this would change, see backend/stockme/forecasting/instructions.py.
 */
export const inOneLine = (text: string) =>
  text
    .replace(BLANK, " ")
    .replace(/[\p{C}\p{Default_Ignorable_Code_Point}\ufffc\u{1d159}]/gu, "")
    .replace(/(?<!\p{L})\p{M}/gu, "")
    .replace(/[<>\ufe64\ufe65\uff1c\uff1e]{3,}/gu, (brackets) => brackets.slice(0, 2));

/** What a company is called without its legal form: "Siemens" for "Siemens AG" */
const shortName = (name: string) =>
  name.replace(/[\s,]+(AG|SE|KGaA|GmbH|Co|Inc|Corp|Corporation|Company|Ltd|PLC|N\.?V|S\.?A)\b\.?.*$/i, "");

const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const says = (text: string, word: string, flags: string) =>
  word.length > 1 && new RegExp(`(?<![\\p{L}\\p{N}])${escaped(word)}(?![\\p{L}\\p{N}])`, flags).test(text);

const RESULT =
  /\d\s?%|[$€£]\s?\d|\b(19|20)\d\d\b|\bQ[1-4]\b|\b(beat|beats|beaten|missed|misses|rose|fell|surprised|turned out)\b/i;

/** Why this may not hold for every question. It never stops anybody: only a person can tell. */
export function doubtsAbout(text: string, companies: Company[]): string[] {
  const named = companies.find(
    ({ name, ticker }) => says(text, shortName(name), "iu") || says(text, ticker, "u"),
  );
  return [
    ...(named
      ? [`It seems to name ${named.name}. This team gets it with every question, also about other companies.`]
      : []),
    ...(RESULT.test(text)
      ? ["It seems to name a result, a figure or a date. What is right for one result can be wrong for the next."]
      : []),
  ];
}
