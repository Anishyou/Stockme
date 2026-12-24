import { HowTo } from "../connect/HowTo";
import { COMES, type Arrival } from "../prices/arrival";
import css from "./Beginning.module.css";
import type { Terms } from "./terms";

/** What will stand here, and what is needed for it, while nothing has a score. */
export function Beginning({ terms, arrival }: { terms: Terms; arrival: Arrival }) {
  const { base, block, subject } = terms;
  return (
    <div className={css.grid}>
      <section aria-label="What it takes" className={css.card}>
        <h2>What it takes</h2>
        {terms.isPrice ? (
          <ol>
            <li>
              Choose a share on the page <a href="/">Ask</a>.
            </li>
            <li>Let the agents lock a forecast, outside trading hours if it should be compared.</li>
            <li>
              Wait for the day. {arrival === "not connected" ? "But the" : "The"} closing price {COMES[arrival]}.
              {arrival === "not connected" && <HowTo topics={["eodhd"]} />}
            </li>
          </ol>
        ) : (
          <ol>
            <li>
              Let the agents lock a forecast before a report, on the page <a href="/">Ask</a>.
            </li>
            <li>Wait until the report is out.</li>
            <li>
              {terms.isIndex
                ? "Record how the share and the index did"
                : "Record the earnings that were reported"}
              , on the page of the report under <a href="/reports">Forecasts</a>.
            </li>
          </ol>
        )}
      </section>
      <section aria-label="What will appear here" className={css.card}>
        <h2>What will appear here</h2>
        <ul>
          <li>
            <strong>With the first result:</strong> the error of our agents beside {base},
            Polymarket and one model alone, and whether claims come true as often as they say.
          </li>
          <li>
            <strong>With two versions on the same {subject}s:</strong> how far apart they are.
          </li>
          <li>
            <strong>With 30 shared results from 3 {block}s:</strong> whether one version or model is
            better, or how many more results it takes to tell.
          </li>
        </ul>
      </section>
    </div>
  );
}
