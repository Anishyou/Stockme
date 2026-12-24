import type { Company } from "../api/types";
import { count } from "../lib/words";
import { ExternalLink } from "../ui/ExternalLink";
import css from "./FirstSteps.module.css";

/** Where Docker Compose puts the pages in which the API can be tried out */
const API_PAGES = "http://127.0.0.1:8000/docs";

/** How to get going while no company has a report ahead. There is no form for it yet. */
export function FirstSteps({ companies }: { companies: Company[] }) {
  return (
    <section aria-label="First steps" className={css.steps}>
      <h2>How to get going</h2>
      <ol>
        {companies.length === 0 && (
          <li>
            <p>Add the first 20 companies. In the folder of this project, run</p>
            <code>docker compose exec api python -m stockme.starter</code>
            <p>
              or, without Docker, <code>uv run python -m stockme.starter</code> in{" "}
              <code>backend/</code>.
            </p>
          </li>
        )}
        <li>
          <p>
            {companies.length > 0 && `${count(companies.length, "company", "companies")} known so far. `}
            Give one of them an earnings date. This page has no form for it yet, so use{" "}
            <code>{"POST /api/companies/{company_id}/events"}</code> on the{" "}
            <ExternalLink address={API_PAGES}>pages of the API</ExternalLink>.
          </p>
        </li>
        <li>
          <p>Come back here. This page looks again by itself.</p>
        </li>
      </ol>
    </section>
  );
}
