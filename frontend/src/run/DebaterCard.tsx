import type { Role } from "../api/types";
import css from "./DebaterCard.module.css";
import { modelsText, type Group } from "./group";
import { JOBS, NAMES } from "./lineup";
import { claimsOf, groupState } from "./progress";

const SHOWN = 2;

export function DebaterCard({
  group: { role, agents, ran },
  selected,
  onSelect,
}: {
  group: Group;
  selected: boolean;
  onSelect: (role: Role) => void;
}) {
  const absent = agents.length === 0;
  const state = ran
    ? groupState(ran)
    : { busy: false, done: false, text: absent ? "Left out" : modelsText(agents) };
  const claims = ran ? claimsOf(ran) : [];
  const more = claims.length - SHOWN;
  const looks = [css.card, css[role], absent && css.absent, state.busy && css.speaking];
  return (
    <button
      type="button"
      className={looks.filter(Boolean).join(" ")}
      aria-pressed={selected}
      onClick={() => {
        onSelect(role);
      }}
    >
      <span className={css.top}>
        <span className={css.name}>{NAMES[role]}</span>
        <span className={css.state}>{state.text}</span>
      </span>
      {claims.length === 0 && (
        <span className={css.job}>
          {absent
            ? "Not in this lineup"
            : state.done
              ? "Found nothing it could back with a source"
              : `${JOBS[role]}.`}
        </span>
      )}
      {claims.slice(0, SHOWN).map((claim, i) => (
        <span key={i} className={css.claim}>
          <span className={css.clamp}>{claim.text}</span>
        </span>
      ))}
      {more > 0 && <span className={css.job}>and {more} more</span>}
    </button>
  );
}
