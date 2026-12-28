import { request } from "./request";
import type { ByItself, ByItselfCost, SubjectKind } from "./types";

const at = (kind: SubjectKind) => `/by-itself/${kind}`;

export const showByItself = (kind: SubjectKind) => request<ByItself>("GET", at(kind));

/** Roughly, because it is not known yet what there will be to read */
export const costByItself = (kind: SubjectKind, team: number, oneModel: number | null) =>
  request<ByItselfCost>(
    "GET",
    `${at(kind)}/cost?${new URLSearchParams({
      team: String(team),
      ...(oneModel !== null && { one_model: String(oneModel) }),
    }).toString()}`,
  );

export interface Chosen {
  team: number;
  one_model: number | null;
}

/** The number of the switch as the page shows it */
type Seen = number | null;

/** What a refusal says if somebody pressed the switch since the page has read it */
export const CHANGED = "changed_elsewhere";

/** On, with what one run may cost at most. It is refused if one can cost more by now. */
export const startByItself = (kind: SubjectKind, chosen: Chosen, at_most_usd: string, seen: Seen) =>
  request<ByItself>("PUT", at(kind), { body: { is_on: true, ...chosen, at_most_usd, seen } });

export const stopByItself = (kind: SubjectKind, chosen: Chosen, seen: Seen) =>
  request<ByItself>("PUT", at(kind), { body: { is_on: false, ...chosen, seen } });
