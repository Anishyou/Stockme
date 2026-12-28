import { useEffect, useRef, useState } from "react";
import { listAllLineups } from "../api/lab";
import { saveVersion } from "../api/lookingBack";
import { listAllCompanies } from "../api/reports";
import { messageOf } from "../api/request";
import type { Idea, Lineup, NewVersion } from "../api/types";
import { useAnswer } from "../lib/useAnswer";
import { sentence } from "../lib/words";
import { ROLES } from "../run/lineup";
import { MadeFrom } from "../teams/MadeFrom";
import { teamOption } from "../teams/name";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Trouble } from "../ui/Trouble";
import { LONGEST, doubtsAbout, inOneLine, lengthOf } from "./instruction";
import css from "./TestIdea.module.css";
import { whoFor } from "./words";

/** What stands in the form */
export interface Draft {
  team: number;
  /** Whether the owner chose the team. Until then it is the one that had the idea. */
  isChosen: boolean;
  agent: string;
  instruction: string;
  effect: string;
}

export const draftOf = (idea: Idea, team: number): Draft => ({
  team,
  isChosen: false,
  agent: idea.agent,
  instruction: inOneLine(idea.change),
  effect: inOneLine(idea.effect),
});

/**
 * From an idea to a new version of a team. The owner reads and changes every word, and only what
 * stands here when they press Save is stored.
 */
export function TestIdea({
  idea,
  draft,
  onDraft,
  onSaved,
  onClose,
}: {
  idea: Idea;
  /** Kept outside, so that closing the form loses nothing that was typed */
  draft: Draft;
  onDraft: (draft: Draft) => void;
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
          draft={draft}
          onDraft={onDraft}
          busy={busy}
          onBusy={setBusy}
          onClose={onClose}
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

/** Nobody gets a dropped team without choosing it. The one that it was made from is the closest. */
function whichOf(teams: Lineup[], { team, isChosen }: Draft): Lineup | undefined {
  const own = teams.find(({ id }) => id === team);
  if (own && (isChosen || !own.dropped)) return own;
  const others = teams.filter((one) => !one.dropped);
  return others.find(({ id }) => id === own?.made_from?.lineup_id) ?? others[0] ?? teams[0];
}

function Form({
  idea,
  teams,
  draft,
  onDraft,
  busy,
  onBusy,
  onSaved,
  onClose,
}: {
  idea: Idea;
  teams: Lineup[];
  draft: Draft;
  onDraft: (draft: Draft) => void;
  busy: boolean;
  onBusy: (busy: boolean) => void;
  onSaved: (team: Lineup) => void;
  onClose: () => void;
}) {
  const { instruction, effect } = draft;
  const team = whichOf(teams, draft);
  const roles = ROLES.filter((role) => team?.agents.some((agent) => agent.role === role));
  // With judges alone, the whole team is the judges.
  const choices: string[] = roles.length > 1 ? [...roles, "team"] : roles;
  // Another team may not have this agent, and then the owner has to say who gets it.
  const agent = choices.length === 1 ? roles[0] : choices.find((one) => one === draft.agent);
  const [problem, setProblem] = useState<string | null>(null);
  const form = useRef<HTMLFormElement>(null);
  const companies = useAnswer(listAllCompanies).data ?? [];
  const doubts = doubtsAbout(instruction, companies);

  function edit(change: Partial<Draft>) {
    setProblem(null);
    onDraft({ ...draft, ...change });
  }

  async function save() {
    if (!team || busy) return;
    const wrong = !agent
      ? { field: "agent", text: "Choose who gets the instruction first." }
      : (whatIsWrong("instruction", instruction) ?? whatIsWrong("effect", effect));
    if (wrong) {
      setProblem(wrong.text);
      form.current?.querySelector<HTMLElement>(`[name=${wrong.field}]`)?.focus();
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
      ref={form}
      className={css.form}
      // The browser would take a field with nothing but spaces for filled in.
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <p>
        <strong>Read this text before you save.</strong> A model wrote it after it saw a result. The
        agents get your text word for word with every question.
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
                edit({ team: Number(event.target.value), isChosen: true });
              }}
            >
              {teams.map((one) => (
                <option key={one.id} value={one.id}>
                  {teamOption(one)}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Who gets the instruction">
          {(field) => (
            <select
              {...field}
              name="agent"
              required
              value={agent ?? ""}
              disabled={busy}
              onChange={(event) => {
                edit({ agent: event.target.value });
              }}
            >
              <option value="" disabled>
                Choose who gets it
              </option>
              {choices.map((one) => (
                <option key={one} value={one}>
                  {whoFor(one).replace(/^the (.)/, (_, letter: string) => `The ${letter}`)}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      {team?.made_from && (
        <div className={css.kept}>
          <p>The new team keeps what team {team.id} was told already:</p>
          <MadeFrom of={team.made_from} team={team.id} />
        </div>
      )}
      <Text
        label="Instruction"
        name="instruction"
        about="Plain text without line breaks."
        value={instruction}
        disabled={busy}
        onChange={(text) => {
          edit({ instruction: text });
        }}
      />
      <div role="status" className={css.doubts}>
        {doubts.map((doubt) => (
          <p key={doubt} className={css.warn}>
            {doubt}
          </p>
        ))}
      </div>
      <Text
        label="What you expect from it"
        name="effect"
        about="A model wrote this too. Only for you, no agent reads it."
        value={effect}
        disabled={busy}
        onChange={(text) => {
          edit({ effect: text });
        }}
      />
      <p className={css.quiet}>
        Saving makes a new team and leaves team {team?.id} as it is. Nothing starts and nothing costs
        money now. For the test, each question is asked twice, once for each team.
      </p>
      {problem && (
        <p role="alert" className={css.problem}>
          {sentence(problem)}
        </p>
      )}
      <div className={css.buttons}>
        <Button look="main" type="submit" idle={busy}>
          Save as a new team
        </Button>
        <Button idle={busy} onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

const TEXTS = {
  instruction: { empty: "Write the instruction first.", name: "The instruction" },
  effect: { empty: "Write what you expect from it first.", name: "The expected effect" },
};

function whatIsWrong(field: keyof typeof TEXTS, text: string) {
  const { empty, name } = TEXTS[field];
  if (!text.trim()) return { field, text: empty };
  return lengthOf(text.trim()) > LONGEST
    ? { field, text: `${name} is too long. It can have ${LONGEST} characters.` }
    : null;
}

function Text({
  label,
  name,
  about,
  value,
  disabled,
  onChange,
}: {
  label: string;
  name: keyof typeof TEXTS;
  about: string;
  value: string;
  disabled: boolean;
  onChange: (text: string) => void;
}) {
  return (
    <Field label={label} hint={`${about} ${lengthOf(value.trim())} of ${LONGEST} characters.`}>
      {(field) => (
        <textarea
          {...field}
          name={name}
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
        Nothing has started. To test it, both teams have to answer the same questions, so each question
        costs two forecasts. On the page Ask, choose team {team.id} at “Team”, or type “use team {team.id}”.
        After a forecast by one team, a button there asks the other team the same.
      </p>
      <div className={css.buttons}>
        <ButtonLink href="/">Go to the page Ask</ButtonLink>
        <Button onClick={onClose}>Stay here</Button>
      </div>
    </div>
  );
}
