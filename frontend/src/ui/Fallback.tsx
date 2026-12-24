import { Component, type ReactNode } from "react";
import { Button } from "./Button";
import { ButtonLink } from "./ButtonLink";
import css from "./Fallback.module.css";

/** If a screen breaks down, this says so. Without it, React would leave an empty page. */
export class Fallback extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override render() {
    if (!this.state.broken) return this.props.children;
    return (
      <main role="alert" className={css.fallback}>
        <h1>This page has stopped</h1>
        <p>
          Something in it went wrong. What you were typing is gone, but everything that was stored
          is still there, and runs go on by themselves.
        </p>
        <div className={css.buttons}>
          <Button
            look="main"
            onClick={() => {
              window.location.reload();
            }}
          >
            Load the page again
          </Button>
          <ButtonLink look="outline" href="/">
            Go to the start
          </ButtonLink>
        </div>
      </main>
    );
  }
}
