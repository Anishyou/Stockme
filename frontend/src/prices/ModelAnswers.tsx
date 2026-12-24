import { useState } from "react";
import type { Forecast, Run } from "../api/types";
import { percent } from "../lib/decimal";
import { isFake, shortModel } from "../run/lineup";
import { Button } from "../ui/Button";
import css from "./ModelAnswers.module.css";

const FIRST = 7;

/** What each model answered. The dots on the scale do not say whose they are. */
export function ModelAnswers({ run, forecast }: { run: Run; forecast: Forecast }) {
  const [all, setAll] = useState(false);
  const votes = all ? forecast.votes : forecast.votes.slice(0, FIRST);
  return (
    <section aria-label="How the models answered" className={css.answers}>
      <h2>How the models answered</h2>
      <ul>
        {votes.map(({ agent: position, probability }) => {
          const model = run.agents.find((agent) => agent.position === position)?.model ?? "";
          const chance = percent(probability);
          return (
            <li key={position}>
              <span className={css.name}>
                <bdi title={model}>{shortModel(model)}</bdi>
                {isFake(model) && <span className={css.test}> made up</span>}
              </span>
              <span className={css.lane} aria-hidden="true">
                <span style={{ width: `${chance}%` }} />
              </span>
              <strong>{chance}%</strong>
            </li>
          );
        })}
      </ul>
      {forecast.votes.length > votes.length && (
        <div>
          <Button
            look="quiet"
            onClick={() => {
              setAll(true);
            }}
          >
            Show all {forecast.votes.length}
          </Button>
        </div>
      )}
    </section>
  );
}
