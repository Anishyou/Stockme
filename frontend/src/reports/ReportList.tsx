import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { listAllCompanies, listReports, listSources } from "../api/reports";
import type { Call, Company, EarningsEvent, EventState, Report } from "../api/types";
import { HowTo } from "../connect/HowTo";
import { SIDES, sideOf } from "../run/question";
import { useVisits } from "../lib/browser";
import { showMoment } from "../lib/dates";
import { chanceText, perShare } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { State, type Tone } from "../ui/State";
import { TestMark } from "../ui/TestBand";
import { Trouble } from "../ui/Trouble";
import { readAdd, reportLink } from "./address";
import { CollectNow, sourcesFor } from "./Collect";
import { COUNTRIES, CompanyDialog } from "./CompanyDialog";
import { Kinds } from "./Kinds";
import { NewReportDialog } from "./ReportDialog";
import { Rows } from "./Rows";
import { callWord } from "./words";
import css from "./ReportList.module.css";

type News = { company: Company } | { event: EarningsEvent };
type Open = { dialog: "company" } | { dialog: "report"; company: Company | null };

const STATES: Record<EventState, string> = {
  no_forecast: "No forecast yet",
  running: "Agents at work",
  locked: "Waits for the report",
  result_missing: "Result missing",
  result_incomplete: "Half of the result missing",
  result_recorded: "Result recorded",
};
/** Somebody has to look up what a report said. */
const TONES: Partial<Record<EventState, Tone>> = {
  running: "on",
  locked: "on",
  result_missing: "warn",
  result_incomplete: "warn",
};
const CALLS: Partial<Record<Call, Tone>> = { right: "good", wrong: "bad" };
const AHEAD: EventState[] = ["no_forecast", "running", "locked"];

/** The next ones first, then the last ones. The API's clock says which is which. */
async function loadList() {
  const reports = await listReports();
  const isAhead = (report: Report) => AHEAD.includes(report.state);
  return { ahead: reports.filter(isAhead), out: reports.filter((r) => !isAhead(r)).reverse() };
}

/** Every report, the ones ahead first, and the companies that they belong to. */
export function ReportList() {
  const visits = useVisits();
  const reports = useAnswer(loadList, String(visits));
  const companies = useAnswer(listAllCompanies, String(visits));
  const [open, setOpen] = useState<Open | null>(null);
  /** The address can ask for the form. It opens once, as soon as the companies are there. */
  const [wanted, setWanted] = useState(readAdd);
  const [news, setNews] = useState<News | null>(null);
  useEffect(() => {
    document.title = "Earnings forecasts · Stockme";
    // Loading the page again does not open the form a second time.
    if (window.location.search) window.history.replaceState(null, "", "/reports");
  }, []);

  const error = reports.error ?? companies.error;
  const known = companies.data;
  if (wanted !== null && known) {
    const company = known.find((one) => one.id === wanted);
    setWanted(null);
    if (company) setOpen({ dialog: "report", company });
  }
  const all = reports.data;
  const reload = () => {
    reports.reload();
    companies.reload();
  };
  const addReport = (company: Company | null) => {
    setOpen({ dialog: "report", company });
  };
  const addCompany = () => {
    setOpen({ dialog: "company" });
  };
  const close = () => {
    setOpen(null);
  };

  return (
    <main className={css.page}>
      <div className={css.top}>
        <div>
          <Kinds current="/reports" />
          <h1>Earnings forecasts</h1>
          <p>What we forecast before each report, and whether we were right.</p>
        </div>
        {known && known.length > 0 && (
          <div className={css.buttons}>
            <Button
              look="main"
              onClick={() => {
                addReport(null);
              }}
            >
              Add an earnings date
            </Button>
            <Button onClick={addCompany}>Add a company</Button>
          </div>
        )}
      </div>
      {news && <News news={news} onAddReport={addReport} />}
      {error && <Trouble error={error} old={all !== null && known !== null} onRetry={reload} />}
      {(!all || !known) && !error && <p className={css.quiet}>Loading the reports.</p>}
      {known?.length === 0 && <Beginning onAddCompany={addCompany} />}
      {all && known && known.length > 0 && (
        <>
          <Rows title="Open" items={all.ahead} row={(one) => <Row report={one} />}>
            No report is ahead. Add one with its date, and the agents can forecast it.
          </Rows>
          {all.out.length > 0 && <Rows title="Past" items={all.out} row={(one) => <Row report={one} />} />}
          <Companies
            companies={known}
            onAddReport={addReport}
            onDone={() => {
              setNews(null); // It may have found the report that was asked for.
              reload();
            }}
          />
        </>
      )}
      {open?.dialog === "company" && (
        <CompanyDialog
          onClose={close}
          onAdded={(company) => {
            setNews({ company });
            companies.reload();
            close();
          }}
        />
      )}
      {open?.dialog === "report" && known && (
        <NewReportDialog
          companies={known}
          company={open.company}
          onClose={close}
          onAdded={(event) => {
            setNews({ event });
            reports.reload();
            close();
          }}
        />
      )}
    </main>
  );
}

function News({ news, onAddReport }: { news: News; onAddReport: (company: Company) => void }) {
  // The button that opened the form can be gone. The keyboard goes on from here, at once.
  const line = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    line.current?.focus();
  }, [news]);
  if ("event" in news) {
    const { event } = news;
    return (
      <p ref={line} tabIndex={-1} className={css.news}>
        {event.company.name}, {event.period} is added. <a href={reportLink(event.id)}>Open the report</a>
      </p>
    );
  }
  const { company } = news;
  return (
    <p ref={line} tabIndex={-1} className={css.news}>
      {company.name} is added. It needs a report with a date next.{" "}
      <Button
        look="quiet"
        onClick={() => {
          onAddReport(company);
        }}
      >
        Add its report
      </Button>
    </p>
  );
}

function Beginning({ onAddCompany }: { onAddCompany: () => void }) {
  return (
    <section aria-label="First steps" className={css.beginning}>
      <h2>No company yet</h2>
      <p>
        A report belongs to a company, so that comes first. Add the first 20 with one command, or
        begin with one of your own.
      </p>
      <div className={css.buttons}>
        <HowTo topics={["companies"]}>How to add the first 20</HowTo>
        <Button look="main" onClick={onAddCompany}>
          Add a company
        </Button>
      </div>
    </section>
  );
}

function Row({ report }: { report: Report }) {
  const { forecast } = report;
  const tone = TONES[report.state];
  // Only of the estimate, which is what this list shows of each report.
  const call = forecast?.question === "eps_beat" ? forecast.call : null;
  const standing = tone ? <State tone={tone}>{STATES[report.state]}</State> : STATES[report.state];
  return (
    <a className={css.row} href={reportLink(report.id)}>
      <span className={css.name}>
        {report.company.name}
        <span>
          {report.company.ticker}, {report.period}
        </span>
      </span>
      <span className={css.facts}>
        <span>{showMoment(report.report_at)}</span>
        <span>
          {report.eps_estimate === null
            ? "No estimate"
            : `Estimate ${perShare(report.eps_estimate, report.currency)}`}
        </span>
      </span>
      <span className={css.chance}>{forecast && <Chance report={report} forecast={forecast} />}</span>
      <span className={css.state}>
        {forecast && call ? (
          <>
            {CALLS[call] ? (
              <State tone={CALLS[call]}>{callWord(call, forecast.median)}</State>
            ) : (
              callWord(call, forecast.median)
            )}
            {report.state !== "result_recorded" && <span className={css.small}>{standing}</span>}
          </>
        ) : (
          standing
        )}
        {/* A forecast that does not count is not shown, but it was a test all the same. */}
        {report.made_up && !forecast?.made_up && (
          <>
            {" "}
            <TestMark />
          </>
        )}
      </span>
    </a>
  );
}

/** The same words as in the list of share prices */
function Chance({ report, forecast }: { report: Report; forecast: NonNullable<Report["forecast"]> }) {
  const chance = chanceText(forecast.median);
  const about = forecast.question === "beats_index" ? `Against the ${report.company.home_index}` : null;
  const isOut = !AHEAD.includes(report.state);
  return (
    <>
      {isOut ? `We said ${chance}` : `${chance} chance`}
      {forecast.made_up && (
        <>
          {" "}
          <TestMark />
        </>
      )}
      {!isOut && <span className={css.small}>{SIDES[sideOf(forecast.median)]}</span>}
      {about && <span className={css.small}>{about}</span>}
    </>
  );
}

function Companies({
  companies,
  onAddReport,
  onDone,
}: {
  companies: Company[];
  onAddReport: (company: Company) => void;
  onDone: () => void;
}) {
  const sources = useAnswer(listSources).data;
  // Without any source at all, one sentence says it for every company.
  const off = sources && !sources.some((source) => source.usable) ? sourcesFor(sources, "US") : null;
  return (
    <details className={css.companies}>
      <summary>{count(companies.length, "company", "companies")}</summary>
      {off && (
        <div className={css.off}>
          <p>{off.why} Until then, nothing is collected.</p>
          <HowTo topics={off.topics} />
        </div>
      )}
      <ul>
        {companies.map((company) => (
          <li key={company.id}>
            <span className={css.name}>
              {company.name}
              <span>
                {company.ticker}, {COUNTRIES[company.country]}
              </span>
            </span>
            <div className={css.buttons}>
              <Button
                aria-label={`Add an earnings date of ${company.name}`}
                onClick={() => {
                  onAddReport(company);
                }}
              >
                Add an earnings date
              </Button>
              {sources && sourcesFor(sources, company.country).usable.length > 0 && (
                <CollectNow company={company} onDone={onDone} />
              )}
            </div>
          </li>
        ))}
      </ul>
    </details>
  );
}
