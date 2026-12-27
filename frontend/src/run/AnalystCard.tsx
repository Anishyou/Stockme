import type { Role } from "../api/types";
import css from "./AnalystCard.module.css";
import { modelsText, type Group } from "./group";
import { NAMES } from "./lineup";
import { claimsText, groupState, toneOf } from "./progress";
import { State } from "../ui/State";

export function AnalystCard({
  group: { role, agents, ran },
  told,
  selected,
  onSelect,
}: {
  group: Group;
  /** The owner gives it an instruction */
  told: boolean;
  selected: boolean;
  onSelect: (role: Role) => void;
}) {
  const absent = agents.length === 0;
  const state = ran ? groupState(ran) : { busy: false, done: false, text: absent ? "Left out" : "Ready" };
  const text = absent
    ? "Not in this team"
    : ran && state.done
      ? claimsText(ran)
      : modelsText(agents);
  const tone = toneOf(ran);
  const looks = [css.card, absent && css.absent].filter(Boolean);
  return (
    <button
      type="button"
      className={looks.join(" ")}
      aria-pressed={selected}
      onClick={() => {
        onSelect(role);
      }}
    >
      <span className={css.fits}>
        <span className={css.top}>
          <span className={css.name}>{NAMES[role]}</span>
          {tone ? <State tone={tone}>{state.text}</State> : <span className={css.state}>{state.text}</span>}
        </span>
      </span>
      <span className={css.text}>{text}</span>
      {told && <span className={css.told}>With your instruction</span>}
      {state.busy && <span className={css.scan} />}
    </button>
  );
}
