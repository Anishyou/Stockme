import { useEffect } from "react";
import { ButtonLink } from "./ButtonLink";
import css from "./Fallback.module.css";
import { Header } from "./Header";

/** For an address that no page has. A click on an old link must not look like a question. */
export function NotFound() {
  useEffect(() => {
    document.title = "No such page · Stockme";
  }, []);
  return (
    <>
      <Header current="" />
      <main className={css.fallback}>
        <h1>There is no such page</h1>
        <p>
          Nothing stands at this address. It may be mistyped, or the page has moved. Everything that was
          stored is still there.
        </p>
        <div className={css.buttons}>
          <ButtonLink href="/">Ask a question</ButtonLink>
          <ButtonLink look="outline" href="/prices">
            See the forecasts
          </ButtonLink>
        </div>
      </main>
    </>
  );
}
