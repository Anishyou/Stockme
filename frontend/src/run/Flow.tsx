import type { RefCallback } from "react";
import type { Agent, MadeFrom, Question, Role, Run, SubjectKind } from "../api/types";
import { useInView, useWidth } from "../lib/browser";
import { AnalystCard } from "./AnalystCard";
import { DebaterCard } from "./DebaterCard";
import css from "./Flow.module.css";
import { groupOf } from "./group";
import { Judges } from "./Judges";
import { ANALYSTS, DEBATERS } from "./lineup";
import { stageOf } from "./progress";
import { Result } from "./Result";
import type { Reveal } from "./useReveal";
import { Wires } from "./Wires";

export interface FlowProps {
  kind: SubjectKind;
  draft: Agent[];
  /** What the owner tells this team */
  instructions: MadeFrom["instructions"];
  run: Run | null;
  /** A finished picture: nothing moves */
  still: boolean;
  selected: Role;
  onSelect: (role: Role) => void;
  onJudges: (count: number) => void;
  /** A start or cancel is on its way */
  busy: boolean;
  question: Question;
  onQuestion: (question: Question) => void;
  /** Its name, or null as long as it is not known */
  company: string | null;
  index: string;
  /** What was asked about has happened. */
  over: boolean;
  /** Why the page of the question shows another forecast, if it does */
  countsFirst: boolean;
  reveal: Reveal;
  /** The market price did not come, and nobody asks for it any more */
  gaveUp: boolean;
  judgesRef: RefCallback<HTMLElement>;
}

/** In pixels. Below this, four cards in one row would leave no room for their words. */
const ONE_ROW = 640;

/** Analysts, then bull and bear, then the judges, then the locked answer. */
export function Flow(props: FlowProps) {
  const { draft, run, selected, onSelect, question, reveal } = props;
  const [widthRef, width] = useWidth();
  const [viewRef, inView] = useInView(0);
  const stage = stageOf(run);
  const group = (role: Role) => groupOf(role, draft, run);
  const present = (role: Role) => group(role).agents.length > 0;
  const told = (role: Role) =>
    present(role) && props.instructions.some(({ agent }) => agent === role || agent === "team");
  const columns = width < ONE_ROW ? 2 : ANALYSTS.length;
  /** Whether anybody works in a column, in either row */
  const above = Array.from({ length: columns }, (_, column) =>
    ANALYSTS.some((role, place) => place % columns === column && present(role)),
  );
  const forecast = run?.forecasts.find((f) => f.question === question) ?? null;

  const looks = [css.flow, !inView && css.paused, props.still && css.still];
  return (
    <div ref={viewRef} className={looks.filter(Boolean).join(" ")}>
      <div ref={widthRef} className={`${css.analysts ?? ""} ${columns === 2 ? (css.pairs ?? "") : ""}`}>
        {ANALYSTS.map((role) => (
          <AnalystCard
            key={role}
            group={group(role)}
            told={told(role)}
            selected={selected === role}
            onSelect={onSelect}
          />
        ))}
      </div>
      <Wires
        width={width}
        from={above}
        to={DEBATERS.map(present)}
        lit={stage === "argue" ? ["plain", "plain"] : null}
      />
      <div className={css.debaters}>
        {DEBATERS.map((role) => (
          <DebaterCard
            key={role}
            kind={props.kind}
            group={group(role)}
            told={told(role)}
            selected={selected === role}
            onSelect={onSelect}
          />
        ))}
      </div>
      <Wires
        width={width}
        from={DEBATERS.map(present)}
        to={[true]}
        lit={stage === "judge" ? ["bull", "bear"] : null}
      />
      <Judges
        viewRef={props.judgesRef}
        kind={props.kind}
        group={group("judge")}
        told={told("judge")}
        stage={stage}
        width={width}
        selected={selected === "judge"}
        onSelect={onSelect}
        onCount={props.onJudges}
        busy={props.busy}
        run={run}
        forecast={forecast}
        onQuestion={props.onQuestion}
        index={props.index}
        reveal={reveal}
      />
      <div className={css.gap} />
      <Result
        run={run}
        forecast={forecast}
        company={props.company}
        index={props.index}
        over={props.over}
        countsFirst={props.countsFirst}
        revealed={reveal.done}
        gaveUp={props.gaveUp}
      />
    </div>
  );
}
