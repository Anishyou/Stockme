import type { Duel, ScoredVersion } from "../api/types";
import { capital } from "../lib/words";
import { Field } from "../ui/Field";
import { AsTable } from "./AsTable";
import { Failed } from "./Failed";
import type { Lab } from "./loadLab";
import css from "./Compare.module.css";
import { Mark } from "./Mark";
import { limitFor } from "./scale";
import { things, type Terms } from "./terms";
import { Scale, Track } from "./Track";
import { ANSWERED_BEFORE, LATER, OTHERWISE_READ, against, caution, isDecided, isSame, range, signed, type Named } from "./words";

interface Props {
  versions: ScoredVersion[];
  names: Map<string, Named>;
  first: ScoredVersion;
  second: ScoredVersion | null;
  duel: Lab["duel"];
  /** So many test versions could be chosen as the second one */
  passedOver: number;
  terms: Terms;
  /** What was just chosen, while its answer is on the way */
  wanted: { first: string | null; second: string | null };
  onChoose: (first: string, second: string | null) => void;
  onRetry: () => void;
}

/** Two versions on the events that both forecast, and what the difference is worth. */
export function Compare({ versions, names, first, second, duel, passedOver, terms, wanted, onChoose, onRetry }: Props) {
  const name = (version: ScoredVersion) => names.get(version.version)?.name ?? version.version;
  const choice = { versions, names, terms };
  const pick = (key: string | null, now: ScoredVersion | null) =>
    versions.find((version) => version.version === key)?.version ?? now?.version ?? null;
  const [one, two] = [pick(wanted.first, first), pick(wanted.second, second)];
  return (
    <section aria-label="Compare two versions" className={css.card}>
      <div className={css.choice}>
        <h2>Compare two versions</h2>
        <Choice
          {...choice}
          label="First version"
          look="first"
          value={one}
          other={two}
          onChange={(key) => {
            onChoose(key, two);
          }}
        />
        <Choice
          {...choice}
          label="Second version"
          look="second"
          value={two}
          other={one}
          onChange={(key) => {
            onChoose(one ?? first.version, key);
          }}
        />
      </div>
      {second && duel ? (
        duel.data ? (
          <Finding duel={duel.data} first={name(first)} second={name(second)} terms={terms} />
        ) : (
          <Failed what="The comparison" problem={duel.problem} onRetry={onRetry} />
        )
      ) : (
        <p className={css.none}>
          {passedOver > 0
            ? `Only one version with real models has a score so far. The comparison needs a second one that forecast the same ${terms.subject}s. You can choose a test version above, but its answers are made up.`
            : `Only one version has a score so far. The comparison needs a second one that forecast the same ${terms.subject}s.`}
        </p>
      )}
    </section>
  );
}

function Choice({
  label,
  look,
  value,
  other,
  versions,
  names,
  terms,
  onChange,
}: {
  label: string;
  look: "first" | "second";
  value: string | null;
  other: string | null;
  versions: ScoredVersion[];
  names: Map<string, Named>;
  terms: Terms;
  onChange: (version: string) => void;
}) {
  return (
    <div className={css.version}>
      <Mark look={look} />
      <Field label={label}>
        {(field) => (
          <select
            {...field}
            value={value ?? ""}
            onChange={(event) => {
              onChange(event.target.value);
            }}
          >
            {value === null && (
              <option value="" disabled>
                Choose a version
              </option>
            )}
            {versions.map(({ version, events: scored }) => (
              <option key={version} value={version} disabled={version === other}>
                {names.get(version)?.option ?? version}, {things(scored, terms)}
              </option>
            ))}
          </select>
        )}
      </Field>
    </div>
  );
}

function Finding({
  duel,
  first,
  second,
  terms,
}: {
  duel: Duel;
  first: string;
  second: string;
  terms: Terms;
}) {
  const { comparison, further_results: further, different_estimates: different } = duel;
  const later = duel.different_sessions ?? 0;
  const read = duel.different_documents ?? 0;
  const again = duel.answered_before ?? 0;
  const { mean_difference: mean, interval, shared_events: shared, clusters, verdict } = comparison;
  const limit = limitFor(mean === null ? [] : [{ mean, interval }]);
  return (
    <div className={css.finding}>
      {mean !== null && (
        <div>
          <div className={css.plot}>
            <Track mean={mean} interval={interval} limit={limit} />
          </div>
          <Scale
            left={
              <>
                {limit}
                <span className={css.end}>
                  <Mark look="first" /> First better
                </span>
              </>
            }
            middle="Equal"
            right={
              <>
                {limit}
                <span className={css.end}>
                  Second better <Mark look="second" />
                </span>
              </>
            }
          />
        </div>
      )}
      <p>
        {interval && mean !== null ? (
          isSame(interval) ? (
            `Both have the same error on every single ${terms.thing}, so there is no difference to measure.`
          ) : (
            <>
              On average, the error of the first is <strong>{against(mean)}</strong> that of the
              second. The range goes from <strong>{range(interval)}</strong>. In about 95 of 100
              cases, such a range holds the true difference.
            </>
          )
        ) : shared === 0 ? (
          different > 0 ? (
            `They share ${things(different, terms)}, but were asked about different estimates there. Only answers to the same question can be compared.`
          ) : later > 0 ? (
            `They share ${things(later, terms)}, but each time ${LATER}. Only what was forecast from the same knowledge can be compared.`
          ) : read > 0 ? (
            `They share ${things(read, terms)}, but each time ${OTHERWISE_READ}. Only what was forecast from the same knowledge can be compared.`
          ) : again > 0 ? (
            `They share ${things(again, terms)}, but each time ${ANSWERED_BEFORE}.`
          ) : (
            `The two have no scored ${terms.thing} in common, so nothing can be compared.`
          )
        ) : (
          "The mark shows the results so far. There is no range for it yet, so it can still end up on either side."
        )}
      </p>
      {/* Without a range it is no estimate but the least that it takes. */}
      {interval && further?.more != null && (
        <details className={css.note}>
          <summary>How the number of further results is worked out</summary>
          <p>
            The number of further results assumes that the difference so far is the true one, and that
            new {terms.block}s bring results like those so far. Then it gives an 80% chance of showing the
            difference. If the true one is smaller, it takes more. A single {terms.block} would not do,
            however many results it has.
          </p>
        </details>
      )}
      {isDecided(verdict) && caution(shared, terms) && <p className={css.note}>{caution(shared, terms)}</p>}
      {different > 0 && shared > 0 && (
        <p className={css.note}>
          {things(different, terms)} left out here, because the two were asked about different estimates.
        </p>
      )}
      {later > 0 && shared > 0 && (
        <p className={css.note}>
          {things(later, terms)} left out here, because {LATER}.
        </p>
      )}
      {read > 0 && shared > 0 && (
        <p className={css.note}>
          {things(read, terms)} left out here, because {OTHERWISE_READ}.
        </p>
      )}
      {again > 0 && shared > 0 && (
        <p className={css.note}>
          {things(again, terms)} left out here, because {ANSWERED_BEFORE}.
        </p>
      )}
      <AsTable
        caption={`Error of ${first} compared with ${second}`}
        head={["Measure", "Value"]}
        rows={[
          { key: "verdict", cells: ["Finding", FINDING[verdict]] },
          { key: "mean", cells: ["Difference, first minus second", mean === null ? "–" : signed(mean)] },
          {
            key: "range",
            cells: ["95% range", interval ? `${signed(interval.low)} to ${signed(interval.high)}` : "None yet"],
          },
          { key: "events", cells: [`${capital(terms.thing)}s that both forecast`, shared] },
          { key: "seasons", cells: [terms.isPrice ? `${capital(terms.block)}s` : "Seasons, counted per country", clusters] },
        ]}
      />
    </div>
  );
}

const FINDING: Record<Duel["comparison"]["verdict"], string> = {
  first_better: "First is better",
  second_better: "Second is better",
  no_clear_difference: "Undecided",
  not_enough_data: "Cannot be told yet",
};
