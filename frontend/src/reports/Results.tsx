import type { EarningsEvent, Question, Result } from "../api/types";
import { showMoment } from "../lib/dates";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./Band.module.css";
import { newest } from "./results";
import { factsOf } from "./words";

interface Props {
  event: EarningsEvent;
  results: Result[];
  /** The report time has passed */
  out: boolean;
  onRecord: (question: Question) => void;
}

/** What is recorded, who says so, and what it was before each correction. */
export function Results({ event, results, out, onRecord }: Props) {
  const questions: [Question, string][] = [
    ["eps_beat", "Reported earnings per share"],
    ["beats_index", `First session against the ${event.company.home_index}`],
  ];
  return (
    <section aria-label="Results" className={css.block}>
      <h2>Results</h2>
      {!out && (
        <p className={css.lead}>
          They can be recorded once the report is out, after {showMoment(event.report_at)}.
        </p>
      )}
      <div>
        {questions.map(([question, title]) => {
          const current = newest(results, question);
          const before = results.filter((r) => r.question === question && r !== current);
          return (
            <div key={question} className={css.item}>
              <div>
                <h3>{title}</h3>
                {current ? (
                  <Entry result={current} />
                ) : (
                  <p className={css.lead}>Not recorded{out ? " yet" : ""}</p>
                )}
                {before.length > 0 && (
                  <details>
                    <summary>Corrected {before.length === 1 ? "once" : count(before.length, "time")}</summary>
                    <ol className={css.history}>
                      {before
                        .sort((a, b) => b.number - a.number)
                        .map((result) => (
                          <li key={result.id}>
                            <Entry result={result} />
                          </li>
                        ))}
                    </ol>
                  </details>
                )}
              </div>
              {(out || current) && (
                <Button
                  aria-label={`${current ? "Correct" : "Record"}: ${title}`}
                  onClick={() => {
                    onRecord(question);
                  }}
                >
                  {current ? "Correct it" : "Record it"}
                </Button>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Entry({ result }: { result: Result }) {
  return (
    <>
      <p className={css.fact}>{factsOf(result)}</p>
      {result.reason && (
        <p className={css.fact}>
          Corrected, because: <bdi>{result.reason}</bdi>
        </p>
      )}
      <p className={css.small}>
        <ExternalLink address={result.source_url}>{result.source_url}</ExternalLink>
        <br />
        Recorded {showMoment(result.recorded_at)}
      </p>
    </>
  );
}
