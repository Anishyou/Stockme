import type { Company } from "../api/types";

/** The limit of the API for the instruction and for the expected effect */
export const LONGEST = 600;

/** As the API counts: a character outside the basic plane is one, not two. */
export const lengthOf = (text: string) => Array.from(text).length;

/**
 * Every line break and every character that nobody can see becomes a space. So what stands on the
 * screen is exactly what is saved and what the agents get.
 */
export const inOneLine = (text: string) => text.replace(/(?: *[\p{C}\p{Zl}\p{Zp}])+ */gu, " ");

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
