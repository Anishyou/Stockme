import type { Role, SubjectKind } from "../api/types";
import css from "./DebaterCard.module.css";
import { modelsText, type Group } from "./group";
import { NAMES, jobOf } from "./lineup";
import { claimsOf, groupState, toneOf } from "./progress";
import { State } from "../ui/State";

const SHOWN = 2;

export function DebaterCard({
  kind,
  group: { role, agents, ran },
  told,
  selected,
  onSelect,
}: {
  kind: SubjectKind;
  group: Group;
  /** The owner gives it an instruction */
  told: boolean;
  selected: boolean;
  onSelect: (role: Role) => void;
}) {
  const absent = agents.length === 0;
  const state = ran
    ? groupState(ran)
    : { busy: false, done: false, text: absent ? "Left out" : modelsText(agents) };
  const claims = ran ? claimsOf(ran) : [];
  const tone = toneOf(ran);
  const more = claims.length - SHOWN;
  const looks = [css.card, css[role], absent && css.absent];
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
        {tone ? <State tone={tone}>{state.text}</State> : <span className={css.state}>{state.text}</span>}
      </span>
      {told && <span className={css.told}>With your instruction</span>}
      {claims.length === 0 && (
        <span className={css.job}>
          {absent
            ? "Not in this team"
            : state.done
              ? "Found nothing it could back with a source"
              : `${jobOf(role, kind)}.`}
        </span>
      )}
      {claims.slice(0, SHOWN).map((claim, i) => (
        <span key={i} className={css.claim}>
          <bdi className={css.clamp}>{claim.text}</bdi>
        </span>
      ))}
      {more > 0 && <span className={css.job}>and {more} more</span>}
      {state.busy && <span className={css.scan} />}
    </button>
  );
}
