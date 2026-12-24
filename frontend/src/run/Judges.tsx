import type { RefCallback } from "react";
import type { Forecast, Question, Role, Run, SubjectKind } from "../api/types";
import { percent } from "../lib/decimal";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import type { Group } from "./group";
import { layOut } from "./judgeLayout";
import { JudgeTrack } from "./JudgeTrack";
import css from "./Judges.module.css";
import { MOST_BY_HAND, modelsOf } from "./lineup";
import type { Stage } from "./progress";
import { ENDS } from "./question";
import { QuestionSwitch } from "./QuestionSwitch";
import type { Reveal } from "./useReveal";

/** The track is narrower than the flow: padding, borders and its own margins. */
const AROUND_TRACK = 78;

export interface JudgesProps {
  viewRef: RefCallback<HTMLElement>;
  kind: SubjectKind;
  group: Group;
  stage: Stage;
  width: number;
  selected: boolean;
  onSelect: (role: Role) => void;
  onCount: (count: number) => void;
  /** A start or cancel is on its way */
  busy: boolean;
  run: Run | null;
  forecast: Forecast | null;
  onQuestion: (question: Question) => void;
  index: string;
  reveal: Reveal;
}

export function Judges({
  viewRef,
  kind,
  group,
  stage,
  width,
  selected,
  onSelect,
  onCount,
  busy,
  run,
  forecast,
  onQuestion,
  index,
  reveal,
}: JudgesProps) {
  const size = group.agents.length;
  const answers = group.ran?.map((judge) => {
    const vote = forecast?.votes.find((v) => v.agent === judge.position);
    return vote ? percent(vote.probability) : null;
  });
  const layout = layOut(
    answers ?? group.agents.map(() => null),
    Math.max(200, width - AROUND_TRACK),
  );
  const spoken = group.ran?.map((judge) => judge.state === "done") ?? [];
  const running = run?.status === "running";

  return (
    <section
      ref={viewRef}
      aria-label="Judges"
      className={`${css.judges ?? ""} ${selected ? (css.selected ?? "") : ""}`}
    >
      <div className={css.top}>
        <button
          type="button"
          className={css.title}
          aria-pressed={selected}
          onClick={() => {
            onSelect("judge");
          }}
        >
          <span className={css.name}>{count(size, "judge")}</span>
          <span className={css.text}>
            {describe(stage, reveal, layout.pairs, spoken, modelsOf(group.agents).length)}
          </span>
        </button>
        <div className={css.controls}>
          {run && reveal.done && run.forecasts.length > 1 && forecast && (
            <QuestionSwitch
              questions={run.forecasts.map((f) => f.question)}
              current={forecast.question}
              index={index}
              onChange={onQuestion}
            />
          )}
          {!running && (
            <>
              <Button
                look="round"
                aria-label="One judge fewer"
                disabled={busy}
                idle={size <= 1}
                onClick={() => {
                  onCount(size - 1);
                }}
              >
                −
              </Button>
              <Button
                look="round"
                aria-label="One judge more"
                disabled={busy}
                idle={size >= MOST_BY_HAND}
                onClick={() => {
                  onCount(size + 1);
                }}
              >
                +
              </Button>
            </>
          )}
        </div>
      </div>
      <JudgeTrack
        layout={layout}
        spoken={spoken}
        median={forecast ? percent(forecast.median) : null}
        reveal={reveal}
        ends={ENDS[forecast?.question ?? (kind === "price" ? "closes_above" : "eps_beat")]}
      />
    </section>
  );
}

function describe(
  stage: Stage,
  reveal: Reveal,
  pairs: number,
  spoken: boolean[],
  models: number,
): string {
  const judges = spoken.length;
  const done = spoken.filter(Boolean).length;
  if (stage === "judge") return `${done} of ${judges} have answered`;
  if (stage === "stopped") return `${done} of ${judges} had answered`;
  if (stage === "locked") {
    if (reveal.done) return judges === 1 ? "A single answer" : "The middle answer counts";
    if (reveal.cut > 0 && pairs > 0) return "Outer answers drop out in pairs";
    return "All answers are in";
  }
  return models === 1 ? "On one model" : `On ${models} different models`;
}
