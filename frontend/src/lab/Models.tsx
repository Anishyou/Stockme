import { useCallback, useState } from "react";
import { isSameTopic, showLeaderboard, type Topic } from "../api/lab";
import type { Leaderboard, LeaderboardEntry } from "../api/types";
import { useVisits } from "../lib/browser";
import { usd } from "../lib/decimal";
import type { Part } from "../lib/part";
import { useAnswer } from "../lib/useAnswer";
import { capital, count, sentence } from "../lib/words";
import { modelName } from "../lib/models";
import { isFake } from "../run/lineup";
import { TestMark } from "../ui/TestBand";
import { Failed } from "./Failed";
import css from "./Models.module.css";
import { Names } from "./Names";
import { termsOf, things, type Terms } from "./terms";
import { because, caution, plain, score, size } from "./words";

interface Props {
  topic: Topic;
  /** All models that judged, whether they are on the board or not */
  everyone: Part<Leaderboard>;
  /** The models that the address names. An empty list stands for all that are real. */
  wanted: string[];
  /** Some versions have an instruction of the owner. */
  hasInstructed: boolean;
  onChoose: (models: string[]) => void;
  onRetry: () => void;
}

/** The models as judges. Only a difference that the data supports separates them. */
export function Models({ topic, everyone, wanted, hasInstructed, onChoose, onRetry }: Props) {
  return (
    <section aria-labelledby="models" className={css.models}>
      <h2 id="models">Model leaderboard</h2>
      {hasInstructed && (
        <p className={css.lead}>
          Answers of judges with an instruction of yours are left out, since they say more about the
          instruction than about the model.
        </p>
      )}
      {everyone.data ? (
        <Board topic={topic} everyone={everyone.data} wanted={wanted} onChoose={onChoose} />
      ) : (
        <Failed what="The leaderboard" problem={everyone.problem} onRetry={onRetry} />
      )}
    </section>
  );
}

/**
 * The board of the chosen models. It asks for itself, because nothing else on the page
 * depends on that choice.
 */
function useBoard(topic: Topic, everyone: Leaderboard, chosen: string[]) {
  // Each answer of the Lab brings a new topic, which mostly says the same as the one before.
  const key = JSON.stringify([topic, chosen]);
  const ask = useCallback(
    () => showLeaderboard(...(JSON.parse(key) as [Topic, string[]])),
    [key],
  );
  const some = chosen.length > 0;
  const { data, error, reload } = useAnswer(some ? ask : null, String(useVisits()));
  const board = some ? data : everyone;
  // Until the new one is there the old one stays, but faint and without its words.
  const [kept, setKept] = useState({ topic, board: everyone });
  if (board !== null && board !== kept.board) setKept({ topic, board });
  const old = isSameTopic(kept.topic, topic) ? kept.board : everyone;
  return { board: board ?? old, loading: board === null, error: some ? error : null, reload };
}

/** All of them. Always the same list, so that nothing is asked again. */
const NONE: string[] = [];

function Board({
  topic,
  everyone,
  wanted,
  onChoose,
}: Pick<Props, "topic" | "wanted" | "onChoose"> & { everyone: Leaderboard }) {
  const terms = termsOf(topic);
  const [choosing, setChoosing] = useState(false);
  const all = everyone.entries.map((entry) => entry.model).sort();
  // The answers of test models are made up, so they only show if there is nothing else.
  const real = all.filter((model) => !isFake(model));
  const usual = real.length > 0 ? real : all;
  const named = all.filter((model) => wanted.includes(model));
  const known = named.length > 0 ? named : usual;
  const unknown = wanted.filter((model) => !all.includes(model));
  const { board, loading, error, reload } = useBoard(topic, everyone, known.length < all.length ? known : NONE);
  const chosen = new Set(known);
  const alone = chosen.size === 1;
  const left = all.length - chosen.size;

  function toggle(model: string) {
    const next = all.filter((other) => (other === model ? !chosen.has(other) : chosen.has(other)));
    onChoose(String(next) === String(usual) ? [] : next);
  }

  return (
    <>
      <p className={css.lead}>
        {alone
          ? "How well the judges of each model forecast."
          : `Models as judges, only on ${terms.thing}s that all of them judged. What they read can differ between teams.`}
      </p>
      {unknown.length > 0 && (
        <p className={css.lead}>
          The address names <Names all={unknown} />, but no such model has a scored answer here.
          {named.length === 0 && all.length > 0 && (real.length > 0 && real.length < all.length ? " So this shows all real models." : " So this shows all models.")}
        </p>
      )}
      {error && loading ? (
        <Failed what="The leaderboard of these models" problem={error.message} onRetry={reload} />
      ) : all.length === 0 ? (
        <p className={css.lead}>No judge has a scored answer yet.</p>
      ) : (
        <>
          <Ranks
            // Whoever is not on the new board does not have to show until it is there.
            board={loading ? { ...board, entries: board.entries.filter(({ model }) => chosen.has(model)) } : board}
            loading={loading}
            terms={terms}
          />
          {loading ? (
            <p role="status" className={css.lead}>
              Loading the leaderboard of these models.
            </p>
          ) : (
            <Remarks board={board} some={named.length > 0 && left > 0} terms={terms} />
          )}
        </>
      )}
      {left > 0 && (
        <p className={css.lead}>
          {named.length === 0 ? (
            `${count(left, "test model is", "test models are")} left out, because their answers are made up.`
          ) : (
            <strong>{count(left, "model is", "models are")} left out of this leaderboard.</strong>
          )}
        </p>
      )}
      {all.length > 1 && (
        // Without shared events this is the way out. Once open it stays, also when that worked.
        <details
          className={css.choose}
          open={choosing || board.shared_events === 0}
          onToggle={(event) => {
            setChoosing(event.currentTarget.open);
          }}
        >
          <summary>
            Choose models ({chosen.size} of {all.length})
          </summary>
          <div role="group" aria-label="Models on the leaderboard" className={css.chips}>
            {all.map((model) => (
              <button
                key={model}
                type="button"
                aria-pressed={chosen.has(model)}
                // The board needs somebody on it.
                aria-disabled={alone && chosen.has(model)}
                title={plain(model)}
                onClick={() => {
                  if (!alone || !chosen.has(model)) toggle(model);
                }}
              >
                <bdi>{plain(modelName(model))}</bdi>
              </button>
            ))}
          </div>
          <p className={css.lead}>
            Fewer models can share more {terms.thing}s. Leaving some out because of their scores makes the rest
            look surer than they are.
          </p>
        </details>
      )}
    </>
  );
}

function Ranks({ board, loading, terms }: { board: Leaderboard; loading: boolean; terms: Terms }) {
  const { entries, shared_events: shared } = board;
  return (
    // On phones it is laid out as a grid. Browsers would then forget that it is a table.
    <table role="table" aria-labelledby="models" aria-busy={loading} className={loading ? css.loading : undefined}>
      <thead role="rowgroup">
        <tr role="row">
          <th role="columnheader" scope="col">Model</th>
          <th role="columnheader" scope="col">
            {entries.length === 1 || shared === 0
              ? "Error"
              : `Error on the ${count(shared, `shared ${terms.thing}`)}`}
          </th>
          <th role="columnheader" scope="col">{capital(terms.thing)}s judged</th>
          <th role="columnheader" scope="col">Cost per {terms.subject}</th>
        </tr>
      </thead>
      {groupsOf(board).map(({ title, entries: own }) => (
        <tbody role="rowgroup" key={title}>
          {title && (
            <tr role="row" className={css.group}>
              <th role="rowheader" scope="rowgroup" colSpan={4}>
                {title}
              </th>
            </tr>
          )}
          {own.map((entry) => (
            <Row key={entry.model} entry={entry} />
          ))}
        </tbody>
      ))}
    </table>
  );
}

/** What the board is worth, below it */
function Remarks({ board, some, terms }: { board: Leaderboard; some: boolean; terms: Terms }) {
  const { entries, shared_events: shared, not_ranked_because: why, different_estimates: different } = board;
  const apart = board.different_sessions ?? 0;
  const alone = entries.length === 1;
  const behind = entries.some((entry) => entry.standing === "behind_leader");
  const unclear = entries.reduce((sum, entry) => sum + entry.cost_unclear, 0);
  return (
    <>
      {!alone && <p className={css.lead}>{conclusion(board, some, terms)}</p>}
      {!alone && why && shared > 0 && <p className={css.lead}>{sentence(because(why, terms))}</p>}
      {behind && caution(shared, terms) && <p className={css.lead}>{caution(shared, terms)}</p>}
      {different > 0 && shared > 0 && (
        <p className={css.lead}>
          {things(different, terms)} left out here, because the models were asked about different estimates.
        </p>
      )}
      {apart > 0 && shared > 0 && (
        <p className={css.lead}>
          {things(apart, terms)} left out here, because the exchange opened or closed between the locks.
          Whoever locks later can know more.
        </p>
      )}
      {entries.some((entry) => !isFake(entry.model)) && (
        <p className={css.lead}>
          The cost is that of one judge for one {terms.subject}.{!terms.isPrice && " It covers both questions."}
          {unclear > 0 &&
            " It leaves out answers of unknown cost: a call broke off, and they may have cost more."}
        </p>
      )}
    </>
  );
}

function costOf({ model, cost_per_event_usd: cost }: LeaderboardEntry): string {
  if (isFake(model)) return "Free";
  return cost === null ? "Unknown" : usd(cost);
}

function Row({ entry }: { entry: LeaderboardEntry }) {
  const { model, mean_brier: error, forecasts, standing, behind_leader_by: behind, interval } = entry;
  const { cost_per_event_usd: cost, cost_unclear: unclear } = entry;
  return (
    <tr role="row">
      <th role="rowheader" scope="row">
        <bdi title={plain(model)}>{plain(modelName(model))}</bdi>
        {isFake(model) && (
          <>
            {" "}
            <TestMark />
          </>
        )}
        {standing === "behind_leader" && behind !== null && interval && (
          <span className={css.detail}>
            {size(behind)} above the lowest error, range {score(interval.low)} to {score(interval.high)}
          </span>
        )}
      </th>
      <td role="cell">{error === null ? "–" : score(error)}</td>
      <td role="cell">{forecasts}</td>
      <td role="cell">
        {costOf(entry)}
        {cost !== null && unclear > 0 && <span className={css.detail}>{unclear} of unknown cost</span>}
      </td>
    </tr>
  );
}

/**
 * The service puts the lowest error first. But as long as models are tied, that order is
 * chance, so inside a group they stand by name.
 */
function groupsOf(board: Leaderboard): { title: string; entries: LeaderboardEntry[] }[] {
  const byName = (some: LeaderboardEntry[]) =>
    some.toSorted((a, b) => modelName(a.model).localeCompare(modelName(b.model)));
  if (board.not_ranked_because !== null || board.entries.length === 1) {
    return [{ title: "", entries: byName(board.entries) }];
  }
  const behind = board.entries.filter((entry) => entry.standing === "behind_leader");
  const unknown = board.entries.filter((entry) => entry.standing === "not_enough_data");
  const front = board.entries.filter(
    (entry) => entry.standing !== "behind_leader" && entry.standing !== "not_enough_data",
  );
  return [
    { title: front.length > 1 ? "Too close to call" : unknown.length > 0 ? "Lowest error so far" : "Lowest error", entries: byName(front) },
    { title: "Behind by more than chance explains", entries: byName(behind) },
    { title: "Cannot be told yet", entries: byName(unknown) },
  ].filter(({ entries }) => entries.length > 0);
}

/** `some` if models were left out, since then nothing is said about all of them. */
function conclusion(board: Leaderboard, some: boolean, terms: Terms): string {
  const { entries, shared_events: shared, not_ranked_because: why, different_estimates: different } = board;
  if (entries.length === 0) return "";
  if (shared === 0) {
    const apart = board.different_sessions ?? 0;
    if (apart > 0) {
      return `All of these models judged the same ${things(apart, terms)}, but the exchange opened or closed between their locks. Whoever locks later can know more, so they cannot be compared.`;
    }
    return different > 0
      ? `All of these models judged the same ${things(different, terms)}, but they were asked about different estimates there, so they cannot be compared.`
      : `No ${terms.thing} was judged by all of these models, so they cannot be compared.`;
  }
  if (why !== null) return "It cannot be told yet which one is better.";
  const of = (standing: LeaderboardEntry["standing"]) =>
    entries.filter((entry) => entry.standing === standing).length;
  const [behind, unknown] = [of("behind_leader"), of("not_enough_data")];
  const on = `Compared on ${things(shared, terms)}. ${some ? "Of the models chosen here, " : ""}`;
  const say = (text: string) => on + (some ? text : text.charAt(0).toUpperCase() + text.slice(1));
  if (behind === entries.length - 1) return say("one is ahead of all others.");
  if (behind + unknown === 0) return say("none is shown to be better, so they stand by name.");
  const best = behind > 0 ? "any that is not behind could be the best one." : "none is shown to be better.";
  // With enough of everything this is the only reason that is left.
  const but =
    unknown > 0
      ? ` For ${count(unknown, "model")} it cannot be told yet, because the difference was exactly the same in every ${terms.block}.`
      : "";
  return `${say(best)}${but} Within a group they stand by name.`;
}
