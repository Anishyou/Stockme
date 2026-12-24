import { useState } from "react";
import { Field } from "../ui/Field";
import card from "./InvestPage.module.css";
import { euro, LEAST, mayLose, MOST, readAmount, type Setup } from "./money";
import { LIMITS, type Style } from "./samples";
import { SampleTag } from "./SampleTag";
import css from "./SetupForm.module.css";

const STYLES: { style: Style; name: string; about: string }[] = [
  { style: "short", name: "Short term", about: "Days to weeks, around a report" },
  { style: "long", name: "Long term", about: "A year or more" },
];

/** Amount, style and the largest acceptable loss. Each change shows at once in the plan. */
export function SetupForm({
  setup,
  onChange,
}: {
  setup: Setup;
  onChange: (change: Partial<Setup>) => void;
}) {
  const [typed, setTyped] = useState(String(setup.amount));
  const read = readAmount(typed);
  const problem = "problem" in read ? read.problem : null;

  return (
    <section aria-labelledby="set-up" className={card.card}>
      <div className={card.head}>
        <h2 id="set-up">Set up</h2>
        <SampleTag />
      </div>
      <Field
        label="Play money, in euros"
        hint={
          problem === null
            ? `From ${euro(LEAST)} to ${euro(MOST)}`
            : `${problem} The sample stays at ${euro(setup.amount)}.`
        }
      >
        {(field) => (
          <input
            {...field}
            className={`${field.className} ${problem === null ? "" : (css.wrong ?? "")}`}
            aria-invalid={problem !== null}
            inputMode="numeric"
            autoComplete="off"
            spellCheck={false}
            value={typed}
            onChange={(event) => {
              const text = event.target.value;
              setTyped(text);
              const now = readAmount(text);
              if ("amount" in now && now.amount !== setup.amount) onChange(now);
            }}
          />
        )}
      </Field>
      <fieldset className={css.group}>
        <legend>For how long</legend>
        <div className={css.styles}>
          {STYLES.map(({ style, name, about }) => (
            <label key={style} className={css.choice}>
              <input
                type="radio"
                name="style"
                checked={setup.style === style}
                onChange={() => {
                  onChange({ style });
                }}
              />
              <span>
                <strong>{name}</strong>
                <span className={css.about}>{about}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset className={css.group} aria-describedby="no-guarantee">
        <legend>Largest loss you accept</legend>
        <div className={css.limits}>
          {LIMITS.map((limit) => (
            <label key={limit} className={css.choice}>
              <input
                type="radio"
                name="limit"
                checked={setup.limit === limit}
                onChange={() => {
                  onChange({ limit });
                }}
              />
              <span>
                <strong>{limit}%</strong>
                <span className={css.about}>{euro(mayLose({ ...setup, limit }))}</span>
              </span>
            </label>
          ))}
        </div>
        <p id="no-guarantee" className={css.note}>
          At this limit, the agents would stop buying and ask you to sell. It is no guarantee:
          prices can jump past it overnight.
        </p>
      </fieldset>
    </section>
  );
}
