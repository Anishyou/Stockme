import type { RefCallback } from "react";
import type { Forecast, Question, Role, Run, SubjectKind } from "../api/types";
import { dotText, percent } from "../lib/decimal";
import { count } from "../lib/words";
import { Button } from "../ui/Button";
import { State } from "../ui/State";
import type { Group } from "./group";
import { layOut, whatCounts, type Layout } from "./judgeLayout";
import { JudgeTrack } from "./JudgeTrack";
import css from "./Judges.module.css";
import { MOST_BY_HAND, modelsOf } from "./lineup";
import { toneOf, type Stage } from "./progress";
import { ENDS } from "./question";
import { QuestionSwitch } from "./QuestionSwitch";
import type { Reveal } from "./useReveal";

/** The track is narrower than the flow: padding, borders and its own margins. */
const AROUND_TRACK = 78;

export interface JudgesProps {
  viewRef: RefCallback<HTMLElement>;
  kind: SubjectKind;
  group: Group;
  /** The owner gives them an instruction */
  told: boolean;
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
  told,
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
  const median = forecast ? percent(forecast.median) : null;
  const layout = layOut(
    answers ?? group.agents.map(() => null),
    Math.max(200, width - AROUND_TRACK),
    median,
    // The row for those who wait goes once the last answer has left it.
    reveal.cut > 0 || reveal.met,
  );
  const spoken = group.ran?.map((judge) => judge.state === "done") ?? [];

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
            {describe(stage, reveal, layout, spoken, modelsOf(group.agents).length)}
          </span>
          {told && <span className={css.told}>With your instruction</span>}
        </button>
        <div className={css.controls}>
          {toneOf(group.ran) === "bad" && <State tone="bad">Failed</State>}
          {run && reveal.done && run.forecasts.length > 1 && forecast && (
            <QuestionSwitch
              questions={run.forecasts.map((f) => f.question)}
              current={forecast.question}
              index={index}
              onChange={onQuestion}
            />
          )}
          {/* After a run, only a new draft can change. */}
          {!run && (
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
        median={median}
        shown={forecast ? dotText(forecast.median) : undefined}
        reveal={reveal}
        ends={ENDS[forecast?.question ?? (kind === "price" ? "closes_above" : "eps_beat")]}
      />
    </section>
  );
}

function describe(
  stage: Stage,
  reveal: Reveal,
  { pairs, between }: Layout,
  spoken: boolean[],
  models: number,
): string {
  const judges = spoken.length;
  const done = spoken.filter(Boolean).length;
  if (stage === "judge") return `${done} of ${judges} have answered`;
  if (stage === "stopped") return `${done} of ${judges} had answered`;
  if (stage === "locked") {
    if (reveal.done) return whatCounts(judges, between !== null);
    if (reveal.cut > 0 && pairs > 0) return "Outer answers drop out in pairs";
    return "All answers are in";
  }
  return models === 1 ? "On one model" : `On ${models} different models`;
}
