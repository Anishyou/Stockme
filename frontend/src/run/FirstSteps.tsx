import { HowTo } from "../connect/HowTo";
import css from "./FirstSteps.module.css";

/** How to get going while there is no company to ask about. */
export function FirstSteps() {
  return (
    <section aria-label="First steps" className={css.steps}>
      <h2>How to get going</h2>
      <p>This is a fresh start: no company has been added so far.</p>
      <ol>
        <li>
          <p>
            Add the first 20 companies with one command, or one of your own on the page{" "}
            <a href="/reports">Earnings</a>.
          </p>
          <HowTo topics={["companies"]}>How to add them</HowTo>
        </li>
        <li>
          <p>Come back here. This page looks again by itself.</p>
        </li>
      </ol>
    </section>
  );
}
