import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { listAllCompanies, listReports, listSources } from "../api/reports";
import type { Company, EarningsEvent, EventState, Report } from "../api/types";
import { useVisits } from "../lib/browser";
import { showMoment } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { useAnswer } from "../lib/useAnswer";
import { count, sentence } from "../lib/words";
import { StarterCommand } from "../run/FirstSteps";
import { Button } from "../ui/Button";
import { reportLink } from "./address";
import { CollectNow, sourcesFor } from "./Collect";
import { COUNTRIES, CompanyDialog } from "./CompanyDialog";
import { Kinds } from "./Kinds";
import { NewReportDialog } from "./ReportDialog";
import css from "./ReportList.module.css";

/** A long list opens in parts. */
const FIRST = 20;

type News = { company: Company } | { event: EarningsEvent };
type Open = { dialog: "company" } | { dialog: "report"; company: Company | null };

const STATES: Record<EventState, string> = {
  no_forecast: "No forecast yet",
  running: "Agents at work",
  locked: "Forecast locked",
  result_missing: "Result missing",
  result_incomplete: "Half of the result missing",
  result_recorded: "Result recorded",
};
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
  const [news, setNews] = useState<News | null>(null);
  useEffect(() => {
    document.title = "Reports · Stockme";
  }, []);

  const error = reports.error ?? companies.error;
  const known = companies.data;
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
          <h1>Reports</h1>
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
              Add a report
            </Button>
            <Button onClick={addCompany}>Add a company</Button>
          </div>
        )}
      </div>
      {news && <News news={news} onAddReport={addReport} />}
      {error && <p role="alert">{sentence(error.message)} This page keeps trying.</p>}
      {(!all || !known) && !error && <p className={css.quiet}>Loading the reports.</p>}
      {known?.length === 0 && <Beginning onAddCompany={addCompany} />}
      {all && known && known.length > 0 && (
        <>
          <Rows title="Ahead" reports={all.ahead}>
            No report is ahead. Add one with its date, and the agents can forecast it.
          </Rows>
          {all.out.length > 0 && <Rows title="Out" reports={all.out} />}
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
      <p>A report belongs to a company, so that comes first.</p>
      <div>
        <StarterCommand />
      </div>
      <p>This page notices them by itself. Or begin with one of your own:</p>
      <div>
        <Button look="main" onClick={onAddCompany}>
          Add a company
        </Button>
      </div>
    </section>
  );
}

function Rows({
  title,
  reports,
  children,
}: {
  title: string;
  reports: Report[];
  /** Said if there are none */
  children?: string;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? reports : reports.slice(0, FIRST);
  return (
    <section aria-label={title} className={css.section}>
      <h2>{title}</h2>
      {reports.length === 0 && <p className={css.quiet}>{children}</p>}
      <ul>
        {shown.map((report) => (
          <Row key={report.id} report={report} />
        ))}
      </ul>
      {reports.length > shown.length && (
        <div>
          <Button
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {reports.length}
          </Button>
        </div>
      )}
    </section>
  );
}

function Row({ report }: { report: Report }) {
  return (
    <li>
      <a className={css.row} href={reportLink(report.id)}>
        <span className={css.name}>
          {report.company.name}
          <span>
            {report.company.ticker}, {report.period}
          </span>
        </span>
        <span>{showMoment(report.report_at)}</span>
        <span>
          {report.eps_estimate === null
            ? "No estimate"
            : `Estimate ${perShare(report.eps_estimate, report.currency)}`}
        </span>
        <span className={css.state}>{STATES[report.state]}</span>
      </a>
    </li>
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
  const off = sources && !sources.some((source) => source.usable);
  return (
    <details className={css.companies}>
      <summary>{count(companies.length, "company", "companies")}</summary>
      {off && <p className={css.quiet}>{sourcesFor(sources, "US").why} Until then, nothing is collected.</p>}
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
                aria-label={`Add a report of ${company.name}`}
                onClick={() => {
                  onAddReport(company);
                }}
              >
                Add a report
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
