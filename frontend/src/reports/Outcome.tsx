import type { EarningsEvent, Forecast, Result } from "../api/types";
import { chanceText, perShare } from "../lib/decimal";
import { barsOf } from "./bars";
import css from "./Outcome.module.css";
import { estimateFor } from "./results";
import { BASIS, callText, change, deed, gapText, notScored } from "./words";

export interface Judged {
  /** Null if this question was never forecast */
  forecast: Forecast | null;
  result: Result | null;
  /** Another version on this page has answered this question */
  elsewhere: boolean;
}

interface Props {
  event: EarningsEvent;
  eps: Judged;
  index: Judged;
  /** "We", or the name of another team */
  who: string;
}

/** What really happened, on cream, because it is as settled as the lock. */
export function Outcome({ event, eps, index, who }: Props) {
  if (!eps.result && !index.result) return null;
  // The headline of the page is about the first question that was forecast.
  const inHeadline = eps.forecast ?? index.forecast;
  return (
    <section aria-label="What happened" className={css.outcome}>
      <div className={css.inside}>
        {eps.result ? (
          <Earnings {...eps} who={who} told={eps.forecast === inHeadline} event={event} result={eps.result} />
        ) : (
          <Missing title="Earnings per share">The reported figure is not recorded yet.</Missing>
        )}
        {index.result ? (
          <Session {...index} who={who} told={index.forecast === inHeadline} event={event} result={index.result} />
        ) : (
          <Missing title="The first session">How the stock did is not recorded yet.</Missing>
        )}
      </div>
    </section>
  );
}

const Missing = ({ title, children }: { title: string; children: string }) => (
  <div>
    <h2>{title}</h2>
    <p className={css.text}>{children}</p>
  </div>
);

type Known = Judged & {
  event: EarningsEvent;
  result: Result;
  who: string;
  /** What we said and whether it was right stands in the headline. */
  told: boolean;
};

function Earnings({ event, result, forecast, elsewhere, who, told }: Known) {
  const currency = result.currency ?? "";
  const reported = result.reported_eps ?? "0";
  const estimate = estimateFor(event, forecast, result);
  const gap = gapText(result, estimate, currency);
  const did = deed(result, estimate, "");
  return (
    <div>
      <h2>
        {estimate === null
          ? `It reported ${perShare(reported, currency)}`
          : `It ${did}${gap && `, by ${gap}`}`}
      </h2>
      {estimate !== null && (
        <Bars
          rows={[
            { name: "Estimate", value: estimate },
            { name: "Reported", value: reported },
          ]}
          show={(value) => perShare(value, currency)}
        />
      )}
      {!(told && forecast) && <Call forecast={forecast} elsewhere={elsewhere} who={who} />}
      {estimate === null && forecast?.eps_estimate && forecast.eps_basis && (
        <p className={css.text}>
          The forecast was about {perShare(forecast.eps_estimate, forecast.currency)},{" "}
          {BASIS[forecast.eps_basis]}.
        </p>
      )}
    </div>
  );
}

function Session({ result, forecast, elsewhere, who, told }: Known) {
  const index = result.index_name ?? "index";
  const gap = gapText(result, null, "");
  return (
    <div>
      <h2>
        The stock {deed(result, null, index)}
        {gap && `, by ${gap}`}
      </h2>
      <Bars
        rows={[
          { name: index, value: result.index_change_pct ?? "0" },
          { name: "Stock", value: result.share_change_pct ?? "0" },
        ]}
        show={change}
      />
      {!(told && forecast) && <Call forecast={forecast} elsewhere={elsewhere} who={who} />}
    </div>
  );
}

/** Whether we were right. That is about us, never about the company. */
function Call({ forecast, elsewhere, who }: Pick<Judged, "forecast" | "elsewhere"> & { who: string }) {
  if (!forecast) {
    return (
      <p className={css.text}>
        {elsewhere
          ? "This team gave no forecast for it, but another one above did."
          : "Nobody forecast this, so there is no call of ours to judge."}
      </p>
    );
  }
  const said = `${who} gave it ${chanceText(forecast.median)}.`;
  const call = forecast.scoring?.call;
  return (
    <p className={css.text}>
      {said}{" "}
      {call ? <strong>{callText(call, forecast.median)}</strong> : notScored(forecast)}
    </p>
  );
}

/** What there was to beat, and below it what came. Both start at the same zero. */
function Bars({
  rows,
  show,
}: {
  rows: { name: string; value: string }[];
  show: (value: string) => string;
}) {
  const bars = barsOf(rows.map((row) => Number(row.value)));
  return (
    <ul className={css.bars}>
      {rows.map(({ name, value }, i) => {
        const bar = bars[i];
        const last = i === rows.length - 1;
        return (
          <li key={name}>
            <span>{name}</span>
            <span className={css.lane} aria-hidden="true">
              <span
                className={`${css.bar ?? ""} ${last ? (css.fact ?? "") : ""}`}
                style={{
                  left: `${bar?.left ?? 0}%`,
                  width: `${bar?.width ?? 0}%`,
                  transformOrigin: bar?.below ? "right" : "left",
                }}
              />
            </span>
            <strong>{show(value)}</strong>
          </li>
        );
      })}
    </ul>
  );
}
