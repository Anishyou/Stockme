import type { Beside as Line, BesideAll } from "../api/types";
import type { Part } from "../lib/part";
import { capital, count, sentence } from "../lib/words";
import { modelName } from "../lib/models";
import { isFake } from "../run/lineup";
import { MadeFrom } from "../teams/MadeFrom";
import { TestMark } from "../ui/TestBand";
import css from "./Beside.module.css";
import { Failed } from "./Failed";
import { things, type Terms } from "./terms";
import { ENOUGH, SOLID, against, because, caution, isDecided, isSame, needed, range, score, type Named } from "./words";

interface Props {
  beside: Part<BesideAll>;
  named: Named | undefined;
  /** There is another version that could be looked at. */
  hasOthers: boolean;
  terms: Terms;
  onRetry: () => void;
}

/** With so many, one that looks better or worse by luck alone is to be expected. */
const MANY = 3;

/** The service gives no range for results from fewer seasons or months than this. */
const BLOCKS = 3;

/**
 * One version against everybody else who answered the same. Each box has its own events, so
 * the errors of one box belong together, and never those of two boxes.
 */
export function Beside({ beside, named, hasOthers, terms, onRetry }: Props) {
  const { data } = beside;
  const alone = data?.version.one_model != null;
  const models = data?.beside.filter(({ who }) => who === "one_model") ?? [];
  return (
    <section aria-labelledby="beside" className={css.beside}>
      <div>
        <h2 id="beside">{alone ? "This model against the others" : "Our agents against the others"}</h2>
        <p className={css.lead}>
          About <bdi>{named?.name}</bdi>, on the {terms.thing}s that both answered. The lower error is
          better.{hasOthers && " You can choose another version below."}
        </p>
        {data && <MadeFrom of={data.version.made_from} team={data.version.lineup_id} />}
      </div>
      {data ? (
        <ul className={css.boxes}>
          {data.beside.map((line) => (
            <Box
              key={line.other?.version ?? line.who}
              line={line}
              alone={alone}
              isTwin={models.filter(({ other }) => other?.one_model === line.other?.one_model).length > 1}
              many={line.who === "one_model" && models.length >= MANY}
              terms={terms}
            />
          ))}
          {models.length === 0 && !alone && (
            <li className={css.box}>
              <h3>One model alone</h3>
              <p>
                No model alone has a scored forecast yet. You can ask one on the page of a {terms.subject},
                best right after the agents.
              </p>
            </li>
          )}
        </ul>
      ) : (
        <Failed what="The comparison with the others" problem={beside.problem} onRetry={onRetry} />
      )}
    </section>
  );
}

function Box({
  line,
  alone,
  isTwin,
  many,
  terms,
}: {
  line: Line;
  alone: boolean;
  /** The same model stands here twice, so its team has to be named as well. */
  isTwin: boolean;
  many: boolean;
  terms: Terms;
}) {
  const { who, other, mean_errors: errors } = line;
  const ours = alone ? "This model" : "Our agents";
  const name = who === "base_rate" ? terms.baseName : who === "polymarket" ? "Polymarket" : "One model alone";
  const model = other?.one_model;
  return (
    <li className={css.box}>
      <h3>
        {name}{" "}
        {who === "base_rate" && <small>{terms.baseIs}</small>}
        {who === "polymarket" && <small>Its price right after our lock</small>}
        {model && (
          <bdi title={model}>
            {modelName(model)}
            {isTwin && `, team ${other.lineup_id}, prompt ${other.prompt_version}`}
          </bdi>
        )}
        {model && isFake(model) && <TestMark />}
      </h3>
      {errors && (
        <dl className={isDecided(line.comparison.verdict) ? "" : css.open}>
          <Bar name={ours} value={errors.version} of={errors} look={css.ours} />
          <Bar name={name} value={errors.other} of={errors} look={css.theirs} />
        </dl>
      )}
      <p>{finding(line, ours, name, terms)}</p>
      <details>
        <summary>
          How this is worked out<span className="unseen">: {name} {model && modelName(model)}</span>
        </summary>
        <Working line={line} ours={ours} name={name} many={many} terms={terms} />
      </details>
    </li>
  );
}

/** Both bars of a box share one scale, which goes at least as far as a coin flip. */
function Bar({
  name,
  value,
  of,
  look,
}: {
  name: string;
  value: number;
  of: { version: number; other: number };
  look: string | undefined;
}) {
  return (
    <div className={look}>
      <dt>{name}</dt>
      <dd>
        <span className={css.lane} aria-hidden="true">
          <span style={{ width: `${(value / Math.max(0.25, of.version, of.other)) * 100}%` }} />
        </span>
        <strong>{score(value)}</strong>
      </dd>
    </div>
  );
}

/** The one sentence of a box. It never says more than the results allow. */
function finding({ comparison, left_out }: Line, ours: string, name: string, terms: Terms): string {
  const { verdict, shared_events: shared, clusters, no_interval_because: why } = comparison;
  const were = ours === "Our agents" ? "were" : "was";
  const [only] = left_out;
  if (shared === 0) {
    return only && left_out.length === 1
      ? sentence(only.text)
      : `There is no ${terms.thing} yet that both answered.`;
  }
  const on = things(shared, terms);
  // The first claim on the page, so what weakens it does not wait behind the button.
  const care = caution(shared, terms) && ` Fewer than ${SOLID}, so take this with some care.`;
  if (verdict === "first_better") return `${ours} ${were} better, on ${on}.${care}`;
  if (verdict === "second_better") return `${name} was better, on ${on}.${care}`;
  if (verdict === "no_clear_difference") return `Undecided after ${on}: it could be chance.`;
  if (shared < ENOUGH) return `Too few results: ${on}, and it takes at least ${ENOUGH}.`;
  return clusters < BLOCKS
    ? `Too early to say: ${on}, but only from ${count(clusters, terms.block)}, and it takes at least ${BLOCKS}.`
    : `Too early to say: ${sentence(because(why ?? "there is no range yet", terms).replace(/^Every/, "every"))}`;
}

/** Everything that somebody needs to judge the sentence, and every limit of it */
function Working({
  line,
  ours,
  name,
  many,
  terms,
}: {
  line: Line;
  ours: string;
  name: string;
  many: boolean;
  terms: Terms;
}) {
  const { who, comparison, further_results: further, left_out } = line;
  const { mean_difference: mean, interval, shared_events: shared, no_interval_because: why, verdict } = comparison;
  return (
    <div className={css.working}>
      {who === "base_rate" && <p>{terms.isPrice ? PRICE_ONLY : BASE_RATE}</p>}
      {who === "polymarket" && <p>Polymarket’s price counts as its chance. It is saved right after our lock.</p>}
      {who === "one_model" && <p>One model that reads the same documents, without analysts, debate or other judges.</p>}
      {shared > 0 && (
        <p>
          Both errors are the average over the same {things(shared, terms)}. The other boxes are about
          other {terms.thing}s, so an error here cannot be compared with one there.
        </p>
      )}
      {mean !== null && (
        <p>
          {interval && isSame(interval)
            ? `Both have the same error on every single ${terms.thing}.`
            : `The error of ${ours === "Our agents" ? "our agents" : "this model"} is ${against(mean)} that of ${who === "base_rate" ? terms.base : who === "polymarket" ? name : name.toLowerCase()}.`}{" "}
          {interval && !isSame(interval)
            ? `The 95% range is ${range(interval)}: in about 95 of 100 cases, such a range holds the true difference.`
            : why && sentence(because(why, terms))}
        </p>
      )}
      {further?.more != null && (
        <p>
          {interval
            ? `${needed(further.more, terms)} That assumes that the difference so far is the true one.`
            : `It takes at least ${count(further.more, "more result", "more results")}.`}
        </p>
      )}
      {isDecided(verdict) && caution(shared, terms) && <p>{caution(shared, terms)}</p>}
      {many && <p>With several models here, about one in 20 looks better or worse by luck alone.</p>}
      {left_out.length > 0 && (
        <>
          <p>Left out:</p>
          <ul>
            {left_out.map(({ reason, events, text }) => (
              <li key={reason}>
                {things(events, terms)}. {sentence(capital(text))}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

const BASE_RATE =
  "The past average knows only how often the answer was yes in that country. It starts at 50% and learns from each result.";
const PRICE_ONLY =
  "The price alone is a plain calculation. It knows the last close before the lock, how much the share usually moves in a day and how many days are left. It reads no news.";
