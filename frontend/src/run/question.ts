import type { AskedClose, Question } from "../api/types";
import { perShare } from "../lib/decimal";

/** The words for what is asked, which several screens share. */

/** "$420.00", the price to beat */
export const levelOf = ({ level, currency }: Pick<AskedClose, "level" | "currency">) =>
  perShare(level, currency);

/** Belongs right after a chance: "69% likely to beat" */
export function likely(question: Question, index: string, asked: AskedClose | null): string {
  if (question === "eps_beat") return "likely to beat";
  if (question === "beats_index") return `likely to beat the ${index}`;
  return `likely to close above ${asked ? levelOf(asked) : "the level"}`;
}

/** What 0% and 100% stand for on the line of the judges */
export const ENDS: Record<Question, [string, string]> = {
  eps_beat: ["Sure miss", "Sure beat"],
  beats_index: ["Sure to trail", "Sure to lead"],
  closes_above: ["Surely not above", "Surely above"],
};
