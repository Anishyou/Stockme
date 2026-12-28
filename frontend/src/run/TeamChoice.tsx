import { listAllLineups } from "../api/lab";
import type { Lineup, MadeFrom as Made } from "../api/types";
import { useVisits } from "../lib/browser";
import { useAnswer } from "../lib/useAnswer";
import { MadeFrom } from "../teams/MadeFrom";
import { teamOption } from "../teams/name";
import { Field } from "../ui/Field";
import css from "./TeamChoice.module.css";
import type { RunScreen } from "./useRunScreen";

/** A saved team, chosen by its number. With other agents a draft is not this team any more. */
export interface Team {
  id: number;
  /** Null without an instruction of the owner */
  madeFrom: Made | null;
}

const NOBODY: Lineup[] = [];

/**
 * Which team works, and what the owner tells it. Only with a test of an idea is there more than
 * one to choose from, since the agents below and the chat put any other team together.
 */
export function TeamChoice({ screen }: { screen: RunScreen }) {
  const { run, team } = screen;
  const saved = useAnswer(listAllLineups, String(useVisits())).data ?? NOBODY;
  if (run) return <MadeFrom of={run.made_from} team={run.lineup_id} />;
  const versions = saved.filter((one) => one.made_from);
  const tested = versions.map((one) => one.made_from?.lineup_id);
  const offered = saved.filter((one) => one.made_from || tested.includes(one.id) || one.id === team?.id);
  if (offered.length === 0) return null;
  return (
    <div className={css.team}>
      <Field label="Team">
        {(field) => (
          <select
            {...field}
            value={team?.id ?? (screen.isUsual ? "usual" : "own")}
            disabled={screen.busy}
            onChange={(event) => {
              const next = offered.find(({ id }) => String(id) === event.target.value);
              screen.chooseTeam(next ?? null);
            }}
          >
            <option value="usual">The usual team</option>
            {!team && !screen.isUsual && (
              <option value="own" disabled>
                As put together below
              </option>
            )}
            {offered.map((one) => (
              <option key={one.id} value={one.id}>
                {teamOption(one)}
              </option>
            ))}
          </select>
        )}
      </Field>
      {team && <MadeFrom of={team.madeFrom} team={team.id} />}
    </div>
  );
}
