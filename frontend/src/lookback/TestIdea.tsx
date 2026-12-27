import { useEffect, useRef, useState } from "react";
import { listAllLineups } from "../api/lab";
import { saveVersion } from "../api/lookingBack";
import { listAllCompanies } from "../api/reports";
import { messageOf } from "../api/request";
import type { Idea, Lineup, NewVersion } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { ROLES, isFake } from "../run/lineup";
import { MadeFrom } from "../teams/MadeFrom";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Trouble } from "../ui/Trouble";
import { LONGEST, doubtsAbout, inOneLine, lengthOf } from "./instruction";
import css from "./TestIdea.module.css";
import { whoFor } from "./words";

/**
 * From an idea to a new version of a team. The owner reads and changes every word, and only what
 * stands here when they press Save is stored.
 */
export function TestIdea({
  idea,
  team: proposed,
  onSaved,
  onClose,
}: {
  idea: Idea;
  /** The one that made the wrong call */
  team: number;
  onSaved: (team: number) => void;
  onClose: () => void;
}) {
  const teams = useAnswer(listAllLineups);
  const [saved, setSaved] = useState<Lineup | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Dialog title={saved ? `Team ${saved.id} is saved` : "Test this idea"} busy={busy} onClose={onClose}>
      {saved ? (
        <Saved team={saved} onClose={onClose} />
      ) : teams.data ? (
        <Form
          idea={idea}
          teams={teams.data}
          proposed={proposed}
          busy={busy}
          onBusy={setBusy}
          onSaved={(team) => {
            setSaved(team);
            onSaved(team.id);
          }}
        />
      ) : teams.error ? (
        <Trouble what="The teams" error={teams.error} onRetry={teams.reload} />
      ) : (
        <p role="status">Loading the teams.</p>
      )}
    </Dialog>
  );
}

function Form({
  idea,
  teams,
  proposed,
  busy,
  onBusy,
  onSaved,
}: {
  idea: Idea;
  teams: Lineup[];
  proposed: number;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onSaved: (team: Lineup) => void;
}) {
  const [teamId, setTeamId] = useState(proposed);
  const team = teams.find(({ id }) => id === teamId) ?? teams[0];
  const roles = ROLES.filter((role) => team?.agents.some((agent) => agent.role === role));
  const [wanted, setWanted] = useState(idea.agent);
  // Another team may not have this agent, and then the owner has to say who gets it.
  const agent = [...roles, "team"].find((one) => one === wanted) ?? "";
  const [instruction, setInstruction] = useState(inOneLine(idea.change));
  const [effect, setEffect] = useState(inOneLine(idea.effect));
  const [problem, setProblem] = useState<string | null>(null);
  const companies = useAnswer(listAllCompanies).data ?? [];
  const doubts = doubtsAbout(instruction, companies);

  async function save() {
    if (!team || busy) return;
    const tooLong = [
      ["The instruction", instruction] as const,
      ["The expected effect", effect] as const,
    ].find(([, text]) => lengthOf(text.trim()) > LONGEST);
    if (tooLong) {
      setProblem(`${tooLong[0]} is too long. It can have ${LONGEST} characters.`);
      return;
    }
    onBusy(true);
    setProblem(null);
    try {
      const version = await saveVersion(idea.look_back_id, {
        lineup_id: team.id,
        agent: agent as NewVersion["agent"],
        instruction: instruction.trim(),
        expected_effect: effect.trim(),
      });
      onBusy(false);
      onSaved(version);
    } catch (error) {
      setProblem(messageOf(error));
      onBusy(false);
    }
  }

  return (
    <form
      className={css.form}
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <p className={css.lead}>
        A model wrote this idea. Please read and change it, because the agents get your text word for
        word with every question. Saving makes a new team and leaves the old one as it is. Nothing
        starts and nothing is paid.
      </p>
      <div className={css.pair}>
        <Field label="Team">
          {(field) => (
            <select
              {...field}
              // The dialog was open before the teams arrived, so the keyboard is still at its cross.
              autoFocus
              value={team?.id ?? ""}
              disabled={busy}
              onChange={(event) => {
                setTeamId(Number(event.target.value));
              }}
            >
              {teams.map(({ id, name, agents }) => (
                <option key={id} value={id}>
                  {`Team ${id}: ${name}${agents.some(({ model }) => isFake(model)) ? " (test)" : ""}`}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Who gets the instruction">
          {(field) => (
            <select
              {...field}
              required
              value={agent}
              disabled={busy}
              onChange={(event) => {
                setWanted(event.target.value);
              }}
            >
              <option value="" disabled>
                Choose who gets it
              </option>
              {[...roles, "team"].map((one) => (
                <option key={one} value={one}>
                  {whoFor(one).replace(/^the (.)/, (_, letter: string) => `The ${letter}`)}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      {team && <MadeFrom of={team.made_from} team={team.id} />}
      <Text label="Instruction" value={instruction} disabled={busy} onChange={setInstruction} />
      <div role="status" className={css.doubts}>
        {doubts.map((doubt) => (
          <p key={doubt} className={css.warn}>
            {doubt}
          </p>
        ))}
      </div>
      <Text
        label="What you expect from it"
        about="Only for you. No agent reads it."
        value={effect}
        disabled={busy}
        onChange={setEffect}
      />
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(problem)}
        </p>
      )}
      <div>
        <Button look="main" type="submit" idle={busy}>
          Save as a new team
        </Button>
      </div>
    </form>
  );
}

function Text({
  label,
  about = "One line of plain text.",
  value,
  disabled,
  onChange,
}: {
  label: string;
  about?: string;
  value: string;
  disabled: boolean;
  onChange: (text: string) => void;
}) {
  return (
    <Field label={label} hint={`${about} ${lengthOf(value.trim())} of ${LONGEST} characters.`}>
      {(field) => (
        <textarea
          {...field}
          className={`${field.className} ${css.text ?? ""}`}
          required
          value={value}
          disabled={disabled}
          onChange={(event) => {
            onChange(inOneLine(event.target.value));
          }}
        />
      )}
    </Field>
  );
}

/** It has a number now, by which the page and the chat know it. */
function Saved({ team, onClose }: { team: Lineup; onClose: () => void }) {
  // The button that was pressed is gone.
  const words = useRef<HTMLDivElement>(null);
  useEffect(() => {
    words.current?.focus();
  }, []);
  return (
    <div ref={words} tabIndex={-1} className={css.form}>
      <MadeFrom of={team.made_from} team={team.id} />
      <p>
        Nothing has started. To test it, both teams have to answer the same questions. On the page Ask,
        choose team {team.id} at “Team”, or type “use team {team.id}”. After a forecast of one team, a
        button there asks the other one the same.
      </p>
      <div className={css.buttons}>
        <ButtonLink href="/">Go to the page Ask</ButtonLink>
        <Button onClick={onClose}>Stay here</Button>
      </div>
    </div>
  );
}
