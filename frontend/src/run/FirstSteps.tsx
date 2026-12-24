import type { Company } from "../api/types";
import { HowTo } from "../connect/HowTo";
import { count } from "../lib/words";
import css from "./FirstSteps.module.css";

/** How to get going while no company has a report ahead. */
export function FirstSteps({ companies }: { companies: Company[] }) {
  return (
    <section aria-label="First steps" className={css.steps}>
      <h2>How to get going</h2>
      <ol>
        {companies.length === 0 && (
          <li>
            <p>Add the first 20 companies with one command.</p>
            <HowTo topics={["companies"]}>How to add them</HowTo>
          </li>
        )}
        <li>
          <p>
            {companies.length > 0 && `${count(companies.length, "company", "companies")} known so far. `}
            Give one of them a report with its date, on the page <a href="/reports">Reports</a>.
            {companies.length === 0 && " You can also add a company of your own there."}
          </p>
        </li>
        <li>
          <p>Come back here. This page looks again by itself.</p>
        </li>
      </ol>
    </section>
  );
}
