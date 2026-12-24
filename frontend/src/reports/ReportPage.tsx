import { useEffect, useRef, useState } from "react";
import type { EarningsEvent, Question } from "../api/types";
import { showMoment } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { sentence } from "../lib/words";
import { isFake, modelsOf, shortModel } from "../run/lineup";
import { Button } from "../ui/Button";
import { ButtonLink } from "../ui/ButtonLink";
import { runLink, writeVersion } from "./address";
import { Arguments } from "./Arguments";
import band from "./Band.module.css";
import { Collect } from "./Collect";
import { Facts } from "./Facts";
import { Answer, SecondAnswer } from "./Forecast";
import { Outcome, type Judged } from "./Outcome";
import { ChangeReportDialog } from "./ReportDialog";
import css from "./ReportPage.module.css";
import { ResultDialog } from "./ResultDialog";
import { Results } from "./Results";
import { Runs } from "./Runs";
import { useReport } from "./useReport";
import { estimateFor } from "./results";
import type { Version } from "./versions";
import { deed, expectation, notScored, outcome } from "./words";

/** One report of a company: the forecast before it, and whether we were right after it. */
export function ReportPage({ id, version: first }: { id: number; version: string | null }) {
  const [wanted, setWanted] = useState(first);
  const [dialog, setDialog] = useState<"report" | Question | null>(null);
  const page = useReport(id, wanted);
  const { data, error, out, version, eps, index, running } = page;
  const event = data?.event;
  const name = event ? `${event.company.name}, ${event.period}` : "Report";
  useEffect(() => {
    document.title = `${name} · Stockme`;
  }, [name]);

  // The button that opened the form is gone once nothing is missing any more. Then the
  // keyboard goes on from the headline, which says how it ended.
  const headline = useRef<HTMLHeadingElement>(null);
  /** What the page knew when a result was sent */
  const before = useRef<typeof data>(null);
  useEffect(() => {
    if (!before.current || before.current === data || dialog !== null) return;
    before.current = null;
    if (document.activeElement === document.body) headline.current?.focus();
  }, [data, dialog]);

  if (!data || !event) {
    const missing = error?.status === 404;
    return (
      <main className={css.alone}>
        <h1>{missing ? "There is no such report" : error ? "The report cannot be shown" : "Loading the report"}</h1>
        {error && !missing && <p role="alert">{sentence(error.message)}</p>}
        {error && <a href="/reports">All reports</a>}
      </main>
    );
  }

  const main = eps.forecast ? eps : index;
  const indexName = main.forecast?.index_name ?? event.company.home_index;
  const close = () => {
    setDialog(null);
  };
  // Of every version, not only of the one on the page
  const locks = data.runs.flatMap((run) => (run.counts_for.length > 0 ? (run.locked_at ?? []) : []));

  return (
    <main className={css.page}>
      {error && (
        <p role="status" className={css.offline}>
          {sentence(error.message)} What stands here may be out of date.
        </p>
      )}
      <section aria-label="Forecast" className={css.top}>
        <div className={css.words}>
          <p className={css.where}>
            <a href="/reports">All reports</a>
            <span>{name}</span>
          </p>
          <h1 ref={headline} tabIndex={-1}>
            {title(event, main, eps, index, out, indexName)}
          </h1>
          <p className={css.lead}>{lead(event, main, out)}</p>
          <Notes main={main} version={version} />
          {data.versions.length > 1 && version && (
            <Versions
              versions={data.versions}
              shown={version}
              onChoose={(next) => {
                setWanted(next);
                writeVersion(id, next);
              }}
            />
          )}
          <NextStep
            event={event}
            out={out}
            running={running?.id ?? null}
            eps={eps}
            index={index}
            onRecord={setDialog}
          />
          {eps.forecast && index.forecast && (
            <SecondAnswer
              forecast={index.forecast}
              index={index.forecast.index_name ?? event.company.home_index}
              result={index.result}
            />
          )}
        </div>
        {main.forecast && (
          <div className={css.answer}>
            <Answer
              // Another lineup arrives as a new number.
              key={version?.key}
              forecast={main.forecast}
              index={indexName}
              market={main.forecast.question === "eps_beat" ? page.market : null}
              gaveUp={page.gaveUp}
            />
          </div>
        )}
      </section>
      <Outcome event={event} eps={eps} index={index} />
      {version && <Arguments key={version.run.id} run={version.run} />}
      <div className={band.band}>
        <div className={band.column}>
          <Results event={event} results={data.results} out={out} onRecord={setDialog} />
          <Runs event={event} runs={data.runs} out={out} />
        </div>
        <div className={band.column}>
          <Facts
            event={event}
            out={out}
            onChange={() => {
              setDialog("report");
            }}
          />
          <Collect company={event.company} sources={page.sources} out={out} onDone={page.reload} />
        </div>
      </div>
      {dialog === "report" && (
        <ChangeReportDialog
          event={event}
          used={data.runs.length > 0 || data.results.length > 0}
          locks={locks}
          onChanged={() => {
            page.reload();
            close();
          }}
          onClose={close}
        />
      )}
      {(dialog === "eps_beat" || dialog === "beats_index") && (
        <ResultDialog
          event={event}
          question={dialog}
          current={(dialog === "eps_beat" ? eps : index).result}
          forecast={(dialog === "eps_beat" ? eps : index).forecast}
          onNews={() => {
            before.current = data;
            page.reload();
          }}
          onClose={close}
        />
      )}
    </main>
  );
}

function title(
  event: EarningsEvent,
  main: Judged,
  eps: Judged,
  index: Judged,
  out: boolean,
  indexName: string,
): string {
  const { name } = event.company;
  if (main.forecast) {
    return out || main.result
      ? outcome(name, main.forecast, main.result, indexName)
      : expectation(name, main.forecast, indexName);
  }
  if (!out) return event.eps_estimate ? `Will ${name} beat?` : `Will ${name} beat the ${indexName}?`;
  if (eps.result) {
    return `${name} ${deed(eps.result, estimateFor(event, null, eps.result), "")}`;
  }
  return index.result ? `${name} ${deed(index.result, null, indexName)}` : `${name} without a forecast`;
}

/** The question and the date, as they were for the forecast. */
function lead(event: EarningsEvent, { forecast, result }: Judged, out: boolean): string {
  const { eps_estimate, currency } = forecast ?? event;
  const index = forecast?.index_name ?? event.company.home_index;
  const when = onOneLine(showMoment(event.report_at));
  if (forecast && result) {
    return "The forecast is exactly as it was locked. Only the result is new.";
  }
  if (!forecast && !out) {
    const beat = eps_estimate
      ? `The estimate is ${perShare(eps_estimate, currency)} per share.`
      : "There is no estimate yet, so the agents could only answer the question about the index.";
    return `${beat} ${comes(event)}`;
  }
  const asked = eps_estimate
    ? `beat the estimate of ${perShare(eps_estimate, currency)} per share`
    : `beat the ${index} in the first session`;
  if (out) {
    return forecast
      ? `The question was whether it would ${asked}. The report time was ${when}.`
      : `The report time was ${when}, and no forecast had locked before it.`;
  }
  return `Will it ${asked}? ${comes(event)}`;
}

const onOneLine = (text: string) => text.replaceAll(" ", "\u00a0");

/** A source names no hour, so its time is the earliest one that is plausible. */
const comes = ({ report_at, report_at_follows_source: follows }: EarningsEvent) =>
  `The report comes on ${onOneLine(showMoment(report_at))}${follows ? " at the earliest" : ""}.`;

function Notes({ main, version }: { main: Judged; version: Version | null }) {
  const why = main.forecast && notScored(main.forecast);
  if (!version || (!why && !version.fake)) return null;
  return (
    <div className={css.notes}>
      {why && <p>{why}</p>}
      {version.fake && <p>Fake agents made up answers here. This is a test, not a forecast.</p>}
    </div>
  );
}

/** Several lineups can forecast one report. Each is named by its number and its models. */
function Versions({
  versions,
  shown,
  onChoose,
}: {
  versions: Version[];
  shown: Version;
  onChoose: (key: string) => void;
}) {
  const prompts = new Set(versions.map((v) => v.run.lineup_id)).size < versions.length;
  return (
    <section aria-label="Lineups" className={css.versions}>
      <p>
        There are {versions.length} forecasts of this report. Of each lineup, the first to lock
        counts.{prompts && " New prompts make it a new one."} The page begins with the one that locked
        first
        {versions.some((v) => v.fake) && versions.some((v) => !v.fake) ? ", tests aside" : ""}.
      </p>
      <div role="group" aria-label="Show the forecast of">
        {versions.map((version) => (
          <button
            key={version.key}
            type="button"
            aria-pressed={version === shown}
            onClick={() => {
              onChoose(version.key);
            }}
          >
            <strong>
              {version.label}
              {version.fake && ", a test"}
            </strong>
            <span>
              <bdi>{version.name}</bdi>, {models(version)}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}

function models({ run }: Version): string {
  const names = modelsOf(run.agents);
  const [first = ""] = names;
  if (names.every(isFake)) return "fake models";
  return names.length === 1 ? `on ${shortModel(first)}` : `on ${names.length} models`;
}

/** What is still missing, and the button that leads there. Nothing once all is said. */
function NextStep({
  event,
  out,
  running,
  eps,
  index,
  onRecord,
}: {
  event: EarningsEvent;
  out: boolean;
  running: number | null;
  eps: Judged;
  index: Judged;
  onRecord: (question: Question) => void;
}) {
  const forecast = eps.forecast ?? index.forecast;
  if (!out) {
    if (running !== null) {
      return (
        <div className={css.next}>
          <p>
            {forecast ? "Another run is on." : "The agents are at work."} The number stays hidden
            until the lock.
          </p>
          <ButtonLink href={runLink(event.id, running)}>Watch the run</ButtonLink>
        </div>
      );
    }
    return forecast ? (
      <p className={css.lead}>
        Nothing can change it now. Once the report is out, record here what it said.
      </p>
    ) : (
      <div className={css.next}>
        <p>There is no forecast yet. A run has to lock one before the report.</p>
        <ButtonLink href={runLink(event.id)}>Prepare a run</ButtonLink>
      </div>
    );
  }
  if (!eps.result) {
    return (
      <div className={css.next}>
        <p>
          {forecast
            ? "Once the report is out, look up what it said and record it here."
            : event.eps_estimate === null
              ? "It can no longer be forecast. What it reported can still be recorded."
              : "It can no longer be forecast. Its result still helps, because the base rate learns from it."}
        </p>
        <Button
          look="main"
          onClick={() => {
            onRecord("eps_beat");
          }}
        >
          Record the reported figure
        </Button>
      </div>
    );
  }
  if (index.result) return null;
  return (
    <div className={css.next}>
      <p>How the stock did in the first session is still missing.</p>
      <Button
        look="main"
        onClick={() => {
          onRecord("beats_index");
        }}
      >
        Record the first session
      </Button>
    </div>
  );
}
