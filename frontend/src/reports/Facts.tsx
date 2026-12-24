import type { ReactNode } from "react";
import type { EarningsEvent } from "../api/types";
import { showMoment } from "../lib/dates";
import { perShare } from "../lib/decimal";
import { capital } from "../lib/words";
import { Button } from "../ui/Button";
import css from "./Band.module.css";
import { BASIS } from "./words";

interface Props {
  event: EarningsEvent;
  /** The report time has passed */
  out: boolean;
  onChange: () => void;
}

/** What is known about the report, and whether a source still looks after it. */
export function Facts({ event, out, onChange }: Props) {
  const { report_at_follows_source: timeFollows, eps_estimate_follows_source: epsFollows } = event;
  return (
    <section aria-label="The report" className={css.block}>
      <h2>The report</h2>
      <dl className={css.facts}>
        <Fact name="Company" about={event.company.ticker}>
          {event.company.name}
        </Fact>
        <Fact name="Period" about="The company’s own fiscal quarter">
          {event.period}
        </Fact>
        <Fact
          name={out ? "Came" : "Comes"}
          about={
            !timeFollows
              ? "Set by you. No source changes it."
              : out
                ? "From a source"
                : "From a source, which may still move it. This is the earliest plausible time."
          }
        >
          {showMoment(event.report_at)}
        </Fact>
        <Fact
          name="Estimate"
          about={
            event.eps_estimate === null
              ? !epsFollows
                ? "Removed by you. No source fills it in."
                : out
                  ? null
                  : "A source fills it in, if one is switched on and has it."
              : epsFollows
                ? `From a source${out ? "" : ", which may still change it"}`
                : "Set by you. No source changes it."
          }
        >
          {event.eps_estimate === null ? "None" : perShare(event.eps_estimate, event.currency)}
        </Fact>
        <Fact name="Basis" about={`In ${event.currency}. The result has to be on the same.`}>
          {capital(BASIS[event.eps_basis])}
        </Fact>
      </dl>
      <div>
        <Button onClick={onChange}>Change the report</Button>
      </div>
    </section>
  );
}

const Fact = ({
  name,
  about,
  children,
}: {
  name: string;
  about: string | null;
  children: ReactNode;
}) => (
  <div>
    <dt>{name}</dt>
    <dd>
      {children}
      {about && <span>{about}</span>}
    </dd>
  </div>
);
