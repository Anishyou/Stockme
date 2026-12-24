import type { ApiError } from "../api/request";
import type { SubjectKind, Voice, WhoSaysWhat as Said } from "../api/types";
import { chanceText } from "../lib/decimal";
import { count } from "../lib/words";
import { aloneLink } from "../run/address";
import { shortModel } from "../run/lineup";
import { ButtonLink } from "../ui/ButtonLink";
import { ExternalLink } from "../ui/ExternalLink";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import type { Version } from "./versions";
import css from "./WhoSaysWhat.module.css";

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
  const agents = answered[0]?.agents.version ?? null;
  const another = otherShown(shown, versions, agents);
  const first = answered.find((said) => said.one_model.can_ask);
  return (
    <section aria-label="Who says what" className={css.voices}>
      <h2>
        Who says what {answered.every((said) => said.made_up) && <TestMark />}
      </h2>
      {another && <p className={css.another}>{another}</p>}
      {answered.map((said) => (
        <div key={said.question} className={css.question}>
          {answered.length > 1 && (
            <h3>{said.question === "eps_beat" ? "Does it beat the estimate?" : `Does the share beat the ${index}?`}</h3>
          )}
          <ul>
            {VOICES.map((voice) => (
              <Row
                key={voice}
                said={said}
                voice={voice}
                // One run answers both questions about a report, so one button is enough.
                ask={voice === "one_model" && said === first ? aloneLink(kind, id) : null}
              />
            ))}
          </ul>
          <p className={css.text}>
            {said.answer !== null && `The answer was ${said.answer ? "yes" : "no"}. `}
            {said.text}
          </p>
        </div>
      ))}
    </section>
  );
}

/** The page can show another team than the one that is compared here. Then it has to say so. */
function otherShown(shown: Version, versions: Version[], agents: string | null): string | null {
  if (agents === null || shown.key === agents) return null;
  const ours = versions.find((version) => version.key === agents)?.label ?? "the first team that locked";
  const large = shown.alone ? `${shown.label}, one model alone` : shown.label;
  return `The rest of this page shows ${large}. Here, our agents are always ${ours}, because it locked first.`;
}

function Row({ said, voice, ask }: { said: Said; voice: Voice; ask: string | null }) {
  const { chance, counts, note, off_by } = said[voice];
  const market = voice === "polymarket" ? said.polymarket.market : null;
  const model = voice === "one_model" ? said.one_model.model : null;
  const isClosest = said.closest.includes(voice);
  return (
    <li className={`${css[voice] ?? ""} ${chance === null ? (css.silent ?? "") : ""}`}>
      <span className={css.name}>
        {NAMES[voice]}
        {model && (
          <bdi className={css.model} title={model}>
            {shortModel(model)}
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
        {off_by !== null && (
          <p>
            {off_by} {off_by === 1 ? "point" : "points"} away
            {isClosest && (
              <strong className={css.closest}>
                {said.closest.length > 1 ? "Equally close" : "Closest"}
              </strong>
            )}
          </p>
        )}
        {note && <p>{note}</p>}
        {voice === "one_model" && said.one_model.others > 0 && (
          <p>
            {count(said.one_model.others, "other model")} answered alone.{" "}
            <a href={said.question === "closes_above" ? "/lab?question=closes_above" : "/lab"}>The Lab shows each.</a>
          </p>
        )}
        {market?.url && (
          <p>
            <ExternalLink address={market.url}>{market.question ?? "Look at the market"}</ExternalLink>
          </p>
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
