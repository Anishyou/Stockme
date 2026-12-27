import type { ApiError } from "../api/request";
import type { SubjectKind, Voice, WhoSaysWhat as Said } from "../api/types";
import { chanceText } from "../lib/decimal";
import { count } from "../lib/words";
import { modelName } from "../lib/models";
import { aloneLink } from "../run/address";
import { MadeFrom } from "../teams/MadeFrom";
import { ButtonLink } from "../ui/ButtonLink";
import { ExternalLink } from "../ui/ExternalLink";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import type { Version } from "./versions";
import css from "./WhoSaysWhat.module.css";
import { shortOf } from "./words";

const VOICES: Voice[] = ["agents", "polymarket", "one_model"];
const NAMES: Record<Voice, string> = {
  agents: "Our agents",
  polymarket: "Polymarket",
  one_model: "One model alone",
};

interface Props {
  kind: SubjectKind;
  id: number;
  voices: { data: Said[] | null; error: ApiError | null; reload: () => void };
  versions: Version[];
  /** The one whose number stands large on the page */
  shown: Version;
  /** The index of the second question about a report */
  index?: string;
}

/**
 * Our agents, Polymarket and one model alone on the same question, and later who was closest.
 * It is always about the first team that locked, whichever team the rest of the page shows.
 */
export function WhoSaysWhat({ kind, id, voices: { data, error, reload }, versions, shown, index = "" }: Props) {
  // As long as nobody has said anything, the page has better words for it.
  const answered = data?.filter((said) => said.agents.chance !== null || said.one_model.chance !== null);
  if (!data && error) return <Trouble what="Who says what" error={error} onRetry={reload} />;
  if (!answered?.length) return null;
  const first = answered.find((said) => said.one_model.can_ask);
  const isTest = answered.every((said) => said.made_up);
  const others = answered.map((said) => otherShown(shown, versions, said));
  // Those that this part is about, but not the rest of the page, which shows its own.
  const ours = answered.map((said) => said.agents.version);
  const elsewhere = versions.filter((version) => version !== shown && ours.includes(version.key));
  const forAll = others.every((text) => text === others[0]);
  return (
    <section aria-label="Who says what" className={css.voices}>
      <h2>
        Who says what {isTest && <TestMark />}
      </h2>
      {forAll && others[0] && <p className={css.another}>{others[0]}</p>}
      {elsewhere.map(({ run }) => (
        <MadeFrom key={run.lineup_id} of={run.made_from} team={run.lineup_id} />
      ))}
      {answered.map((said, place) => (
        <div key={said.question} className={css.question}>
          {answered.length > 1 && (
            <h3>
              {said.question === "eps_beat" ? "Does it beat the estimate?" : `Does the share beat the ${index}?`}{" "}
              {/* Real agents can have answered one question, and only fake ones the other. */}
              {!isTest && said.made_up && <TestMark />}
            </h3>
          )}
          {!forAll && others[place] && <p className={css.another}>{others[place]}</p>}
          <ul>
            {VOICES.map((voice) => (
              <Row
                key={voice}
                said={said}
                voice={voice}
                // One run answers both questions about a report, so one button is enough.
                ask={voice === "one_model" && said === first ? aloneLink(kind, id) : null}
                // The rules are the same for both questions, so they stand here once.
                again={answered.slice(0, place).some((other) => other[voice].note === said[voice].note)}
              />
            ))}
          </ul>
          {(said.polymarket.chance !== null || said.one_model.chance !== null) && (
            <p className={css.text}>{said.text}</p>
          )}
        </div>
      ))}
    </section>
  );
}

/** The page can show another team than the one that is compared here. Then it has to say so. */
function otherShown(shown: Version, versions: Version[], { agents: { version }, made_up }: Said): string | null {
  if (version == null || shown.key === version) return null;
  const ours = versions.find(({ key }) => key === version)?.label ?? "the first team that locked";
  const large = shown.alone ? `${shown.label}, one model alone` : shown.label;
  // A real team counts before every test, whenever the test locked.
  const why = made_up ? "the first to lock. Only fake agents have answered this so far" : "the first real team to lock";
  return `The rest of this page shows ${large}. Here, our agents are always ${ours}, because it was ${why}.`;
}

const sentencesIn = (text: string) => text.split(/(?<=\.) /);

/**
 * One short line about what a row lacks, and the whole reason with its rules if that is more.
 * Why an answer does not count is never only behind the button.
 */
function lineOf(said: Said, voice: Voice): { line: string; why: string | null } {
  const { chance, counts, note } = said[voice];
  if (!note) return { line: "", why: null };
  const all = sentencesIn(note);
  const status = voice === "one_model" ? said.one_model.status : null;
  let line = all[0] ?? "";
  if (chance === null) {
    // One that answered too late says so itself.
    if (status === "none" && /^No model/.test(note)) line = said.one_model.can_ask ? "Not asked yet." : "Not asked.";
    if (status === "other_question") line = "Asked about another estimate or index.";
    const { market } = said.polymarket;
    if (voice === "polymarket" && said.made_up && said.question !== "beats_index" && (market?.status ?? "not_asked") === "not_asked") {
      line = "Not looked up for test runs.";
    }
  } else if (!counts) {
    const until = all.findIndex((sentence) => /not count/.test(sentence));
    line = all.slice(0, until + 1 || 1).join(" ");
  }
  return { line, why: note === line ? null : note };
}

function Row({
  said,
  voice,
  ask,
  again,
}: {
  said: Said;
  voice: Voice;
  ask: string | null;
  /** Its reason stands with the question above already. */
  again: boolean;
}) {
  const { chance, counts, off_by } = said[voice];
  const { line, why } = lineOf(said, voice);
  const market = voice === "polymarket" ? said.polymarket.market : null;
  const model = voice === "one_model" ? said.one_model.model : null;
  const isClosest = said.closest.includes(voice);
  return (
    <li className={`${css[voice] ?? ""} ${chance === null ? (css.silent ?? "") : ""}`}>
      <span className={css.name}>
        {NAMES[voice]}
        {model && (
          <bdi className={css.model} title={model}>
            {modelName(model)}
          </bdi>
        )}
      </span>
      {chance !== null && (
        <>
          <span className={`${css.lane ?? ""} ${counts ? "" : (css.aside ?? "")}`} aria-hidden="true">
            <span style={{ width: `${Number(chance) * 100}%` }} />
          </span>
          <strong className={css.chance}>{chanceText(chance)}</strong>
        </>
      )}
      <div className={css.more}>
        {off_by !== null && said.answer !== null && (
          <p>
            {shortOf(off_by, said.answer)}
            {isClosest && (
              <strong className={css.closest}>
                {said.closest.length > 1 ? "Equally close" : "Closest"}
              </strong>
            )}
          </p>
        )}
        {line && (
          <div className={css.said}>
            <p>{line}</p>
            {why && !again && (
              <details className={css.why}>
                <summary>
                  Why<span className="unseen">: {NAMES[voice]}</span>
                </summary>
                <p>{why}</p>
              </details>
            )}
          </div>
        )}
        {voice === "one_model" && said.one_model.others > 0 && (
          <p>
            {count(said.one_model.others, "other model")} answered alone.{" "}
            <a href={`/lab?question=${said.question}`}>The Lab shows each.</a>
          </p>
        )}
        {market?.url && (
          <div>
            <ExternalLink address={market.url}>{market.question ?? "Look at the market"}</ExternalLink>
          </div>
        )}
        {ask && (
          <div className={css.ask}>
            <ButtonLink look="outline" href={ask}>
              Ask {said.one_model.answered.length > 0 ? "another" : "one"} model alone
            </ButtonLink>
            <span>First you see what it costs. Nothing starts by itself.</span>
          </div>
        )}
      </div>
    </li>
  );
}
